"""What an event in the Windows log means for a person: a crash, a disk that failed, a threat.

Every kind of event that can become a finding has a row in WATCHED, with the function that puts it
into words. A function says what Windows recorded, and never more than that.
"""
from __future__ import annotations

import ctypes
import re
import winreg
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from . import eventlog
from .findings import clock
from .history import History
from .lang import N, pack

MINUTE, HOUR, DAY = 60_000, 3_600_000, 86_400_000
_LAST_READING = ("cpu_temp_max", "cpu_power", "cpu_load", "gpu_temp", "gpu_power", "gpu_load")


def _finding(
    event: dict,
    kind: str,
    severity: str,
    title: str,
    detail: str,
    key: str | None = None,
    state: str = "open",
    **evidence: object,
) -> dict:
    """key: what makes two events the same problem. Without one: the same kind on the same day."""
    return {
        "key": key or f"{kind}:{_day(event)}",
        "kind": kind,
        "severity": severity,
        "title": title,
        "detail": detail,
        "state": state,
        "evidence": {"event": f"{event['provider']} {event['id']}", **evidence},
    }


def _day(event: dict) -> str:
    """The day of an event on the calendar of this PC."""
    return datetime.fromtimestamp(event["ts"] / 1000).strftime("%Y-%m-%d")


def _first(event: dict) -> str:
    """The first value of an event, which in many events is the name of what it is about."""
    return next(iter(event["data"].values()), "")


# -- the PC itself -------------------------------------------------------------


def _unclean_start(event: dict, history: Path) -> dict:
    """What was recorded around a start that Windows calls unclean."""
    system, noticed = eventlog.LOGS["system"], event["ts"]
    code = int(event["data"].get("BugcheckCode") or 0)
    near = eventlog.query(
        system,
        "*[System[(EventID=12 or EventID=29) and"
        f" {eventlog.between(noticed - 5 * MINUTE, noticed + 5 * MINUTE)}]]",
    )
    boots = [e["ts"] for e in near if _is(e, "Kernel-General", 12) and e["ts"] <= noticed]
    boot = max(boots, default=noticed)
    no_fast_startup = next((e for e in near if _is(e, "Kernel-Boot", 29)), None)
    before = eventlog.query(
        system, f"*[System[TimeCreated[@SystemTime<'{eventlog.utc(boot)}']]]", 1, True
    )
    asked = eventlog.query(
        system,
        "*[System[Provider[@Name='User32'] and EventID=1074 and"
        f" {eventlog.between(boot - 14 * HOUR, boot)}]]",
        1,
        True,
    )
    evidence = {
        "started_again": clock(boot),
        "bugcheck_code": hex(code),
        "sleep_in_progress": event["data"].get("SleepInProgress"),
        "last_event_before": clock(before[0]["ts"]) if before else None,
        "shutdown_requested": clock(asked[0]["ts"]) if asked else None,
        "fast_startup_error": _status(_first(no_fast_startup)) if no_fast_startup else None,
        "last_reading": _last_reading(history, boot)
        or "not available: the monitor was not running then",
    }
    seen = ""
    if before:
        seen = pack("The last event before that was recorded on {0}.", clock(before[0]["ts"]))

    if code:
        kind, severity = "bluescreen", "critical"
        title = N("Windows crashed and the PC started again")
        detail = pack("Error code: {0}. {1}", hex(code), seen)
    elif no_fast_startup:
        kind, severity = "fast_startup", "warning"
        title = N("The shutdown was not completed, and the fast startup failed")
        detail = pack(
            "The PC started on {0} without using the state that it had saved. {1} This happens, for"
            " example, when the power was cut before the shutdown was done. It does not prove a"
            " fault while working.",
            clock(boot),
            seen,
        )
    else:
        kind, severity = "power_loss", "critical"
        title = N("The PC went off or got stuck without a proper shutdown")
        detail = pack(
            "The PC started again on {0}, without a blue screen. {1} The reason was not recorded: a"
            " power cut, a long press on the button, a freeze or the hardware.",
            clock(boot),
            seen,
        )
    return _finding(event, kind, severity, title, detail, f"unclean:{boot}", **evidence)


def _is(event: dict, provider: str, number: int) -> bool:
    return event["id"] == number and event["provider"].endswith(provider)


def _status(number: str) -> str:
    """A Windows error the way it is written everywhere: 3221225684 -> 0xC00000D4."""
    return f"0x{int(number or '0', 0) & 0xFFFFFFFF:X}"


