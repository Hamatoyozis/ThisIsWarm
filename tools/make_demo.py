"""Makes the demonstration: the whole page as a small web site, with an imaginary PC.

  py tools/make_demo.py                                      makes the folder site
  py tools/make_demo.py --serve                              and opens it on http://127.0.0.1:48650/
  py tools/make_demo.py --repo https://github.com/NAME/ThisIsWarm    with a link to the program

The names of the parts and sensors come from the PCs in tests/machines. Every number that moves is
invented by tools/demo/pc.js, and the page says so. The site needs no server program: GitHub Pages
can show it as it is.
"""
from __future__ import annotations

import argparse
import copy
import functools
import http.server
import json
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from thisiswarm import config, hardware, lang, look, report  # noqa: E402
from thisiswarm.collector import Collector  # noqa: E402
from thisiswarm.lang import N, t  # noqa: E402
from thisiswarm.mood import LINES  # noqa: E402
from thisiswarm.service import Service  # noqa: E402
from thisiswarm.store import Store, now_ms  # noqa: E402

#: the PCs that are shown, with invented limits of the CPU and of the graphics card: watts at rest,
#: watts at full load, and how hot it is then
PCS = {
    "ryzen-radeon-desktop": {"cpu": (31, 142, 88), "gpu": (18, 263, 74)},
    "intel-hybrid-laptop": {"cpu": (7, 84, 95), "gpu": (9, 95, 82)},
    "intel-nvidia-desktop": {"cpu": (24, 168, 100), "gpu": (22, 250, 71)},
}
SAY = {
    "title": N("This PC does not exist."),
    "about": N(
        "It lives in this browser tab. Its parts are real, its heat is invented, and nothing about"
        " you or your PC is read."
    ),
    "does": N("What it does now:"),
    "rest": N("Nothing"),
    "tabs": N("142 tabs"),
    "game": N("A game"),
    "render": N("A render"),
    "both": N("Both, what could go wrong"),
    "dust": N("Blow the dust out"),
    "dusty": N("Put the dust back"),
    "pc": N("Which PC"),
    "language": N("Language"),
    "get": N("Get the real one"),
    "try": N(
        "Worth a try: start a measurement, blow the dust out, wait half a minute, and stop the"
        " measurement. Heat moves faster here than in a real PC."
    ),
    "not_here": N("there is no real PC behind this demonstration"),
}


#: what the page gets on the way: (what is there, what comes in its place)
CHANGES = (
    ("<title>ThisIsWarm</title>", "<title>ThisIsWarm, a demonstration</title>"),
    (
        '<link rel="stylesheet" href="style.css" />',
        '<link rel="stylesheet" href="style.css" />\n'
        '    <link rel="stylesheet" href="demo/demo.css" />',
    ),
    (
        '<script type="module" src="js/main.js"></script>',
        '<script type="module" src="demo/demo.js"></script>\n'
        '    <script type="module" src="js/main.js"></script>',
    ),
)


def stop(why: str) -> None:
    raise SystemExit(f"stopped: {why}")


def write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def folder_in(tmp: Path, name: str, language: str) -> Path:
    """A folder of data in which only the language was chosen."""
    folder = tmp / f"{name}.{language}"
    folder.mkdir()
    write(folder / "look.json", {"language": language})
    return folder


def dashboard(machine: dict, folder: Path) -> dict:
    """What the program itself answers on this PC."""
    settings = copy.deepcopy(config.DEFAULTS) | {"notifications": False, "alerts": []}
    pc = machine["pc"]
    info = hardware.pc(
        pc["kind"], {"BaseBoardManufacturer": pc["maker"], "BaseBoardProduct": pc["board"]}
    )
    database = folder / "history.db"
    store = Store(database)
    try:
        service = Service(settings, database, None, store, info)
        service.collector = Collector(settings, store, mock.Mock(active={}))
        for _ in range(3):
            service.collector._sample(**report.replay(machine))
        store.flush()
        return service.dashboard({"minutes": 60, "full": True})
    finally:
        store.close()


