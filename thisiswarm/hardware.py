"""One form for every kind of PC.

The sensor library names things differently for each maker, and each PC has other sensors. This
module is the only place that knows those names. Everything else (history, page, widgets, MCP) sees
the same form on every PC, and a value that the hardware does not give is None. Nothing is
estimated.

  cpu()     Intel: a temperature for every core. AMD Ryzen: one for the chip, one for each chiplet
  cards()   every graphics card, from the NVIDIA driver's own library and from the sensor reader
  extras()  the other sensors that are worth a history
  board()   what is known about this motherboard: boards/*.json
  pc()      desktop, laptop or virtual machine

The sensor reader gives a list of parts: see sensors.HardwareReader. A part has an id, a name, a
type such as Cpu or GpuAmd, and sensors. A sensor is [key, name, type, value], such as
["/intelcpu/0/temperature/8", "CPU Package", "Temperature", 52.0].
"""
from __future__ import annotations

import ctypes
import logging
import re

from . import lang
from .byhand import is_number, is_text, read_json
from .config import ROOT
from .lang import N, t

log = logging.getLogger("thisiswarm.hardware")

SRC_READER = "libre_hardware_monitor"
SRC_NVML = "nvidia_nvml"
BOARDS = ROOT / "boards"
#: the types of sensors that can have a history
UNITS = {"Temperature": "°C", "Fan": "RPM", "Voltage": "V", "Power": "W", "Level": "%"}
DIGITS = {"Temperature": 1, "Fan": 0, "Voltage": 3, "Power": 1, "Level": 0}

# --------------------------------------------------------------------------
# The names that the library uses
#
# To add a chip or a card: run tools/show_sensors.py on a PC that has it, and add the names that it
# shows to the tables here. In a list of names, the first one that has a reading is used.
# --------------------------------------------------------------------------

# -- processors

#: one core: Intel, Intel with two kinds of cores, AMD, and a processor with a single core
CORE = re.compile(r"(?:CPU Core|P-Core|E-Core|Core) #\d+|CPU Core")
#: the load of a core, or of one of the two threads that it runs. The part in () is the core
THREAD = re.compile(r"(CPU Core(?: #\d+)?)(?: Thread #\d+)?")
#: the temperature of a group of cores in an AMD Ryzen
CHIPLET = re.compile(r"CCD(\d+) \(Tdie\)")
#: the temperature of the whole chip. Tctl may hold an offset that AMD adds for the fan, so Tdie
#: comes before it
WHOLE = ("CPU Package", "Core (Tdie)", "Core (Tctl/Tdie)", "Core (Tctl)", "CPU Cores")
CPU_POWER = ("CPU Package", "Package")
#: the voltage that a core of an AMD asks for. Others have one for all the cores: "CPU Core"
CORE_VOLTAGE = re.compile(r"Core #\d+ VID")
#: what is not a part of the name in "Intel(R) Core(TM) i5-9400 CPU @ 2.90GHz"
CPU_NAME_EXTRAS = re.compile(r"\((?:R|TM)\)| CPU| Processor| @.*| \d+-Core")

# -- graphics cards

MAKERS = {"GpuNvidia": "NVIDIA", "GpuAmd": "AMD", "GpuIntel": "Intel"}
CARD_TEMPERATURE = ("GPU Core", "GPU")
CARD_POWER = ("GPU Package", "GPU Total", "GPU PPT", "GPU Power", "GPU Core")
#: before "Used" and "Total": what the maker's library says, then what Windows says
CARD_MEMORY = ("GPU Memory", "D3D Dedicated Memory")
#: how the voltages of the pins in the power plug begin. They are not worth a history
CARD_PLUG = "12VHPWR"
#: the graphics part inside an AMD processor carries a general name. A card has a model: "Radeon RX
#: 7800 XT", "Radeon (TM) RX 480 Graphics"
AMD_INSIDE = re.compile(
    r"(?:AMD )?Radeon(?:\s*\(TM\))?(?: (?:RX )?Vega \d+| R\d| \d{3,4}[MS])?(?: Graphics)?", re.I
)
#: the most memory that a PC sets aside for the graphics part inside its processor
MOST_SET_ASIDE_MB = 4096

# -- disks

DISK_TEMPERATURE = ("Temperature", "Composite Temperature")
DISK_LIMITS = ("Warning Temperature", "Critical Temperature")

# -- every other sensor, as a person reads it

