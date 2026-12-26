"""What Windows tells about processes: the file, the times, the windows, the services in them, and
how much of the graphics card they use.

It only asks. A process is opened with no other right than to be asked for its times.
"""
from __future__ import annotations

import ctypes
import re
import string
from collections import Counter
from ctypes import wintypes as w

from .system import clean

_nt = ctypes.WinDLL("ntdll")
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_adv = ctypes.WinDLL("advapi32", use_last_error=True)
_u32 = ctypes.WinDLL("user32", use_last_error=True)

_UNIX_EPOCH = 11_644_473_600_000  # ms from the year 1601, where Windows begins to count

# -- where a process comes from ------------------------------------------------

_PROCESS_ID_INFORMATION = 88  # of NtQuerySystemInformation
_QUERY_LIMITED_INFORMATION = 0x1000
_LONGEST_PATH = 1024  # characters


class _Text(ctypes.Structure):
    _fields_ = [("length", w.USHORT), ("size", w.USHORT), ("buffer", ctypes.c_void_p)]


class _Image(ctypes.Structure):
    _fields_ = [("pid", ctypes.c_void_p), ("name", _Text)]


_k32.OpenProcess.restype = w.HANDLE
_k32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
_k32.CloseHandle.argtypes = [w.HANDLE]
_k32.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(ctypes.c_ulonglong)] * 4
_k32.GetProcessIoCounters.argtypes = [w.HANDLE, ctypes.c_void_p]

_drives: dict[str, str] = {}  # \device\harddiskvolume3 -> C:


def _read_drives() -> dict[str, str]:
    found = {}
    device = ctypes.create_unicode_buffer(_LONGEST_PATH)
    for letter in string.ascii_uppercase:
        if _k32.QueryDosDeviceW(f"{letter}:", device, _LONGEST_PATH):
            found[device.value.lower()] = f"{letter}:"
    return found


def dos_path(path: str) -> str:
    r"""\Device\HarddiskVolume3\x -> C:\x"""
    if not path.lower().startswith("\\device\\"):
        return path
    volume, _, rest = path[len("\\device\\") :].partition("\\")
    device = f"\\device\\{volume}".lower()
    if device not in _drives:  # the first question, or a disk that was connected since
        _drives.clear()
        _drives.update(_read_drives())
    return f"{_drives[device]}\\{rest}" if device in _drives else path


def process_path(pid: int) -> str | None:
    """The program file of a process.

    Windows answers this for system processes too, without opening them.
    """
    path = ctypes.create_unicode_buffer(_LONGEST_PATH)
    room = ctypes.sizeof(path) - ctypes.sizeof(ctypes.c_wchar)
    about = _Image(pid, _Text(0, room, ctypes.addressof(path)))
    failed = _nt.NtQuerySystemInformation(
        _PROCESS_ID_INFORMATION, ctypes.byref(about), ctypes.sizeof(about), None
    )
    return None if failed or not path.value else dos_path(clean(path.value))


def hold(pid: int) -> int | None:
    """A handle that can only ask for facts, or None for a protected process."""
    return _k32.OpenProcess(_QUERY_LIMITED_INFORMATION, False, pid) or None


def release(handle: int) -> None:
    _k32.CloseHandle(handle)


def last_use(handle: int) -> tuple[int, int, int] | None:
    """(CPU time, bytes read, bytes written) of a process that has ended, and lets go of it."""
    created, ended, kernel, user = (ctypes.c_ulonglong() for _ in range(4))
    times = (ctypes.byref(value) for value in (created, ended, kernel, user))
    counters = (ctypes.c_ulonglong * 6)()  # how many reads, writes and others, and their bytes
    is_known = _k32.GetProcessTimes(handle, *times) and _k32.GetProcessIoCounters(handle, counters)
    release(handle)
    return (kernel.value + user.value, counters[3], counters[4]) if is_known else None


