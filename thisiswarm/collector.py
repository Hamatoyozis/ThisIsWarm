"""The sampling loop. One light thread; everything else only reads what it stored."""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from . import hardware as hw
from . import own, sensors
from .alerts import AlertEngine
from .findings import Findings
from .lang import pack
from .store import Store, now_ms

log = logging.getLogger("thisiswarm.collector")

FLUSH_SECONDS = 10
PRUNE_SECONDS = 3600
FAN_TURNED = 120  # seconds that a fan has to turn before standing still means something
FAN_STOPPED = 30  # seconds that it has to stand still


class Running:
    """min, average and max since the monitor started."""

    __slots__ = ("low", "high", "total", "count")

    def __init__(self) -> None:
        self.low: float | None = None
        self.high: float | None = None
        self.total = 0.0
        self.count = 0

    def add(self, value: float | None) -> None:
        if value is None:
            return
        self.low = value if self.low is None else min(self.low, value)
        self.high = value if self.high is None else max(self.high, value)
        self.total += value
        self.count += 1

    def out(self, digits: int = 1) -> dict:
        average = round(self.total / self.count, digits) if self.count else None
        return {"min": self.low, "avg": average, "max": self.high}


class Fan:
    """What is known about a fan."""

    def __init__(self, is_told: bool = False) -> None:
        self.turned = 0  # readings in which it turned since the monitor started
        self.stopped_at: int | None = None
        self.is_told = is_told  # is there a finding that says that it stopped?


