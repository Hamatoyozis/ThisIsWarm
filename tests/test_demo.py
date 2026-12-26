"""The demonstration for a web site."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import OTHER, ROOT, two_languages

from thisiswarm import lang
from tools import make_demo


class DemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.site = Path(cls.tmp.name) / "site"
        folder = two_languages(Path(cls.tmp.name) / "lang")
        with mock.patch.multiple(lang, LANG_DIR=folder, _files={}):
            make_demo.make(cls.site, "https://example.org/x")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_it_can_stand_in_any_folder_of_a_site(self):
        for f in self.site.rglob("*"):
            if f.suffix in (".html", ".css", ".js"):
                text = f.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"""(?:src|href)=["']/|fetch\(['"`]/(?!api/)""", f.name)
        self.assertEqual(lang.now, "en")

    def test_another_folder_is_not_touched(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "mine.txt").write_text("x")
            with self.assertRaises(SystemExit):
                make_demo.make(Path(tmp), None)
            self.assertTrue((Path(tmp) / "mine.txt").exists())

    @unittest.skipUnless(
        shutil.which("node"), "Node.js is not installed; the demonstration itself does not need it"
    )
    def test_every_pc_in_every_language(self):
        script = str(ROOT / "tests" / "try_demo.mjs")
        runs = {
            (pc, language): subprocess.Popen(
                ["node", script, str(self.site), language, pc],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for pc in make_demo.PCS
            for language in ("en", OTHER)
        }
        for (pc, language), run in runs.items():
            with self.subTest(pc=pc, language=language):
                out, errors = run.communicate(timeout=60)
                self.assertEqual(run.returncode, 0, errors.decode("utf-8", "replace")[-800:])
                self.check(json.loads(out), language, at_full_load=make_demo.PCS[pc]["cpu"][2])

    def check(self, seen: dict, language: str, at_full_load: int) -> None:
        """What try_demo.mjs saw, after a minute of work on the imaginary PC."""
        self.assertEqual(seen["language"], language)
        self.assertEqual(seen["running"], 1)
        self.assertTrue(seen["columns"])
        self.assertEqual(seen["theme"], "contrast")
        self.assertEqual(seen["other"], OTHER)
        self.assertTrue(seen["refused"])

        self.assertGreater(seen["measured"], 5)
        self.assertGreater(seen["rows"], 200)
        self.assertGreater(min(seen["long"]), 200)

        self.assertGreater(seen["top"], at_full_load - 14)
        self.assertIn(seen["mood"]["feels"], ("busy", "hot", "fire"))
        now = [value for value in seen["now"].values() if value is not None]
        highest = [sensor["max"] for sensor in seen["stats"].values()]
        for value in now + highest + seen["peaks"]:
            self.assertGreater(value, 20)
            self.assertLess(value, 105)


if __name__ == "__main__":
    unittest.main()
