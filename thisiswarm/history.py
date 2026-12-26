"""Questions to the history. Works with or without a running monitor: it only reads.

A period is answered from every sample when they are all still there and the period is short, and
from the minutes otherwise. The minutes end where the last one was closed; the samples complete the
picture from there on.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from .store import MINUTE, TEMPS_EVERY, connect, core_stats, one_reading, whole_reading

RAW_SPAN = 360 * MINUTE  # a longer period is answered from the minutes
NO_SOURCE = "nothing was recorded"
EVERY_SAMPLE, EVERY_MINUTE = "every sample", "1 minute"
SEVERITIES = ("info", "warning", "critical")  # from the lightest
DISK_TEMPS = ("disk0_temp", "disk1_temp", "disk2_temp", "disk3_temp")
#: what the pages about heat need of every sample
HEAT_METRICS = (
    *("cpu_temp_max", "gpu_temp", *DISK_TEMPS),
    *("cpu_power", "gpu_power", "cpu_load", "gpu_load"),
)

#: the time, and {column: (lowest, average, highest, weight)}. A column is the name of a metric,
#: "core:<n>" or the number of a channel. The weight is how many samples the average is made of, or
#: how many seconds it covers for a channel.
HeatRow = tuple[int, dict]


def _parts(metrics: list[str]) -> str:
    """Of the table minutes. Until version 0.1.1 it had only the number of all the samples."""
    return ", ".join(
        f"""{m}_min, {m}_avg, {m}_max,
            CASE WHEN {m}_avg IS NULL THEN 0 ELSE coalesce({m}_n, n) END {m}_n"""
        for m in metrics
    )


def _summary(metrics: list[str]) -> str:
    """The parts of many rows in one; an average counts as often as it has readings."""
    return ", ".join(
        f"""min({m}_min) {m}_min,
            round(sum({m}_avg * {m}_n) / sum({m}_n), 2) {m}_avg,
            max({m}_max) {m}_max,
            coalesce(sum({m}_n), 0) {m}_n"""
        for m in metrics
    )


class History:
    def __init__(self, path: Path) -> None:
        self.con = connect(path, readonly=True)

    def __enter__(self) -> History:
        return self

    def __exit__(self, *_: object) -> None:
        self.con.close()

    def _one(self, sql: str, args: tuple | list = ()) -> sqlite3.Row | None:
        return self.con.execute(sql, args).fetchone()

    def _value(self, sql: str, args: tuple | list = ()):
        """The first column of the first row, or None."""
        row = self._one(sql, args)
        return row[0] if row else None

    # -- which rows answer a period ------------------------------------------

    def _use_samples(self, start: int, end: int) -> bool:
        if end - start > RAW_SPAN:
            return False
        first = self._value("SELECT min(ts) FROM samples")
        if first is None:
            return False
        older = self._one(
            "SELECT 1 FROM minutes WHERE ts>? AND ts<=? LIMIT 1", (start - MINUTE, first - MINUTE)
        )
        return start >= first or older is None

    def _end_of_minutes(self, start: int, end: int) -> int:
        """Where the minutes end, inside a period."""
        last = self._value("SELECT max(ts) FROM minutes")
        return start if last is None else max(start, min(last + MINUTE, end))

    def _rows(self, metrics: list[str], start: int, end: int) -> tuple[str, list, str]:
        """The query for a period, its arguments, and how fine it is."""
        same = ", ".join(
            f"{m} {m}_min, {m} {m}_avg, {m} {m}_max, {m} IS NOT NULL {m}_n" for m in metrics
        )
        samples = f"SELECT ts, 1 n, {same} FROM samples WHERE ts>=? AND ts<?"
        if self._use_samples(start, end):
            return samples, [start, end], EVERY_SAMPLE
        # a minute that only partly overlaps the period is included whole
        minutes = f"SELECT ts, n, {_parts(metrics)} FROM minutes WHERE ts>? AND ts<?"
        cut = self._end_of_minutes(start, end)
        return f"{minutes} UNION ALL {samples}", [start - MINUTE, cut, cut, end], EVERY_MINUTE

    def has_samples(self, start: int, end: int) -> bool:
        """Whether every sample of the period is still stored."""
        first = self._value("SELECT min(ts) FROM samples")
        oldest = self._value("SELECT min(ts) FROM minutes")
        if first is None:
            return False
        return start >= first or oldest is None or oldest + MINUTE >= first

    # -- the metrics ---------------------------------------------------------

    def series(self, metrics: list[str], start: int, end: int, points: int) -> dict:
        rows, args, resolution = self._rows(metrics, start, end)
        shortest = 1000 if resolution == EVERY_SAMPLE else MINUTE
        bucket = max(shortest, -(-(end - start) // points))
        found = self.con.execute(
            f"""SELECT (ts - ?) / ? b, min(ts) ts, sum(n) n, {_summary(metrics)}
                FROM ({rows}) GROUP BY b ORDER BY b""",
            [start, bucket, *args],
        )
        return {"bucket_ms": bucket, "resolution": resolution, "rows": found.fetchall()}

    def stats(self, metrics: list[str], start: int, end: int) -> dict:
        rows, args, resolution = self._rows(metrics, start, end)
        found = self._one(f"SELECT coalesce(sum(n), 0) n, {_summary(metrics)} FROM ({rows})", args)
        out = {"samples": found["n"], "resolution": resolution, "metrics": {}}
        for m in metrics:
            highest, at = found[f"{m}_max"], None
            if highest is not None:
                at = self._value(
                    f"SELECT ts FROM ({rows}) WHERE {m}_max=? ORDER BY ts LIMIT 1",
                    [*args, highest],
                )
                if resolution == EVERY_MINUTE:
                    exact = self._value(
                        f"SELECT ts FROM samples WHERE ts>=? AND ts<? AND {m}=? ORDER BY ts LIMIT 1",
                        (at, at + MINUTE, highest),
                    )
                    at = exact or at
            out["metrics"][m] = {
                "min": found[f"{m}_min"],
                "avg": found[f"{m}_avg"],
                "max": highest,
                "max_at": at,
                "samples": found[f"{m}_n"],
            }
        return out

    def cores(self, start: int, end: int) -> list[dict]:
        rows = []
        cut = start
        if not self._use_samples(start, end):
            cut = self._end_of_minutes(start, end)
            minutes = self.con.execute(
                "SELECT n, cores FROM minutes WHERE ts>? AND ts<? AND cores IS NOT NULL",
                (start - MINUTE, cut),
            )
            for row in minutes:
                cores = json.loads(row["cores"])
                samples = cores.get("samples") or [row["n"]] * len(cores["avg"])
                rows.append((cores["avg"], cores["min"], cores["max"], samples))
        samples = self.con.execute(
            "SELECT cores FROM samples WHERE ts>=? AND ts<? AND cores IS NOT NULL", (cut, end)
        )
        rows += [one_reading(json.loads(row["cores"])["t"]) for row in samples]
        return core_stats(rows)

    def peaks(self, kind: str, start: int, end: int, limit: int) -> list[dict]:
        rows = self.con.execute(
            """SELECT ts, value, detail FROM peaks WHERE kind=? AND ts>=? AND ts<?
               ORDER BY value DESC, ts DESC LIMIT ?""",
            (kind, start, end, limit),
        )
        return [
            {"ts": row["ts"], "value": row["value"], **json.loads(row["detail"])} for row in rows
        ]

    def cpu_source(self, start: int, end: int) -> str:
        """Where the CPU readings of a period came from; both names when it changed on the way."""
        before = self._value(
            "SELECT source FROM cpu_source WHERE ts<=? ORDER BY ts DESC LIMIT 1", (start,)
        )
        used = [before] if before else []
        changes = self.con.execute(
            "SELECT ts, source FROM cpu_source WHERE ts>? AND ts<? ORDER BY ts", (start, end)
        )
        for row in changes:
            if len(used) == 1 and not self._has_cpu_temp(start, row["ts"]):
                used = []  # the earlier source gave nothing inside this period
            if row["source"] not in used:
                used.append(row["source"])
        return " + ".join(used) or NO_SOURCE

    def _has_cpu_temp(self, start: int, end: int) -> bool:
        found = self._one(
            """SELECT 1 FROM samples WHERE ts>=? AND ts<? AND cpu_temp_max IS NOT NULL
               UNION ALL
               SELECT 1 FROM minutes WHERE ts>=? AND ts<? AND cpu_temp_max_max IS NOT NULL
               LIMIT 1""",
            (start, end, start, end - MINUTE),
        )
        return found is not None

    def gpu_cards(self, start: int, end: int) -> list[dict]:
        """Which card was the main one in a period, and since when: more than one after a change."""
        before = self._one(
            "SELECT ts, card FROM gpu_card WHERE ts<=? ORDER BY ts DESC LIMIT 1", (start,)
        )
        changes = self.con.execute(
            "SELECT ts, card FROM gpu_card WHERE ts>? AND ts<? ORDER BY ts", (start, end)
        )
        return [dict(row) for row in ([before] if before else []) + changes.fetchall()]

    def last_sample(self) -> dict | None:
        row = self._one("SELECT * FROM samples ORDER BY ts DESC LIMIT 1")
        return dict(row) if row else None

    def span(self) -> tuple[int | None, int | None]:
        """The first and the last moment of the history."""
        samples = self._one("SELECT min(ts) first, max(ts) last FROM samples")
        firsts = (samples["first"], self._value("SELECT min(ts) FROM minutes"))
        return min((ts for ts in firsts if ts is not None), default=None), samples["last"]

    # -- the other sensors ---------------------------------------------------

    def channels(self) -> list[dict]:
        return [dict(row) for row in self.con.execute("SELECT * FROM channels ORDER BY id")]

    def extra(self, channel: int, start: int, end: int) -> list[tuple]:
        """(minute, min, avg, max, for how many seconds it answered) of one sensor.

        A minute that only partly overlaps the period is included whole.
        """
        rows = self.con.execute(
            "SELECT ts, json_extract(data, ?) value FROM extras WHERE ts>? AND ts<? ORDER BY ts",
            (f'$."{int(channel)}"', start - MINUTE, end),
        )
        out = []
        for row in rows:
            value = row["value"]
            if value is not None:
                stored = json.loads(value) if type(value) is str else value
                out.append((row["ts"], *whole_reading(stored)))
        return out

    def known_columns(self) -> tuple[int, set[str]]:
        """What gave a temperature in the last stored hours: how many cores, and which metrics."""
        cores = 0
        for table, part, count in (("samples", "t", 60), ("minutes", "avg", 1)):
            rows = self.con.execute(
                f"SELECT cores FROM {table} WHERE cores IS NOT NULL ORDER BY ts DESC LIMIT {count}"
            )
            lists = [json.loads(row["cores"])[part] for row in rows]
            known = [len(temps) for temps in lists if any(temp is not None for temp in temps)]
            cores = cores or max(known, default=0)
        names = ("gpu_temp", *DISK_TEMPS)
        found = set()
        for table, end, count in (("samples", "", 60), ("minutes", "_max", 720)):
            highest = ", ".join(f"max({name}{end}) {name}" for name in names)
            row = self._one(
                f"SELECT {highest} FROM (SELECT * FROM {table} ORDER BY ts DESC LIMIT {count})"
            )
            found |= {name for name in names if row[name] is not None}
        return cores, found

    # -- every temperature, for the pages about heat --------------------------

    def heat_rows(self, start: int, end: int, raw: bool) -> Iterator[HeatRow]:
        """Every stored temperature, with the power and the load beside it.

        raw: every sample; otherwise one row a minute, and samples only for the minutes that are not
        closed yet. The other sensors come in rows of their own.
        """
        cut = start if raw else self._end_of_minutes(start, end)
        if not raw:
            for ts, _, values in self._heat_of_minutes(start, cut):
                yield ts, values
        yield from self._heat_of_samples(cut, end)
        yield from self._heat_of_others(start, end, raw)

    def closed_minutes(self, start: int, end: int) -> Iterator[HeatRow]:
        """Every minute that is closed, with all of its sensors together in one row.

        A sensor that answered in less than half of a minute did not measure that minute.
        """
        others = self.con.execute(
            "SELECT ts, data FROM extras WHERE ts>? AND ts<? ORDER BY ts", (start - MINUTE, end)
        )
        other = next(others, None)
        for ts, samples, values in self._heat_of_minutes(start, end):
            measured = {column: four for column, four in values.items() if four[3] * 2 >= samples}
            while other and other["ts"] < ts:
                other = next(others, None)
            if other and other["ts"] == ts:
                found = self._other_values(other).items()
                measured |= {channel: four for channel, four in found if four[3] >= 30}
            yield ts, measured

    @staticmethod
    def _other_values(row: sqlite3.Row) -> dict:
        found = json.loads(row["data"]).items()
        return {int(number): whole_reading(value) for number, value in found}

    def _heat_of_minutes(self, start: int, end: int) -> Iterator[tuple[int, int, dict]]:
        """The time, the number of samples, and what a HeatRow has."""
        rows = self.con.execute(
            f"""SELECT ts, n, cores, {_parts(HEAT_METRICS)} FROM minutes
                WHERE ts>? AND ts<? ORDER BY ts""",
            (start - MINUTE, end),
        )
        for row in rows:
            values = {
                m: (row[f"{m}_min"], row[f"{m}_avg"], row[f"{m}_max"], row[f"{m}_n"])
                for m in HEAT_METRICS
                if row[f"{m}_avg"] is not None
            }
            if row["cores"]:
                cores = json.loads(row["cores"])
                samples = cores.get("samples") or [row["n"]] * len(cores["avg"])
                fours = zip(cores["min"], cores["avg"], cores["max"], samples)
                for core, four in enumerate(fours):
                    if four[1] is not None:
                        values[f"core:{core}"] = four
            yield row["ts"], row["n"], values

    def _heat_of_samples(self, start: int, end: int) -> Iterator[HeatRow]:
        rows = self.con.execute(
            f"""SELECT ts, cores, {', '.join(HEAT_METRICS)} FROM samples
                WHERE ts>=? AND ts<? ORDER BY ts""",
            (start, end),
        )
        for row in rows:
            values = {m: row[m] for m in HEAT_METRICS}
            if row["cores"]:
                temps = json.loads(row["cores"])["t"]
                values |= {f"core:{core}": temp for core, temp in enumerate(temps)}
            yield (
                row["ts"],
                {
                    column: (value, value, value, 1)
                    for column, value in values.items()
                    if value is not None
                },
            )

    def _heat_of_others(self, start: int, end: int, raw: bool) -> Iterator[HeatRow]:
        """A row every 5 seconds where there is one, and the minutes before that."""
        if raw:
            cut = self._value("SELECT min(ts) FROM temps WHERE ts>=? AND ts<?", (start, end))
            cut = end if cut is None else cut
        else:
            last = self._value("SELECT max(ts) FROM extras")
            cut = start if last is None else max(start, min(end, last + MINUTE))
        minutes = self.con.execute(
            "SELECT ts, data FROM extras WHERE ts>? AND ts<? ORDER BY ts", (start - MINUTE, cut)
        )
        for row in minutes:
            yield max(row["ts"], start), self._other_values(row)
        temps = self.con.execute(
            "SELECT ts, data FROM temps WHERE ts>=? AND ts<? ORDER BY ts", (cut, end)
        )
        before = None
        for row in temps:
            seconds = 1.0 if before is None else min(TEMPS_EVERY, row["ts"] - before) / 1000
            before = row["ts"]
            found = json.loads(row["data"]).items()
            yield row["ts"], {int(c): (value, value, value, seconds) for c, value in found}

    # -- jobs, alerts, findings, data -----------------------------------------

    def jobs(self, limit: int) -> list[dict]:
        rows = self.con.execute("SELECT * FROM jobs ORDER BY started DESC LIMIT ?", (limit,))
        return [dict(row) for row in rows]

    def job(self, key: str | int) -> dict | None:
        """By its number, or the most recent job with that name."""
        row = None
        if str(key).isdecimal() and len(str(key)) < 19:  # a longer one is no number of SQLite
            row = self._one("SELECT * FROM jobs WHERE id=?", (int(key),))
        row = row or self._one(
            "SELECT * FROM jobs WHERE name=? ORDER BY started DESC LIMIT 1", (str(key),)
        )
        return dict(row) if row else None

    def alerts(self, start: int, end: int, limit: int) -> list[dict]:
        rows = self.con.execute(
            """SELECT * FROM alerts WHERE started<? AND coalesce(ended, ?)>=?
               ORDER BY started DESC LIMIT ?""",
            (end, end, start, limit),
        )
        return [dict(row) for row in rows]

    def findings(
        self,
        start: int,
        end: int,
        severity: str = "info",
        limit: int = 100,
        open_only: bool = False,
    ) -> tuple[list[dict], dict]:
        """Rows, the worst and newest first, and how many there are of each severity in the period.

        severity: only this one and the worse ones.
        """
        where = "last>=? AND first<?" + (" AND state='open'" if open_only else "")
        counts = self.con.execute(
            f"SELECT severity, count(*) n FROM findings WHERE {where} GROUP BY severity",
            (start, end),
        )
        wanted = SEVERITIES[SEVERITIES.index(severity) :]
        rows = self.con.execute(
            f"""SELECT * FROM findings WHERE {where} AND severity IN ({','.join('?' * len(wanted))})
                ORDER BY
                  state<>'open',
                  CASE severity WHEN 'critical' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END,
                  last DESC
                LIMIT ?""",
            (start, end, *wanted, limit),
        )
        return [dict(row) for row in rows], {row["severity"]: row["n"] for row in counts}

    def data_use(self, days: int) -> list[dict]:
        rows = self.con.execute(
            """SELECT * FROM (SELECT * FROM data_use ORDER BY day DESC LIMIT ?) ORDER BY day""",
            (days,),
        )
        return [dict(row) for row in rows]
