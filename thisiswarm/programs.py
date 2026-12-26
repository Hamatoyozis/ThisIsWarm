"""Which programs run on this PC, what each one uses, and since when it is known here.

A program is one file, with all its processes together. Everything comes from tables that Windows
keeps anyway. A process is held open only with the right to ask for its times, so that what it used
up to its end is counted too: nothing is injected, changed or closed. Command lines and window
titles are not read, because they can hold passwords, addresses and names of documents.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import Counter, deque
from dataclasses import dataclass
from typing import NamedTuple

from . import files, sensors
from .lang import N
from .processes import (
    GpuUse,
    busy_time,
    engine_kind,
    filetime_ms,
    hold,
    last_use,
    process_path,
    release,
    windows,
)
from .store import Store, now_ms
from .system import clean

log = logging.getLogger("thisiswarm.programs")

HOUR, DAY = 3_600_000, 86_400_000  # ms
PAUSE = 60_000  # ms; a program that did not run for this long may have been updated
TICKS = 10**7  # Windows counts processor time in units of 100 ns
MB = 1 << 20

#: parts of Windows' core that have no program file
CORE = {
    "system": N("The Windows kernel"),
    "registry": N("The Windows registry"),
    "memory compression": N("Windows compressed memory"),
    "secure system": N("Isolated part of Windows"),
    "vmmem": N("Memory of a virtual machine"),
}
#: processor time that no program in the table explains: programs that opened and closed between two
#: looks, and interrupts
REST = "(rest)"


def hour_start(ms: int) -> int:
    """When an hour began on the clock of this PC.

    Not every time zone is whole hours away from UTC, and a day must begin with a new hour.
    """
    offset = time.localtime(ms / 1000).tm_gmtoff * 1000
    return ms - (ms + offset) % HOUR


_VERSION = re.compile(r"\d+(?:\.\d+)+")
_HASH = re.compile(r"(?<![0-9a-z])[0-9a-f]{8,}(?![0-9a-z])")


def stable(path: str) -> str:
    """One name for a program across its updates.

    A folder whose name is only a version, or is random, becomes *.
    """
    *folders, name = path.lower().split("\\")
    for i, folder in enumerate(folders):
        is_random = i > 0 and folders[i - 1] == "temp"
        folders[i] = "*" if is_random else _HASH.sub("*", _VERSION.sub("*", folder))
    return "\\".join([*folders, name])


def place(path: str | None) -> str | None:
    """'temp' or 'downloads' when the program sits where any program may put a file, or None."""
    path = (path or "").lower()
    if "\\temp\\" in path or "\\tmp\\" in path:
        return "temp"
    return "downloads" if "\\downloads\\" in path else None


# -- what is known about program files -------------------------------------------


class Files:
    """What is known about program files.

    Checking a signature reads the whole file, so each file is checked once until it changes.
    """

    UNREADABLE = {
        **{"exists": True, "size": None, "mtime": None},
        **{"signature": "unreadable", "signer": None},
    }

    def __init__(self, store: Store) -> None:
        self.store = store
        with store.lock:
            rows = store.con.execute("SELECT path, data FROM files").fetchall()
        self.known = {row["path"]: json.loads(row["data"]) for row in rows}
        self.queue: deque[str] = deque()
        self._queued: set[str] = set()

    def get(self, path: str | None) -> dict:
        return self.known.get((path or "").lower(), {})

    def want(self, path: str | None, soon: bool = False) -> None:
        """Ask for a check, when the file is new here or was changed since.

        soon: before those that only wait in the startup list.
        """
        key = (path or "").lower()
        if not key or key in self._queued or not self._has_changed(path):
            return
        self._queued.add(key)
        if soon:
            self.queue.appendleft(path)
        else:
            self.queue.append(path)

    def _has_changed(self, path: str) -> bool:
        known = self.get(path)
        if not known.get("exists"):
            return True
        try:
            now = os.stat(path)
        except (OSError, ValueError):
            return True
        return (now.st_size, int(now.st_mtime)) != (known["size"], known["mtime"])

    def check(self, path: str) -> dict:
        key = path.lower()
        try:
            about = files.describe(path)
        except (OSError, ValueError):
            log.exception("a program file could not be checked")
            about = dict(self.UNREADABLE)
        self.known[key] = about
        self._queued.discard(key)
        self.store.execute(
            "INSERT OR REPLACE INTO files VALUES (?,?,?)",
            (key, now_ms(), json.dumps(about, ensure_ascii=False)),
        )
        return about

    def check_next(self) -> bool:
        """Checks the file that waits longest. False when none waits."""
        if not self.queue:
            return False
        self.check(self.queue.popleft())
        return True


# -- the programs ------------------------------------------------------------------


class Process(NamedTuple):
    """A row of sensors.Processes.scan. Times are in 100 ns, sizes in bytes."""

    pid: int
    created: int
    cpu: int
    name: str
    working_set: int
    parent: int
    threads: int
    handles: int
    session: int  # 0: the one of the services, which nobody sees
    ram: int  # private memory, as in Task Manager
    read: int
    written: int


class Used(NamedTuple):
    cpu: int = 0  # in 100 ns
    read: int = 0  # bytes; files, pipes and devices together
    written: int = 0

    def since(self, before: Used) -> Used:
        return Used(*(max(0, now - then) for now, then in zip(self, before)))

    def plus(self, more: Used) -> Used:
        return Used(*(a + b for a, b in zip(self, more)))


@dataclass
class Running:
    """What is kept about a process from one look to the next."""

    name: str
    program: str  # its key
    path: str | None
    handle: int | None  # to ask what it used up to its end
    used: Used  # since it was created
    last: Used  # since the last look


class Look(NamedTuple):
    """What was used between two looks at the table."""

    seconds: float
    used: dict[str, Used]  # by program, also of processes that ended
    gpu: dict[str, float]  # by program, in percent
    gpu_total: float
    worked: int | None  # the whole processor, in 100 ns


@dataclass
class HourOfUse:
    """What a program used within one hour, in sums that can be added to those in the history."""

    seconds: float = 0.0  # that it ran
    cpu: int = 0  # in 100 ns
    ram: float = 0.0  # bytes times seconds
    ram_max: int = 0
    gpu: float = 0.0  # percent times seconds
    read: int = 0
    written: int = 0

    def add(self, used: Used) -> None:
        self.cpu += used.cpu
        self.read += used.read
        self.written += used.written


_ADD_USE = """
    INSERT INTO program_use VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(hour, program) DO UPDATE SET
      seconds=seconds+excluded.seconds, cpu_s=cpu_s+excluded.cpu_s,
      ram_mbs=ram_mbs+excluded.ram_mbs, ram_max=max(ram_max, excluded.ram_max),
      gpu_ps=gpu_ps+excluded.gpu_ps, read=read+excluded.read, written=written+excluded.written
