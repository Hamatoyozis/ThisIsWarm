"""Readings: Core Temp's memory, the sensor reader, what Windows says, and readings of your own."""
import ctypes
import json
import math
import mmap
import os
import random
import struct
import time
import unittest
from unittest import mock

from helpers import GONE, IDLE, Base, reader_data, shared

from thisiswarm import alerts, hardware, mcp, own, sensors
from thisiswarm.collector import Collector
from thisiswarm.service import Service

NAN = math.nan
INFINITY = math.inf
LARGEST = 0xFFFFFFFF  # of a 32-bit number


def core_temp(**flags) -> dict:
    """What the program understands from Core Temp's memory: see helpers.shared."""
    return sensors.CoreTemp.parse(shared(**flags))


def damaged(**fields) -> dict:
    """The same, after another program wrote these values into the first place of each field."""
    memory = sensors.CoreTempSharedDataEx.from_buffer_copy(shared())
    for name, value in fields.items():
        if hasattr(getattr(memory, name), "__len__"):
            getattr(memory, name)[0] = value
        else:
            setattr(memory, name, value)
    return sensors.CoreTemp.parse(bytes(memory))


class CoreTempTest(unittest.TestCase):
    def test_layout_size(self):
        self.assertEqual(ctypes.sizeof(sensors.CoreTempSharedDataEx), 4740)

    def test_plain(self):
        said = core_temp()
        self.assertEqual(said["temps"], [50.0, 60.0])
        self.assertEqual(said["clocks"], [4800.0, 4800.0])
        self.assertEqual((said["tjmax"], said["power"]), (100.0, 70.0))

    def test_fahrenheit_and_distance(self):
        in_fahrenheit = core_temp(temps=(122.0, 140.0), fahrenheit=1)
        self.assertEqual(in_fahrenheit["temps"], [50.0, 60.0])
        self.assertEqual(core_temp(fahrenheit=1, tjmax=212)["tjmax"], 100.0)
        self.assertEqual(core_temp(temps=(50.0, 40.0), delta=1)["temps"], [50.0, 60.0])

    def test_missing_is_none_not_a_guess(self):
        self.assertIsNone(core_temp(power=0)["power"])
        self.assertIsNone(core_temp(version=1)["power"])
        self.assertEqual(core_temp(temps=(0.0, 60.0))["temps"], [None, 60.0])
        self.assertFalse(core_temp(cores=0)["ok"])

    def test_a_value_that_cannot_be_true_is_none(self):
        for wrong in (NAN, INFINITY, -INFINITY, 1e30, -5.0):
            with self.subTest(wrong):
                self.assertEqual(damaged(fTemp=wrong)["temps"], [None, 60.0])
                self.assertEqual(damaged(fMultipliers=wrong)["clocks"], [None, 4800.0])
                self.assertIsNone(damaged(fCPUSpeed=wrong)["clock"])
                self.assertIsNone(damaged(fVID=wrong)["vid"])
                self.assertIsNone(damaged(fPower=wrong)["power"])
                bus = damaged(fFSBSpeed=wrong)
                self.assertEqual((bus["bus"], bus["clocks"]), (None, [None, None]))
        self.assertIsNone(damaged(uiTjMax=LARGEST)["tjmax"])
        self.assertIsNone(damaged(uiTdp=LARGEST)["tdp"])
        self.assertEqual(damaged(uiLoad=LARGEST)["loads"], [None, 10])

    def test_strange_counts_are_no_reading(self):
        for cores, cpus in ((LARGEST, 1), (1, LARGEST), (LARGEST, LARGEST), (0, 5), (1, 200)):
            with self.subTest(cores=cores, cpus=cpus):
                self.assertFalse(damaged(uiCoreCnt=cores, uiCPUCnt=cpus)["ok"])

    def test_no_memory_at_all_can_stop_the_program(self):
        chance = random.Random(1)
        for _ in range(200):
            memory = bytearray(chance.randbytes(ctypes.sizeof(sensors.CoreTempSharedDataEx)))
            struct.pack_into("<II", memory, sensors.CoreTempSharedDataEx.uiCoreCnt.offset, 8, 2)
            said = sensors.CoreTemp.parse(bytes(memory))
            self.assertTrue(said["ok"])
            json.dumps(said, allow_nan=False)

    def test_closed_and_frozen(self):
        source = sensors.CoreTemp()
        with mock.patch.object(source, "_raw", return_value=None):
            self.assertFalse(source.read()["ok"])
        with (
            mock.patch.object(source, "_raw", return_value=shared()),
            mock.patch.object(sensors.time, "monotonic") as clock,
        ):
            clock.return_value = 1000.0
            self.assertTrue(source.read()["ok"])
            clock.return_value = 1000.0 + source.STALE_AFTER_S + 1
            self.assertIn("has not updated", source.read()["reason"])


