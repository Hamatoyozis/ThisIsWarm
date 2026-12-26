"""The desktop widgets. ThisIsWarm.exe must be there: app\\build.cmd makes it.

A small stand-in for the monitor answers with prepared readings, and the program draws its widgets
into files. Nothing appears on the screen, and the real monitor is not asked.
"""
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from csharp import CSC, build_widgets, mutex, of_its_own, only_for_the_system
from helpers import OTHER, ROOT, two_languages
from hidden import Hidden

EXE = ROOT / "ThisIsWarm.exe"
WM_CLOSE, WM_QUERYENDSESSION, WM_ENDSESSION = 0x10, 0x11, 0x16


# -- what the stand-in answers


def reading(value, unit, low=None, high=None):
    one = {"value": value, "unit": unit, "available": value is not None}
    if high is not None:
        one["since_start"] = {"min": low, "avg": value, "max": high}
    return one


def sensor(key, name, kind, value, highest):
    """A row of the table with all the sensors."""
    return [key, name, kind, "chip", value, "", 0, value, highest]


def heat(sensor_id, name, group, temp):
    return {"id": sensor_id, "name": name, "group": group, "temp": temp}


def core(number, temp, load, **more):
    return {"core": number, "label": str(number), "temp": temp, "load": load, **more}


def drive(name, free, total):
    percent = 100 * free / total
    return {"drive": name, "free_gb": free, "total_gb": total, "free_percent": percent}


def measurement(number, name, started, running):
    return {
        "id": number,
        "name": name,
        "note": "page",
        "ts": started,
        "running": running,
        "duration_seconds": 65,
    }


CARD = {
    "id": "gpu",
    "title": "The graphics card",
    "main": True,
    "integrated": False,
    "temp": 52.0,
    "load": 97.0,
    "power": 210.0,
    "mem_used_mb": 6144,
    "mem_total_mb": 12288,
}
BUILT_IN = {
    "id": "gpu2",
    "title": "The graphics inside the CPU",
    "main": False,
    "integrated": True,
    "temp": None,
    "load": 12.0,
    "power": None,
    "mem_used_mb": None,
    "mem_total_mb": None,
}
HISTORY_COLUMNS = [
    "ts_ms",
    "cpu_temp_max.avg",
    "cpu_temp_max.max",
    "gpu_temp.avg",
    "gpu_temp.max",
]


def current(ts, cpu):
    """A desktop PC: a processor with ten cores, two graphics chips, two disks and three fans."""
    cores = [core(i, cpu - i, 40, avg=60.0, max=88) for i in range(10)]
    return {
        "fresh": True,
        "ts": ts,
        "pc": {
            "picture": "desktop",
            "picture_is_this_board": False,
            "at": {},
            "missing": None,
            "message": None,
            "parts": {"d0": "sata", "d1": "m2", "gpu2": "igpu"},
        },
        "cpu": {
            "temp_max": reading(cpu, "°C", 40, 93),
            "load_total": reading(44.0, "%"),
            "package_power": reading(98.0, "W"),
            "tj_max": reading(100.0, "°C"),
            "cores": {"temperatures": True, "rows": cores},
        },
        "gpu": {
            "temp": reading(52.0, "°C", 33, 66),
            "load": reading(97.0, "%"),
            "power": reading(210.0, "W"),
        },
        "gpus": [CARD, BUILT_IN],
        "memory": {"used": reading(16384, "MB", 1, 20480), "total": reading(32768, "MB")},
        "heat": [
            heat("pkg", "CPU package", "cpu", cpu),
            heat("vrm", "CPU voltage regulators", "board", 47),
            heat("pch", "Chipset", "board", None),
            heat("gpu", "Graphics chip", "gpu", 52.0),
            heat("d0", "SATA disk", "disk", 31.0),
            heat("d1", "NVMe disk", "disk", 58.0),
        ],
        "sensors": {
            "rows": [
                sensor("/lpc/it8688e/0/temperature/4", "Temperature #5", "Temperature", 47, 50),
                sensor("/lpc/it8688e/0/fan/0", "Fan 1", "Fan", 1200, 1300),
                sensor("/lpc/it8688e/0/fan/1", "Fan 2", "Fan", 0, 0),
                sensor("/gpu-nvidia/0/fan/1", "Graphics card fan", "Fan", 1500, 1600),
            ]
        },
    }


