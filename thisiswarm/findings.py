"""The log of findings: what went wrong on this PC, one row per problem.

A finding has a severity, plain text and the evidence it rests on. Each one is also added to
data/findings.jsonl, one JSON line for everything that happened to it, which nothing here ever
edits.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime

from .alerts import toast
from .lang import unpack
from .store import Store, now_ms

log = logging.getLogger("thisiswarm.findings")

RANK = {"info": 0, "warning": 1, "critical": 2}
STILL_NEWS = 600_000  # ms; nobody is disturbed for something that happened longer ago
LONGEST_TOAST = 180  # characters

_INSERT = """
    INSERT INTO findings(
      key, kind, severity, title, detail, source, first, last, count, evidence, state)
    VALUES (
      :key, :kind, :severity, :title, :detail, :source, :first, :last, :count, :evidence, :state)
"""
_UPDATE = """
    UPDATE findings
    SET first=min(first, :first), last=max(last, :last), count=:count, severity=:severity,
      title=:title, detail=:detail, evidence=:evidence, state=:state
    WHERE id=:id
"""


def clock(ms: int) -> str:
    """A time inside the text of a finding."""
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M:%S")


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000).astimezone().isoformat(timespec="seconds")


class Findings:
    """Writes findings. One row per key: a problem that repeats raises the count of its row."""

    def __init__(self, cfg: dict, store: Store, url: str = "") -> None:
        self.cfg = cfg
        self.store = store
        self.url = url  # where a click on a notification leads
        self.file = store.path.parent / "findings.jsonl"

    def add(
        self,
        key: str,
        kind: str,
        severity: str,
        title: str,
        detail: str,
        source: str,
        first: int,
        last: int | None = None,
        count: int = 1,
        evidence: dict | None = None,
        state: str = "open",
        notify: bool = True,
    ) -> int:
        """Adds a finding, or adds to the one that has this key. Returns its id."""
        last = last or first
        evidence = evidence or {}
        row = {
            "key": key,
            "kind": kind,
            "severity": severity,
            "title": title,
            "detail": detail,
            "source": source,
            "first": first,
            "last": last,
            "count": count,
            "evidence": json.dumps(evidence, ensure_ascii=False),
            "state": state,
        }
        with self.store.lock:
            old = self.store.con.execute("SELECT * FROM findings WHERE key=?", (key,)).fetchone()
            if old:
                fid, event = self._add_to(old, row)
            else:
                fid, event = self.store.execute(_INSERT, row), "new"
        if event:
            self._write(
                event,
                {
                    "id": fid,
                    "kind": kind,
                    "severity": severity,
                    "title": unpack(title, "en"),
                    "detail": unpack(detail, "en"),
                    "source": source,
                    "first": _iso(first),
                    "last": _iso(last),
                    "count": (old["count"] if old else 0) + count,
                    "evidence": evidence,
                },
            )
        is_news = event in ("new", "again") and now_ms() - last < STILL_NEWS
        if notify and is_news and severity == "critical":
            self._notify(fid, title, detail)
        return fid

    def _add_to(self, old: dict, row: dict) -> tuple[int, str | None]:
        """The id, and what the log has to say: 'again', 'repeats', or nothing.

        A problem is open again when it comes back after it was over, or gets worse than it was when
        a person marked it as handled.
        """
        total = old["count"] + row["count"]
        is_back = old["state"] == "over" and row["state"] == "open"
        is_worse = RANK[row["severity"]] > RANK[old["severity"]]
        is_again = is_back or is_worse
        severity = row["severity"] if is_again else old["severity"]
        state = "open" if is_again else old["state"]
        new = row | {"id": old["id"], "count": total, "severity": severity, "state": state}
        self.store.execute(_UPDATE, new)
        if is_again:
            return old["id"], "again"
        has_another_digit = len(str(total)) > len(str(old["count"]))
        return old["id"], "repeats" if has_another_digit else None

    def hold(
        self,
        key: str,
        kind: str,
        severity: str,
        title: str,
        detail: str,
        source: str,
        evidence: dict,
    ) -> None:
        """A condition that is true now: one row that stays open until over() is called.

        It is not counted again at every check.
        """
        with self.store.lock:
            is_known = self.store.con.execute(
                "SELECT 1 FROM findings WHERE key=? AND state<>'over'", (key,)
            ).fetchone()
            count = 0 if is_known else 1
            self.add(key, kind, severity, title, detail, source, now_ms(), None, count, evidence)

    def over(self, key: str) -> None:
        """A condition has ended.

        Also one that a person marked as handled: when it comes back, it is news again.
        """
        with self.store.lock:
            row = self.store.con.execute(
                "SELECT id, title FROM findings WHERE key=? AND state<>'over'", (key,)
            ).fetchone()
            if not row:
                return
            self.store.execute(
                "UPDATE findings SET state='over', last=? WHERE id=?",
                (now_ms(), row["id"]),
            )
        self._write("over", {"id": row["id"], "title": unpack(row["title"], "en")})

    def not_over(self, kind: str) -> list[str]:
        """The keys of the findings of this kind that are not over."""
        with self.store.lock:
            rows = self.store.con.execute(
                "SELECT key FROM findings WHERE kind=? AND state<>'over'", (kind,)
            ).fetchall()
        return [row["key"] for row in rows]

    def mark(
        self, fid: int, handled: bool, note: str | None = None, all_like_it: bool = False
    ) -> list[int]:
        """Marks a finding as handled, or as open again. Returns the ids that were marked.

        all_like_it: also every other one with this title that is not over, from other days.
        """
        state = "handled" if handled else "open"
        with self.store.lock:
            one = self.store.con.execute(
                "SELECT id, kind, title FROM findings WHERE id=?", (fid,)
            ).fetchone()
            if not one:
                return []
            ids = [fid]
            if all_like_it:
                rows = self.store.con.execute(
                    "SELECT id FROM findings WHERE kind=? AND title=? AND (state<>'over' OR id=?)",
                    (one["kind"], one["title"], fid),
                )
                ids = [row["id"] for row in rows]
            for i in ids:
                self.store.execute(
                    "UPDATE findings SET state=?, note=coalesce(?, note) WHERE id=?",
                    (state, note, i),
                )
        self._write(
            "handled" if handled else "reopened",
            {"ids": ids, "title": unpack(one["title"], "en"), "note": note},
        )
        return ids

    def _write(self, event: str, about: dict) -> None:
        """One line in findings.jsonl. The row is already kept, so a file that another program
        holds, or a full disk, must not stop whoever reports a problem."""
        logged = datetime.now().astimezone().isoformat(timespec="seconds")
        line = json.dumps({"logged": logged, "event": event, **about}, ensure_ascii=False)
        try:
            with open(self.file, "a", encoding="utf-8") as file:
                file.write(line + "\n")
        except OSError as e:
            log.warning("a line was not written to %s: %s", self.file.name, e)

    def _notify(self, fid: int, title: str, detail: str) -> None:
        if not self.cfg["notifications"] or self.store.muted():
            return
        text = unpack(detail)[:LONGEST_TOAST]
        threading.Thread(
            target=toast, args=(unpack(title), text, self.url, f"f{fid}"), daemon=True
        ).start()
