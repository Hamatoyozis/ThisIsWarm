"""Settings, and where things are kept.

The program and the data of the person who uses it are apart. A copy that the installer put in
Program Files keeps the data in %LOCALAPPDATA%\\ThisIsWarm. Any other copy keeps them in data/,
beside the program, so that one folder holds everything.

What is written in config.json comes before the values here. config.example.json shows all of them.
"""
from __future__ import annotations

import copy
import os
import re
from pathlib import Path

from .byhand import is_number, is_text, read_json

ROOT = Path(__file__).resolve().parent.parent
INSTALLED = (ROOT / "installed").is_file()  # an empty file that only the installer writes
_LOCAL = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
HOME = _LOCAL / "ThisIsWarm" if INSTALLED else ROOT
CONFIG_FILE = HOME / "config.json"
DATA_DIR = HOME if INSTALLED else ROOT / "data"
DB_FILE = DATA_DIR / "history.db"
LOG_FILE = DATA_DIR / "thisiswarm.log"
WIDGETS = ROOT / "ThisIsWarm.exe"
#: not in the ZIP file, because it needs a folder that only administrators can change
READER = ROOT / "sensors" / "bin" / "ThisIsWarm-sensors.exe"
READER_LOG = (ROOT / "logs" if INSTALLED else DATA_DIR) / "sensors.log"

HOST = "127.0.0.1"  # never a setting: the monitor must not be reachable from the network
N = str  # marks a text that is translated when it is shown: see lang.py

DEFAULTS: dict = {
    "port": 48640,
    # Core Temp refreshes once a second; a slower pace misses short peaks
    "sample_seconds": 1,
    "disk_seconds": 30,
    "keep_raw_days": 3,
    "keep_minute_days": 90,
    "keep_alert_days": 365,
    "keep_program_days": 30,
    "notifications": True,
    "notify_again_after_minutes": 15,
    # auto, or the name of a file in lang/, such as en or es
    "language": "auto",
    # the name of a file in themes/
    "theme": "thermal",
    # a folder in web/models/ or data/models/; auto: the one that fits this PC
    "model": "auto",
    # which picture is shown: auto, desktop, laptop or virtual
    "pc_kind": "auto",
    # the line that the PC says about its own heat; false: no jokes
    "mood": True,
    # a part of the name of the graphics card that the gauge shows; empty: the one with the most
    # memory of its own
    "main_gpu": "",
    # your own names, such as "/lpc/it8688e/0/fan/0": "Front fan"
    "sensor_names": {},
    "alerts": [
        {
            "id": "cpu_hot",
            "title": N("The CPU is hot"),
            "metric": "cpu_temp_max",
            "above": 90,
            "clear_below": 85,
            "for_seconds": 10,
            "severity": "warning",
            "notify": True,
        },
        {
            "id": "cpu_critical",
            "title": N("The CPU is close to its limit"),
            "metric": "cpu_temp_max",
            "above": 97,
            "clear_below": 92,
            "for_seconds": 4,
            "severity": "critical",
            "notify": True,
        },
        {
            "id": "gpu_hot",
            "title": N("The graphics card is hot"),
            "metric": "gpu_temp",
            "above": 83,
            "clear_below": 78,
            "for_seconds": 15,
            "severity": "warning",
            "notify": True,
        },
        {
            "id": "disk_hot",
            "title": N("A disk is close to its maker's warning limit"),
            "metric": "disk_margin",
            "below": 5,
            "clear_above": 8,
            "for_seconds": 60,
            "severity": "warning",
            "notify": True,
        },
        {
            "id": "cpu_sensor_lost",
            "title": N("There is no data from the CPU"),
            "metric": "cpu_temp_max",
            "missing": True,
            "for_seconds": 60,
            "severity": "info",
            "notify": True,
        },
    ],
}

#: the smallest and the largest value of every setting that is a number
RANGES = {
    "port": (1024, 65535),
    "sample_seconds": (1, 60),
    "disk_seconds": (5, 3600),
    "keep_raw_days": (1, 30),
    "keep_minute_days": (1, 3650),
    "keep_alert_days": (1, 3650),
    "keep_program_days": (1, 365),
    "notify_again_after_minutes": (0, 1440),
}
PC_KINDS = ("auto", "desktop", "laptop", "virtual")
SEVERITIES = ("info", "warning", "critical")
ALERT_FIELDS = {
    *("id", "title", "metric", "severity", "notify", "for_seconds"),
    *("above", "clear_below", "below", "clear_above", "missing"),
}
OWN_METRIC = re.compile(r"own:[a-z0-9][a-z0-9_-]{0,39}")  # a reading of your own: see own.py
LARGEST = 1e9  # that an alert can compare with


