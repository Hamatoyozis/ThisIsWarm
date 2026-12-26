"""Close a program the way its own X does, and only after a person agreed on the screen of this PC.

The question is a window of ThisIsWarm.exe (app/Ask.cs), a process of its own that answers by its
exit code. It is the only way to approve a close, so that no page and no agent can approve one by
itself.

Nothing is ever ended by force. Each window gets the message that a click on its X sends, so a
program can still ask about unsaved work, or refuse. Parts of Windows, this monitor, and the app
that an agent works in are never closed from here.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import subprocess
import threading
import time
from ctypes import wintypes as w

from . import config
from .lang import N, pack, t
from .processes import process_path, windows
from .programs import Programs, stable
from .store import now_ms
from .system import is_of_windows

log = logging.getLogger("thisiswarm.closing")
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_u32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
_u32.IsWindowEnabled.argtypes = [w.HWND]
_WM_CLOSE = 0x0010
_ERROR_ACCESS_DENIED = 5

YES, NO, LATE = 10, 11, 12  # the exit codes of the question
SECONDS = 60  # how long the question waits
SHOWN_FOR = 600_000  # ms; how long the page tells how a request ended

BUSY = ("waiting", "closing")
STATES = {
    "waiting": N("Waiting for an answer in the window that opened on the PC's screen."),
    "closing": N("Approved. Waiting for the program to close."),
    "closed": N("It closed."),
    "background": N("Its windows closed, and the program still runs in the background."),
    "open": N(
        "The program got the request and is still open. It may be asking something on the screen,"
        " such as whether to save."
    ),
    "blocked": N(
        "Windows did not pass the request on, because the program runs as administrator. Its own X"
        " closes it."
    ),
    "refused": N("It was not approved, so the program stayed open."),
    "late": N("There was no answer, so the program stayed open."),
    "failed": N("The question could not be shown, so the program stayed open."),
}


class CannotClose(ValueError):
    """Why this program is not closed from here, for the person who asked."""


def why_not(key: str, program: dict) -> str | None:
    """None when the program can be asked to close."""
    if "\\" not in key or is_of_windows(key):
        return t("Part of Windows, so it is not closed from here")
    if any(process["pid"] == os.getpid() for process in program["processes"]):
        return t("This is the monitor itself")
    if program["name"].lower() == "claude.exe":
        return t("An AI agent may be working in it, so it is not closed from here")
    if not program["window"]:
        return t("Runs in the background, with no window that can be closed")
    return None


def windows_of(key: str) -> list[int]:
    return [window for window, pid in windows() if stable(process_path(pid) or "") == key]


def ask_to_close(window: int) -> str:
    """What became of the request: 'sent' or 'gone', or one that did not reach the program.

    'blocked': it has more rights than this one. 'busy': it asks something in a window of its own.
    """
    if not _u32.IsWindowEnabled(window):
        return "busy"
    if _u32.PostMessageW(window, _WM_CLOSE, 0, 0):
        return "sent"
    return "blocked" if ctypes.get_last_error() == _ERROR_ACCESS_DENIED else "gone"


class Closer:
    WATCH_S = 20  # how long a program has to close its windows
    REST_S = 6  # without a window for this long, it goes on in the background
    MOST, WITHIN_S = 5, 600  # so that nobody can fill the screen with questions

    def __init__(self, programs: Programs, findings=None) -> None:
        self.programs = programs
        self.findings = findings
        self.lock = threading.Lock()
        self.last: dict | None = None  # the last request; replaced whole, because others read it
        self.child: subprocess.Popen | None = None
        self.look = None  # look.Look, for the colours and the language of the question
        self._asked: list[float] = []  # when the last questions were

    def view(self) -> dict | None:
        """The last request, for ten minutes."""
        last = self.last
        if not last:
            return None
        is_busy = last["state"] in BUSY
        if not is_busy and now_ms() - last["ts"] > SHOWN_FOR:
            return None
        return {**last, "say": t(STATES[last["state"]]), "busy": is_busy}

    def request(self, key: str, name: str) -> dict:
        """Puts the question on the screen, and returns at once."""
        with self.lock:
            if self.last and self.last["state"] in BUSY:
                raise CannotClose(
                    t("The request before this one, for {0}, is still open", self.last["name"])
                )
            program = self.programs.live["programs"].get(key) if self.programs.live else None
            if not program:
                raise CannotClose(t("This program is not running now"))
            if reason := why_not(key, program):
                raise CannotClose(reason)
            count = len(windows_of(key))
            if not count:
                raise CannotClose(t("It has no window now that can be closed"))
            self._count_question()
            self.last = {
                "id": now_ms(),
                "key": key,
                "name": name,
                "windows": count,
                "ts": now_ms(),
                "state": "waiting",
            }
        threading.Thread(
            target=self._run, args=(key, name, count, program["path"]), name="closing", daemon=True
        ).start()
        return self.view()

    def _count_question(self) -> None:
        now = time.monotonic()
        self._asked = [asked for asked in self._asked if now - asked < self.WITHIN_S]
        if len(self._asked) >= self.MOST:
            raise CannotClose(
                t(
                    "There were already {0} requests in the last ten minutes. Try again in a little"
                    " while",
                    self.MOST,
                )
            )
        self._asked.append(now)

    def _state(self, state: str) -> None:
        self.last = {**self.last, "state": state, "ts": now_ms()}

    def _run(self, key: str, name: str, count: int, path: str) -> None:
        try:
            state = self.ask({"name": name, "windows": count, "path": path, "seconds": SECONDS})
            if state == "yes":
                self._state("closing")
                state = self._close(key)
                self._write_down(name, {"file": path, "windows": count, "result": state})
        except Exception:
            log.exception("closing a program failed")
            state = "failed" if self.last["state"] == "waiting" else "open"
        self._state(state)
        log.info("a request to close a program ended: %s", state)

    def _write_down(self, name: str, evidence: dict) -> None:
        if self.findings:
            self.findings.add(
                f"action:close:{self.last['id']}",
                "action",
                "info",
                pack("Closing {0} was approved", name),
                STATES[evidence["result"]],
                "ThisIsWarm",
                now_ms(),
                evidence=evidence,
                state="handled",
                notify=False,
            )

    def ask(self, about: dict) -> str:
        """Shows the question and waits: 'yes', 'refused', 'late', or 'failed'."""
        # the folder where the question finds the language and the colours of the page
        data = self.look.file.parent if self.look else config.DATA_DIR
        self.child = subprocess.Popen(
            [config.WIDGETS, "--ask", "--data", data],
            cwd=config.ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            self.child.communicate(json.dumps(about).encode(), timeout=SECONDS + 20)
        except subprocess.TimeoutExpired:
            self.child.kill()
        code = self.child.wait()
        self.child = None
        return {YES: "yes", NO: "refused", LATE: "late"}.get(code, "failed")

    def _close(self, key: str) -> str:
        answers = [ask_to_close(window) for window in windows_of(key)]
        sent = now_ms()
        if "sent" not in answers:
            if "blocked" in answers:
                return "blocked"
            if "busy" in answers:
                return "open"
        end = time.monotonic() + self.WATCH_S
        empty_since = None
        while time.monotonic() < end:
            time.sleep(0.5)
            if windows_of(key):
                empty_since = None
                continue
            live = self.programs.live
            if live["ts"] > sent and key not in live["programs"]:
                return "closed"
            empty_since = empty_since or time.monotonic()
            if time.monotonic() - empty_since > self.REST_S:
                return "background"
        return "open" if windows_of(key) else "background"

    def stop(self) -> None:
        child = self.child
        if child:
            child.terminate()  # the question on the screen has nobody to answer to any more