#: type -> (the name in the library, the name for a person, id). {0} is the number in the name, if
#: it has one. An id is for what has a place on the picture of the PC, as in boards/*.json; most
#: have none.
NAMES = {
    "Fan": (
        (r"(?:Fan )?#?(\d+)", N("Fan {0}"), None),
        (r"CPU Optional Fan", N("Second CPU fan"), None),
        (r"CPU(?: Fan)?(?: #(\d+))?(?: / Pump)?", N("CPU fan {0}"), None),
        (r"(?:System|Chassis)(?: Fan)?(?: #(\d+))?(?: / Pump)? ?", N("Case fan {0}"), None),
        (r"Auxiliary Fan(?: #(\d+))?", N("Extra fan {0}"), None),
        (r"Power Fan", N("Power supply fan"), None),
        (r"(?:PCH|Chipset|Northbridge|Southbridge) Fan", N("Chipset fan"), None),
        (r"(?:AIO |Water |CPU )?Pump(?: Fan)?(?: #(\d+))?", N("Cooling pump {0}"), None),
        (r"(?:MOS|VRM)(?: Fan)?(?: #(\d+))?", N("Regulator fan {0}"), None),
        (r"GPU(?: Fan)?(?: (\d+))?", N("Graphics card fan {0}"), None),
    ),
    "Temperature": (
        (r"CPU(?: Core| Cores| Package| \(PECI\))?", N("CPU as the board sees it"), "cpu_board"),
        (r"CPU Socket", N("CPU socket"), None),
        (r"VRM|VRM MOS|CPU VRM|Core VRM|VREG", N("CPU voltage regulators"), "vrm"),
        (r"MOS|MOS CPU|CPU PWM", N("CPU voltage regulators"), "vrm"),
        (r"VSoC MOS", N("SoC voltage regulators"), None),
        (r"VRAM MOS", N("Memory voltage regulators"), None),
        (r"PCH|PCH Chip|Chipset|Northbridge|Southbridge", N("Chipset"), "pch"),
        (r"PCIe x16", N("Beside the graphics card"), "pcie"),
        (r"PCIe x(\d+)", N("Beside the PCIe x{0} slot"), None),
        (r"PCIe #(\d+)", N("Beside PCIe slot {0}"), None),
        (r"Motherboard|System", N("Motherboard"), "sys1"),
        (r"System ?#?(\d+)", N("Motherboard {0}"), "sys{0}"),
        (r"External #(\d+)", N("External sensor {0}"), None),
        (r"(?:Thermistor |T[- _]?)Sensor(?: #?(\d+))?", N("External sensor {0}"), None),
        (r"Probe(?: #?(\d+))?", N("External sensor {0}"), None),
        (r"Auxiliary", N("Extra sensor"), None),
        (r"M\.?2[ _]?#?(\d+)?", N("Beside M.2 disk {0}"), None),
        (r"GPU VR.*", N("Card voltage regulators"), None),
        (r"GPU Liquid", N("Card coolant"), None),
    ),
    "Power": (
        (r"CPU Cores", N("CPU cores power"), None),
        (r"GPU(?: Package| Total| PPT| Power)?", N("Graphics card power"), None),
    ),
    "Voltage": ((r"CMOS Battery", N("Board battery"), None),),
    "Level": ((r"Life", N("Disk life"), None),),
}
#: a name that says nothing: the input has a number, and what is wired to it is not known
BARE = re.compile(r"(?:Temperature|Fan|Voltage)? ?#?\d+")


def known_name(kind: str, name: str, make=t) -> tuple[str | None, str | None]:
    """(sensor id, name for a person) when a raw name says what is measured, or (None, None).

    make: t to show the name now, pack to write it into the log.
    """
    for pattern, text, sensor_id in NAMES.get(kind, ()):
        if match := re.fullmatch(pattern, name, re.I):
            number = next((group for group in match.groups() if group), "")
            return sensor_id and sensor_id.format(number), make(text, number).strip()
    return None, None


# --------------------------------------------------------------------------
# What the sensor reader gave
# --------------------------------------------------------------------------


def _parts(data: dict, kind: str) -> list[dict]:
    """The parts of the PC whose type begins with this word."""
    if not data["ok"]:
        return []
    return [part for part in data["hardware"] if part["type"].startswith(kind)]


def _by_name(part: dict) -> dict[tuple[str, str], float | None]:
    """(type, name) -> value. When two sensors of a part have the same name, the first one."""
    found: dict[tuple[str, str], float | None] = {}
    for _, name, kind, value in part["sensors"]:
        found.setdefault((kind, name), value)
    return found


