"""HTTP on 127.0.0.1 only: the dashboard, the JSON API and MCP over HTTP.

A web page open in a browser can also send requests to 127.0.0.1. So the Host header must be this
server's own (stops DNS rebinding), a request from another site's page is refused, and no CORS
header is ever sent (another site can never read an answer).
"""
from __future__ import annotations

import logging
import re
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

from . import __version__, arguments, config, mcp
from .alerts import toast
from .lang import t
from .service import RequestError, Service

log = logging.getLogger("thisiswarm.api")
WEB = config.ROOT / "web"
MAX_BODY = 256 * 1024  # bytes
JSON = "application/json; charset=utf-8"
#: what the page may do: load its own files, and ask nobody but this server
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline';"
    " img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none';"
    " base-uri 'none'; form-action 'none'"
)
#: the page, and the files beside it that it may load. Nothing else in the folder is served
PAGE = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    **{
        f"/{name}": (name, "image/svg+xml")
        for name in ("icon.svg", "logo-on-dark.svg", "logo-on-light.svg")
    },
}
SCRIPT = re.compile(r"/js/([a-z][a-z-]{0,39}\.js)")
MODEL = re.compile(
    r"/models/([a-z0-9][a-z0-9-]{0,39})/(board\.bin|board-pcb\.jpg|board-parts\.jpg)"
)
#: GET /api/<path> -> tool
PATHS = {
    "current": "get_current",
    "history": "get_history",
    "peaks": "get_peaks",
    "alerts": "get_alerts",
    "jobs": "list_jobs",
    "job": "job_report",
    "status": "get_status",
    "findings": "get_findings",
    "system": "get_system",
    "windows-log": "get_windows_log",
    "sensors": "get_sensors",
    "heat": "get_heat",
    "programs": "get_programs",
    "startup": "get_startup",
    "report": "get_hardware_report",
    "look": "get_look",
    "dashboard": "get_dashboard",
}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # on Windows, True would let a second program take the same port
    request_queue_size = 64  # a page asks for all of its files at once, and the default is 5

    def __init__(self, port: int, service: Service, on_shutdown: Callable[[], None]) -> None:
        self.service = service
        self.on_shutdown = on_shutdown
        super().__init__((config.HOST, port), Handler)

    def server_bind(self) -> None:
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def service_url(self) -> str:
        return f"http://{config.HOST}:{self.server_address[1]}/"

    def handle_error(self, request, client_address) -> None:
        if isinstance(sys.exc_info()[1], OSError):
            log.debug("connection dropped", exc_info=True)
        else:
            log.error("a request failed", exc_info=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = f"ThisIsWarm/{__version__}"
    sys_version = ""
    timeout = 60  # seconds without a word from the other side
    server: Server

    def log_message(self, *args) -> None:
        pass

    # -- plumbing ---------------------------------------------------------

    def _send(self, status: int, body: bytes, kind: str, extra: dict | None = None) -> None:
        headers = {
            "Content-Type": kind,
            "Content-Length": str(len(body)),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin",
            "X-ThisIsWarm": "1",
            **(extra or {}),
        }
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: object) -> None:
        self._send(status, mcp.encoded(data), JSON)

    def _refuse(self, status: int, text: str) -> None:
        self.close_connection = True
        self._json(status, {"error": text})

    def _is_local(self) -> bool:
        """Whether this PC asks, and not the page of another site. If not, it is refused here."""
        problem = self._foreign()
        if problem:
            self._refuse(403, problem)
        return problem is None

    def _foreign(self) -> str | None:
        port = self.server.server_address[1]
        own = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if (self.headers.get("Host") or "").lower() not in own:
            return "this server answers only to 127.0.0.1"
        # a browser says when a request comes from another site, also when it is a plain GET. What
        # is allowed is a link on another site that opens the page itself
        is_link = self.path == "/" and self.headers.get("Sec-Fetch-Mode") == "navigate"
        if self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site") and not is_link:
            return "requests from other sites are refused"
        origin = self.headers.get("Origin")
        if origin is not None and origin.lower() not in {f"http://{host}" for host in own}:
            return "requests from other sites are refused"
        return None

    def _body(self) -> bytes | None:
        """What a POST request holds, or None when it was refused."""
        if self.headers.get("Transfer-Encoding"):
            self._refuse(411, "the request needs a Content-Length")
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self._refuse(413, "the request is too large or has no valid length")
            return None
        return self.rfile.read(length)

    def _tool(self, name: str, args: dict) -> dict:
        _, method = mcp.TOOLS[name]
        try:
            return getattr(self.server.service, method)(args)
        except RequestError as e:
            raise mcp.ToolFailure(str(e)) from e
        except Exception as e:
            log.exception("tool %s failed", name)
            raise mcp.ToolFailure(
                f"internal error in the monitor ({type(e).__name__}); see {config.LOG_FILE}"
            ) from e

    def _answer(self, tool: str, given: object) -> None:
        try:
            self._json(200, self._tool(tool, mcp.checked(tool, given)))
        except mcp.ToolFailure as e:
            self._json(400, {"error": str(e)})

    # -- routes -----------------------------------------------------------

    def do_GET(self) -> None:
        if not self._is_local():
            return
        path, _, query = self.path.partition("?")
        file, kind = self._file(path)
        question = path.removeprefix("/api/")
        if file and file.is_file():
            self._send(200, file.read_bytes(), kind, {"Content-Security-Policy": POLICY})
        elif path == "/api/ping":
            self._json(200, {"ok": True, "version": __version__})
        elif path == f"/api/{question}" and question in PATHS:
            tool = PATHS[question]
            definition, _ = mcp.TOOLS[tool]
            self._answer(tool, arguments.from_address(definition["inputSchema"], query))
        elif path == "/mcp":
            self._send(405, b"", "text/plain", {"Allow": "POST"})  # there is no stream of events
        else:
            self._json(404, {"error": f"unknown path. Try /api/{', /api/'.join(PATHS)}"})

    def _file(self, path: str) -> tuple[Path | None, str]:
        """The file of the page behind an address, which may be missing, and its type."""
        if path in PAGE:
            name, kind = PAGE[path]
            return WEB / name, kind
        if script := SCRIPT.fullmatch(path):
            return WEB / "js" / script[1], "text/javascript; charset=utf-8"
        model = MODEL.fullmatch(path)
        folder = model and self.server.service.look.model_folder(model[1])
        if folder:
            is_picture = model[2].endswith(".jpg")
            return folder / model[2], "image/jpeg" if is_picture else "application/octet-stream"
        return None, ""

    def do_POST(self) -> None:
        # The body is read before anything is refused: a connection that closes with unread data
        # makes Windows drop the answer too.
        raw = self._body()
        if raw is None or not self._is_local():
            return
        kind = (self.headers.get("Content-Type") or "").partition(";")[0]
        if kind.strip().lower() != "application/json":
            self._refuse(415, "Content-Type must be application/json")
            return
        path = self.path.partition("?")[0]
        if path == "/mcp":
            self._mcp(raw or b"{}")
        else:
            self._act(path, raw or b"{}")

    def _mcp(self, raw: bytes) -> None:
        try:
            body = mcp.parse(raw)
        except ValueError:
            self._json(400, mcp.error(mcp.PARSE_ERROR, "Parse error"))
            return
        answer = mcp.reply(body, self._tool)
        if answer is None:
            self._send(202, b"", "application/json")
        else:
            self._json(200, answer)

    def _act(self, path: str, raw: bytes) -> None:
        if self.headers.get("X-ThisIsWarm") != "1":
            self._json(403, {"error": "add the header X-ThisIsWarm: 1"})
            return
        try:
            body = mcp.parse(raw)
        except ValueError:
            self._json(400, {"error": "the request is not valid JSON"})
            return
        tool = path.removeprefix("/api/tool/")
        if not isinstance(body, dict):
            self._json(400, {"error": "the request must be a JSON object"})
        elif path == f"/api/tool/{tool}" and tool in mcp.TOOLS:
            self._answer(tool, body)
        elif path == f"/api/tool/{tool}":
            self._json(404, {"error": f"unknown tool. There are: {', '.join(mcp.TOOLS)}"})
        elif path == "/api/test-notification":
            text = t("This is a test message. The notifications work.")
            self._json(200, toast("ThisIsWarm", text, self.server.service_url(), "test"))
        elif path == "/api/shutdown":
            self._json(200, {"ok": True})
            self.server.on_shutdown()
        else:
            self._json(404, {"error": "unknown path"})
