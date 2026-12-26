"""The sensor reader with a made-up library: no driver, no real sensor, and nothing runs as
administrator. The reader that is built here has names of its own for what it shares with other
programs, so it does not meet a real one.
"""
import ctypes
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

from csharp import (
    CSC,
    OURS,
    SecurityAttributes,
    build,
    held,
    k32,
    mutex,
    of_its_own,
    only_for_the_system,
)
from helpers import ROOT

from thisiswarm.sensors import HardwareReader

SOURCE = ROOT / "sensors" / "SensorReader.cs"
STUB = Path(__file__).with_name("reader_stub.cs")
LIBRARY = "LibreHardwareMonitorLib.dll"
STOPPED, ALREADY_THERE, NO_SAFE_FOLDER = 0, 3, 5  # exit codes of the reader
FILE_MAP_WRITE, FILE_MAP_READ = 2, 4
ACCESS_DENIED = 5
IS_ADMIN = bool(ctypes.windll.shell32.IsUserAnAdmin())

k32.CreateFileMappingW.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    *[wintypes.DWORD] * 3,
    wintypes.LPCWSTR,
]
k32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
k32.CreateFileMappingW.restype = k32.OpenFileMappingW.restype = wintypes.HANDLE


def monitor(rights: SecurityAttributes | None = None):
    """What tells the reader that the monitor runs."""
    return mutex("running", rights)


