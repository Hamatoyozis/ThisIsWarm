"""Readings of your own: a thermometer in the room, a pump, a power meter.

Any program can add one by writing a number into a small file. Every sensor has a file of its own in
the folder own, beside the history:

  own/room.txt     23.4
  own/pump.json    {"name": "Water pump", "type": "Fan", "value": 2150}

docs/hack.md explains it. Nothing in such a file is ever run. A file that was not written again
for five minutes is a sensor that does not answer.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import NamedTuple

from .byhand import is_number
from .hardware import DIGITS, UNITS

log = logging.getLogger("thisiswarm.own")

FOLDER = "own"
HARDWARE = "Own"  # the kind of hardware that these sensors belong to
NAME = re.compile(r"([a-z0-9][a-z0-9_-]{0,39})\.(txt|json)")
FIELDS = {"name", "type", "value", "good_for"}
MOST_FILES = 32
MOST_BYTES = 2000
LARGEST = 1e6
GOOD_FOR = 300  # seconds
DAY = 86_400  # seconds


class OwnError(ValueError):
    """What is wrong with a file, in words for the person who wrote it."""


class Said(NamedTuple):
    """What a file said, and when."""

    stamp: tuple[int, int]  # the time and the size of the file, to see that it changed
    written: float
    content: dict


def understand(stem: str, kind: str, raw: bytes) -> dict:
    """The content of one file -> {name, type, value, good_for}."""
    is_utf16 = raw[:2] in (b"\xff\xfe", b"\xfe\xff")  # what the > of PowerShell writes
    try:
        text = raw.decode("utf-16" if is_utf16 else "utf-8-sig").strip()
        content = {"value": float(text)} if kind == "txt" else json.loads(text)
    except (ValueError, RecursionError) as e:
        if kind == "txt":
            raise OwnError("a .txt file holds one number, such as 23.4") from e
        raise OwnError(f"not valid JSON: {e}") from e
    if not isinstance(content, dict) or "value" not in content or set(content) - FIELDS:
        raise OwnError(f"it needs 'value', and may have: {', '.join(sorted(FIELDS - {'value'}))}")

    said = {"name": stem, "type": "Temperature", "good_for": GOOD_FOR, **content}
    if said["value"] is not None and not is_number(said["value"], -LARGEST, LARGEST):
        raise OwnError("'value' must be a number, or null when there is no reading")
    if not isinstance(said["type"], str) or said["type"] not in UNITS:
        raise OwnError(f"'type' must be one of: {', '.join(UNITS)}")
    if not isinstance(said["name"], str) or not 0 < len(said["name"].strip()) <= 60:
        raise OwnError("'name' must have 1 to 60 characters")
    if not is_number(said["good_for"], 1, DAY):
        raise OwnError(f"'good_for' must be a number of seconds, from 1 to {DAY}")
    said["name"] = said["name"].strip()
    return said


class Own:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._known: dict[str, Said] = {}  # by the name of the file
        self._told: dict[str, str] = {}  # the last mistake of a file that was logged

    def read(self) -> list[dict]:
        """The sensors now, in the form of hardware.extras."""
        try:
            names = sorted(f.name for f in os.scandir(self.folder) if NAME.fullmatch(f.name))
        except OSError:
            return []  # no such folder: nobody added a sensor
        now = time.time()
        found = {}
        for name in names[:MOST_FILES]:
            stem, kind = NAME.fullmatch(name).groups()
            self._look(name, stem, kind)
            if name in self._known:
                found[stem] = self._sensor(stem, self._known[name], now)
        return list(found.values())

    def _look(self, name: str, stem: str, kind: str) -> None:
        """Reads a file that changed. What it said before still holds while it is being written, and
        while there is a mistake in it, as long as that is fresh."""
        path = self.folder / name
        try:
            about = path.stat()
            stamp = (about.st_mtime_ns, about.st_size)
            if name in self._known and self._known[name].stamp == stamp:
                return
            with open(path, "rb") as file:
                raw = file.read(MOST_BYTES + 1)
            if len(raw) > MOST_BYTES:
                raise OwnError(f"longer than {MOST_BYTES} bytes")
            self._known[name] = Said(stamp, about.st_mtime, understand(stem, kind, raw))
            self._told.pop(name, None)
        except OwnError as e:
            if self._told.get(name) != str(e):
                self._told[name] = str(e)
                log.warning("own/%s: %s", name, e)
        except OSError:
            pass  # somebody is writing it right now

    @staticmethod
    def _sensor(stem: str, said: Said, now: float) -> dict:
        kind, value = said.content["type"], said.content["value"]
        if now - said.written > said.content["good_for"]:
            value = None
        if value is not None:
            value = round(float(value), DIGITS[kind]) if DIGITS[kind] else round(value)
        return {
            "key": f"/own/{stem}",
            "name": said.content["name"],
            "type": kind,
            "unit": UNITS[kind],
            "hardware": "own",
            "hardware_type": HARDWARE,
            "value": value,
        }


def measured(metric: str, sample: dict) -> tuple[float | None, str]:
    """The reading of 'own:room' in a sample, and its unit."""
    key = f"/own/{metric.removeprefix('own:')}"
    for sensor in sample.get("extras") or ():
        if sensor["key"] == key:
            return sensor["value"], sensor["unit"]
    return None, ""
