"""What every answer is built from: values with a unit, periods, and the way to the data.

A number always comes with a unit, a time and a source. A number that could not be read is null,
with "available": false and a reason. It is never estimated.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .. import hardware as hw
from .. import own
from ..hardware import SRC_NVML, SRC_READER
from ..heat import Heat
from ..history import History
from ..look import Look
from ..mood import Mood
from ..store import METRICS, Store, now_ms

NOT_AVAILABLE = "not available"
OFFLINE = "the monitor is not running"
START_IT = "Start it with ThisIsWarm.exe"
NOTHING_STORED = "no reading was stored for this period"
MAX_POINTS = 500
TEN_YEARS = 60 * 24 * 3650  # minutes

SRC_OWN = "own_file"  # a file that a person's own program writes: see own.py
SRC_DISKS = "windows_storage_ioctl"
# While the monitor runs it knows which one it is. The history alone does not.
GPU_SOURCE = f"{SRC_NVML} for an NVIDIA card, {SRC_READER} for any other"
DISK_SOURCE = f"{SRC_DISKS}, or {SRC_READER} for a disk that Windows gives no temperature of"
#: what NVIDIA's own library may say of a card that is not the main one. The rest is the reader's
SECOND_CARD = (("Temperature", "GPU Core"), ("Power", "GPU Package"))


class RequestError(ValueError):
    """The caller asked for something impossible. The text says what to change."""


def iso(ms: int | None) -> str | None:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000).astimezone().isoformat(timespec="seconds")


def unavailable(reason: str) -> dict:
    """The words of an answer that has no numbers."""
    return {"available": False, "status": NOT_AVAILABLE, "reason": reason}


def reading(value, unit: str, source: str, reason: str | None = None) -> dict:
    if value is None:
        why = unavailable(reason or "the sensor gave no value")
        return {"value": None, "unit": unit, "source": source, **why}
    return {"value": value, "unit": unit, "available": True, "source": source}


def parse_time(value, name: str) -> int:
    """ISO 8601 (local time when it has no offset) or epoch milliseconds."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise RequestError(f"'{name}' must be an ISO 8601 time or epoch milliseconds")
    is_number = not isinstance(value, str) or value.isdecimal()
    try:
        ms = int(value) if is_number else int(datetime.fromisoformat(value).timestamp() * 1000)
        is_too_small = is_number and ms < 10**12
        if not is_too_small:
            iso(ms)  # Windows converts no time before 1970 or after 3000, and answers contain it
    except (ValueError, OverflowError, OSError) as e:
        raise RequestError(
            f"'{name}' is not a time this tool understands: {str(value)[:40]!r}."
            " Example: 2026-01-31T14:30:00"
        ) from e
    if is_too_small:
        raise RequestError(f"'{name}' as a number must be epoch milliseconds")
    return ms


def number(value, name: str, low: float, high: float) -> float:
    try:
        found = float(value)
    except (TypeError, ValueError, OverflowError) as e:
        raise RequestError(f"'{name}' must be a number") from e
    if not low <= found <= high:
        raise RequestError(f"'{name}' must be from {low:g} to {high:g}")
    return found


def period(args: dict, default_minutes: float) -> tuple[int, int]:
    """The start and the end that a question asks for, in milliseconds."""
    now = now_ms()
    if args.get("start") is None:
        if args.get("end") is not None:
            raise RequestError("'end' needs 'start' too")
        minutes = number(args.get("minutes", default_minutes), "minutes", 0.1, TEN_YEARS)
        return now - int(minutes * 60_000), now
    start = parse_time(args["start"], "start")
    end = now if args.get("end") is None else parse_time(args["end"], "end")
    if end <= start:
        raise RequestError("the period is empty: 'end' must be after 'start'")
    return start, end


