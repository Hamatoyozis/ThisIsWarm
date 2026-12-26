"""What the tests share: readings that are made up, and a history in a temporary folder.

Importing it also makes the program and its tools importable, wherever a test is started from.
"""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]  # a tool may import its neighbour
from thisiswarm import config, hardware, sensors  # noqa: E402
from thisiswarm.service import Service  # noqa: E402
from thisiswarm.store import Store  # noqa: E402
from tools import language  # noqa: E402

#: the code of a language that only the tests have
OTHER = "xx"


def two_languages(folder: Path) -> Path:
    """A folder like lang/, where somebody added a language: its translation of "CPU" is "«CPU»"."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "lang" / "en.json", folder)
    texts = {key: f"«{key}»" for key in language.keys()}
    other = {"language": "Other", "locale": "en-GB", "texts": texts}
    (folder / f"{OTHER}.json").write_text(json.dumps(other), encoding="utf-8")
    return folder


def shared(cores=2, temps=(50.0, 60.0), **flags) -> bytes:
    d = sensors.CoreTempSharedDataEx()
    d.uiCoreCnt, d.uiCPUCnt, d.uiStructVersion = cores, 1, flags.get("version", 2)
    d.uiTjMax[0] = flags.get("tjmax", 100)
    for i, temp in enumerate(temps):
        d.fTemp[i], d.uiLoad[i], d.fMultipliers[i] = temp, 10 * i, 48.0
    d.fFSBSpeed, d.fCPUSpeed, d.fVID, d.sCPUName = 100.0, 4800.0, 1.3, b"Test CPU"
    d.ucFahrenheit, d.ucDeltaToTjMax = flags.get("fahrenheit", 0), flags.get("delta", 0)
    d.ucPowerSupported, d.ucTdpSupported = flags.get("power", 1), 1
    d.fPower[0], d.uiTdp[0] = 70.0, 125
    return bytes(d)


def core_temp():
    return sensors.CoreTemp.parse(shared())


#: a source that does not answer, the PC of the tests, and the motherboard file that comes with the
#: program
GONE = {"ok": False, "reason": "closed", "cards": []}
PC = {"kind": "desktop", "maker": None, "board": None, "board_file": None, "picture": "desktop"}
BOARD = hardware.board("TOASTER-1")
IDLE = {"load": 5.0, "memory": None}


def sample(ts, temp=50.0, **more):
    s = {
        "ts": ts,
        "cpu_temp_max": temp,
        "cpu_load": 10.0,
        "top": [{"name": f"p{temp or 0:g}.exe", "cpu_percent": 5.0}],
    }
    if temp is not None:
        s["cores"] = {"t": [temp, temp - 5], "l": [1, 2], "c": [4800, 4800]}
    return {**s, **more}


def reader_data(temp=50.0, driver="PawnIO"):
    return {
        "ok": True,
        "ts": 1,
        "library": "L",
        "driver": driver,
        "hardware": [
            {
                "name": "Test CPU",
                "type": "Cpu",
                "sensors": [
                    ["/c/t/0", "CPU Core #1", "Temperature", temp],
                    ["/c/t/1", "CPU Core #2", "Temperature", temp and temp + 5],
                    ["/c/d/0", "CPU Core #1 Distance to TjMax", "Temperature", temp and 100 - temp],
                    ["/c/l/0", "CPU Core #1 Thread #1", "Load", 20.0],
                    ["/c/l/1", "CPU Core #1 Thread #2", "Load", 40.0],
                    ["/c/p/0", "CPU Package", "Power", 0.0 if temp is None else 65.0],
                    ["/c/t/2", "CPU Package", "Temperature", temp],
                ],
            },
            {
                "name": "Board chip",
                "type": "SuperIO",
                "sensors": [
                    ["/s/f/0", "Fan #1", "Fan", 1500.0],
                    ["/s/t/2", "Temperature #3", "Temperature", 60.0],
                ],
            },
        ],
    }


MB = 1048576
APP, BAD = (
    r"C:\Program Files\Maker\1.2.3\app.exe",
    r"C:\Users\me\AppData\Local\Temp\ab12\svchost.exe",
)


def proc(pid, name, used=0, ram=100, created=133_000_000_000_000_000):
    """A row of the process table: used is in seconds of one core."""
    return (pid, created, int(used * 1e7), name, ram * MB, 1, 4, 50, 1, ram * MB, 0, 0)


def entry(name="Thing", path=APP, on=True, kind="run", **more):
    return {
        "key": f"{kind}:{name.lower()}",
        "name": name,
        "kind": kind,
        "path": path,
        "on": on,
        "stage": "signin",
        "rights": "user",
        "place": "HKCU Run",
        **more,
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = Path(self.dir.name) / "t.db"
        self.store = Store(self.db)
        # English, and not the language of the PC that runs the test
        self.cfg = copy.deepcopy(config.DEFAULTS) | {"language": "en"}
        self.service = Service(self.cfg, self.db, None, self.store, PC)

    def tearDown(self):
        self.store.close()
        self.dir.cleanup()