def _first(by_name: dict, kind: str, names: tuple[str, ...]) -> tuple[str | None, float | None]:
    """The first of these names that has a reading, and the reading."""
    for name in names:
        value = by_name.get((kind, name))
        if value is not None:
            return name, value
    return None, None


def _good(value: float | None, low: float, high: float, digits: int = 1) -> float | None:
    """The value, or None when it is not a real one: a sensor that does not answer often says 0."""
    return round(value, digits) if value is not None and low < value < high else None


def _degrees(value: float | None) -> float | None:
    return _good(value, 0, 130)


def _number(name: str) -> int:
    """4 for "CPU Core #4", and 1 for the only core of a small processor."""
    match = re.search(r"#(\d+)", name)
    return int(match[1]) if match else 1


def _letters(name: str) -> str:
    """For comparing two sources, which write one name with different spaces and signs."""
    return re.sub(r"\W", "", name.lower())


# --------------------------------------------------------------------------
# Processor
# --------------------------------------------------------------------------


def _core_loads(part: dict) -> dict[str, int]:
    """The load of every core that Windows knows: the average of its threads."""
    threads: dict[str, list[float]] = {}
    for _, name, kind, value in part["sensors"]:
        if kind == "Load" and value is not None and (match := THREAD.fullmatch(name)):
            threads.setdefault(match[1], []).append(value)
    return {core: round(sum(threads[core]) / len(threads[core])) for core in threads}


def _core_names(part: dict, loads: dict[str, int]) -> list[str]:
    """The cores, in the order of their temperatures: that is the order of the chip.

    An AMD Ryzen has no temperature for a core, only a clock.
    """

    def cores_with(wanted: str) -> list[str]:
        rows = part["sensors"]
        return [name for _, name, kind, _ in rows if kind == wanted and CORE.fullmatch(name)]

    return (
        cores_with("Temperature")
        or sorted(set(cores_with("Clock")), key=_number)
        or sorted(loads, key=_number)
    )


def _tj_max(by_name: dict, cores: list[str]) -> float | None:
    """The limit of an Intel CPU: the temperature of a core, and how far it is from the limit."""
    limits = set()
    for core in cores:
        temp = by_name.get(("Temperature", core))
        left = by_name.get(("Temperature", f"{core} Distance to TjMax"))
        if temp is not None and left is not None:
            limits.add(round(temp + left))
    return float(limits.pop()) if len(limits) == 1 else None


def _voltage(by_name: dict) -> float | None:
    if ("Voltage", "CPU Core") in by_name:
        return by_name["Voltage", "CPU Core"]
    asked = [
        value
        for (kind, name), value in by_name.items()
        if kind == "Voltage" and value and CORE_VOLTAGE.fullmatch(name)
    ]
    return max(asked, default=None)


def _one_cpu(part: dict, has_driver: bool) -> dict:
    # Without the driver the library reports 0 W and 0 V as if they were readings. The loads come
    # from Windows and are right all the same.
    by_name = _by_name(part) if has_driver else {}
    by_core = _core_loads(part)
    names = _core_names(part, by_core)
    # The loads are always of "CPU Core #1", "CPU Core #2", also when the cores have other names.
    loads = [by_core[core] for core in sorted(by_core, key=_number)]
    temps = [_degrees(by_name.get(("Temperature", name))) for name in names]
    powers = [_good(by_name.get(("Power", name)), 0, 1000) for name in CPU_POWER]

    chip = {name: _degrees(by_name.get(("Temperature", name))) for name in WHOLE}
    whole = next((name for name in WHOLE if chip[name] is not None), None)
    known = [temp for temp in temps if temp is not None]
    temp = temp_of = None
    if known:
        temp, temp_of = max(known), "hottest_core"
    elif whole:
        temp, temp_of = chip[whole], "whole_chip"
    return {
        "name": part["name"].strip(),
        "names": names,
        "temps": temps,
        "loads": [loads[i] if i < len(loads) else None for i in range(len(names))],
        "clocks": [_good(by_name.get(("Clock", name)), 0, 20_000) for name in names],
        "tjmax": _tj_max(by_name, names),
        "temp": temp,
        "temp_of": temp_of,
        "whole": whole,
        "bus": _good(by_name.get(("Clock", "Bus Speed")), 0, 1000, 2),
        "vid": _good(_voltage(by_name), 0, 3, 4),
        "power": next((power for power in powers if power is not None), None),
    }


