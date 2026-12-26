"""Read-only hardware sensors for Windows, standard library only.

Nothing here loads a driver, needs admin rights or changes a setting. What only a driver can read
comes from sensors/bin/ThisIsWarm-sensors.exe, a separate small program that runs as administrator.

Sources

  libre_hardware_monitor   CPU, motherboard, fans, voltages: what needs the sensor reader
  core_temp_shared_memory  CPU only, used when the sensor reader is off (Core Temp must be open)
  windows_kernel           CPU load, in all and of every core, memory, running processes
  nvidia_nvml              NVIDIA graphics cards (nvml.dll, installed with the NVIDIA driver)
  windows_storage_ioctl    disk temperature (from a handle that was opened with no access rights)

A source that has no reading answers {"ok": False, "reason": ...}. The first two are memory that
another program writes, so nothing in it is taken as it is: a value that cannot be true is None.

  py -m thisiswarm.sensors    what every source except the sensor reader says now
"""
from __future__ import annotations

import ctypes
import json
import os
import struct
import time
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes
from typing import NamedTuple

from .system import WINDOWS

SRC_CORETEMP = "core_temp_shared_memory"
#: a megabyte in this program, as in Windows: every value that is called _mb counts these
MB = 1024 * 1024  # bytes

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")

k32.OpenFileMappingW.restype = wintypes.HANDLE
k32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
k32.MapViewOfFile.restype = ctypes.c_void_p
k32.MapViewOfFile.argtypes = [wintypes.HANDLE, *[wintypes.DWORD] * 3, ctypes.c_size_t]
k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
k32.CloseHandle.argtypes = [wintypes.HANDLE]
k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [
    *(wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p),
    *(wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE),
]
k32.DeviceIoControl.argtypes = [
    *(wintypes.HANDLE, wintypes.DWORD),
    *(ctypes.c_void_p, wintypes.DWORD),
    *(ctypes.c_void_p, wintypes.DWORD),
    *(ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p),
]


def _nothing(reason: str) -> dict:
    """The answer of a source that has no reading now."""
    return {"ok": False, "reason": reason}


def _between(value: float, low: float, high: float, digits: int) -> float | None:
    """The value, or None when it cannot be true. NaN is between nothing."""
    return round(value, digits) if low < value < high else None


# --------------------------------------------------------------------------
# Memory that another program shares
# --------------------------------------------------------------------------

FILE_MAP_READ = 0x0004


