"""Search telemetry service: what is collected, when, from whom, and who may see it.

Collection policy (also shown to members in Settings → Privacy and documented in docs/search-analytics.md):

* Usage events are written only when the Owner has switched collection on for the installation
  **and** the member has opted in. Both are off by default.
* Only intentional search submissions carry an event ID; paging, sorting, filter changes, the
  extractive overview and reloads of the same submission never create another event.
* Only shared-corpus searches are eligible. A search that read the member's private index (they have
  attachments and "My attachments" was searched) is not logged at all, so nothing derived from
  private files can reach analytics.
* Events contain no user ID, email or session. Raw query text is readable only by the Owner (export);
  Admins see aggregates.
* Benchmark traces are a separate dataset produced from a fixed, non-sensitive query set.
"""

from __future__ import annotations

import csv
import io
import sys
import threading
import time
from datetime import datetime, timezone

from backend.services.common import iso, now
from backend.storage import JsonStore
from backend.telemetry import benchmark
from backend.telemetry.events import TIMING_SCOPE, make_event, normalise_event_id
from backend.telemetry.store import EventLog, EventLogError
from backend.web import bad_request

PRUNE_INTERVAL_S = 6 * 3600
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
RAW_EXPORT_COLUMNS = ("timestamp", "dataset", "event_id", "query", "normalized_terms", "token_count", "matching_mode",
                      "categories", "result_count", "response_time_ms", "source", "benchmark_run", "query_class")


