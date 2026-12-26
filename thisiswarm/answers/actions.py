"""The few things that change something. Each one is asked for by a person or by their agent."""
from __future__ import annotations

import os

from ..closing import CannotClose
from ..lang import LanguageError, N, t
from ..look import LookError
from ..store import now_ms
from ..system import WINDOWS
from .common import Base, RequestError, iso, number

#: the parts of Windows that open_window may open: id -> (what to start, title). A fixed list,
#: so nothing else can be started.
SCREENS = {
    "windows_security": ("windowsdefender:", N("Windows Security")),
    "windows_update": ("ms-settings:windowsupdate", "Windows Update"),
    "firewall": ("windowsdefender://network", N("Firewall and network")),
    "data_usage": ("ms-settings:datausage", N("Data usage")),
    "startup_apps": ("ms-settings:startupapps", N("Startup apps")),
    "storage": ("ms-settings:storagesense", N("Storage")),
    "power": ("ms-settings:powersleep", N("Power and sleep")),
    "task_manager": (rf"{WINDOWS}\System32\Taskmgr.exe", N("Task Manager")),
    "event_viewer": (rf"{WINDOWS}\System32\eventvwr.msc", N("Event Viewer")),
    "resource_monitor": (rf"{WINDOWS}\System32\resmon.exe", N("Resource Monitor")),
}
LONGEST_NAME = 120  # characters
LONGEST_NOTE = 500
DAY = 24 * 60  # minutes


def _note(args: dict) -> str | None:
    return str(args.get("note") or "").strip()[:LONGEST_NOTE] or None


class Actions(Base):
    def job_start(self, args: dict) -> dict:
        store = self._need_store("a job cannot be marked")
        name = str(args.get("name") or "").strip()
        # only digits would be taken for the id of a job
        if not name or len(name) > LONGEST_NAME or name.isdigit():
            raise RequestError(
                f"'name' is needed: up to {LONGEST_NAME} characters, and not only digits"
            )
        now = now_ms()
        job_id = store.open_job(name, _note(args), now)
        if job_id is None:
            raise RequestError(
                f"a job named {name!r} is already running. End it first, or use another name"
            )
        return {"id": job_id, "name": name, "started": iso(now), "running": True}

    def job_stop(self, args: dict) -> dict:
        store = self._need_store("a job cannot be marked")
        key = args.get("job")
        if key in (None, ""):
            raise RequestError("'job' is needed: the id or name of the running job")
        with self._reader() as r:
            job = r.job(key)
            if not job:
                raise RequestError(f"no job has the id or name {key!r}")
            if job["ended"] is not None:
                raise RequestError(
                    f"job {job['id']} ({job['name']}) already ended at {iso(job['ended'])}"
                )
            end = now_ms()
            summary = self._summary(r, job["id"], job["started"], end)
        if not store.end_job(job["id"], end, summary):
            raise RequestError(f"job {job['id']} ({job['name']}) was just ended by somebody else")
        return self.job_report({"job": job["id"]})

    def finding_mark(self, args: dict) -> dict:
        store = self._need_store("a finding cannot be marked")
        finding = int(number(args.get("id"), "id", 1, 2**53))
        note = _note(args)
        handled = args.get("handled", True)
        same = args.get("all_like_it", False)
        marked = self.watcher.findings.mark(finding, handled, note, same) if self.watcher else []
        if not marked:
            raise RequestError(f"no finding has the id {finding}. get_findings lists them")
        store.flush()
        return {"ids": marked, "state": "handled" if handled else "open", "note": note}

    def mute(self, args: dict) -> dict:
        store = self._need_store("there are no notifications to mute")
        minutes = number(args.get("minutes"), "minutes", 0, DAY)
        until = now_ms() + int(minutes * 60_000) if minutes else 0
        store.set_meta("mute_until", str(until))
        if until:
            note = "alerts and findings are still written to the log"
        elif self.cfg["notifications"]:
            note = "notifications are shown again"
        else:
            note = "they are not muted, but 'notifications' is false in config.json: none is shown"
        return {"notifications_muted_until": iso(until) if until else None, "note": note}

    def look_now(self, args: dict | None = None) -> dict:
        look = self.look.full()
        if not (args or {}).get("texts"):
            del look["texts"]
        return look

    def look_change(self, args: dict) -> dict:
        try:
            self.look.change(args.get("language"), args.get("theme"), args.get("model"))
        except (LookError, LanguageError) as e:
            raise RequestError(str(e)) from e
        return self.look_now(args)

    def theme_save(self, args: dict) -> dict:
        try:
            self.look.save(args.get("theme"))
        except LookError as e:
            raise RequestError(str(e)) from e
        return self.look_now(args)

    def open_window(self, args: dict) -> dict:
        self._need_store("no window is opened")
        window = args.get("window")
        if window not in SCREENS:
            raise RequestError(f"'window' must be one of: {', '.join(SCREENS)}")
        target, title = SCREENS[window]
        os.startfile(target)
        return {
            "opened": window,
            "title": t(title),
            "note": "only the window was opened; nothing was changed",
        }

    def close_program(self, args: dict) -> dict:
        self._need_store("nobody can be asked whether to close a program")
        program = args.get("program")
        if not isinstance(program, str) or not program.strip():
            raise RequestError("'program' is needed: the key or the name that get_programs gives")
        try:
            asked = self._software().close(program)
        except CannotClose as e:
            raise RequestError(str(e)) from e
        return {
            **asked,
            "note": "nothing was closed yet: a question is on the screen of this PC for a minute,"
            " and only a person can answer it. 'closing' in get_programs tells how it ended",
        }