class HardwareReaderTest(unittest.TestCase):
    """What hardware.py makes of the reader's list."""

    def test_same_form_as_core_temp(self):
        cpu = hardware.cpu(reader_data())
        self.assertEqual((cpu["temps"], cpu["loads"]), ([50.0, 55.0], [30, None]))
        self.assertEqual((cpu["tjmax"], cpu["power"]), (100.0, 65.0))
        self.assertEqual(cpu["source"], hardware.SRC_READER)
        self.assertEqual(set(core_temp()) - set(cpu), {"struct_version"})

    def test_without_the_driver_nothing_is_made_up(self):
        for data in (reader_data(driver=None), reader_data(temp=None)):
            cpu = hardware.cpu(data)
            self.assertEqual((cpu["ok"], cpu["temp"], cpu["power"]), (False, None, None))
            self.assertEqual(cpu["loads"], [30, None])  # Windows' own, and they stay
        names = [row["name"] for row in hardware.extras(reader_data(driver=None), {}, [])]
        self.assertNotIn("CPU Package", names)

    def test_board_sensors_are_listed(self):
        rows = [
            (row["name"], row["unit"])
            for row in hardware.extras(reader_data(), {}, [])
            if row["hardware_type"] == "SuperIO"
        ]
        self.assertEqual(rows, [("Fan #1", "RPM"), ("Temperature #3", "°C")])


class ReaderMemoryTest(unittest.TestCase):
    """The memory that the sensor reader shares, which any program of this user could write."""

    GOOD = {
        "library": "L",
        "driver": "PawnIO",
        "hardware": [
            {
                "id": "/lpc/chip/0",
                "name": "Board chip",
                "type": "SuperIO",
                "sensors": [["/lpc/chip/0/fan/0", "Fan #1", "Fan", 1500.5]],
            }
        ],
    }

    def setUp(self):
        self.reader = sensors.HardwareReader()
        self.reader.MAPPING = f"Local\\ThisIsWarm-test-{os.getpid()}"
        self.memory = None

    def tearDown(self):
        if self.memory:
            self.memory.close()

    def read(self, raw: bytes, *, size: int | None = None, **header) -> dict:
        """What the program says when the reader's memory holds this.

        header: what is different from a right header.
        """
        if self.memory:
            self.memory.close()
        size = size or self.reader.CAPACITY
        self.memory = mmap.mmap(-1, size, tagname=self.reader.MAPPING)
        values = {
            "magic": self.reader.MAGIC,
            "sequence": 2,
            "written_ms": int(time.time() * 1000),
            "length": len(raw),
        }
        head = self.reader.HEADER.pack(*(values | header).values())
        self.memory[: len(head) + len(raw)] = head + raw
        return self.reader.read()

    def sensors_of(self, values: str) -> list:
        """The rows of sensors, when the reader wrote this JSON as the sensors of a part."""
        raw = json.dumps(self.GOOD | {"hardware": [self.GOOD["hardware"][0] | {"sensors": 0}]})
        said = self.read(raw.replace('"sensors": 0', f'"sensors": {values}').encode())
        self.assertTrue(said["ok"], said)
        json.dumps(said, allow_nan=False, ensure_ascii=False).encode("utf-8")
        return said["hardware"][0]["sensors"]

    def test_a_right_one(self):
        said = self.read(json.dumps(self.GOOD).encode())
        self.assertEqual((said["ok"], said["driver"]), (True, "PawnIO"))
        self.assertEqual(said["hardware"], [self.GOOD["hardware"][0] | {"parent": None}])

    def test_no_reader(self):
        self.assertEqual(self.reader.read()["reason"], "the sensor reader is not running")

    def test_a_number_that_is_none_is_not_a_reading(self):
        for wrong in ("NaN", "Infinity", "-Infinity", "1e999", "9" * 400, "true", '"5"', "[1]"):
            with self.subTest(wrong[:12]):
                rows = self.sensors_of(f'[["/a/fan/0", "Fan #1", "Fan", {wrong}]]')
                self.assertEqual(rows, [["/a/fan/0", "Fan #1", "Fan", None]])

    def test_a_text_can_always_be_sent(self):
        rows = self.sensors_of(r'[["/a/fan/0", "half \ud83d", 5, 1]]')
        self.assertEqual(rows, [["/a/fan/0", "half ?", "5", 1]])
        long = self.sensors_of(f'[["/a/fan/0", "{"x" * 5000}", "Fan", 1]]')
        self.assertEqual(len(long[0][1]), self.reader.LONGEST_TEXT)

    def test_what_cannot_be_understood_is_said(self):
        part = self.GOOD["hardware"][0]
        wrong = {
            "not JSON": b"{",
            "not UTF-8": b'{"library": "\xff\xfe"}',
            "too deep": b"[" * 100_000,
            "a list": b"[]",
            "nothing in it": b"{}",
            "no list of parts": json.dumps(self.GOOD | {"hardware": 5}).encode(),
            "a part is a text": json.dumps(self.GOOD | {"hardware": ["x"]}).encode(),
            "a part without a type": json.dumps(self.GOOD | {"hardware": [{"id": "/a"}]}).encode(),
            "a short sensor": json.dumps(
                self.GOOD | {"hardware": [part | {"sensors": [["/a", "Fan"]]}]}
            ).encode(),
        }
        for name, raw in wrong.items():
            with self.subTest(name):
                reason = self.read(raw)["reason"]
                self.assertEqual(reason, "the sensor reader's data cannot be understood")

    def test_a_strange_header(self):
        raw = json.dumps(self.GOOD).encode()
        now_ms = int(time.time() * 1000)
        for header, reason in (
            ({"length": -1}, "is busy"),
            ({"length": 2**31 - 1}, "is busy"),
            ({"length": self.reader.CAPACITY}, "is busy"),
            ({"magic": 1}, "is busy"),
            ({"sequence": 3}, "is busy"),
            ({"sequence": 0}, "is still starting"),
            ({"written_ms": now_ms - 60_000}, "has not updated its data for 60 s"),
            ({"written_ms": now_ms + 60_000}, "a time in the future"),
            ({"written_ms": 2**63 - 1}, "a time in the future"),
            ({"written_ms": -(2**63)}, "has not updated"),
        ):
            with self.subTest(header), mock.patch.object(sensors.time, "sleep"):
                self.assertIn(reason, self.read(raw, **header)["reason"])

    def test_memory_that_is_too_small_is_not_read_past_its_end(self):
        said = self.read(b"{}", size=4096)
        self.assertEqual(said["reason"], "the sensor reader's data cannot be opened")