def busy_time() -> int | None:
    """How long all the threads of the processor worked since the start, in 100 ns."""
    idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
    if not _k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return None
    return kernel.value + user.value - idle.value  # the time of the kernel includes the idle time


def filetime_ms(ticks: int) -> int | None:
    """A time of Windows in ms since 1970. 0 means that there is none."""
    return ticks // 10_000 - _UNIX_EPOCH if ticks else None


# -- windows on the screen -------------------------------------------------------

_GW_OWNER = 4
_u32.IsWindowVisible.argtypes = [w.HWND]
_u32.GetWindowTextLengthW.argtypes = [w.HWND]
_u32.GetWindow.restype = w.HWND
_u32.GetWindow.argtypes = [w.HWND, w.UINT]
_u32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
_u32.FindWindowExW.restype = w.HWND
_u32.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
_u32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]


def windows() -> list[tuple[int, int]]:
    """(window, process) of every main window that is open.

    Only that it has a title is checked: the title itself is not read.
    """
    found: list[tuple[int, int]] = []
    kind = ctypes.create_unicode_buffer(64)

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def look(window: int, _: int) -> bool:
        if not _u32.IsWindowVisible(window) or not _u32.GetWindowTextLengthW(window):
            return True
        owner = _u32.GetWindow(window, _GW_OWNER)
        if owner and _u32.IsWindowVisible(owner):
            return True  # a dialog of another window
        inside = window
        if _u32.GetClassNameW(window, kind, len(kind)) and kind.value == "ApplicationFrameWindow":
            # Windows draws the frame, and the app is inside it
            inside = _u32.FindWindowExW(window, None, "Windows.UI.Core.CoreWindow", None)
        if inside:
            pid = w.DWORD()
            _u32.GetWindowThreadProcessId(inside, ctypes.byref(pid))
            found.append((window, pid.value))
        return True

    _u32.EnumWindows(look, 0)
    return found


# -- services --------------------------------------------------------------------

SERVICES, DRIVERS = 0x30, 0x0B  # kinds for services()
_ENUMERATE_SERVICE = 0x4
_PROCESS_INFO, _STATE_ALL = 0, 3
_RUNNING = 4
_ERROR_MORE_DATA = 234


class _Status(ctypes.Structure):
    _fields_ = [
        (name, w.DWORD) for name in "type state accepted exit specific check hint pid flags".split()
    ]


class _Service(ctypes.Structure):
    _fields_ = [("name", w.LPWSTR), ("title", w.LPWSTR), ("status", _Status)]


_adv.OpenSCManagerW.restype = ctypes.c_void_p
_adv.CloseServiceHandle.argtypes = [ctypes.c_void_p]
_adv.EnumServicesStatusExW.argtypes = [
    *(ctypes.c_void_p, ctypes.c_int, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD),
    *[ctypes.POINTER(w.DWORD)] * 3,
    w.LPCWSTR,
]


def services(kinds: int = SERVICES) -> dict[str, dict]:
    """Name in lower case -> name, title, running, pid."""
    manager = _adv.OpenSCManagerW(None, None, _ENUMERATE_SERVICE)
    if not manager:
        raise OSError(ctypes.get_last_error(), "the service list is not readable")
    try:
        return {
            row.name.lower(): {
                "name": row.name,
                "title": row.title,
                "running": row.status.state == _RUNNING,
                "pid": row.status.pid,
            }
            for row in _service_rows(manager, kinds)
        }
    finally:
        _adv.CloseServiceHandle(manager)


def _service_rows(manager: int, kinds: int) -> ctypes.Array | tuple:
    size = 256 * 1024
    for _ in range(5):  # a service may be added between two questions
        rows = ctypes.create_string_buffer(size)
        missing, count, resume = w.DWORD(), w.DWORD(), w.DWORD(0)
        numbers = (ctypes.byref(number) for number in (missing, count, resume))
        if _adv.EnumServicesStatusExW(
            manager, _PROCESS_INFO, kinds, _STATE_ALL, rows, size, *numbers, None
        ):
            return (_Service * count.value).from_buffer(rows) if count.value else ()
        if ctypes.get_last_error() != _ERROR_MORE_DATA:
            raise OSError(ctypes.get_last_error(), "the service list is not readable")
        size += missing.value + 32 * 1024
    raise OSError(_ERROR_MORE_DATA, "the service list keeps growing")