@unittest.skipUnless(CSC.exists(), "there is no C# compiler here")
class ReaderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.bin = cls.root / "sensors" / "bin"
        cls.bin.mkdir(parents=True)
        build(cls.bin / LIBRARY, [STUB], "/target:library")
        code = of_its_own(SOURCE.read_text(encoding="utf-8"))
        cls.reader = cls.built("reader.exe", code)
        cls.set_back = cls.built(
            "set-back.exe",
            code.replace("DateTime.UtcNow", "LibreHardwareMonitor.Hardware.SetBack.UtcNow"),
        )

    @classmethod
    def built(cls, name: str, code: str) -> Path:
        source = cls.root / f"{name}.cs"
        source.write_text(code, encoding="utf-8")
        return build(cls.bin / name, [source], "/target:winexe", f"/r:{cls.bin / LIBRARY}")

    def setUp(self):
        shutil.rmtree(self.root / "data", ignore_errors=True)
        self.memory = HardwareReader()
        self.memory.MAPPING = f"Local\\{OURS}-sensors"
        self.memory.STALE_AFTER_S = float("inf")  # the clock of one reader here is wrong

    @contextmanager
    def running(self, *args: str, exe: Path | None = None, **options):
        reader = subprocess.Popen([exe or self.reader, *args], **options)
        try:
            yield reader
        finally:
            reader.kill()
            reader.wait()

    def hardware(self, asked: int = 1) -> dict:
        """What the reader offers, when its sensor was asked that many times."""
        end = time.monotonic() + 15
        while time.monotonic() < end:
            said = self.memory.read()
            if said["ok"] and said["hardware"][0]["sensors"][0][3] >= asked:
                return said["hardware"][0]
            time.sleep(0.05)
        raise TimeoutError(f"not asked {asked} times: {said}")

    def log(self) -> str:
        file = self.root / "data" / "sensors.log"
        if IS_ADMIN:  # as on GitHub
            self.assertFalse(file.exists(), "an administrator writes into a folder of the user")
            self.skipTest("only a regular user has a log here")
        return file.read_text(encoding="utf-8")

    def test_it_reads_until_the_monitor_stops(self):
        with monitor(), self.running("--idle-exit", "1") as reader:
            self.hardware(asked=4)
            self.assertTrue(self.memory.read()["ok"])
            self.assertIsNone(reader.poll())
        with self.running("--idle-exit", "1") as reader:
            self.assertEqual(reader.wait(15), STOPPED)
        self.assertIn("started, ", self.log())

    def test_how_busy_a_disk_is_waits_for_the_second_reading(self):
        """It is counted from the reading before, so the first one is always wrong."""

        def of_the_disk(asked: int) -> tuple:
            self.hardware(asked)
            disk = self.memory.read()["hardware"][1]
            return disk["name"], disk["sensors"][0][3]

        with monitor(), self.running():
            self.assertEqual(of_the_disk(asked=2), ("a disk", None))
            self.assertEqual(of_the_disk(asked=8), ("a disk", 2))

    def test_the_library_is_not_needed_before_it_is_used(self):
        """Main limits where DLLs are looked for, and only then may the library be loaded."""
        with tempfile.TemporaryDirectory() as folder:
            alone = shutil.copy(self.reader, folder)
            self.assertEqual(subprocess.run([alone, "--leave"], timeout=20).returncode, STOPPED)

    def test_a_dll_in_the_current_folder_or_in_path_is_not_loaded(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            of_windows = Path(os.environ["SystemRoot"]) / "System32" / "version.dll"
            shutil.copy(of_windows, Path(folder) / "tiw-planted.dll")
            env = {**os.environ, "PATH": folder + os.pathsep + os.environ["PATH"]}
            with monitor(), self.running(cwd=folder, env=env):
                self.assertEqual(self.hardware()["name"], "nothing planted was loaded")

    def test_whoever_sits_here_may_read_and_not_write(self):
        with monitor(), self.running():
            self.hardware()
            for access, error in ((FILE_MAP_READ, 0), (FILE_MAP_WRITE, ACCESS_DENIED)):
                if error and IS_ADMIN:
                    continue
                ctypes.set_last_error(0)
                handle = k32.OpenFileMappingW(access, False, self.memory.MAPPING)
                self.assertEqual((bool(handle), ctypes.get_last_error()), (not error, error))
                if handle:
                    k32.CloseHandle(handle)

    def test_the_monitor_of_another_account_counts(self):
        """The person at the PC is not always the administrator who approved the reader."""
        with monitor(only_for_the_system()), self.running("--idle-exit", "1") as reader:
            self.hardware(asked=4)
            self.assertIsNone(reader.poll())

    def test_an_event_of_another_program_does_not_stop_it(self):
        name = f"Local\\{OURS}-sensors-leave"
        for what, handle in (
            ("an event that is set", lambda: k32.CreateEventW(None, True, True, name)),
            ("another kind of thing", lambda: k32.CreateMutexW(None, False, name)),
        ):
            with self.subTest(what), held(handle()), monitor(), self.running() as reader:
                self.hardware(asked=3)
                self.assertIsNone(reader.poll())
        self.assertEqual(self.log().count("another program already uses the name"), 2)

    def taken(self, rights: SecurityAttributes | None = None):
        """Another program has memory with this name."""
        page_read_write, nobody = 4, wintypes.HANDLE(-1)
        by = ctypes.byref(rights) if rights else None
        return held(
            k32.CreateFileMappingW(nobody, by, page_read_write, 0, 4096, self.memory.MAPPING)
        )

    @unittest.skipIf(IS_ADMIN, "an administrator may read it")
    def test_a_reader_that_this_account_may_not_read_is_not_a_missing_one(self):
        self.assertFalse(self.memory.is_there())
        with self.taken(only_for_the_system()):
            self.assertTrue(self.memory.is_there())
            self.assertIn("may not read", self.memory.read()["reason"])

    def test_the_memory_of_another_program_is_not_used(self):
        with self.taken(), monitor(), self.running() as reader:
            self.assertEqual(reader.wait(15), ALREADY_THERE)
        self.assertIn("is taken", self.log())

    def test_it_can_be_told_to_leave(self):
        with monitor(), self.running() as reader:
            self.hardware()
            self.assertEqual(subprocess.run([self.reader, "--leave"], timeout=20).returncode, 0)
            self.assertEqual(reader.wait(5), STOPPED)

    def test_a_clock_that_is_set_back_does_not_stop_it(self):
        with monitor(), self.running(exe=self.set_back):
            self.hardware(asked=6)

    def test_a_report(self):
        with monitor(), self.running("--report") as reader:
            if IS_ADMIN:
                self.assertEqual(reader.wait(15), NO_SAFE_FOLDER)
                return
            self.hardware(asked=3)
        self.assertEqual((self.root / "data" / "sensors-report.txt").read_text(), "a report")

    def test_an_administrator_writes_only_where_nobody_else_can(self):
        """The rule itself, because the test must not run as administrator."""
        link = self.root / "link"
        system = Path(os.environ["SystemRoot"]) / "System32"
        subprocess.run(["cmd", "/c", "mklink", "/J", link, system], check=True, capture_output=True)
        self.addCleanup(os.rmdir, link)
        folders = [system, self.root, link, link / "drivers", system / "not-there"]
        script = """
            $ErrorActionPreference = 'Stop'
            $exe, $folders = $args
            $class = [Reflection.Assembly]::LoadFrom($exe).GetType('SensorReader')
            $hidden = [Reflection.BindingFlags]'NonPublic, Static'
            $rule = $class.GetMethod('OnlyAdministratorsChange', $hidden)
            foreach ($folder in $folders) { $rule.Invoke($null, [object[]][string]$folder) }
        """
        file = self.root / "rule.ps1"
        file.write_text(script)
        said = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", file]
            + [str(path) for path in (self.reader, *folders)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        self.assertEqual(said, ["True", "False", "False", "False", "False"])


if __name__ == "__main__":
    unittest.main()
