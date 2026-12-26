"""What was: history, the hottest moments, alerts, and measurements from a start to a stop."""
from __future__ import annotations

import json

from ..alerts import watched
from ..heat import ROOM
from ..history import History
from ..lang import t
from ..sensor_list import GROUPS
from ..store import METRICS, NAMES, now_ms
from .common import (
    MAX_POINTS,
    NOTHING_STORED,
    Base,
    RequestError,
    iso,
    number,
    period,
    reading,
    unavailable,
)

DAY = 24 * 60  # minutes
DEFAULT_METRICS = ["cpu_temp_max", "cpu_power", "gpu_temp"]
JOB_METRICS = [
    *("cpu_temp_max", "cpu_temp_avg", "cpu_power", "cpu_load", "cpu_clock"),
    *("gpu_temp", "gpu_load", "gpu_power"),
    *("disk0_temp", "disk1_temp", "disk2_temp", "disk3_temp"),
]
MEASUREMENTS = 6  # how many of the last ones the page gets


OTHER_CARD = (
    "the main graphics card was not the same one during this whole period, so its numbers here"
    " belong to more than one card"
)


def _extremes(values: dict) -> dict:
    """What History.stats says of one metric, with a time that people read."""
    return {
        "min": values["min"],
        "avg": values["avg"],
        "max": values["max"],
        "max_at": iso(values["max_at"]),
    }


def _without(key: str, row: dict) -> dict:
    return {name: value for name, value in row.items() if name != key}


def _seconds(job: dict) -> int:
    """How long a job took, or takes until now."""
    return round(((job["ended"] or now_ms()) - job["started"]) / 1000)


