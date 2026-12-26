"""The sampling loop goes on, whatever fails."""
import unittest
from unittest import mock

from helpers import GONE, IDLE, Base

from thisiswarm.collector import Collector


class CollectorTest(Base):
    def run_loop(self, collector, samples):
        """The real loop, with sources that do not answer and without waiting."""
        collector.stop_event = mock.Mock()
        collector.stop_event.wait.side_effect = [False] * samples + [True]
        source = "thisiswarm.collector.sensors."
        with (
            mock.patch(source + "HardwareReader") as reader,
            mock.patch(source + "CoreTemp") as core_temp,
            mock.patch(source + "WindowsStats") as windows,
            mock.patch(source + "Processes") as processes,
            mock.patch(source + "Nvidia") as nvidia,
            mock.patch(source + "Disks") as disks,
        ):
            reader().read.return_value = core_temp().read.return_value = GONE
            nvidia().read.return_value = GONE
            windows().read.return_value = IDLE
            processes().top.return_value = disks().read.return_value = []
            collector.run()

    def test_one_failure_does_not_stop_the_others(self):
        alerts = mock.Mock()
        alerts.check.side_effect = ValueError("a rule that nobody thought of")
        collector = Collector(self.cfg, self.store, alerts)
        collector.findings = mock.Mock()
        with (
            mock.patch.object(
                self.store, "prune", side_effect=OSError("the disk is full")
            ) as prune,
            mock.patch.object(collector, "_watch_fans") as fans,
            mock.patch("thisiswarm.collector.FLUSH_SECONDS", 0),
            self.assertLogs("thisiswarm.collector", "ERROR"),
        ):
            self.run_loop(collector, 3)
        self.assertEqual((alerts.check.call_count, fans.call_count, prune.call_count), (3, 3, 1))
        self.assertEqual(collector.errors, 4)
        rows = self.store.con.execute("SELECT count(*) FROM samples").fetchone()[0]
        self.assertGreaterEqual(rows, 1)
        self.assertEqual(collector.live["sample"]["cpu_load"], 5.0)

    def test_a_failure_that_repeats_does_not_fill_the_log(self):
        collector = Collector(self.cfg, self.store, mock.Mock())
        with self.assertLogs("thisiswarm.collector", "ERROR") as logged:
            for _ in range(1000):
                collector._try("a part", mock.Mock(side_effect=ValueError))
        self.assertEqual(len(logged.records), 21)


if __name__ == "__main__":
    unittest.main()