def _joined(cpus: list[dict]) -> dict:
    """Several processors on one board, shown as one with all the cores."""
    known = [cpu for cpu in cpus if cpu["temp"] is not None]
    hottest = max(known, key=lambda cpu: cpu["temp"], default=cpus[0])
    powers = [cpu["power"] for cpu in cpus]
    lists = ("names", "temps", "loads", "clocks")
    return {
        **hottest,
        "name": f"{len(cpus)} × {cpus[0]['name']}",
        **{key: [value for cpu in cpus for value in cpu[key]] for key in lists},
        "power": None if None in powers else round(sum(powers), 1),
    }


def cpu(data: dict) -> dict:
    """The processor.

    ok: its temperature is known. Names, loads and clocks may be known without it.
    """
    if not data["ok"]:
        return {"ok": False, "reason": data["reason"]}
    found = [_one_cpu(part, bool(data["driver"])) for part in _parts(data, "Cpu")]
    if not found:
        return {"ok": False, "reason": "the sensor reader found no CPU"}
    out = found[0] if len(found) == 1 else _joined(found)
    out |= {
        "ok": out["temp"] is not None,
        "source": SRC_READER,
        "cores": len(out["names"]),
        "tdp": None,
        "clock": max((clock for clock in out["clocks"] if clock), default=None),
        "labels": labels(out["names"]),
    }
    if not out["ok"] and data["driver"]:
        out["reason"] = "the driver gave the sensor reader no CPU temperature"
    elif not out["ok"]:
        out["reason"] = (
            "the PawnIO driver is not installed, so the sensor reader cannot reach the CPU. To"
            " install it: winget install namazso.PawnIO"
        )
    return out


def _plain_names(count: int) -> list[str]:
    return [f"CPU Core #{i + 1}" for i in range(count)]


def _from_core_temp(said: dict) -> dict:
    """What Core Temp gave, in the form of cpu()."""
    names = _plain_names(said["cores"])
    known = [temp for temp in said["temps"] if temp is not None]
    return {
        **said,
        "names": names,
        "labels": labels(names),
        "temp": max(known, default=None),
        "temp_of": "hottest_core",
        "whole": None,
    }


def processor(data: dict, backup, windows: dict) -> dict:
    """The sensor reader first.

    Core Temp when the reader has no temperature. Windows' own load of every core when neither gives
    one.
    """
    out = cpu(data)
    if not out["ok"]:
        other = backup()
        if other["ok"]:
            out = _from_core_temp(other)
        else:
            out["reason"] = f"{out['reason']}; {other['reason']}"
    if not out.get("temps") and windows.get("cores"):
        names = _plain_names(len(windows["cores"]))
        out |= {
            "names": names,
            "labels": labels(names),
            "temps": [None] * len(names),
            "loads": windows["cores"],
            "clocks": [None] * len(names),
        }
    if not out.get("name") and windows.get("cpu_name"):
        out["name"] = CPU_NAME_EXTRAS.sub("", windows["cpu_name"]).strip()
    lists = {key: [] for key in ("names", "labels", "temps", "loads", "clocks")}
    single = dict.fromkeys(("temp", "temp_of", "whole", "power", "clock", "vid"))
    return {**lists, **single, **out}


def labels(names: list[str]) -> list[str]:
    """The names of the cores, as a person knows them.

    They count from 0, as in Task Manager. A CPU with two kinds of cores says which is which: P1
    and E1.
    """
    return [
        f"{name[0]}{_number(name)}" if name.startswith(("P-", "E-")) else str(i)
        for i, name in enumerate(names)
    ]


# --------------------------------------------------------------------------
# Graphics cards
# --------------------------------------------------------------------------


