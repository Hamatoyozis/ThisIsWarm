"""Fetches the libraries that read the sensors into vendor/, from their own release page.

  py -3 tools/get_libraries.py                 downloads 6.6 MB, once
  py -3 tools/get_libraries.py --from FILE     uses a file that is already here

Nothing is unpacked before the file's SHA-256 matches the one below.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

VERSION = "0.9.6"
PROJECT = "https://github.com/LibreHardwareMonitor/LibreHardwareMonitor"
URL = f"{PROJECT}/releases/download/v{VERSION}/LibreHardwareMonitor.zip"
SHA256 = "086d9f1b5a99e643edc2cfaaac16051685b551e4c5ac0b32a57c58c0e529c001"
MAIN = "LibreHardwareMonitorLib.dll"
FOLDER = Path(__file__).resolve().parent.parent / "vendor" / f"lhm-{VERSION}"


def download() -> bytes:
    print("downloading", URL)
    with urllib.request.urlopen(URL, timeout=60) as r:
        return r.read(50_000_000)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--from", dest="file", type=Path, metavar="FILE")
    a = ap.parse_args()
    if (FOLDER / MAIN).exists() and not a.file:
        print("the libraries are already here:", FOLDER)
        return 0
    data = a.file.read_bytes() if a.file else download()
    found = hashlib.sha256(data).hexdigest()
    if found != SHA256:
        raise SystemExit(
            f"stopped: this is not the expected file\n  expected {SHA256}\n  found    {found}"
        )
    FOLDER.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".dll") and "/" not in n]
        # The main library goes last: when it is there, all the others are too.
        for name in sorted(names, key=lambda name: name == MAIN):
            (FOLDER / name).write_bytes(z.read(name))
    print(len(names), "libraries in", FOLDER)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