def _last_reading(history: Path, before: int) -> dict | None:
    """What the sensors showed last before a crash, if the monitor ran in the two days before it."""
    with History(history) as r:
        row = r.con.execute(
            "SELECT * FROM samples WHERE ts<? AND ts>? ORDER BY ts DESC LIMIT 1",
            (before, before - 2 * DAY),
        ).fetchone()
    if not row:
        return None
    return {name: row[name] for name in _LAST_READING} | {"time": clock(row["ts"])}


def _blue_screen(event: dict) -> dict:
    code = _first(event).split(" ")[0]
    return _finding(
        event,
        "bluescreen",
        "critical",
        N("Windows crashed (blue screen)"),
        pack(
            "Error code: {0}. The code tells what kind of failure it was, not always which part"
            " failed.",
            code,
        ),
        f"bluescreen:{event['ts']}",
        code=code,
    )


def _hardware_error(event: dict) -> dict:
    data = event["data"]
    device = data.get("PrimaryDeviceName", "")
    if event["level"] <= 2:  # critical or error
        return _finding(
            event,
            "whea_fatal",
            "critical",
            N("Windows recorded a hardware error that was not corrected"),
            N(
                "The CPU, the memory or the board reported it. It is worth checking what ran then"
                " and what the temperatures were."
            ),
            f"whea_fatal:{event['ts']}",
            device=device,
            data=data,
        )
    if event["id"] != 17:
        return _finding(
            event,
            "whea",
            "warning",
            N("A corrected hardware error"),
            N("The hardware corrected the error by itself."),
            f"whea:{event['id']}:{_day(event)}",
            device=device,
        )
    ids = re.search(r"VEN_(\w{4})&DEV_(\w{4})", device)
    where = f"{ids[1]}:{ids[2]}" if ids else "?"
    slot = None
    if data.get("Bus"):
        parts = (data.get(part, "0") for part in ("Bus", "Device", "Function"))
        slot = ":".join(str(int(part, 16)) for part in parts)
    name = _behind_port(device) or _pci_name(device)
    return _finding(
        event,
        "whea",
        "warning",
        N("Corrected transfer errors on a PCI Express link"),
        pack(
            "The hardware corrected every error by itself, and Windows reported no loss of data. A"
            " large number points to an unclean link of {0}: a card that does not sit well, a riser"
            " cable or a PCIe setting of the board.",
            name or where,
        ),
        f"whea:{where}:{slot}:{_day(event)}",
        device=device,
        device_name=name,
        bus_device_function=slot,
        corrected_status=data.get("CorrectableErrorStatus"),
    )


def _cpu_limited(event: dict) -> dict:
    return _finding(
        event,
        "cpu_limited",
        "warning",
        N("The firmware limited the speed of the CPU"),
        N("Windows recorded that the firmware slowed the CPU down."),
    )


def _memory_low(event: dict) -> dict:
    return _finding(
        event,
        "memory_low",
        "warning",
        N("The PC almost ran out of memory"),
        N("Windows recorded a shortage of virtual memory."),
    )


# -- disks and the graphics card -----------------------------------------------


def _disk_error(event: dict) -> dict:
    provider, number = event["provider"], event["id"]
    is_fault = provider == "disk" and number in (7, 52)  # a bad block; the disk expects to fail
    if is_fault:
        title = N("A disk reported a fault")
    else:
        title = N("A disk did not answer in time or failed at something")
    return _finding(
        event,
        "disk_error",
        "critical" if is_fault else "warning",
        title,
        N("It is worth making sure that there is a fresh backup, and checking the disk's health."),
        f"disk:{provider}:{number}:{_day(event)}",
        device=_first(event),
    )


def _file_system(event: dict) -> dict:
    if event["id"] == 55:
        severity = "warning"
        title, detail = N("Damage in the file system"), N("Windows found damage on a disk.")
    else:
        severity = "info"
        title, detail = N("Windows repaired the file system"), N("The repair is done.")
    return _finding(
        event,
        "file_system",
        severity,
        title,
        detail,
        f"ntfs:{event['id']}:{_day(event)}",
        volume=event["data"].get("DriveName") or _first(event),
    )


