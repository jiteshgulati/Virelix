"""Controlled benchmark traces: a fixed, non-sensitive query set executed against the real search service.

Every query below was chosen against the sample corpus so that its class is true (for example the
"zero_result" queries really match nothing). Each run executes the whole set ``repetitions`` times,
in the same order, through ``SearchService.search`` with the same arguments the search page uses
(shared corpus only, relevance order, first page of 10), so the timings have exactly the same scope
as usage events. Results are labelled ``dataset = "benchmark"`` and never mixed with usage events.
"""

from __future__ import annotations

import os
import platform
import time
from datetime import datetime, timezone

from backend.search.preprocess import QUERY_POLICY
from backend.telemetry.events import TIMING_SCOPE, make_event, new_event_id, utc_timestamp

# (query, matching mode, class)
QUERY_SET: tuple = (
    ("index", "any", "common_term"),
    ("search", "any", "common_term"),
    ("data", "any", "common_term"),
    ('"the"', "any", "common_term"),
    ("inverted index", "any", "multi_word"),
    ("hash table", "any", "multi_word"),
    ("term frequency", "any", "multi_word"),
    ("caching strategies", "any", "multi_word"),
    ("session security", "any", "multi_word"),
    ("sorting algorithms", "any", "multi_word"),
    ("python", "any", "single_term"),
    ("binary search", "all", "all_terms"),
    ("distributed systems", "all", "all_terms"),
    ("acid transactions", "all", "all_terms"),
    ("posting lists", "all", "all_terms"),
    ("zipf", "any", "rare_term"),
    ("lemmatization", "any", "rare_term"),
    ("concordance", "any", "rare_term"),
    ("scrum", "any", "rare_term"),
    ("inverted index", "phrase", "exact_phrase"),
    ("search engine", "phrase", "exact_phrase"),
    ("cap theorem", "phrase", "exact_phrase"),
    ("stop words", "phrase", "exact_phrase"),
    ("quokkaphile", "any", "zero_result"),
    ("blockchain", "any", "zero_result"),
    ("zzqxvv index", "all", "zero_result"),
)
PER_PAGE = 10
MAX_REPETITIONS = 10


def environment() -> dict:
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "os": platform.system(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "processor": platform.processor() or None,
        "cpu_count": os.cpu_count(),
        "timer": "time.perf_counter()",
        "timer_resolution_s": time.get_clock_info("perf_counter").resolution,
    }


def run(search_service, corpus, *, repetitions: int = 3) -> tuple[list[dict], dict]:
    """Execute the query set; return ``(events, run_record)``."""
    if not 1 <= repetitions <= MAX_REPETITIONS:
        raise ValueError(f"repetitions must be between 1 and {MAX_REPETITIONS}")
    index, _ = corpus.snapshot()
    if index is None:
        raise RuntimeError("The shared index isn't available.")
    run_id = "run_" + new_event_id()[:12]
    started = utc_timestamp()
    events = []
    for rep in range(1, repetitions + 1):
        for query, mode, klass in QUERY_SET:
            result = search_service.search("benchmark", query, mode=mode, sources=["corpus"], categories=[],
                                           sort="relevance", page=1, per_page=PER_PAGE)
            events.append(make_event(
                dataset="benchmark", event_id=new_event_id(), query=result["query"], terms=result["terms"],
                token_count=result["token_count"], mode=result["mode"], categories=[],
                result_count=result["total"], response_time_ms=result["elapsed_ms"],
                extra={"benchmark_run": run_id, "query_class": klass, "repetition": rep}))
    stats = index.stats() if hasattr(index, "stats") else {}
    record = {
        "run_id": run_id,
        "started_at": started,
        "finished_at": utc_timestamp(),
        "queries_in_set": len(QUERY_SET),
        "repetitions": repetitions,
        "events": len(events),
        "corpus_documents": len(index.documents),
        "vocabulary_size": len(index.postings),
        "total_tokens": stats.get("total_tokens"),
        "index_generation": index.settings.get("generation"),
        "per_page": PER_PAGE,
        "timing_scope": TIMING_SCOPE,
        "query_policy": QUERY_POLICY,
        "environment": environment(),
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return events, record
