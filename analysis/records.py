"""Load query events (schema version 1, see backend/telemetry/events.py) into a validated DataFrame.

Every input line ends up either in the frame or in ``rejected`` with a reason; nothing is dropped
silently. A line is checked in this order and rejected for the first failing rule:

``malformed_json``        not valid JSON, or not a JSON object
``unsupported_schema``    ``schema_version`` isn't 1
``missing_field``         a required field is absent or null
``invalid_timestamp``     not ISO 8601 with an explicit UTC offset or ``Z``
``invalid_query``         not a non-empty string
``invalid_mode``          not ``any``, ``all`` or ``phrase``
``invalid_result_count``  not a whole number >= 0
``invalid_latency``       not a finite number >= 0
``duplicate_event_id``    an ``event_id`` already accepted earlier in the file (the first one is kept)

Repeated *intentional* submissions have different event IDs and are all kept.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import pandas as pd

REQUIRED = ("schema_version", "event_id", "dataset", "timestamp", "query", "normalized_terms",
            "matching_mode", "result_count", "response_time_ms", "source")
MODES = ("any", "all", "phrase")
REASONS = ("malformed_json", "unsupported_schema", "missing_field", "invalid_timestamp", "invalid_query",
           "invalid_mode", "invalid_result_count", "invalid_latency", "duplicate_event_id")
COLUMNS = ["event_id", "dataset", "timestamp", "query", "normalized_terms", "matching_mode", "categories",
           "result_count", "response_time_ms", "query_class", "benchmark_run"]
_TZ_SUFFIX = r"(?:Z|[+-]\d{2}:\d{2})$"


@dataclass
class LoadResult:
    frame: pd.DataFrame
    total_lines: int = 0
    rejected: dict = field(default_factory=dict)

    @property
    def accepted(self) -> int:
        return len(self.frame)

    @property
    def rejected_total(self) -> int:
        return sum(self.rejected.values())

    def summary(self) -> dict:
        return {"lines": self.total_lines, "accepted": self.accepted, "rejected": self.rejected_total,
                "rejected_by_reason": {k: v for k, v in self.rejected.items() if v}}


def empty_frame() -> pd.DataFrame:
    frame = pd.DataFrame({c: pd.Series(dtype="object") for c in COLUMNS})
    frame["timestamp"] = pd.Series(dtype="datetime64[ns, UTC]")
    frame["result_count"] = pd.Series(dtype="int64")
    frame["response_time_ms"] = pd.Series(dtype="float64")
    return frame


def _read_lines(source) -> list[str]:
    if isinstance(source, (str, Path)):
        path = Path(source)
        if not path.is_file():
            return []
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            return [line.rstrip("\r\n") for line in fh if line.strip()]
    return [line if isinstance(line, str) else json.dumps(line) for line in source]


def _whole_non_negative(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value >= 0
    return isinstance(value, float) and value.is_integer() and value >= 0


def _finite_non_negative(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value) and value >= 0


def load_events(source: str | Path | Iterable) -> LoadResult:
    """Load events from a JSON Lines file, an iterable of lines, or an iterable of dicts."""
    lines = _read_lines(source)
    rejected = dict.fromkeys(REASONS, 0)
    objects = []
    for line in lines:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            rejected["malformed_json"] += 1
            continue
        if not isinstance(obj, dict):
            rejected["malformed_json"] += 1
            continue
        objects.append(obj)
    if not objects:
        return LoadResult(empty_frame(), len(lines), rejected)

    raw = pd.DataFrame.from_records(objects)
    for col in set(REQUIRED) | set(COLUMNS):
        if col not in raw.columns:
            raw[col] = None
    reason = pd.Series(pd.NA, index=raw.index, dtype="object")

    def flag(mask, name):
        nonlocal reason
        mask = mask & reason.isna()
        reason = reason.mask(mask, name)

    flag(raw["schema_version"].map(lambda v: not (v == 1 and not isinstance(v, bool))), "unsupported_schema")
    # "Missing" means absent or JSON null in the original object. pandas would also treat NaN as
    # missing, but a NaN measurement is present and invalid, so it's judged by the latency rule.
    missing = pd.Series([any(o.get(k) is None for k in REQUIRED) for o in objects], index=raw.index)
    flag(missing, "missing_field")
    ts_text = raw["timestamp"].where(raw["timestamp"].map(lambda v: isinstance(v, str)), "")
    parsed = pd.to_datetime(ts_text, utc=True, errors="coerce", format="ISO8601")
    flag(parsed.isna() | ~ts_text.str.contains(_TZ_SUFFIX, regex=True), "invalid_timestamp")
    flag(raw["query"].map(lambda v: not (isinstance(v, str) and v.strip())), "invalid_query")
    flag(~raw["matching_mode"].isin(MODES), "invalid_mode")
    flag(~raw["result_count"].map(_whole_non_negative), "invalid_result_count")
    flag(~raw["response_time_ms"].map(_finite_non_negative), "invalid_latency")
    valid = reason.isna()
    flag(valid & raw["event_id"].duplicated(keep="first") & raw["event_id"].notna(), "duplicate_event_id")
    for name, n in reason.value_counts().items():
        rejected[name] += int(n)

    keep = reason.isna()
    frame = raw.loc[keep, COLUMNS].copy()
    frame["timestamp"] = parsed[keep]
    frame["result_count"] = frame["result_count"].astype("int64")
    frame["response_time_ms"] = frame["response_time_ms"].astype("float64")
    frame["query"] = frame["query"].str.strip()
    frame["categories"] = frame["categories"].map(lambda v: list(v) if isinstance(v, list) else [])
    frame = frame.sort_values(["timestamp", "event_id"], kind="mergesort").reset_index(drop=True)
    return LoadResult(frame, len(lines), rejected)


def to_utc(value) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_convert("UTC") if ts.tzinfo else ts.tz_localize("UTC")


def filter_range(frame: pd.DataFrame, start=None, end=None) -> pd.DataFrame:
    """Events with ``start <= timestamp < end`` (UTC). ``None`` leaves that side open."""
    mask = pd.Series(True, index=frame.index)
    if start is not None:
        mask &= frame["timestamp"] >= to_utc(start)
    if end is not None:
        mask &= frame["timestamp"] < to_utc(end)
    return frame.loc[mask].reset_index(drop=True)
