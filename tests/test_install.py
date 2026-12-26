"""What the installer and the ZIP file depend on. The windows that are opened here are on a desktop of
their own, and nobody sees them.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from helpers import OTHER, ROOT, two_languages
from hidden import Hidden

from thisiswarm import alerts, closing, watch
from thisiswarm.mood import LINES, Mood
from tools import make_it_yours, make_release, release_notes

EXE = ROOT / "ThisIsWarm.exe"
ISS = (ROOT / "installer" / "ThisIsWarm.iss").read_text(encoding="utf-8-sig")
WM_CLOSE, WM_KEYDOWN, WM_KEYUP = 0x10, 0x100, 0x101
ENTER, SPACE, ESCAPE = 0x0D, 0x20, 0x1B


class PlacesTest(unittest.TestCase):
    """The program and the data of a person are apart only in an installed copy."""

    def places(self, installed: bool) -> list[str]:
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder).resolve()  # Windows may give it as RUNNER~1
            app, local = tmp / "app", tmp / "local"
            (app / "thisiswarm").mkdir(parents=True)
            for name in ("config.py", "byhand.py"):
                shutil.copy(ROOT / "thisiswarm" / name, app / "thisiswarm")
            (app / "thisiswarm" / "__init__.py").touch()
            if installed:
                (app / "installed").touch()
            code = (
                "from thisiswarm import config as c; print(c.DATA_DIR, c.CONFIG_FILE, c.READER_LOG,"
                " sep='\\n')"
            )
            out = subprocess.run(
                [sys.executable, "-B", "-c", code],
                cwd=app,
                env={**os.environ, "LOCALAPPDATA": str(local)},
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            return [Path(x).relative_to(tmp).as_posix() for x in out.splitlines()]

    def test_beside_the_program(self):
        self.assertEqual(
            self.places(False), ["app/data", "app/config.json", "app/data/sensors.log"]
        )

    def test_installed(self):
        self.assertEqual(
            self.places(True),
            ["local/ThisIsWarm", "local/ThisIsWarm/config.json", "app/logs/sensors.log"],
        )

    @unittest.skipUnless(EXE.exists(), "ThisIsWarm.exe was not built")
    def test_the_widgets_look_in_the_same_place(self):
        # Windows may hold the file of a program for a moment after its end
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            app, home = Path(tmp) / "app", Path(tmp) / "local" / "ThisIsWarm"
            home.mkdir(parents=True)
            two_languages(app / "lang")
            shutil.copytree(ROOT / "themes", app / "themes")
            shutil.copy(EXE, app)
            (app / "installed").touch()
            (home / "look.json").write_text(json.dumps({"language": OTHER}), encoding="utf-8")
            (home / "config.json").write_text('{"port": 1}', encoding="utf-8")
            subprocess.run(
                [str(app / "ThisIsWarm.exe"), "--port", "9", "--pictures", str(Path(tmp) / "out")],
                env={**os.environ, "LOCALAPPDATA": str(Path(tmp) / "local")},
                timeout=60,
                check=True,
            )
            self.assertIn("== «CPU»", (Path(tmp) / "out" / "words.txt").read_text(encoding="utf-8"))
            self.assertFalse((app / "data").exists())


@unittest.skipUnless(EXE.exists(), "ThisIsWarm.exe was not built")
class QuestionTest(unittest.TestCase):
    """No keyboard, no message and no silence may close a program.

    The mouse itself is tried in widgets_check.cs.
    """

    def answer(self, act=None, seconds=30) -> int:
        about = {"name": "Notepad++", "windows": 2, "path": r"C:\x\notepad++.exe"}
        given = json.dumps({**about, "seconds": seconds}).encode()
        with (
            tempfile.TemporaryDirectory() as data,
            Hidden([EXE, "--ask", "--data", data], given) as question,
        ):
            window = question.window("ThisIsWarm")
            if act:
                act(question, window)
            return question.wait(20)

    def test_no_answer(self):
        self.assertEqual(self.answer(seconds=1), closing.LATE)

    def test_its_x(self):
        self.assertEqual(self.answer(lambda q, window: q.post(window, WM_CLOSE)), closing.NO)

    def test_the_keyboard_only_says_no(self):
        for key in (ENTER, SPACE, ESCAPE):

            def press(question, window):
                question.post(window, WM_KEYDOWN, key)
                question.post(window, WM_KEYUP, key)

            with self.subTest(key):
                self.assertEqual(self.answer(press), closing.NO)

    def test_without_the_window_nothing_closes(self):
        """Closer turns the error into "failed", and the program stays open."""
        not_there = mock.patch("thisiswarm.config.WIDGETS", ROOT / "not-there.exe")
        with not_there, self.assertRaises(OSError):
            closing.Closer(None).ask({"name": "X"})


class ReleaseTest(unittest.TestCase):
    def test_one_version_everywhere(self):
        for file in ("app/Program.cs", "sensors/SensorReader.cs"):
            self.assertIn(
                f'AssemblyVersion("{make_release.version()}.0")',
                (ROOT / file).read_text(encoding="utf-8-sig"),
                file,
            )
        self.assertIn(
            f'assemblyIdentity version="{make_release.version()}.0"',
            (ROOT / "app" / "app.manifest").read_text(encoding="utf-8-sig"),
        )

    def test_the_programs_ask_for_the_same_framework(self):
        """Without this, .NET keeps habits of version 4.0 for them, and some are less safe."""
        for file in ("app/Program.cs", "sensors/SensorReader.cs"):
            self.assertIn(
                '[assembly: TargetFramework(".NETFramework,Version=v4.8")]',
                (ROOT / file).read_text(encoding="utf-8-sig"),
                file,
            )

    def test_another_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "python.zip"
            file.write_bytes(b"something else")
            for package in (make_release.python, make_release.modules):
                with self.assertRaisesRegex(SystemExit, "not the expected package"):
                    package(file)

    def test_a_release_does_not_tell_where_it_was_made(self):
        words = {"folder": r"D:\Work\ThisIsWarm", "person": "alex"}
        for bad, what in (
            (rb"x D:\work\thisiswarm\a.py", ["folder"]),
            (b"d:/work/ThisIsWarm/a.py", ["folder"]),
            ("x\0Alex\0".encode("utf-16-le"), ["person"]),
            (b"\1" + "alex".encode("utf-16-le"), ["person"]),
            (rb"Pd:\work\thisiswarm\a.py", ["folder"]),
            (b"Alexander, thisiswarm/a.py", []),
        ):
            self.assertEqual(make_release.traces(bad, words), what, bad)
        with tempfile.TemporaryDirectory() as tmp:
            file, to = Path(tmp) / "a.txt", Path(tmp) / "x.zip"
            file.write_text("x")
            make_release.zipped(Path(tmp), [file], to)
            with zipfile.ZipFile(to) as made:
                files = made.infolist()
            self.assertEqual({i.date_time for i in files}, {time.gmtime(make_release.DAY)[:6]})
            self.assertEqual({(i.extra, i.comment) for i in files}, {(b"", b"")})
        self.assertIn("\nTimeStampsInUTC=yes\n", ISS)

    @unittest.skipUnless(
        any(make_release.DIST.glob("ThisIsWarm-*.zip")), "no release was made here"
    )
    def test_the_finished_zip_does_not_tell_either(self):
        for file in make_release.DIST.glob("ThisIsWarm-*.zip"):
            with zipfile.ZipFile(file) as made:
                for one in made.infolist():
                    traces = make_release.traces(made.read(one), make_release.names())
                    self.assertEqual(traces, [], one.filename)
                    self.assertEqual(one.date_time[3:], (0, 0, 0), one.filename)

    def test_the_words_of_a_release(self):
        changes = (
            "# What changed\n\n## 0.2.0, 2030-01-31\n\n- New.\n\n## 0.1.0, not released yet\n\n-"
            " Old.\n"
        )
        text = release_notes.notes(changes, "v0.2.0", "0.2.0", "someone/Copy")
        self.assertTrue(text.startswith("- New.\n"))
        self.assertNotIn("Old", text)
        self.assertIn("ThisIsWarm-0.2.0-setup.exe -R someone/Copy", text)
        self.assertIn(f"`PawnIO.Modules-{make_release.MODULES}-source.zip`", text)
        for tag, number, why in (
            ("v0.2.1", "0.2.0", "the tag is"),
            ("v0.3.0", "0.3.0", "nothing about"),
            ("v0.1.0", "0.1.0", "the date"),
        ):
            with self.assertRaisesRegex(SystemExit, why):
                release_notes.notes(changes, tag, number, "someone/Copy")

    def test_the_workflows_are_careful(self):
        """What runs on GitHub may only read, except the job that makes a draft.

        Whatever comes from others is pinned to one exact version.
        """
        files = {
            p.name: p.read_text(encoding="utf-8")
            for p in (ROOT / ".github" / "workflows").glob("*.yml")
        }
        self.assertEqual(set(files), {"checks.yml", "release.yml", "demo.yml"})
        for name, text in files.items():
            for line in re.findall(r"uses: (.+)", text):
                self.assertRegex(line, r"^actions/[\w-]+@[0-9a-f]{40}  # v\d+\.\d+\.\d+$", name)
            self.assertNotIn("pull_request_target", text, name)
            for line in re.findall(r"run: (.+)", text):
                # a name of a branch or a tag must not become a command
                self.assertNotIn("${{", line, name)
            self.assertRegex(text, r"\npermissions:( \{\}|\n  contents: read)\n", name)
            self.assertEqual(
                re.findall(r"(\w[\w-]*): write", text),
                {
                    "checks.yml": [],
                    "release.yml": ["contents", "id-token", "attestations"],
                    "demo.yml": ["pages", "id-token"],
                }[name],
            )
        self.assertIn("--draft", files["release.yml"])  # a person publishes

    def test_a_check_does_not_hold_the_folder(self):
        """A check of Windows may still run after the monitor was stopped.

        The folder must be free to be deleted all the same.
        """
        with mock.patch("subprocess.Popen", side_effect=OSError) as started:
            with self.assertRaises(OSError):
                watch.powershell("security")
            alerts.toast("a", "b")
        self.assertEqual(started.call_count, 2)
        for call in started.call_args_list:
            self.assertFalse(Path(call.kwargs["cwd"]).is_relative_to(ROOT))

    def test_nothing_of_the_program_is_left_out(self):
        taken = {p for pattern in make_release.FILES for p in ROOT.glob(pattern)}
        for folder in ("thisiswarm", "web", "lang", "themes", "boards", "licences"):
            for p in (ROOT / folder).rglob("*"):
                if p.is_file() and "__pycache__" not in p.parts:
                    self.assertIn(p, taken)

    def test_the_installer_has_every_text_in_every_language(self):
        asked = {
            *re.findall(r"CustomMessage\('(\w+)'\)", ISS),
            *re.findall(r"\{cm:(\w+)\}", ISS),
        }
        codes = re.findall(r'^Name: "(\w+)"; MessagesFile:', ISS, re.M)
        self.assertIn("en", codes)
        for code in codes:
            self.assertEqual(set(re.findall(rf"^{code}\.(\w+)=\S", ISS, re.M)), asked, code)

    def test_the_installer_is_careful(self):
        # the reader is an administrator, so its folder must be a protected one
        self.assertIn("DisableDirPage=yes", ISS)
        self.assertNotRegex(ISS, r"(?i)pawnio\S*\.(exe|sys)|schtasks|sc create|autostartup")
        self.assertRegex(ISS, r'Name: "desktopicon".*Flags: unchecked')

    def test_the_uninstaller_says_whose_data_it_deletes(self):
        """The administrator who approves it may not be the person at the PC."""
        for text in re.findall(r"^\w\w\.DeleteData=(.+)", ISS, re.M):
            self.assertRegex(text, "%1.+%2")
        self.assertIn("(CustomMessage('DeleteData'), [GetUserNameString, Data])", ISS)
        self.assertEqual(ISS.count("DelTree("), 1)
        self.assertNotIn("HKEY_CURRENT_USER", ISS)


class OwnNameTest(unittest.TestCase):
    """tools/make_it_yours.py: a copy of the project becomes another project."""

    def test_nothing_keeps_the_old_name(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for file in make_it_yours.files(ROOT):
                to = root / file.relative_to(ROOT)
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, to)
            old = make_it_yours.OLD.lower()
            before = len(list(make_it_yours.files(root)))
            said = make_it_yours.change(root, "OtherRig", 48999, look=True)
            self.assertTrue((root / old).is_dir(), "it only looks")
            self.assertEqual(make_it_yours.change(root, "OtherRig", 48999), said)
            after = list(make_it_yours.files(root))
            self.assertEqual(len(after), before)
            for file in after:
                content = file.read_bytes().decode("utf-8", "replace")
                self.assertNotIn(old, f"{file.relative_to(root)} {content}".lower(), file.name)
                if file.suffix == ".py":
                    compile(file.read_text(encoding="utf-8-sig"), file.name, "exec")
            self.assertNotEqual(self.installer_id(ROOT), self.installer_id(root))
            page = (root / "web" / "index.html").read_text(encoding="utf-8")
            self.assertIn("<h1>OtherRig</h1>", page, "the logo is of the old name")
            example = (root / "config.example.json").read_text(encoding="utf-8")
            self.assertIn('"port": 48999', example)

    def installer_id(self, root: Path) -> str:
        script = next((root / "installer").glob("*.iss")).read_text(encoding="utf-8-sig")
        return re.search(r"(?m)^AppId=(.+)$", script)[1]


class MoodTest(unittest.TestCase):
    def test_every_heat_has_its_words(self):
        m = Mood()
        self.assertEqual(
            [m.say([None, x], 0)["feels"] for x in (20, 45, 60, 75, 88, 99, 140)],
            ["cold", "calm", "warm", "busy", "hot", "fire", "fire"],
        )
        heat = {"cold": 20, "calm": 50, "warm": 62, "busy": 75, "hot": 88, "fire": 99}
        for _, name, lines in LINES:
            said = {m.say([heat[name]], n * 600_000)["says"] for n in range(80)}
            self.assertEqual(len(said), len(lines), name)

    def test_the_border_does_not_flicker(self):
        m = Mood()
        self.assertEqual(
            [m.say([x], 0)["feels"] for x in (54, 56, 54, 57, 56, 54, 52)],
            ["calm", "calm", "calm", "warm", "warm", "warm", "calm"],
        )

    def test_no_reading_no_joke(self):
        self.assertIsNone(Mood().say([None, None], 0))
        self.assertEqual(Mood().say([None], 0, virtual=True)["feels"], "virtual")


if __name__ == "__main__":
    unittest.main()