class WindowsTest(unittest.TestCase):
    def test_the_layout_of_a_process(self):
        """The places that Windows gives these values, on every 64-bit version."""
        places = {
            "created": 0x20,
            "name_bytes": 0x38,
            "name_at": 0x40,
            "pid": 0x50,
            "handles": 0x60,
            "working_set": 0x90,
            "read": 0xE8,
        }
        for name, place in places.items():
            self.assertEqual(getattr(sensors._ProcessInfo, name).offset, place, name)

    def test_this_process_is_in_the_list(self):
        mine = [row for row in sensors.Processes().scan() if row.pid == os.getpid()]
        self.assertEqual(len(mine), 1)
        self.assertIn("py", mine[0].name.lower())
        self.assertGreater(mine[0].working_set, sensors.MB)

    def test_the_name_of_a_disk(self):
        about = bytearray(60)
        struct.pack_into("<II", about, 12, 36, 44)  # where the maker and the model begin
        struct.pack_into("<I", about, 28, 17)
        about[36:44] = b"MAKER  \0"
        about[44:60] = b"MODEL 1000      "  # up to the end, with no zero byte after it
        self.assertEqual(
            sensors.Disks._name_and_bus(bytes(about)), {"bus": "NVMe", "name": "MAKER MODEL 1000"}
        )
        self.assertEqual(sensors.Disks._name_and_bus(b""), {})


