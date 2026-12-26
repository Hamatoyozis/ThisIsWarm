"""Makes a 3D model with Blender: one command instead of four.

The guide: docs/models.md.

  py tools/make_model.py model/desktop.py --blend my-pc
      a copy to change by hand in Blender: data/models/my-pc/my-pc.blend
  py tools/make_model.py data/models/my-pc/my-pc.blend
      a picture to look at, about half a minute: model/work/my-pc.png
  py tools/make_model.py data/models/my-pc/my-pc.blend --all
      everything the page and the widget need, a few minutes, into data/models/my-pc/

A model can also be a script, such as model/example.py, and then its file is given instead of the
.blend file. For the models that come with the program, --into-program writes to web/models/.
Blender is a free program, https://www.blender.org. It is looked for in Program Files; for another
place set the variable BLENDER to blender.exe.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
#: the lines of the scripts that are worth reading; Blender itself writes many more
TOLD = re.compile(r"SCALE |PARTS |SAVED |MADE |WARNING:")
#: how a script explains a mistake in words. A mistake of the script itself is on the lines after it
MISTAKE = "Traceback (most recent call last)"


def stop(why: str) -> SystemExit:
    return SystemExit(f"stopped: {why}")


def blender() -> Path:
    """The newest Blender on this PC, or the one that the variable BLENDER names."""
    if own := os.environ.get("BLENDER"):
        found = [Path(own)]
    else:
        folders = {os.environ.get(v) for v in ("ProgramFiles", "ProgramW6432", "LocalAppData")}
        found = [
            p
            for folder in folders - {None}
            for p in Path(folder).glob("Blender Foundation/Blender */blender.exe")
        ]
    found = [p for p in found if p.is_file()]
    if not found:
        raise stop(
            "Blender was not found. Install it from https://www.blender.org, or set the variable"
            " BLENDER to the full path of blender.exe"
        )
    return max(found, key=lambda p: [int(n) for n in re.findall(r"\d+", p.parent.name)])


def check(model: Path, copy: str | None, into_program: bool) -> None:
    if not model.is_file():
        raise stop(f"there is no file {model}")
    for name in (copy, model.stem if model.suffix == ".blend" else None):
        if name and not NAME.fullmatch(name):
            raise stop(f"the name '{name}' must have only a-z, 0-9 and -")
    if copy and not into_program:
        there = ROOT / "data" / "models" / copy / f"{copy}.blend"
        if there.exists():
            raise stop(f"{there} is there already, and it is not written over. Choose another name")


def run(exe: Path, script: Path, words: list[str]) -> str:
    """Runs a script inside Blender, and returns what it wrote."""
    done = subprocess.run(
        [str(exe), "--factory-startup", "-b", "-P", str(script), "--", *words],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    text = done.stdout + done.stderr
    # Blender ends with 0 also when the script failed, so the text is what tells
    if done.returncode or MISTAKE in text:
        explained = re.search(re.escape(MISTAKE) + ": (.+)", text)
        raise stop(explained[1] if explained else "\n".join(text.splitlines()[-25:]))
    return text


def main() -> int:
    ap = argparse.ArgumentParser(description="Makes a 3D model with Blender.")
    ap.add_argument(
        "model",
        type=Path,
        help="a file of Blender (.blend), or a model's script such as model/desktop.py",
    )
    ap.add_argument(
        "--all", action="store_true", help="bake the light and make the widget's pictures too"
    )
    ap.add_argument(
        "--blend",
        metavar="NAME",
        help="make a copy to change by hand in Blender: data/models/NAME/NAME.blend",
    )
    ap.add_argument(
        "--into-program", action="store_true", help="write to web/models/ and not to data/models/"
    )
    a = ap.parse_args()
    check(a.model, a.blend, a.into_program)
    exe = blender()
    print(f"Blender: {exe}", flush=True)

    modes = ["preview"]
    if a.all:
        modes = ["bake", "widget"]
    if a.blend:
        modes = ["blend"]
    script, words = a.model, [] if a.into_program else ["own"]
    if a.model.suffix == ".blend":
        script = ROOT / "model" / "from_blend.py"
        words.append(str(a.model.resolve()))
    if a.blend:
        words.append(a.blend)
    text = ""
    for mode in modes:
        print(f"{mode}...", flush=True)
        text = run(exe, script, [mode, *words])
        print("\n".join(line for line in text.splitlines() if TOLD.match(line)))
    if a.blend:
        return 0
    name = re.search(r"^MADE (\S+)", text, re.M)[1]
    if a.all:
        return subprocess.run([sys.executable, str(ROOT / "app" / "pictures.py"), name]).returncode
    print(f"The picture: {ROOT / 'model' / 'work' / f'{name}.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