def _card(part: dict) -> dict:
    by_name = _by_name(part)
    # the first of two sensors with the same name, as in by_name
    keys = {(kind, name): key for key, name, kind, _ in reversed(part["sensors"])}
    name = part["name"].strip()
    temp_name, temp = _first(by_name, "Temperature", CARD_TEMPERATURE)
    power_name, power = _first(by_name, "Power", CARD_POWER)
    fan = _highest(part, "Control")
    fan_rpm = _highest(part, "Fan")
    memory = _card_memory(by_name, "Total")
    return {
        "id": part["id"],
        "name": name,
        "maker": MAKERS.get(part["type"], ""),
        "integrated": _is_inside_the_cpu(part, name, memory),
        "source": SRC_READER,
        "temp": _degrees(temp),
        "hot_spot": _degrees(by_name.get(("Temperature", "GPU Hot Spot"))),
        "load": _card_load(part, by_name),
        "power": _good(power, 0, 2000),
        "power_of": power_name,
        "clock": _good(by_name.get(("Clock", "GPU Core")), 0, 10_000, 0),
        "mem_clock": _good(by_name.get(("Clock", "GPU Memory")), 0, 50_000, 0),
        "fan": None if fan is None else round(fan),
        "fan_rpm": None if fan_rpm is None else round(fan_rpm),
        "mem_used_mb": _card_memory(by_name, "Used"),
        "mem_total_mb": memory,
        "power_limit": None,
        "slowdown_temp": None,
        "shutdown_temp": None,
        # the sensors that this row already gives
        "keys": {
            "Temperature": keys.get(("Temperature", temp_name)),
            "Power": keys.get(("Power", power_name)),
        },
    }


def _highest(part: dict, wanted: str, begins: str = "") -> float | None:
    values = [
        value
        for _, name, kind, value in part["sensors"]
        if kind == wanted and value is not None and name.startswith(begins)
    ]
    return max(values, default=None)


def _card_load(part: dict, by_name: dict) -> float | None:
    load = by_name.get(("Load", "GPU Core"))
    if load is None:  # the busiest engine, as in Task Manager
        load = _highest(part, "Load", "D3D")
        load = None if load is None else min(100.0, load)
    return None if load is None else round(load, 1)


def _card_memory(by_name: dict, what: str) -> int | None:
    """In megabytes of 1024 x 1024 bytes, for the maker's library and for Windows alike."""
    for name in CARD_MEMORY:
        if value := by_name.get(("SmallData", f"{name} {what}")):
            return round(value)
    return None


def _is_inside_the_cpu(part: dict, name: str, memory_mb: int | None) -> bool:
    if part["type"] == "GpuAmd":
        return AMD_INSIDE.fullmatch(name) is not None and (memory_mb or 0) <= MOST_SET_ASIDE_MB
    return "/gpu-intel-integrated" in part["id"]


def cards(data: dict, nvidia: dict) -> list[dict]:
    """Every graphics card, the ones the reader found first.

    What NVIDIA's own library says about a card replaces what the reader says.
    """
    found = [_card(part) for part in _parts(data, "Gpu")]
    left = list(nvidia.get("cards") or [])
    for card in found:
        if card["maker"] != "NVIDIA" or not left:
            continue
        same = next((other for other in left if _model(other) == _model(card)), left[0])
        left.remove(same)
        card |= {key: value for key, value in same.items() if value is not None and key != "index"}
        card |= {"source": SRC_NVML, "power_of": "GPU Package"}
    return found + [_card_of_nvml(card) for card in left]


def _model(card: dict) -> str:
    """Only one of the two sources writes NVIDIA before the name."""
    return _letters(card["name"]).replace("nvidia", "")


def _card_of_nvml(card: dict) -> dict:
    """A card that the reader did not find, with the keys that the reader would give it."""
    key = f"/gpu-nvidia/{card['index']}"
    return {
        "id": key,
        "maker": "NVIDIA",
        "integrated": False,
        "source": SRC_NVML,
        "hot_spot": None,
        "fan_rpm": None,
        "power_of": "GPU Package",
        "keys": {"Temperature": f"{key}/temperature/0", "Power": f"{key}/power/0"},
        **{name: value for name, value in card.items() if name != "index"},
    }


def card_name(card: dict | None, n: int) -> str:
    """How a person calls the n-th card. The first one is simply 'the graphics card'."""
    if card and card.get("integrated"):
        return t("The graphics inside the CPU")
    return t("The graphics card") if n == 0 else t("Graphics card {0}", n + 1)


def card_model(name: str) -> str:
    """The name of a card, the same from every source: only some of them begin with NVIDIA."""
    return name.strip().removeprefix("NVIDIA ")


