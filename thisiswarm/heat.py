"""The heat of every sensor over time, and what changed.

Two questions are answered here:

  a measurement     what each sensor was in the minute before it, during it and at its end
  a comparison      a recent period against the days before it, minute by minute at the same power,
                    because a warmer chip under a heavier load is not a change in the cooling

The temperature of the room is not measured, and it moves every sensor. The answers say so.
"""
from __future__ import annotations

import statistics
import time
from collections import defaultdict

from .hardware import card_model
from .history import History
from .sensor_list import SensorList
from .store import DAY, MINUTE, now_ms

BEFORE = MINUTE  # a measurement is compared with this long before it
SMALLEST_CHANGE = 2.0  # °C; the sensors themselves move by one or two degrees
EVERY_SAMPLE_UP_TO = 90 * MINUTE  # a longer period is drawn from the minutes
LOADS = ("cpu_power", "gpu_power", "cpu_load", "gpu_load")
ROOM = "the temperature of the room is not measured, and it moves every sensor"

# A comparison: two minutes have the same load when both powers fall in the same step, in watts.
CPU_STEP, GPU_STEP = 20, 40
CPU_CURVE_STEP, GPU_CURVE_STEP = 10, 20  # finer, for the picture of heat over power
COMPARE_DAYS = 14
LEAST_MINUTES = 8  # with the same load in both periods; fewer say nothing