"""


class Programs(threading.Thread):
    """Reads the process table every two seconds, and keeps what each program used per hour.

    Two seconds, because of programs that open and close at once: with a slower look more of the
    processor's work has no known owner, and a faster one finds hardly more.
    """

    SAMPLE_S, SAVE_S = 2, 300
    AVERAGE_OF = 30  # looks: what is shown is the average of the last minute
    LATE_S = 10  # a look that comes later than this comes after the PC slept
    MOST_COUNTED_S = 60  # nobody knows how much of a longer time the PC slept
    LEARN = DAY

    def __init__(self, cfg: dict, store: Store, known: Files) -> None:
        super().__init__(name="programs", daemon=True)
        self.cfg = cfg
        self.store = store
        self.files = known
        self.stop_event = threading.Event()
        self.live: dict | None = None  # replaced whole on every sample
        self.services: dict[str, dict] = {}
        self.errors = 0
        self.gpu_reason: str | None = None
        self._scanner = sensors.Processes()
        self._cpus = os.cpu_count() or 1
        self._running: dict[tuple[int, int], Running] = {}  # by its id and when it was created
        self._at: float | None = None  # when the last look was
        self._busy: int | None = None
        self._window: deque[Look] = deque(maxlen=self.AVERAGE_OF)
        self._use: dict[tuple[int, str], HourOfUse] = {}  # by hour and program, until save()
        self._use_lock = threading.Lock()  # save() is also called when somebody asks
        with store.lock:
            rows = store.con.execute("SELECT * FROM programs").fetchall()
        self.known = {row["key"]: dict(row) for row in rows}
        since = store.meta("programs_since")
        if not since:
            since = str(now_ms())
            store.set_meta("programs_since", since)
        self.since = int(since)

    @property
    def learning(self) -> bool:
        """In the first day every program is new here, so 'new' means nothing yet."""
        return now_ms() < self.since + self.LEARN

    def is_new(self, key: str, within: int = DAY) -> bool:
        first = (self.known.get(key) or {}).get("first", 0)
        return first >= self.since + self.LEARN and now_ms() - first < within

    def run(self) -> None:
        gpu = GpuUse()
        self.gpu_reason = gpu.reason
        save_at = time.monotonic() + 60
        while True:
            try:
                shown = {pid for _, pid in windows()}
                rows = self._scanner.scan()
                self.sample(rows, gpu.read(), time.monotonic(), shown, busy_time())
                if time.monotonic() >= save_at:
                    self.save()
                    save_at = time.monotonic() + self.SAVE_S
            except Exception:
                self.errors += 1
                if self.errors <= 20 or self.errors % 1000 == 0:
                    log.exception("reading the programs failed (%d so far)", self.errors)
            if self.stop_event.wait(self.SAMPLE_S):
                break
        gpu.close()
        for process in self._running.values():
            if process.handle:
                release(process.handle)
        self._running = {}

    def stop(self) -> None:
        self.stop_event.set()
        if self.ident:
            self.join(timeout=10)
        self.save()

    # -- one look ----------------------------------------------------------------

    def sample(
        self,
        rows: list[tuple],
        gpu: dict[int, dict],
        at: float,
        shown: set[int] = frozenset(),
        busy: int | None = None,
    ) -> None:
        """One look at the table.

        rows: what sensors.Processes.scan gives. gpu: what GpuUse.read gives. at: the time, in
        seconds of a clock that is never set. shown: the processes that have a window. busy: what
        busy_time gives.
        """
        if not rows:
            raise OSError("Windows did not give the table of processes")
        now = now_ms()
        seconds = at - self._at if self._at is not None else 0.0
        worked = None if busy is None or self._busy is None else busy - self._busy
        is_late = seconds > self.LATE_S
        processes = [Process._make(row) for row in rows]
        self._follow(processes)
        used = self._ended(processes)
        for process in processes:
            running = self._running[process.pid, process.created]
            used[running.program] = used.get(running.program, Used()).plus(running.last)
        programs = self._group(processes, gpu, shown, 0.0 if is_late else seconds, now)
        engine, gpu_total = self._busiest_engine(programs)
        look = Look(
            seconds,
            {key: use for key, use in used.items() if any(use)},
            {key: program["gpu_now"] for key, program in programs.items() if program["gpu_now"]},
            gpu_total,
            worked,
        )
        if seconds:
            self._count(look, programs, now)
        if is_late:
            # A load over the time of a sleep is close to 0 and says nothing.
            self._window.clear()
        elif seconds:
            self._window.append(look)
        self._at = at
        self._busy = busy
        self.live = {
            "ts": now,
            "programs": programs,
            "processes": len(processes),
            "threads": sum(process.threads for process in processes),
            "gpu_busiest_part": engine_kind(engine) if engine else None,
            **self._averages(programs),
        }

    def _follow(self, processes: list[Process]) -> None:
        """Updates what is kept about every process."""
        for process in processes:
            identity = process.pid, process.created
            used = Used(process.cpu, process.read, process.written)
            running = self._running.get(identity)
            if running:
                running.last = used.since(running.used)
                running.used = used
                continue
            path = process_path(process.pid)
            if not path or "\\" not in path:
                path = None
            # It started since the last look, so all that it used is new. At the very first look
            # nobody knows when it used that.
            last = used if self._at is not None else Used()
            name = clean(process.name)
            program = stable(path) if path else name.lower()
            self._running[identity] = Running(name, program, path, hold(process.pid), used, last)

    def _ended(self, processes: list[Process]) -> dict[str, Used]:
        """What the processes that ended since the last look had used after it, by program."""
        still_here = {(process.pid, process.created) for process in processes}
        used: dict[str, Used] = {}
        for identity in self._running.keys() - still_here:
            running = self._running.pop(identity)
            total = last_use(running.handle) if running.handle else None
            if total:
                more = Used._make(total).since(running.used)
                used[running.program] = used.get(running.program, Used()).plus(more)
        return used

    def _group(
        self,
        processes: list[Process],
        gpu: dict[int, dict],
        shown: set[int],
        seconds: float,
        now: int,
    ) -> dict[str, dict]:
        """The programs that run, by key, with what their processes hold together."""
        services_in = self._services_in_processes()
        programs: dict[str, dict] = {}
        for process in processes:
            running = self._running[process.pid, process.created]
            program = programs.get(running.program)
            if program is None:
                program = programs[running.program] = _new_program(running)
                self._meet(running.program, running.name, running.path, now)
            started = filetime_ms(process.created)
            if started:
                program["started"] = min(started, program["started"] or started)
            if started and started >= program["newest"]:
                # after an update, the newest file is the one to show
                program["newest"] = started
                program["path"] = running.path or program["path"]
            if card := gpu.get(process.pid):
                program["gpu"].update(card["engines"])  # adds
                program["gpu_memory"] += card["memory"]
            program["ram"] += process.ram
            program["threads"] += process.threads
            program["handles"] += process.handles
            program["window"] |= process.pid in shown
            program["user"] |= process.session > 0
            program["processes"].append(
                {
                    "pid": process.pid,
                    "parent": process.parent,
                    "started": started,
                    "ram": process.ram,
                    "cpu": self._percent(running.last.cpu, seconds),
                    "threads": process.threads,
                    "services": services_in.get(process.pid, []),
                }
            )
        return programs

    def _services_in_processes(self) -> dict[int, list[str]]:
        titles: dict[int, list[str]] = {}
        for service in self.services.values():
            if service["pid"]:
                titles.setdefault(service["pid"], []).append(service["title"] or service["name"])
        return titles

    @staticmethod
    def _busiest_engine(programs: dict[str, dict]) -> tuple[str | None, float]:
        """The engine that all the programs together use most, and its load in percent.

        Also says how much each program uses of its own busiest engine. A sum may pass 100 by a
        little, because Windows does not read all the counters in the same moment.
        """
        engines = Counter()
        for program in programs.values():
            engines.update(program["gpu"])
            program["gpu_now"] = min(100.0, max(program["gpu"].values(), default=0.0))
        engine = max(engines, key=engines.get, default=None)
        return engine, min(100.0, engines[engine])

    def _percent(self, ticks: int, seconds: float) -> float | None:
        """A part of all that the processor could have done in this time."""
        return 100 * ticks / (seconds * TICKS * self._cpus) if seconds else None

    def _averages(self, programs: dict[str, dict]) -> dict:
        """Puts the averages of the last minute into every program, and returns those of the PC.

        They are of the whole minute, also for a program that ran in only a part of it. Everything
        is None until there are two looks.
        """
        seconds = sum(look.seconds for look in self._window)
        cpu, read, written, gpu = Counter(), Counter(), Counter(), Counter()
        for look in self._window:
            for key, used in look.used.items():
                cpu[key] += used.cpu
                read[key] += used.read
                written[key] += used.written
            for key, percent in look.gpu.items():
                gpu[key] += percent * look.seconds
        last = self._window[-1] if self._window else Look(0.0, {}, {}, 0.0, None)
        for key, program in programs.items():
            program["cpu_now"] = self._percent(last.used.get(key, Used()).cpu, last.seconds)
            program["cpu_avg"] = self._percent(cpu[key], seconds)
            program["gpu_avg"] = gpu[key] / seconds if seconds else None
            program["read_s"] = read[key] / seconds if seconds else None
            program["written_s"] = written[key] / seconds if seconds else None

        whole = [look for look in self._window if look.worked is not None]
        busy = self._percent(
            sum(look.worked for look in whole), sum(look.seconds for look in whole)
        )
        gpu_total = sum(look.gpu_total * look.seconds for look in self._window)
        return {
            "measured_seconds": seconds,
            "busy": None if busy is None else min(100.0, busy),
            "gpu": gpu_total / seconds if seconds else None,
            # what worked in the last minute, and is gone
            "closed": {
                key: self._percent(ticks, seconds)
                for key, ticks in cpu.items()
                if ticks and key not in programs
            },
        }

    # -- the history ---------------------------------------------------------------

    def _count(self, look: Look, programs: dict[str, dict], now: int) -> None:
        """Adds a look to the sums of this hour."""
        hour = hour_start(now)
        seconds = min(look.seconds, self.MOST_COUNTED_S)
        if look.worked is not None:
            self._meet(REST, REST, None, now)
        with self._use_lock:
            for key, program in programs.items():
                use = self._use.setdefault((hour, key), HourOfUse())
                use.seconds += seconds
                use.ram += program["ram"] * seconds
                use.ram_max = max(use.ram_max, program["ram"])
                use.gpu += program["gpu_now"] * seconds
            for key, used in look.used.items():
                self._use.setdefault((hour, key), HourOfUse()).add(used)
            if look.worked is not None:
                explained = sum(used.cpu for used in look.used.values())
                rest = self._use.setdefault((hour, REST), HourOfUse())
                rest.cpu += max(0, look.worked - explained)

    def _meet(self, key: str, name: str, path: str | None, now: int) -> None:
        """Remembers that a program runs, and asks for its file when that may be another one."""
        known = self.known.get(key)
        if known is None:
            row = {"key": key, "name": name, "path": path, "first": now, "last": now}
            number = self.store.execute(
                "INSERT INTO programs(key,name,path,first,last) VALUES (?,?,?,?,?)",
                tuple(row.values()),
            )
            self.known[key] = {"id": number, **row}
            self.files.want(path, soon=True)
            return
        has_paused = now - known["last"] > PAUSE
        known["last"] = now
        if path and (known["path"] != path or has_paused or not self.files.get(path)):
            known["path"] = path
            self.files.want(path, soon=True)

    def save(self) -> None:
        """Adds what was used since the last save.

        All columns are sums, so a restart in the middle of an hour loses nothing.
        """
        with self._use_lock:
            use = self._use
            self._use = {}
        rows = [
            (
                hour,
                self.known[key]["id"],
                round(one.seconds, 1),
                round(one.cpu / TICKS, 2),
                round(one.ram / MB),
                round(one.ram_max / MB),
                round(one.gpu, 1),
                one.read,
                one.written,
            )
            for (hour, key), one in use.items()
            if key in self.known
        ]
        running = [self.known[key] for key in (self.live["programs"] if self.live else ())]
        with self.store.lock:
            self.store.con.executemany(_ADD_USE, rows)
            self.store.con.executemany(
                "UPDATE programs SET last=?, path=? WHERE id=?",
                [(known["last"], known["path"], known["id"]) for known in running],
            )
            self.store.con.commit()


def _new_program(running: Running) -> dict:
    return {
        "key": running.program,
        "name": running.name,
        "path": running.path,
        "ram": 0,
        "threads": 0,
        "handles": 0,
        "gpu": Counter(),  # by engine of a card
        "gpu_memory": 0,
        "started": None,
        "newest": 0,
        "window": False,
        "user": False,
        "processes": [],
    }