class MainCard:
    """Which card is 'the' graphics card.

    Its history belongs to one card. So another one takes its place only when a better card appears,
    and not when this one does not answer for a while: then it is a card without readings, and
    "silent" is True in it.
    """

    #: what is still true about a card that does not answer
    LASTING = {
        *("id", "name", "maker", "integrated", "source", "power_of", "keys", "mem_total_mb"),
        *("power_limit", "slowdown_temp", "shutdown_temp"),
    }

    def __init__(self, wanted: str = "") -> None:
        self.wanted = wanted.strip().lower()  # a part of its name, from config.json
        self.chosen: dict | None = None  # as it was in its last answer
        self._rank_of_chosen: tuple = ()
        self._seen: set[str] = set()

    def _rank(self, card: dict) -> tuple[bool, bool, float]:
        is_wanted = bool(self.wanted) and self.wanted in f"{card['id']} {card['name']}".lower()
        return is_wanted, not card["integrated"], card["mem_total_mb"] or 0

    def _is_chosen(self, card: dict) -> bool:
        return card_model(card["name"]) == card_model(self.chosen["name"])

    def order(self, found: list[dict]) -> list[dict]:
        """The main card first, the rest in the order they were found."""
        ids = {card["id"] for card in found}
        for card in found:
            if card["id"] not in self._seen:
                self._seen.add(card["id"])
                # The reader and the driver may call one card by two ids, one after the other.
                is_same = self.chosen and self.chosen["id"] not in ids and self._is_chosen(card)
                if is_same or self._rank(card) > self._rank_of_chosen:
                    self.chosen, self._rank_of_chosen = card, self._rank(card)
        if not found:
            return []
        main = next((card for card in found if card["id"] == self.chosen["id"]), None)
        if main:
            self.chosen = main
            return [main, *(card for card in found if card is not main)]
        silent = {key: self.chosen[key] if key in self.LASTING else None for key in self.chosen}
        return [{**silent, "silent": True}, *found]


# --------------------------------------------------------------------------
# Every other sensor
# --------------------------------------------------------------------------

DISK_COLUMNS = 4  # the first disks have a column of their own: disk0_temp to disk3_temp


def _is_extra(part: dict, name: str, kind: str, whole: str | None, has_driver: bool) -> bool:
    """Is it worth a history, and not in a column of its own?

    whole: the name of the sensor that the temperature of the whole CPU comes from.
    """
    if kind not in UNITS or "Distance to" in name:
        return False
    if kind == "Level" and name != "Life":  # of a disk, such as the space that is used
        return False
    if part["type"] == "Cpu":
        if kind == "Temperature":
            return has_driver and (name == whole or CHIPLET.fullmatch(name) is not None)
        return has_driver and (kind, name) == ("Power", "CPU Cores")
    if part["type"] == "Storage" and kind == "Temperature":
        return name not in DISK_TEMPERATURE + DISK_LIMITS
    if part["type"].startswith("Gpu") and kind == "Voltage":
        return not name.startswith(CARD_PLUG)
    return True


def _extra(
    key: str, name: str, kind: str, hardware: str, hardware_type: str, value: float | None
) -> dict:
    if value is not None:
        value = round(value, DIGITS[kind]) if DIGITS[kind] else round(value)
    return {
        "key": key,
        "name": name,
        "type": kind,
        "unit": UNITS[kind],
        "hardware": hardware.strip(),
        "hardware_type": hardware_type,
        "value": value,
    }


def _extras_of_card(card: dict) -> list[dict]:
    """The temperature and the power of a card that is not the main one."""
    temp_key = card["keys"]["Temperature"] or f"{card['id']}/temperature/0"
    power_key = card["keys"]["Power"] or f"{card['id']}/power/0"
    about = (card["name"], "Gpu" + card["maker"].capitalize())
    return [
        _extra(temp_key, "GPU Core", "Temperature", *about, card["temp"]),
        _extra(power_key, card["power_of"] or "GPU Package", "Power", *about, card["power"]),
    ]


def _extras_of_part(part: dict, whole: str | None, has_driver: bool) -> list[dict]:
    return [
        _extra(key, name, kind, part["name"], part["type"], value)
        for key, name, kind, value in part["sensors"]
        if _is_extra(part, name, kind, whole, has_driver)
    ]


def extras(data: dict, main_cpu: dict, gpus: list[dict], disks: list[dict] = ()) -> list[dict]:
    """The sensors that are worth a history and have no column of their own.

    Motherboard, fans, voltages, the heat of graphics memory, a second card, and the wear of disks.
    """
    given = {key for card in gpus for key in card["keys"].values()}
    out = []
    for part in data["hardware"] if data["ok"] else []:
        found = _extras_of_part(part, main_cpu.get("whole"), bool(data["driver"]))
        out += [row for row in found if row["key"] not in given]
    for card in gpus[1:]:  # the main card has columns of its own
        out += _extras_of_card(card)
    for disk in disks:
        if disk["index"] >= DISK_COLUMNS and disk["temp"] is not None:
            key = f"/disk/{disk['index']}/temperature"
            name = kind = "Temperature"
            out.append(_extra(key, name, kind, disk["name"], "Disk", disk["temp"]))
    # A value that no reading ever came for (a card without a power sensor) is not a sensor.
    return [
        row for row in out if row["value"] is not None or not row["hardware_type"].startswith("Gpu")
    ]


