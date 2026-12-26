"""The text of a release, from CHANGELOG.md.

It stops when the tag, the version of the program and the list of changes do not agree.

  py tools/release_notes.py v0.1.0                   prints it
  py tools/release_notes.py v0.1.0 --out notes.md    writes it into a file

On GitHub the tag is taken from GITHUB_REF_NAME, and the address of the project from
GITHUB_REPOSITORY.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from make_release import MODULES, ROOT, version

#: a line that ends with a backslash goes on in the next one: GitHub shows every new line as one
CHECK = """
## Which file

- `ThisIsWarm-{version}-setup.exe` installs everything. Windows asks for an administrator.
- `ThisIsWarm-{version}.zip` needs no installation. The sensor reader is only in the \
installer, so here there are no sensors of the motherboard or of AMD and Intel graphics, and the \
processor is read only while Core Temp is open.
- `PawnIO.Modules-{modules}-source.zip` is not needed to run anything. It is the source code of \
a part inside the installer, by other people, and their licence asks for it to be here.

The files of ThisIsWarm are not signed, so Windows may warn about them. GitHub built them from \
the source of this tag, and not somebody's PC. To check that a file is the same one:

```
certutil -hashfile ThisIsWarm-{version}-setup.exe SHA256
gh attestation verify ThisIsWarm-{version}-setup.exe -R {repository}
```

The first line gives the number that is in `SHA256SUMS.txt`. The second one needs the \
[GitHub CLI](https://cli.github.com/), and says where the file was built.
"""


def notes(changes: str, tag: str, number: str, repository: str) -> str:
    if tag != f"v{number}":
        raise SystemExit(f"stopped: the tag is {tag}, and the version of the program is {number}")
    found = re.search(
        rf"^## {re.escape(number)}(?P<date>[^\n]*)\n(?P<text>.*?)(?=^## |\Z)", changes, re.M | re.S
    )
    if not found or not found["text"].strip():
        raise SystemExit(f"stopped: CHANGELOG.md has nothing about {number}")
    if not re.fullmatch(r", \d{4}-\d\d-\d\d", found["date"].rstrip()):
        raise SystemExit(
            f"stopped: in CHANGELOG.md, the title has to be ## {number}, and the date of the"
            " release, such as 2030-01-31"
        )
    return (
        found["text"].strip()
        + "\n"
        + CHECK.format(version=number, repository=repository, modules=MODULES)
    )


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("tag", nargs="?", default=os.environ.get("GITHUB_REF_NAME", ""))
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    text = notes(
        (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"),
        a.tag,
        version(),
        os.environ.get("GITHUB_REPOSITORY", "OWNER/ThisIsWarm"),
    )
    if a.out:
        a.out.write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
