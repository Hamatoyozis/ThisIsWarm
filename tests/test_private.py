"""Nothing about one person or one PC may get into the repository.

Looks at every file that Git would publish.
"""
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from helpers import ROOT

#: the last one is for files without an ending, such as LICENSE
TEXT = set(
    ".py .mjs .js .cs .iss .html .css .md .toml .json .cmd .ps1 .xaml .manifest .yml .yaml"
    " .txt .svg".split()
) | {""}
PICTURES = {".png", ".jpg", ".gif", ".ico", ".bmp", ".bin"}
FORBIDDEN = {
    "a user's folder": r"[A-Za-z]:[\\/]+Users[\\/]+(?!me\b|Public\b|<)[\w.-]+",
    "a mail address": r"[\w.+-]+@(?!example\.)[\w-]+\.[a-z]{2,}\b",
    "a key": (
        r"\b(?:sk-[\w-]{16,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}"
        r"|AIza[\w-]{30,}|xox[abpr]-[\w-]{10,})"
    ),
    "a private key": r"BEGIN [A-Z ]*PRIVATE KEY",
    "an address in a home network": (
        r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"
    ),
    "a network card's address": r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b",
}


def published() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout
    return [ROOT / n for n in out.decode("utf-8").split("\0") if n and (ROOT / n).is_file()]


def names_of_this_pc() -> dict[str, str]:
    """The person and the PC that run this test. Short or common names would match ordinary words."""
    common = {"user", "admin", "administrator", "runner", "runneradmin"}
    names = {what: os.environ.get(what, "") for what in ("USERNAME", "COMPUTERNAME")}
    return {what: n for what, n in names.items() if len(n) > 3 and n.lower() not in common}


def problems(text: str, allowed: tuple[str, ...] = ()) -> list[str]:
    found = [
        f"{what}: {match[0]}"
        for what, rule in FORBIDDEN.items()
        if what not in allowed
        for match in re.finditer(rule, text)
    ]
    for what, name in names_of_this_pc().items():
        if re.search(rf"\b{re.escape(name)}\b", text, re.I):
            found.append(f"{what} of this PC")
    return found


@unittest.skipUnless(shutil.which("git") and (ROOT / ".git").exists(), "not a Git repository")
class PrivateTest(unittest.TestCase):
    def test_only_known_kinds_of_files(self):
        """Only kinds of files that belong here.

        A database, a log or a built program does not, and a Blender file hides paths inside.
        """
        names = [p.relative_to(ROOT).as_posix() for p in published()]
        self.assertGreater(len(names), 40)
        for name in names:
            with self.subTest(name):
                self.assertIn(Path(name).suffix.lower(), TEXT | PICTURES)
                self.assertFalse(name.startswith(("data/", "vendor/")))

    def test_nothing_private_inside(self):
        for p in published():
            name = p.relative_to(ROOT).as_posix()
            with self.subTest(name):
                encoding = "utf-8" if p.suffix.lower() in TEXT else "latin-1"
                # the notices of other people stay as they wrote them, with their addresses
                allowed = ("a mail address",) if name.startswith("licences/") else ()
                self.assertEqual(problems(p.read_text(encoding=encoding), allowed), [])


class RulesTest(unittest.TestCase):
    def test_the_rules_catch(self):
        at, dot = "@", "."
        for bad in (
            "C:" + r"\Users" + r"\alex\x.txt",
            "C:/" + "Users/alex",
            "alex" + at + "mail" + dot + "com",
            "gh" + "p_" + "a" * 36,
            "192" + ".168.1.20",
            "00-1A" + "-2B-3C-4D-5E",
        ):
            self.assertTrue(problems(bad), bad)
        good = (
            r"C:\Users\me\x.txt C:\Program Files\Maker\1.2.3\app.exe me@example.com 127.0.0.1 0.9.6"
        )
        self.assertEqual(problems(good), [])


if __name__ == "__main__":
    unittest.main()