def _is_disk(part: dict, disk: dict) -> bool:
    """Windows may write the maker before the model; the reader may leave it out."""
    name = _letters(part["name"])
    return name != "" and name in _letters(disk["name"])


def fill_disks(disks: list[dict], data: dict) -> list[dict]:
    """The temperature of a disk that Windows gave none for, from the reader."""
    left = _parts(data, "Storage")
    out = []
    for disk in disks:
        same = next((part for part in left if _is_disk(part, disk)), None)
        if same:
            left.remove(same)
            _, temp = _first(_by_name(same), "Temperature", DISK_TEMPERATURE)
            if disk["temp"] is None and _good(temp, 0, 125) is not None:
                disk = {**disk, "temp": round(temp, 1), "source": SRC_READER, "reason": None}
        out.append(disk)
    return out


# --------------------------------------------------------------------------
# This motherboard
# --------------------------------------------------------------------------

BOARD_KEY = re.compile(r"/[\w./-]+/(?:temperature|fan|voltage)/\d+")
BOARD_FIELDS = {"id", "name", "short", "label", "place", "at"}
BOARD_ID = re.compile(r"[a-z][a-z0-9_]{1,15}")
#: ids that heat.py gives by itself: cores, disks, cards...
TAKEN_ID = re.compile(r"c\d+|d\d+|x\d+|gpu\w*|nvme\d+|pkg|ccd\d+")
LONGEST = 200  # characters in a text of a board file


class BoardError(ValueError):
    """What is wrong with a board file, in words for the person who wrote it."""


def _are_texts(texts: object) -> bool:
    """A text in several languages: {"en": "Chipset"}."""
    return isinstance(texts, dict) and all(is_text(text, LONGEST) for text in texts.values())


def _check_board_sensor(key: str, sensor: object) -> None:
    if not BOARD_KEY.fullmatch(key):
        raise BoardError(f"{key!r} is not a sensor's key, such as /lpc/it8688e/0/temperature/4")

    def wrong(problem: str) -> BoardError:
        return BoardError(f"{key}: {problem}")

    if not isinstance(sensor, dict):
        raise wrong("a sensor is one object, between { and }")
    if not _are_texts(sensor.get("name")) or "en" not in sensor["name"]:
        raise wrong('\'name\' needs at least an English text: {"en": "..."}')
    if unknown := set(sensor) - BOARD_FIELDS:
        raise wrong(f"unknown field {', '.join(sorted(unknown))}")
    for field in ("short", "place"):
        if not _are_texts(sensor.get(field) or {}):
            raise wrong(f"'{field}' needs texts of 1 to {LONGEST} characters, as in 'name'")
    if not is_text(sensor.get("label") or "none", LONGEST):
        raise wrong(f"'label' must be a text of 1 to {LONGEST} characters")
    if "/temperature/" in key:
        sensor_id = str(sensor.get("id"))
        if not BOARD_ID.fullmatch(sensor_id) or TAKEN_ID.fullmatch(sensor_id):
            raise wrong("'id' must be a short word of its own, such as vrm")
    if "at" in sensor:
        at = sensor["at"]
        if not isinstance(at, list) or len(at) != 2 or not all(is_number(n, 0, 1) for n in at):
            raise wrong(
                "'at' is the place on the board, two numbers from 0 to 1: across from the left"
                " edge, and down from the top edge"
            )


