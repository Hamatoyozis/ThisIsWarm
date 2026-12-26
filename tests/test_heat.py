"""The list of temperatures, their changes, and measurements."""
import unittest

from helpers import BOARD, Base, sample

from thisiswarm import heat
from thisiswarm.store import DAY, MINUTE, now_ms


class HeatTest(Base):
    """Two cores, one motherboard input and the GPU, with a load that is known."""

    def setUp(self):
        super().setUp()
        self.service.heat = heat.Heat(self.cfg, BOARD)
        self.end = now_ms() // MINUTE * MINUTE

    def feed(self, start, end, core, board, watts, step=2000):
        extra = {
            "key": "/lpc/it8688e/0/temperature/4",
            "name": "Temperature #5",
            "type": "Temperature",
            "unit": "°C",
            "hardware": "ITE",
            "hardware_type": "SuperIO",
        }
        for ts in range(start, end, step):
            self.store.add(
                sample(
                    ts,
                    core,
                    cpu_power=watts,
                    gpu_power=20.0,
                    gpu_temp=40.0,
                    extras=[{**extra, "value": board}],
                )
            )

    def test_order_names_and_places(self):
        self.feed(self.end - MINUTE, self.end, 50.0, 45, 60.0)
        rows = self.service.heat_report({"minutes": 5})["sensors"]
        self.assertEqual([x["id"] for x in rows], ["c0", "c1", "vrm", "gpu"])
        self.assertEqual((rows[2]["name_is_certain"], rows[0]["name_is_certain"]), (False, True))
        # nothing is known about the inputs of another board
        self.service.heat = heat.Heat(self.cfg)
        row = self.service.heat_report({"minutes": 5})["sensors"][2]
        self.assertEqual((row["name"], row["place"]), ("Temperature #5", None))

    def test_heavier_load_is_not_a_change(self):
        self.feed(self.end - 180 * MINUTE, self.end - 90 * MINUTE, 50.0, 45, 60.0, 10_000)
        self.feed(self.end - 90 * MINUTE, self.end - 60 * MINUTE, 80.0, 45, 130.0, 10_000)
        self.feed(self.end - 60 * MINUTE, self.end, 80.0, 51, 130.0, 10_000)
        c = self.service.heat_report({"start": self.end - 60 * MINUTE, "end": self.end})
        change = {x["id"]: x["change_at_same_load"] for x in c["sensors"]}
        # the core is as hot as before at 130 W; the board is not
        self.assertEqual((change["c0"], change["vrm"]), (0.0, 6.0))

    def test_no_comparison_without_the_same_load(self):
        self.feed(self.end - 180 * MINUTE, self.end - 60 * MINUTE, 50.0, 45, 60.0, 10_000)
        self.feed(self.end - 60 * MINUTE, self.end, 80.0, 45, 130.0, 10_000)
        c = self.service.heat_report({"start": self.end - 60 * MINUTE, "end": self.end})
        self.assertFalse(c["comparison"]["available"])
        self.assertIsNone(c["sensors"][0]["change_at_same_load"])

    def test_measurement_before_during_and_end(self):
        t0 = now_ms() - 5 * MINUTE
        self.feed(t0 - MINUTE, t0, 50.0, 45, 60.0)
        self.store.execute("INSERT INTO jobs(name,note,started) VALUES ('m',NULL,?)", (t0,))
        self.store.open_jobs.add(1)
        self.store.fast_until = now_ms() + MINUTE
        self.feed(t0, t0 + 3 * MINUTE, 90.0, 45, 130.0)
        self.feed(t0 + 3 * MINUTE, now_ms(), 70.0, 46, 60.0)
        d = self.service.dashboard({"minutes": 60})
        self.assertEqual(
            (d["measuring"][0]["before"]["c0"], d["measurements"][0]["running"]), (50.0, True)
        )
        r = self.service.job_stop({"job": "m"})
        core, board = r["heat"]["sensors"]["c0"], r["heat"]["sensors"]["vrm"]
        self.assertEqual(
            [core[k] for k in ("before", "max", "end", "change", "at_end")],
            [50.0, 90.0, 70.0, 20.0, "up"],
        )
        # one degree is the sensor's own noise
        self.assertEqual((board["change"], board["at_end"]), (1.0, "same"))
        self.assertNotIn("series", r["heat"])
        kept = self.service.dashboard({"minutes": 60})["measurements"][0]["heat"]
        self.assertEqual(max(v for v in kept["series"]["values"]["c0"] if v), 90.0)

    def test_measurement_with_a_number_used_before_has_its_own_baseline(self):
        t0 = now_ms() - 6 * MINUTE
        self.feed(t0 - MINUTE, t0 + 2 * MINUTE, 50.0, 45, 60.0)
        self.feed(t0 + 2 * MINUTE, now_ms(), 80.0, 45, 130.0)
        self.store.execute(
            "INSERT INTO jobs(id,name,note,started) VALUES (1,'first',NULL,?)", (t0,)
        )
        self.assertEqual(
            self.service.dashboard({"minutes": 60})["measuring"][0]["before"]["c0"], 50.0
        )
        self.store.execute("DELETE FROM jobs WHERE id=1")
        self.store.execute(
            "INSERT INTO jobs(id,name,note,started) VALUES (1,'second',NULL,?)", (t0 + 4 * MINUTE,)
        )
        self.assertEqual(
            self.service.dashboard({"minutes": 60})["measuring"][0]["before"]["c0"], 80.0
        )

    def test_dense_temperatures_only_during_a_job(self):
        t0 = now_ms() - 60_000

        def count():
            return self.store.con.execute("SELECT count(*) FROM temps").fetchone()[0]

        self.feed(t0, t0 + 20_000, 50.0, 45, 60.0, 1000)
        self.store.flush()
        self.assertEqual(count(), 4)
        self.service.job_start({"name": "m"})
        self.feed(t0 + 20_000, t0 + 40_000, 50.0, 45, 60.0, 1000)
        self.store.flush()
        self.assertEqual(count(), 24)
        self.store.prune(self.cfg, now_ms() + 4 * DAY)
        self.assertEqual(count(), 0)

    def test_a_short_period_long_ago_is_answered_from_the_minutes(self):
        old = self.end - 5 * DAY
        self.feed(old, old + 30 * MINUTE, 50.0, 45, 60.0, 10_000)
        self.feed(self.end - 5 * MINUTE, self.end, 80.0, 45, 130.0, 10_000)
        self.store.flush()
        self.store.prune(self.cfg, self.end)  # keeps every sample for a few days only
        answer = self.service.heat_report({"start": old, "end": old + 30 * MINUTE})
        core = next(x for x in answer["sensors"] if x["id"] == "c0")
        self.assertEqual((core["min"], core["max"]), (50.0, 50.0))


if __name__ == "__main__":
    unittest.main()
