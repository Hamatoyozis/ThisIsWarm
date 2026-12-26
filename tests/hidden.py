"""Runs a program with windows on a desktop of its own.

A test never shows anything on the screen, and never takes the keyboard.
"""
from __future__ import annotations

import ctypes
import msvcrt
import os
import subprocess
import tempfile
import time
import uuid
from ctypes import wintypes as w

GENERIC_ALL = 0x10000000
STARTF_USESTDHANDLES = 0x100

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32 = ctypes.WinDLL("user32", use_last_error=True)
EACH_WINDOW = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
u32.CreateDesktopW.restype = w.HANDLE
u32.CreateDesktopW.argtypes = [w.LPCWSTR] * 2 + [ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.c_void_p]
u32.CloseDesktop.argtypes = [w.HANDLE]
u32.EnumDesktopWindows.argtypes = [w.HANDLE, EACH_WINDOW, w.LPARAM]
u32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u32.IsWindowVisible.argtypes = [w.HWND]
u32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]


class StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", w.DWORD),
        ("reserved", w.LPWSTR),
        ("desktop", w.LPWSTR),
        ("title", w.LPWSTR),
        ("place_and_size", w.DWORD * 4),
        ("console_size", w.DWORD * 2),
        ("fill", w.DWORD),
        ("flags", w.DWORD),
        ("show", w.WORD),
        ("reserved_bytes", w.WORD),
        ("reserved_pointer", ctypes.c_void_p),
        ("stdin", w.HANDLE),
        ("stdout", w.HANDLE),
        ("stderr", w.HANDLE),
    ]


class ProcessInfo(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


def inheritable(file) -> int:
    handle = msvcrt.get_osfhandle(file.fileno())
    os.set_handle_inheritable(handle, True)
    return handle


class Hidden:
    """with Hidden([exe, ...], b"what it reads") as p: p.window(), p.post(...), p.wait()"""

    def __init__(self, args: list, stdin: bytes = b"") -> None:
        self.args = [str(arg) for arg in args]
        self.stdin = stdin

    def __enter__(self) -> Hidden:
        name = "tiw-" + uuid.uuid4().hex[:12]
        self.desktop = u32.CreateDesktopW(name, None, None, 0, GENERIC_ALL, None)
        if not self.desktop:
            raise ctypes.WinError(ctypes.get_last_error())
        self.output = tempfile.TemporaryFile()
        try:
            self.p = self._start(name)
        except OSError:
            self._close()
            raise
        return self

    def _start(self, desktop: str) -> ProcessInfo:
        info = ProcessInfo()
        with tempfile.TemporaryFile() as given:
            given.write(self.stdin)
            given.seek(0)
            startup = StartupInfo(
                cb=ctypes.sizeof(StartupInfo),
                desktop=desktop,
                flags=STARTF_USESTDHANDLES,
                stdin=inheritable(given),
                stdout=inheritable(self.output),
                stderr=inheritable(self.output),
            )
            command = ctypes.create_unicode_buffer(subprocess.list2cmdline(self.args))
            nothing, inherit = None, True
            before = (nothing, command, nothing, nothing, inherit, 0, nothing, nothing)
            if not k32.CreateProcessW(*before, ctypes.byref(startup), ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
        return info

    def windows(self) -> list[int]:
        """Every window of the program that has no owner or parent, seen or not."""
        found = []

        def each(hwnd, _):
            found.append(hwnd)
            return True

        u32.EnumDesktopWindows(self.desktop, EACH_WINDOW(each), 0)
        return found

    def window(self, title: str, seconds: float = 20) -> int:
        """The visible window with this title, when it is there."""
        text = ctypes.create_unicode_buffer(200)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            for hwnd in self.windows():
                u32.GetWindowTextW(hwnd, text, len(text))
                if text.value == title and u32.IsWindowVisible(hwnd):
                    return hwnd
            time.sleep(0.05)
        raise TimeoutError(f"no window {title!r}")

    def post(self, hwnd: int, message: int, a: int = 0, b: int = 0) -> None:
        u32.PostMessageW(hwnd, message, a, b)

    def wait(self, seconds: float = 30) -> int:
        """Its exit code."""
        if k32.WaitForSingleObject(self.p.process, int(seconds * 1000)):
            raise TimeoutError("the program did not end")
        code = w.DWORD()
        k32.GetExitCodeProcess(self.p.process, ctypes.byref(code))
        return code.value

    def said(self) -> str:
        """What it wrote to the console, after it ended."""
        self.output.seek(0)
        return self.output.read().decode("utf-8", "replace")

    def __exit__(self, *_) -> None:
        k32.TerminateProcess(self.p.process, 1)  # nothing happens when it has already ended
        k32.CloseHandle(self.p.process)
        k32.CloseHandle(self.p.thread)
        self._close()

    def _close(self) -> None:
        self.output.close()
        u32.CloseDesktop(self.desktop)