def check_board(data: object) -> dict:
    """The data of a board file, when it is right.

    People write these by hand, so every mistake gets a clear message.
    """
    if not isinstance(data, dict):
        raise BoardError("a board file is one object, between { and }")
    names = data.get("boards")
    if not isinstance(names, list) or not names or not all(is_text(n, LONGEST) for n in names):
        raise BoardError("'boards' must list the board's name as Windows gives it")
    if not is_text(data.get("source"), 1000) or len(data["source"]) <= 10:
        raise BoardError(
            "'source' must say where the names come from, such as the page of the manual"
        )
    if not isinstance(data.get("certain"), bool):
        raise BoardError("'certain' must be true or false")
    if not _are_texts(data.get("note") or {}):
        raise BoardError('\'note\' is a text in several languages: {"en": "..."}')
    for field in ("maker", "model"):
        if not is_text(data.get(field) or "none", LONGEST):
            raise BoardError(f"'{field}' must be a text of 1 to {LONGEST} characters")
    sensors = data.get("sensors")
    if not isinstance(sensors, dict) or not sensors:
        raise BoardError("'sensors' must map a sensor's key to what it is")
    for key, sensor in sensors.items():
        _check_board_sensor(key, sensor)
    ids = [sensor["id"] for key, sensor in sensors.items() if "/temperature/" in key]
    if repeated := {sensor_id for sensor_id in ids if ids.count(sensor_id) > 1}:
        raise BoardError(f"two sensors have the id {', '.join(sorted(repeated))}")
    return data


def board(name: str | None) -> dict | None:
    """The file of this board, or None when nobody wrote one yet."""
    if not name:
        return None
    wanted = name.strip().lower()
    for path in sorted(BOARDS.glob("*.json")):
        try:
            found = check_board(read_json(path, "the file"))
        except (OSError, ValueError) as e:
            log.warning("boards/%s is left out: %s", path.name, e)
            continue
        if wanted in (board_name.strip().lower() for board_name in found["boards"]):
            return found
    return None


def places(disks: list[dict], gpus: list[dict]) -> dict[str, str]:
    """Sensor id -> the part of the picture it belongs to, when the id does not say it."""
    out = {}
    free = {"NVMe": ["m2", "m2b"], "SATA": ["sata", "satab"]}
    for disk in disks:
        if disk["temp"] is None or disk["bus"] not in ("NVMe", "SATA", "ATA", "RAID"):
            continue  # a USB disk is not inside the PC
        is_nvme = disk["bus"] == "NVMe" or "nvme" in disk["name"].lower()
        slots = free["NVMe" if is_nvme else "SATA"]
        if slots:
            out[f"d{disk['index']}"] = slots.pop(0)
    for n, card in enumerate(gpus):
        if card["integrated"]:
            out["gpu" if n == 0 else f"gpu{n + 1}"] = "igpu"
    return out


def say(texts: dict | None, language: str | None = None) -> str | None:
    """A text of a board file in the current language, or in English."""
    texts = texts or {}
    return texts.get(language or lang.now) or texts.get("en")


# --------------------------------------------------------------------------
# This PC
# --------------------------------------------------------------------------

VIRTUAL = re.compile(
    r"virtual machine|virtualbox|vmware|qemu|\bkvm\b|\bxen\b|parallels|bochs"
    r"|google compute|amazon ec2",
    re.I,
)
#: what Windows calls the use that the maker built the PC for: 2 mobile, 8 tablet
LAPTOP_ROLES = (2, 8)


def _bios() -> dict[str, str | None]:
    """The names that the maker wrote into the PC."""
    try:
        import winreg

        path = r"HARDWARE\DESCRIPTION\System\BIOS"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:

            def value(name: str) -> str | None:
                try:
                    return str(winreg.QueryValueEx(key, name)[0]).strip() or None
                except OSError:
                    return None

            names = "BaseBoardManufacturer BaseBoardProduct SystemManufacturer SystemProductName"
            return {name: value(name) for name in names.split()}
    except (ImportError, OSError):
        return {}


def _role() -> int:
    """What the maker of the PC wrote about it: see LAPTOP_ROLES."""
    version = 2  # POWER_PLATFORM_ROLE_V2, the first one that knows tablets
    try:
        return int(ctypes.WinDLL("powrprof").PowerDeterminePlatformRoleEx(version))
    except (OSError, AttributeError):
        return 0


def _kind(bios: dict, role: int | None) -> str:
    if VIRTUAL.search(" ".join(name for name in bios.values() if name)):
        return "virtual"
    role = _role() if role is None else role
    return "laptop" if role in LAPTOP_ROLES else "desktop"


def pc(kind: str = "auto", bios: dict | None = None, role: int | None = None) -> dict:
    """What this PC is. picture: which drawing fits it."""
    bios = _bios() if bios is None else bios
    if kind == "auto":
        kind = _kind(bios, role)
    name = bios.get("BaseBoardProduct")
    file = board(name)
    general = "laptop" if kind == "laptop" else "desktop"
    return {
        "kind": kind,
        "maker": bios.get("BaseBoardManufacturer"),
        "board": name,
        "board_file": file,
        "picture": (file or {}).get("model") or general,
    }
