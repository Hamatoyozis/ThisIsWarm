"""Every kind of PC in tests/machines goes through the whole program.

The collector, the history, the list of sensors, the data of the page, and the report.

A machine is a hardware report ("warm report") with an "expected" part. To add a PC: save its report
here, and write what is right for it.
"""
import copy
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT

from thisiswarm import config, hardware, report
from thisiswarm.collector import Collector
from thisiswarm.service import Service
from thisiswarm.store import Store, now_ms

MACHINES = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))
    for path in sorted((ROOT / "tests" / "machines").glob("*.json"))
}


class Machine:
    """The program as it runs on that PC, with a history of a few seconds."""

    def __init__(self, data: dict, samples: int = 1) -> None:
        self.dir = tempfile.TemporaryDirectory()
        cfg = copy.deepcopy(config.DEFAULTS) | {"language": "en"}
        db = Path(self.dir.name) / "t.db"
        self.store = Store(db)
        pc = data["pc"]
        bios = {"BaseBoardManufacturer": pc["maker"], "BaseBoardProduct": pc["board"]}
        self.service = Service(cfg, db, None, self.store, hardware.pc(pc["kind"], bios))
        self.collector = Collector(cfg, self.store, mock.Mock(active={}))
        self.service.collector = self.collector
        readings = report.replay(data)
        now = now_ms()
        for seconds_ago in reversed(range(samples)):
            then = now - seconds_ago * 1000
            with mock.patch("thisiswarm.collector.now_ms", return_value=then):
                self.collector._sample(**readings)
        self.store.flush()

    def __enter__(self) -> "Machine":
        return self

    def __exit__(self, *_: object) -> None:
        self.store.close()
        self.dir.cleanup()


class MachinesTest(unittest.TestCase):
    def test_enough_kinds(self):
        self.assertGreaterEqual(len(MACHINES), 5)
        for data in MACHINES.values():
            self.assertTrue(data["title"])
            self.assertTrue(data["origin"])  # says whether the readings are real

    def test_each_machine(self):
        for name, data in MACHINES.items():
            with self.subTest(name), Machine(data, samples=3) as machine:
                want = data["expected"]
                page = machine.service.dashboard({"minutes": 5})
                self.check_cpu(want, page["current"]["cpu"], machine.collector.live["cpu"])
                self.check_cards_and_pc(want, page["current"])
                self.check_heat(want, page)
                self.check_every_sensor(want, page["current"])
                self.check_what_is_missing(page["current"])
                self.check_answers(machine.service, page["current"]["sensors"]["available"])

    def check_cpu(self, want: dict, shown: dict, live: dict) -> None:
        for key, value in want["cpu"].items():
            self.assertEqual(len(live["names"]) if key == "cores" else live[key], value, key)
        for part in ("temps", "loads", "clocks", "labels"):
            self.assertEqual(len(live[part]), len(live["names"]), part)
        self.assertTrue(shown["name"])
        self.assertEqual(shown["temp_max"]["value"], want["cpu"]["temp"])
        self.assertEqual(shown["temp_max"]["available"], want["cpu"]["temp"] is not None)
        rows = shown["cores"]["rows"]
        self.assertEqual(len(rows), want["cpu"]["cores"])
        self.assertTrue(any(row["load"] is not None for row in rows))

    def check_cards_and_pc(self, want: dict, current: dict) -> None:
        """The main card is the first one."""
        cards = [[card["name"], card["temp"], card["integrated"]] for card in current["gpus"]]
        self.assertEqual(cards, want["cards"])
        self.assertEqual(current["gpu"]["name"], want["cards"][0][0] if want["cards"] else None)
        self.assertEqual(current["pc"]["picture"], want["picture"])
        self.assertEqual(current["pc"]["missing"], want["missing"])
        self.assertEqual(bool(current["pc"]["message"]), want["missing"] is not None)

    def check_heat(self, want: dict, page: dict) -> None:
        """Every id once, each with a reading now, and nothing that this PC does not have."""
        listed = page["heat"]["sensors"]
        ids = [sensor["id"] for sensor in listed]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertLessEqual(set(want.get("ids", [])), set(ids))
        self.assertEqual(set(want.get("without", [])) & set(ids), set())
        self.assertEqual([i for i in ids if page["heat_now"].get(i) is None], [])
        # the file of the made-up board has six names that are not certain
        uses_board_file = page["current"]["pc"]["board_file"] and want["missing"] is None
        uncertain = want.get("uncertain", 6 if uses_board_file else 0)
        self.assertEqual(sum(not sensor["name_is_certain"] for sensor in listed), uncertain)

    def check_every_sensor(self, want: dict, current: dict) -> None:
        table = current["sensors"]
        rows = [dict(zip(table["columns"], row)) for row in table["rows"]]
        self.assertEqual(len({row["key"] for row in rows}), len(rows))
        if "fans" in want:
            self.assertEqual(sum(row["type"] == "Fan" for row in rows), want["fans"])

    def check_what_is_missing(self, current: dict) -> None:
        """Whatever is not measured is null with a reason, never a zero."""
        for part, name in (
            ("cpu", "package_power"),
            ("cpu", "temp_avg"),
            ("gpu", "temp"),
            ("gpu", "power"),
        ):
            cell = current[part][name]
            if not cell["available"]:
                self.assertIsNone(cell["value"], name)
                self.assertTrue(cell["reason"], name)

    def check_answers(self, service: Service, has_sensors: bool) -> None:
        """They can be sent: JSON has no NaN and no infinity."""
        answers = [service.status(), service.heat_report({"minutes": 5})]
        if has_sensors:
            answers.append(service.sensors())
        json.dumps(answers, allow_nan=False)

    def test_a_report_of_a_report_is_the_same(self):
        for name, data in MACHINES.items():
            with self.subTest(name), Machine(data) as machine:
                again = json.loads(report.text(machine.service.hardware_report()))
                for part in ("pc", "nvidia", "windows", "disks"):
                    self.assertEqual(again[part], data[part], part)
                self.assertEqual(again["reader"].get("hardware"), data["reader"].get("hardware"))


