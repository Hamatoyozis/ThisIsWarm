"""The history, in SQLite: what is kept, and the one writer. history.py reads it.

  samples      every reading, kept a few days
  minutes      lowest, average and highest per minute, kept for months
  peaks        the hottest moment of every 10 minutes, with the busiest programs at that time
  extras       lowest, average and highest per minute of the other sensors (motherboard, fans,
               voltages), by channel number
  temps        every temperature of those sensors every 5 seconds, and at every sample during a job,
               kept a few days
  channels     which sensor each channel number is
  cpu_source   when the CPU readings moved to another source
  jobs         named periods that somebody marked, with a summary that is saved when the job ends
  alerts       when each alert began, when it ended and how far it went
  findings     what went wrong on this PC: one row for each problem, with its evidence
  data_use     bytes received and sent per day
  programs     every program that was seen running, and when it was seen first
  program_use  what each program used per hour: seconds it ran, CPU seconds, megabytes times
               seconds, GPU percent times seconds, bytes
  files        who made each program file, so that a signature is checked once
  startup      everything that may start with Windows, and when it appeared here
  meta         small values of the program itself, such as how far the Windows log was read
"""
from __future__ import annotations

import itertools
import json
import logging
import sqlite3
import threading
import time
from collections import defaultdict
from pathlib import Path

log = logging.getLogger("thisiswarm.store")

#: metric -> (unit, source, description). A new one needs only a line here, also when there is a
#: history already: its tables get the new columns. "cpu_sensors" and "gpu_sensors" are replaced by
#: the source that was used.
METRICS: dict[str, tuple[str, str, str]] = {
    "cpu_temp_max": (
        "°C",
        "cpu_sensors",
        "temperature of the hottest CPU core, or of the whole chip on a CPU that gives no"
        " temperature per core (AMD Ryzen)",
    ),
    "cpu_temp_avg": (
        "°C",
        "cpu_sensors",
        "average temperature of all CPU cores, on a CPU that gives one per core",
    ),
    "cpu_power": ("W", "cpu_sensors", "CPU package power (the CPU alone, not the whole PC)"),
    "cpu_clock": ("MHz", "cpu_sensors", "CPU clock"),
    "cpu_vid": ("V", "cpu_sensors", "voltage the CPU requests (VID), not a measured voltage"),
    "cpu_load": ("%", "windows_kernel", "total CPU load over all threads"),
    "gpu_temp": ("°C", "gpu_sensors", "GPU temperature of the main graphics card"),
    "gpu_load": ("%", "gpu_sensors", "GPU load"),
    "gpu_power": ("W", "gpu_sensors", "graphics card power"),
    "gpu_clock": ("MHz", "gpu_sensors", "GPU clock"),
    "gpu_fan": ("%", "gpu_sensors", "GPU fan speed"),
    "mem_used": ("MB", "windows_kernel", "memory in use"),
    "disk0_temp": ("°C", "windows_storage_ioctl", "temperature of physical disk 0"),
    "disk1_temp": ("°C", "windows_storage_ioctl", "temperature of physical disk 1"),
    "disk2_temp": ("°C", "windows_storage_ioctl", "temperature of physical disk 2"),
    "disk3_temp": ("°C", "windows_storage_ioctl", "temperature of physical disk 3"),
}
NAMES = list(METRICS)

# in milliseconds, like every time in the history
MINUTE = 60_000
DAY = 1440 * MINUTE
PEAK_EVERY = 10 * MINUTE
TEMPS_EVERY = 5000
FAST_FOR = 360 * MINUTE  # a job that somebody forgot to end does not fill the disk

SAMPLE_COLUMNS = {name: "REAL" for name in NAMES}
MINUTE_COLUMNS = {f"{name}_{part}": "REAL" for name in NAMES for part in ("min", "avg", "max")}


def _columns(columns: dict[str, str]) -> str:
    return ", ".join(f"{name} {kind}" for name, kind in columns.items())


VERSION = 1  # of the tables; a higher number in the file is from a newer program
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS samples(
  ts INTEGER PRIMARY KEY, {_columns(SAMPLE_COLUMNS)}, cores TEXT);
CREATE TABLE IF NOT EXISTS minutes(
  ts INTEGER PRIMARY KEY, n INTEGER NOT NULL, {_columns(MINUTE_COLUMNS)}, cores TEXT);
