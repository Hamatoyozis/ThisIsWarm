"""Ways to ask Windows about itself: its folder, its registry, and the script system.ps1.

The threads that do the slow checks share them.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import winreg
from collections.abc import Callable

from . import config

WINDOWS = os.environ.get("SystemRoot", r"C:\Windows")
POWERSHELL = os.path.join(WINDOWS, r"System32\WindowsPowerShell\v1.0\powershell.exe")
_LONGEST_S = 120  # how long a script may take; reading the data use of a month is the slowest
_scripts: set[subprocess.Popen] = set()  # those that run now


class Stopped(Exception):
    """The monitor closes, and did not wait for the answer of a script."""


def is_of_windows(path: str) -> bool:
    """Is this file, or program as programs.stable names it, inside the folder of Windows?"""
    return path.lower().startswith(WINDOWS.lower() + "\\")


def registry_value(path: str, name: str) -> object:
    """A value under HKEY_LOCAL_MACHINE, or None."""
    access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, access) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def powershell(what: str) -> dict:
    """What system.ps1 answers: 'security', 'usage' or 'startup'."""
    script = config.ROOT / "thisiswarm" / "system.ps1"
    options = ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
    running = subprocess.Popen(
        [POWERSHELL, *options, "-File", str(script), "-What", what],
        # not in the folder of the program: a check that outlives a monitor that was killed would
        # keep an uninstaller from deleting it
        cwd=os.path.dirname(POWERSHELL),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
    )
    with running:
        _scripts.add(running)
        try:
            answer, problem = running.communicate(timeout=_LONGEST_S)
            if running not in _scripts:
                raise Stopped
        except subprocess.TimeoutExpired:
            running.kill()
            raise
        finally:
            _scripts.discard(running)
    if running.returncode or not answer.strip():
        raise RuntimeError((problem or b"no output").decode("utf-8", "replace").strip()[-300:])
    return json.loads(answer.decode("utf-8-sig"))


def stop_scripts() -> None:
    """Ends the scripts that still run. They only read, so nothing is left half done."""
    while _scripts:
        _scripts.pop().kill()


def as_list(part: object) -> object:
    """PowerShell writes a list of one thing as the thing itself.

    An error stays an error, and what is missing stays missing.
    """
    is_error = isinstance(part, dict) and "error" in part
    return part if part is None or is_error or isinstance(part, list) else [part]


def attempt(name: str, job: Callable, errors: dict[str, str], log: logging.Logger) -> object:
    """Does one check of a thread that must go on when a check fails.

    The reason stays in errors until the check works again. It is logged once, not every minute.
    """
    try:
        result = job()
    except Stopped:
        return None
    except Exception as e:
        if errors.get(name) != str(e):
            log.exception("%s failed", name)
        errors[name] = str(e)
        return None
    errors.pop(name, None)
    return result


def clean(text: str) -> str:
    """A name as it can be kept: Windows allows half of a character in it, SQLite and JSON do not."""
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