def xeon(number: int, coolest: float) -> dict:
    """A processor with two cores, as the sensor reader gives it."""
    key = f"/intelcpu/{number}"
    rows = [[f"{key}/power/0", "CPU Package", "Power", 50.0]]
    for n in range(2):
        name = f"CPU Core #{n + 1}"
        rows.append([f"{key}/temperature/{n}", name, "Temperature", coolest + n])
        rows.append([f"{key}/load/{n}", name, "Load", 10.0 * n])
    return {"id": key, "name": "Xeon", "type": "Cpu", "sensors": rows}


class HardwareTest(unittest.TestCase):
    def test_main_card_stays_and_can_be_chosen(self):
        inside = {"id": "/a", "name": "Inside", "integrated": True, "mem_total_mb": 30000}
        small = {"id": "/b", "name": "Small", "integrated": False, "mem_total_mb": 4000}
        big = {"id": "/c", "name": "Big", "integrated": False, "mem_total_mb": 8000}
        cards = [inside, small, big]
        main = hardware.MainCard()
        self.assertEqual(main.order(cards), [big, inside, small])
        small["mem_total_mb"] = 16000  # the same cards: the choice stays
        self.assertEqual(main.order(cards)[0]["name"], "Big")
        self.assertEqual(hardware.MainCard("small").order(cards)[0]["name"], "Small")
        self.assertEqual(main.order([]), [])

    def test_a_card_that_does_not_answer_keeps_its_place(self):
        """Its history does not go on with the readings of another card."""
        inside = {"id": "/a", "name": "Inside", "integrated": True, "mem_total_mb": 30000}
        big = {"id": "/c", "name": "NVIDIA Big", "integrated": False, "mem_total_mb": 8000}
        main = hardware.MainCard()
        self.assertEqual(main.order([inside, {**big, "temp": 60}])[0]["temp"], 60)
        silent, other = main.order([inside])
        self.assertEqual((silent["name"], silent["temp"], silent["silent"]), (big["name"], None, 1))
        self.assertEqual(other, inside)
        self.assertEqual(main.order([inside, big])[0], big)
        # the same card, as another source calls it
        renamed = {**big, "id": "/d", "name": "Big"}
        self.assertEqual(main.order([inside, renamed]), [renamed, inside])
        self.assertEqual(hardware.MainCard().order([inside]), [inside])

        data = copy.deepcopy(MACHINES["ryzen-two-cards"])
        with Machine(data) as machine:
            before = machine.service.current()
            parts = data["reader"]["hardware"]
            parts[:] = [part for part in parts if part["type"] != "GpuNvidia"]
            data["nvidia"] = {"ok": False, "reason": "the driver restarts"}
            machine.collector._sample(**report.replay(data))
            now = machine.service.current()
            gone = [card["name"] for card in now["gpus"]]
            self.assertEqual(gone, [card["name"] for card in before["gpus"]])
            self.assertFalse(now["gpu"]["temp"]["available"])
            self.assertIn("does not answer now", now["gpu"]["temp"]["reason"])
            self.assertEqual(now["gpus"][1]["temp"], before["gpus"][1]["temp"])
            seen = machine.service.history({"metrics": "gpu_temp", "minutes": 5})
            self.assertEqual(seen["metrics"]["gpu_temp"]["min"], before["gpu"]["temp"]["value"])
            self.assertNotIn("graphics_cards", seen)
            self.assertIn("gpu", [row["id"] for row in machine.service.heat_report()["sensors"]])

    def test_another_main_card_is_told(self):
        data = MACHINES["ryzen-two-cards"]
        with Machine(data) as machine:
            first, second = [card["name"] for card in machine.service.current()["gpus"]]
            machine.collector.main_card = hardware.MainCard(second)
            machine.collector._sample(**report.replay(data))
            time.sleep(0.005)  # an answer ends just before the moment of the question
            seen = machine.service.history({"metrics": "gpu_temp", "minutes": 5})
            names = [hardware.card_model(name) for name in (first, second)]
            self.assertEqual([card["name"] for card in seen["graphics_cards"]], names)
            self.assertIn("more than one card", seen["graphics_cards_note"])
            only_cpu = machine.service.history({"metrics": "cpu_temp_max", "minutes": 5})
            self.assertNotIn("graphics_cards", only_cpu)

    def test_every_row_of_a_second_card_has_its_own_key(self):
        """Also when the reader has the card's power, and only the driver has its temperature."""
        key = "/gpu-nvidia/1"
        power = [f"{key}/power/0", "GPU Package", "Power", 20.0]
        part = {"id": key, "name": "NVIDIA B", "type": "GpuNvidia", "sensors": [power]}
        data = {"ok": True, "driver": "x", "hardware": [part]}
        found = hardware.cards(data, {"cards": [{"index": 1, "name": "B", "temp": 50.0}]})
        rows = hardware.extras(data, {}, [{"keys": {}}, *found])
        keys = {row["type"]: row["key"] for row in rows}
        self.assertEqual(keys, {"Temperature": f"{key}/temperature/0", "Power": f"{key}/power/0"})

    def test_two_processors_are_one(self):
        data = {"ok": True, "driver": "x", "hardware": [xeon(0, 40.0), xeon(1, 60.0)]}
        cpu = hardware.cpu(data)
        self.assertEqual(cpu["name"], "2 × Xeon")
        self.assertEqual(cpu["temps"], [40.0, 41.0, 60.0, 61.0])
        self.assertEqual(cpu["loads"], [0, 10, 0, 10])
        self.assertEqual((cpu["temp"], cpu["power"]), (61.0, 100.0))

    def test_disk_temperature_from_the_reader_when_windows_has_none(self):
        about = {"index": 0, "name": "ST4000 X", "bus": "SATA", "warning": None, "critical": None}
        disks = [about | {"temp": None, "reason": "no"}]
        row = ["/hdd/0/temperature/0", "Temperature", "Temperature", 38.0]
        part = {"type": "Storage", "name": "ST4000 X", "sensors": [row]}
        filled = hardware.fill_disks(disks, {"ok": True, "hardware": [part]})
        self.assertEqual(filled[0]["temp"], 38.0)
        self.assertIsNone(hardware.fill_disks(disks, {"ok": False})[0]["temp"])

    def test_the_names_of_the_library_are_known(self):
        for kind, name, want in (
            ("Fan", "Fan #3", (None, "Fan 3")),
            ("Fan", "CPU Fan", (None, "CPU fan")),
            ("Fan", "AIO Pump", (None, "Cooling pump")),
            ("Fan", "System Fan #2 / Pump", (None, "Case fan 2")),
            ("Temperature", "VRM MOS", ("vrm", "CPU voltage regulators")),
            ("Temperature", "System #2", ("sys2", "Motherboard 2")),
            ("Temperature", "Temperature #3", (None, None)),
            ("Load", "CPU Fan", (None, None)),
        ):
            self.assertEqual(hardware.known_name(kind, name), want, name)

    def test_kind_of_pc(self):
        for role, bios, kind in (
            (1, {}, "desktop"),
            (2, {}, "laptop"),
            (8, {}, "laptop"),
            (2, {"SystemProductName": "VMware7,1"}, "virtual"),
            (1, {"SystemManufacturer": "QEMU"}, "virtual"),
        ):
            self.assertEqual(hardware.pc("auto", bios, role)["kind"], kind)
        self.assertEqual(hardware.pc("laptop", {}, 1)["picture"], "laptop")