def r1(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def _steps(span: int, points: int, shortest: int) -> tuple[int, int]:
    """How long a step of a chart is, and how many of them cover the span."""
    step = max(shortest, -(-span // max(1, points)))
    return step, -(-span // step)


class Spread:
    """The lowest, the average and the highest of many readings, each with its weight."""

    __slots__ = ("total", "weight", "low", "high", "high_at")

    def __init__(self) -> None:
        self.total = self.weight = 0.0
        self.low, self.high = float("inf"), float("-inf")
        self.high_at: int | None = None

    def add(self, ts: int, reading: tuple) -> None:
        low, average, high, weight = reading
        self.total += average * weight
        self.weight += weight
        self.low = min(self.low, low)
        if high > self.high:
            self.high, self.high_at = high, ts

    @property
    def average(self) -> float:
        return self.total / self.weight


class Track:
    """One sensor in a measurement."""

    def __init__(self, steps: int) -> None:
        self.before: dict[int, Spread] = defaultdict(Spread)  # in parts of 10 seconds
        self.during = Spread()
        self.end = Spread()
        self.steps: list[Spread | None] = [None] * steps


class Minutes:
    """Minutes with the same load: how many, and the sum and the count of every column."""

    __slots__ = ("count", "sums", "counts")

    def __init__(self) -> None:
        self.count = 0
        self.sums: dict = defaultdict(float)
        self.counts: dict = defaultdict(int)

    def add(self, values: dict) -> None:
        self.count += 1
        for column, reading in values.items():
            self.sums[column] += reading[1]
            self.counts[column] += 1

    def average(self, column: str | int) -> float:
        return self.sums[column] / self.counts[column]


def _add_step(steps: list, at: int, ts: int, reading: tuple) -> None:
    at = min(len(steps) - 1, max(0, at))
    if steps[at] is None:
        steps[at] = Spread()
    steps[at].add(ts, reading)


def _averages(steps: list[Spread | None]) -> list[float | None]:
    return [None if step is None else r1(step.average) for step in steps]


class Heat:
    def __init__(self, cfg: dict, board: dict | None = None) -> None:
        self.cfg = cfg
        self.board = board  # the file of this motherboard (hardware.board), when there is one
        self._cache: dict[tuple, tuple[float, object]] = {}
        self._before: dict[tuple, dict] = {}

    def cached(self, key: tuple, seconds: float, make):
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < seconds:
            return hit[1]
        value = make()
        if len(self._cache) > 40:
            self._cache.clear()
        self._cache[key] = (time.monotonic(), value)
        return value

    def sensors(self, r: History, live: dict | None) -> list[dict]:
        cores, metrics = self.cached(("known",), 60, r.known_columns)
        return SensorList(r, live, self.cfg["sensor_names"], self.board).build(cores, metrics)

    @staticmethod
    def now(sensors: list[dict], live: dict | None) -> dict:
        """sensor id -> the reading right now; a sensor that gave nothing is null."""
        if not live:
            return {}
        sample = live["sample"]
        extras = {x["key"]: x["value"] for x in sample.get("extras") or []}
        cores = (sample.get("cores") or {}).get("t") or []
        out = {}
        for sensor in sensors:
            column = sensor["column"]
            if isinstance(column, int):
                value = r1(extras.get(sensor["key"]))
            elif column.startswith("core:"):
                core = int(column.removeprefix("core:"))
                value = cores[core] if core < len(cores) else None
            else:
                value = sample.get(column)
            out[sensor["id"]] = value
        return out

    # -- over time ----------------------------------------------------------

    def period(self, r: History, sensors: list[dict], start: int, end: int, points: int) -> dict:
        """min, average and max of every sensor, and the same in up to `points` steps for a chart."""
        raw = end - start <= EVERY_SAMPLE_UP_TO and r.has_samples(start, end)
        step, count = _steps(end - start, points, 5000 if raw else MINUTE)
        columns = {sensor["column"]: sensor["id"] for sensor in sensors}
        columns |= {power: power for power in ("cpu_power", "gpu_power")}
        whole: dict[str, Spread] = {}
        steps = {sid: [None] * count for sid in columns.values()}
        for ts, values in r.heat_rows(start, end, raw):
            for column, reading in values.items():
                sid = columns.get(column)
                if sid is not None:
                    whole.setdefault(sid, Spread()).add(ts, reading)
                    _add_step(steps[sid], (ts - start) // step, ts, reading)
        measured = [sensor["id"] for sensor in sensors if sensor["id"] in whole]
        return {
            "stats": {
                sid: {
                    "min": r1(spread.low),
                    "avg": r1(spread.average),
                    "max": r1(spread.high),
                    "max_ts": spread.high_at,
                }
                for sid, spread in whole.items()
            },
            "series": {
                "start": start,
                "step_ms": step,
                "avg": {sid: _averages(steps[sid]) for sid in measured},
                "max": {
                    sid: [None if one is None else r1(one.high) for one in steps[sid]]
                    for sid in measured
                },
                "power": {
                    "cpu": _averages(steps["cpu_power"]),
                    "gpu": _averages(steps["gpu_power"]),
                },
            },
        }

    def overview(self, r: History, sensors: list[dict], minutes: float, points: int) -> dict:
        """What the page draws for a period that ends now.

        Long periods are kept for a while: they hardly move between two calls.
        """

        def make() -> dict:
            end = now_ms()
            start = end - int(minutes * MINUTE)
            return {
                "start": start,
                "end": end,
                **self.period(r, sensors, start, end, points),
                "graphics_cards": r.gpu_cards(start, end),
                "compare": self.compare(r, sensors, max(start, end - DAY), end),
            }

        seconds = 300
        if minutes <= 1440:
            seconds = 60
        if minutes <= 90:
            seconds = 0
        ids = tuple(sensor["id"] for sensor in sensors)
        return self.cached(("view", minutes, points, ids), seconds, make)

    # -- the same load, then and now ------------------------------------------

    @staticmethod
    def _with_this_card(cards: list[dict], start: int, end: int) -> list[tuple[int, int]]:
        """The parts of a period in which the main graphics card was the one of today.

        Another card heats the whole case in another way. A PC with two cards may show the second
        one for a moment at every start, until the reader of the first one answers.
        """
        if len(cards) < 2:
            return [(start, end)]
        ends = [card["ts"] for card in cards[1:]] + [end]
        return [
            (max(start, -(-card["ts"] // MINUTE) * MINUTE), until)
            for card, until in zip(cards, ends)
            if card["card"] == cards[-1]["card"]
        ]

    @staticmethod
    def _by_load(r: History, parts: list[tuple[int, int]]) -> dict[tuple, Minutes]:
        """The minutes of some periods by their load: (kind, step of the power) -> Minutes.

        Only a minute whose load is the same as the minute before it counts, so that a chip still
        warming up or cooling down is left out.
        """
        out: dict[tuple, Minutes] = defaultdict(Minutes)
        previous: dict[str, tuple] = {}
        nothing = (None, None, None, 0)
        for ts, values in (row for part in parts for row in r.closed_minutes(*part)):
            cpu = values.get("cpu_power", nothing)[1]
            gpu = values.get("gpu_power", nothing)[1]
            loads = {}
            if cpu is not None:
                loads["both"] = (cpu // CPU_STEP, None if gpu is None else gpu // GPU_STEP)
                loads["cpu"] = cpu // CPU_CURVE_STEP
            if gpu is not None:
                loads["gpu"] = gpu // GPU_CURVE_STEP
            for kind, load in loads.items():
                if previous.get(kind) == (ts - MINUTE, load):
                    out[kind, load].add(values)
                previous[kind] = (ts, load)
        return dict(out)

    @staticmethod
    def _cooling(new: dict, old: dict) -> dict:
        """The heat at every step of the power, in both periods."""

        def average(minutes: Minutes | None, column: str) -> float | None:
            if minutes is None or minutes.count < 2 or not minutes.counts.get(column):
                return None
            return r1(minutes.average(column))

        curves = {}
        for kind, step, column in (
            ("cpu", CPU_CURVE_STEP, "cpu_temp_max"),
            ("gpu", GPU_CURVE_STEP, "gpu_temp"),
        ):
            rows = []
            for load in sorted({load for of, load in (*new, *old) if of == kind}):
                recent = average(new.get((kind, load)), column)
                earlier = average(old.get((kind, load)), column)
                if recent is not None or earlier is not None:
                    rows.append([load * step + step / 2, recent, earlier])
            curves[kind] = {"columns": ["power_w", "recent_c", "earlier_c"], "rows": rows}
        return curves

    @staticmethod
    def _change(new: dict, old: dict, shared: list[tuple], column: str | int) -> float | None:
        """How much warmer a sensor became at the same load, in degrees."""
        total, count = 0.0, 0
        for load in shared:
            recent, earlier = new[load], old[load]
            minutes = recent.counts.get(column, 0)
            if minutes >= 2 and earlier.counts.get(column, 0) >= 3:
                total += (recent.average(column) - earlier.average(column)) * minutes
                count += minutes
        return r1(total / count) if count >= LEAST_MINUTES else None

    def compare(self, r: History, sensors: list[dict], start: int, end: int) -> dict:
        first = max(r.span()[0] or start, start - COMPARE_DAYS * DAY)
        cards = r.gpu_cards(first, end)
        parts = self._with_this_card(cards, first, end)
        recent = [(max(a, start), b) for a, b in parts if b > start]
        earlier = [(a, min(b, start)) for a, b in parts if a < start]
        first = earlier[0][0] if earlier else start
        out = {
            "recent": [start, end],
            "earlier": [first, start],
            "not_considered": ROOM,
        }
        not_available = {"available": False, "status": "not available"}
        if sum(b - a for a, b in earlier) < 10 * MINUTE:
            reason = "there is no earlier history to compare with yet"
            if len(cards) > 1:
                reason = "there is no earlier history with this graphics card to compare with yet"
            return {**out, **not_available, "reason": reason}
        new = self._by_load(r, recent)
        old = self.cached(
            ("by load", first // (10 * MINUTE), start // (10 * MINUTE), len(earlier)),
            1800,
            lambda: self._by_load(r, earlier),
        )
        shared = [
            key
            for key in new
            if key[0] == "both" and key in old and new[key].count >= 2 and old[key].count >= 3
        ]
        out["cooling"] = self._cooling(new, old)
        out["minutes_compared"] = sum(new[key].count for key in shared)
        # a load is (step of the CPU's power, step of the card's power or None)
        has_gpu = bool(shared) and all(load[1] is not None for _, load in shared)
        out["same_power_of"] = ["cpu", "gpu"] if has_gpu else ["cpu"]
        out["method"] = f"minutes with the same CPU power, in steps of {CPU_STEP} W"
        if has_gpu:
            out["method"] += f", and the same GPU power, in steps of {GPU_STEP} W"
        else:
            out["method"] += ". The power of a graphics card was not measured in all of them"
        if out["minutes_compared"] < LEAST_MINUTES:
            reason = "too few minutes with the same load in both periods"
            return {**out, **not_available, "reason": reason}
        change = {
            sensor["id"]: self._change(new, old, shared, sensor["column"]) for sensor in sensors
        }
        return {**out, "available": True, "change": change}

    # -- one measurement ------------------------------------------------------

    def before(self, r: History, sensors: list[dict], job: dict) -> dict:
        """What every sensor showed in the minute before a running measurement."""
        key = (job["id"], job["started"])  # the number alone is used again after its row is deleted
        if key not in self._before:
            stats = self.period(r, sensors, job["started"] - BEFORE, job["started"], 1)["stats"]
            latest = list(self._before.items())[-20:]
            self._before = dict(latest) | {key: {sid: s["avg"] for sid, s in stats.items()}}
        return self._before[key]

    def measurement(
        self, r: History, sensors: list[dict], start: int, end: int, points: int = 48
    ) -> dict:
        """Every sensor before, during and at the end of a measurement."""
        raw = end - start <= 360 * MINUTE and r.has_samples(start, end)
        tail = min(30_000, max(5000, (end - start) // 4)) if raw else 2 * MINUTE
        first = start - BEFORE
        step, count = _steps(end - first, points, 1000 if raw else MINUTE)
        columns = {sensor["column"]: sensor["id"] for sensor in sensors}
        columns |= {load: load for load in LOADS}
        tracks: dict[str, Track] = defaultdict(lambda: Track(count))
        for ts, values in r.heat_rows(first, end, raw):
            for column, reading in values.items():
                sid = columns.get(column)
                if sid is None:
                    continue
                track = tracks[sid]
                _add_step(track.steps, (ts - first) // step, ts, reading)
                if ts < start:
                    track.before[(ts - first) // 10_000].add(ts, reading)
                    continue
                track.during.add(ts, reading)
                if ts >= end - tail:
                    track.end.add(ts, reading)

        measured = {sid: track for sid, track in tracks.items() if track.during.weight}
        known = [sensor for sensor in sensors if sensor["id"] in measured]
        order = [sensor["id"] for sensor in known]
        loads = {sid: track for sid, track in measured.items() if sid in LOADS}
        samples = max((track.during.weight for track in loads.values()), default=0)
        return {
            "unit": "°C",
            "before_means": "the minute before the start",
            "end_means": f"the last {tail / 1000:g} seconds",
            "change_means": "end minus before",
            "not_considered": ROOM,
            "sensors": {sid: self._track_row(measured[sid], has_change=True) for sid in order},
            "names": {sensor["id"]: sensor["name"] for sensor in known},
            # which part it was, so that another card or disk is never compared with it
            "hardware": {
                sensor["id"]: card_model(sensor["hardware"])
                for sensor in known
                if sensor["group"] in ("gpu", "disk") and sensor["hardware"]
            },
            "load": {
                sid: self._track_row(track, has_change=False)
                | {"percent_measured": round(100 * track.during.weight / samples)}
                for sid, track in loads.items()
            },
            "series": {
                "first": first,
                "step_ms": step,
                "values": {sid: _averages(measured[sid].steps) for sid in (*order, *loads)},
            },
        }

    @staticmethod
    def _track_row(track: Track, has_change: bool) -> dict:
        parts = list(track.before.values())
        before = last = None
        if parts:
            before = sum(part.total for part in parts) / sum(part.weight for part in parts)
        if track.end.weight:
            last = track.end.average
        average = track.during.average
        if not has_change:
            return {
                "before": r1(before),
                "avg": r1(average),
                "max": r1(track.during.high),
                "end": r1(last),
            }
        row = {
            "before": r1(before),
            "avg": r1(average),
            "min": r1(track.during.low),
            "max": r1(track.during.high),
            "max_ts": track.during.high_at,
            "end": r1(last),
        }
        if before is None or last is None:
            return row
        # a sensor that was restless before the start has to move further to say something
        enough = SMALLEST_CHANGE
        if len(parts) > 1:
            enough = max(enough, 2 * statistics.pstdev(part.average for part in parts))

        def word(change: float) -> str:
            if change >= enough:
                return "up"
            return "down" if change <= -enough else "same"

        return row | {
            "change": r1(last - before),
            "change_avg": r1(average - before),
            "counts_as_change_from": r1(enough),
            "at_end": word(last - before),
            "during": word(average - before),
        }
