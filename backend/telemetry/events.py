"""Query-event schema (version 1).

One event is one intentional, eligible search submission. Field meanings:

``schema_version``     always 1 for this layout
``event_id``           32 lowercase hex characters. Usage events reuse the identifier the browser
                       generated for the submission, so retries and reloads of the same submission
                       are stored once; benchmark events get a fresh random identifier
``dataset``            ``usage`` (opted-in searches) or ``benchmark`` (controlled trace)
``timestamp``          UTC, ISO 8601 with milliseconds and a trailing ``Z``
``query``              the submitted query, whitespace-trimmed (exactly what the engine parsed)
``normalized_terms``   distinct terms after the engine's own preprocessing, in query order
``token_count``        number of tokens in the query, repeats included
``matching_mode``      ``any`` | ``all`` | ``phrase``
``categories``         subject filters applied (shared-corpus metadata, never private data)
``result_count``       total matching documents before pagination
``response_time_ms``   measured backend search time (see ``TIMING_SCOPE``); not rounded for display
``source``             always ``shared_corpus``: searches that touched a private index are not logged
``benchmark_run``      benchmark events only: the run they belong to
``query_class``        benchmark events only: why the query is in the controlled set
"""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone

SCHEMA_VERSION = 1
DATASETS = ("usage", "benchmark")
SOURCE = "shared_corpus"
TIMING_SCOPE = ("SearchService.search, timed with time.perf_counter(): query parsing and normalisation, "
                "posting-list retrieval, scoring, filtering, sorting, pagination and snippet generation for "
                "the returned page. It excludes the network, the session lookup and JSON serialisation.")
_HEX32 = re.compile(r"^[0-9a-f]{32}$")
REQUIRED = ("schema_version", "event_id", "dataset", "timestamp", "query", "normalized_terms",
            "matching_mode", "result_count", "response_time_ms", "source")


def utc_timestamp(dt: datetime | None = None) -> str:
    dt = (dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def normalise_event_id(value) -> str | None:
    """Accept a UUID (with or without hyphens) or 32 hex characters; anything else is rejected."""
    if not isinstance(value, str):
        return None
    candidate = value.strip().lower().replace("-", "")
    return candidate if _HEX32.match(candidate) else None


def new_event_id() -> str:
    return secrets.token_hex(16)


def make_event(*, dataset: str, event_id: str, query: str, terms, token_count: int, mode: str,
               categories, result_count: int, response_time_ms: float, extra: dict | None = None,
               timestamp: str | None = None) -> dict:
    if dataset not in DATASETS:
        raise ValueError(f"unknown dataset {dataset!r}")
    if normalise_event_id(event_id) != event_id:
        raise ValueError("event_id must be 32 lowercase hex characters")
    if response_time_ms < 0 or result_count < 0:
        raise ValueError("measurements can't be negative")
    event = {
        "schema_version": SCHEMA_VERSION,
        "event_id": event_id,
        "dataset": dataset,
        "timestamp": timestamp or utc_timestamp(),
        "query": query,
        "normalized_terms": list(terms),
        "token_count": int(token_count),
        "matching_mode": mode,
        "categories": sorted(categories or []),
        "result_count": int(result_count),
        "response_time_ms": round(float(response_time_ms), 4),
        "source": SOURCE,
    }
    event.update(extra or {})
    return event
