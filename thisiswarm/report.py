"""The hardware report: what the sensors of one PC are called and what they answer.

It lets somebody add support for a PC that they do not have. A report that is saved in
tests/machines becomes a test, so that support stays. It holds models of parts and readings.
Whatever could tell whose PC it is (serial numbers, device paths, names of a person or of the PC) is
taken out here, and so are the sensors of one's own: their names were chosen by a person.
"""
from __future__ import annotations

import json
import os
import re
import socket

from . import __version__

FORMAT = 1
#: No source that is used here gives a serial number: a disk and a card are asked only for the name
#: of their model. These shapes are taken out in case a maker put one into a name: a device path, a
#: GUID, a MAC address, a mail address.
_PRIVATE = re.compile(
    r"\\\\[?.]\\\S*"  # a path of a device
    r"|\{?[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\}?"  # a GUID
    r"|(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}"  # an address of a network card
    r"|[\w.+-]+@[\w-]+\.[\w.]+",  # a mail address
    re.I,
)
#: names of a person or of a PC that are also words of a report
_ORDINARY = {
    *("user", "users", "admin", "administrator", "desktop", "laptop"),
    *("intel", "nvidia", "gigabyte", "asus", "dell", "lenovo"),
}
_LONG_ID = 24  # a part of a sensor's key; anything longer names one device
_WIDTH = 150  # characters: what is shorter stays in one line of the report

DISK = "index name bus temp warning critical reason".split()
CPU = "name source temp temp_of whole power tjmax names temps loads clocks".split()
CARD = (
    "name maker integrated source temp hot_spot load power power_of clock fan fan_rpm mem_used_mb"
    " mem_total_mb"
).split()


# -- without anything private --------------------------------------------------


def _names() -> list[str]:
    """The person and the PC, the longest name first. Short ones would match ordinary words."""
    found = {
        os.environ.get("USERNAME", ""),
        os.environ.get("COMPUTERNAME", ""),
        os.path.basename(os.path.expanduser("~")),
        socket.gethostname(),
    }
    telling = [name for name in found if len(name) > 3 and name.lower() not in _ORDINARY]
    return sorted(telling, key=len, reverse=True)


def clean(value: object, names: list[str] | None = None) -> object:
    """The same data without anything private. Keys of sensors stay different from each other."""
    names = _names() if names is None else names
    if isinstance(value, str):
        value = _PRIVATE.sub("(removed)", value)
        for name in names:
            value = re.sub(re.escape(name), "(removed)", value, flags=re.I)
        return value
    if isinstance(value, dict):
        return {clean(key, names): clean(item, names) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(item, names) for item in value]
    return value


def _short_keys(hardware: list[dict]) -> list[dict]:
    """Keys that name no device.

    A key such as /battery/<name>_<tag>/... or a device path names one device. A number in its place
    keeps the keys apart. The path of a device has slashes and backslashes of its own, so the part
    of the key that belongs to the hardware is replaced whole.
    """
    short: dict[str, str] = {}  # the id of a part -> what replaces it
    for part in hardware:
        words = part["id"].strip("/").split("/")
        is_long = any(len(word) > _LONG_ID for word in words)
        if is_long or "\\" in part["id"] or words[0] == "battery":
            short[part["id"]] = f"/{words[0]}/{len(short)}"

    def shorten(key: str) -> str:
        for long, brief in short.items():
            if key.startswith(long):
                return brief + key[len(long) :]
        return key

    out = []
    for part in hardware:
        row = {key: part[key] for key in ("id", "name", "type", "parent") if key in part}
        row["id"] = shorten(part["id"])
        if part.get("parent"):
            row["parent"] = shorten(part["parent"])
        row["sensors"] = [[shorten(key), *rest] for key, *rest in part["sensors"]]
        out.append(row)
    return out


# -- the report ----------------------------------------------------------------


def _reader(data: dict) -> dict:
    """What the sensor reader answered."""
    if not data["ok"]:
        return {"ok": False, "reason": data["reason"]}
    return {
        "ok": True,
        "library": data.get("library"),
        "driver": data.get("driver"),
        "hardware": _short_keys(data["hardware"]),
    }


def _temperature(sensor: dict, now: dict) -> dict:
    return {
        "id": sensor["id"],
        "group": sensor["group"],
        "raw": sensor["raw"],
        "hardware": sensor["hardware"],
        "certain": sensor["name_is_certain"],
        "now": now.get(sensor["id"]),
    }


def build(pc: dict, live: dict, sensors: list[dict], now: dict, *, with_own: bool = False) -> dict:
    """live: the last sample of the collector. sensors, now: the list of heat.py, its readings.
    with_own: also the temperatures from the folder own."""
    windows = live["windows"]
    sensors = [sensor for sensor in sensors if with_own or sensor["group"] != "own"]
    return clean(
        {
            "format": FORMAT,
            "program": __version__,
            "origin": "a report from a real PC",
            "pc": {"kind": pc["kind"], "maker": pc["maker"], "board": pc["board"]},
            # What the sources answered. This part is what a test feeds back into the program.
            "reader": _reader(live["hardware"]),
            "nvidia": live["nvidia"],
            "windows": {key: windows.get(key) for key in ("cpu_name", "load", "memory", "cores")},
            "disks": [{key: disk.get(key) for key in DISK} for disk in live["disks"]],
            # What the program made of it, for a person to compare with another program.
            "understood": {
                "cpu": {key: live["cpu"].get(key) for key in CPU},
                "cards": [{key: card.get(key) for key in CARD} for card in live["gpus"]],
                "temperatures": [_temperature(sensor, now) for sensor in sensors],
            },
        }
    )


def replay(report: dict) -> dict:
    """What the sources answered, in the form that Collector._sample takes."""
    if report.get("format") != FORMAT:
        raise ValueError(f"this is not a hardware report of format {FORMAT}")
    return {
        "hardware": {"ts": 0, **report["reader"]},
        "windows": report["windows"],
        "nvidia": report["nvidia"],
        "top": [],
        "disks": report["disks"],
        "backup": lambda: {"ok": False, "reason": "Core Temp is not open"},
    }


def text(report: dict) -> str:
    """JSON with one sensor in a line: easy to read, and to compare with another report."""

    def dump(value: object, pad: str = "") -> str:
        flat = json.dumps(value, ensure_ascii=False)
        if len(flat) < _WIDTH or not isinstance(value, (dict, list)):
            return flat
        inner = pad + " "
        if isinstance(value, dict):
            first, last = "{", "}"
            lines = [
                f"{json.dumps(key, ensure_ascii=False)}: {dump(item, inner)}"
                for key, item in value.items()
            ]
        else:
            first, last = "[", "]"
            lines = [dump(item, inner) for item in value]
        return f"{first}\n{inner}" + f",\n{inner}".join(lines) + f"\n{pad}{last}"

    return dump(report) + "\n"