CREATE TABLE IF NOT EXISTS peaks(
  kind TEXT, bucket INTEGER, ts INTEGER, value REAL, detail TEXT, PRIMARY KEY(kind, bucket));
CREATE TABLE IF NOT EXISTS extras(ts INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS temps(ts INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS channels(
  id INTEGER PRIMARY KEY, key TEXT UNIQUE, name TEXT, type TEXT, unit TEXT, hardware TEXT,
  hardware_type TEXT);
CREATE TABLE IF NOT EXISTS cpu_source(ts INTEGER PRIMARY KEY, source TEXT);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, note TEXT, started INTEGER NOT NULL, ended INTEGER,
  summary TEXT);
CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY, rule TEXT, title TEXT, severity TEXT, metric TEXT, threshold REAL,
  started INTEGER, ended INTEGER, worst REAL, notified INTEGER DEFAULT 0, detail TEXT);
CREATE INDEX IF NOT EXISTS alerts_started ON alerts(started);
CREATE TABLE IF NOT EXISTS findings(
  id INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL, kind TEXT NOT NULL, severity TEXT NOT NULL,
  title TEXT NOT NULL, detail TEXT, source TEXT, first INTEGER NOT NULL, last INTEGER NOT NULL,
  count INTEGER, evidence TEXT, state TEXT NOT NULL, note TEXT);
CREATE INDEX IF NOT EXISTS findings_by_last ON findings(last);
CREATE TABLE IF NOT EXISTS data_use(day TEXT PRIMARY KEY, down INTEGER, up INTEGER);
CREATE TABLE IF NOT EXISTS programs(
  id INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL, name TEXT, path TEXT, first INTEGER,
  last INTEGER);