class Base:
    """What all the answers share.

    The collector and the store are there only while the monitor runs.
    """

    def __init__(
        self,
        cfg: dict,
        db: Path,
        collector=None,
        store: Store | None = None,
        pc: dict | None = None,
    ) -> None:
        self.cfg = cfg
        self.db = db
        self.collector = collector
        self.store = store
        self.watcher = None
        self.software = None
        self.pc = pc or hw.pc(cfg["pc_kind"])
        self.heat = Heat(cfg, self.pc["board_file"])
        self.look = Look(cfg, db.parent)
        self.mood = Mood()

    @property
    def live(self) -> dict | None:
        """The last sample and everything that was read with it. None: nothing was read yet."""
        return self.collector.live if self.collector else None

    def _reader(self) -> History:
        if self.store:
            self.store.flush()  # so that answers include the last few seconds
        elif not self.db.exists():
            raise RequestError(
                f"there is no history yet, and the monitor is not running. {START_IT}"
            )
        return History(self.db)

    def _need_store(self, so: str) -> Store:
        """The history, to write into it. so: what cannot be done while the monitor is off."""
        if not self.store:
            raise RequestError(f"{OFFLINE}, so {so}. {START_IT}")
        return self.store

    def _coverage(self, samples: int, start: int, end: int) -> dict:
        expected = max(1.0, (end - start) / 1000 / self.cfg["sample_seconds"])
        percent = min(100.0, round(100 * samples / expected, 1))
        out = {"samples": samples, "percent_of_period": percent}
        if percent < 95:
            out["note"] = (
                "the monitor was not sampling during part of this period, so a hotter moment may be"
                " missing"
            )
        return out

    @staticmethod
    def _peak(peak: dict) -> dict:
        core = peak.get("core")
        return {
            "time": iso(peak["ts"]),
            "ts": peak["ts"],
            "value": peak["value"],
            "unit": "°C",
            **({} if core is None else {"core": core}),
            "cpu_power_w": peak.get("cpu_power"),
            "cpu_load_percent": peak.get("cpu_load"),
            "gpu_temp_c": peak.get("gpu_temp"),
            "gpu_load_percent": peak.get("gpu_load"),
            "gpu_power_w": peak.get("gpu_power"),
            "top_programs": peak.get("top", []),
        }

    # -- where a reading comes from ---------------------------------------------

    def _gpu_source(self) -> str:
        """Where the readings of the main graphics card come from."""
        live = self.live
        card = live["gpu"] if live else {}
        return card.get("source") or GPU_SOURCE

    def _disk_source(self, index: int) -> str:
        live = self.live
        for disk in live["disks"] if live else ():
            if disk["index"] == index:
                return disk.get("source") or SRC_DISKS
        return DISK_SOURCE

    def _metric_source(self, metric: str, cpu: str) -> str:
        """The source of a metric. cpu: where the readings of the CPU came from in that period."""
        _, source, _ = METRICS[metric]
        if source == "cpu_sensors":
            return cpu
        if source == "gpu_sensors":
            return self._gpu_source()
        if source == SRC_DISKS:
            return self._disk_source(int(metric.removeprefix("disk").removesuffix("_temp")))
        return source

    def _sensor_source(self, sensor: dict) -> str:
        """The source of a sensor that is not a metric: a row of hardware.extras, now or stored."""
        kind = sensor["hardware_type"]
        key = sensor["key"]
        if kind == own.HARDWARE:
            return SRC_OWN
        if kind == "Disk":  # /disk/4/temperature
            return self._disk_source(int(key.split("/")[2]))
        if kind == "GpuNvidia" and (sensor["type"], sensor["name"]) in SECOND_CARD:
            live = self.live
            for card in live["gpus"] if live else ():
                if key.startswith(f"{card['id']}/"):
                    return card["source"]
            return GPU_SOURCE
        return SRC_READER

    def _label(self, sensor: dict) -> dict:
        """A sensor with its best name: a person's own, then the board's file, then a known one."""
        key = sensor["key"]
        name = self.cfg["sensor_names"].get(key)
        board = (self.pc["board_file"] or {}).get("sensors", {}).get(key)
        if not name and board:
            name = hw.say(board["name"])
        elif not name and sensor["hardware_type"] != own.HARDWARE:
            name = hw.known_name(sensor["type"], sensor["name"])[1]
        return {
            "key": key,
            "name": name or sensor["name"],
            **({"sensor": sensor["name"]} if name else {}),
            "type": sensor["type"],
            "unit": sensor["unit"],
            "hardware": sensor["hardware"],
        }
