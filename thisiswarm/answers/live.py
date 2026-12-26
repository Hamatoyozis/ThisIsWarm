"""Now: the state of the monitor, the last reading, and every sensor."""
from __future__ import annotations

import time

from .. import __version__, config
from .. import hardware as hw
from .. import lang, own, report
from ..hardware import SRC_NVML, SRC_READER
from ..lang import N, t
from ..sensors import SRC_CORETEMP
from ..store import METRICS, now_ms
from .common import (
    DISK_SOURCE,
    GPU_SOURCE,
    MAX_POINTS,
    NOTHING_STORED,
    OFFLINE,
    SRC_DISKS,
    SRC_OWN,
    START_IT,
    Base,
    RequestError,
    iso,
    number,
    period,
    reading,
    unavailable,
)

TEMPS = ["cpu_temp_max", "cpu_temp_avg", "gpu_temp"]
#: why there is no CPU temperature, for the page and the widgets
MISSING = {
    "virtual": N(
        "This is a virtual machine. The sensors of the PC itself cannot be reached from inside it,"
        " so load, memory, disks and programs are shown."
    ),
    "reader_off": N(
        "No CPU temperature: the sensor reader is not running. The control centre starts it, and"
        " Windows asks for an administrator's approval."
    ),
    "no_reader": N(
        "No CPU temperature: this copy came without the sensor reader. The installer brings it."
    ),
    "no_driver": N(
        "No CPU temperature: the PawnIO driver is not installed, and without it the sensors of the"
        " CPU and of the motherboard cannot be read."
    ),
    "no_cpu_sensor": N(
        "This CPU gave no temperature. The other sensors are shown as usual. A hardware report"
        " helps to add support for it."
    ),
}

#: what the page and the widgets get of every graphics card
CARD = (
    "name maker integrated source temp hot_spot load power clock fan fan_rpm mem_used_mb "
    "mem_total_mb power_limit slowdown_temp"
).split()
#: the units of everything the library can give, also of what the monitor does not keep
ALL_UNITS = hw.UNITS | {
    "Clock": "MHz",
    "Load": "%",
    "Control": "%",
    "Data": "GB",
    "SmallData": "MB",
    "Throughput": "B/s",
    "Factor": "",
    "Current": "A",
}
#: the values of the main graphics card that have no history: name -> (where it is, unit)
CARD_ONLY_NOW = {
    "fan_rpm": ("fan_rpm", "RPM"),
    "power_limit": ("power_limit", "W"),
    "slowdown_temp": ("slowdown_temp", "°C"),
    "memory_used": ("mem_used_mb", "MB"),
    "memory_total": ("mem_total_mb", "MB"),
}
#: the columns of get_sensors
COLUMNS = ["key", "name", "type", "value", "unit", "has_history"]
MEGABYTE = 1024 * 1024
NAMES_LIVE = 30  # seconds. The list of heat sensors is made again after that


