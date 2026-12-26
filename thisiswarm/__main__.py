"""Command line. Everything printed is JSON, so that an agent can read it."""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import logging.handlers
import sqlite3
import subprocess
import sys
import time
import webbrowser
from typing import Callable

from . import config
from .client import call_tool, is_running, request
from .lang import t
from .look import Look
from .mcp import TOOLS, serve_stdio
from .sensors import HardwareReader
from .store import StoreError

log = logging.getLogger("thisiswarm")

#: the commands that are one call of a tool -> the tool, and the help
ASKS = {
    "status": ("get_status", "what is running and which sources answer"),
    "current": ("get_current", "readings right now"),
    "history": ("get_history", "min, average and max over a period"),
    "heat": (
        "get_heat",
        "every temperature sensor in order, and what changed at the same load",
    ),
    "peaks": ("get_peaks", "hottest moments and what was running"),
    "alerts": ("get_alerts", "alerts and thresholds"),
    "jobs": ("list_jobs", "marked jobs"),
    "findings": ("get_findings", "the log of what went wrong"),
    "windows-log": ("get_windows_log", "raw events of the Windows log"),
    "system": ("get_system", "protections, free space and data use"),
    "programs": (
        "get_programs",
        "who uses the most CPU, GPU and memory, and every program that runs",
    ),
    "startup": ("get_startup", "who may start together with Windows"),
    "sensors": ("get_sensors", "every sensor now, or the history of one"),
    "mark-finding": ("mark_finding", "mark a finding as handled"),
    "mute": ("mute_notifications", "no notifications for some minutes (0: on again)"),
    "job-start": ("start_job", "mark the start of a job"),
    "job-stop": ("stop_job", "mark the end of a job and report it"),
    "job": ("job_report", "report of a job"),
}
#: options that work in another way than the argument of the tool: (command, argument) -> help
OPTIONS = {
    ("history", "metrics"): "names with commas between them; warm status lists them",
    ("history", "points"): "points in the series (default 0: only the summary)",
    ("mark-finding", "handled"): "mark it as open again",
}


# --------------------------------------------------------------------------
# The monitor
# --------------------------------------------------------------------------


def serve() -> int:
    """Runs the monitor in this process. When it cannot start, the log and the console say why."""
    _open_log()
    try:
        from .monitor import Monitor  # here, so that a mistake in the code gets into the log too

        monitor = Monitor(config.load())
        monitor.start()
    except Exception as e:
        _say_why(e)
        return 1
    monitor.wait()
    monitor.stop()
    return 0


def _open_log() -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        config.LOG_FILE, maxBytes=500_000, backupCount=2, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO,
        handlers=[handler],
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def _say_why(e: Exception) -> None:
    """Why the monitor did not start, in one sentence."""
    is_known = isinstance(e, (config.ConfigError, StoreError, OSError, sqlite3.DatabaseError))
    reason = str(e) if is_known else f"{type(e).__name__}: {e}"
    if isinstance(e, sqlite3.DatabaseError):
        reason = f"the history in {config.DB_FILE} cannot be opened: {e}"
    log.error("could not start: %s", reason, exc_info=not is_known)
    if sys.stderr:  # pythonw has none
        print(
            json.dumps({"error": f"could not start: {reason}"}, ensure_ascii=False), file=sys.stderr
        )


def start(open_page: bool, admin: bool = False) -> dict:
    """Starts the monitor in the background, with no window."""
    try:
        port = config.load()["port"]
    except config.ConfigError as e:
        _open_log()
        log.error("could not start: %s", e)  # the widgets send people to the log
        raise
    was_running = is_running()
    if not was_running:
        _start_in_background()
    url = f"http://{config.HOST}:{port}/"
    if open_page:
        webbrowser.open(url)
    if admin:
        reader = start_reader()
    elif HardwareReader().is_there():
        reader = "running"
    else:
        reader = "not running. Start it with: warm start --admin (Windows asks for approval)"
    return {
        "running": True,
        "was_already_running": was_running,
        "url": url,
        "sensor_reader": reader,
    }


def _start_in_background() -> None:
    child = subprocess.Popen(
        [sys.executable.replace("python.exe", "pythonw.exe"), "-m", "thisiswarm", "serve"],
        cwd=config.ROOT,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    _becomes_true(lambda: is_running() or child.poll() is not None, tries=40, pause=0.25)
    if not is_running():
        raise RuntimeError(f"the monitor did not start; see {config.LOG_FILE}")


def stop() -> dict:
    was_running = is_running()
    if was_running:
        request("POST", "/api/shutdown")
        if not _becomes_true(lambda: not is_running(), tries=60, pause=0.25):
            raise RuntimeError("the monitor did not stop")
    return {"running": False, "was_running": was_running}


def _becomes_true(condition: Callable[[], bool], tries: int, pause: float) -> bool:
    for _ in range(tries):
        time.sleep(pause)
        if condition():
            return True
    return False


# --------------------------------------------------------------------------
# The sensor reader
# --------------------------------------------------------------------------


def start_reader() -> str:
    """Start the sensor reader as administrator.

    Windows asks the person at the screen; a refusal is fine.
    """
    reader = HardwareReader()
    if reader.is_there():
        return "already running"
    if not config.READER.is_file():
        return "not part of this copy: the installer brings it, and build.cmd builds it"
    code = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", str(config.READER), None, str(config.READER.parent), 0
    )
    if code <= 32:  # everything up to 32 is an error
        return (
            "not started: the administrator prompt was refused, so CPU readings come from Core Temp"
            " when it is open"
        )
    if _becomes_true(reader.is_there, tries=60, pause=0.5):
        return "started"
    where = f"; see {config.READER_LOG}" if config.INSTALLED else ""  # only there it keeps a log
    return f"approved, but it gave no readings within 30 seconds{where}"


