"""What the tests of the two C# programs share: the compiler that comes with Windows, and named objects.

The programs that are built for a test have names of their own for what they share with other
programs, so they never meet the ones that run on this PC.
"""
import ctypes
import os
import re
import subprocess
import uuid
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

from helpers import ROOT

NET = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319"
CSC = NET / "csc.exe"
OURS = f"tiw-test-{uuid.uuid4().hex[:8]}"

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
k32.CreateEventW.restype = k32.CreateMutexW.restype = wintypes.HANDLE
k32.CloseHandle.argtypes = [wintypes.HANDLE]


class SecurityAttributes(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.DWORD),
        ("descriptor", ctypes.c_void_p),
        ("inherit", wintypes.BOOL),
    ]


def only_for_the_system() -> SecurityAttributes:
    """Rights that leave nothing for the account that runs the test."""
    descriptor = ctypes.c_void_p()
    ctypes.windll.advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        "D:(A;;GA;;;SY)", 1, ctypes.byref(descriptor), None
    )
    return SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)


@contextmanager
def held(handle: int | None):
    """A named object that is there as long as somebody holds it."""
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        k32.CloseHandle(handle)


def mutex(name: str, rights: SecurityAttributes | None = None):
    """The mutex with this name after the one of the test."""
    by = ctypes.byref(rights) if rights else None
    return held(k32.CreateMutexW(by, False, f"Local\\{OURS}-{name}"))


def of_its_own(code: str) -> str:
    """The source with names that no other program uses."""
    return code.replace("Local\\ThisIsWarm", f"Local\\{OURS}")


def build(out: Path, sources: list[Path], *options: str) -> Path:
    made = subprocess.run(
        [CSC, "/nologo", "/codepage:65001", "/platform:x64", *options, f"/out:{out}", *sources],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if made.returncode:
        raise AssertionError(made.stdout)
    return out


def build_widgets(out: Path, sources: list[Path], *options: str) -> Path:
    """As app/build.cmd does."""
    app = ROOT / "app"
    libraries = re.findall(r"/r:\S+", (app / "build.cmd").read_text(encoding="utf-8"))
    resources = [f"/resource:{app / name},{name}" for name in ("theme.xaml", "icon.ico")]
    manifest = f"/win32manifest:{app / 'app.manifest'}"
    return build(out, sources, f"/lib:{NET / 'WPF'}", manifest, *libraries, *resources, *options)