class ConfigError(ValueError):
    """What is wrong with config.json, in words for the person who wrote it."""

    def __init__(self, problem: str) -> None:
        super().__init__(f"config.json: {problem}")


def _read() -> dict:
    """What the person wrote, or nothing when there is no file."""
    try:
        own = read_json(CONFIG_FILE, "the file")
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise ConfigError(f"the file cannot be read: {e.strerror}") from e
    except ValueError as e:
        raise ConfigError(str(e)) from e
    if not isinstance(own, dict):
        raise ConfigError("the file must hold one object, with the settings between { and }")
    if unknown := set(own) - set(DEFAULTS):
        raise ConfigError(f"unknown setting {', '.join(sorted(unknown))}")
    return own


def _check_alert(rule: object) -> None:
    from .store import METRICS

    if not isinstance(rule, dict) or not is_text(rule.get("id"), 60):
        raise ConfigError("every alert needs an 'id', such as cpu_hot")

    def wrong(problem: str) -> ConfigError:
        return ConfigError(f"alert {rule['id']!r} {problem}")

    if unknown := set(rule) - ALERT_FIELDS:
        raise wrong(f"has an unknown field: {', '.join(sorted(unknown))}")
    metric = str(rule.get("metric"))
    if metric not in {*METRICS, "disk_margin"} and not OWN_METRIC.fullmatch(metric):
        raise wrong(
            "needs a known 'metric', or 'own:' and the name of a file of yours, such as own:room"
        )
    kinds = [key for key in ("above", "below", "missing") if key in rule]
    if len(kinds) != 1:
        raise wrong("needs exactly one of: above, below, missing")
    if "missing" in rule and rule["missing"] is not True:
        raise wrong("can only have 'missing': true")
    for key in ("above", "below", "clear_below", "clear_above", "for_seconds"):
        if key in rule and not is_number(rule[key], -LARGEST, LARGEST):
            raise wrong(f"needs a number for '{key}', not {rule[key]!r}")
    if not 0 <= rule.get("for_seconds", 0) <= 86_400:
        raise wrong("needs 'for_seconds' from 0 to 86400")
    # otherwise the alert would end and begin again at every sample
    if "above" in rule and rule.get("clear_below", rule["above"]) > rule["above"]:
        raise wrong("needs a 'clear_below' that is not above 'above'")
    if "below" in rule and rule.get("clear_above", rule["below"]) < rule["below"]:
        raise wrong("needs a 'clear_above' that is not below 'below'")
    if not is_text(rule.get("title", "x"), 200):
        raise wrong("needs a 'title' of 1 to 200 characters, or none")
    if rule.get("severity", "warning") not in SEVERITIES:
        raise wrong(f"needs a 'severity' that is one of: {', '.join(SEVERITIES)}")
    if not isinstance(rule.get("notify", True), bool):
        raise wrong("needs true or false for 'notify'")


def _check(cfg: dict) -> None:
    for key, (low, high) in RANGES.items():
        if not is_number(cfg[key], low, high):
            raise ConfigError(f"'{key}' must be a number from {low} to {high}, not {cfg[key]!r}")
    if not isinstance(cfg["port"], int):
        raise ConfigError("'port' must be a whole number")
    for key in ("notifications", "mood"):
        if not isinstance(cfg[key], bool):
            raise ConfigError(f"'{key}' must be true or false")
    for key in ("language", "theme", "model"):
        if not is_text(cfg[key], 200):
            raise ConfigError(f"'{key}' must be a name, such as {DEFAULTS[key]!r}")
    if cfg["pc_kind"] not in PC_KINDS:
        raise ConfigError(f"'pc_kind' must be one of: {', '.join(PC_KINDS)}")
    if not isinstance(cfg["main_gpu"], str):
        raise ConfigError("'main_gpu' must be a part of a graphics card's name, or empty")
    names = cfg["sensor_names"]
    if not isinstance(names, dict) or not all(is_text(name, 60) for name in names.values()):
        raise ConfigError("'sensor_names' must map a sensor's key to a name of up to 60 characters")
    if not isinstance(cfg["alerts"], list):
        raise ConfigError("'alerts' must be a list, between [ and ]")
    for rule in cfg["alerts"]:
        _check_alert(rule)
    ids = [rule["id"] for rule in cfg["alerts"]]
    if repeated := {i for i in ids if ids.count(i) > 1}:
        raise ConfigError(f"two alerts have the id {', '.join(sorted(repeated))}")


def load() -> dict:
    """The settings: the defaults, and over them what config.json says."""
    cfg = copy.deepcopy(DEFAULTS) | _read()
    _check(cfg)
    return cfg