# --------------------------------------------------------------------------
# The commands
# --------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="warm", description="Local hardware monitor. Output is JSON."
    )
    parser.add_argument("--window", action="store_true", help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="cmd", required=True)
    command = commands.add_parser("start", help="start in the background")
    command.add_argument("--open", action="store_true", help="also open the dashboard")
    command.add_argument(
        "--admin",
        action="store_true",
        help="also start the sensor reader; Windows asks for an administrator's approval",
    )
    commands.add_parser("stop", help="stop the monitor")
    commands.add_parser("serve", help="run in this window")
    commands.add_parser("mcp", help="MCP server over stdio")
    for name, (tool, about) in ASKS.items():
        command = commands.add_parser(name, help=about)
        _add_options(command, name, tool)
        if name == "history":
            command.set_defaults(points=0)  # the summary only
    command = commands.add_parser(
        "report",
        help="what this PC's sensors answer, without serial numbers or names, for adding support"
        " for it",
    )
    command.add_argument("--out", help="write it to this file")
    command.add_argument(
        "--own", action="store_true", help="also the temperatures from your files in the folder own"
    )
    commands.add_parser("test-notification", help="show a test notification")
    return parser


def _add_options(command: argparse.ArgumentParser, name: str, tool: str) -> None:
    """The arguments of a tool as options. What the tool cannot do without has no dashes."""
    definition, _ = TOOLS[tool]
    schema = definition["inputSchema"]
    kinds = {"string": str, "number": float, "integer": int, "array": _names}
    for key, form in schema["properties"].items():
        option = f"--{key.replace('_', '-')}"
        about = OPTIONS.get((name, key), form.get("description", ""))
        about = about.replace("%", "%%")  # argparse fills in values after a single one
        if key == "handled":  # it is, unless somebody says otherwise
            command.add_argument(
                "--reopen", dest=key, action="store_false", default=None, help=about
            )
        elif form["type"] == "boolean":
            command.add_argument(option, action="store_true", default=None, help=about)
        elif key in schema.get("required", ()):
            command.add_argument(key, type=kinds[form["type"]], help=about)
        elif key == "program":
            command.add_argument(key, nargs="?", help=about)
        else:
            command.add_argument(
                option, type=kinds[form["type"]], choices=form.get("enum"), help=about
            )


def _names(text: str) -> list[str]:
    """Names with commas between them."""
    return [name.strip() for name in text.split(",") if name.strip()]


def test_notification() -> dict:
    if not is_running():
        raise RuntimeError("the monitor is not running")
    _, answer = request("POST", "/api/test-notification", timeout=40)
    return answer


def report(out: str | None, own: bool) -> dict:
    from .report import text

    answer = call_tool("get_hardware_report", {"own": own})
    if not out:
        return answer
    with open(out, "w", encoding="utf-8", newline="\n") as file:
        file.write(text(answer))
    return {
        "written": out,
        "note": "look through it before sharing it: it lists models of parts and their readings",
    }


def message_box(text: str, error: bool = False) -> None:
    """The answer in a window, for a command that was started without a console."""
    topmost = 0x40000
    icon = 0x10 if error else 0x40
    ctypes.windll.user32.MessageBoxW(None, text, "ThisIsWarm", topmost | icon)


def run(cmd: str, args: dict, window: bool) -> int:
    """Runs a command and prints its answer. The result is the exit code."""
    if cmd == "serve":
        return serve()
    if cmd == "mcp":
        return serve_stdio()
    if cmd == "start":
        print(json.dumps(start(args["open"], args["admin"])))
        return 0
    if cmd == "stop":
        stopped = stop()
        print(json.dumps(stopped))
        if window and stopped["was_running"]:
            message_box(t("The monitor was stopped. The history is kept."))
        elif window:
            message_box(t("The monitor was already off."))
        return 0
    if cmd == "test-notification":
        answer = test_notification()
    elif cmd == "report":
        answer = report(args["out"], args["own"])
    else:
        tool, _ = ASKS[cmd]
        answer = call_tool(tool, {name: value for name, value in args.items() if value is not None})
    print(json.dumps(answer, ensure_ascii=False, indent=1))
    return 0 if answer.get("available", True) else 3


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream:
            stream.reconfigure(encoding="utf-8")
    try:
        Look(config.load(), config.DATA_DIR)  # chooses the language of the messages
    except Exception:
        pass  # they are in English then, and the command itself says what is wrong
    args = vars(_parser().parse_args())
    cmd = args.pop("cmd")
    window = args.pop("window")
    try:
        return run(cmd, args, window)
    except Exception as e:
        print(json.dumps({"error": str(e) or type(e).__name__}, ensure_ascii=False))
        if window:
            message_box(t("It did not work.") + f"\n\n{e}", error=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