def _graphics_driver(event: dict) -> dict:
    return _finding(
        event,
        "gpu_driver",
        "warning",
        N("The driver of the graphics card got stuck or reported an error"),
        N(
            "If this comes back under load, it is worth comparing with the temperature and the"
            " power at that moment."
        ),
        f"gpu:{event['provider']}:{event['id']}:{_day(event)}",
    )


# -- programs and Windows ------------------------------------------------------


def _service_crash(event: dict) -> dict:
    service = _first(event)
    return _finding(
        event,
        "service_crash",
        "info",
        pack("A Windows service stopped working: {0}", service),
        N("The service ended without being asked to."),
        f"service:{service}",
        service=service,
    )


def _update_failed(event: dict) -> dict:
    update, code = event["data"].get("updateTitle"), event["data"].get("errorCode")
    return _finding(
        event,
        "update_failed",
        "info",
        N("An update could not be installed"),
        pack("{0}, code {1}.", update or "?", code or "?"),
        f"update:{update}:{_day(event)}",
        update=update,
        code=code,
    )


def _program_crash(event: dict) -> dict:
    program, data = _first(event), event["data"]
    # the fourth value; Windows did not give the values names before Windows 10
    part = data.get("ModuleName") or data.get("3") or "?"
    return _finding(
        event,
        "program_crash",
        "info",
        pack("A program crashed: {0}", program),
        pack("The part that failed: {0}.", part),
        f"crash:{program.lower()}:{event['id']}",
        program=program,
    )


def _program_hang(event: dict) -> dict:
    program = _first(event)
    return _finding(
        event,
        "program_crash",
        "info",
        pack("A program got stuck: {0}", program),
        N("Windows closed it because it stopped answering."),
        f"crash:{program.lower()}:{event['id']}",
        program=program,
    )


# -- Defender ------------------------------------------------------------------


def _threat_found(event: dict) -> dict:
    name = event["data"].get("Threat Name", "?")
    dealt = _dealt_with(name, event["ts"])
    if dealt:
        what_happened = pack(
            "Defender dealt with it on {0}: {1}.",
            clock(dealt["ts"]),
            dealt["data"].get("Action Name"),
        )
    else:
        what_happened = N("There is no record that this was completed.")
    return _threat(
        event,
        "warning",
        pack("Defender found a threat: {0}", name),
        what_happened,
        "over" if dealt else "open",
    )


def _dealt_with(threat: str, since: int) -> dict | None:
    """The event that says that Defender acted on this threat, without an error."""
    done = eventlog.query(
        eventlog.LOGS["defender"],
        f"*[System[EventID=1117 and TimeCreated[@SystemTime>='{eventlog.utc(since)}']]]",
    )
    for event in done:
        data = event["data"]
        has_error = (data.get("Error Code") or "").strip("0x")  # 0x00000000 is success
        if data.get("Threat Name") == threat and not has_error:
            return event
    return None


def _threat_left(event: dict) -> dict:
    return _threat(
        event,
        "critical",
        pack("Defender could not deal with a threat: {0}", event["data"].get("Threat Name", "?")),
        N("Windows Security has to be opened to deal with it."),
        "open",
    )


def _threat(event: dict, severity: str, title: str, what_happened: str, state: str) -> dict:
    data = event["data"]
    name = data.get("Threat Name", "?")
    level = pack("Level by Defender: {0}.", data.get("Severity Name", "?"))
    return _finding(
        event,
        "threat",
        severity,
        title,
        pack("{0} {1}", level, what_happened),
        f"threat:{event['id']}:{name}:{_day(event)}",
        state,
        threat=name,
        path=data.get("Path"),
    )


def _protection_off(event: dict) -> dict:
    return _finding(
        event,
        "protection_off",
        "warning",
        N("A protection of Defender was turned off"),
        N("Defender wrote this in its own log."),
        f"defender:{event['id']}:{_day(event)}",
    )


# -- names of devices ----------------------------------------------------------

_names: dict[str, str | None] = {}


def _first_instance(device: str) -> str | None:
    r"""PCI\VEN_10DE&DEV_2204&SUBSYS_... -> the path of the first such device in this PC."""
    model = "\\".join(device.split("\\")[:2])
    try:
        path = rf"SYSTEM\CurrentControlSet\Enum\{model}"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            return f"{model}\\{winreg.EnumKey(key, 0)}"
    except OSError:
        return None