@contextmanager
def _shared_memory(name: str, size: int) -> Iterator[int]:
    """The address of memory that another program shares.

    FileNotFoundError: nobody shares it now. PermissionError: not with this account. Any other
    OSError: it is smaller than this size.
    """
    handle = k32.OpenFileMappingW(FILE_MAP_READ, False, name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        view = k32.MapViewOfFile(handle, FILE_MAP_READ, 0, 0, size)
        if not view:  # Windows then says "access denied", and that is not what is wrong
            raise OSError(f"{name} is smaller than {size} bytes")
        try:
            yield view
        finally:
            k32.UnmapViewOfFile(view)
    finally:
        k32.CloseHandle(handle)


# --------------------------------------------------------------------------
# Core Temp
# --------------------------------------------------------------------------


class CoreTempSharedDataEx(ctypes.Structure):
    """Layout from https://www.alcpu.com/CoreTemp/developers.html (structure version 2)."""

    _pack_ = 4
    _layout_ = "ms"
    _fields_ = [
        ("uiLoad", ctypes.c_uint32 * 256),
        ("uiTjMax", ctypes.c_uint32 * 128),
        ("uiCoreCnt", ctypes.c_uint32),
        ("uiCPUCnt", ctypes.c_uint32),
        ("fTemp", ctypes.c_float * 256),
        ("fVID", ctypes.c_float),
        ("fCPUSpeed", ctypes.c_float),
        ("fFSBSpeed", ctypes.c_float),
        ("fMultiplier", ctypes.c_float),
        ("sCPUName", ctypes.c_char * 100),
        ("ucFahrenheit", ctypes.c_ubyte),
        ("ucDeltaToTjMax", ctypes.c_ubyte),
        ("ucTdpSupported", ctypes.c_ubyte),
        ("ucPowerSupported", ctypes.c_ubyte),
        ("uiStructVersion", ctypes.c_uint32),
        ("uiTdp", ctypes.c_uint32 * 128),
        ("fPower", ctypes.c_float * 128),
        ("fMultipliers", ctypes.c_float * 256),
    ]


class CoreTemp:
    """Reads Core Temp's shared memory.

    The mapping is opened and closed on every read on purpose: holding it open would keep the last
    values alive after Core Temp exits, and they would then look like live readings.
    """

    MAPPING = "CoreTempMappingObjectEx"
    #: Identical readings for this long mean Core Temp has stopped updating.
    STALE_AFTER_S = 45.0
    MOST_CORES = 256  # of all the processors together
    MOST_CPUS = 128

    def __init__(self) -> None:
        self._last_raw: bytes | None = None
        self._last_change = time.monotonic()

    def _raw(self) -> bytes | None:
        size = ctypes.sizeof(CoreTempSharedDataEx)
        try:
            with _shared_memory(self.MAPPING, size) as view:
                return ctypes.string_at(view, size)
        except OSError:
            return None

    def read(self) -> dict:
        raw = self._raw()
        if raw is None:
            self._last_raw = None
            return _nothing("Core Temp is not running (its shared memory was not found)")
        now = time.monotonic()
        if raw != self._last_raw:
            self._last_raw = raw
            self._last_change = now
        age = now - self._last_change
        if age > self.STALE_AFTER_S:
            return _nothing(f"Core Temp has not updated its data for {int(age)} s")
        return self.parse(raw)

    @classmethod
    def parse(cls, raw: bytes) -> dict:
        shared = CoreTempSharedDataEx.from_buffer_copy(raw)
        cpus = shared.uiCPUCnt
        total = shared.uiCoreCnt * cpus
        if not 0 < total <= cls.MOST_CORES or cpus > cls.MOST_CPUS:
            return _nothing("Core Temp's shared memory holds no valid core count")

        limits = [cls._tj_max(shared, cpu) for cpu in range(cpus)]
        bus = _between(shared.fFSBSpeed, 0, 1000, 2)
        clocks: list[float | None] = [None] * total
        power = tdp = None
        if shared.uiStructVersion >= 2:  # the fields after it do not exist in version 1
            if bus:
                multipliers = shared.fMultipliers[:total]
                clocks = [cls._clock(multiplier, shared.fFSBSpeed) for multiplier in multipliers]
            if shared.ucPowerSupported:
                power = _between(sum(shared.fPower[:cpus]), 0, 1000, 1)
            if shared.ucTdpSupported:
                tdp = _between(sum(shared.uiTdp[:cpus]), 0, 10_000, 0)
        return {
            "ok": True,
            "source": SRC_CORETEMP,
            "name": shared.sCPUName.decode("ascii", "replace").strip(),
            "cores": total,
            "tjmax": limits[0],
            "tdp": tdp,
            "temps": [cls._temp(shared, i, limits[i // shared.uiCoreCnt]) for i in range(total)],
            "loads": [load if load <= 100 else None for load in shared.uiLoad[:total]],
            "clocks": clocks,
            "clock": _between(shared.fCPUSpeed, 0, 20_000, 1),
            "bus": bus,
            "vid": _between(shared.fVID, 0, 3, 4),
            "power": power,
            "struct_version": shared.uiStructVersion,
        }

    @staticmethod
    def _tj_max(shared: CoreTempSharedDataEx, cpu: int) -> float | None:
        limit = float(shared.uiTjMax[cpu])
        # In Fahrenheit mode, versions before 1.20.1 give it sometimes in Celsius. No CPU has a
        # limit of 150 °C, so a larger number is in Fahrenheit.
        if shared.ucFahrenheit and limit > 150:
            limit = (limit - 32) * 5 / 9
        return _between(limit, 0, 200, 1)

    @staticmethod
    def _temp(shared: CoreTempSharedDataEx, core: int, limit: float | None) -> float | None:
        """Core Temp shares what it shows: Celsius or Fahrenheit, a temperature or what is left."""
        value = shared.fTemp[core]
        if shared.ucDeltaToTjMax:
            if limit is None:
                return None
            value = limit - (value * 5 / 9 if shared.ucFahrenheit else value)
        elif shared.ucFahrenheit:
            value = (value - 32) * 5 / 9
        return _between(value, 0, 130, 1)

    @staticmethod
    def _clock(multiplier: float, bus: float) -> float | None:
        return round(multiplier * bus, 1) if 1 <= multiplier <= 100 else None


# --------------------------------------------------------------------------
# The sensor reader (LibreHardwareMonitor through the PawnIO driver)
# --------------------------------------------------------------------------


class HardwareReader:
    """Reads what sensors/SensorReader.cs offers in shared memory.

    The layout is described there; hardware.py knows what the names mean.
    """

    MAPPING = "Local\\ThisIsWarm-sensors"
    MAGIC = 0x4D524157
    HEADER = struct.Struct("<iiqi")  # magic, sequence, time in ms, length of the JSON
    CAPACITY = 256 * 1024  # bytes, with the header
    STALE_AFTER_S = 10.0
    LONGEST_TEXT = 1000  # characters; the path of a device can be long
    LARGEST = 1e15  # no sensor reaches it, and SQLite and JSON can hold it

    def read(self) -> dict:
        try:
            with _shared_memory(self.MAPPING, self.CAPACITY) as view:
                found = self._copy(view)
        except FileNotFoundError:
            return _nothing("the sensor reader is not running")
        except PermissionError:
            return _nothing("the sensor reader runs, and this account may not read its data")
        except OSError:
            return _nothing("the sensor reader's data cannot be opened")
        if isinstance(found, str):
            return _nothing(found)
        written_ms, raw = found
        age = time.time() - written_ms / 1000
        if age > self.STALE_AFTER_S:
            return _nothing(f"the sensor reader has not updated its data for {int(age)} s")
        if age < -self.STALE_AFTER_S:
            return _nothing("the sensor reader's data carries a time in the future")
        try:
            return {"ok": True, "ts": written_ms, **self.parse(raw)}
        except (ValueError, KeyError, TypeError, RecursionError):
            return _nothing("the sensor reader's data cannot be understood")

    def is_there(self) -> bool:
        """Does a reader run, whether or not its data can be read?"""
        try:
            with _shared_memory(self.MAPPING, self.HEADER.size):
                return True
        except FileNotFoundError:
            return False
        except OSError:
            return True

    def _copy(self, view: int) -> tuple[int, bytes] | str:
        """(time in ms, JSON), or why there is none.

        The sequence is odd while the reader writes. When it changed during the copy, the copy may
        be half of one moment and half of the next.
        """
        size = self.HEADER.size
        for _ in range(25):
            magic, sequence, written_ms, length = self.HEADER.unpack(ctypes.string_at(view, size))
            if not sequence:
                return "the sensor reader is still starting"
            is_whole = sequence % 2 == 0 and 0 < length <= self.CAPACITY - size
            if magic == self.MAGIC and is_whole:
                raw = ctypes.string_at(view + size, length)
                after = self.HEADER.unpack(ctypes.string_at(view, size))[1]
                if after == sequence:
                    return written_ms, raw
            time.sleep(0.002)
        return "the sensor reader is busy"

    @classmethod
    def parse(cls, raw: bytes) -> dict:
        """{library, driver, hardware}, where every name is text and every value a number or None.

        Raises ValueError, KeyError or TypeError when it has another form.
        """

        def text(value: object) -> str:
            # "replace": half of a character pair would make every answer impossible to send
            return str(value)[: cls.LONGEST_TEXT].encode("utf-8", "replace").decode("utf-8")

        def number(value: object) -> float | None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None
            return value if -cls.LARGEST < value < cls.LARGEST else None  # JSON may hold NaN

        said = json.loads(raw)
        hardware = []
        for part in said["hardware"]:
            row = {key: text(part[key]) for key in ("id", "name", "type")}
            row["parent"] = text(part["parent"]) if part.get("parent") else None
            if part.get("error"):
                row["error"] = text(part["error"])
            row["sensors"] = [
                [text(key), text(name), text(kind), number(value)]
                for key, name, kind, value in part["sensors"]
            ]
            hardware.append(row)
        driver = said["driver"]
        return {
            "library": text(said["library"]),
            "driver": text(driver) if driver else None,
            "hardware": hardware,
        }


# --------------------------------------------------------------------------
# Windows: CPU load, memory, processes
# --------------------------------------------------------------------------


class _MemoryStatus(ctypes.Structure):  # MEMORYSTATUSEX
    _fields_ = [
        ("size", wintypes.DWORD),
        ("percent", wintypes.DWORD),
        ("total", ctypes.c_uint64),
        ("free", ctypes.c_uint64),
        ("total_page_file", ctypes.c_uint64),
        ("free_page_file", ctypes.c_uint64),
        ("total_virtual", ctypes.c_uint64),
        ("free_virtual", ctypes.c_uint64),
        ("free_extended", ctypes.c_uint64),
    ]


class _CoreInfo(ctypes.Structure):  # SYSTEM_LOGICAL_PROCESSOR_INFORMATION
    _fields_ = [
        ("mask", ctypes.c_size_t),
        ("relation", ctypes.c_int),  # 0: this row is a core
        ("more", ctypes.c_ubyte * 16),
    ]


class _ThreadTimes(ctypes.Structure):  # SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION
    _fields_ = [
        ("idle", ctypes.c_int64),
        ("kernel", ctypes.c_int64),
        ("user", ctypes.c_int64),
        ("more", ctypes.c_ubyte * 24),
    ]


class _Times(NamedTuple):
    """Since Windows started, in its own units of 100 ns."""

    idle: int
    all: int


def _load(idle: int, total: int) -> float | None:
    """In percent."""
    return 100 * (1 - idle / total) if total > 0 else None


class WindowsStats:
    """CPU load and memory use. Works on every PC: no driver, no administrator."""

    #: Windows gives the tables below for one group of at most 64 logical processors
    MOST_THREADS = 64
    _THREAD_TIMES = 8  # the number of this table in NtQuerySystemInformation

    def __init__(self) -> None:
        self._before = self._times()
        self._cores = self._topology()
        self._threads = self._thread_times()
        self.cpu_name = self._name()

    @staticmethod
    def _name() -> str | None:
        try:
            import winreg

            path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                name = str(winreg.QueryValueEx(key, "ProcessorNameString")[0])
        except (ImportError, OSError):
            return None
        return " ".join(name.split()) or None

    @classmethod
    def _topology(cls) -> list[int]:
        """Which logical processors each core has, as bits. Empty when there are too many."""
        if (os.cpu_count() or 0) > cls.MOST_THREADS:
            return []
        size = wintypes.DWORD(0)
        k32.GetLogicalProcessorInformation(None, ctypes.byref(size))
        rows = (_CoreInfo * (size.value // ctypes.sizeof(_CoreInfo)))()
        if not k32.GetLogicalProcessorInformation(rows, ctypes.byref(size)):
            return []
        return [row.mask for row in rows if row.relation == 0]

    @classmethod
    def _thread_times(cls) -> list[_Times]:
        """The times of every logical processor."""
        rows = (_ThreadTimes * cls.MOST_THREADS)()
        got = wintypes.ULONG()
        failed = ntdll.NtQuerySystemInformation(
            cls._THREAD_TIMES, rows, ctypes.sizeof(rows), ctypes.byref(got)
        )
        if failed:
            return []
        count = got.value // ctypes.sizeof(_ThreadTimes)
        # the time of the kernel includes the idle time
        return [_Times(row.idle, row.kernel + row.user) for row in rows[:count]]

    @staticmethod
    def _times() -> _Times:
        """The times of all the processors together."""
        idle, kernel, user = ctypes.c_uint64(), ctypes.c_uint64(), ctypes.c_uint64()
        k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
        return _Times(idle.value, kernel.value + user.value)

    def _core_loads(self) -> list[int | None]:
        before, now = self._threads, self._thread_times()
        self._threads = now
        if len(now) != len(before):
            return []
        loads = []
        for mask in self._cores:
            mine = [i for i in range(len(now)) if mask >> i & 1]
            idle = sum(now[i].idle - before[i].idle for i in mine)
            load = _load(idle, sum(now[i].all - before[i].all for i in mine))
            loads.append(None if load is None else round(max(0, min(100, load))))
        return loads

    @staticmethod
    def _memory() -> dict | None:
        status = _MemoryStatus(ctypes.sizeof(_MemoryStatus))
        if not k32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return {"used_mb": (status.total - status.free) // MB, "total_mb": status.total // MB}

    def read(self) -> dict:
        """The loads are the average since the last call."""
        before, now = self._before, self._times()
        self._before = now
        load = _load(now.idle - before.idle, now.all - before.all)
        return {
            "load": None if load is None else round(load, 1),
            "memory": self._memory(),
            "cores": self._core_loads(),
            "cpu_name": self.cpu_name,
        }


class _ProcessInfo(ctypes.Structure):
    """The start of SYSTEM_PROCESS_INFORMATION, as 64-bit Windows lays it out."""

    _fields_ = [
        ("next", ctypes.c_uint32),  # bytes from here to the next process, 0 at the last one
        ("threads", ctypes.c_uint32),
        ("private_working_set", ctypes.c_uint64),
        ("hard_faults", ctypes.c_uint32),
        ("most_threads", ctypes.c_uint32),
        ("cycles", ctypes.c_uint64),
        ("created", ctypes.c_int64),
        ("user", ctypes.c_int64),
        ("kernel", ctypes.c_int64),
        ("name_bytes", ctypes.c_uint16),
        ("name_room", ctypes.c_uint16),
        ("name_at", ctypes.c_uint64),
        ("priority", ctypes.c_int32),
        ("pid", ctypes.c_uint64),
        ("parent", ctypes.c_uint64),
        ("handles", ctypes.c_uint32),
        ("session", ctypes.c_uint32),
        ("key", ctypes.c_uint64),
        ("most_virtual", ctypes.c_uint64),
        ("virtual", ctypes.c_uint64),
        ("page_faults", ctypes.c_uint32),
        ("most_working_set", ctypes.c_uint64),
        ("working_set", ctypes.c_uint64),
        ("pools", ctypes.c_uint64 * 4),
        ("page_file", ctypes.c_uint64),
        ("most_page_file", ctypes.c_uint64),
        ("private_pages", ctypes.c_uint64),
        ("operations", ctypes.c_uint64 * 3),
        ("read", ctypes.c_uint64),
        ("written", ctypes.c_uint64),
    ]


class Process(NamedTuple):
    """One process. Times are in Windows' own units of 100 ns, sizes in bytes."""

    pid: int
    created: int
    cpu_time: int
    name: str
    working_set: int
    parent: int
    threads: int
    handles: int
    session: int
    private: int  # the part of the working set that no other process shares
    read: int  # from files, pipes and devices together
    written: int


class Processes:
    """CPU use per process between two calls, from a single kernel query.

    Only the program's file name, id and CPU share are kept. Command lines are deliberately not
    read: they can hold passwords and private paths.
    """

    _PROCESSES = 5  # the number of this table in NtQuerySystemInformation
    _TOO_SMALL = 0xC0000004  # STATUS_INFO_LENGTH_MISMATCH

    def __init__(self) -> None:
        self._table = ctypes.create_string_buffer(MB)
        self._used: dict[tuple[int, int], int] = {}  # (pid, created) -> CPU time at the last call
        self._asked_at = time.perf_counter()
        self._cpus = os.cpu_count() or 1
        self.top()  # the first call only records the starting point

    def _query(self) -> bool:
        """Fills the table. It grows while Windows says that it is too small."""
        needed = wintypes.ULONG()
        for _ in range(4):
            size = len(self._table)
            status = ntdll.NtQuerySystemInformation(
                self._PROCESSES, self._table, size, ctypes.byref(needed)
            )
            if status & 0xFFFFFFFF != self._TOO_SMALL:
                return status == 0
            # some room for processes that start until the next try
            self._table = ctypes.create_string_buffer(max(size * 2, needed.value + MB // 4))
        return False

    def scan(self) -> list[Process]:
        """Every process, as Windows lists them."""
        if not self._query():
            return []
        found = []
        at = 0
        while True:
            row = _ProcessInfo.from_buffer(self._table, at)
            if row.pid:  # 0 is the idle process
                found.append(self._process(row))
            if not row.next:
                return found
            at += row.next

    def _process(self, row: _ProcessInfo) -> Process:
        name = "?"
        start = row.name_at - ctypes.addressof(self._table)
        if row.name_at and 0 <= start < len(self._table):
            raw = self._table[start : start + row.name_bytes]
            name = raw.decode("utf-16-le", "replace")
        return Process(
            pid=row.pid,
            created=row.created,
            cpu_time=row.user + row.kernel,
            name=name,
            working_set=row.working_set,
            parent=row.parent,
            threads=row.threads,
            handles=row.handles,
            session=row.session,
            private=row.private_working_set,
            read=row.read,
            written=row.written,
        )

    def _spent(self, process: Process) -> int:
        """The CPU time of a process since the previous call."""
        before = self._used.get((process.pid, process.created))
        if before is not None:
            return process.cpu_time - before
        # It started since the last call, unless this is the first one.
        return process.cpu_time if self._used else 0

    def top(self, count: int = 8) -> list[dict]:
        """Programs by CPU since the previous call. Same-name processes are added up."""
        processes = self.scan()
        now = time.perf_counter()
        # all the CPU time that there was since the previous call, in units of 100 ns
        possible = (now - self._asked_at) * 1e7 * self._cpus
        programs: dict[str, list[tuple[int, Process]]] = {}
        for process in processes:
            programs.setdefault(process.name, []).append((self._spent(process), process))
        self._used = {(process.pid, process.created): process.cpu_time for process in processes}
        self._asked_at = now
        if possible <= 0:
            return []

        used = {name: sum(spent for spent, _ in mine) for name, mine in programs.items()}
        rows = []
        for name in sorted(used, key=used.get, reverse=True)[:count]:
            if used[name] <= 0:
                break
            _, busiest = max(programs[name], key=lambda pair: pair[0])
            rows.append(
                {
                    "name": name,
                    "cpu_percent": round(100 * used[name] / possible, 1),
                    "processes": len(programs[name]),
                    "busiest_pid": busiest.pid,
                    "ram_mb": sum(process.working_set for _, process in programs[name]) // MB,
                }
            )
        return rows


# --------------------------------------------------------------------------
# NVIDIA GPU
# --------------------------------------------------------------------------


class _NvUtilization(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _NvMemory(ctypes.Structure):
    _fields_ = [
        ("total", ctypes.c_ulonglong),
        ("free", ctypes.c_ulonglong),
        ("used", ctypes.c_ulonglong),
    ]


class Nvidia:
    """Readings of every NVIDIA card through NVML, the library behind nvidia-smi."""

    RETRY_S = 60
    # numbers from nvml.h
    _GPU_CHIP = 0
    _CLOCK_GRAPHICS = 0
    _CLOCK_MEMORY = 2
    _LIMIT_SHUTDOWN = 0
    _LIMIT_SLOWDOWN = 1

    def __init__(self) -> None:
        self._lib = None
        self._cards: list[tuple[ctypes.c_void_p, dict]] = []  # (device, what never changes)
        self.reason = "not initialised"
        self._retry_at = 0.0

    def _open(self) -> bool:
        if self._lib is not None:
            return True
        if time.monotonic() < self._retry_at:
            return False
        self._retry_at = time.monotonic() + self.RETRY_S
        try:
            lib = ctypes.CDLL(os.path.join(WINDOWS, "System32", "nvml.dll"))
        except OSError:
            self.reason = "nvml.dll was not found (no NVIDIA driver)"
            return False
        if code := lib.nvmlInit_v2():
            self.reason = f"NVML did not start (error {code})"
            return False
        self._lib = lib
        self._cards = self._find_cards()
        if not self._cards:
            self.reason = "NVML found no GPU"
            self.close()
            return False
        return True

    def _find_cards(self) -> list[tuple[ctypes.c_void_p, dict]]:
        found = []
        count = ctypes.c_uint()
        self._lib.nvmlDeviceGetCount_v2(ctypes.byref(count))
        for i in range(count.value):
            device = ctypes.c_void_p()
            if self._lib.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(device)):
                continue
            name = ctypes.create_string_buffer(96)
            self._lib.nvmlDeviceGetName(device, name, len(name))
            limit = "nvmlDeviceGetTemperatureThreshold"
            about = {
                "index": i,
                "name": name.value.decode("utf-8", "replace"),
                "power_limit": self._watts(device, "nvmlDeviceGetEnforcedPowerLimit"),
                "slowdown_temp": self._number(device, limit, self._LIMIT_SLOWDOWN),
                "shutdown_temp": self._number(device, limit, self._LIMIT_SHUTDOWN),
            }
            found.append((device, about))
        return found

    def _number(self, device: ctypes.c_void_p, function: str, *args: int) -> int | None:
        """What a function of NVML says. None: this card or this driver does not have it."""
        value = ctypes.c_uint()
        try:
            code = getattr(self._lib, function)(device, *args, ctypes.byref(value))
        except AttributeError:
            return None
        return None if code else value.value

    def _watts(self, device: ctypes.c_void_p, function: str) -> float | None:
        milliwatts = self._number(device, function)
        return None if milliwatts is None else round(milliwatts / 1000, 1)

    def _one(self, device: ctypes.c_void_p, about: dict) -> dict | None:
        temp = self._number(device, "nvmlDeviceGetTemperature", self._GPU_CHIP)
        if temp is None:
            return None
        busy, memory = _NvUtilization(), _NvMemory()
        has_load = self._lib.nvmlDeviceGetUtilizationRates(device, ctypes.byref(busy)) == 0
        has_memory = self._lib.nvmlDeviceGetMemoryInfo(device, ctypes.byref(memory)) == 0
        clock = "nvmlDeviceGetClockInfo"
        return {
            **about,
            "temp": float(temp),
            "load": float(busy.gpu) if has_load else None,
            "power": self._watts(device, "nvmlDeviceGetPowerUsage"),
            "clock": self._number(device, clock, self._CLOCK_GRAPHICS),
            "mem_clock": self._number(device, clock, self._CLOCK_MEMORY),
            "fan": self._number(device, "nvmlDeviceGetFanSpeed"),
            "mem_used_mb": memory.used // MB if has_memory else None,
            "mem_total_mb": memory.total // MB if has_memory else None,
        }

    def read(self) -> dict:
        """{"ok", "cards"}.

        A card that does not answer is left out; when none answers, the driver was restarted:
        reconnect later.
        """
        if not self._open():
            return _nothing(self.reason) | {"cards": []}
        answers = [self._one(device, about) for device, about in self._cards]
        cards = [card for card in answers if card]
        if not cards:
            self.close()
            self.reason = "the GPU stopped answering"
            return _nothing(self.reason) | {"cards": []}
        return {"ok": True, "cards": cards}

    def close(self) -> None:
        if self._lib is not None:
            self._lib.nvmlShutdown()
            self._lib = None
            self._cards = []


# --------------------------------------------------------------------------
# Disks
# --------------------------------------------------------------------------


class Disks:
    MAX = 16
    _QUERY = 0x002D1400  # IOCTL_STORAGE_QUERY_PROPERTY
    # what can be asked: numbers of STORAGE_PROPERTY_ID
    _ABOUT = 0
    _TEMP_OF_ADAPTER = 51
    _TEMP_OF_DEVICE = 52
    _BUS = {3: "ATA", 7: "USB", 8: "RAID", 11: "SATA", 17: "NVMe"}
    _SHARE_ALL = 3  # FILE_SHARE_READ | FILE_SHARE_WRITE
    _OPEN_EXISTING = 3
    _INVALID = ctypes.c_void_p(-1).value

    def read(self) -> list[dict]:
        found = []
        for n in range(self.MAX):
            # Access 0: metadata queries only. This handle cannot read or write the disk.
            handle = k32.CreateFileW(
                rf"\\.\PhysicalDrive{n}", 0, self._SHARE_ALL, None, self._OPEN_EXISTING, 0, None
            )
            if handle in (None, self._INVALID):
                continue
            try:
                found.append(self._one(handle, n))
            finally:
                k32.CloseHandle(handle)
        return found

    @classmethod
    def _query(cls, handle: int, what: int) -> tuple[bytes, int]:
        """(the answer, 0), or (nothing, the error of Windows)."""
        query = struct.pack("<III", what, 0, 0)
        out = ctypes.create_string_buffer(1024)
        got = wintypes.DWORD()
        ok = k32.DeviceIoControl(
            handle, cls._QUERY, query, len(query), out, len(out), ctypes.byref(got), None
        )
        return (out.raw[: got.value], 0) if ok else (b"", ctypes.get_last_error())

    def _one(self, handle: int, n: int) -> dict:
        disk = {
            "index": n,
            "name": f"Disk {n}",
            "bus": None,
            "temp": None,
            "warning": None,
            "critical": None,
            "reason": None,
        }
        about, _ = self._query(handle, self._ABOUT)
        disk |= self._name_and_bus(about)
        for what in (self._TEMP_OF_DEVICE, self._TEMP_OF_ADAPTER):
            answer, error = self._query(handle, what)
            if temps := self._temps(answer):
                return disk | temps
        why = "Windows does not report this disk's temperature without admin rights"
        return disk | {"reason": f"{why} (error {error})"}

    @classmethod
    def _name_and_bus(cls, about: bytes) -> dict:
        """From a STORAGE_DEVICE_DESCRIPTOR, which holds where in it each text begins."""
        if len(about) < 36:
            return {}

        def text(start: int) -> str:
            if not start:
                return ""  # the disk does not say
            return about[start:].split(b"\0")[0].decode("ascii", "replace").strip()

        vendor, product = struct.unpack_from("<II", about, 12)
        (bus,) = struct.unpack_from("<I", about, 28)
        name = f"{text(vendor)} {text(product)}".strip()
        return {"bus": cls._BUS.get(bus, f"bus {bus}"), **({"name": name} if name else {})}

    @staticmethod
    def _temps(answer: bytes) -> dict | None:
        """From a STORAGE_TEMPERATURE_DATA_DESCRIPTOR: a header, and a row for every sensor."""
        header, row = 24, 16  # bytes
        if len(answer) < header:
            return None

        def degrees(value: int) -> float | None:
            return float(value) if 0 < value < 125 else None

        critical, warning, count = struct.unpack_from("<hhH", answer, 8)
        for start in range(header, min(header + count * row, len(answer) - 3), row):
            _, temp = struct.unpack_from("<Hh", answer, start)
            if degrees(temp):
                return {
                    "temp": degrees(temp),
                    "warning": degrees(warning),
                    "critical": degrees(critical),
                }
        return None


def _show() -> None:
    sources = {
        "core_temp": CoreTemp().read,
        "windows": WindowsStats().read,
        "gpu": Nvidia().read,
        "disks": Disks().read,
        "top": Processes().top,
    }
    time.sleep(1)  # loads are measured between two looks
    said, took_ms = {}, {}
    for name, read in sources.items():
        start = time.perf_counter()
        said[name] = read()
        took_ms[name] = round((time.perf_counter() - start) * 1000, 2)
    print(json.dumps({"data": said, "read_ms": took_ms}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    _show()
