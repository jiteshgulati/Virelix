"""Single-slot administrative evaluation, isolated from account data and usage analytics."""
from __future__ import annotations

import csv
import io
import json
import threading
import time

from backend.config import ROOT
from backend.search.benchmarking import benchmark
from backend.search.evaluation import (EvaluationError, evaluate, fingerprint, load_dataset, manifest,
                                       snapshot_for, validate_artifact)
from backend.search.preprocess import QUERY_POLICY
from backend.storage import atomic_write_text
from backend.web import HttpError, bad_request

KINDS = ("evaluation", "benchmark")
MAX_DOCUMENTS = 250
MAX_CHARACTERS = 4_000_000
MAX_SECONDS = 45
KEEP_RUNS = 8


def source_revision(root=ROOT):
    """Fingerprint the source used for measurement, including uncommitted changes."""
    modules = ("engine", "index", "preprocess", "loader", "snippets", "evaluation", "benchmarking")
    files = [root / "backend" / "search" / f"{name}.py" for name in modules]
    files.append(root / "backend" / "services" / "search.py")
    return "sha256:" + fingerprint([file.read_text(encoding="utf-8") for file in files])


def evaluation_csv(report):
    keys = ("id", "text", "mode", "type", "relevant", "returned", "precision_at_5", "recall_at_5",
            "reciprocal_rank", "first_relevant_rank")
    return _csv(report["queries"], keys)


def benchmark_csv(report):
    rows = report["samples"]
    return _csv(rows, tuple(rows[0]) if rows else ("query", "indexed_ns", "sequential_ns"))


def _csv(rows, keys):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(keys)
    for row in rows:
        values = [row.get(key) for key in keys]
        # Protect spreadsheet consumers, including locally edited query data.
        writer.writerow(["'" + val if isinstance(val, str) and val.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else val
                         for val in values])
    return stream.getvalue()


class SearchQuality:
    def __init__(self, corpus, data_dir, audit, dataset_dir=None):
        self.corpus = corpus
        self.path = data_dir / "search-quality.json"
        self.dataset_dir = dataset_dir or ROOT / "evaluation"
        self.audit = audit
        self.lock = threading.RLock()
        self.active = None
        self.last_failure = None
        self.state = None
        self.snapshot_cache = None

    def _load(self):
        if self.state is None:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if (not isinstance(data, dict) or not isinstance(data.get("history"), list)
                        or len(data["history"]) > KEEP_RUNS
                        or any(not isinstance(entry, dict) or any(not isinstance(entry.get(key), str)
                               for key in ("id", "kind", "executed_at", "dataset_version", "corpus_fingerprint"))
                               for entry in data["history"])):
                    raise EvaluationError("The saved Search Quality history is invalid.")
                for kind in KINDS:
                    if kind in data:
                        validate_artifact(data[kind], kind)
                self.state = data
            except FileNotFoundError:
                self.state = {"history": []}
            except (ValueError, OSError):
                self.state = {"history": []}
                self.last_failure = "Saved reports could not be read. Run a new evaluation or benchmark."
        return self.state

    def _inputs(self):
        index, by_id = self.corpus.snapshot()
        if index is None:
            raise EvaluationError("The shared search index is unavailable.")
        if len(by_id) > MAX_DOCUMENTS or sum(doc.char_count for doc in by_id.values()) > MAX_CHARACTERS:
            raise EvaluationError("This corpus exceeds the dashboard run limit.")
        docs = tuple(by_id.values())
        with self.lock:
            cached = self.snapshot_cache
            if not cached or cached[0] is not index or cached[1] is not by_id:
                cached = (index, by_id, manifest(docs, index))
                self.snapshot_cache = cached
        data = load_dataset(self.dataset_dir)
        return index, docs, data, cached[2]

    def status(self):
        available, reason, corpus, data = False, None, None, None
        try:
            _, _, data, corpus = self._inputs()
            snapshot_for(data, corpus)
            available = True
        except EvaluationError as exc:
            reason = str(exc)
        with self.lock:
            stored = self._load()
            result = {"running": self.active, "last_failure": self.last_failure,
                      "can_run": available, "reason": reason, "history": list(stored["history"]),
                      "current_corpus": corpus["fingerprint"] if corpus else None,
                      "current_documents": corpus["document_count"] if corpus else None}
            for kind in KINDS:
                report = stored.get(kind)
                result[kind] = None if not report else {
                    **{k: v for k, v in report.items() if k not in ("queries", "samples")},
                    "stale": not available or report["corpus"]["fingerprint"] != corpus["fingerprint"]
                    or report["dataset_fingerprint"] != data["fingerprint"]
                    or report["corpus"]["settings"] != corpus["settings"]
                    or report.get("query_policy") != QUERY_POLICY,
                }
            return result

    def report(self, kind):
        if kind not in KINDS:
            raise HttpError(404, "not_found", "Report not found.")
        with self.lock:
            value = self._load().get(kind)
            if value is None:
                raise HttpError(404, "no_report", "No completed report is available.")
            return value

    def start(self, kind, params, actor):
        if kind not in KINDS:
            raise HttpError(404, "not_found", "Report not found.")
        if (set(params) - ({"repetitions"} if kind == "benchmark" else set())
                or type(params.get("repetitions", 30)) is not int or not 1 <= params.get("repetitions", 30) <= 50):
            raise bad_request("Choose between 1 and 50 benchmark repetitions.")
        with self.lock:
            if self.active:
                raise HttpError(409, "quality_running", "A Search Quality run is already in progress.")
            try:
                index, docs, dataset, corpus = self._inputs()
                snapshot_for(dataset, corpus)
            except EvaluationError as exc:
                raise HttpError(409, "quality_dataset_mismatch", str(exc)) from None
            self.active = kind
            self.last_failure = None
            worker = threading.Thread(target=self._run, args=(kind, index, docs, dataset, params.get("repetitions", 30)),
                                      daemon=True, name="virelix-quality")
            try:
                worker.start()
            except RuntimeError:
                self.active = None
                raise HttpError(503, "quality_busy", "The run could not start. Try again.") from None
        self.audit.log(actor, f"quality.{kind}_started", "shared corpus")
        return {"running": kind}

    def _run(self, kind, index, docs, dataset, repetitions):
        deadline = time.monotonic() + MAX_SECONDS

        def check():
            if time.monotonic() > deadline:
                raise EvaluationError("The run reached its time limit. The previous report is still available.")

        try:
            revision = source_revision()
            if kind == "evaluation":
                report = evaluate(index, docs, dataset, revision, check)
            else:
                report = benchmark(index, docs, dataset, revision, repetitions=repetitions, check=check)
            check()
            validate_artifact(report, kind)
            with self.lock:
                state = self._load()
                entry = {key: report[key] for key in ("id", "kind", "executed_at", "dataset_version")}
                entry["corpus_fingerprint"] = report["corpus"]["fingerprint"]
                updated = {**state, kind: report, "history": [entry, *state["history"]][:KEEP_RUNS]}
                atomic_write_text(self.path, json.dumps(updated, ensure_ascii=False, allow_nan=False))
                self.state = updated
        except EvaluationError as exc:
            with self.lock:
                self.last_failure = str(exc)
        except Exception:
            with self.lock:
                self.last_failure = "The run failed. The previous completed report remains available."
        finally:
            with self.lock:
                self.active = None