class BoardTest(unittest.TestCase):
    """The files of motherboards, which people write by hand."""

    KEY = "/lpc/a/0/temperature/0"
    GOOD = {
        "boards": ["X-1"],
        "source": "the manual, page 4",
        "certain": True,
        "sensors": {KEY: {"id": "vrm", "name": {"en": "x"}}},
    }

    def test_every_board_file_is_right(self):
        for path in hardware.BOARDS.glob("*.json"):
            with self.subTest(path.name):
                hardware.check_board(json.loads(path.read_text(encoding="utf-8")))

    def wrong_sensors(self) -> list[dict]:
        sensor = self.GOOD["sensors"][self.KEY]
        changes = (
            {"id": "gpu"},  # taken by the program
            {"id": 5},
            {"id": None},
            {"name": "x"},
            {"name": {"es": "x"}},
            {"name": {"en": 5}},
            {"short": "x"},
            {"place": ["x"]},
            {"label": 5},
            {"at": [0.5]},
            {"at": [0.5, True]},
            {"at": [0.5, float("nan")]},
            {"color": "red"},
        )
        return [
            {},
            [sensor],
            {"/lpc/a": sensor},
            {self.KEY: "x"},
            {self.KEY: sensor, "/lpc/a/0/temperature/1": sensor},  # the same id twice
            *({self.KEY: sensor | change} for change in changes),
        ]

    def test_mistakes_are_explained(self):
        hardware.check_board(self.GOOD)
        wrong = [
            [],
            *(self.GOOD | {"sensors": sensors} for sensors in self.wrong_sensors()),
            *(self.GOOD | {"boards": boards} for boards in ("X-1", [], [5])),
            *(self.GOOD | {"source": source} for source in ("x", 5, None)),
            self.GOOD | {"certain": "yes"},
            self.GOOD | {"note": "x"},
            self.GOOD | {"model": 5},
        ]
        for board in wrong:
            with self.subTest(str(board)[:200]), self.assertRaises(hardware.BoardError):
                hardware.check_board(board)

    def test_a_damaged_file_does_not_hide_the_others(self):
        with tempfile.TemporaryDirectory() as folder:
            damaged = {
                "a.json": b"{",
                "b.json": b'{"boards": ["\xff"]}',
                "c.json": json.dumps(self.GOOD | {"note": "x"}).encode(),
                "d.json": b"[" * 100_000,
            }
            for name, raw in damaged.items():
                (Path(folder) / name).write_bytes(raw)
            (Path(folder) / "good.json").write_text(json.dumps(self.GOOD), encoding="utf-8-sig")
            with (
                mock.patch.object(hardware, "BOARDS", Path(folder)),
                self.assertLogs("thisiswarm.hardware", "WARNING") as log,
            ):
                self.assertEqual(hardware.board("x-1 "), self.GOOD)
        self.assertEqual(len(log.output), len(damaged))