def answers(cpu=71.0):
    ts = int(time.time() * 1000)
    past = [[ts - 600000 + i * 2000, 60 + i % 9, 70, 45, 46] for i in range(299)]
    most = {
        "cpu": [{"name": "blender.exe", "value": 31.0}],
        "gpu": [],
        "ram": [{"name": "Google Chrome", "value": 5120.0}],
    }
    drives = [drive("C:", 40.0, 500.0), drive("D:", 300.0, 500.0)]
    return {
        "ping": {"ok": True},
        "current": current(ts, cpu),
        "history": {"series": {"columns": HISTORY_COLUMNS, "rows": past}},
        "programs": {"most": most},
        "system": {"volumes": {"rows": drives}},
        "findings": {"findings": []},
        "jobs": {"jobs": [measurement(4, "Measurement 10:00", ts - 65000, running=True)]},
    }


def virtual_machine():
    """No temperature, no card, no fans: only what Windows itself knows."""
    prepared = answers()
    now = prepared["current"]
    now["pc"].update(missing="virtual", message="This is a virtual machine.", parts={})
    now["cpu"].update(
        temp_max=reading(None, "°C"),
        package_power=reading(None, "W"),
        cores={"temperatures": False, "rows": [core(i, None, 30 + i) for i in range(2)]},
    )
    now.update(gpu={"temp": reading(None, "°C")}, gpus=[], heat=[], sensors={"available": False})
    prepared["history"] = {}
    prepared["jobs"] = {"jobs": []}
    return prepared


class Stand(BaseHTTPRequestHandler):
    """The server has: answers; and for the desktop test posts, and refused, which says how many
    times a request fails (-1: always)."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        what = self.path.split("?")[0].removeprefix("/api/")
        refused = getattr(self.server, "refused", {})
        if refused.get(what):
            refused[what] -= 1
            self.send_error(500)
            return
        self.answer(self.server.answers.get(what, {}))

    def answer(self, what):
        body = json.dumps(what).encode()
        self.send_response(200)
        self.send_header("X-ThisIsWarm", "1")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        tool = self.path.removeprefix("/api/tool/")
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if tool == "prepare":
            self.server.refused = body["refused"]
            self.server.answers["current"]["ts"] += body["move_ms"]
            self.answer({})
            return
        self.server.posts.append((tool, body, self.headers.get("X-ThisIsWarm")))
        jobs = self.server.answers["jobs"]["jobs"]
        if tool == "start_job":
            jobs.insert(0, measurement(9, body["name"], int(time.time() * 1000), running=True))
        else:
            jobs[0]["running"] = False
        self.answer({})


@contextmanager
def standing(prepared):
    """The stand-in, or a port where nobody answers when nothing is prepared."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Stand)
    server.answers = prepared
    server.posts = []
    if prepared is not None:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    else:
        server.server_close()
    try:
        yield server
    finally:
        if prepared is not None:
            server.shutdown()
            server.server_close()


# -- the pictures and the words


