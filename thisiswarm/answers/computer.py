"""Around the sensors: findings, protections, free space, programs, and what starts by itself."""
from __future__ import annotations

import ctypes
import json

from .. import eventlog
from ..lang import unpack
from ..software import DAY, Software, day_start
from ..store import now_ms
from .common import OFFLINE, START_IT, Base, RequestError, iso, number, period, unavailable

FIRST_CHECK = "the first check has not finished yet"
#: what the page gets of every program, and of everything that starts with Windows
PROGRAM_COLUMNS = (
    "key name exe hint path signer company signature microsoft place cpu gpu ram_mb "
    "ram_growth_mb gpu_memory_mb read_kbs written_kbs processes started window "
    "services startup first_seen new close"
).split()
STARTUP_COLUMNS = (
    "title name kind kind_name stage rights on microsoft path signer company "
    "signature file_exists running off_since new delayed once"
).split()

#: how programs can be ordered -> the column that decides
ORDERS = {
    "cpu": "cpu",
    "gpu": "gpu",
    "ram": "ram_mb",
    "gpu_memory": "gpu_memory_mb",
    "disk": "written_kbs",
    "started": "started",
    "new": "first_seen",
}
MOST_DETAILED = 5  # programs that are listed with their processes
MOST_PROCESSES = 20  # of one program

#: the numbers that Windows gives an event
LEVELS = {0: "info", 1: "critical", 2: "error", 3: "warning", 4: "info", 5: "verbose"}
#: what a question about the Windows log asks for -> the condition in the language of Windows
LEVEL_FILTERS = {
    "error": "(Level=1 or Level=2)",
    "warning": "(Level=1 or Level=2 or Level=3)",
    "all": None,
}
LONGEST_MESSAGE = 600  # characters


def _uptime_ms() -> int:
    ticks = ctypes.windll.kernel32.GetTickCount64
    ticks.restype = ctypes.c_ulonglong
    return ticks()


def _is_unsigned(file: dict) -> bool:
    return file["signature"] in ("none", "invalid")


