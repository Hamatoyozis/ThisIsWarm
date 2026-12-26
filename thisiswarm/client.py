"""Ask the running monitor; when it is stopped, answer from the stored history."""
from __future__ import annotations

import http.client
import json
import sqlite3

from . import config
from .mcp import TOOLS, ToolFailure

#: what request() raises when the monitor is not there
NO_ANSWER = (OSError, http.client.HTTPException)


def request(
    method: str, path: str, body: dict | None = None, timeout: float = 15
) -> tuple[int, dict]:
    connection = http.client.HTTPConnection(config.HOST, config.load()["port"], timeout=timeout)
    data = json.dumps(body or {}).encode() if method == "POST" else None
    headers = {"Content-Type": "application/json", "X-ThisIsWarm": "1"}
    try:
        connection.request(method, path, data, headers)
        response = connection.getresponse()
        answer = response.read()
        if response.getheader("X-ThisIsWarm") != "1":
            raise ConnectionError("another program is using the monitor's port")
        return response.status, json.loads(answer)
    finally:
        connection.close()


def is_running() -> bool:
    try:
        status, _ = request("GET", "/api/ping", timeout=2)
    except NO_ANSWER:
        return False
    return status == 200


def call_tool(name: str, args: dict) -> dict:
    try:
        status, answer = request("POST", f"/api/tool/{name}", args)
    except config.ConfigError as e:
        raise ToolFailure(str(e)) from e
    except TimeoutError as e:
        raise ToolFailure("the monitor did not answer in time") from e
    except NO_ANSWER:
        return _from_history(name, args)
    if status != 200:
        raise ToolFailure(answer.get("error", f"the monitor answered with status {status}"))
    return answer


def _from_history(name: str, args: dict) -> dict:
    from .service import RequestError, Service

    _, method = TOOLS[name]
    try:
        return getattr(Service(config.load(), config.DB_FILE), method)(args)
    except RequestError as e:
        raise ToolFailure(str(e)) from e
    except sqlite3.DatabaseError as e:
        raise ToolFailure(f"the history in {config.DB_FILE} cannot be read: {e}") from e