class Collector(threading.Thread):
    def __init__(
        self, cfg: dict, store: Store, alerts: AlertEngine, findings: Findings | None = None
    ) -> None:
        super().__init__(name="collector", daemon=True)
        self.cfg = cfg
        self.store = store
        self.alerts = alerts
        self.findings = findings  # where a fan that stopped is written
        self.stop_event = threading.Event()
        self.started_ms = now_ms()
        self.live: dict | None = None  # replaced whole on every sample, never changed in place
        self.stats: dict[str, Running] = {}
        self.core_stats: list[Running] = []
        self.extra_stats: dict[str, Running] = {}
        self.errors = 0
        self.main_card = hw.MainCard(cfg.get("main_gpu", ""))
        self.own = own.Own(store.path.parent / own.FOLDER)
        # A fan may have stopped in an earlier run. Its finding ends when it turns again.
        told = findings.not_over("fan_stopped") if findings else ()
        self._fans = {key.removeprefix("fan:"): Fan(is_told=True) for key in told}

    def run(self) -> None:
        reader, core_temp = sensors.HardwareReader(), sensors.CoreTemp()
        windows, processes = sensors.WindowsStats(), sensors.Processes()
        nvidia, disks = sensors.Nvidia(), sensors.Disks()
        found_disks: list[dict] = []

        def sample() -> None:
            self._sample(
                reader.read(),
                windows.read(),
                nvidia.read(),
                processes.top(),
                found_disks,
                core_temp.read,
            )

        def read_disks() -> None:
            found_disks[:] = disks.read()

        step = float(self.cfg["sample_seconds"])
        due = time.monotonic() + step
        next_disks = next_prune = 0.0
        next_flush = time.monotonic() + FLUSH_SECONDS
        while not self.stop_event.wait(max(0.0, due - time.monotonic())):
            now = time.monotonic()
            # after sleep or a stall, continue from now instead of catching up
            due = due + step if now - due < step else now + step
            if now >= next_disks:
                next_disks = now + self.cfg["disk_seconds"]
                self._try("reading the disks", read_disks)
            self._try("a sample", sample)
            if now >= next_flush:
                next_flush = now + FLUSH_SECONDS
                self._try("writing", self.store.flush)
            if now >= next_prune:
                next_prune = now + PRUNE_SECONDS
                self._try("deleting old rows", lambda: self.store.prune(self.cfg, now_ms()))
        nvidia.close()

    def _try(self, what: str, work: Callable[[], None]) -> None:
        """One part that fails does not stop the others, and does not fill the log."""
        try:
            work()
        except Exception:
            self.errors += 1
            if self.errors <= 20 or self.errors % 1000 == 0:
                log.exception("%s failed (%d so far)", what, self.errors)

    def _sample(
        self,
        hardware: dict,
        windows: dict,
        nvidia: dict,
        top: list[dict],
        disks: list[dict],
        backup: Callable[[], dict],
    ) -> None:
        """One moment, from raw answers to one form.

        backup: reads Core Temp, only when it is needed.
        """
        cpu = hw.processor(hardware, backup, windows)
        cards = self.main_card.order(hw.cards(hardware, nvidia))
        disks = hw.fill_disks(disks, hardware)
        if cards and cards[0].get("silent"):
            gpu = {**cards[0], "ok": False, "reason": f"{cards[0]['name']} does not answer now"}
        elif cards:
            gpu = {"ok": True, **cards[0]}
        else:
            reason = nvidia.get("reason") or "none was found"
            gpu = {"ok": False, "reason": f"no graphics card gives readings: {reason}"}
        extras = hw.extras(hardware, cpu, cards, disks) + self.own.read()
        sample = {
            "ts": now_ms(),
            "top": top,
            "extras": extras,
            **self._cpu_values(cpu),
            "cpu_load": windows["load"],
            "mem_used": windows["memory"]["used_mb"] if windows["memory"] else None,
            **self._disk_values(disks),
        }
        if gpu["ok"]:
            sample["gpu_card"] = hw.card_model(gpu["name"])
            for name in ("temp", "load", "power", "clock", "fan"):
                sample[f"gpu_{name}"] = gpu[name]

        self.store.add(sample)
        self._count(sample)
        self.live = {
            "sample": sample,
            "hardware": hardware,
            "cpu": cpu,
            "windows": windows,
            "gpu": gpu,
            "gpus": cards,
            "nvidia": nvidia,
            "disks": disks,
        }
        self._try("the alerts", lambda: self.alerts.check(sample))
        if self.findings:
            self._try("watching the fans", lambda: self._watch_fans(sample))

    @staticmethod
    def _cpu_values(cpu: dict) -> dict:
        known = [temp for temp in cpu["temps"] if temp is not None]
        values = {
            "cpu_source": cpu.get("source") if cpu["ok"] else None,
            "cpu_temp_max": cpu["temp"],
            "cpu_temp_avg": round(sum(known) / len(known), 1) if known else None,
            "cpu_power": cpu["power"],
            "cpu_clock": cpu["clock"],
            "cpu_vid": cpu["vid"],
        }
        if cpu["names"]:
            values["cores"] = {"t": cpu["temps"], "l": cpu["loads"], "c": cpu["clocks"]}
            values["core_labels"] = cpu["labels"]
        return values

    @staticmethod
    def _disk_values(disks: list[dict]) -> dict:
        """The first four disks have a metric of their own. disk_margin: how many degrees the
        warmest one is away from the limit of its maker."""
        margins = [
            disk["warning"] - disk["temp"]
            for disk in disks
            if disk["temp"] is not None and disk["warning"] is not None
        ]
        values = {f"disk{d['index']}_temp": d["temp"] for d in disks if d["index"] < 4}
        return values | {"disk_margin": min(margins, default=None)}

    def _count(self, sample: dict) -> None:
        for key, value in sample.items():
            if isinstance(value, (int, float)) and key != "ts":
                self.stats.setdefault(key, Running()).add(value)
        temps = (sample.get("cores") or {}).get("t") or []
        while len(self.core_stats) < len(temps):
            self.core_stats.append(Running())
        for running, temp in zip(self.core_stats, temps):
            running.add(temp)
        for sensor in sample["extras"]:
            self.extra_stats.setdefault(sensor["key"], Running()).add(sensor["value"])

    def _watch_fans(self, sample: dict) -> None:
        """A fan that turned for a while and then stands still. One that never turned is not a
        finding, and the fans of graphics cards stop on purpose."""
        ts = sample["ts"]
        for sensor in sample["extras"]:
            is_of_card = sensor["hardware_type"].startswith("Gpu")
            if sensor["type"] != "Fan" or is_of_card or sensor["value"] is None:
                continue
            fan = self._fans.setdefault(sensor["key"], Fan())
            if sensor["value"] > 0:
                if fan.is_told:
                    self.findings.over(f"fan:{sensor['key']}")
                fan.turned += 1
                fan.stopped_at, fan.is_told = None, False
            elif fan.turned * self.cfg["sample_seconds"] >= FAN_TURNED:
                fan.stopped_at = fan.stopped_at or ts
                if not fan.is_told and ts - fan.stopped_at >= FAN_STOPPED * 1000:
                    fan.is_told = True
                    self._tell_stopped(sensor, fan.stopped_at, sample)

    def _tell_stopped(self, sensor: dict, since: int, sample: dict) -> None:
        name = self.cfg["sensor_names"].get(sensor["key"])
        name = name or hw.known_name("Fan", sensor["name"], pack)[1] or sensor["name"]
        detail = pack(
            "It turned before, and now shows 0 RPM. Some boards stop a fan on purpose when it is"
            " cool."
        )
        self.findings.add(
            f"fan:{sensor['key']}",
            "fan_stopped",
            "critical",
            pack("A fan stopped: {0}", name),
            detail,
            "libre_hardware_monitor",
            since,
            sample["ts"],
            1,
            {"key": sensor["key"], "cpu_temp_max": sample.get("cpu_temp_max")},
        )

    def stop(self) -> None:
        self.stop_event.set()
        self.join(timeout=10)
        self.store.close()
