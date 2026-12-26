"""Shows the page and the widgets with the readings of another PC, from a hardware report.

  py tools/show_machine.py                        the reports that come with the program
  py tools/show_machine.py laptop                 the first report with this word in its name
  py tools/show_machine.py my-report.json --port 48650
  py tools/show_machine.py laptop --wave          the readings go up and down, to see the colours

For whoever changes the page, a colour theme, a 3D model or a board file, and has no such PC. It
works with a new empty history in a temporary folder, reads nothing from this PC, and the page says
that it is a demonstration. Ctrl+C ends it.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from thisiswarm import config, hardware, report  # noqa: E402
from thisiswarm.api import Server  # noqa: E402
from thisiswarm.collector import Collector  # noqa: E402
from thisiswarm.service import Service  # noqa: E402
from thisiswarm.store import Store, now_ms  # noqa: E402

MACHINES = ROOT / "tests" / "machines"
#: how far every kind of part moves with --wave, in degrees up and down
AMPLITUDE = {"Cpu": 16, "GpuNvidia": 11, "GpuAmd": 11, "GpuIntel": 11, "SuperIO": 5, "Storage": 4}
LOAD_AMPLITUDE = 35  # percent
HISTORY_STEP_MS = 10_000  # between two samples of the history that is made first


def moved(value: float | None, by: float = 0, times: float = 1, digits: int | None = None):
    """The same reading, higher or lower. A missing one stays missing."""
    return None if value is None else round((value + by) * times, digits)


def moved_load(value: float | None, by: float) -> int | None:
    return None if value is None else max(0, min(100, round(value + by)))


def waved(data: dict, minutes: float) -> dict:
    """The same readings, moved by an invented wave."""
    data = copy.deepcopy(data)
    wave = 0.7 * math.sin(minutes / 3.1) + 0.3 * math.sin(minutes / 1.3)  # from -1 to 1
    for part in data["reader"].get("hardware") or []:
        degrees = AMPLITUDE.get(part["type"], 0) * wave
        for n, sensor in enumerate(part["sensors"]):
            _, _, kind, value = sensor
            if kind == "Temperature":
                ripple = 1.5 * math.sin(minutes * 7 + n)  # so that no two sensors move alike
                sensor[3] = moved(value, by=degrees + ripple, digits=1)
            elif kind == "Load":
                sensor[3] = moved_load(value, LOAD_AMPLITUDE * wave)
            elif kind in ("Power", "Clock", "Fan"):
                sensor[3] = moved(value, times=1 + 0.3 * wave, digits=1)
    for card in data["nvidia"].get("cards") or []:
        card["temp"] = moved(card.get("temp"), by=AMPLITUDE["GpuNvidia"] * wave)
        card["load"] = moved_load(card.get("load"), LOAD_AMPLITUDE * wave)
        card["power"] = moved(card.get("power"), times=1 + 0.6 * wave, digits=1)
    for disk in data["disks"]:
        disk["temp"] = moved(disk.get("temp"), by=AMPLITUDE["Storage"] * wave)
    windows = data["windows"]
    windows["load"] = moved_load(windows.get("load"), LOAD_AMPLITUDE * wave)
    windows["cores"] = [
        moved_load(load, LOAD_AMPLITUDE * wave) for load in windows.get("cores") or []
    ]
    return data


def find(word: str) -> Path | None:
    """A file, or the first report with this word in its name."""
    if Path(word).is_file():
        return Path(word)
    found = (path for path in sorted(MACHINES.glob("*.json")) if word.lower() in path.stem)
    return next(found, None)


def list_reports() -> None:
    for path in sorted(MACHINES.glob("*.json")):
        print(f"{path.stem:28} {json.loads(path.read_text(encoding='utf-8'))['title']}")


def show(path: Path, folder: Path, args: argparse.Namespace) -> None:
    """Runs the server until Ctrl+C, or until the page or a widget stops it."""
    data = json.loads(path.read_text(encoding="utf-8"))
    pc = data["pc"]
    bios = {"BaseBoardManufacturer": pc["maker"], "BaseBoardProduct": pc["board"]}
    title = data.get("title", path.stem)
    if args.wave:
        title += " (the changes over time are invented)"

    folder.mkdir(parents=True, exist_ok=True)
    cfg = copy.deepcopy(config.DEFAULTS) | {"notifications": False, "alerts": []}
    store = Store(folder / "history.db")
    about = hardware.pc(pc["kind"], bios) | {"recording": title}
    service = Service(cfg, folder / "history.db", None, store, about)
    collector = service.collector = Collector(cfg, store, mock.Mock(active={}))
    done = threading.Event()
    server = Server(args.port, service, done.set)

    def sample(ts: int) -> None:
        said = waved(data, ts / 60_000) if args.wave else data
        with mock.patch("thisiswarm.collector.now_ms", return_value=ts):
            collector._sample(**report.replay(said))

    now = now_ms()
    for ts in range(now - args.minutes * 60_000, now, HISTORY_STEP_MS):
        sample(ts)
    store.flush()
    sample(now_ms())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"{title}\n{server.service_url()}", flush=True)
    try:
        while not done.wait(1 - time.time() % 1):
            sample(now_ms())
    except KeyboardInterrupt:
        pass
    server.shutdown()
    server.server_close()
    store.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Shows the page with the readings of another PC.")
    parser.add_argument(
        "report", nargs="?", help="a file, or a part of the name of a report in tests/machines"
    )
    parser.add_argument("--port", type=int, default=48641)
    parser.add_argument("--wave", action="store_true", help="an invented wave over the readings")
    parser.add_argument("--minutes", type=int, default=90, help="how much history to make first")
    parser.add_argument(
        "--data",
        type=Path,
        help=(
            "a folder for the history and for the choice of language and colours; without it, a"
            " temporary one"
        ),
    )
    args = parser.parse_args()
    if not args.report:
        list_reports()
        return 0
    path = find(args.report)
    if not path:
        print(f"there is no report '{args.report}'", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(prefix="thisiswarm-") as temporary:
        show(path, args.data or Path(temporary), args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
