"""Alert rules and Windows notifications."""
from __future__ import annotations

import base64
import logging
import os
import subprocess
import threading
from xml.sax.saxutils import escape, quoteattr

from . import own
from .lang import pack, t
from .store import METRICS, MINUTE, Store, as_json
from .system import POWERSHELL

log = logging.getLogger("thisiswarm.alerts")

# Windows shows a notification only for an app it knows. PowerShell is already registered, so its id
# is used and nothing has to be registered on the PC.
_TOAST = r"""
$ErrorActionPreference = 'Stop'
$part = 'Windows.UI.Notifications'
$manager = [type]"$part.ToastNotificationManager, $part, ContentType=WindowsRuntime"
$part = 'Windows.Data.Xml.Dom'
$doc = New-Object ([type]"$part.XmlDocument, $part, ContentType=WindowsRuntime")
$doc.LoadXml([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($env:THISISWARM_TOAST)))
$toast = New-Object Windows.UI.Notifications.ToastNotification $doc
$toast.Tag = $env:THISISWARM_TAG
$toast.Group = 'ThisIsWarm'
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
$notifier = $manager::CreateToastNotifier($app)
$notifier.Show($toast)
"setting=$($notifier.Setting)"
"""


def toast(title: str, body: str, url: str | None = None, tag: str = "alert") -> dict:
    """Show a Windows notification.

    Returns {ok, detail}; Windows may still hide it (Focus Assist).
    """
    launch = ""
    if url:
        launch = f' activationType="protocol" launch={quoteattr(url)}'
    xml = (
        f'<toast{launch}><visual><binding template="ToastGeneric">'
        f"<text>{escape(title)}</text><text>{escape(body)}</text>"
        "</binding></visual></toast>"
    )
    # the texts go in the environment, so that nothing in them is ever run as a command
    env = {
        **os.environ,
        "THISISWARM_TOAST": base64.b64encode(xml.encode("utf-8")).decode("ascii"),
        "THISISWARM_TAG": tag[:16],
    }
    script = base64.b64encode(_TOAST.encode("utf-16-le")).decode("ascii")
    try:
        done = subprocess.run(
            [POWERSHELL, "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
            env=env,
            cwd=os.path.dirname(POWERSHELL),
            capture_output=True,
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "detail": str(e)}
    is_ok = done.returncode == 0
    said = (done.stdout if is_ok else done.stderr).decode("utf-8", "replace").strip()
    return {"ok": is_ok, "detail": said[-400:]}


def _text(value: float, unit: str) -> str:
    return f"{value:g}{unit}" if unit in ("°C", "%") else f"{value:g} {unit}"


def watched(rule: dict, sample: dict) -> tuple[float | None, str]:
    """What a rule looks at, and its unit."""
    metric = rule["metric"]
    if metric.startswith("own:"):
        return own.measured(metric, sample)
    return sample.get(metric), "°C" if metric == "disk_margin" else METRICS[metric][0]


class AlertEngine:
    def __init__(self, cfg: dict, store: Store, url: str, findings=None) -> None:
        self.cfg = cfg
        self.store = store
        self.url = url  # the page that a notification opens
        self.findings = findings
        self.rules = cfg["alerts"]
        self.active: dict[str, dict] = {}  # rule id -> the alert in progress
        self._since: dict[str, int] = {}  # rule id -> when the condition began
        self._notified: dict[str, int] = {}  # rule id -> the last notification
        self._had: set[str] = set()  # metrics that gave a reading since the start
        # When an alert ended that a stopped monitor left open is not known: it ends at its start.
        store.execute("UPDATE alerts SET ended=started WHERE ended IS NULL")
        store.execute("UPDATE findings SET state='over' WHERE kind='alert' AND state='open'")
        # The quiet time also holds across a restart of the monitor.
        for row in store.con.execute(
            "SELECT rule, max(started) last FROM alerts WHERE notified=1 GROUP BY rule"
        ):
            self._notified[row["rule"]] = row["last"]

    @staticmethod
    def _is_breached(rule: dict, value: float | None, is_active: bool) -> bool:
        if rule.get("missing"):
            return value is None
        if value is None:
            return is_active  # no reading: keep the current state, do not invent an end
        if "above" in rule:
            limit = rule.get("clear_below", rule["above"]) if is_active else rule["above"]
            return value >= limit
        limit = rule.get("clear_above", rule["below"]) if is_active else rule["below"]
        return value <= limit

    def check(self, sample: dict) -> None:
        for rule in self.rules:
            value = watched(rule, sample)[0]
            if value is not None:
                self._had.add(rule["metric"])
            elif rule.get("missing") and rule["metric"] not in self._had:
                # Never measured since the start: this PC does not give it, or the reader was not
                # started. The page says so; it is not a fault.
                continue
            self._check_rule(rule, value, sample)

    def _check_rule(self, rule: dict, value: float | None, sample: dict) -> None:
        name, ts = rule["id"], sample["ts"]
        alert = self.active.get(name)
        if not self._is_breached(rule, value, alert is not None):
            self._since.pop(name, None)
            if alert:
                self._end(name, alert, ts)
        elif alert:
            self._keep_worst(rule, alert, value)
        else:
            # a beginning in the future means that the clock moved back
            began = min(ts, self._since.get(name, ts))
            self._since[name] = began
            if ts - began >= rule.get("for_seconds", 0) * 1000:
                self._start(rule, sample, value, began)

    def _end(self, name: str, alert: dict, ts: int) -> None:
        self.store.execute(
            "UPDATE alerts SET ended=?, worst=? WHERE id=?", (ts, alert["worst"], alert["id"])
        )
        if self.findings:
            self.findings.over(f"alert:{alert['id']}")
        del self.active[name]

    def _keep_worst(self, rule: dict, alert: dict, value: float | None) -> None:
        if value is None:
            return
        worst = alert["worst"]
        if worst is not None:
            is_worse = value < worst if "below" in rule else value > worst
            if not is_worse:
                return
        alert["worst"] = value
        self.store.execute("UPDATE alerts SET worst=? WHERE id=?", (value, alert["id"]))

    def _may_notify(self, rule: dict, ts: int) -> bool:
        if not self.cfg["notifications"] or not rule.get("notify", True) or self.store.muted():
            return False
        last = self._notified.get(rule["id"])
        quiet = self.cfg["notify_again_after_minutes"] * MINUTE
        return last is None or not 0 <= ts - last <= quiet

    def _start(self, rule: dict, sample: dict, value: float | None, began: int) -> None:
        name, ts = rule["id"], sample["ts"]
        title, severity = rule.get("title", name), rule.get("severity", "warning")
        top, unit = sample.get("top") or [], watched(rule, sample)[1]
        load = {key: sample.get(key) for key in ("cpu_power", "cpu_load")}
        alert = self.store.execute(
            """INSERT INTO alerts(rule, title, severity, metric, threshold, started, worst, detail)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                name,
                title,
                severity,
                rule["metric"],
                rule.get("above", rule.get("below")),
                began,
                value,
                as_json({"top": top, "unit": unit, **load}),
            ),
        )
        self.active[name] = {"id": alert, "worst": value}
        log.warning("alert %s value=%s", name, value)
        if self.findings:
            self.findings.add(
                f"alert:{alert}",
                "alert",
                severity,
                title,
                self._describe(rule, value, unit),
                "ThisIsWarm",
                began,
                ts,
                1,
                {
                    "alert_id": alert,
                    "metric": rule["metric"],
                    "value": value,
                    **load,
                    "top_programs": [program["name"] for program in top[:5]],
                },
                "open",
                notify=False,
            )
        if self._may_notify(rule, ts):
            self._notified[name] = ts
            args = (rule, value, unit, top, alert)
            threading.Thread(target=self._notify, args=args, daemon=True).start()

    @staticmethod
    def _describe(rule: dict, value: float | None, unit: str) -> str:
        if value is None:
            return pack("The temperature was not measured.")
        if rule["metric"] == "disk_margin":
            return pack("{0} left to the maker's limit.", _text(value, unit))
        return pack("{0} was measured.", _text(value, unit))

    def _notify(
        self, rule: dict, value: float | None, unit: str, top: list[dict], alert: int
    ) -> None:
        if rule.get("missing"):
            body = t(
                "The temperature is not being measured. The control centre starts the sensor"
                " reader, and Windows asks for an administrator's approval."
            )
        elif rule["metric"] == "disk_margin":
            body = t("{0} left to the maker's warning limit.", f"{value:g}°C")
        else:
            limit = rule["above"] if "above" in rule else rule["below"]
            body = t(
                "{0} was measured, and the limit is {1}.", _text(value, unit), _text(limit, unit)
            )
            if top:
                names = ", ".join(program["name"] for program in top[:3])
                body += " " + t("The busiest: {0}.", names)
        shown = toast(t(rule.get("title", rule["id"])), body, self.url, rule["id"])
        if shown["ok"]:
            self.store.execute("UPDATE alerts SET notified=1 WHERE id=?", (alert,))
        else:
            log.error("notification failed: %s", shown["detail"])
