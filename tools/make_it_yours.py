"""Turns a copy of this project into a project of your own, with another name.

Run it once, in a fresh copy, before your first change.

  py tools/make_it_yours.py CoolRig
  py tools/make_it_yours.py CoolRig --port 48777
  py tools/make_it_yours.py CoolRig --look        only says what would change

It changes the name in every text file and in the names of files and folders, takes another port,
and gives the installer an identity of its own, so both programs can live on one PC. It does not
touch LICENSE and THIRD_PARTY.md: the MIT licence asks that its notice stays in every copy. The logo
on the page becomes the new name in letters. Pictures, icons and 3D models stay as they are.
"""
from __future__ import annotations

import argparse
import re
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD, OLD_PORT = "ThisIsWarm", 48640
#: the kinds of files with text; "" is a file without an ending, such as .gitignore
TEXT = {
    "",
    *".py .mjs .cs .iss .html .css .js .md .json .cmd .ps1 .xaml .manifest .yml .txt .svg".split(),
}
SKIP = {".git", "vendor", "build", "dist", "site", "data", "bin", "__pycache__", "licences", "work"}
KEEP = {"LICENSE", "THIRD_PARTY.md"}
NAME = re.compile(r"[A-Z][A-Za-z0-9]{2,30}")
LOGO = re.compile(r'<img id="logo"[^>]*>')


def files(root: Path):
    for p in sorted(root.iterdir()):
        if p.name in SKIP:
            continue
        if p.is_dir():
            yield from files(p)
        elif p.suffix in TEXT and p.name not in KEEP:
            yield p


def renamed(text: str, new: str, port: int) -> str:
    for old, other in ((OLD.upper(), new.upper()), (OLD.lower(), new.lower()), (OLD, new)):
        text = text.replace(old, other)
    return re.sub(rf"(?<!seed\()\b{OLD_PORT}\b", str(port), text)


def change(root: Path, new: str, port: int, look: bool = False) -> list[str]:
    """Do it, or only say it. Returns one line for every file that changes."""
    told = []
    for p in list(files(root)):
        try:
            text = p.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        out = renamed(text, new, port)
        if p.name == "index.html":
            out = LOGO.sub(new, out)
        if p.suffix == ".iss":
            identity = "AppId={{" + str(uuid.uuid4()).upper() + "}"
            out = re.sub(r"(?m)^AppId=\{\{[0-9A-F-]+\}", lambda _: identity, out)
        name = renamed(p.name, new, port)
        if out == text and name == p.name:
            continue
        told.append(str(p.relative_to(root)) + ("" if name == p.name else f"  ->  {name}"))
        if not look:
            p.write_bytes(out.encode("utf-8"))
            p.rename(p.with_name(name))
    package = root / OLD.lower()
    if package.is_dir():
        told.append(f"{package.name}/  ->  {new.lower()}/")
        if not look:
            package.rename(root / new.lower())
    return told


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("name", help="the new name: a capital letter first, then letters and digits")
    ap.add_argument(
        "--port", type=int, help="the port of the page; without it, one is made from the name"
    )
    ap.add_argument(
        "--look", action="store_true", help="change nothing, only say what would change"
    )
    a = ap.parse_args()
    if not NAME.fullmatch(a.name) or OLD.lower() in a.name.lower():
        ap.error(
            "the name needs 3 to 31 letters and digits, with a capital letter first, and may not"
            " contain the old one"
        )
    port = 48700 + sum(map(ord, a.name)) % 300 if a.port is None else a.port
    if not 1024 <= port <= 65535 or port == OLD_PORT:
        ap.error("the port must be from 1024 to 65535, and not the one of the original")
    if not (ROOT / OLD.lower()).is_dir():
        ap.error("this copy already has another name")
    if not a.look and any((ROOT / name).exists() for name in ("data", "config.json")):
        ap.error("this copy was already used: it has a history or settings. Use a fresh copy")
    told = change(ROOT, a.name, port, a.look)
    print("\n".join(told))
    print(
        f"\n{len(told)} files and folders {'would change' if a.look else 'changed'}. The name is"
        f" {a.name}, and the page is on http://127.0.0.1:{port}/"
    )
    if not a.look:
        print(
            "Next: build.cmd, then the tests, then your own README. docs/hack.md goes on from"
            " here."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