class ReportTest(unittest.TestCase):
    def test_nothing_private(self):
        path = r"\\?\pci#ven_8086&dev_46a6#3&11583659&0&10#{5b45201d-f2f2-4f3b-85bb-30ff1f953599}"
        data = {
            "name": "Alex's drive",
            "path": path,
            "mac": "00-1A" + "-2B-3C-4D-5E",
            "list": ["alex" + "@" + "example.com", 5, None],
        }
        text = json.dumps(report.clean(data, ["alex"]))
        for bad in ("alex", "Alex", "11583659", "5b45201d", "2B-3C", "example"):
            self.assertNotIn(bad, text)

    def test_the_path_of_a_device_is_not_in_a_key(self):
        key = r"/gpu-intel-integrated/\\?\pci#ven_8086&dev_46a6#3&11583659&0&10"
        row = [f"{key}/load/0", "D3D 3D", "Load", 1.0]
        card = {"id": key, "name": "UHD", "type": "GpuIntel", "parent": None, "sensors": [row]}
        short = report._short_keys([card])[0]
        self.assertEqual(short["id"], "/gpu-intel-integrated/0")
        self.assertEqual(short["sensors"][0][0], "/gpu-intel-integrated/0/load/0")


if __name__ == "__main__":
    unittest.main()
