"""The software side of the PC, in one place: the programs and the startup list.

The slow thread here does what must not hold up the readings: it asks for services and tasks, and
checks one program file at a time, resting between files so that it is never felt.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime

from . import closing
from .files import is_microsoft
from .history import History
from .lang import N, pack, t
from .processes import services
from .programs import CORE, DAY, HOUR, MB, REST, Files, Programs, hour_start, place, stable
from .startup import KINDS, STAGES, Startup
from .store import Store, now_ms
from .system import as_list, attempt, is_of_windows, powershell

log = logging.getLogger("thisiswarm.software")

#: what Windows' own files are, for people. Used only when the file really sits in Windows' folder.
PLAIN = {
    "svchost.exe": N("Windows services"),
    "dwm.exe": N("Draws the windows on the screen"),
    "explorer.exe": N("File Explorer and the desktop"),
    "csrss.exe": N("Windows process management"),
    "lsass.exe": N("Windows sign-in and passwords"),
    "services.exe": N("Manages the Windows services"),
    "wininit.exe": N("Starts Windows"),
    "winlogon.exe": N("Signing in"),
    "smss.exe": N("Starts Windows"),
    "fontdrvhost.exe": N("Windows fonts"),
    "spoolsv.exe": N("Printing in Windows"),
    "searchindexer.exe": N("Windows search index"),
    "audiodg.exe": N("Windows sound"),
    "taskmgr.exe": N("Task Manager"),
    "conhost.exe": N("Windows command windows"),
    "sihost.exe": N("Windows interface"),
    "ctfmon.exe": N("Windows keyboard and languages"),
    "tiworker.exe": N("Installs Windows updates"),
    "trustedinstaller.exe": N("Installs Windows updates"),
    "wmiprvse.exe": N("System information (WMI)"),
    "shellexperiencehost.exe": N("Windows menus"),
    "startmenuexperiencehost.exe": N("Start menu"),
    "searchapp.exe": N("Windows search"),
    "searchhost.exe": N("Windows search"),
    "textinputhost.exe": N("Windows text input"),
    "powershell.exe": "PowerShell",
    "cmd.exe": N("Command prompt"),
    "runtimebroker.exe": N("Permissions for Windows apps"),
    "dllhost.exe": N("Windows COM parts"),
    "taskhostw.exe": N("Windows tasks"),
}
DEFENDER = {
    "msmpeng.exe": N("Defender, file scan"),
    "nissrv.exe": N("Defender, network check"),
    "mpdefendercoreservice.exe": N("Defender, core service"),
}
SHORT = {"Node.js JavaScript Runtime": "Node.js"}
#: names of Windows that should only ever run from its own folder
OWN = set(
    "svchost.exe lsass.exe csrss.exe services.exe wininit.exe winlogon.exe smss.exe explorer.exe"
    " spoolsv.exe taskhostw.exe dwm.exe".split()
)
#: folders whose names say nothing about the program in them
_DULL = set(
    "* app bin application resources x64 win64 windows system32 dist release current cmd usr"
    " mingw64".split()
)
#: what leaders() ranks: the field of a program, what one unit of it is, and the least that is shown
RANKED = {
    "cpu": ("cpu_avg", 1, 0.05),
    "gpu": ("gpu_avg", 1, 0.05),
    "ram": ("ram", MB, MB),
    "gpu_memory": ("gpu_memory", MB, MB),
}

_USED = """
    SELECT p.key, p.name, p.path, SUM(u.seconds) AS seconds, SUM(u.cpu_s) AS cpu_s,
      SUM(u.ram_mbs) AS ram_mbs, MAX(u.ram_max) AS ram_max, SUM(u.gpu_ps) AS gpu_ps,
      SUM(u.written) AS written
    FROM program_use u JOIN programs p ON p.id=u.program
    WHERE u.hour>=? AND u.hour<?
    GROUP BY p.id
"""
_RAM_IN_AN_HOUR = """
    SELECT p.key, u.ram_mbs / u.seconds AS mb
    FROM program_use u JOIN programs p ON p.id=u.program
    WHERE u.hour=? AND u.seconds>600