class Computer(Base):
    # -- what went wrong -------------------------------------------------------

    def findings(self, args: dict | None = None) -> dict:
        args = args or {}
        start, end = period(args, 30 * 24 * 60)
        severity = args.get("severity", "warning")
        if severity not in ("info", "warning", "critical"):
            raise RequestError("'severity' must be info, warning or critical")
        limit = int(number(args.get("limit", 50), "limit", 1, 500))
        with self._reader() as r:
            rows, counts = r.findings(start, end, severity, limit, args.get("open_only", False))
        return {
            "from": iso(start),
            "to": iso(end),
            "severity_at_least": severity,
            "counts": {name: counts.get(name, 0) for name in ("critical", "warning", "info")},
            "state_meaning": {
                "open": "not handled yet",
                "over": "ended by itself or was already treated",
                "handled": "a person marked it as handled",
            },
            "log_file": "data/findings.jsonl",
            "findings": [
                {
                    "id": row["id"],
                    "severity": row["severity"],
                    "kind": row["kind"],
                    "title": unpack(row["title"]),
                    "detail": unpack(row["detail"]),
                    "state": row["state"],
                    "note": row["note"],
                    "first": iso(row["first"]),
                    "last": iso(row["last"]),
                    "ts": row["last"],
                    "count": row["count"],
                    "source": row["source"],
                    "evidence": json.loads(row["evidence"] or "{}"),
                }
                for row in rows
            ],
        }

    def windows_log(self, args: dict | None = None) -> dict:
        """The raw Windows log, read when asked."""
        args = args or {}
        name = args.get("log", "system")
        if name not in eventlog.LOGS:
            raise RequestError(f"'log' must be one of: {', '.join(eventlog.LOGS)}")
        start, end = period(args, 24 * 60)
        limit = int(number(args.get("limit", 30), "limit", 1, 200))
        wanted = self._event_filter(
            start, end, args.get("level", "error"), str(args.get("provider") or "")
        )
        try:
            events = eventlog.query(eventlog.LOGS[name], wanted, limit, True, True)
        except OSError as e:
            raise RequestError(f"Windows did not give this log: {e}") from e
        return {
            "log": eventlog.LOGS[name],
            "from": iso(start),
            "to": iso(end),
            "source": "windows_event_log",
            "order": "newest first",
            "events": [self._event(event) for event in events],
        }

    @staticmethod
    def _event_filter(start: int, end: int, level: str, provider: str) -> str:
        """The question in XPath, the language that the Windows log takes."""
        if level not in LEVEL_FILTERS:
            raise RequestError("'level' must be error, warning or all")
        if "'" in provider or len(provider) > 200:
            raise RequestError("'provider' has characters that are not allowed")

        parts = [eventlog.between(start, end)]
        if LEVEL_FILTERS[level]:
            parts.append(LEVEL_FILTERS[level])
        if provider:
            parts.append(f"Provider[@Name='{provider}']")
        return f"*[System[{' and '.join(parts)}]]"

    @staticmethod
    def _event(event: dict) -> dict:
        data = "; ".join(f"{name}={value}" for name, value in event["data"].items())
        return {
            "time": iso(event["ts"]),
            "ts": event["ts"],
            "level": LEVELS.get(event["level"], "info"),
            "provider": event["provider"],
            "id": event["id"],
            "message": (event["message"] or data)[:LONGEST_MESSAGE] or None,
        }

    # -- the state of the PC -----------------------------------------------------

    def system(self, args: dict | None = None) -> dict:
        days = int(number((args or {}).get("days", 30), "days", 1, 400))
        volumes = self.watcher.volumes if self.watcher else []
        return {
            "timestamp": iso(now_ms()),
            "security": self._security(),
            "volumes": {
                "available": bool(volumes),
                "source": "windows_kernel",
                "rows": volumes,
            },
            "data_use": self._data_use(days),
            "windows_started": iso(now_ms() - _uptime_ms()),
        }

    def _security(self) -> dict:
        if not self.watcher:
            return unavailable(OFFLINE)
        if not self.watcher.security:
            return unavailable(FIRST_CHECK)
        found = dict(self.watcher.security)
        checked = found.pop("ts")
        return {"available": True, "checked": iso(checked), "source": "windows", **found}

    def _data_use(self, days: int) -> dict:
        with self._reader() as r:
            rows = r.data_use(days)
        out = {
            "available": bool(rows),
            "source": "windows_data_usage",
            "unit": "bytes",
            "scope": "this PC only, all its connections, as Windows counted them",
            "days": [[row["day"], row["down"], row["up"]] for row in rows],
            "columns": ["day", "received", "sent"],
        }
        usage = self.watcher.usage if self.watcher else {}
        if usage.get("programs"):
            out["checked"] = iso(usage["ts"])
            out["programs_period"] = "the last 7 days"
            out["programs"] = usage["programs"]
        elif usage.get("error"):
            out["reason"] = usage["error"]
        return out

    # -- programs ----------------------------------------------------------------

    def _software(self) -> Software:
        if not self.software:
            raise RequestError(
                f"{OFFLINE}, so nothing is known about the programs that run. {START_IT}"
            )
        return self.software

    def _used(self, name: str) -> dict:
        now = now_ms()
        start = {"today": day_start(now), "week": now - 7 * DAY}[name]
        self.software.programs.save()
        with self._reader() as r:
            used = self.software.used(r, start, now)
        if used["available"]:
            used["from"] = iso(used["from"])
        return used

    def programs(self, args: dict | None = None) -> dict:
        """Who uses the most, and every program that runs."""
        args = args or {}
        software = self._software()
        when = args.get("when", "now")
        if when not in ("now", "today", "week"):
            raise RequestError("'when' must be now, today or week")
        limit = int(number(args.get("limit", 15), "limit", 1, 400))
        sort = args.get("sort", "cpu")
        if sort not in ORDERS:
            raise RequestError(f"'sort' must be one of: {', '.join(ORDERS)}")
        out = {
            "timestamp": iso(now_ms()),
            "source": "windows_kernel",
            "most": software.leaders() if when == "now" else self._used(when),
        }
        if when != "now":
            return out | {
                "meaning": "share: part of everything that all programs used in the period. RAM is"
                " the average while the program ran"
            }
        with self._reader() as r:
            rows = software.rows(r)
        text = str(args.get("program") or "").strip().lower()
        if text:
            rows = self._named(rows, text)
        if args.get("unsigned_only"):
            rows = [row for row in rows if _is_unsigned(row)]
        rows.sort(key=lambda row: -(row[ORDERS[sort]] or 0))
        for row in rows[:limit]:
            row["started"] = iso(row["started"])
            row["first_seen"] = iso(row["first_seen"])
        return out | {
            "total": len(rows),
            "rows": rows[:limit],
            "learning": software.programs.learning,
            "closing": software.closer.view(),
            "notes": "close: null when close_program can ask to close it, otherwise the reason. cpu"
            " and gpu are averages of the last minute; total.cpu_rest is processor time of programs"
            " that opened and closed between two looks (2 seconds apart), and of interrupts;"
            " closed=true: it worked in the last minute and is not running any more; ram is private"
            " memory, as in Task Manager. read and written count files, pipes and devices together."
            " signature 'none' means that nobody can tell who made the file; that alone does not"
            " make it harmful. new: first seen here in the last day",
        }

    def _named(self, rows: list[dict], text: str) -> list[dict]:
        """The programs with this text in their path, name or publisher, the first ones with their
        processes."""
        found = [
            row
            for row in rows
            if text in row["key"]
            or text in row["name"].lower()
            or text in (row["signer"] or "").lower()
        ]
        live = self.software.programs.live or {"programs": {}}
        for row in found[:MOST_DETAILED]:
            running = live["programs"].get(row["key"], {"processes": []})["processes"]
            largest = sorted(running, key=lambda process: -process["ram"])[:MOST_PROCESSES]
            row["process_list"] = [
                {
                    "pid": process["pid"],
                    "parent": process["parent"],
                    "started": iso(process["started"]),
                    "ram_mb": process["ram"] >> 20,
                    "cpu_now": round(process["cpu"] or 0, 1),
                    "services": process["services"],
                }
                for process in largest
            ]
        return found

    # -- what starts by itself ---------------------------------------------------

    def startup(self, args: dict | None = None) -> dict:
        """Who may start together with Windows."""
        args = args or {}
        software = self._software()
        startup = software.startup
        if startup.ts is None:
            return unavailable(software.errors.get("startup") or FIRST_CHECK)
        rows = software.startup_rows()
        counts = self._startup_counts(rows)
        if not args.get("microsoft"):
            rows = [row for row in rows if not row["microsoft"]]
        if args.get("on_only"):
            rows = [row for row in rows if row["on"]]
        return {
            "available": True,
            "checked": iso(startup.ts),
            "source": "windows",
            "counts": counts,
            "parts_not_read": startup.problems,
            "rows": [self._startup_row(row) for row in rows],
            "notes": "on=false: Windows keeps the entry but does not start it. rights: user, admin"
            " (without a question), limited, system, kernel. Tasks that only an administrator may"
            " see are not listed. Nothing here can change an entry: the person does it in Windows'"
            " startup settings",
        }

    @staticmethod
    def _startup_row(row: dict) -> dict:
        times = {name: iso(row.get(name)) for name in ("first", "off_since", "changed")}
        inside = ("known_from_start", "folder")  # only this program needs them
        return {
            name: value
            for name, value in {**row, **times}.items()
            if value is not None and name not in inside
        }

    @staticmethod
    def _startup_counts(rows: list[dict]) -> dict:
        on = [row for row in rows if row["on"]]
        stages = {}
        for stage in ("kernel", "system", "signin"):
            here = [row for row in on if row["stage"] == stage]
            stages[stage] = {
                "on": len(here),
                "not_microsoft": sum(row["microsoft"] is False for row in here),
            }
        return {
            "on": len(on),
            "off": len(rows) - len(on),
            "on_not_microsoft": sum(row["microsoft"] is False for row in on),
            "not_checked_yet": sum(row["microsoft"] is None for row in rows),
            "stages": stages,
            "without_a_valid_signature": sum(_is_unsigned(row) for row in on),
            "file_is_missing": sum(row["file_exists"] is False for row in on),
        }

    # -- the page ----------------------------------------------------------------

    def _software_view(self) -> dict:
        """The page's part.

        Rows are lists under one row of column names, because this is sent every half a minute.
        """
        software = self.software
        startup = software.startup
        with self._reader() as r:
            rows = software.rows(r)
        starts = software.startup_rows() if startup.ts else []
        return {
            "available": bool(rows),
            "reason": None if rows else "the programs are still being read",
            "learning": software.programs.learning,
            "known_since": iso(software.programs.since),
            "files_waiting": len(software.files.queue),
            "today": self._used("today"),
            "week": self._used("week"),
            "programs": {
                "columns": PROGRAM_COLUMNS,
                "rows": [[row[column] for column in PROGRAM_COLUMNS] for row in rows],
            },
            "startup": {
                "available": startup.ts is not None,
                "checked": iso(startup.ts),
                "counts": self._startup_counts(starts),
                "parts_not_read": startup.problems,
                "columns": STARTUP_COLUMNS,
                "rows": [
                    [row.get(column) for column in STARTUP_COLUMNS]
                    for row in starts
                    if not row["microsoft"]
                ],
                # What Microsoft made is only counted and named: it is long, and rarely the
                # question.
                "microsoft": [
                    [row["title"], row["kind"], row["stage"], row["on"], row["running"]]
                    for row in starts
                    if row["microsoft"]
                ],
            },
        }
