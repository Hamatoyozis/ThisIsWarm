"""The running monitor: its parts, the order in which they start, and how they stop."""
from __future__ import annotations

import ctypes
import logging
import threading

from . import config
from .alerts import AlertEngine
from .api import Server
from .collector import Collector
from .findings import Findings
from .service import Service
from .software import Software
from .store import Store
from .system import stop_scripts
from .watch import Watcher

log = logging.getLogger("thisiswarm")

STEP = 0.5  # seconds. Python on Windows sees a Ctrl+C only between two waits


class Monitor:
    def __init__(self, cfg: dict) -> None:
        self._done = threading.Event()
        self.service = Service(cfg, config.DB_FILE)
        # The port is taken first: it is also what stops a second copy from running.
        self.server = self._take_port(cfg["port"])
        url = self.server.service_url()
        store = Store(config.DB_FILE)
        findings = Findings(cfg, store, url)
        alerts = AlertEngine(cfg, store, url, findings)
        self.collector = Collector(cfg, store, alerts, findings)
        self.watcher = Watcher(cfg, store, findings)
        self.software = Software(cfg, store, findings)
        self.software.closer.look = self.service.look
        self.service.store = store
        self.service.collector = self.collector
        self.service.watcher = self.watcher
        self.service.software = self.software
        self._alive = None

    def _take_port(self, port: int) -> Server:
        try:
            return Server(port, self.service, self._done.set)
        except OSError as e:
            raise OSError(
                f"port {port} cannot be used, because this monitor, another program or Windows has"
                " it. Another 'port' can be chosen in config.json"
            ) from e

    def start(self) -> None:
        # The sensor reader runs as administrator and ends by itself a minute after this mutex is
        # gone.
        self._alive = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\ThisIsWarm-running")
        self.collector.start()
        self.watcher.start()
        self.software.start()
        threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 1.0}, daemon=True
        ).start()
        log.info("running on %s", self.server.service_url())

    def wait(self) -> None:
        """Until somebody asks it to stop, over HTTP or with Ctrl+C."""
        try:
            while not self._done.wait(STEP):
                pass
        except KeyboardInterrupt:
            pass

    def stop(self) -> None:
        self.server.shutdown()
        # A question that is still being answered must not reach into parts that have stopped.
        self.service.store = None
        self.service.collector = None
        self.service.watcher = None
        self.service.software = None
        # They are all told first, and only then waited for: a slow check of one then takes no time
        # from the others.
        parts = (self.software, self.watcher, self.collector)
        for part in parts:
            part.stop_event.set()
        stop_scripts()
        for part in parts:
            part.stop()
        ctypes.windll.kernel32.CloseHandle(self._alive)
        log.info("stopped")
