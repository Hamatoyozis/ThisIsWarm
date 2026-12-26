"""Alerts, and what went wrong on this PC."""
import json
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from helpers import Base, sample

from thisiswarm import alerts, eventlog, findings, system, watch
from thisiswarm.collector import Collector
from thisiswarm.history import History
from thisiswarm.service import RequestError
from thisiswarm.store import now_ms

MINUTE, HOUR, DAY = 60_000, 3_600_000, 86_400_000


def finish_notifications():
    """Waits for the threads that show notifications."""
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and thread.daemon:
            thread.join(2)


class AlertTest(Base):
    def run_rule(self, values, rule):
        self.cfg["alerts"] = [rule]
        shown = []
        with mock.patch.object(
            alerts, "toast", side_effect=lambda *a: shown.append(a) or {"ok": True, "detail": ""}
        ):
            e = alerts.AlertEngine(self.cfg, self.store, "http://x/")
            t0 = now_ms()
            for i, v in enumerate(values):
                e.check(sample(t0 + i * 2000, v))
            finish_notifications()
        with History(self.db) as r:
            return shown, r.alerts(0, now_ms() + 10**7, 50), e

    RULE = {
        "id": "hot",
        "title": "Hot",
        "metric": "cpu_temp_max",
        "above": 90,
        "clear_below": 85,
        "for_seconds": 4,
        "severity": "warning",
    }

    def test_short_spike_is_ignored(self):
        self.assertEqual(self.run_rule([80, 95, 95, 80, 95], self.RULE)[1], [])

    def test_one_alert_with_hysteresis(self):
        shown, rows, e = self.run_rule([91, 92, 93, 87, 96, 84, 80], self.RULE)
        self.assertEqual((len(rows), rows[0]["worst"], len(shown)), (1, 96.0, 1))
        self.assertIsNotNone(rows[0]["ended"])
        self.assertEqual(e.active, {})

    def test_no_second_notification_within_the_quiet_time(self):
        shown, rows, _ = self.run_rule([91, 92, 93, 80, 91, 92, 93, 80], self.RULE)
        self.assertEqual((len(rows), len(shown)), (2, 1))

    def test_restart_does_not_repeat_a_notification(self):
        self.assertEqual(len(self.run_rule([91, 92, 93, 94], self.RULE)[0]), 1)
        shown, rows, _ = self.run_rule([91, 92, 93, 94], self.RULE)
        self.assertEqual((len(rows), len(shown)), (2, 0))

    def test_the_quiet_time_ends_when_the_clock_moves_back(self):
        """Otherwise nothing would be shown until the clock reached that time again."""
        self.store.execute(
            "INSERT INTO alerts(rule, started, notified) VALUES ('hot', ?, 1)", (now_ms() + DAY,)
        )
        self.assertEqual(len(self.run_rule([91, 92, 93, 94], self.RULE)[0]), 1)

    def test_a_condition_that_began_in_the_future_begins_now(self):
        self.cfg["alerts"] = [self.RULE]
        engine = alerts.AlertEngine({**self.cfg, "notifications": False}, self.store, "http://x/")
        now = now_ms()
        engine.check(sample(now + DAY, 95))
        for second in range(0, 6, 2):
            engine.check(sample(now + second * 1000, 95))
        self.assertEqual(list(engine.active), ["hot"])

    def test_lost_sensor(self):
        rule = {
            "id": "lost",
            "title": "Lost",
            "metric": "cpu_temp_max",
            "missing": True,
            "for_seconds": 2,
        }
        _, rows, e = self.run_rule([50, None, None, None], rule)
        self.assertEqual((len(rows), list(e.active)), (1, ["lost"]))