def csv_safe(value) -> str:
    """Neutralise spreadsheet formula injection in user-controlled text."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(CSV_FORMULA_PREFIXES) else text


class AnalyticsService:
    def __init__(self, cfg, db, corpus, workspace, search, auditor):
        self.cfg = cfg
        self.corpus = corpus
        self.ws = workspace
        self.search = search
        self.audit = auditor
        base = db.data_dir / "analytics"
        self.dir = base
        self.settings = JsonStore(base / "settings.json", lambda: {"collection_enabled": False})
        self.logs = {"usage": EventLog(base / "usage_events.jsonl"), "benchmark": EventLog(base / "benchmark_events.jsonl")}
        self.runs = JsonStore(base / "benchmark_runs.json", list)
        self._prune_lock = threading.Lock()
        self._last_prune = 0.0
        self.outcomes: dict = {}          # in-memory counters of logging decisions (no query text)
        self.prune()

    # -- policy ----------------------------------------------------------------
    @property
    def retention_days(self) -> int:
        return self.cfg.analytics_retention_days

    def collection_enabled(self) -> bool:
        return bool(self.settings.read().get("collection_enabled"))

    def set_collection(self, actor: dict, enabled) -> dict:
        if not isinstance(enabled, bool):
            raise bad_request("enabled must be true or false.", "validation_error")
        with self.settings.update() as s:
            changed = s.get("collection_enabled") != enabled
            s["collection_enabled"] = enabled
            s["changed_at"] = iso(now())
        if changed:
            self.audit.log(actor, "analytics.collection_enabled" if enabled else "analytics.collection_disabled", "platform")
        return self.policy()

    def opted_in_members(self) -> int:
        return sum(1 for u in self.ws.db.users.read().values()
                   if (u.get("prefs") or {}).get("share_search_analytics") and u.get("status") == "active")

    def notice(self) -> dict:
        """What a member is told before opting in."""
        return {
            "collection_enabled": self.collection_enabled(),
            "retention_days": self.retention_days,
            "collected": ["the words you searched for", "matching mode and subject filters", "number of results",
                          "how long the search took", "the time of the search"],
            "not_collected": ["your name, email or account", "searches that include your private files",
                              "documents you open, save or collect"],
            "visible_to": "The Owner can read individual queries; Admins see only totals and aggregate statistics.",
        }

    def policy(self) -> dict:
        s = self.settings.read()
        return {
            "collection_enabled": bool(s.get("collection_enabled")),
            "changed_at": s.get("changed_at"),
            "retention_days": self.retention_days,
            "opted_in_members": self.opted_in_members(),
            "datasets": {name: log.stats() for name, log in self.logs.items()},
            "benchmark_runs": len(self.runs.read()),
            "write_failures": sum(log.write_failures for log in self.logs.values()),
            "timing_scope": TIMING_SCOPE,
            "storage": "data/analytics/ (JSON Lines; never committed)",
        }

    # -- usage events ------------------------------------------------------------
    def _count(self, outcome: str) -> str:
        self.outcomes[outcome] = self.outcomes.get(outcome, 0) + 1
        return outcome

    def record_search(self, user: dict, result: dict, *, sources: list, categories: list, event_id) -> str:
        """Log one search submission if it's eligible. Returns the decision (for tests and counters)."""
        if event_id is None or event_id == "":
            return self._count("not_submitted")
        eid = normalise_event_id(event_id)
        if not eid:
            return self._count("invalid_event_id")
        if not self.collection_enabled():
            return self._count("collection_off")
        if not (user.get("prefs") or {}).get("share_search_analytics"):
            return self._count("not_opted_in")
        if "attachments" in sources and self.ws.list_attachments(user["id"]):
            return self._count("private_sources")
        if "corpus" not in sources:
            return self._count("private_sources")
        event = make_event(dataset="usage", event_id=eid, query=result["query"], terms=result["terms"],
                           token_count=result["token_count"], mode=result["mode"], categories=categories,
                           result_count=result["total"], response_time_ms=result["elapsed_ms"])
        try:
            stored = self.logs["usage"].append(event)
        except EventLogError as exc:
            print(f"[virelix] search analytics: event not stored ({exc.__class__.__name__})", file=sys.stderr)
            return self._count("write_failed")
        self._maybe_prune()
        return self._count("recorded" if stored else "duplicate")

    # -- benchmark ---------------------------------------------------------------
    def run_benchmark(self, actor: dict | None, repetitions=3) -> dict:
        if not isinstance(repetitions, int) or isinstance(repetitions, bool) or not 1 <= repetitions <= benchmark.MAX_REPETITIONS:
            raise bad_request(f"repetitions must be a whole number from 1 to {benchmark.MAX_REPETITIONS}.", "validation_error")
        events, record = benchmark.run(self.search, self.corpus, repetitions=repetitions)
        try:
            stored = self.logs["benchmark"].extend(events)
        except EventLogError:
            raise bad_request("The benchmark trace couldn't be saved. Check that the data folder is writable.", "write_failed")
        record["stored_events"] = stored
        with self.runs.update() as runs:
            runs.append(record)
        if actor:
            self.audit.log(actor, "analytics.benchmark_run", record["run_id"], events=stored)
        return record

    def benchmark_runs(self) -> list:
        return self.runs.read()

    # -- retention and reset -------------------------------------------------------
    def _maybe_prune(self) -> None:
        if time.monotonic() - self._last_prune > PRUNE_INTERVAL_S:
            self.prune()

    def prune(self) -> dict:
        with self._prune_lock:
            self._last_prune = time.monotonic()
            return {name: log.prune(self.retention_days) for name, log in self.logs.items()}

    def reset(self, actor: dict, dataset) -> dict:
        if dataset not in self.logs:
            raise bad_request("dataset must be usage or benchmark.", "validation_error")
        removed = self.logs[dataset].reset()
        if dataset == "benchmark":
            with self.runs.update() as runs:
                runs.clear()
        self.audit.log(actor, "analytics.reset", dataset, removed=removed)
        return {"dataset": dataset, "removed": removed}

    # -- raw export (Owner only) ---------------------------------------------------
    def export_raw_csv(self, dataset) -> tuple[str, str]:
        if dataset not in self.logs:
            raise bad_request("dataset must be usage or benchmark.", "validation_error")
        events, _ = self.logs[dataset].read_events()
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(RAW_EXPORT_COLUMNS)
        for e in events:
            row = dict(e)
            row["normalized_terms"] = " ".join(e.get("normalized_terms") or [])
            row["categories"] = "; ".join(e.get("categories") or [])
            w.writerow([csv_safe(row.get(c)) for c in RAW_EXPORT_COLUMNS])
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
        return buf.getvalue(), f"virelix-{dataset}-events-{stamp}.csv"