@unittest.skipUnless(EXE.exists(), "ThisIsWarm.exe was not built")
class PicturesTest(unittest.TestCase):
    ON_A_DESKTOP = {"cpu", "gpu", "gpu2", "cores", "chart", "who", "board", "fans", "ram"}
    ON_A_DESKTOP |= {"drives", "measure", "findings"}
    ON_A_VIRTUAL_MACHINE = {"cpu", "cores", "ram", "who", "drives", "findings"}

    def words(self, prepared, look=None, widgets=ON_A_DESKTOP, exe=EXE) -> dict:
        """What every widget says, by its name. The program draws one state and ends."""
        chosen = {"language": "en", "theme": "thermal", "model": "auto"} | (look or {})
        with tempfile.TemporaryDirectory() as folder, standing(prepared) as server:
            out, data = Path(folder) / "out", Path(folder) / "data"
            data.mkdir()
            (data / "look.json").write_text(json.dumps(chosen), encoding="utf-8")
            port = str(server.server_address[1])
            code = subprocess.run(
                [exe, "--port", port, "--data", data, "--pictures", out], timeout=60
            ).returncode
            error = out / "error.txt"
            self.assertEqual(code, 0, error.read_text("utf-8") if error.exists() else "")
            log = data / "widgets.log"
            self.assertNotIn("the widget", log.read_text("utf-8") if log.exists() else "")
            expected = widgets | {"panel", "question", "driver"}
            self.assertEqual({p.stem for p in out.glob("*.png")}, expected)
            for name in expected:
                self.assertGreater((out / f"{name}.png").stat().st_size, 900, name)
            text = (out / "words.txt").read_text(encoding="utf-8")
        parts = [part.split("\n", 1) for part in text.split("== ")[1:]]
        return {title.strip(): says.strip() for title, says in parts}

    def test_live(self):
        says = self.words(answers())
        self.assertTrue(says["CPU"].startswith("71°"))
        self.assertIn("93°", says["CPU"])
        self.assertIn("6.0 of 12.0 GB", says["Graphics card"])
        self.assertIn("no temperature reading", says["Built-in graphics"])
        self.assertIn("the load, 12%", says["Built-in graphics"])
        self.assertIn("0: 71°", says["Cores"])
        self.assertIn("Fan 1: 1200", says["Fans"])
        self.assertNotIn("Fan 2", says["Fans"], "a socket with no fan is not a fan")
        self.assertIn("50% is in use, 16.0 GB are free", says["Memory"])
        self.assertIn("C: is 92% full", says["Space on the drives"])
        self.assertIn("blender.exe 31%", says["Who uses the most"])
        self.assertIn("Graphics card: hardly used", says["Who uses the most"])
        self.assertIn("5.0 GB", says["Who uses the most"])
        self.assertIn("Highest of the CPU so far", says["Measuring"])
        self.assertEqual(says["What needs attention"], "The log is clean.")
        camera = says["Thermal camera"]
        self.assertIn("CPU voltage regulators: 47°", camera)
        self.assertIn("Chipset: –", camera, "a sensor that did not answer is a dash")
        self.assertIn("not of this board", camera)

    def test_in_another_language_with_light_colours(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            two_languages(Path(folder) / "lang")
            for name in ("themes", "web/models"):
                shutil.copytree(ROOT / name, Path(folder) / name)
            exe = shutil.copy(EXE, folder)
            says = self.words(answers(), {"language": OTHER, "theme": "daylight"}, exe=exe)
        self.assertTrue(says["«CPU»"].startswith("«71°"))
        self.assertIn("«50% is in use, 16.0 GB are free.»", says["«Memory»"])
        for title, text in says.items():
            self.assertIn("«", title + text, "a text without a translation")

    def test_virtual_machine(self):
        says = self.words(virtual_machine(), widgets=self.ON_A_VIRTUAL_MACHINE)
        self.assertIn("This is a virtual machine.", says["CPU"])
        self.assertIn("the load, 44%", says["CPU"])
        self.assertIn("1: 31%", says["Cores"])

    @staticmethod
    def without_its_readings(missing: str, message: str) -> dict:
        prepared = answers()
        now = prepared["current"]
        now["pc"].update(missing=missing, message=message)
        now["cpu"].update(
            temp_max=reading(None, "°C"),
            package_power=reading(None, "W"),
            cores={"temperatures": False, "rows": []},
        )
        now["sensors"] = {"available": False}
        now["heat"] = [place for place in now["heat"] if place["group"] in ("gpu", "disk")]
        return prepared

    def test_while_the_sensor_reader_is_off(self):
        """It comes back, so every widget waits for it."""
        message = "The sensor reader is not running."
        says = self.words(self.without_its_readings("reader_off", message))
        self.assertIn("no temperature reading", says["CPU"])
        self.assertIn(message, says["CPU"])
        self.assertIn("no reading of the cores", says["Cores"])
        self.assertIn("no reading of the fans", says["Fans"])
        self.assertTrue(says["Graphics card"].startswith("52°"))

    def test_a_copy_without_the_sensor_reader(self):
        """Nobody will ever fill the fans and the cores, so they are not offered."""
        message = "This copy has no sensor reader."
        prepared = self.without_its_readings("no_reader", message)
        says = self.words(prepared, widgets=self.ON_A_DESKTOP - {"fans", "cores"})
        self.assertIn(message, says["CPU"])
        self.assertTrue(says["Graphics card"].startswith("52°"))

    def test_when_the_monitor_is_off(self):
        says = self.words(None, widgets=self.ON_A_DESKTOP - {"gpu2"})
        self.assertIn("The monitor is off", says["Measuring"])
        self.assertIn("no temperature reading", says["CPU"])
        self.assertIn("There is no data yet", says["Space on the drives"])


# -- the real windows, on a desktop that nobody sees


@unittest.skipUnless(CSC.exists(), "there is no C# compiler here")
class DesktopTest(unittest.TestCase):
    """The program is built here with names of its own, so it does not meet one that runs."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.sources = cls.root / "app"
        cls.sources.mkdir()
        for file in (ROOT / "app").glob("*.cs"):
            code = of_its_own(file.read_text(encoding="utf-8"))
            (cls.sources / file.name).write_text(code, encoding="utf-8")
        for name in ("lang", "themes", "web/models"):
            shutil.copytree(ROOT / name, cls.root / name)
        cls.exe = cls.built("widgets.exe", *cls.sources.glob("*.cs"))

    @classmethod
    def built(cls, name: str, *sources: Path, options=("/target:winexe",)) -> Path:
        return build_widgets(cls.root / name, list(sources), *options)

    def setUp(self):
        self.data = self.root / "data"
        shutil.rmtree(self.data, ignore_errors=True)
        self.data.mkdir()
        look = {"language": "en", "theme": "thermal", "model": "auto"}
        (self.data / "look.json").write_text(json.dumps(look), encoding="utf-8")

    @contextmanager
    def opened(self, *args, exe: Path | None = None):
        with standing(answers()) as server:
            port = server.server_address[1]
            command = [exe or self.exe, "--port", port, "--data", self.data, *args]
            with Hidden(command) as program:
                yield program

    def log(self) -> str:
        return (self.data / "widgets.log").read_text(encoding="utf-8")

    def settings(self) -> dict:
        return json.loads((self.data / "widgets.json").read_text(encoding="utf-8"))

    def test_the_widgets(self):
        """Places, sizes, saved choices, missed readings and the measurement button."""
        program_folder = self.root / "with-two-languages"
        two_languages(program_folder / "lang")
        for name in ("themes", "web/models"):
            shutil.copytree(ROOT / name, program_folder / name)
        reader = program_folder / "sensors" / "bin" / "ThisIsWarm-sensors.exe"
        reader.parent.mkdir(parents=True)
        reader.touch()  # it is only looked for
        check = Path(__file__).with_name("widgets_check.cs")
        exe = self.built(
            "check.exe",
            *self.sources.glob("*.cs"),
            check,
            options=("/target:exe", "/main:ThisIsWarm.Check"),
        )
        prepared = answers()
        prepared["jobs"]["jobs"] = []
        with standing(prepared) as server:
            args = [exe, server.server_address[1], self.data.parent, program_folder]
            with Hidden(args) as program:
                program.wait(90)
                said = program.said()
        self.assertIn("nothing else went wrong", said)
        self.assertGreater(said.count("ok "), 50, said)
        self.assertEqual([line for line in said.splitlines() if line.startswith("FAIL")], [])
        start, stop = server.posts
        self.assertEqual((start[0], stop[0]), ("start_job", "stop_job"))
        self.assertEqual(start[1]["note"], "page", "the page must see it as its own measurement")
        self.assertEqual(stop[1], {"job": "9"})
        self.assertEqual(start[2], "1")

    def test_one_copy_at_a_time(self):
        with self.opened() as program:
            program.window("ThisIsWarm")
            with self.opened() as second:
                self.assertEqual(second.wait(), 0)
            with self.opened("--quit") as last:
                self.assertEqual(last.wait(), 0)
            self.assertEqual(program.wait(), 0)
        self.assertTrue(self.settings()["widgets"]["cpu"]["on"])
        self.assertFalse((self.data / "widgets.log").exists())

    def test_a_copy_that_runs_as_administrator_counts(self):
        with mutex("widgets", only_for_the_system()), self.opened() as program:
            self.assertEqual(program.wait(), 0)
        self.assertIn("a second copy", self.log())

    def test_the_installer_leaves_no_log(self):
        """It runs this as an administrator, and other programs can put a link in the folder."""
        with standing(None) as nobody:
            port = str(nobody.server_address[1])
            command = [self.exe, "--stop-all", "--port", port, "--data", self.data]
            with mutex("running"):
                program = subprocess.Popen(command)
                with self.assertRaises(subprocess.TimeoutExpired):
                    program.wait(4)  # it asked the monitor, nobody answered, and it waits
            self.assertEqual(program.wait(20), 0)
        self.assertFalse((self.data / "widgets.log").exists())

    def test_signing_out(self):
        with self.opened() as program:
            program.window("ThisIsWarm")
            for message in (WM_QUERYENDSESSION, WM_ENDSESSION):
                for window in program.windows():
                    program.post(window, message, 1)
            self.assertEqual(program.wait(), 0)
        widgets = self.settings()["widgets"]
        self.assertTrue(all(widget["on"] for widget in widgets.values()), widgets)
        self.assertFalse((self.data / "widgets.log").exists())

    def test_when_it_cannot_open(self):
        """A person sees why, and the program does not run on without a window."""
        with self.opened(exe=self.broken("Desk.Begin();")) as program:
            program.post(program.window("ThisIsWarm"), WM_CLOSE)
            self.assertEqual(program.wait(), 1)
        self.assertIn("opening the program", self.log())
        self.assertIn("made by the test", self.log())

    def broken(self, line: str) -> Path:
        """The program with a line that fails."""
        code = (self.sources / "Program.cs").read_text(encoding="utf-8")
        self.assertEqual(code.count(line), 1)
        source = self.root / "Broken.cs"
        source.write_text(
            code.replace(line, 'throw new InvalidOperationException("made by the test");'),
            encoding="utf-8",
        )
        others = [file for file in self.sources.glob("*.cs") if file.name != "Program.cs"]
        return self.built("broken.exe", source, *others)


if __name__ == "__main__":
    unittest.main()
