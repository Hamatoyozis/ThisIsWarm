"""Makes the files of a release, in dist/: an installer, a ZIP, the source code that has to be beside
the installer, and their SHA-256.

  py tools/make_release.py                      everything
  py tools/make_release.py --zip-only           without the installer, so Inno Setup is not needed
  py tools/make_release.py --python FILE        Python's package is here already (else 12.7 MB)
  py tools/make_release.py --modules FILE       and so is the source of PawnIO.Modules (else 1 MB)

It needs what build.cmd needs, and for the installer Inno Setup 6.7 or 7:
https://jrsoftware.org/isdl.php. ISCC.exe is looked for in Program Files, in vendor/, and in the
variable ISCC. Whatever is downloaded is checked against the fingerprints below before it is used.

A release says nothing about where it was made: every file has the date of the day, at midnight UTC
(or the time in SOURCE_DATE_EPOCH), and the work stops when a file holds the path of this folder, or
the name of the person or of the PC.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import shutil
import subprocess
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD, DIST = ROOT / "build", ROOT / "dist"
PYTHON = "3.14.11"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
# from the page of the release on python.org
PYTHON_SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
#: The library of the sensor reader holds these modules, and their licence, the LGPL, asks to offer
#: the source of exactly this version in the same place. Another version of the library may hold
#: another one: compare the .bin files in it with the releases of PawnIO.Modules
MODULES = "0.2.2"
MODULES_URL = f"https://github.com/namazso/PawnIO.Modules/archive/refs/tags/{MODULES}.zip"
MODULES_SHA256 = "26ec69b610968a32cdc90139ef75fac22f50188d920c0faa3f454210258ed781"
#: what goes into a built copy. The source has more: tests, the tools of whoever works on the
#: program, and the Blender scripts
FILES = (
    "ThisIsWarm.exe",
    "thisiswarm/*.py",
    "thisiswarm/answers/*.py",
    "thisiswarm/*.ps1",
    "web/index.html",
    "web/js/*.js",
    "web/style.css",
    "web/*.svg",
    "web/models/*/*",
    "lang/*.json",
    "themes/*.json",
    "boards/*.json",
    "config.example.json",
    "mcp_stdio.py",
    "warm.cmd",
    "LICENSE",
    "THIRD_PARTY.md",
    "licences/*.txt",
)
READER = ("sensors/bin/*",)  # only in the installer
DAY = int(os.environ.get("SOURCE_DATE_EPOCH") or time.time() // 86400 * 86400)
#: names of people and PCs that are ordinary words, or belong to no one
COMMON = {"user", "admin", "administrator", "runner", "runneradmin", "public"}
INSTALLED = (
    "The installer wrote this file. It tells the program to keep its data in"
    " %LOCALAPPDATA%\\ThisIsWarm.\r\n"
)


def version() -> str:
    text = (ROOT / "thisiswarm" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__ = "([\d.]+)"', text)[1]


def stop(why: str) -> SystemExit:
    return SystemExit(f"stopped: {why}")


# -- nothing about where it was made ----------------------------------------


def names() -> dict[str, str]:
    """What must not be in a release. Short or common names would match ordinary words."""
    found = {
        "the folder of the source": str(ROOT),
        "the folder of the person": os.path.expanduser("~"),
        "USERNAME": os.environ.get("USERNAME", ""),
        "COMPUTERNAME": os.environ.get("COMPUTERNAME", ""),
    }
    return {
        what: word for what, word in found.items() if len(word) > 3 and word.lower() not in COMMON
    }


def _is_inside(data: bytes, part: bytes, step: int, whole_word: bool) -> bool:
    """step: how many bytes a letter has."""
    at = data.find(part)
    while at >= 0:
        before = data[at - step : at - step + 1] if at >= step else b""
        after = data[at + len(part) : at + len(part) + 1]
        if not whole_word or not (before.isalnum() or after.isalnum()):
            return True
        at = data.find(part, at + 1)
    return False


def traces(data: bytes, words: dict[str, str]) -> list[str]:
    """Which of these words are in a file, as plain text or in the two-byte letters of Windows.

    A name inside a longer word does not count. A path always does: in a compiled file, the byte
    before it is its length, and may look like a letter.
    """
    data = data.lower()
    found = []
    for what, word in words.items():
        is_path = "\\" in word or "/" in word
        spellings = {word.lower(), word.lower().replace("\\", "/")}
        if any(
            _is_inside(data, text.encode(code), step, whole_word=not is_path)
            for text in spellings
            for code, step in (("utf-8", 1), ("utf-16-le", 2))
        ):
            found.append(what)
    return found


# -- the finished program ----------------------------------------------------


def fetched(what: str, url: str, expected: str, file: Path | None) -> bytes:
    """A file of somebody else, from this PC or from its address, and only if it is the right one."""
    if file:
        data = file.read_bytes()
    else:
        print("downloading", url)
        with urllib.request.urlopen(url, timeout=120) as r:
            data = r.read(50_000_000)
    found = hashlib.sha256(data).hexdigest()
    if found != expected:
        raise stop(
            f"this is not the expected package of {what}\n  expected {expected}\n"
            f"  found    {found}"
        )
    return data


def python(file: Path | None) -> bytes:
    """The official package of Python, from a file or from python.org."""
    return fetched(f"Python {PYTHON}", PYTHON_URL, PYTHON_SHA256, file)


def modules(file: Path | None) -> bytes:
    """The source code of PawnIO.Modules, from a file or from its project on GitHub."""
    return fetched(f"PawnIO.Modules {MODULES}", MODULES_URL, MODULES_SHA256, file)


def copy(patterns: tuple[str, ...], folder: Path) -> None:
    for pattern in patterns:
        found = [p for p in ROOT.glob(pattern) if p.is_file()]
        if not found:
            raise stop(f"there is nothing at {pattern}. Run build.cmd first")
        for p in found:
            to = folder / p.relative_to(ROOT)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, to)


def add_python(package: bytes, folder: Path) -> None:
    """A Python that belongs only to this program, and a check that the program starts with it."""
    own = folder / "python"
    with zipfile.ZipFile(io.BytesIO(package)) as z:
        z.extractall(own)
    # This file is Python's whole search path: its own library, and the program one folder up.
    # Nothing from the PC gets in.
    search_path = next(own.glob("python*._pth"))
    library = next(own.glob("python3*.zip"))
    search_path.write_text(f"{library.name}\n.\n..\n", encoding="ascii")
    exe = str(own / "python.exe")
    # Python cannot keep its compiled files in Program Files, so they come along and every start is
    # quicker. -s: without the path of this folder.
    compiled = ("-q", "-s", str(folder), "--invalidation-mode", "unchecked-hash")
    subprocess.run([exe, "-m", "compileall", *compiled, str(folder / "thisiswarm")], check=True)
    program = (
        "import thisiswarm.service, thisiswarm.api, thisiswarm.mcp, sqlite3, ctypes;"
        " print(thisiswarm.__version__)"
    )
    done = subprocess.run([exe, "-c", program], capture_output=True, text=True, cwd=BUILD)
    if done.stdout.strip() != version():
        raise stop(f"the program does not start with its own Python\n{done.stderr}")


def stage(folder: Path, package: bytes, patterns: tuple[str, ...]) -> list[Path]:
    """The finished program in one folder, and its files."""
    copy(patterns, folder)
    add_python(package, folder)
    files, words = sorted(p for p in folder.rglob("*") if p.is_file()), names()
    for p in files:
        if found := traces(p.read_bytes(), words):
            raise stop(
                f"{p.relative_to(folder)} holds {', '.join(found)}, and would tell everybody"
                " where it was made"
            )
        os.utime(p, (DAY, DAY))
    return files


# -- the ZIP and the installer ------------------------------------------------


def zipped(folder: Path, files: list[Path], to: Path) -> None:
    text = (ROOT / "installer" / "READ-ME.txt").read_text(encoding="utf-8")
    text = text.replace("{version}", version()).replace("\n", "\r\n")
    inside = {"READ-ME.txt": text.encode("utf-8")}
    inside |= {p.relative_to(folder).as_posix(): p.read_bytes() for p in files}
    with zipfile.ZipFile(to, "w") as z:
        for name, data in inside.items():
            entry = zipfile.ZipInfo(f"ThisIsWarm/{name}", time.gmtime(DAY)[:6])
            z.writestr(entry, data, zipfile.ZIP_DEFLATED, compresslevel=9)


def iscc() -> Path | None:
    """The compiler of Inno Setup."""
    places = [Path(os.environ["ISCC"])] if os.environ.get("ISCC") else []
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
        if folder := os.environ.get(variable):
            for name in ("Inno Setup 7", "Inno Setup 6"):
                places += [
                    Path(folder, name, "ISCC.exe"),
                    Path(folder, "Programs", name, "ISCC.exe"),
                ]
    places += sorted((ROOT / "vendor").glob("inno*/ISCC.exe"), reverse=True)
    return next((p for p in places if p.is_file()), None)


def installer(folder: Path, compiler: Path) -> None:
    extra = BUILD / "extra"
    extra.mkdir()
    (extra / "installed").write_text(INSTALLED, encoding="ascii", newline="")
    os.utime(extra / "installed", (DAY, DAY))
    values = {
        "Version": version(),
        "Stage": folder,
        "Extra": extra,
        "Out": DIST,
        "Icon": ROOT / "app" / "icon.ico",
    }
    done = subprocess.run(
        [
            str(compiler),
            "/Q",
            *(f"/D{name}={value}" for name, value in values.items()),
            str(ROOT / "installer" / "ThisIsWarm.iss"),
        ],
        capture_output=True,
        text=True,
        errors="replace",
    )
    print((done.stdout + done.stderr).strip())
    if done.returncode:
        raise stop("the installer was not made")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--python", type=Path, metavar="FILE", help=f"python-{PYTHON}-embed-amd64.zip")
    ap.add_argument(
        "--modules", type=Path, metavar="FILE", help=f"the source of PawnIO.Modules {MODULES}"
    )
    ap.add_argument("--zip-only", action="store_true", help="make no installer")
    a = ap.parse_args()
    compiler = iscc()
    if not a.zip_only and not compiler:
        raise stop(
            "ISCC.exe of Inno Setup was not found. Install it from"
            " https://jrsoftware.org/isdl.php, or use --zip-only"
        )
    package = python(a.python)
    source = b"" if a.zip_only else modules(a.modules)
    for folder in (BUILD, DIST):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir()
    if subprocess.run(["cmd", "/c", str(ROOT / "build.cmd")], cwd=ROOT).returncode:
        return 1
    light = BUILD / "zip" / "ThisIsWarm"
    zipped(light, stage(light, package, FILES), DIST / f"ThisIsWarm-{version()}.zip")
    if not a.zip_only:
        full = BUILD / "setup" / "ThisIsWarm"
        stage(full, package, FILES + READER)
        installer(full, compiler)
        (DIST / f"PawnIO.Modules-{MODULES}-source.zip").write_bytes(source)
    results = sorted(p for p in DIST.iterdir() if p.is_file())
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in results]
    (DIST / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    for p, line in zip(results, lines):
        print(f"{p.stat().st_size / 1e6:6.1f} MB  {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