def _pci_name(device: str) -> str | None:
    """The name Windows gives a PCI device, from the registry."""
    if device in _names:
        return _names[device]
    _names[device] = None
    if instance := _first_instance(device):
        try:
            path = rf"SYSTEM\CurrentControlSet\Enum\{instance}"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                # "@oem1.inf,%name%;Name of the device"
                _names[device] = winreg.QueryValueEx(key, "DeviceDesc")[0].split(";")[-1]
        except OSError:
            pass
    return _names[device]


def _behind_port(device: str) -> str | None:
    """The name of what is connected behind a PCI Express port, such as the graphics card."""
    friendly_name, description = 0xD, 0x1  # CM_DRP_FRIENDLYNAME, CM_DRP_DEVICEDESC
    manager = ctypes.WinDLL("cfgmgr32")
    port, child = ctypes.c_ulong(), ctypes.c_ulong()
    instance = _first_instance(device)
    if not instance or manager.CM_Locate_DevNodeW(ctypes.byref(port), instance, 0):
        return None
    if manager.CM_Get_Child(ctypes.byref(child), port, 0):
        return None
    for which in (friendly_name, description):
        name = ctypes.create_unicode_buffer(256)
        size = ctypes.c_ulong(ctypes.sizeof(name))
        failed = manager.CM_Get_DevNode_Registry_PropertyW(
            child, which, None, name, ctypes.byref(size), 0
        )
        if not failed and name.value:
            return name.value
    return None


# -- which events --------------------------------------------------------------


class Watched(NamedTuple):
    log: str  # a key of eventlog.LOGS
    provider: str
    ids: tuple[int, ...]  # empty: every event of this provider
    judge: Callable[[dict], dict] | None


_KERNEL_POWER = "Microsoft-Windows-Kernel-Power"
_DEFENDER = "Microsoft-Windows-Windows Defender"
WATCHED = [
    Watched("system", _KERNEL_POWER, (41,), None),  # _unclean_start: see judge()
    Watched("system", "Microsoft-Windows-WER-SystemErrorReporting", (1001,), _blue_screen),
    Watched("system", "Microsoft-Windows-WHEA-Logger", (), _hardware_error),
    Watched("system", "disk", (7, 11, 51, 52, 153, 154), _disk_error),
    Watched("system", "storahci", (11, 129), _disk_error),
    Watched("system", "stornvme", (11, 129), _disk_error),
    Watched("system", "volmgr", (161,), _disk_error),
    Watched("system", "Ntfs", (55, 130), _file_system),
    Watched("system", "Microsoft-Windows-Ntfs", (55, 130), _file_system),
    Watched("system", "Display", (4101,), _graphics_driver),
    Watched("system", "nvlddmkm", (13, 14, 153), _graphics_driver),
    Watched("system", "Microsoft-Windows-Kernel-Processor-Power", (37,), _cpu_limited),
    Watched("system", "Microsoft-Windows-Resource-Exhaustion-Detector", (2004,), _memory_low),
    Watched("system", "Service Control Manager", (7031, 7034), _service_crash),
    Watched("system", "Microsoft-Windows-WindowsUpdateClient", (20,), _update_failed),
    Watched("application", "Application Error", (1000,), _program_crash),
    Watched("application", "Application Hang", (1002,), _program_hang),
    Watched("defender", _DEFENDER, (1116,), _threat_found),
    Watched("defender", _DEFENDER, (1118, 1119), _threat_left),
    Watched("defender", _DEFENDER, (5001, 5010, 5012), _protection_off),
]


def query(log: str, after: int, until: int) -> str:
    """Asks eventlog.query for what is watched in a log, from after one record up to another."""
    conditions = []
    for watched in WATCHED:
        if watched.log == log:
            condition = f"Provider[@Name='{watched.provider}']"
            if watched.ids:
                condition += f" and ({' or '.join(f'EventID={i}' for i in watched.ids)})"
            conditions.append(f"({condition})")
    records = f"EventRecordID>{after} and EventRecordID<={until}"
    return f"*[System[{records} and ({' or '.join(conditions)})]]"


def judge(event: dict, history: Path) -> dict | None:
    """What to add to the findings for an event, or None.

    history: the file with the readings, for what the sensors showed before a crash.
    """
    if event["provider"] == _KERNEL_POWER:
        return _unclean_start(event, history)
    for watched in WATCHED:
        if watched.provider == event["provider"]:
            if not watched.ids or event["id"] in watched.ids:
                return watched.judge(event)
    return None
