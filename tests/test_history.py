"""What is kept, for how long, and what is answered from it."""
import json
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

from helpers import Base, sample

from thisiswarm import store
from thisiswarm.history import History
from thisiswarm.service import RequestError, Service
from thisiswarm.store import DAY, MINUTE, Store, StoreError, now_ms

VRM = {
    "key": "/lpc/chip/0/temperature/4",
    "name": "Temperature #5",
    "type": "Temperature",
    "unit": "°C",
    "hardware": "Chip",
    "hardware_type": "SuperIO",
}


class StoreTest(Base):
    def reopen(self):
        self.store = self.service.store = Store(self.db)
        return self.store

    def rows(self, sql, *args):
        with History(self.db) as r:
            return [dict(row) for row in r.con.execute(sql, args)]

    def test_long_and_short_periods_agree(self):
        end = now_ms() // MINUTE * MINUTE
        start = end - 7 * 60 * MINUTE
        hot = start + 200 * MINUTE + 14_000
        for ts in range(start, end + 30_000, 2000):
            self.store.add(sample(ts, 88.0 if ts == hot else 50.0))
        self.store.flush()
        with History(self.db) as r:
            long = r.stats(["cpu_temp_max"], start, end + 30_000)
            short = r.stats(["cpu_temp_max"], hot - 60_000, hot + 60_000)
            self.assertEqual(long["resolution"], "1 minute")
            self.assertEqual(short["resolution"], "every sample")
            # the minute that is not finished yet is counted too
            self.assertEqual(long["samples"], (end + 30_000 - start) // 2000)
            for answer in (long, short):
                metric = answer["metrics"]["cpu_temp_max"]
                self.assertEqual((metric["max"], metric["max_at"]), (88.0, hot))
            self.assertEqual([c["max"] for c in r.cores(start, end)], [88.0, 83.0])
            series = r.series(["cpu_temp_max"], start, end, 100)["rows"]
            self.assertLessEqual(len(series), 101)
            self.assertEqual(max(x["cpu_temp_max_max"] for x in series), 88.0)

    def test_first_hour_uses_every_sample(self):
        # the first minute is a partial one
        start = now_ms() // MINUTE * MINUTE - 3 * MINUTE + 20_000
        for ts in range(start, start + 2 * MINUTE, 2000):
            self.store.add(sample(ts))
        self.store.flush()
        with History(self.db) as r:
            answer = r.stats(["cpu_temp_max"], start - 50 * MINUTE, start + 2 * MINUTE)
            self.assertEqual(answer["resolution"], "every sample")

    def test_empty_metric_stays_empty(self):
        self.store.add(sample(now_ms(), 50.0))
        answer = self.service.history({"metrics": "gpu_temp", "minutes": 1})
        self.assertEqual(answer["metrics"]["gpu_temp"]["status"], "not available")
        self.assertNotIn("max", answer["metrics"]["gpu_temp"])

    def test_restart_keeps_the_hotter_peak(self):
        ts = now_ms() // (10 * MINUTE) * 10 * MINUTE
        self.store.add(sample(ts, 80.0))
        self.store.close()
        self.reopen().add(sample(ts + 2000, 60.0))
        self.store.flush()
        with History(self.db) as r:
            self.assertEqual([p["value"] for p in r.peaks("cpu", ts - 1, ts + MINUTE, 5)], [80.0])

    def test_a_reading_counts_as_often_as_it_was_there(self):
        """A sensor that answered once in its first minute, and always in the next: every way to
        ask gives the same average."""
        first = now_ms() // MINUTE * MINUTE - 5 * MINUTE
        one, two = [90.0] + [None] * 59, [40.0] * 60
        for second, value in enumerate(one + two):
            extras = [] if value is None else [{**VRM, "value": value}]
            cores = {"t": [value], "l": [1.0], "c": [1.0]}
            row = {"cores": cores, "extras": extras}
            self.store.add(sample(first + second * 1000, value, **row))
        self.store.close()
        self.reopen()
        expected = {"min": 40.0, "avg": round((90 + 60 * 40) / 61, 2), "max": 90.0, "samples": 61}
        with History(self.db) as r:
            for minutes, resolution in ((4, "every sample"), (400, "1 minute")):
                start, end = first - (minutes - 3) * MINUTE, first + 3 * MINUTE
                found = r.stats(["cpu_temp_max"], start, end)
                self.assertEqual((found["resolution"], found["samples"]), (resolution, 120))
                values = found["metrics"]["cpu_temp_max"]
                self.assertEqual({key: values[key] for key in expected}, expected)
                (core,) = r.cores(start, end)
                self.assertEqual((core["avg"], core["samples"]), (40.8, 61))
            minutes = r.extra(1, first - MINUTE, first + 3 * MINUTE)
            self.assertEqual(minutes, [(first, 90, 90, 90, 1), (first + MINUTE, 40, 40, 40, 60)])
        answer = self.service.sensors({"key": VRM["key"], "minutes": 60})
        self.assertAlmostEqual(answer["avg"], 40.82, delta=0.01)
        heat = self.service.heat_report({"minutes": 600})["sensors"]
        found = {row["id"]: row["avg"] for row in heat}
        self.assertEqual(set(found.values()), {40.8}, found)

    def test_a_minute_from_before_the_count_was_kept(self):
        minute = now_ms() // MINUTE * MINUTE - 5 * MINUTE
        for second in range(60):
            self.store.add(sample(minute + second * 1000, 50.0))
        self.store.close()
        self.reopen().execute("UPDATE minutes SET cpu_temp_max_n=NULL")
        with History(self.db) as r:
            found = r.stats(["cpu_temp_max"], minute - 400 * MINUTE, minute + 2 * MINUTE)
        self.assertEqual(found["metrics"]["cpu_temp_max"]["samples"], 60)

    def test_a_restart_within_a_minute_keeps_the_whole_minute(self):
        minute = now_ms() // MINUTE * MINUTE
        with mock.patch.object(store, "now_ms", return_value=minute + 30_000):
            for second in range(0, 20, 2):
                board = [{**VRM, "value": 40}]
                self.store.add(sample(minute + second * 1000, 90.0, extras=board))
            self.store.close()
            self.reopen()
            for second in range(30, 60, 2):
                board = [{**VRM, "value": 60}]
                self.store.add(sample(minute + second * 1000, 50.0, extras=board))
            self.store.close()
            self.reopen()
        row = self.rows("SELECT n, cpu_temp_max_min low, cpu_temp_max_max high FROM minutes")
        self.assertEqual(row, [{"n": 25, "low": 50.0, "high": 90.0}])
        low, mean, high, seconds = json.loads(self.rows("SELECT data FROM extras")[0]["data"])["1"]
        self.assertEqual((low, high, seconds), (40, 60, 50))
        self.assertAlmostEqual(mean, (10 * 40 + 15 * 60) / 25, delta=0.05)

    def test_after_a_power_cut_the_last_minutes_are_closed(self):
        first = now_ms() // MINUTE * MINUTE - 10 * MINUTE
        for ts in range(first, first + 90_000, 1000):
            self.store.add(sample(ts, 70.0, extras=[{**VRM, "value": 45}]))
        self.store.flush()
        self.store.con.close()  # nothing is finished, as when the power goes
        self.reopen()
        minutes = self.rows("SELECT ts, n, cpu_temp_max_avg mean FROM minutes ORDER BY ts")
        self.assertEqual(
            minutes,
            [{"ts": first, "n": 60, "mean": 70.0}, {"ts": first + MINUTE, "n": 30, "mean": 70.0}],
        )
        extras = [json.loads(row["data"]) for row in self.rows("SELECT data FROM extras")]
        self.assertEqual(extras, [{"1": 45}, {"1": [45, 45, 45, 30]}])  # half of a minute

    def test_a_new_metric_gets_its_columns(self):
        self.store.add(sample(now_ms() - 5 * MINUTE))
        self.store.close()
        more = {**store.SAMPLE_COLUMNS, "pump": "REAL"}
        minutes = {**store.MINUTE_COLUMNS, "pump_max": "REAL"}
        with mock.patch.multiple(store, SAMPLE_COLUMNS=more, MINUTE_COLUMNS=minutes):
            self.reopen()
        self.assertEqual(self.rows("SELECT pump FROM samples"), [{"pump": None}])
        self.assertEqual(self.rows("SELECT pump_max FROM minutes"), [{"pump_max": None}])

    def test_a_damaged_history_is_put_aside(self):
        self.store.close()
        self.db.write_bytes(b"this is not a history" * 500)
        with self.assertLogs("thisiswarm.store", "ERROR"):
            self.reopen()
        self.store.add(sample(now_ms()))
        self.store.flush()
        self.assertEqual(len(self.rows("SELECT ts FROM samples")), 1)
        aside = list(self.db.parent.glob("t-damaged-*.db"))
        self.assertEqual([p.read_bytes()[:21] for p in aside], [b"this is not a history"])

    def test_a_history_of_a_newer_version_is_left_alone(self):
        self.store.execute("PRAGMA user_version=99")
        self.store.close()
        before = self.db.read_bytes()
        with self.assertRaisesRegex(StoreError, "newer version"):
            Store(self.db)
        self.assertEqual(self.db.read_bytes(), before)
        self.store.con = store.connect(self.db)

    def test_any_folder_name_works(self):
        folder = self.db.parent / "100% #1 żółć"
        other = Store(folder / "history.db")
        other.add(sample(now_ms()))
        other.close()
        with History(folder / "history.db") as r:
            self.assertEqual(r.last_sample()["cpu_temp_max"], 50.0)

    def test_temperatures_go_on_after_the_clock_moves_back(self):
        now = now_ms()
        for ts in (now, now - 60 * MINUTE, now - 60 * MINUTE + 5000):
            self.store.add(sample(ts, extras=[{**VRM, "value": 45}]))
        self.store.flush()
        self.assertEqual(len(self.rows("SELECT ts FROM temps")), 3)

    def test_old_rows_are_deleted_by_their_own_setting(self):
        now = now_ms()
        days = self.cfg["keep_alert_days"]
        for age in (0, days - 2, days + 2):
            day = (datetime.now() - timedelta(days=age)).strftime("%Y-%m-%d")
            self.store.execute("INSERT INTO data_use VALUES (?,1,1)", (day,))
            self.store.execute(
                "INSERT INTO alerts(started, ended) VALUES (?,1)", (now - age * DAY,)
            )
        self.store.prune(self.cfg, now)
        self.assertEqual(self.rows("SELECT count(*) n FROM data_use"), [{"n": 2}])
        self.assertEqual(self.rows("SELECT count(*) n FROM alerts"), [{"n": 2}])


class JobTest(Base):
    def test_short_job_has_its_own_peak(self):
        self.store.add(sample(now_ms() - 5000, 95.0))  # hotter, but before the job
        self.service.job_start({"name": "render"})
        self.store.add(sample(now_ms(), 70.0))
        time.sleep(0.01)
        r = self.service.job_stop({"job": "render"})
        self.assertEqual(r["metrics"]["cpu_temp_max"]["max"], 70.0)
        self.assertEqual(r["hottest_moment"]["top_programs"][0]["name"], "p70.exe")
        self.assertEqual(r["metrics"]["gpu_temp"]["status"], "not available")
        with self.assertRaises(RequestError):
            self.service.job_stop({"job": "render"})

    def test_a_name_runs_once_and_a_job_ends_once(self):
        job = self.store.open_job("render", None, now_ms())
        self.assertIsNone(self.store.open_job("render", None, now_ms()))
        self.assertTrue(self.store.end_job(job, now_ms(), {}))
        self.assertFalse(self.store.end_job(job, now_ms(), {}))
        self.assertGreater(self.store.open_job("render", None, now_ms()), job)

    def test_offline_cannot_mark(self):
        with self.assertRaises(RequestError):
            Service(self.cfg, self.db).job_start({"name": "x"})


if __name__ == "__main__":
    unittest.main()