CREATE TABLE IF NOT EXISTS program_use(
  hour INTEGER, program INTEGER, seconds REAL, cpu_s REAL, ram_mbs REAL, ram_max REAL, gpu_ps REAL,
  read INTEGER, written INTEGER, PRIMARY KEY(hour, program)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, checked INTEGER, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS startup(
  key TEXT PRIMARY KEY, first INTEGER, last INTEGER, enabled INTEGER, gone INTEGER, changed INTEGER,
  data TEXT);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""

#: what is deleted when it is older than a setting: (table, which rows, the setting in days)
OLD = (
    ("samples", "ts<?", "keep_raw_days"),
    ("temps", "ts<?", "keep_raw_days"),
    ("minutes", "ts<?", "keep_minute_days"),
    ("extras", "ts<?", "keep_minute_days"),
    ("peaks", "kind IN ('cpu', 'gpu') AND bucket<?", "keep_minute_days"),
    ("alerts", "ended IS NOT NULL AND started<?", "keep_alert_days"),
    ("data_use", "day<date(? / 1000, 'unixepoch', 'localtime')", "keep_alert_days"),
    ("program_use", "hour<?", "keep_program_days"),
)
#: what is remembered about the hottest moment, beside its programs
PEAK_DETAIL = (
    *("cpu_temp_max", "cpu_power", "cpu_load", "cpu_clock"),
    *("gpu_temp", "gpu_load", "gpu_power"),
)


class StoreError(RuntimeError):
    """The history cannot be used, in words for a person."""


def now_ms() -> int:
    return int(time.time() * 1000)


def as_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def connect(path: Path, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    else:
        con = sqlite3.connect(path, timeout=5, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def core_stats(rows: list[tuple[list, list | None, list | None]]) -> list[dict]:
    """min, average and max per core. Each row is (averages, lowest, highest), with one value per
    core; None for the last two when the row is a single reading."""

    def values(part: int, core: int) -> list[float]:
        lists = [row[part] for row in rows if row[part]]
        return [each[core] for each in lists if core < len(each) and each[core] is not None]

    out = []
    for core in range(max((len(row[0]) for row in rows), default=0)):
        averages = values(0, core)
        out.append(
            {
                "core": core,
                "min": min(values(1, core) or averages, default=None),
                "avg": round(sum(averages) / len(averages), 1) if averages else None,
                "max": max(values(2, core) or averages, default=None),
            }
        )
    return out


def _insert(table: str, columns: list[str]) -> str:
    marks = ",".join("?" * len(columns))
    return f"INSERT OR REPLACE INTO {table}({','.join(columns)}) VALUES ({marks})"


class Store:
    """The writer. One per running monitor."""

    _INSERT_SAMPLE = _insert("samples", ["ts", *SAMPLE_COLUMNS, "cores"])
    _INSERT_MINUTE = _insert("minutes", ["ts", "n", *MINUTE_COLUMNS, "cores"])

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = threading.RLock()
        self.con = self._open()
        self._pending: list[tuple] = []  # samples and temperatures on their way to the disk
        self._temps: list[tuple] = []
        self._last_temps = 0
        self._minute: list[dict] = []  # the samples of the minute that is not finished yet
        self._peaks: dict[str, dict] = {}
        self._dirty: set[str] = set()  # peaks that changed since they were written
        self._channels: dict[str, int] = {}
        self._digits: dict[int, int] = {}  # of the average of a channel
        for row in self.con.execute("SELECT id, key, unit FROM channels"):
            self._know_channel(row["id"], row["key"], row["unit"])
        #: jobs in progress; each keeps its own hottest moment, so a short job is answered exactly
        self.open_jobs = {
            row["id"] for row in self.con.execute("SELECT id FROM jobs WHERE ended IS NULL")
        }
        self.fast_until = now_ms() + FAST_FOR if self.open_jobs else 0
        row = self.con.execute("SELECT source FROM cpu_source ORDER BY ts DESC LIMIT 1").fetchone()
        self._cpu_source = row["source"] if row else None
        self._finish_minutes()

    # -- the file -----------------------------------------------------------

    def _open(self) -> sqlite3.Connection:
        """A damaged file is put aside, and a new history begins: the current readings matter more
        than a program that does not start."""
        try:
            return self._prepare()
        except sqlite3.DatabaseError as e:
            if e.sqlite_errorcode & 0xFF not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
                raise
            aside = self.path.with_name(f"{self.path.stem}-damaged-{now_ms()}{self.path.suffix}")
            log.error("the history is damaged (%s). It is now %s, and a new one begins", e, aside)
        self.path.replace(aside)
        for end in ("-wal", "-shm"):
            self.path.with_name(self.path.name + end).unlink(missing_ok=True)
        return self._prepare()

    def _prepare(self) -> sqlite3.Connection:
        con = connect(self.path)
        try:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version > VERSION:
                raise StoreError(
                    f"{self.path} was written by a newer version of ThisIsWarm. Update this one,"
                    " or move that file to another place to begin a new history"
                )
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            con.executescript(SCHEMA)
            for table, columns in (("samples", SAMPLE_COLUMNS), ("minutes", MINUTE_COLUMNS)):
                there = {row["name"] for row in con.execute(f"PRAGMA table_info({table})")}
                for name in columns.keys() - there:
                    con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {columns[name]}")
            con.execute(f"PRAGMA user_version={VERSION}")
            con.commit()
        except BaseException:
            con.close()
            raise
        return con

    def _finish_minutes(self) -> None:
        """Closes the minutes that the last run left open: after a crash or a power cut the samples
        are there, and their minute is not. A minute that is still going on is continued."""
        last = self.con.execute("SELECT max(ts) FROM minutes").fetchone()[0] or 0
        samples = self.con.execute("SELECT * FROM samples WHERE ts>=? ORDER BY ts", (last,))
        this_minute = now_ms() // MINUTE
        for minute, rows in itertools.groupby(samples, lambda row: row["ts"] // MINUTE):
            start = minute * MINUTE
            temps = {}
            if not self.con.execute("SELECT 1 FROM extras WHERE ts=?", (start,)).fetchone():
                stored = self.con.execute(
                    "SELECT ts, data FROM temps WHERE ts>=? AND ts<?", (start, start + MINUTE)
                )
                temps = {row["ts"]: json.loads(row["data"]) for row in stored}
            self._minute = [
                {
                    **dict(row),
                    "cores": json.loads(row["cores"]) if row["cores"] else None,
                    "channels": {int(c): v for c, v in temps.get(row["ts"], {}).items()},
                }
                for row in rows
            ]
            if minute != this_minute:
                self._close_minute()
        self.con.commit()

    # -- readings -----------------------------------------------------------

    def add(self, sample: dict) -> None:
        """Keeps one sample.

        sample: ts, the values of the metrics, cores {t, l, c}, top (the busiest programs),
        extras (the other sensors), cpu_source.
        """
        ts = sample["ts"]
        with self.lock:
            self._note_source(sample.get("cpu_source"), ts)
            cores = sample.get("cores")
            self._pending.append(
                (ts, *(sample.get(name) for name in NAMES), as_json(cores) if cores else None)
            )
            extras = [x for x in sample.get("extras") or [] if x["value"] is not None]
            self._keep_temps(ts, [x for x in extras if x["type"] == "Temperature"])
            if self._minute and self._minute[0]["ts"] // MINUTE != ts // MINUTE:
                self._close_minute()
            channels = {self._channel(x): x["value"] for x in extras}
            self._minute.append({**sample, "channels": channels})
            bucket = ts // PEAK_EVERY * PEAK_EVERY
            self._peak("cpu", "cpu_temp_max", sample, bucket)
            self._peak("gpu", "gpu_temp", sample, bucket)
            for job in self.open_jobs:
                self._peak(f"job:{job}", "cpu_temp_max", sample, 0)

    def _note_source(self, source: str | None, ts: int) -> None:
        if source and source != self._cpu_source:
            self._cpu_source = source
            self.con.execute(_insert("cpu_source", ["ts", "source"]), (ts, source))

    def _keep_temps(self, ts: int, sensors: list[dict]) -> None:
        # half a second early is on time; a last time in the future means that the clock moved back
        waited = ts - self._last_temps
        is_due = not 0 <= waited < TEMPS_EVERY - 500
        is_fast = self.open_jobs and ts < self.fast_until
        if sensors and (is_due or is_fast):
            self._temps.append((ts, as_json({self._channel(x): x["value"] for x in sensors})))
            self._last_temps = ts

    def _know_channel(self, number: int, key: str, unit: str) -> int:
        self._channels[key] = number
        self._digits[number] = 3 if unit == "V" else 1
        return number

    def _channel(self, sensor: dict) -> int:
        known = self._channels.get(sensor["key"])
        if known is not None:
            return known
        fields = ("key", "name", "type", "unit", "hardware", "hardware_type")
        row = self.con.execute(
            f"INSERT INTO channels({','.join(fields)}) VALUES (?,?,?,?,?,?)",
            [sensor[field] for field in fields],
        )
        return self._know_channel(row.lastrowid, sensor["key"], sensor["unit"])

    def _peak(self, kind: str, metric: str, sample: dict, bucket: int) -> None:
        value = sample.get(metric)
        if value is None:
            return
        peak = self._peaks.get(kind)
        if peak is None or peak["bucket"] != bucket:
            self._write_peak(kind)
            row = self.con.execute(
                "SELECT value FROM peaks WHERE kind=? AND bucket=?", (kind, bucket)
            ).fetchone()
            peak = {"bucket": bucket, "value": row["value"] if row else float("-inf")}
            self._peaks[kind] = peak
        if value <= peak["value"]:
            return
        detail = {name: sample.get(name) for name in PEAK_DETAIL}
        hottest = self._hottest_core(sample)
        if kind != "gpu" and hottest is not None:
            detail["core"] = hottest
        detail["top"] = sample.get("top") or []
        peak.update(ts=sample["ts"], value=value, detail=detail)
        self._dirty.add(kind)

    @staticmethod
    def _hottest_core(sample: dict) -> str | int | None:
        """Its label, or its number where the labels are only numbers."""
        temps = (sample.get("cores") or {}).get("t") or []
        known = [core for core, temp in enumerate(temps) if temp is not None]
        if not known:
            return None
        hottest = max(known, key=lambda core: temps[core])
        labels = sample.get("core_labels") or []
        if hottest < len(labels) and not labels[hottest].isdigit():
            return labels[hottest]
        return hottest

    def _write_peak(self, kind: str) -> None:
        if kind in self._dirty:
            peak = self._peaks[kind]
            self.con.execute(
                _insert("peaks", ["kind", "bucket", "ts", "value", "detail"]),
                (kind, peak["bucket"], peak["ts"], peak["value"], as_json(peak["detail"])),
            )
            self._dirty.discard(kind)

    def _close_minute(self) -> None:
        rows, self._minute = self._minute, []
        minute = rows[0]["ts"] // MINUTE * MINUTE
        values: list = [minute, len(rows)]
        for name in NAMES:
            known = [row[name] for row in rows if row.get(name) is not None]
            mean = round(sum(known) / len(known), 2) if known else None
            values += [min(known, default=None), mean, max(known, default=None)]
        temps = [row["cores"]["t"] for row in rows if row.get("cores")]
        stats = core_stats([(t, None, None) for t in temps if any(v is not None for v in t)])
        cores = {part: [core[part] for core in stats] for part in ("min", "avg", "max")}
        self.con.execute(self._INSERT_MINUTE, [*values, as_json(cores) if stats else None])
        self._close_extras(minute, rows)

    def _close_extras(self, minute: int, rows: list[dict]) -> None:
        """A sensor that did not move in this minute is one number instead of three."""
        values = defaultdict(list)
        for row in rows:
            for channel, value in row["channels"].items():
                values[channel].append(value)
        data = {
            channel: (min(known), sum(known) / len(known), max(known))
            for channel, known in values.items()
        }
        stored = self.con.execute("SELECT data FROM extras WHERE ts=?", (minute,)).fetchone()
        if stored:  # the monitor was stopped and started again within this minute
            before = sum(1 for row in rows if not row["channels"])
            for key, was in json.loads(stored["data"]).items():
                low, mean, high = was if isinstance(was, list) else (was, was, was)
                if now := data.get(int(key)):
                    count = len(values[int(key)])
                    mean = (mean * before + now[1] * count) / (before + count)
                    low, high = min(low, now[0]), max(high, now[2])
                data[int(key)] = (low, mean, high)
        if data:
            short = {
                channel: low if low == high else [low, round(mean, self._digits[channel]), high]
                for channel, (low, mean, high) in data.items()
            }
            self.con.execute(_insert("extras", ["ts", "data"]), (minute, as_json(short)))

    def flush(self) -> None:
        with self.lock:
            self.con.executemany(self._INSERT_SAMPLE, self._pending)
            self._pending.clear()
            self.con.executemany(_insert("temps", ["ts", "data"]), self._temps)
            self._temps.clear()
            for kind in list(self._dirty):
                self._write_peak(kind)
            self.con.commit()

    def close(self) -> None:
        with self.lock:
            if self._minute:
                self._close_minute()
            self.flush()
            self.con.close()

    # -- jobs ---------------------------------------------------------------

    def open_job(self, name: str, note: str | None, now: int) -> int | None:
        """The number of the new job, or None when one with this name is running."""
        with self.lock:
            running = "SELECT 1 FROM jobs WHERE name=? AND ended IS NULL"
            if self.con.execute(running, (name,)).fetchone():
                return None
            job = self.execute(
                "INSERT INTO jobs(name, note, started) VALUES (?,?,?)", (name, note, now)
            )
            self.open_jobs.add(job)
            self.fast_until = now + FAST_FOR
            return job

    def end_job(self, job: int, end: int, summary: dict) -> bool:
        """False when it had already ended."""
        with self.lock:
            self.open_jobs.discard(job)
            changed = self.execute(
                "UPDATE jobs SET ended=?, summary=? WHERE id=? AND ended IS NULL",
                (end, as_json(summary), job),
            )
            return changed > 0

    # -- the rest -----------------------------------------------------------

    def prune(self, cfg: dict, now: int) -> None:
        with self.lock:
            for table, rows, setting in OLD:
                self.con.execute(
                    f"DELETE FROM {table} WHERE {rows}", (now - int(cfg[setting] * DAY),)
                )
            self.con.commit()

    def forget_programs(self, cfg: dict, now: int) -> None:
        """Names and paths of programs that did not run for keep_program_days.

        Only before anything read them: a running monitor holds their numbers.
        """
        old = (now - int(cfg["keep_program_days"] * DAY),)
        with self.lock:
            self.con.execute("DELETE FROM program_use WHERE hour<?", old)
            self.con.execute(
                "DELETE FROM programs WHERE last<? AND id NOT IN (SELECT program FROM program_use)",
                old,
            )
            self.con.execute("DELETE FROM files WHERE checked<?", old)
            self.con.commit()

    def execute(self, sql: str, args: tuple = ()) -> int:
        """The number of the new row for an INSERT, or else how many rows changed."""
        with self.lock:
            cursor = self.con.execute(sql, args)
            self.con.commit()
            is_insert = sql.lstrip().upper().startswith("INSERT")
            return cursor.lastrowid if is_insert else cursor.rowcount

    def meta(self, key: str) -> str | None:
        with self.lock:
            row = self.con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.execute(_insert("meta", ["key", "value"]), (key, value))

    def muted(self) -> int | None:
        """Until when notifications are off, or None."""
        until = int(self.meta("mute_until") or 0)
        return until if until > now_ms() else None
