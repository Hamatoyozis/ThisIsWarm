"""What the answers say of a reading and of a job: where it comes from, and who ended it."""
import copy
import threading
import unittest
from unittest import mock

from helpers import Base
from test_machines import MACHINES, Machine

from thisiswarm import own, report
from thisiswarm.answers.common import DISK_SOURCE, GPU_SOURCE, SRC_DISKS, SRC_OWN
from thisiswarm.hardware import SRC_NVML, SRC_READER
from thisiswarm.service import RequestError
from thisiswarm.store import now_ms


class SourceTest(unittest.TestCase):
    """Every reading names the source that really gave it."""

    def sources(self, data: dict, own_files: dict | None = None) -> tuple[dict, dict, dict]:
        """key -> source: in get_current, in the history, and when the monitor is off."""
        with Machine(data) as machine:
            folder = machine.store.path.parent / own.FOLDER
            folder.mkdir(exist_ok=True)
            for name, content in (own_files or {}).items():
                (folder / name).write_text(content, encoding="utf-8")
            for later in (0, 60_000):  # a sensor gets into the history when its first minute ends
                with mock.patch("thisiswarm.collector.now_ms", return_value=now_ms() + later):
                    machine.collector._sample(**report.replay(data))
            machine.store.flush()
            sensors = machine.service.current()["sensors"]
            rows = [dict(zip(sensors["columns"], row)) for row in sensors["rows"]]
            now = {row["key"]: row["source"] for row in rows}
            stored = self.stored(machine, now)
            machine.service.collector = None
            return now, stored, self.stored(machine, now)

    @staticmethod
    def stored(machine: Machine, keys: dict) -> dict:
        return {key: machine.service.sensors({"key": key})["source"] for key in keys}

    def test_a_second_card_a_fifth_disk_and_a_file(self):
        now, stored, _ = self.sources(MACHINES["workstation-two-nvidia"], {"room.txt": "23.4"})
        self.assertEqual(now, stored)
        self.assertEqual(now["/own/room"], SRC_OWN)
        self.assertEqual(now["/disk/4/temperature"], SRC_DISKS)
        self.assertEqual(now["/gpu-nvidia/1/temperature/0"], SRC_NVML)
        self.assertEqual(now["/gpu-nvidia/1/power/0"], SRC_NVML)
        self.assertEqual(now["/gpu-nvidia/1/voltage/0"], SRC_READER)

    def test_a_disk_that_the_reader_measured(self):
        data = copy.deepcopy(MACHINES["workstation-two-nvidia"])
        data["disks"][4]["source"] = SRC_READER
        data["disks"][0]["source"] = SRC_READER
        now, stored, _ = self.sources(data)
        self.assertEqual(now["/disk/4/temperature"], SRC_READER)
        self.assertEqual(stored["/disk/4/temperature"], SRC_READER)
        with Machine(data) as machine:
            metrics = machine.service.history({"metrics": ["disk0_temp", "disk1_temp"]})["metrics"]
        self.assertEqual(metrics["disk0_temp"]["source"], SRC_READER)
        self.assertEqual(metrics["disk1_temp"]["source"], SRC_DISKS)

    def test_both_possible_sources_are_named_while_the_monitor_is_off(self):
        _, _, when_off = self.sources(MACHINES["workstation-two-nvidia"])
        self.assertEqual(when_off["/gpu-nvidia/1/temperature/0"], GPU_SOURCE)
        self.assertEqual(when_off["/disk/4/temperature"], DISK_SOURCE)


class JobTest(Base):
    def test_only_one_of_two_stops_ends_the_job(self):
        started = self.service.job_start({"name": "build"})
        together = threading.Barrier(2, timeout=10)

        def summary(*_: object) -> dict:
            together.wait()
            return {}

        results = []

        def stop() -> None:
            try:
                results.append(self.service.job_stop({"job": "build"}))
            except RequestError as e:
                results.append(str(e))

        with mock.patch.object(self.service, "_summary", side_effect=summary):
            threads = [threading.Thread(target=stop) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(15)
        reports = [result for result in results if isinstance(result, dict)]
        errors = [result for result in results if isinstance(result, str)]
        self.assertEqual((len(reports), len(errors)), (1, 1), results)
        self.assertEqual(reports[0]["id"], started["id"])
        self.assertIn("was just ended", errors[0])
        self.assertNotIn(started["id"], self.store.open_jobs)

    def test_the_store_opens_and_ends_a_job_once(self):
        job = self.store.open_job("build", None, 1000)
        self.assertIsNone(self.store.open_job("build", None, 1001))
        self.assertIn(job, self.store.open_jobs)
        self.assertTrue(self.store.end_job(job, 2000, {}))
        self.assertFalse(self.store.end_job(job, 3000, {"other": 1}))
        row = self.store.con.execute("SELECT ended, summary FROM jobs").fetchone()
        self.assertEqual(tuple(row), (2000, "{}"))
        self.assertNotEqual(self.store.open_job("build", None, 4000), None)

    def test_a_name_that_is_taken_or_looks_like_an_id(self):
        self.service.job_start({"name": "build"})
        for name, expected in (("build", "already running"), ("12", "not only digits")):
            with self.assertRaisesRegex(RequestError, expected):
                self.service.job_start({"name": name})
        with self.assertRaisesRegex(RequestError, "no job has the id or name"):
            self.service.job_stop({"job": "9" * 30})


class MuteTest(Base):
    def test_the_note_fits_what_happened(self):
        muted = self.service.mute({"minutes": 5})
        self.assertIsNotNone(muted["notifications_muted_until"])
        self.assertIn("still written to the log", muted["note"])
        again = self.service.mute({"minutes": 0})
        self.assertIsNone(again["notifications_muted_until"])
        self.assertEqual(again["note"], "notifications are shown again")
        self.cfg["notifications"] = False
        self.assertIn("config.json", self.service.mute({"minutes": 0})["note"])

    def test_every_action_says_what_cannot_be_done_while_the_monitor_is_off(self):
        self.service.store = None
        for ask, args, expected in (
            (self.service.mute, {"minutes": 5}, "no notifications to mute"),
            (self.service.job_start, {"name": "x"}, "a job cannot be marked"),
            (self.service.job_stop, {"job": "x"}, "a job cannot be marked"),
            (self.service.finding_mark, {"id": 1}, "a finding cannot be marked"),
            (self.service.open_window, {"window": "storage"}, "no window is opened"),
            (self.service.close_program, {"program": "x"}, "whether to close a program"),
        ):
            with self.assertRaisesRegex(RequestError, expected):
                ask(args)


if __name__ == "__main__":
    unittest.main()