class OwnTest(Base):
    """Sensors that another program writes into files: thisiswarm/own.py."""

    def setUp(self):
        super().setUp()
        self.folder = self.db.parent / own.FOLDER
        self.folder.mkdir()
        self.own = own.Own(self.folder)

    def put(self, name: str, text: str | bytes, age: float = 0.0) -> dict[str, dict]:
        """Writes a file that is so many seconds old, and gives all the sensors by their key."""
        path = self.folder / name
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        written = path.stat()
        os.utime(path, (written.st_atime, written.st_mtime - age))
        return {sensor["key"]: sensor for sensor in self.own.read()}

    def test_a_number_in_a_file_is_a_sensor(self):
        room = self.put("room.txt", "23.45\n")["/own/room"]
        self.assertEqual((room["name"], room["type"]), ("room", "Temperature"))
        self.assertEqual((room["value"], room["unit"]), (23.4, "°C"))
        found = self.put("pump.json", '{"name": "Water pump", "type": "Fan", "value": 2150.4}')
        pump = found["/own/pump"]
        self.assertEqual((pump["name"], pump["unit"], pump["value"]), ("Water pump", "RPM", 2150))
        self.assertIsNone(self.put("pump.json", '{"value": null}')["/own/pump"]["value"])
        shell = self.put("shell.txt", "23.4\r\n".encode("utf-16"))["/own/shell"]
        self.assertEqual(shell["value"], 23.4)

    def test_an_old_file_does_not_answer(self):
        self.assertIsNone(self.put("room.txt", "23", age=301)["/own/room"]["value"])
        slow = self.put("slow.json", '{"value": 23, "good_for": 3600}', age=301)["/own/slow"]
        self.assertEqual(slow["value"], 23)

    def test_mistakes_are_said_and_not_shown(self):
        bad = {
            "a.txt": "warm",
            "b.txt": "nan",
            "c.json": "{",
            "d.json": '{"value": true}',
            "e.json": '{"value": 1, "type": "Mood"}',
            "f.json": '{"value": 1, "run": "calc.exe"}',
            "g.json": "[1]",
            "h.json": '{"value": 1, "name": ""}',
            "i.json": '{"value": 1, "good_for": 0}',
            "j.txt": "1" * 2001,
            "k.txt": b"\xff\xfe",
            "l.json": '{"value": 1, "type": ["Fan"]}',
            "m.json": f'{{"value": {"9" * 400}}}',
            "n.json": "[" * 1900,
        }
        for name, text in bad.items():
            with self.assertLogs("thisiswarm.own", "WARNING") as log:
                self.assertEqual(self.put(name, text), {}, name)
                self.own.read()  # said once, and not every second
            self.assertIn(name, log.output[0])
            self.assertEqual(len(log.output), 1)
            (self.folder / name).unlink()
        self.assertEqual(self.put("Not A Name.txt", "1"), {})

    def test_a_file_in_the_middle_of_writing_keeps_its_last_reading(self):
        self.put("room.json", '{"value": 23}')
        self.assertEqual(self.put("room.json", '{"val')["/own/room"]["value"], 23)

    def test_no_folder_and_too_many_files(self):
        self.assertEqual(own.Own(self.folder / "none").read(), [])
        for i in range(own.MOST_FILES + 5):
            found = self.put(f"s{i}.txt", "1")
        self.assertEqual(len(found), own.MOST_FILES)

    def service_with_a_rule(self) -> Service:
        """The program, with an alert for the sensor "room"."""
        rule = {"id": "hot_room", "title": "The room is hot", "metric": "own:room"}
        self.cfg["alerts"] = [rule | {"above": 30, "for_seconds": 0}]
        service = Service(self.cfg, self.db, None)
        service.store = self.store
        engine = alerts.AlertEngine(self.cfg, self.store, "http://127.0.0.1/", None)
        service.collector = Collector(self.cfg, self.store, engine)
        return service

    def test_it_is_in_the_list_the_history_and_the_alerts(self):
        service = self.service_with_a_rule()
        self.put("room.json", '{"name": "The room", "value": 31}')
        self.put("damp.json", '{"name": "Humidity", "type": "Level", "value": 44}')
        self.put("pump.json", '{"name": "Water pump", "type": "Fan", "value": 2150}')
        with mock.patch("thisiswarm.alerts.toast", return_value={"ok": True, "detail": ""}):
            for _ in range(2):
                service.collector._sample(GONE, IDLE, GONE, [], [], lambda: GONE)
        self.store.flush()
        self.store._close_minute()

        def ask(tool: str) -> dict:
            return getattr(service, mcp.TOOLS[tool][1])({})

        heat = [row for row in ask("get_heat")["sensors"] if row["group"] == "own"]
        self.assertEqual([(row["id"], row["name"]) for row in heat], [("own_room", "The room")])
        rows = [
            ["/own/damp", "Humidity", "Level", 44],
            ["/own/pump", "Water pump", "Fan", 2150],
            ["/own/room", "The room", "Temperature", 31.0],
        ]
        self.assertEqual([row[:4] for row in ask("get_sensors")["own"]["rows"]], rows)
        # The name of a sensor of one's own may be private, so the report leaves it out.
        self.assertNotIn("room", json.dumps(service.hardware_report()))
        self.assertIn("own_room", json.dumps(service.hardware_report({"own": True})))
        said = [(row["title"], row["worst"], row["unit"]) for row in ask("get_alerts")["alerts"]]
        self.assertEqual(said, [("The room is hot", 31.0, "°C")])


if __name__ == "__main__":
    unittest.main()
