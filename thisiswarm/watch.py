"""The slow thread: what happened on this PC, beside the sensors.

It looks at the Windows log, the protections, the free space and the health of the disks, and at the
times when nothing was measured, and writes what it finds into the findings. It only reads Windows;
the only things it writes are this program's own files.
"""
from __future__ import annotations

import ctypes
import logging
import shutil
import string
import threading
import time

from . import eventlog, incidents, protections
from .findings import Findings, clock
from .history import History
from .lang import N, pack
from .store import Store, now_ms
from .system import as_list, attempt, powershell

log = logging.getLogger("thisiswarm.watch")

MINUTE, DAY = 60_000, 86_400_000
GAP = 10 * MINUTE  # a shorter time without readings is not worth a finding
OLDEST_EVENT = 90 * DAY
_LOOK_S = 5  # how often the thread looks at what is due
_FIXED = 3  # DRIVE_FIXED of Windows: not a USB stick, a disc or a folder of the network
_WARNING, _UNHEALTHY = 1, 2  # the health of a disk, as Windows says it: 0 is good, 5 not known
GB = 1e9

_KEEP_DATA_USE = """
    INSERT INTO data_use VALUES (?, ?, ?)
    ON CONFLICT(day) DO UPDATE SET down=max(down, excluded.down), up=max(up, excluded.up)
"""


