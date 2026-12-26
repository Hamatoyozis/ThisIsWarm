"""Real MCP calls against the running monitor, over stdio (a new process) and over HTTP.

Run: py -3 tools/check_mcp.py

It marks two short jobs in the history of the monitor, and changes nothing else.
"""
import http.client
import itertools
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
JOB_SECONDS = 7
numbers = itertools.count(1)

ANSWERED = [
    ("get_history", {"minutes": 5, "points": 5}),
    ("get_heat", {}),
    ("get_peaks", {"limit": 2}),
    ("get_alerts", {}),
    ("list_jobs", {"limit": 3}),
    ("get_status", {}),
    ("get_findings", {"limit": 5}),
    ("get_windows_log", {"limit": 5}),
    ("get_system", {"days": 7}),
    ("get_sensors", {}),
    ("get_programs", {"limit": 5}),
    ("get_programs", {"when": "today"}),
    ("get_programs", {"program": "python"}),
    ("get_startup", {"on_only": True}),
    ("get_dashboard", {"minutes": 60}),
    ("get_dashboard", {"full": False}),
]
REFUSED = [
    ("get_history", {"metrics": ["cpu_temperature"]}),
    ("get_history", {"metrics": 5}),
    ("get_history", {"start": "yesterday"}),
    ("get_peaks", {"hours": 3}),
    ("open_window", {"window": "cmd.exe"}),
    ("mark_finding", {"id": 987654321}),
    ("get_windows_log", {"log": "security"}),
    ("get_programs", {"sort": "luck"}),
    ("close_program", {"program": "svchost.exe"}),
    ("close_program", {"program": "no-such-program.exe"}),
]


def message(method: str, params: dict | None = None) -> dict:
    return {"jsonrpc": "2.0", "id": next(numbers), "method": method, "params": params or {}}


def shown(reading: dict) -> str:
    """A value with its unit, or the server's own words when it has none (the reader is off)."""
    if reading.get("available", True):
        return f"{reading['value']} {reading['unit']}"
    return f"{reading['status']}: {reading['reason']}"


class Client:
    """What one way to the server needs: send gives the answer, notify does not wait for one."""

    def __init__(self, label: str, send: Callable, notify: Callable) -> None:
        self.label = label
        self.send = send
        self.notify = notify

    def tool(self, name: str, args: dict) -> dict:
        result = self._call(name, args)
        text = result["content"][0]["text"]
        assert not result["isError"], f"{name}: {text}"
        return json.loads(text)

    def refusal(self, name: str, args: dict) -> str:
        result = self._call(name, args)
        assert result["isError"], f"{name} took {args}"
        return result["content"][0]["text"]

    def _call(self, name: str, args: dict) -> dict:
        return self.send(message("tools/call", {"name": name, "arguments": args}))["result"]

    def check(self) -> None:
        self._handshake()
        self._now()
        job = f"mcp-check-{self.label}"
        self._job(job)
        for name, args in [("job_report", {"job": job}), *ANSWERED]:
            began = time.perf_counter()
            answer = self.tool(name, args)
            took = 1000 * (time.perf_counter() - began)
            print(f"{name}: ok, {took:.0f} ms, {len(json.dumps(answer))} characters")
        for name, args in [("stop_job", {"job": job}), *REFUSED]:
            print(f"refused as expected: {name} -> {self.refusal(name, args)}")

    def _handshake(self) -> None:
        asked = {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "check", "version": "1"},
        }
        began = time.perf_counter()
        hello = self.send(message("initialize", asked))["result"]
        took = 1000 * (time.perf_counter() - began)
        self.notify({"jsonrpc": "2.0", "method": "notifications/initialized"})
        server = hello["serverInfo"]
        print(
            f"\n== {self.label}: {server['name']} {server['version']},"
            f" protocol {hello['protocolVersion']}, handshake {took:.0f} ms"
        )
        tools = self.send(message("tools/list"))["result"]["tools"]
        print("tools:", ", ".join(tool["name"] for tool in tools))

    def _now(self) -> None:
        current = self.tool("get_current", {})
        assert current["available"] and current["fresh"]
        cpu = current["cpu"]
        print(
            f"get_current: CPU {shown(cpu['temp_max'])}, {shown(cpu['package_power'])},"
            f" GPU {shown(current['gpu']['temp'])}, age {current['age_seconds']} s"
        )
        print("  effective clock ->", cpu["effective_clock"]["status"])

    def _job(self, job: str) -> None:
        self.tool("start_job", {"name": job})
        time.sleep(JOB_SECONDS)
        report = self.tool("stop_job", {"job": job})
        hottest = report["metrics"]["cpu_temp_max"]
        heat = f"CPU temperature: {hottest.get('status')} ({hottest.get('reason')})"
        if "max_at" in hottest:
            heat = f"max {hottest['max']} {hottest['unit']} at {hottest['max_at']}"
        programs = (report["hottest_moment"] or {}).get("top_programs", [])
        print(
            f"start_job/stop_job: {report['duration_seconds']} s,"
            f" {report['coverage']['samples']} samples, {heat},"
            f" programs then: {[program['name'] for program in programs[:3]]}"
        )


def over_stdio() -> None:
    process = subprocess.Popen(
        [sys.executable, str(ROOT / "mcp_stdio.py")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        cwd=ROOT.parent,
    )

    def notify(body: dict) -> None:
        process.stdin.write(json.dumps(body).encode() + b"\n")
        process.stdin.flush()

    def send(body: dict) -> dict:
        notify(body)
        answer = json.loads(process.stdout.readline())
        assert answer["id"] == body["id"]
        return answer

    Client("stdio", send, notify).check()
    process.stdin.close()
    print("process ended with code", process.wait(5))


def over_http(port: int) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}

    def post(body: dict) -> tuple[int, bytes]:
        connection.request("POST", "/mcp", json.dumps(body), headers)
        response = connection.getresponse()
        return response.status, response.read()

    def send(body: dict) -> dict:
        _, answer = post(body)
        return json.loads(answer)

    def notify(body: dict) -> None:
        status, _ = post(body)
        print("notification ->", status)

    Client("http", send, notify).check()


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    from thisiswarm import config

    sys.stdout.reconfigure(encoding="utf-8")
    over_stdio()
    over_http(config.load()["port"])
    print("\nall MCP checks passed")