# -- the graphics card, per process ----------------------------------------------


class _Value(ctypes.Structure):
    _fields_ = [("status", w.DWORD), ("number", ctypes.c_double)]


class _Row(ctypes.Structure):
    _fields_ = [("name", w.LPWSTR), ("value", _Value)]


class GpuUse:
    """Load and graphics memory of every process, from the counters that Task Manager uses.

    A row of the load is one engine of one card, such as
    pid_4242_luid_0x00000000_0x0000D3B4_phys_0_eng_5_engtype_VideoDecode. The cards and their
    engines work side by side, so their loads are never added up: a program is as busy as its
    busiest engine.
    """

    PATHS = {
        "load": r"\GPU Engine(*)\Utilization Percentage",
        "memory": r"\GPU Process Memory(*)\Dedicated Usage",
    }
    ROW = re.compile(r"pid_(\d+)_(.+)")
    _AS_DOUBLE = 0x8200  # PDH_FMT_DOUBLE | PDH_FMT_NOCAP100
    _MORE_DATA = 0x800007D2
    _VALID = (0, 1)  # PDH_CSTATUS_VALID_DATA, PDH_CSTATUS_NEW_DATA

    def __init__(self) -> None:
        self.reason: str | None = None  # why there is nothing to read
        self._query = ctypes.c_void_p()
        self._counters: dict[str, ctypes.c_void_p] = {}
        try:
            self._pdh = ctypes.WinDLL("pdh")
            if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)):
                raise OSError("Windows gave no counters")
            for name, path in self.PATHS.items():
                counter = ctypes.c_void_p()
                code = self._pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(counter))
                if code:
                    raise OSError(f"no counter {path}: 0x{code & 0xFFFFFFFF:X}")
                self._counters[name] = counter
            self._pdh.PdhCollectQueryData(self._query)
        except OSError as e:
            self.reason = str(e)

    def _rows(self, counter: ctypes.c_void_p) -> list[tuple[str, float]]:
        size, count = w.DWORD(0), w.DWORD(0)
        rows = None
        for _ in range(3):  # the first question only asks for the size
            code = self._pdh.PdhGetFormattedCounterArrayW(
                counter, self._AS_DOUBLE, ctypes.byref(size), ctypes.byref(count), rows
            )
            if code & 0xFFFFFFFF != self._MORE_DATA:
                break
            rows = ctypes.create_string_buffer(size.value)
        if code or rows is None:
            return []
        found = (_Row * count.value).from_buffer(rows)
        return [(row.name, row.value.number) for row in found if row.value.status in self._VALID]

    def read(self) -> dict[int, dict]:
        """pid -> {engines: {engine of a card: percent}, memory: bytes}"""
        if self.reason:
            return {}
        self._pdh.PdhCollectQueryData(self._query)
        found: dict[int, dict] = {}
        for name, percent in self._rows(self._counters["load"]):
            row = self.ROW.fullmatch(name)
            if row and percent > 0:
                about = found.setdefault(int(row[1]), {"engines": Counter(), "memory": 0})
                about["engines"][row[2]] += percent
        for name, size in self._rows(self._counters["memory"]):
            if row := self.ROW.fullmatch(name):
                about = found.setdefault(int(row[1]), {"engines": Counter(), "memory": 0})
                about["memory"] += int(size)
        return found

    def close(self) -> None:
        if self._query:
            self._pdh.PdhCloseQuery(self._query)


def engine_kind(engine: str) -> str:
    """luid_0x00000000_0x0000D3B4_phys_0_eng_5_engtype_VideoDecode -> VideoDecode"""
    return engine.rpartition("engtype_")[2]
