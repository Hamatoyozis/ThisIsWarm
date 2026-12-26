"""The answers over HTTP and MCP, who may ask, and what happens to a wrong question."""
import http.client
import json
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from helpers import GONE, IDLE, ROOT, Base, core_temp

from thisiswarm import __main__ as command_line
from thisiswarm import client, config, mcp
from thisiswarm.answers.actions import SCREENS
from thisiswarm.api import Server
from thisiswarm.collector import Collector
from thisiswarm.monitor import Monitor
from thisiswarm.service import Service

JSON = {"Content-Type": "application/json"}
OURS = {**JSON, "X-ThisIsWarm": "1"}
DEEP = "[" * 100_000 + "]" * 100_000

#: messages that are not right -> the code of the error, and the id that comes back
WRONG_MESSAGES = [
    (5, -32600, None),
    ("text", -32600, None),
    (None, -32600, None),
    ([], -32600, None),
    ({}, -32600, None),
    ({"id": 1, "method": "ping"}, -32600, 1),
    ({"jsonrpc": "1.0", "id": 1, "method": "ping"}, -32600, 1),
    ({"jsonrpc": "2.0", "id": 1}, -32600, 1),
    ({"jsonrpc": "2.0", "id": 1, "method": ["ping"]}, -32600, 1),
    ({"jsonrpc": "2.0", "id": 1, "method": {}}, -32600, 1),
    ({"jsonrpc": "2.0", "id": None, "method": "ping"}, -32600, None),
    ({"jsonrpc": "2.0", "id": True, "method": "ping"}, -32600, None),
    ({"jsonrpc": "2.0", "id": [1], "method": "ping"}, -32600, None),
    ({"jsonrpc": "2.0", "id": {}, "method": "ping"}, -32600, None),
    ({"jsonrpc": "2.0", "id": 1e999, "method": "ping"}, -32600, None),
    ({"jsonrpc": "2.0", "id": "a", "method": "nope"}, -32601, "a"),
    ({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": [1]}, -32602, 1),
    ({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": "x"}, -32602, 1),
    ({"jsonrpc": "2.0", "id": 1, "method": "tools/call"}, -32602, 1),
    ({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": ["x"]}}, -32602, 1),
    ({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "x"}}, -32602, 1),
]
#: arguments that a tool does not take -> a part of the error
WRONG_ARGUMENTS = [
    ("get_history", {"metrics": 5}, "'metrics' must be a list"),
    ("get_history", {"metrics": [["cpu_power"]]}, "'metrics[0]' must be"),
    ("get_history", {"start": 5}, "'start' must be a text"),
    ("get_history", {"start": "²"}, "'start' is not a time"),
    ("get_history", {"start": "9" * 30}, "'start' is not a time"),
    ("get_history", {"start": "0001-01-01"}, "'start' is not a time"),
    ("get_history", {"start": "9999-12-31T23:59:59"}, "'start' is not a time"),
    ("get_history", {"minutes": "60"}, "'minutes' must be a number"),
    ("get_history", {"minutes": True}, "'minutes' must be a number"),
    ("get_history", {"points": 1.5}, "'points' must be a whole number"),
    ("get_history", {"per_core": 1}, "'per_core' must be true or false"),
    ("get_peaks", {"hours": 3}, "unknown argument: hours"),
    ("get_peaks", {"limit": 0}, "'limit' must be from 1 to"),
    ("get_peaks", [], "arguments must be an object"),
    ("job_report", {}, "'job' is needed"),
    ("job_report", {"job": "²"}, "no job has the id or name"),
    ("job_report", {"job": "9" * 30}, "no job has the id or name"),
    ("job_report", {"job": "\ud800"}, "a character that is not complete"),
    ("get_programs", {"sort": []}, "'sort' must be a text"),
    ("get_windows_log", {"log": []}, "'log' must be a text"),
    ("open_window", {"window": []}, "'window' must be a text"),
    ("open_window", {"window": "cmd.exe"}, "'window' must be one of"),
]


def request(method: str, params: object = None) -> dict:
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}


def echo(name: str, args: dict) -> dict:
    return {"got": [name, args]}


def broken(name: str, args: dict) -> dict:
    raise KeyError(name)


class ProtocolTest(unittest.TestCase):
    def ask(self, method: str, params: object = None) -> dict:
        return mcp.handle(request(method, params), echo)

    def test_handshake(self):
        for asked, given in (("2025-06-18", "2025-06-18"), ("1999-01-01", mcp.PROTOCOLS[0])):
            result = self.ask("initialize", {"protocolVersion": asked})["result"]
            self.assertEqual(result["protocolVersion"], given)
        strange = self.ask("initialize", {"protocolVersion": ["2025-06-18"]})["result"]
        self.assertEqual(strange["protocolVersion"], mcp.PROTOCOLS[0])

    def test_wrong_messages_get_the_right_error(self):
        for message, code, request_id in WRONG_MESSAGES:
            with self.subTest(message):
                answer = mcp.reply(message, echo)
                self.assertEqual((answer["error"]["code"], answer["id"]), (code, request_id))

    def test_a_mistake_in_a_tool_is_an_internal_error(self):
        with self.assertLogs("thisiswarm.mcp", "ERROR"):
            answer = mcp.handle(request("tools/call", {"name": "get_status"}), broken)
        self.assertEqual((answer["error"]["code"], answer["id"]), (-32603, 1))

    def test_nobody_waits_for_the_answer_to_a_notification(self):
        for method, params in (
            ("notifications/initialized", {}),
            ("nope", {}),
            ("ping", "not an object"),
            ("tools/call", {"name": "start_job", "arguments": {"name": "x"}}),
        ):
            message = {"jsonrpc": "2.0", "method": method, "params": params}
            self.assertIsNone(mcp.handle(message, broken), method)
        self.assertIsNone(mcp.reply([{"jsonrpc": "2.0", "method": "a"}], broken))
        self.assertIsNone(mcp.handle({"jsonrpc": "2.0", "id": 1, "result": {}}, broken))

    def test_a_batch_gets_one_answer_for_each_question(self):
        note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        answers = mcp.reply([request("ping"), note, 5], echo)
        self.assertEqual([answer["id"] for answer in answers], [1, None])

    def test_only_marking_tools_are_not_read_only(self):
        tools = self.ask("tools/list")["result"]["tools"]
        changing = {tool["name"] for tool in tools if not tool["annotations"]["readOnlyHint"]}
        self.assertEqual(
            changing,
            {
                "start_job",
                "stop_job",
                "mark_finding",
                "mute_notifications",
                "open_window",
                "close_program",
                "set_look",
                "save_theme",
            },
        )
        closing = [tool["name"] for tool in tools if tool["annotations"]["destructiveHint"]]
        self.assertEqual(closing, ["close_program"])
        for _, method in mcp.TOOLS.values():
            self.assertTrue(callable(getattr(Service, method)))

    def test_the_arguments_are_described_in_words_that_are_checked(self):
        known = {"type", "description", "enum", "items", "minimum", "maximum"}
        for name, (definition, _) in mcp.TOOLS.items():
            for argument, form in definition["inputSchema"]["properties"].items():
                with self.subTest(f"{name}: {argument}"):
                    self.assertLessEqual(set(form), known)
                    self.assertEqual("minimum" in form, "maximum" in form)
        window = mcp.TOOLS["open_window"][0]["inputSchema"]["properties"]["window"]
        self.assertEqual(set(window["enum"]), set(SCREENS))


class StdioTest(unittest.TestCase):
    def test_the_process_goes_on_after_every_wrong_message(self):
        lines = [
            b"not JSON",
            b"\xff\xfe",
            DEEP.encode(),
            b'{"jsonrpc": "2.0", "id": NaN, "method": "ping"}',
            b"",
            *(json.dumps(message).encode() for message, _, _ in WRONG_MESSAGES[:14]),
            b'{"jsonrpc": "2.0", "method": "nope"}',
            b'{"jsonrpc": "2.0", "id": "\\ud800", "method": "ping"}',
        ]
        done = subprocess.run(
            [sys.executable, str(ROOT / "mcp_stdio.py")],
            input=b"\n".join(lines) + b"\n",
            capture_output=True,
            timeout=30,
        )
        answers = [json.loads(line) for line in done.stdout.splitlines()]
        codes = [answer["error"]["code"] for answer in answers[:-1]]
        self.assertEqual(codes, [-32700] * 4 + [code for _, code, _ in WRONG_MESSAGES[:14]])
        self.assertEqual(answers[-1], {"jsonrpc": "2.0", "id": "\ud800", "result": {}})
        self.assertEqual((done.returncode, done.stderr), (0, b""))


class ApiTest(Base):
    def setUp(self):
        super().setUp()
        self.server = Server(0, self.service, lambda: None)
        self.port = self.server.server_address[1]
        threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        ).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def send(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, data, response

    def error(self, method, path, body=None, headers=None) -> tuple[int, str]:
        status, data, _ = self.send(method, path, body, headers)
        return status, json.loads(data)["error"]

    def test_local_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        for headers, expected in (
            ({}, 200),
            ({"Host": "evil.example"}, 403),
            ({"Origin": "https://evil.example"}, 403),
            ({"Sec-Fetch-Site": "cross-site"}, 403),
            ({"Sec-Fetch-Site": "same-site"}, 403),
            ({"Sec-Fetch-Site": "same-origin"}, 200),
        ):
            status, _, response = self.send("GET", "/api/status", headers=headers)
            self.assertEqual(status, expected, headers)
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
        link = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}
        self.assertEqual(self.send("GET", "/", headers=link)[0], 200)
        self.assertEqual(self.send("GET", "/api/status", headers=link)[0], 403)

    def test_only_the_files_of_the_page_are_served(self):
        for path, kind in (
            ("/", "text/html; charset=utf-8"),
            ("/js/main.js", "text/javascript; charset=utf-8"),
            ("/style.css", "text/css; charset=utf-8"),
            ("/models/laptop/board.bin", "application/octet-stream"),
            ("/models/laptop/board-pcb.jpg", "image/jpeg"),
        ):
            status, _, response = self.send("GET", path)
            self.assertEqual((status, response.getheader("Content-Type")), (200, kind), path)
        for path in (
            "/../config.json",
            "/index.html",
            "/board.bin",
            "/js/",
            "/js/nothing.js",
            "/js/../index.html",
            "/js/..%2findex.html",
            "/models/laptop/widget.json",
            "/models/../../config.json",
            "/models/nothing/board.bin",
            "/models/laptop/board.bin/",
            "//[",
        ):
            self.assertEqual(self.send("GET", path)[0], 404, path)

    def test_other_sites_cannot_post(self):
        plain = {"Content-Type": "text/plain"}
        foreign = {**JSON, "Origin": "https://evil.example"}
        self.assertEqual(self.send("POST", "/api/shutdown", "{}", plain)[0], 415)
        self.assertEqual(self.send("POST", "/api/shutdown", "{}", JSON)[0], 403)
        self.assertEqual(self.send("POST", "/mcp", "{}", foreign)[0], 403)

    def test_wrong_arguments_are_explained_in_the_same_way_everywhere(self):
        for tool, args, expected in WRONG_ARGUMENTS:
            with self.subTest(f"{tool} {args}"):
                over_mcp = request("tools/call", {"name": tool, "arguments": args})
                status, data, _ = self.send("POST", "/mcp", json.dumps(over_mcp), JSON)
                result = json.loads(data)["result"]
                self.assertEqual((status, result["isError"]), (200, True))
                self.assertIn(expected, result["content"][0]["text"])
                if isinstance(args, dict):
                    status, text = self.error("POST", f"/api/tool/{tool}", json.dumps(args), OURS)
                    self.assertEqual((status, text), (400, result["content"][0]["text"]))

    def test_the_address_of_a_request_holds_arguments_too(self):
        path = "/api/history?metrics=cpu_power,%20gpu_temp&minutes=5&points=0&per_core=1"
        status, data, _ = self.send("GET", path)
        answer = json.loads(data)
        self.assertEqual(status, 200)
        self.assertEqual(list(answer["metrics"]), ["cpu_power", "gpu_temp"])
        self.assertIn("per_core", answer)
        self.assertNotIn("series", answer)
        for query, expected in (
            ("metrics=nope", "cpu_temp_max"),
            ("minutes=x", "'minutes' must be a number"),
            ("minutes=nan", "'minutes' must be a number"),
            ("minutes=1e999", "'minutes' must be a number"),
            ("per_core=maybe", "'per_core' must be true or false"),
            ("hours=3", "unknown argument: hours"),
        ):
            status, text = self.error("GET", f"/api/history?{query}")
            self.assertEqual(status, 400, query)
            self.assertIn(expected, text)

    def test_what_is_not_json(self):
        for body in ("{", "nonsense", '{"minutes": NaN}', DEEP, b"\xff\xfe"):
            status, data, _ = self.send("POST", "/mcp", body, JSON)
            self.assertEqual((status, json.loads(data)["error"]["code"]), (400, -32700))
            status, text = self.error("POST", "/api/tool/get_status", body, OURS)
            self.assertEqual((status, text), (400, "the request is not valid JSON"))
        status, text = self.error("POST", "/api/tool/get_status", "[]", OURS)
        self.assertEqual((status, text), (400, "the request must be a JSON object"))
        status, text = self.error("POST", "/api/tool/nothing", "{}", OURS)
        self.assertEqual(status, 404)
        self.assertIn("get_status", text)

    def test_mcp(self):
        question = json.dumps(request("tools/call", {"name": "get_status"}))
        status, data, _ = self.send("POST", "/mcp", question, JSON)
        self.assertEqual((status, json.loads(data)["result"]["isError"]), (200, False))
        note = '{"jsonrpc": "2.0", "method": "notifications/initialized"}'
        status, data, _ = self.send("POST", "/mcp", note, JSON)
        self.assertEqual((status, data), (202, b""))
        self.assertEqual(self.send("GET", "/mcp")[0], 405)

    def test_a_mistake_in_the_monitor_is_told_and_logged(self):
        with mock.patch.object(self.service, "status", side_effect=KeyError("x")):
            with self.assertLogs("thisiswarm.api", "ERROR"):
                status, text = self.error("GET", "/api/status")
        self.assertEqual(status, 400)
        self.assertIn("internal error in the monitor (KeyError)", text)

    def test_live_reading_shape(self):
        collector = Collector(self.cfg, self.store, mock.Mock(active={}))
        self.service.collector = collector
        self.assertFalse(self.service.current()["available"])
        collector._sample(GONE, IDLE, GONE, [], [], lambda: GONE)
        cpu = self.service.current()["cpu"]
        self.assertEqual(cpu["temp_max"]["status"], "not available")
        self.assertEqual(cpu["temp_max"]["reason"], "closed; closed")
        self.assertEqual(cpu["load_total"]["value"], 5.0)
        collector._sample(GONE, IDLE, GONE, [], [], core_temp)
        cpu = self.service.current()["cpu"]
        self.assertEqual(cpu["temp_max"]["value"], 60.0)
        self.assertEqual(cpu["margin_to_tj_max"]["value"], 40.0)


#: runs "warm serve" with its data in the folder of the first argument. The second argument is what
#: goes wrong when the history is opened
SERVE = """
import sqlite3, sys
from pathlib import Path
from unittest import mock
from thisiswarm import __main__, config, monitor
config.DATA_DIR = Path(sys.argv[1])
config.CONFIG_FILE = config.DATA_DIR / "config.json"
config.DB_FILE = config.DATA_DIR / "history.db"
config.LOG_FILE = config.DATA_DIR / "thisiswarm.log"
wrong = {
    "damaged": sqlite3.DatabaseError("file is not a database"),
    "surprise": KeyError("surprise"),
}
with mock.patch.object(monitor, "Store", side_effect=wrong[sys.argv[2]]):
    sys.argv = ["warm", "serve"]
    sys.exit(__main__.main())
"""


class StartTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def serve(self, settings: str, wrong: str = "damaged") -> tuple[str, str]:
        """What the monitor says on the console and in its log when it cannot start."""
        (self.folder / "config.json").write_text(settings, encoding="utf-8")
        done = subprocess.run(
            [sys.executable, "-c", SERVE, str(self.folder), wrong],
            cwd=ROOT,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual((done.returncode, done.stdout), (1, b""))
        said = json.loads(done.stderr)["error"]
        log = (self.folder / "thisiswarm.log").read_text(encoding="utf-8")
        self.assertIn(f"ERROR thisiswarm {said}", log)
        return said, log

    def free_port(self) -> int:
        with socket.create_server(("127.0.0.1", 0)) as taken:
            return taken.getsockname()[1]

    def test_a_mistake_in_the_settings(self):
        said, log = self.serve('{"port": "many"}')
        self.assertIn("could not start: ", said)
        self.assertIn("port", said)
        self.assertNotIn("Traceback", log)

    def test_the_port_is_taken(self):
        with socket.create_server(("127.0.0.1", 0)) as taken:
            port = taken.getsockname()[1]
            said, log = self.serve(json.dumps({"port": port}))
        self.assertIn(f"port {port} cannot be used", said)
        self.assertNotIn("Traceback", log)

    def test_the_history_is_damaged(self):
        said, log = self.serve(json.dumps({"port": self.free_port()}))
        self.assertIn("history.db cannot be opened: file is not a database", said)
        self.assertNotIn("Traceback", log)

    def test_something_that_nobody_expected(self):
        said, log = self.serve(json.dumps({"port": self.free_port()}), "surprise")
        self.assertEqual(said, "could not start: KeyError: 'surprise'")
        self.assertIn("Traceback", log)

    def test_a_monitor_that_ends_at_once_is_not_waited_for(self):
        with (
            mock.patch.object(command_line, "is_running", return_value=False) as asked,
            mock.patch.object(command_line.subprocess, "Popen") as started,
            self.assertRaisesRegex(RuntimeError, "did not start; see"),
        ):
            started.return_value.poll.return_value = 1
            command_line._start_in_background()
        self.assertLess(asked.call_count, 4)

    def test_ctrl_c_is_seen_soon(self):
        waits = []

        def wait(seconds: float) -> bool:
            waits.append(seconds)
            if len(waits) == 3:
                raise KeyboardInterrupt
            return False

        monitor = Monitor.__new__(Monitor)
        monitor._done = mock.Mock(wait=wait)
        monitor.wait()
        self.assertEqual(len(waits), 3)
        self.assertLessEqual(max(waits), 1)


class ClientTest(Base):
    """The command line and MCP over stdio, when the monitor does not answer."""

    def ask(self, failure: Exception, name: str, args: dict) -> dict:
        with (
            mock.patch.object(client, "request", side_effect=failure),
            mock.patch.object(config, "DB_FILE", self.db),
            mock.patch.object(config, "load", return_value=self.cfg),
        ):
            return client.call_tool(name, args)

    def test_the_history_answers_when_the_monitor_is_off(self):
        self.assertEqual(self.ask(ConnectionRefusedError(), "list_jobs", {}), {"jobs": []})
        with self.assertRaisesRegex(mcp.ToolFailure, "a job cannot be marked"):
            self.ask(ConnectionRefusedError(), "start_job", {"name": "x"})

    def test_failures_are_told_in_words(self):
        with self.assertRaisesRegex(mcp.ToolFailure, "did not answer in time"):
            self.ask(TimeoutError(), "list_jobs", {})
        with self.assertRaisesRegex(mcp.ToolFailure, "config.json"):
            self.ask(config.ConfigError("config.json: no"), "list_jobs", {})
        damaged = self.db.with_name("damaged.db")
        damaged.write_bytes(b"not a history" * 1000)
        self.db = damaged
        with self.assertRaisesRegex(mcp.ToolFailure, "damaged.db cannot be read"):
            self.ask(ConnectionRefusedError(), "list_jobs", {})


if __name__ == "__main__":
    unittest.main()