class Past(Base):
    # -- periods ---------------------------------------------------------------

    def history(self, args: dict | None = None) -> dict:
        args = args or {}
        start, end = period(args, 60)
        wanted = args.get("metrics") or DEFAULT_METRICS
        if isinstance(wanted, str):
            wanted = [name.strip() for name in wanted.split(",") if name.strip()]
        if unknown := [name for name in wanted if name not in METRICS]:
            raise RequestError(
                f"unknown metric: {', '.join(unknown)}. Known metrics: {', '.join(NAMES)}"
            )
        wanted = list(dict.fromkeys(wanted))
        points = int(number(args.get("points", 60), "points", 0, MAX_POINTS))
        with self._reader() as r:
            stats = r.stats(wanted, start, end)
            series = r.series(wanted, start, end, points) if points else None
            cores = r.cores(start, end) if args.get("per_core") else None
            cpu = r.cpu_source(start, end)
            cards = r.gpu_cards(start, end)
        out = {
            "from": iso(start),
            "to": iso(end),
            "coverage": self._coverage(stats["samples"], start, end),
            "resolution": stats["resolution"],
            "metrics": self._metrics(wanted, stats, cpu),
        }
        if any(name.startswith("gpu_") for name in wanted):
            out |= self._if_cards_changed(cards)
        if cores is not None:
            out["per_core"] = {"unit": "°C", "source": cpu, "available": bool(cores), "rows": cores}
        if series:
            columns = [(name, part) for name in wanted for part in ("avg", "max")]
            out["series"] = {
                "bucket_seconds": round(series["bucket_ms"] / 1000, 1),
                "columns": ["ts_ms", *(f"{name}.{part}" for name, part in columns)],
                "rows": [
                    [row["ts"], *(row[f"{name}_{part}"] for name, part in columns)]
                    for row in series["rows"]
                ],
                "note": "a missing bucket means nothing was sampled then",
            }
        return out

    def _metrics(self, names: list[str], stats: dict, cpu: str) -> dict:
        out = {}
        for name in names:
            unit, _, description = METRICS[name]
            values = stats["metrics"][name]
            about = {
                "unit": unit,
                "source": self._metric_source(name, cpu),
                "description": description,
            }
            if values["max"] is None:
                out[name] = about | unavailable(NOTHING_STORED)
                continue
            out[name] = {**about, "available": True, **_extremes(values)}
            if values["samples"] < 0.95 * stats["samples"]:
                percent = round(100 * values["samples"] / stats["samples"], 1)
                out[name]["note"] = f"it gave a reading in only {percent}% of the samples"
        return out

    @staticmethod
    def _if_cards_changed(cards: list[dict]) -> dict:
        if len(cards) < 2:
            return {}
        return {
            "graphics_cards": [{"since": iso(row["ts"]), "name": row["card"]} for row in cards],
            "graphics_cards_note": OTHER_CARD,
        }

    def peaks(self, args: dict | None = None) -> dict:
        args = args or {}
        start, end = period(args, DAY)
        kind = args.get("kind", "cpu")
        if kind not in ("cpu", "gpu"):
            raise RequestError("'kind' must be cpu or gpu")
        limit = int(number(args.get("limit", 5), "limit", 1, 100))
        with self._reader() as r:
            rows = r.peaks(kind, start, end, limit)
            source = r.cpu_source(start, end) if kind == "cpu" else self._gpu_source()
            cards = r.gpu_cards(start, end) if kind == "gpu" else []
        note = "programs by CPU use in the seconds before that moment"
        if kind == "gpu":
            note += ". This does not show who used the GPU"
        return {
            "from": iso(start),
            "to": iso(end),
            "kind": kind,
            "meaning": "the hottest moment of each 10-minute window, hottest first",
            "source": source,
            "programs_note": note,
            **self._if_cards_changed(cards),
            "peaks": [self._peak(row) for row in rows],
        }

    # -- heat --------------------------------------------------------------------

    def heat_report(self, args: dict | None = None) -> dict:
        """Every heat sensor: now, over a period, and against earlier days at the same load."""
        args = args or {}
        start, end = period(args, 60)
        points = int(number(args.get("points", 0), "points", 0, MAX_POINTS))
        live = self.live
        with self._reader() as r:
            sensors = self.heat.sensors(r, live)
            seen = self.heat.period(r, sensors, start, end, points or 1)
            compared = self.heat.compare(r, sensors, max(start, end - DAY * 60_000), end)
            cards = r.gpu_cards(start, end)
        now = self.heat.now(sensors, live)
        change = compared.pop("change", {})
        out = {
            "from": iso(start),
            "to": iso(end),
            "unit": "°C",
            "live": bool(live),
            "sensors": [self._heat_row(sensor, now, seen["stats"], change) for sensor in sensors],
            "comparison": {
                **compared,
                "recent": [iso(at) for at in compared["recent"]],
                "earlier": [iso(at) for at in compared["earlier"]],
            },
            "note": "name_is_certain=false: the motherboard's chip gives numbers only, and the name"
            f" comes from the board's file and was not confirmed. {ROOM}",
            **self._if_cards_changed(cards),
        }
        if points:
            series = seen["series"]
            out["series"] = {
                "start_ms": series["start"],
                "step_ms": series["step_ms"],
                "average": series["avg"],
                "power_w": series["power"],
            }
        return out

    @staticmethod
    def _heat_row(sensor: dict, now: dict, stats: dict, change: dict) -> dict:
        sensor_id = sensor["id"]
        values = stats.get(sensor_id)
        measured = unavailable(NOTHING_STORED)
        if values:
            measured = _extremes({**values, "max_at": values["max_ts"]})
        return {
            "id": sensor_id,
            "group": sensor["group"],
            "name": sensor["name"],
            "raw_name": sensor["raw"],
            "hardware": sensor["hardware"],
            "place": sensor["place"],
            "name_is_certain": sensor["name_is_certain"],
            "key": sensor["key"],
            "limit": sensor["limit"],
            "now": now.get(sensor_id),
            **measured,
            "change_at_same_load": change.get(sensor_id),
        }

    def _heat_view(
        self, r: History, sensors: list[dict], minutes: float, points: int = 180
    ) -> dict:
        view = self.heat.overview(r, sensors, minutes, points)
        # the page draws the averages; its power chart has its own series
        lines = {
            name: values for name, values in view["series"].items() if name not in ("max", "power")
        }
        return {
            "unit": "°C",
            "groups": {group: t(name) for group, name in GROUPS.items()},
            "sensors": [_without("column", sensor) for sensor in sensors],
            **view,
            "series": lines,
        }

    # -- alerts ------------------------------------------------------------------

    def alert_list(self, args: dict | None = None) -> dict:
        args = args or {}
        start, end = period(args, 7 * DAY)
        limit = int(number(args.get("limit", 20), "limit", 1, 200))
        with self._reader() as r:
            rows = r.alerts(start, end, limit)
        active = self.collector.alerts.active.values() if self.collector else ()
        active_ids = {alert["id"] for alert in active}
        alerts = [self._alert(row, row["id"] in active_ids) for row in rows]
        sample = self.live["sample"] if self.live else {}
        return {
            "from": iso(start),
            "to": iso(end),
            "active_now": [alert["rule"] for alert in alerts if alert["active"]],
            "alerts": alerts,
            "rules": [self._rule(rule, sample) for rule in self.cfg["alerts"]],
            "notifications_enabled": self.cfg["notifications"],
        }

    @staticmethod
    def _alert(row: dict, active: bool) -> dict:
        detail = json.loads(row["detail"] or "{}")
        if row["metric"] in METRICS:
            unit = METRICS[row["metric"]][0]
        else:
            unit = detail.get("unit") or "°C"
        return {
            "id": row["id"],
            "rule": row["rule"],
            "title": t(row["title"]),
            "severity": row["severity"],
            "metric": row["metric"],
            "unit": unit,
            "threshold": row["threshold"],
            "worst": row["worst"],
            "started": iso(row["started"]),
            "ts": row["started"],
            "ended": iso(row["ended"]),
            "active": active,
            "notification_shown": bool(row["notified"]),
            "top_programs": detail.get("top", []),
        }

    @staticmethod
    def _rule(rule: dict, sample: dict) -> dict:
        _, unit = watched(rule, sample)
        title = t(rule["title"]) if rule.get("title") else None
        return {**_without("title", rule), "title": title, "unit": unit}

    # -- jobs --------------------------------------------------------------------

    def job_list(self, args: dict | None = None) -> dict:
        limit = int(number((args or {}).get("limit", 20), "limit", 1, 200))
        with self._reader() as r:
            return {
                "jobs": [
                    self._job_row(job, r.cpu_source(job["started"], job["ended"] or now_ms()))
                    for job in r.jobs(limit)
                ]
            }

    @staticmethod
    def _job_row(job: dict, cpu: str) -> dict:
        running = job["ended"] is None
        summary = json.loads(job["summary"] or "{}")
        hottest = summary.get("metrics", {}).get("cpu_temp_max", {}).get("max")
        why = "still running: ask for its report" if running else "nothing was measured"
        return {
            "id": job["id"],
            "name": job["name"],
            "note": job["note"],
            "started": iso(job["started"]),
            "ts": job["started"],
            "ended": iso(job["ended"]),
            "running": running,
            "duration_seconds": _seconds(job),
            "cpu_temp_max": reading(hottest, "°C", cpu, why),
        }

    def job_report(self, args: dict | None = None) -> dict:
        key = (args or {}).get("job")
        if key in (None, ""):
            raise RequestError("'job' is needed: a job's id or name. list_jobs shows them")
        with self._reader() as r:
            job = r.job(key)
            if not job:
                raise RequestError(f"no job has the id or name {key!r}. list_jobs shows them")
            running = job["ended"] is None
            if running or not job["summary"]:
                end = job["ended"] or now_ms()
                summary = self._summary(r, job["id"], job["started"], end)
            else:
                summary = json.loads(job["summary"])
        if "heat" in summary:  # the series is for the page; get_heat gives one for any period
            summary["heat"] = _without("series", summary["heat"])
        return {
            "id": job["id"],
            "name": job["name"],
            "note": job["note"],
            "started": iso(job["started"]),
            "ended": iso(job["ended"]),
            "running": running,
            "duration_seconds": _seconds(job),
            "scope": "the whole PC while the job ran, including every other program",
            **summary,
        }

    def _summary(self, r: History, job_id: int, start: int, end: int) -> dict:
        """The part of a report that is kept when the job ends."""
        stats = r.stats(JOB_METRICS, start, end)
        cpu = r.cpu_source(start, end)
        metrics = {}
        for name in JOB_METRICS:
            values = stats["metrics"][name]
            about = {"unit": METRICS[name][0], "source": self._metric_source(name, cpu)}
            if values["max"] is not None:
                metrics[name] = {**_extremes(values), **about}
            elif not name.startswith("disk"):  # a PC has fewer disks than there are columns
                metrics[name] = {"max": None, **about, **unavailable(NOTHING_STORED)}
        hottest = r.peaks(f"job:{job_id}", start, end, 1)
        heat = self.heat.measurement(r, self.heat.sensors(r, self.live), start, end)
        return {
            "coverage": self._coverage(stats["samples"], start, end),
            "metrics": metrics,
            "per_core": r.cores(start, end),
            "heat": heat,
            "hottest_moment": self._peak(hottest[0]) if hottest else None,
            "alerts": [
                {
                    "rule": alert["rule"],
                    "severity": alert["severity"],
                    "started": iso(alert["started"]),
                    "worst": alert["worst"],
                }
                for alert in r.alerts(start, end, 20)
            ],
        }

    def _measurements(self, r: History, sensors: list[dict]) -> list[dict]:
        """The last jobs with their heat, for the page."""
        out = []
        for job in r.jobs(MEASUREMENTS):
            start = job["started"]
            end = job["ended"] or now_ms()
            heat = json.loads(job["summary"] or "{}").get("heat")
            if not heat and end - start >= 1000 and r.has_samples(start, end):
                heat = self.heat.measurement(r, sensors, start, end)
            out.append(
                {
                    "id": job["id"],
                    "name": job["name"],
                    "note": job["note"],
                    "started": iso(start),
                    "ts": start,
                    "ended": iso(job["ended"]),
                    "running": job["ended"] is None,
                    "duration_seconds": _seconds(job),
                    "heat": heat,
                }
            )
        return out
