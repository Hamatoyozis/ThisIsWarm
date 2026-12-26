"""What the page says about two measurements. tests/try_compare.mjs draws it in Node.js."""
import json
import shutil
import subprocess
import unittest

from helpers import ROOT


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed; the page does not need it")
class CompareTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        script = str(ROOT / "tests" / "try_compare.mjs")
        run = subprocess.run(["node", script], capture_output=True, encoding="utf-8", timeout=60)
        assert run.returncode == 0, run.stderr[-800:]
        cls.seen = json.loads(run.stdout)

    def test_a_load_that_is_not_known_is_not_the_same(self):
        for case in ("nothing", "one_side", "no_card_power", "mostly_missing"):
            says = self.seen["loads"][case]
            self.assertIn("not known whether the", says, case)
            self.assertNotIn("The power was similar", says, case)
        self.assertIn("known for only one of the two", self.seen["loads"]["one_side"])
        self.assertIn("the CPU 142 W against 139 W", self.seen["loads"]["no_card_power"])

    def test_a_small_power_can_be_far_from_another(self):
        for case, watts in (("idle_and_not", "5 W against 19 W"), ("card_only_differs", "31 W")):
            says = self.seen["loads"][case]
            self.assertTrue(says.startswith("The load was not the same"), says)
            self.assertIn(watts, says)
        self.assertIn("The load changed", self.seen["changes"]["small"])

    def test_the_same_power_is_told_with_its_watts(self):
        says = self.seen["loads"]["the_same"]
        self.assertTrue(says.startswith("The power was similar: the CPU 142 W against 139 W"), says)
        self.assertNotIn("fair", says)
        self.assertNotIn("same time", says)
        self.assertIn("5 minutes against 60 minutes", self.seen["loads"]["much_longer"])
        self.assertIn("The load hardly changed", self.seen["changes"]["none"])
        self.assertIn("not measured", self.seen["changes"]["unknown"])

    def test_what_cannot_be_compared_is_named(self):
        parts = self.seen["parts"]
        self.assertEqual([row["name"] for row in parts["gone"]["rows"]], ["CPU package", "old gpu"])
        self.assertIn("old d1", parts["gone"]["leftOut"])
        self.assertEqual([row["name"] for row in parts["other_card"]["rows"]], ["CPU package"])
        self.assertIn("Big card against Small card", parts["other_card"]["leftOut"])
        self.assertEqual(len(parts["same_card"]["rows"]), 2)
        self.assertEqual(parts["same_card"]["leftOut"], "")

    def test_the_chart_of_another_measurement_does_not_stay(self):
        chart = self.seen["chart"]
        self.assertEqual((chart["charts"], chart["legend"]), ([True, False], ""))
        self.assertIn("not enough readings", chart["says"])

    def test_the_keyboard_stays_in_the_list(self):
        self.assertEqual(self.seen["focus"], ["r-to", True, "r-show"])
        self.assertTrue(self.seen["stays"], "an open list closes when it is made again")


if __name__ == "__main__":
    unittest.main()