class Watcher(threading.Thread):
    def __init__(self, cfg: dict, store: Store, findings: Findings) -> None:
        super().__init__(name="watcher", daemon=True)
        self.cfg = cfg
        self.store = store
        self.findings = findings
        self.stop_event = threading.Event()
        self.security: dict = {}
        self.usage: dict = {}
        self.volumes: list[dict] = []
        self.child_cpu = 0.0  # seconds that PowerShell used
        self.errors: dict[str, str] = {}
        # Asked before the collector starts, so that this is still a reading of the run before.
        self._measured_until = self._last_reading() or now_ms()

    def run(self) -> None:
        jobs = {  # name -> what to do, and how often in seconds
            "gap": (self._gap, 60),
            "events": (self._events, 60),
            "volumes": (self._volumes, 600),
            "security": (self._security, 1800),
            "usage": (self._usage, 900),
        }
        due = dict.fromkeys(jobs, 0.0)
        while True:
            for name, (job, every) in jobs.items():
                if time.monotonic() >= due[name]:
                    attempt(name, job, self.errors, log)
                    due[name] = time.monotonic() + every
                if self.stop_event.is_set():
                    return
            if self.stop_event.wait(_LOOK_S):
                return

    def stop(self) -> None:
        self.stop_event.set()
        self.join(timeout=8)

    # -- the monitor's own absence ------------------------------------------

    def _last_reading(self) -> int | None:
        """Readings of every second are deleted after a few days, those of every minute are not."""
        with self.store.lock:
            row = self.store.con.execute(
                "SELECT max((SELECT ifnull(max(ts), 0) FROM samples),"
                " (SELECT ifnull(max(ts), 0) FROM minutes))"
            ).fetchone()
        return row[0] or None

    def _gap(self) -> None:
        """Finds the times without readings: the monitor did not run, or the PC slept."""
        now = now_ms()
        # When the clock of the PC is set back, what was measured until then is in the future.
        last = min(self._measured_until, now)
        with History(self.store.path) as r:
            rows = r.con.execute(
                "SELECT ts FROM samples WHERE ts>? AND ts<=? ORDER BY ts", (last, now)
            ).fetchall()
        for row in rows:
            if row["ts"] - last > GAP:
                self._add_gap(last, row["ts"])
            last = row["ts"]
        self._measured_until = last

    def _add_gap(self, start: int, end: int) -> None:
        self.findings.add(
            f"gap:{start}",
            "monitor_gap",
            "info",
            N("The monitor was not running"),
            pack(
                "There are no measurements from {0} to {1}. What happened then was not measured.",
                clock(start),
                clock(end),
            ),
            "ThisIsWarm",
            start,
            end,
            state="over",  # it runs again, or nobody would write this
        )

    # -- the Windows event log ------------------------------------------------

    def _events(self) -> None:
        """Reads what is new in every log. One that Windows does not give stops no other."""
        problems = []
        for name, channel in eventlog.LOGS.items():
            try:
                self._read_log(name, channel)
            except OSError as e:
                problems.append(f"{channel}: {e}")
        if problems:
            raise OSError("; ".join(problems))

    def _read_log(self, name: str, channel: str) -> None:
        newest = eventlog.query(channel, limit=1, newest_first=True)
        until = newest[0]["record"] if newest else 0
        after = int(self.store.meta(f"record:{name}") or 0)
        if until < after:
            after = 0  # the log was cleared and counts from the start again
        if until == after:
            return
        same: dict[str, list[dict]] = {}  # the events of every problem, by its key
        for event in eventlog.query(channel, incidents.query(name, after, until)):
            if self.stop_event.is_set():
                return  # nothing of this look was written, so the next run does all of it
            found = self._judge(event)
            if found:
                same.setdefault(found["key"], []).append(found | {"ts": event["ts"]})
        for key, cases in same.items():
            last = cases[-1]
            self.findings.add(
                key,
                last["kind"],
                last["severity"],
                last["title"],
                last["detail"],
                f"windows_event_log: {channel}",
                min(case["ts"] for case in cases),
                max(case["ts"] for case in cases),
                len(cases),
                last["evidence"],
                last["state"],
            )
        self.store.set_meta(f"record:{name}", str(until))

    def _judge(self, event: dict) -> dict | None:
        if now_ms() - event["ts"] > OLDEST_EVENT:
            return None
        try:
            return incidents.judge(event, self.store.path)
        except (ValueError, KeyError, TypeError, AttributeError):
            # A provider may write anything into an event. The others must still be read.
            log.exception("could not understand event %s of %s", event["id"], event["provider"])
            return None

    # -- free space -----------------------------------------------------------

    def _volumes(self) -> None:
        volumes = []
        for drive in _fixed_drives():
            try:
                space = shutil.disk_usage(drive + "\\")
            except OSError:
                continue  # locked by BitLocker, for example
            volumes.append(
                {
                    "drive": drive,
                    "free_gb": round(space.free / GB, 1),
                    "total_gb": round(space.total / GB, 1),
                    "free_percent": round(100 * space.free / space.total, 1) if space.total else 0,
                }
            )
            self._judge_space(drive, space.free, space.total, volumes[-1])
        self.volumes = volumes
        self._forget_drives()

    def _judge_space(self, drive: str, free: int, total: int, evidence: dict) -> None:
        percent = 100 * free / total if total else 0
        if percent < 5 and free < 5 * GB:
            severity = "critical"
        elif percent < 10 and free < 50 * GB:
            severity = "warning"
        else:
            self.findings.over(_space_key(drive))
            return
        self.findings.hold(
            _space_key(drive),
            "disk_space",
            severity,
            pack("Little free space on drive {0}", drive),
            pack(
                "{0} GB are left, which is {1}% of the drive.", f"{free / GB:.1f}", f"{percent:.0f}"
            ),
            "windows_kernel",
            evidence,
        )

    def _forget_drives(self) -> None:
        """A drive that is not connected any more is not short of space."""
        connected = {_space_key(drive) for drive in _drives()}
        for key in self.findings.not_over("disk_space"):
            if key not in connected:
                self.findings.over(key)

    # -- protections, and the health of the disks -----------------------------

    def _security(self) -> None:
        facts = protections.read()
        self.child_cpu += facts.pop("cpu_seconds", 0)
        self.security = facts
        self._judge_security(facts)

    def _judge_security(self, facts: dict) -> None:
        for check in protections.judge(facts):
            key = f"security:{check.key}"
            if check.is_bad:
                self.findings.hold(
                    key,
                    "protection",
                    check.severity,
                    check.title,
                    check.detail,
                    "windows",
                    check.evidence,
                )
            elif check.is_bad is False:
                self.findings.over(key)
        if isinstance(facts.get("disks"), list):
            self._judge_disks(facts["disks"])

    def _judge_disks(self, disks: list[dict]) -> None:
        for disk in disks:
            key = f"disk_health:{disk['index']}"
            if disk["health"] in (_WARNING, _UNHEALTHY):
                self.findings.hold(
                    key,
                    "disk_health",
                    "critical" if disk["health"] == _UNHEALTHY else "warning",
                    pack("Windows reports a problem with the health of {0}", disk["name"]),
                    N("It is worth making a backup now and checking the disk."),
                    "windows_storage",
                    disk,
                )
            elif disk["health"] == 0:
                self.findings.over(key)

    # -- data use --------------------------------------------------------------

    def _usage(self) -> None:
        answer = powershell("usage")
        self.child_cpu += answer.pop("cpu_seconds", 0)
        usage = answer["usage"]
        if "error" in usage:
            self.usage = {"error": usage["error"]}
            return
        # Windows forgets old days, and a day never shrinks: the larger number is kept.
        with self.store.lock:
            self.store.con.executemany(
                _KEEP_DATA_USE, [(day, down, up) for day, (down, up) in usage["days"].items()]
            )
            self.store.con.commit()
        self.usage = {
            "ts": now_ms(),
            "programs": as_list(usage["programs"]),
            "connections": usage["connections"],
        }


def _space_key(drive: str) -> str:
    return f"space:{drive[0]}"


def _drives() -> list[str]:
    """Every drive that has a letter: C:, D:"""
    letters = ctypes.windll.kernel32.GetLogicalDrives()
    return [f"{letter}:" for i, letter in enumerate(string.ascii_uppercase) if letters >> i & 1]


def _fixed_drives() -> list[str]:
    """The drives of the disks in this PC.

    The drive of a cloud service also says that it is fixed, but shows the space of another disk as
    its own. It is not a volume of a disk, and that tells it apart.
    """
    kernel32 = ctypes.windll.kernel32
    device = ctypes.create_unicode_buffer(512)
    return [
        drive
        for drive in _drives()
        if kernel32.GetDriveTypeW(drive + "\\") == _FIXED
        and kernel32.QueryDosDeviceW(drive, device, len(device))
        and device.value.startswith("\\Device\\HarddiskVolume")
    ]