class Live(Base):
    # -- the monitor itself ------------------------------------------------------

    def status(self, args: dict | None = None) -> dict:
        out: dict = {
            "version": __version__,
            "running": self.collector is not None,
            "timestamp": iso(now_ms()),
        }
        if self.collector:
            out |= self._running()
        else:
            out["note"] = f"{OFFLINE}: history can be read, live readings cannot. {START_IT}"
        if self.db.exists():
            with self._reader() as r:
                first, last = r.span()
            out["history"] = {
                "from": iso(first),
                "to": iso(last),
                "size_mb": round(self.db.stat().st_size / MEGABYTE, 1),
                "every_sample_kept_days": self.cfg["keep_raw_days"],
                "minute_data_kept_days": self.cfg["keep_minute_days"],
            }
        out["metrics"] = self._units()
        return out

    def _running(self) -> dict:
        """What only a running monitor can say of itself."""
        collector = self.collector
        live = collector.live
        up = max(0.001, time.time() - collector.started_ms / 1000)  # seconds
        out = {
            "running_since": iso(collector.started_ms),
            "last_sample": iso(live["sample"]["ts"]) if live else None,
            "sample_every_seconds": self.cfg["sample_seconds"],
            "sample_errors": collector.errors,
            "monitor_own_cpu": {
                "value": round(100 * time.process_time() / up, 2),
                "unit": "% of one CPU thread, average since start",
            },
            "sources": self._sources(live),
            "active_alerts": list(collector.alerts.active),
            "notifications_muted_until": iso(self.store.muted()) if self.store else None,
        }
        if self.watcher:
            out["watcher"] = {
                "windows_checks_failed": dict(self.watcher.errors),
                "helper_cpu_seconds": round(self.watcher.child_cpu, 1),
            }
        if self.software:
            out["software"] = self.software.status()
        return out

    @staticmethod
    def _units() -> dict:
        """What every metric is. Which of two sources it comes from depends on the PC."""
        sources = {
            "cpu_sensors": f"{SRC_READER}, or {SRC_CORETEMP} when it is off",
            "gpu_sensors": GPU_SOURCE,
            SRC_DISKS: DISK_SOURCE,
        }
        return {
            name: {"unit": unit, "source": sources.get(source, source), "description": description}
            for name, (unit, source, description) in METRICS.items()
        }

    def _sources(self, live: dict | None) -> dict:
        """Which of the ways to a reading work on this PC, and why the others do not."""
        if not live:
            return {}

        def state(part: dict) -> dict:
            return {"available": True} if part["ok"] else unavailable(part["reason"])

        cpu = live["cpu"]
        reader = live["hardware"]
        out = {
            "cpu_readings_from": cpu.get("source"),
            SRC_READER: state(reader),
            SRC_NVML: state(live["nvidia"]),
            "graphics_cards": [
                {"name": card["name"], "main": n == 0, "source": card["source"]}
                for n, card in enumerate(live["gpus"])
            ],
            "windows_kernel": {"available": live["windows"]["load"] is not None},
            SRC_DISKS: {"available": any(disk["temp"] is not None for disk in live["disks"])},
        }
        if reader["ok"]:
            out[SRC_READER] |= {"library": reader.get("library"), "driver": reader.get("driver")}
        if not cpu["ok"]:
            out["cpu"] = state(cpu)
        return out

    # -- the last reading --------------------------------------------------------

    def current(self, args: dict | None = None) -> dict:
        """The last reading of everything, and what each value was since the monitor started."""
        live = self.live
        if live is None:
            return self._nothing_yet()
        sample = live["sample"]
        memory = live["windows"]["memory"]
        age = now_ms() - sample["ts"]
        return {
            "available": True,
            "timestamp": iso(sample["ts"]),
            "ts": sample["ts"],
            "age_seconds": round(age / 1000, 1),
            "fresh": age <= self._fresh_limit_ms(),
            "statistics_since": iso(self.collector.started_ms),
            "pc": self._pc(live),
            "mood": self._mood(sample, live["cpu"].get("tjmax")),
            "cpu": self._cpu(live),
            "gpu": self._main_card(live),
            "gpus": [self._card(card, n) for n, card in enumerate(live["gpus"])],
            "heat": self._heat_short(live),
            "memory": {
                "used": self._cell(live, "mem_used"),
                "total": reading(memory["total_mb"] if memory else None, "MB", "windows_kernel"),
            },
            "disks": [self._disk(disk) for disk in live["disks"]],
            "top_programs": {
                "source": "windows_kernel",
                "units": {"cpu_percent": "% of the whole CPU", "ram_mb": "MB"},
                "rows": sample["top"],
            },
            "sensors": self._extras(live),
            "active_alerts": list(self.collector.alerts.active),
            "whole_pc_power": reading(
                None,
                "W",
                "none",
                "no sensor on this PC reports it. CPU and GPU power alone do not show the load on"
                " the power supply",
            ),
        }

    def _nothing_yet(self) -> dict:
        if self.collector:
            why = "the monitor has just started and has no reading yet"
        else:
            why = f"{OFFLINE}. {START_IT}"
        out = {"timestamp": iso(now_ms()), **unavailable(why)}
        if not self.collector and self.db.exists():
            with self._reader() as r:
                last = r.last_sample()
            if last:
                out["last_known"] = {
                    "warning": "old data, not a current reading",
                    "timestamp": iso(last["ts"]),
                    **{name: last[name] for name in [*TEMPS, "cpu_power"]},
                }
        return out

    def _fresh_limit_ms(self) -> int:
        """Three samples may be missing, with three seconds to spare."""
        return int(self.cfg["sample_seconds"] * 3000 + 3000)

    def _cell(self, live: dict, metric: str, reason: str | None = None) -> dict:
        """One value of the sample, with its unit, its source and what it was since the start."""
        unit, source, _ = METRICS[metric]
        sources = {
            "cpu_sensors": live["cpu"].get("source") or SRC_READER,
            "gpu_sensors": live["gpu"].get("source") or "none",
        }
        out = reading(live["sample"].get(metric), unit, sources.get(source, source), reason)
        if metric in self.collector.stats:
            digits = 4 if metric == "cpu_vid" else 1
            out["since_start"] = self.collector.stats[metric].out(digits)
        return out

    def _mood(self, sample: dict, tj_max: float | None) -> dict | None:
        if not self.cfg["mood"]:
            return None
        hottest = sample.get("cpu_temp_max")
        cpu = None if hottest is None else hottest + 100 - (tj_max or 100)
        virtual = self.pc["kind"] == "virtual"
        return self.mood.say([cpu, sample.get("gpu_temp")], sample["ts"], virtual)

    def _cpu(self, live: dict) -> dict:
        cpu = live["cpu"]
        why = cpu.get("reason")
        source = cpu.get("source") or SRC_READER
        tj_max = cpu.get("tjmax")
        hottest = live["sample"].get("cpu_temp_max")
        margin = None if tj_max is None or hottest is None else round(tj_max - hottest, 1)
        has_cores = any(temp is not None for temp in cpu["temps"])
        no_core = why
        if cpu["ok"] and not has_cores:
            no_core = "this CPU gives one temperature for the whole chip, not one for each core"
        rows = self._cores(cpu)
        return {
            "name": cpu.get("name"),
            "temp_max": self._cell(live, "cpu_temp_max", why) | {"of": cpu["temp_of"]},
            "temp_avg": self._cell(live, "cpu_temp_avg", no_core),
            "tj_max": reading(tj_max, "°C", source, why),
            "margin_to_tj_max": reading(margin, "°C", source, why),
            "package_power": self._cell(live, "cpu_power", why),
            "tdp": reading(cpu.get("tdp"), "W", source, why),
            "clock": self._cell(live, "cpu_clock", why),
            "vid": self._cell(live, "cpu_vid", why),
            "load_total": self._cell(live, "cpu_load"),
            "effective_clock": reading(
                None, "MHz", source, "no source on this PC gives it to other programs"
            ),
            "cores": {
                "available": bool(rows),
                "temperatures": has_cores,
                **({} if has_cores else {"reason": no_core}),
                "units": {
                    **{name: "°C" for name in ("temp", "min", "avg", "max")},
                    "load": "%",
                    "clock": "MHz",
                },
                "source": source,
                "rows": rows,
            },
        }

    def _cores(self, cpu: dict) -> list[dict]:
        """An AMD Ryzen has cores with a load and a clock but no temperature of their own: they are
        listed all the same."""
        return [
            {
                "core": i,
                "label": cpu["labels"][i],
                "temp": temp,
                **self.collector.core_stats[i].out(),
                "load": cpu["loads"][i],
                "clock": cpu["clocks"][i],
            }
            for i, temp in enumerate(cpu["temps"])
        ]

    def _main_card(self, live: dict) -> dict:
        """The graphics card whose history is kept, with a unit and a source for every value."""
        card = live["gpu"]
        why = card.get("reason")
        source = card.get("source") or "none"
        out = {name: card.get(name) for name in ("name", "maker", "integrated")}
        for name in ("temp", "load", "power", "clock", "fan"):
            out[name] = self._cell(live, f"gpu_{name}", why)
        for name, (key, unit) in CARD_ONLY_NOW.items():
            out[name] = reading(card.get(key), unit, source, why)
        return out

    @staticmethod
    def _card(card: dict, n: int) -> dict:
        """One graphics card in short; null is a value that this card does not give."""
        return {
            "id": "gpu" if n == 0 else f"gpu{n + 1}",
            "title": hw.card_name(card, n),
            "main": n == 0,
            **{name: card.get(name) for name in CARD},
        }

    @staticmethod
    def _disk(disk: dict) -> dict:
        source = disk.get("source") or SRC_DISKS
        return {
            "index": disk["index"],
            "name": disk["name"],
            "bus": disk["bus"],
            "temp": reading(disk["temp"], "°C", source, disk["reason"]),
            "warning_temp": reading(
                disk["warning"], "°C", SRC_DISKS, "the disk does not state one"
            ),
        }

    # -- the PC ------------------------------------------------------------------

    def _missing(self, live: dict) -> str | None:
        """What keeps the CPU's temperature away, if something does: a key of MISSING."""
        reader = live["hardware"]
        if live["cpu"]["ok"]:
            return None
        if self.pc["kind"] == "virtual":
            return "virtual"
        if not reader["ok"]:
            return "reader_off" if config.READER.is_file() else "no_reader"
        return "no_cpu_sensor" if reader["driver"] else "no_driver"

    def _pc(self, live: dict) -> dict:
        """What kind of PC this is, which picture fits it, and what keeps readings away."""
        pc = self.pc
        missing = self._missing(live)
        file = pc["board_file"]
        picture = self._picture()
        is_this_board = bool(file) and picture == file.get("model")
        # On a picture of another board, the sensors stand where the board's file says they are.
        places = {}
        if file and not is_this_board and picture != "laptop":
            sensors = file["sensors"].values()
            places = {
                sensor["id"]: sensor["at"]
                for sensor in sensors
                if sensor.get("id") and sensor.get("at")
            }
        return {
            "kind": pc["kind"],
            "maker": pc["maker"],
            "board": pc["board"],
            "picture": picture,
            "picture_is_this_board": is_this_board,
            "picture_is_own": (self.look.models_own / picture / "board.bin").is_file(),
            "at": places,
            "board_file": bool(file),
            "board_names_certain": file["certain"] if file else None,
            "missing": missing,
            "message": t(MISSING[missing]) if missing else None,
            "parts": hw.places(live["disks"], live["gpus"]),
            **({"recording": pc["recording"]} if pc.get("recording") else {}),
        }

    def _picture(self) -> str:
        """The model that the page draws: the chosen one, or the one that fits this PC."""
        chosen = self.look.model
        picture = self.pc["picture"] if chosen == "auto" else chosen
        if self.look.model_folder(picture):
            return picture
        return "laptop" if self.pc["kind"] == "laptop" else "desktop"

    # -- sensors -----------------------------------------------------------------

    def _heat_short(self, live: dict) -> list[dict]:
        """Every heat sensor except the cores, with its short name.

        The list is made again every half a minute, the readings every time.
        """

        def make() -> list[dict]:
            with self._reader() as r:
                return self.heat.sensors(r, live)

        key = ("short", lang.now, len(live["sample"].get("extras") or []))
        sensors = [
            sensor
            for sensor in self.heat.cached(key, NAMES_LIVE, make)
            if not str(sensor["column"]).startswith("core:")
        ]
        now = self.heat.now(sensors, live)
        return [
            {
                "id": sensor["id"],
                "name": sensor["short"],
                "group": sensor["group"],
                "temp": now[sensor["id"]],
            }
            for sensor in sensors
        ]

    def _extras(self, live: dict) -> dict:
        """The sensors of the motherboard and the disks, and the ones that a person added."""
        reader = live["hardware"]
        rows = []
        for sensor in live["sample"]["extras"]:
            if sensor["value"] is None:
                continue
            digits = 3 if sensor["unit"] == "V" else 1
            since = self.collector.extra_stats[sensor["key"]].out(digits)
            is_own = sensor["hardware_type"] == own.HARDWARE
            rows.append(
                [
                    sensor["key"],
                    self._label(sensor)["name"],
                    sensor["type"],
                    t("a file of yours") if is_own else sensor["hardware"].strip(),
                    sensor["value"],
                    sensor["unit"],
                    since["min"],
                    since["avg"],
                    since["max"],
                    self._sensor_source(sensor),
                ]
            )
        return {
            "available": True,
            "source": SRC_READER,
            # the widgets find a value by its place: a new column goes to the end
            "columns": [
                *("key", "name", "type", "hardware", "value", "unit"),
                *("min", "avg", "max", "source"),
            ],
            "rows": rows,
            "note": "a name such as 'Temperature #3' or 'Voltage #1' is all the motherboard's chip"
            " says: what it measures is not known. min, avg and max are since the monitor started",
            **({} if reader["ok"] else unavailable(reader["reason"])),
        }

    def sensors(self, args: dict | None = None) -> dict:
        """Every sensor now, or the history of one of them."""
        args = args or {}
        return self._one_sensor(args["key"], args) if args.get("key") else self._every_sensor()

    def _every_sensor(self) -> dict:
        live = self.live
        if not live:
            raise RequestError(
                f"{OFFLINE}. Give 'key' for stored history; get_status shows how far back it goes"
            )
        reader = live["hardware"]
        extras = live["sample"]["extras"]
        out = {
            "timestamp": iso(reader.get("ts") or now_ms()),
            "source": SRC_READER,
            "available": reader["ok"],
        }
        if rows := self._own_rows(extras):
            out["own"] = {
                "source": SRC_OWN,
                "columns": COLUMNS,
                "rows": rows,
                "note": "written into files by other programs of this person; not checked by the"
                " monitor",
            }
        if not reader["ok"]:
            return out | unavailable(reader["reason"])
        stored = {sensor["key"] for sensor in extras}
        return out | {
            "library": reader["library"],
            "driver": reader["driver"],
            "columns": COLUMNS,
            "hardware": [
                {
                    "name": part["name"].strip(),
                    "type": part["type"],
                    **({"error": part["error"]} if part.get("error") else {}),
                    "rows": [self._sensor_row(*sensor, stored) for sensor in part["sensors"]],
                }
                for part in reader["hardware"]
                if part["sensors"]
            ],
            "note": "null means not available. A generic name such as 'Temperature #3' is all the"
            " chip says: do not guess what it measures",
        }

    def _own_rows(self, extras: list[dict]) -> list[list]:
        return [
            [
                sensor["key"],
                self._label(sensor)["name"],
                sensor["type"],
                sensor["value"],
                sensor["unit"],
                True,
            ]
            for sensor in extras
            if sensor["hardware_type"] == own.HARDWARE
        ]

    def _sensor_row(
        self, key: str, name: str, kind: str, value: float | None, stored: set[str]
    ) -> list:
        name = self.cfg["sensor_names"].get(key, name)
        value = None if value is None else round(value, 3)
        return [key, name, kind, value, ALL_UNITS.get(kind, "?"), key in stored]

    def _one_sensor(self, key: str, args: dict) -> dict:
        start, end = period(args, 24 * 60)
        points = int(number(args.get("points", 60), "points", 0, MAX_POINTS))
        with self._reader() as r:
            channel = next((row for row in r.channels() if row["key"] == key), None)
            if not channel:
                raise RequestError(
                    f"no stored sensor has the key {key!r}. get_sensors without a key lists them;"
                    " has_history says which are stored"
                )
            minutes = r.extra(channel["id"], start, end)
        out = {
            **self._label(channel),
            "source": self._sensor_source(channel),
            "from": iso(start),
            "to": iso(end),
            "resolution": "1 minute",
            "minutes_measured": len(minutes),
        }
        if not minutes:
            return out | unavailable(NOTHING_STORED)
        low_at, low, *_ = min(minutes, key=lambda minute: minute[1])
        high_at, _, _, high, _ = max(minutes, key=lambda minute: minute[3])
        out |= {
            "available": True,
            "min": low,
            "min_at": iso(low_at),
            "avg": _together(minutes)[2],
            "max": high,
            "max_at": iso(high_at),
        }
        if points:
            size = -(-len(minutes) // points)  # rounded up
            out["series"] = {
                "columns": ["ts_ms", "min", "avg", "max"],
                "rows": [_together(minutes[i : i + size]) for i in range(0, len(minutes), size)],
            }
        return out

    def hardware_report(self, args: dict | None = None) -> dict:
        """What this PC's sensors answer, without anything that tells whose PC it is."""
        with_own = bool((args or {}).get("own"))
        if not self.live:
            raise RequestError(f"{OFFLINE}. {START_IT}")
        with self._reader() as r:
            sensors = self.heat.sensors(r, self.live)
        now = self.heat.now(sensors, self.live)
        return report.build(self.pc, self.live, sensors, now, with_own=with_own)


def _together(minutes: list[tuple]) -> list:
    """Some minutes of History.extra as one: the first time, the lowest, the average, the
    highest."""
    seconds = sum(minute[4] for minute in minutes)
    return [
        minutes[0][0],
        min(low for _, low, *_ in minutes),
        round(sum(average * known for _, _, average, _, known in minutes) / seconds, 3),
        max(high for _, _, _, high, _ in minutes),
    ]
