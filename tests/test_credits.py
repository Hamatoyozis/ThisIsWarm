"""Everybody whose work is used here is named, with the version that is really used."""
import hashlib
import re
import unittest
import zipfile

from helpers import ROOT

from tools import get_libraries, make_release

PAGE = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")
NOTICES = (ROOT / "licences" / "NOTICES.txt").read_text(encoding="utf-8")
SOURCE = ROOT / "vendor" / f"pawnio-modules-{make_release.MODULES}"


def row(name: str) -> str:
    """The line of a table that names this, or nothing."""
    return next(
        (x for x in PAGE.splitlines() if x.startswith("| ") and re.search(rf"[`\[]{name}[`\]]", x)),
        "",
    )


class CreditsTest(unittest.TestCase):
    def test_every_library_of_the_reader_is_named(self):
        build = (ROOT / "sensors" / "build.cmd").read_text(encoding="utf-8")
        libraries = re.search(r"for %%f in \((.*?)\)", build, re.S)[1].split()
        self.assertGreater(len(libraries), 4)
        for name in libraries:
            with self.subTest(name):
                self.assertTrue(row(re.escape(name)))
                if not name.startswith(("System.", "Microsoft.")):
                    self.assertIn(f"\n{name} ", NOTICES)

    def test_the_versions_are_the_ones_that_are_used(self):
        for name, version in (
            ("LibreHardwareMonitorLib", get_libraries.VERSION),
            ("PawnIO.Modules", make_release.MODULES),
            ("Python", make_release.PYTHON),
        ):
            with self.subTest(name):
                self.assertIn(f"| {version} |", row(re.escape(name)))
                self.assertIn(f"{name} {version}\n", NOTICES)
        self.assertIn(f"PawnIO.Modules-{make_release.MODULES}-source.zip", PAGE)
        self.assertIn(f"PawnIO.Modules-{make_release.MODULES}-source.zip", NOTICES)

    def test_every_part_of_the_workflows_is_named(self):
        for file in (ROOT / ".github" / "workflows").glob("*.yml"):
            for name in re.findall(r"uses: ([\w./-]+)@", file.read_text(encoding="utf-8")):
                with self.subTest(name):
                    self.assertIn(f"(https://github.com/{name})", PAGE)

    def test_every_licence_file_is_used(self):
        for file in (ROOT / "licences").iterdir():
            if file.name != "NOTICES.txt":
                self.assertIn(file.name, NOTICES)
        for file in re.findall(r"\]\(licences/([^)]+)\)", PAGE):
            self.assertTrue((ROOT / "licences" / file).is_file(), file)

    def test_the_scripts_for_blender_have_both_licences(self):
        """Blender asks for the GPL, and everything here is MIT."""
        scripts = list((ROOT / "model").glob("*.py"))
        self.assertGreater(len(scripts), 3)
        for file in scripts:
            first = file.read_text(encoding="utf-8").splitlines()[0]
            self.assertEqual(first, "# SPDX-License-Identifier: MIT OR GPL-3.0-or-later", file.name)
        text = (ROOT / "model" / "GPL-3.0.txt").read_text(encoding="utf-8")
        self.assertIn("GNU GENERAL PUBLIC LICENSE\n                       Version 3,", text)

    @unittest.skipUnless(SOURCE.is_dir(), "the source of PawnIO.Modules is not here")
    def test_the_source_beside_the_installer_is_the_right_one(self):
        file = next(SOURCE.glob("*.zip"))
        self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(), make_release.MODULES_SHA256)
        with zipfile.ZipFile(file) as z:
            names = {n.split("/", 1)[1] for n in z.namelist()}
        library = (ROOT / "sensors" / "bin" / "LibreHardwareMonitorLib.dll").read_bytes()
        modules = {m.decode() for m in re.findall(rb"Resources\.PawnIo\.(\w+)\.bin", library)}
        self.assertGreater(len(modules), 5)
        self.assertLessEqual({f"{m}.p" for m in modules} | {"COPYING"}, names)


if __name__ == "__main__":
    unittest.main()
