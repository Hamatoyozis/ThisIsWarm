"""The look of the source: what an editor that reads .editorconfig does by itself."""
import re
import subprocess
import unicodedata
import unittest
from pathlib import Path

from helpers import ROOT

CODE = {
    *(".py", ".js", ".mjs", ".css", ".html", ".cs", ".xaml", ".ps1", ".cmd", ".iss"),
    *(".toml", ".yml"),
}
TEXT = CODE | {".md", ".json", ".txt", ".manifest"}
NOT_OURS = ("licences", "vendor", "build", "dist", "site", "data")
WIDTH = 100
#: what may be longer: one text, one pattern or one address, which is easier to find in one piece
ONE_PIECE = re.compile(
    r"""
      \s* ( [\w.$\[\]]+ (:\ |\ =\ |=|\() )? ( tr\( | return\  )? r?f?["'`]  # "a text of the page"
    | [a-z]{2}\.\w+=                              # en.OpenNow=a text of the installer
    | .*https?://
    """,
    re.X,
)


def sources() -> list[Path]:
    """The files of the project, as git sees them, or all of them in a copy without git."""
    command = ["git", "ls-files", "--cached", "--others", "--exclude-standard"]
    try:
        names = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True).stdout
        found = [ROOT / name for name in names.splitlines()]
    except (OSError, subprocess.CalledProcessError):
        found = []
    return [
        path
        for path in found or ROOT.rglob("*")
        if path.is_file()
        and path.suffix in TEXT
        and path.relative_to(ROOT).parts[0] not in NOT_OURS
    ]


def too_wide(line: str) -> str | None:
    if len(line) > WIDTH and not ONE_PIECE.match(line):
        return f"{len(line)} characters"
    return None


def white_space(line: str) -> str | None:
    if "\t" in line:
        return "a tab"
    return "a space at the end" if line != line.rstrip() else None


class StyleTest(unittest.TestCase):
    def check(self, kinds: set[str], problem) -> None:
        """problem gets a line, and says what is wrong with it or None."""
        found = []
        for path in sources():
            if path.suffix not in kinds:
                continue
            lines = path.read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n")
            for number, line in enumerate(lines, 1):
                if wrong := problem(line):
                    found.append(f"{path.relative_to(ROOT).as_posix()}:{number}  {wrong}")
        self.assertFalse(found, "\n" + "\n".join(found))

    def test_lines_are_not_wider_than_100_characters(self):
        self.check(CODE, too_wide)

    def test_white_space(self):
        self.check(TEXT, white_space)

    def test_every_file_ends_with_one_new_line(self):
        for path in sources():
            with self.subTest(path.relative_to(ROOT).as_posix()):
                end = path.read_bytes()[-4:].replace(b"\r", b"")
                self.assertTrue(end.endswith(b"\n") and not end.endswith(b"\n\n"))

    def test_no_byte_order_marks(self):
        """They are only in the way."""
        marked = [path.name for path in sources() if path.read_bytes().startswith(b"\xef\xbb\xbf")]
        self.assertEqual(marked, [])

    def test_the_letters_are_latin(self):
        """A text in another language belongs in lang/, or in a name of a theme or a board."""
        for path in sources():
            folder = path.relative_to(ROOT).parts[0]
            if path.suffix not in TEXT or folder in ("lang", "themes", "boards"):
                continue
            letters = set(filter(str.isalpha, path.read_bytes().decode("utf-8")))
            others = {c for c in letters if not re.match("LATIN|MICRO|GREEK", unicodedata.name(c))}
            self.assertEqual(others, set(), path.name)


if __name__ == "__main__":
    unittest.main()
