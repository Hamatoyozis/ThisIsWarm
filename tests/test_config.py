"""Settings: every mistake in config.json is said in words, and none of them stops a reading later."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT

from thisiswarm import config

ALERT = {"id": "a", "metric": "cpu_temp_max", "above": 90}


class ConfigTest(unittest.TestCase):
    def load(self, raw: bytes) -> dict:
        with tempfile.TemporaryDirectory() as folder:
            (file := Path(folder) / "config.json").write_bytes(raw)
            with mock.patch.object(config, "CONFIG_FILE", file):
                return config.load()

    def refused(self, raw: bytes, says: str) -> None:
        with self.subTest(raw[:80]), self.assertRaisesRegex(config.ConfigError, says):
            self.load(raw)

    def test_the_example_is_the_default(self):
        example = (ROOT / "config.example.json").read_bytes()
        self.assertEqual(json.loads(example), config.DEFAULTS)
        self.assertEqual(self.load(example), config.DEFAULTS)

    def test_a_setting_comes_before_the_default(self):
        self.assertEqual(self.load(b'{"port": 5000}')["port"], 5000)
        self.assertEqual(config.DEFAULTS["port"], 48640)

    def test_a_file_that_cannot_be_read(self):
        self.refused('{"theme": "x"}'.encode("utf-16"), "UTF-8")
        self.refused('{"sensor_names": {"/a": "é"}}'.encode("cp1252"), "UTF-8")
        self.refused(b"{", "not valid JSON")
        self.refused(b"[" * 100_000, "not valid JSON")
        self.refused(b"5", "one object")

    def test_a_wrong_setting(self):
        for setting, says in (
            ({"prot": 1}, "unknown setting prot"),
            ({"port": True}, "'port' must be a number"),
            ({"port": 48640.5}, "whole number"),
            ({"sample_seconds": 0}, "from 1 to 60"),
            ({"notifications": "yes"}, "true or false"),
            ({"theme": ""}, "'theme' must be a name"),
            ({"pc_kind": ["laptop"]}, "'pc_kind' must be one of"),
            ({"sensor_names": {"/a": 1}}, "up to 60 characters"),
            ({"alerts": {"id": "a"}}, "must be a list"),
        ):
            self.refused(json.dumps(setting).encode(), says)

    def test_a_wrong_alert(self):
        for change, says in (
            ({"id": 5}, "needs an 'id'"),
            ({"metric": ["cpu_temp_max"]}, "known 'metric'"),
            ({"metric": "own:../x"}, "known 'metric'"),
            ({"below": 5}, "exactly one of"),
            ({"above": "90"}, "a number for 'above'"),
            ({"for_seconds": "10"}, "a number for 'for_seconds'"),
            ({"for_seconds": -1}, "from 0 to 86400"),
            ({"clear_below": 95}, "not above 'above'"),
            ({"clear_bellow": 85}, "unknown field: clear_bellow"),
            ({"severity": "very"}, "'severity'"),
            ({"notify": 1}, "'notify'"),
        ):
            self.refused(json.dumps({"alerts": [ALERT | change]}).encode(), says)
        self.refused(json.dumps({"alerts": ["cpu"]}).encode(), "every alert needs")
        self.refused(json.dumps({"alerts": [ALERT, ALERT]}).encode(), "two alerts have the id a")
        self.assertEqual(self.load(json.dumps({"alerts": [ALERT]}).encode())["alerts"], [ALERT])


if __name__ == "__main__":
    unittest.main()