class FindingsTest(Base):
    def setUp(self):
        super().setUp()
        self.f = findings.Findings(self.cfg, self.store)
        self.w = watch.Watcher(self.cfg, self.store, self.f)

    def rows(self, severity="info"):
        with History(self.db) as r:
            return r.findings(0, 2**53, severity)[0]

    def event(self, provider, eid, data=None, level=3, ts=None):
        return {
            "ts": ts or now_ms(),
            "provider": provider,
            "id": eid,
            "level": level,
            "record": 5,
            "data": data or {},
        }

    def test_one_row_per_problem(self):
        with mock.patch.object(findings, "toast") as toast:
            for n in (4, 7):
                self.f.add("k", "whea", "warning", "t", "d", "s", now_ms(), count=n)
            self.assertEqual([(r["count"], r["state"]) for r in self.rows()], [(11, "open")])
            self.f.over("k")
            self.assertEqual(self.rows()[0]["state"], "over")
            self.f.add("k", "whea", "warning", "t", "d", "s", now_ms())
            self.assertEqual(self.rows()[0]["state"], "open")
            toast.assert_not_called()
        lines = [
            json.loads(x)["event"]
            for x in (self.db.parent / "findings.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(lines, ["new", "repeats", "over", "again"])

    def test_only_a_new_critical_finding_notifies(self):
        with mock.patch.object(findings, "toast") as toast:
            self.f.add("old", "power_loss", "critical", "t", "d", "s", now_ms() - 3_600_000)
            self.store.set_meta("mute_until", str(now_ms() + 60_000))
            self.f.add("quiet", "power_loss", "critical", "t", "d", "s", now_ms())
            self.assertIsNotNone(self.store.muted())
            self.store.set_meta("mute_until", "0")
            self.f.add("now", "power_loss", "critical", "t", "d", "s", now_ms())
            finish_notifications()
            self.assertEqual(toast.call_count, 1)

    def test_marking_the_same_problem_on_other_days(self):
        ids = [
            self.f.add(f"k{i}", "whea", "warning", "t", "d", "s", now_ms()) for i in range(3)
        ] + [self.f.add("x", "whea", "warning", "other", "d", "s", now_ms())]
        self.assertEqual(self.f.mark(ids[1], True, "checked", True), ids[:3])
        self.assertEqual([r["state"] for r in self.rows()].count("handled"), 3)
        self.assertEqual(self.f.mark(999, True), [])

    # -- the Windows log ---------------------------------------------------------

    def corrected(self, record, **more):
        """A corrected error of the PCI Express link."""
        data = {
            "PrimaryDeviceName": "PCI\\VEN_0000&DEV_0000",
            "Bus": "0x0",
            "Device": "0x1",
            "Function": "0x0",
        }
        return self.event("Microsoft-Windows-WHEA-Logger", 17, data) | {"record": record} | more

    @staticmethod
    def windows_log(logs):
        """A stand-in for eventlog.query. logs: channel -> its events, or an error."""

        def query(channel, xpath="*", limit=0, newest_first=False, messages=False):
            events = logs.get(channel, [])
            if isinstance(events, Exception):
                raise events
            if limit == 1:
                return events[-1:]
            after = int(xpath.split("EventRecordID>")[1].split(" ")[0])
            until = int(xpath.split("EventRecordID<=")[1].split(" ")[0])
            return [event for event in events if after < event["record"] <= until]

        return mock.patch.object(eventlog, "query", query)

    def test_events_become_findings_once(self):
        logs = {"System": [self.corrected(5), self.corrected(6)]}
        with self.windows_log(logs):
            self.w._events()
            self.w._events()
            self.assertEqual(
                [
                    (r["kind"], r["count"], json.loads(r["evidence"])["bus_device_function"])
                    for r in self.rows()
                ],
                [("whea", 2, "0:1:0")],
            )
            logs["System"].append(self.corrected(7))
            self.w._events()
        self.assertEqual(self.rows()[0]["count"], 3)

    def test_an_event_that_arrives_while_the_log_is_read_is_counted_once(self):
        logs = {"System": [self.corrected(5)]}
        with self.windows_log(logs):
            query = eventlog.query

            def query_while_windows_writes(channel, *args, **more):
                found = query(channel, *args, **more)
                if channel == "System" and len(logs["System"]) == 1:
                    logs["System"].append(self.corrected(6))
                return found

            with mock.patch.object(eventlog, "query", query_while_windows_writes):
                self.w._events()
                self.assertEqual(self.rows()[0]["count"], 1)
                self.w._events()
                self.w._events()
        self.assertEqual(self.rows()[0]["count"], 2)

    def test_a_look_that_was_cut_short_is_done_again(self):
        logs = {"System": [self.corrected(5), self.corrected(6)]}
        with self.windows_log(logs):
            self.w.stop_event.set()
            self.w._events()
            self.assertEqual(self.rows(), [])
            self.w.stop_event.clear()
            self.w._events()
        self.assertEqual(self.rows()[0]["count"], 2)

    def test_closing_does_not_wait_for_a_slow_script(self):
        slow = [sys.executable, "-c", "import time; time.sleep(60)"]
        real = subprocess.Popen
        errors = {}
        with mock.patch.object(subprocess, "Popen", lambda _, **more: real(slow, **more)):
            check = threading.Thread(
                target=system.attempt,
                args=("security", lambda: system.powershell("security"), errors, watch.log),
            )
            check.start()
            while not system._scripts:
                time.sleep(0.01)
        system.stop_scripts()
        check.join(10)
        self.assertFalse(check.is_alive())
        self.assertEqual(errors, {})  # it was stopped, and that is not a failure

    def test_a_log_that_was_cleared_is_read_from_its_start(self):
        logs = {"System": [self.corrected(500)]}
        with self.windows_log(logs):
            self.w._events()
            logs["System"] = [self.corrected(1), self.corrected(2)]
            self.w._events()
        self.assertEqual(self.rows()[0]["count"], 3)

    def test_one_strange_event_or_log_loses_no_other(self):
        strange = self.corrected(5)
        strange["data"] = {**strange["data"], "Bus": "not a number"}
        logs = {
            "System": [strange, self.corrected(6)],
            "Application": OSError("the log is damaged"),
            eventlog.LOGS["defender"]: [
                self.event("Microsoft-Windows-Windows Defender", 5001) | {"record": 3}
            ],
        }
        with self.windows_log(logs), self.assertLogs("thisiswarm.watch", "ERROR"):
            with self.assertRaisesRegex(OSError, "Application: the log is damaged"):
                self.w._events()
        self.assertEqual(
            {(r["kind"], r["count"]) for r in self.rows()}, {("whea", 1), ("protection_off", 1)}
        )

    def test_an_event_that_cannot_be_parsed_is_left_out(self):
        for text in ("", "<Event", "<Event/>", "<Event><System/></Event>"):
            with mock.patch.object(eventlog, "_api") as api:
                api.EvtRender.return_value = 1
                self.assertIsNone(eventlog._read(1, mock.Mock(value=text)))

    def test_unclean_start(self):
        ts = now_ms()
        self.store.add(sample(ts - 120_000, 93.0, cpu_power=140.0))
        self.store.flush()

        def judge(data, *near):
            def query(channel, xpath="*", limit=0, newest_first=False):
                return [] if limit == 1 else list(near)

            with mock.patch.object(eventlog, "query", query):
                return self.w._judge(self.event("Microsoft-Windows-Kernel-Power", 41, data, 1, ts))

        f = judge({"BugcheckCode": "0"})
        self.assertEqual(
            (f["kind"], f["severity"], f["evidence"]["last_reading"]["cpu_temp_max"]),
            ("power_loss", "critical", 93.0),
        )
        self.assertEqual(judge({"BugcheckCode": "278"})["evidence"]["bugcheck_code"], "0x116")
        failed = self.event(
            "Microsoft-Windows-Kernel-Boot", 29, {"Status": "3221225684"}, 2, ts - 1000
        )
        f = judge({"BugcheckCode": "0"}, failed)
        self.assertEqual(
            (f["kind"], f["evidence"]["fast_startup_error"]), ("fast_startup", "0xC00000D4")
        )

    # -- the protections and the disks ---------------------------------------------

    SAFE = {
        "defender": {"on": True, "realtime": True, "tamper": True, "signature_age_days": 0},
        "antivirus": ["Windows Defender"],
        "updates": {},
        "disks": [],
        "firewall": {"domain": True, "private": True, "public": True},
        "uac": True,
        "remote_desktop": False,
        "windows": {"major": 10},
    }
    NO_FIREWALL = {"domain": True, "private": True, "public": False}

    def states(self):
        return {r["key"]: (r["severity"], r["state"], r["count"]) for r in self.rows()}

    def test_protection_turned_off_and_on(self):
        self.w._judge_security(self.SAFE)
        self.assertEqual(self.rows(), [])
        for _ in range(2):
            self.w._judge_security({**self.SAFE, "firewall": self.NO_FIREWALL})
        self.assertEqual(self.states(), {"security:firewall": ("critical", "open", 1)})
        self.w._judge_security({**self.SAFE, "defender": {"error": "no answer"}})
        self.assertEqual(self.states(), {"security:firewall": ("critical", "over", 1)})

    def test_a_firewall_that_another_product_may_manage(self):
        off = {**self.SAFE, "firewall": self.NO_FIREWALL}
        self.w._judge_security(off)
        with_another = {**off, "antivirus": ["Windows Defender", "Some Suite"]}
        self.w._judge_security(with_another)
        self.assertEqual(
            self.states(),
            {
                "security:firewall": ("critical", "over", 1),
                "security:firewall_of_windows": ("warning", "open", 1),
            },
        )
        detail = next(r["detail"] for r in self.rows() if r["state"] == "open")
        self.assertIn("Some Suite", detail)
        self.w._judge_security({**with_another, "firewall": self.SAFE["firewall"]})
        self.assertEqual({state for _, state, _ in self.states().values()}, {"over"})

    def test_what_is_not_known_is_neither_good_nor_bad(self):
        unknown = dict.fromkeys(("domain", "private", "public"))
        nothing = {**self.SAFE, "firewall": unknown, "uac": None, "remote_desktop": None}
        self.w._judge_security(nothing)
        self.assertEqual(self.rows(), [])
        self.w._judge_security({**self.SAFE, "firewall": self.NO_FIREWALL, "uac": False})
        self.w._judge_security(nothing)
        self.assertEqual({r["state"] for r in self.rows()}, {"open"})

    def test_the_health_of_a_disk(self):
        def disks(health):
            self.w._judge_security(
                {**self.SAFE, "disks": [{"index": 0, "name": "Disk", "health": health}]}
            )
            return [(r["severity"], r["state"]) for r in self.rows()]

        self.assertEqual(disks(5), [])  # not known
        self.assertEqual(disks(1), [("warning", "open")])
        self.assertEqual(disks(5), [("warning", "open")])
        self.assertEqual(disks(0), [("warning", "over")])
        self.assertEqual(disks(2), [("critical", "open")])

    def test_a_handled_condition_that_comes_back_is_open_again(self):
        off = {**self.SAFE, "uac": False}
        self.w._judge_security(off)
        self.f.mark(self.rows()[0]["id"], True)
        self.w._judge_security(off)
        self.assertEqual(self.rows()[0]["state"], "handled")
        self.w._judge_security(self.SAFE)
        self.w._judge_security(off)
        self.assertEqual((self.rows()[0]["state"], self.rows()[0]["count"]), ("open", 2))

    def test_a_drive_that_is_gone_is_not_short_of_space(self):
        def look(drives):
            with (
                mock.patch.object(watch, "_drives", lambda: drives),
                mock.patch.object(watch, "_fixed_drives", lambda: drives),
                mock.patch("shutil.disk_usage", lambda path: mock.Mock(free=1e9, total=500e9)),
            ):
                self.w._volumes()
            return self.states()["space:X"]

        self.assertEqual(look(["C:", "X:"]), ("critical", "open", 1))
        self.assertEqual(look(["C:"]), ("critical", "over", 1))

    def test_a_log_file_that_cannot_be_written_loses_no_finding(self):
        self.f.file = self.db.parent  # a folder, so it does not open
        with self.assertLogs("thisiswarm.findings", "WARNING"):
            self.f.add("k", "whea", "warning", "t", "d", "s", now_ms())
        self.assertEqual(len(self.rows()), 1)

    # -- what a new run finds --------------------------------------------------------

    def measure(self, *times):
        for ts in times:
            self.store.add(sample(ts))
        self.store.flush()

    def gaps(self):
        return [
            (r["first"], r["last"], r["state"], r["count"])
            for r in self.rows()
            if r["kind"] == "monitor_gap"
        ]

    def test_an_hour_without_the_monitor(self, away=HOUR):
        now = now_ms()
        self.measure(now - away)
        watcher = watch.Watcher(self.cfg, self.store, self.f)
        watcher._gap()  # nothing is measured in the new run yet
        self.assertEqual(self.gaps(), [])
        self.measure(now - 1000)
        watcher._gap()
        watcher._gap()
        self.assertEqual(self.gaps(), [(now - away, now - 1000, "over", 1)])

    def test_a_week_without_the_monitor(self):
        self.test_an_hour_without_the_monitor(7 * DAY)

    def test_a_short_time_without_the_monitor_is_not_told(self):
        now = now_ms()
        self.measure(now - 5 * MINUTE)
        watcher = watch.Watcher(self.cfg, self.store, self.f)
        self.measure(now - 1000)
        watcher._gap()
        self.assertEqual(self.gaps(), [])

    def test_the_time_that_the_pc_slept(self):
        now = now_ms()
        watcher = watch.Watcher(self.cfg, self.store, self.f)
        watcher._measured_until = now - 3 * HOUR
        self.measure(now - 3 * HOUR + 2000, now - 2000, now - 1000)
        watcher._gap()
        self.assertEqual(self.gaps(), [(now - 3 * HOUR + 2000, now - 2000, "over", 1)])

    def test_a_clock_that_was_set_back_makes_no_gap(self):
        now = now_ms()
        self.measure(now + 5 * HOUR)
        watcher = watch.Watcher(self.cfg, self.store, self.f)
        watcher._gap()
        self.measure(now + 1000)
        with mock.patch.object(watch, "now_ms", lambda: now + MINUTE):
            watcher._gap()
        self.assertEqual(self.gaps(), [])
        self.measure(now + HOUR)  # and the next real one is still found
        with mock.patch.object(watch, "now_ms", lambda: now + HOUR):
            watcher._gap()
        self.assertEqual(self.gaps(), [(now + 1000, now + HOUR, "over", 1)])

    def turn(self, collector, speeds, step):
        """Readings of one fan, with this many ms between them, going on from the last ones."""
        for speed in speeds:
            self.at += step
            fan = {"key": "a", "name": "a", "type": "Fan", "hardware_type": "SuperIO"}
            never = {**fan, "key": "never", "value": 0}
            collector._watch_fans({"ts": self.at, "extras": [{**fan, "value": speed}, never]})
        return self.states()

    def test_a_fan_that_stops(self):
        """At every pace of the readings, and once more when it stops again."""
        for seconds, turned, stood in ((1, 200, 100), (30, 4, 3)):
            self.cfg["sample_seconds"] = seconds
            self.store.execute("DELETE FROM findings")
            self.at = now_ms()
            collector = Collector(self.cfg, self.store, mock.Mock(active={}), self.f)
            step = seconds * 1000
            stopped = {"fan:a": ("critical", "open", 1)}
            self.assertEqual(self.turn(collector, [1500] * turned, step), {})
            self.assertEqual(self.turn(collector, [0] * stood, step), stopped)
            turns = {"fan:a": ("critical", "over", 1)}
            self.assertEqual(self.turn(collector, [1400] * turned, step), turns)
            again = {"fan:a": ("critical", "open", 2)}
            self.assertEqual(self.turn(collector, [0] * stood, step), again)

    def test_a_fan_that_stopped_before_a_restart(self):
        """Nobody saw it turn since then. The finding stays until it does."""
        self.at, step = now_ms(), 1000
        before = Collector(self.cfg, self.store, mock.Mock(active={}), self.f)
        self.turn(before, [1500] * 200 + [0] * 100, step)
        after = Collector(self.cfg, self.store, mock.Mock(active={}), self.f)
        still = {"fan:a": ("critical", "open", 1)}
        self.assertEqual(self.turn(after, [0] * 100, step), still)
        self.assertEqual(self.turn(after, [1400], step), {"fan:a": ("critical", "over", 1)})

    # -- the tools --------------------------------------------------------------------

    def test_only_listed_windows_open(self):
        with mock.patch("os.startfile", create=True) as start:
            with self.assertRaises(RequestError):
                self.service.open_window({"window": "cmd.exe"})
            start.assert_not_called()
            self.service.open_window({"window": "windows_update"})
            start.assert_called_once_with("ms-settings:windowsupdate")

    def test_windows_log_arguments(self):
        for bad in ({"log": "security"}, {"provider": "x' or '1'='1"}, {"level": "boo"}):
            with self.assertRaises(RequestError):
                self.service.windows_log(bad)


if __name__ == "__main__":
    unittest.main()