"""


def day_start(now: int) -> int:
    """When this day began on the clock of this PC."""
    midnight = datetime.fromtimestamp(now / 1000).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(midnight.timestamp() * 1000)


def label(key: str, name: str, file: dict) -> str:
    """The name of a program for people. file: what Files knows about it."""
    exe = name.lower()
    if "\\" not in key:
        return t(CORE.get(exe, name))
    if is_of_windows(key) and exe in PLAIN:
        return t(PLAIN[exe])
    if "\\windows defender\\platform\\" in key and exe in DEFENDER:
        return t(DEFENDER[exe])
    title = file.get("title")
    return SHORT.get(title, title) or name


def hint(key: str) -> str | None:
    """The folder that tells two programs of the same name apart."""
    folders = key.split("\\")[1:-1]
    if "node_modules" in folders[1:]:
        # the same tool sits in every project: the project is what differs
        i = folders.index("node_modules", 1)
        return "/".join(folders[max(0, i - 2) : i])
    for folder in reversed(folders):
        folder = folder.split("_")[0]
        if folder not in _DULL and any(c.isalpha() for c in folder):
            return folder
    return None


class Software(threading.Thread):
    SERVICES_S = 60

    def __init__(self, cfg: dict, store: Store, findings=None) -> None:
        super().__init__(name="software", daemon=True)
        self.cfg = cfg
        self.store = store
        self.findings = findings
        self.stop_event = threading.Event()
        store.forget_programs(cfg, now_ms())
        self.files = Files(store)
        self.programs = Programs(cfg, store, self.files)
        self.startup = Startup(store, self.files, findings)
        self.closer = closing.Closer(self.programs, findings)
        self.child_cpu = 0.0  # seconds that PowerShell used
        self.errors: dict[str, str] = {}
        self._told: set[str] = set()  # impostors that are already in the findings

    def run(self) -> None:
        jobs = {  # name -> what to do, and how often in seconds
            "services": (self._services, self.SERVICES_S),
            "startup": (self._startup, Startup.EVERY),
        }
        self._try("services", self._services)
        self.programs.start()
        due = {"services": time.monotonic() + self.SERVICES_S, "startup": 0.0}
        while not self.stop_event.is_set():
            for name, (job, every) in jobs.items():
                if time.monotonic() >= due[name]:
                    self._try(name, job)
                    due[name] = time.monotonic() + every
            self._try("impostors", self._impostors)
            began = time.perf_counter()
            has_checked = self._try("files", self.files.check_next)
            # Rest at least as long as the check took: a first run has a few hundred files to read.
            rest = min(10.0, 0.05 + 2 * (time.perf_counter() - began)) if has_checked else 5
            self.stop_event.wait(rest)

    def stop(self) -> None:
        self.stop_event.set()
        self.closer.stop()
        self.programs.stop()
        if self.ident:
            self.join(timeout=8)

    def _try(self, name: str, job) -> object:
        return attempt(name, job, self.errors, log)

    def _services(self) -> None:
        self.programs.services = services()

    def _startup(self) -> None:
        helper = powershell("startup")
        self.child_cpu += helper.pop("cpu_seconds", 0)
        self.startup.check({part: as_list(rows) for part, rows in helper.items()})

    def _impostors(self) -> None:
        """Finds a program with the name of a part of Windows, somewhere else."""
        for key, program in self._running().items():
            is_elsewhere = "\\" in key and not is_of_windows(key)
            if program["name"].lower() in OWN and is_elsewhere and key not in self._told:
                self._tell_impostor(key, program["name"], program["path"])
                self._told.add(key)

    def _tell_impostor(self, key: str, name: str, path: str) -> None:
        if not self.findings:
            return
        file = self.files.check(path)
        is_signed = file.get("signature") == "valid" and is_microsoft(file.get("signer"))
        self.findings.add(
            f"impostor:{key}",
            "impostor",
            "info" if is_signed else "critical",
            pack("{0} runs from outside the Windows folder", name),
            N(
                "This is the name of a part of Windows, and the original is only in the Windows"
                " folder. Harmful software sometimes uses such names. It is worth scanning the file"
                " with Defender."
            ),
            "windows_kernel",
            now_ms(),
            evidence={
                "file": path,
                "signature": file.get("signature"),
                "signer": file.get("signer"),
            },
        )

    # -- answers -------------------------------------------------------------------

    def _running(self) -> dict[str, dict]:
        """The programs at the last look, by key."""
        live = self.programs.live
        return live["programs"] if live else {}

    def _about(self, key: str, name: str, path: str | None) -> dict:
        file = self.files.get(path)
        return {"key": key, "exe": name, "name": label(key, name, file), "hint": hint(key)}

    def leaders(self, count: int = 6) -> dict:
        """Who uses the processor, the graphics card and the memory most, in the last minute."""
        live = self.programs.live
        if not live or not live["measured_seconds"]:
            return {
                "available": False,
                "status": "not available",
                "reason": "the first minute is still being measured",
            }
        out = {
            "available": True,
            "ts": live["ts"],
            "source": "windows_kernel",
            "average_of_seconds": 60,
            "processes": live["processes"],
            "programs": len(live["programs"]),
            "units": {
                "cpu": "% of the whole CPU",
                "gpu": "% of the busiest part of the graphics card",
                "ram": "MB",
                "gpu_memory": "MB",
            },
        }
        programs = list(live["programs"].values())
        for what, (field, unit, least) in RANKED.items():
            most = sorted((g for g in programs if g[field] >= least), key=lambda g: -g[field])
            out[what] = [
                {
                    **self._about(g["key"], g["name"], g["path"]),
                    "value": round(g[field] / unit, 1 if unit == 1 else 0),
                    "processes": len(g["processes"]),
                }
                for g in most[:count]
            ]
        gone = self._closed(live["closed"])
        out["cpu"] = sorted(out["cpu"] + gone, key=lambda row: -row["value"])[:count]
        cpu = sum(g["cpu_avg"] for g in programs) + sum(live["closed"].values())
        busy = live["busy"] or 0
        out["total"] = {
            "cpu": round(max(cpu, busy), 1),
            "cpu_rest": round(max(0.0, busy - cpu), 1),
            "gpu": round(live["gpu"], 1),
            "ram": round(sum(g["ram"] for g in programs) / MB),
            "gpu_memory": round(sum(g["gpu_memory"] for g in programs) / MB),
            "gpu_busiest_part": live["gpu_busiest_part"],
        }
        if self.programs.gpu_reason:
            out["gpu"] = []
            out["gpu_reason"] = self.programs.gpu_reason
        return out

    def _closed(self, percents: dict[str, float]) -> list[dict]:
        """Programs that used the processor in the last minute, and do not run any more."""
        rows = []
        for key, percent in percents.items():
            known = self.programs.known.get(key)
            if known and percent >= RANKED["cpu"][2]:
                about = self._about(key, known["name"], known["path"])
                rows.append({**about, "value": round(percent, 1), "processes": 0, "closed": True})
        return rows

    def used(self, r: History, start: int, end: int, count: int = 6) -> dict:
        """The same question over a period, from what was added up every hour."""
        first_hour = hour_start(start)
        rows = [dict(row) for row in r.con.execute(_USED, (first_hour, end))]
        if not rows:
            return {
                "available": False,
                "status": "not available",
                "reason": "nothing was measured in this period",
            }
        measured_from = r.con.execute(
            "SELECT MIN(hour) FROM program_use WHERE hour>=?", (first_hour,)
        ).fetchone()[0]
        measured = max(row["seconds"] for row in rows)
        cpu = sum(row["cpu_s"] for row in rows)
        gpu = sum(row["gpu_ps"] for row in rows)
        rest = sum(row["cpu_s"] for row in rows if row["key"] == REST)
        rows = [row for row in rows if row["key"] != REST] or rows
        ran = [row for row in rows if row["seconds"]]  # others were gone at every look
        by_ram = sorted(ran, key=lambda row: -row["ram_mbs"] / row["seconds"])

        def most(field: str) -> list[dict]:
            return sorted((row for row in rows if row[field]), key=lambda row: -row[field])[:count]

        def about(row: dict) -> dict:
            return self._about(row["key"], row["name"], row["path"])

        return {
            "available": True,
            "from": max(start, measured_from, self.programs.since),
            "measured_seconds": round(measured),
            "source": "windows_kernel",
            "cpu_seconds": round(cpu),
            "cpu_rest_share": round(100 * rest / cpu, 1) if cpu else 0,
            "cpu": [
                {
                    **about(row),
                    "share": round(100 * row["cpu_s"] / cpu, 1),
                    "cpu_seconds": round(row["cpu_s"]),
                }
                for row in most("cpu_s")
            ],
            "gpu": [
                {
                    **about(row),
                    "share": round(100 * row["gpu_ps"] / gpu, 1),
                    "average": round(row["gpu_ps"] / measured, 1),
                }
                for row in most("gpu_ps")
            ],
            "ram": [
                {
                    **about(row),
                    "average": round(row["ram_mbs"] / row["seconds"]),
                    "max": round(row["ram_max"]),
                    "hours": round(row["seconds"] / 3600, 1),
                }
                for row in by_ram[:count]
            ],
            "written": [
                {**about(row), "mb": round(row["written"] / 1e6)} for row in most("written")
            ],
        }

    def _growth(self, r: History) -> dict[str, int]:
        """Megabytes added since six hours ago, for programs that ran all along."""
        before = hour_start(now_ms()) - 6 * HOUR
        running = self._running()
        return {
            row["key"]: round(running[row["key"]]["ram"] / MB - row["mb"])
            for row in r.con.execute(_RAM_IN_AN_HOUR, (before,))
            if row["key"] in running
        }

    def rows(self, r: History | None = None) -> list[dict]:
        """Every program that runs now: who made it, what it uses, and if it starts with Windows."""
        starts: dict[str, list[str]] = {}
        for item in self.startup.items:
            path = item.get("runs") or item["path"]
            if item["on"] and path:
                starts.setdefault(stable(path), []).append(t(KINDS[item["kind"]]))
        growth = self._growth(r) if r else {}
        rows = [
            self._row(key, program, growth.get(key), starts.get(key, []))
            for key, program in self._running().items()
        ]
        return sorted(rows, key=lambda row: (-row["cpu"], -row["ram_mb"]))

    def _row(self, key: str, program: dict, growth: int | None, starts: list[str]) -> dict:
        file = self.files.get(program["path"])
        is_core = "\\" not in key
        signature = "windows" if is_core else file.get("signature") or "not checked yet"
        cpu_now = program["cpu_now"]
        return {
            **self._about(key, program["name"], program["path"]),
            "path": program["path"],
            "company": file.get("company"),
            "signer": file.get("signer"),
            "signature": signature,
            "microsoft": is_core or (signature == "valid" and is_microsoft(file.get("signer"))),
            "place": place(program["path"]),
            "cpu": round(program["cpu_avg"] or 0, 2),
            "cpu_now": None if cpu_now is None else round(cpu_now, 1),
            "gpu": round(program["gpu_avg"] or 0, 1),
            "gpu_memory_mb": program["gpu_memory"] // MB,
            "ram_mb": program["ram"] // MB,
            "ram_growth_mb": growth,
            "read_kbs": round((program["read_s"] or 0) / 1000),
            "written_kbs": round((program["written_s"] or 0) / 1000),
            "processes": len(program["processes"]),
            "threads": program["threads"],
            "started": program["started"],
            "window": program["window"],
            "user": program["user"],
            "services": sorted({s for one in program["processes"] for s in one["services"]}),
            "startup": starts,
            "first_seen": (self.programs.known.get(key) or {}).get("first"),
            "new": self.programs.is_new(key),
            "close": closing.why_not(key, program),
        }

    def startup_rows(self) -> list[dict]:
        """What may start with Windows: what is on first, and what is not of Microsoft first."""
        now = now_ms()
        order = list(STAGES)
        rows = self.startup.view(self._running())
        for row in rows:
            row["new"] = not row["known_from_start"] and now - row["first"] < 7 * DAY
            row["stage_name"] = t(STAGES[row["stage"]])
            row["kind_name"] = t(KINDS[row["kind"]])
            row["place"] = t(row["place"] or "")
            if row["kind"] == "task" and not row["path"]:
                row["note"] = t("A part of Windows without a file of its own")
        return sorted(
            rows,
            key=lambda row: (
                not row["on"],
                row["microsoft"] is not False,
                -order.index(row["stage"]),
                row["title"].lower(),
            ),
        )

    def status(self) -> dict:
        since = datetime.fromtimestamp(self.programs.since / 1000).astimezone()
        errors = dict(self.errors)
        if self.programs.errors:
            errors["programs"] = f"{self.programs.errors} failed readings"
        return {
            "programs_known_since": since.isoformat(timespec="seconds"),
            "learning": self.programs.learning,
            "files_waiting_for_a_check": len(self.files.queue),
            "helper_cpu_seconds": round(self.child_cpu, 1),
            "errors": errors,
            "startup_checked": self.startup.ts,
            "startup_parts_not_read": self.startup.problems,
        }

    def close(self, program: str) -> dict:
        """Asks the person at the screen whether to close one program.

        program: its key, or a name that only one program has.
        """
        running = self._running()
        names = {
            key: label(key, one["name"], self.files.get(one["path"]))
            for key, one in running.items()
        }
        text = program.strip().lower()
        found = [
            key
            for key, name in names.items()
            if text in (running[key]["name"].lower(), name.lower())
        ]
        if text in running:
            found = [text]
        if len(found) > 1:
            raise closing.CannotClose(
                t(
                    "{0} programs have this name. The exact key is needed: {1}",
                    len(found),
                    ", ".join(found[:5]),
                )
            )
        if not found:
            raise closing.CannotClose(t("This program is not running now"))
        return self.closer.request(found[0], names[found[0]])