def recorded(name: str, language: str, tmp: Path) -> dict:
    """One PC in one language: what the program answers, and what pc.js needs to move it."""
    file = ROOT / "tests" / "machines" / f"{name}.json"
    machine = json.loads(file.read_text(encoding="utf-8"))
    answer = dashboard(machine, folder_in(tmp, name, language))
    current, heat, now = answer["current"], answer["heat"], answer["heat_now"]
    current["pc"] |= {"recording": machine["title"], "also": ["who"]}
    current["mood"] = None
    of_the_cpu = [
        s["id"] for s in heat["sensors"] if s["group"] == "cpu" and now.get(s["id"]) is not None
    ]
    return {
        "title": machine["title"],
        "power": PCS[name],
        "say": {key: t(text) for key, text in SAY.items()},
        "mood": [[limit, feels, [t(line) for line in lines]] for limit, feels, lines in LINES],
        "top": max(of_the_cpu, key=now.get, default=None),
        "groups": heat["groups"],
        "sensors": heat["sensors"],
        "heat_now": now,
        "current": current,
    }


def looks(language: str, tmp: Path) -> dict:
    """The language, and every theme with its colours."""
    chosen = look.Look(config.DEFAULTS, folder_in(tmp, "look", language))
    full = chosen.full()
    return {"look": full, "themes": {x["id"]: chosen.read(x["id"]) for x in full["themes"]}}


def copy_page(out: Path) -> None:
    """The page itself, with the demonstration connected to it."""
    shutil.copytree(ROOT / "web", out)
    shutil.copytree(ROOT / "tools" / "demo", out / "demo")
    index = out / "index.html"
    page = index.read_text(encoding="utf-8")
    for old, new in CHANGES:
        if page.count(old) != 1:
            stop(f"web/index.html has changed: {old} is not there once")
        page = page.replace(old, new)
    index.write_text(page, encoding="utf-8", newline="\n")
    (out / ".nojekyll").touch()  # GitHub Pages takes every file as it is


def make(out: Path, repo: str | None) -> None:
    mark = out / "demo" / "index.json"  # says that this program made the folder
    if out.exists():
        if not mark.exists():
            stop(f"{out} is not a demonstration that this program made, so it stays as it is")
        shutil.rmtree(out)
    copy_page(out)
    write(mark, {})
    languages = [x["code"] for x in lang.languages()]
    before = lang.now
    try:
        with tempfile.TemporaryDirectory(prefix="thisiswarm-") as tmp:
            for language in languages:
                titles = []
                for name in PCS:
                    pc = recorded(name, language, Path(tmp))
                    titles.append([name, pc["title"]])
                    write(out / "demo" / f"{name}.{language}.json", pc)
                rest = {"pcs": titles, "repo": repo}
                write(out / "demo" / f"look.{language}.json", looks(language, Path(tmp)) | rest)
    finally:
        lang.now = before
    write(mark, {"languages": languages, "pcs": list(PCS), "made": now_ms()})


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 64  # a page asks for all of its files at once, and the default is 5


def serve(folder: Path, port: int) -> None:
    print(f"http://127.0.0.1:{port}/", flush=True)
    handler = functools.partial(Quiet, directory=str(folder))
    try:
        Server(("127.0.0.1", port), handler).serve_forever()
    except KeyboardInterrupt:
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description="Makes the demonstration web site.")
    ap.add_argument("--out", type=Path, default=ROOT / "site")
    ap.add_argument(
        "--repo",
        help="the address that the button 'Get the real one' opens; without it there is no button",
    )
    ap.add_argument("--serve", action="store_true", help="shows it on this PC until Ctrl+C")
    ap.add_argument("--port", type=int, default=48650)
    a = ap.parse_args()
    if a.repo and not a.repo.startswith("https://"):
        ap.error("--repo has to begin with https://")
    make(a.out.resolve(), a.repo)
    size = sum(file.stat().st_size for file in a.out.rglob("*") if file.is_file())
    print(f"{a.out}: {size / 1e6:.1f} MB")
    if a.serve:
        serve(a.out, a.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
