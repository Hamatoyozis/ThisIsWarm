"""One set of answers for the page, the JSON API, the MCP server and the command line.

Every method that has a name without an underscore is a tool: it takes a dictionary of arguments and
returns a dictionary. mcp.py gives the tools their names and descriptions.
"""
from __future__ import annotations

from . import __version__
from .answers.actions import Actions
from .answers.common import RequestError, iso, number
from .answers.computer import Computer
from .answers.live import Live
from .answers.past import Past

__all__ = ["RequestError", "Service"]

YEAR = 60 * 24 * 365  # minutes
CHART = ["cpu_temp_max", "gpu_temp", "cpu_power", "gpu_power", "cpu_load", "gpu_load"]


class Service(Live, Past, Computer, Actions):
    def dashboard(self, args: dict | None = None) -> dict:
        """Everything a dashboard draws, in one call."""
        args = args or {}
        minutes = number(args.get("minutes", 60), "minutes", 1, YEAR)
        full = args.get("full", True)
        out = {"version": __version__, "look": self.look.short(), "current": self.current()}
        if self.software:
            out["leaders"] = self.software.leaders()
            out["closing"] = self.software.closer.view()
        live = self.live
        with self._reader() as r:
            sensors = self.heat.sensors(r, live)
            out["heat_now"] = self.heat.now(sensors, live)
            out["measuring"] = [
                {
                    "id": job["id"],
                    "name": job["name"],
                    "note": job["note"],
                    "started": iso(job["started"]),
                    "ts": job["started"],
                    "before": self.heat.before(r, sensors, job),
                }
                for job in r.jobs(20)
                if job["ended"] is None
            ]
            if full:
                out["heat"] = self._heat_view(r, sensors, minutes)
                out["measurements"] = self._measurements(r, sensors)
        if full:
            out |= {
                "history": self.history({"minutes": minutes, "metrics": CHART, "points": 240}),
                "peaks": self.peaks({"minutes": minutes, "limit": 5}),
                "alerts": self.alert_list({"limit": 8}),
                "jobs": self.job_list({"limit": 8}),
                "findings": self.findings({"severity": "info", "limit": 60}),
                "system": self.system({"days": 30}),
                "software": self._software_view() if self.software else None,
                "muted_until": iso(self.store.muted()) if self.store else None,
            }
        return out
