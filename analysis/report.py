"""One analysis snapshot: query statistics for a date range plus document frequency for an index snapshot.

Query statistics (volume, terms, latency, activity) depend on the date range. Document frequency and
the rank-frequency fit describe the shared index as it is now (its ``generation``); changing the date
range doesn't reconstruct older indexes.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

import pandas as pd

from analysis import ANALYSIS_VERSION, docfreq, performance, terms, zipf
from analysis.records import LoadResult, filter_range

RANGES = ("7d", "30d", "all", "custom")
MAX_CUSTOM_DAYS = 3660
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
EXPORTS = ("top_terms", "query_terms", "document_frequency", "activity", "performance")


class RangeError(ValueError):
    """A date range that can't be used; the message is safe to show."""


def _day(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        raise RangeError("Dates must be written as YYYY-MM-DD.") from None


def resolve_range(key: str = "30d", start: str | None = None, end: str | None = None, now: datetime | None = None) -> dict:
    """Turn a range choice into ``[start, end)`` UTC bounds. Custom ranges include both end dates."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=1)
    if key not in RANGES:
        raise RangeError("Range must be 7d, 30d, all or custom.")
    if key == "all":
        return {"key": key, "start": None, "end": None, "label": "All time", "timezone": "UTC"}
    if key in ("7d", "30d"):
        days = int(key[:-1])
        return {"key": key, "start": tomorrow - timedelta(days=days), "end": tomorrow,
                "label": f"Last {days} days", "timezone": "UTC"}
    first, last = _day(start), _day(end)
    if last < first:
        raise RangeError("The start date must be on or before the end date.")
    if (last - first).days + 1 > MAX_CUSTOM_DAYS:
        raise RangeError("Choose a range of ten years or less.")
    return {"key": key, "start": first, "end": last + timedelta(days=1),
            "label": f"{first:%Y-%m-%d} to {last:%Y-%m-%d}", "timezone": "UTC"}


def _iso(ts) -> str | None:
    if ts is None or (isinstance(ts, float) and pd.isna(ts)) or ts is pd.NaT:
        return None
    return pd.Timestamp(ts).tz_convert("UTC").isoformat().replace("+00:00", "Z")


def build(loaded: LoadResult, index, *, dataset: str, window: dict, ranked: pd.DataFrame | None = None,
          top_n: int = 10) -> dict:
    frame = filter_range(loaded.frame, window["start"], window["end"])
    stats = performance.summary(frame)
    top = terms.top_terms(frame, top_n)
    act_start = window["start"] if window["start"] is not None else (frame["timestamp"].min() if len(frame) else None)
    act_end = window["end"] if window["end"] is not None else (
        frame["timestamp"].max().floor("D") + pd.Timedelta(days=1) if len(frame) else None)
    activity = performance.activity(frame, act_start, act_end) if act_start is not None else performance.activity(frame)
    if ranked is None:
        ranked = docfreq.document_frequency(index)
    by_cf = ranked.sort_values(["cf", "term"], ascending=[False, True], kind="mergesort").reset_index(drop=True)
    by_cf = by_cf.assign(rank=range(1, len(by_cf) + 1))
    modes = frame["matching_mode"].value_counts().reindex(["any", "all", "phrase"], fill_value=0) if len(frame) else None
    report = {
        "analysis_version": ANALYSIS_VERSION,
        "generated_at": _iso(pd.Timestamp.now(tz="UTC")),
        "dataset": dataset,
        "range": {"key": window["key"], "label": window["label"], "timezone": "UTC",
                  "start": _iso(window["start"]), "end": _iso(window["end"]),
                  "first_event": _iso(frame["timestamp"].min()) if len(frame) else None,
                  "last_event": _iso(frame["timestamp"].max()) if len(frame) else None},
        "records": loaded.summary(),
        "summary": stats,
        "modes": {k: int(v) for k, v in modes.items()} if modes is not None else {"any": 0, "all": 0, "phrase": 0},
        "top_terms": top.to_dict(orient="records"),
        "distinct_terms": int(terms.term_frequency(frame)["term"].nunique()) if len(frame) else 0,
        "activity": activity.to_dict(orient="records"),
        "latency_histogram": performance.latency_histogram(frame),
        "index": docfreq.snapshot_info(index),
        "document_frequency": {
            "terms": int(len(ranked)),
            "top": ranked.head(20).to_dict(orient="records"),
            "terms_in_one_document": int((ranked["df"] == 1).sum()) if len(ranked) else 0,
            "fit_df": zipf.fit(ranked, "df"),
            "fit_cf": zipf.fit(by_cf, "cf"),
        },
    }
    if dataset == "benchmark" and len(frame):
        by_class = (frame.groupby("query_class")["response_time_ms"]
                    .agg(searches="size", median="median", p95=lambda s: s.quantile(0.95), max="max").reset_index())
        report["by_query_class"] = by_class.sort_values("query_class").to_dict(orient="records")
    return report


def csv_safe(value) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(CSV_FORMULA_PREFIXES) else text


def _csv(frame: pd.DataFrame) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(frame.columns)
    for row in frame.itertuples(index=False):
        w.writerow([v if isinstance(v, (int, float)) and not isinstance(v, bool) else csv_safe(v) for v in row])
    return buf.getvalue()


def export_csv(name: str, loaded: LoadResult, index, *, window: dict, ranked: pd.DataFrame | None = None) -> str:
    """Aggregate CSV exports. None of them contains a raw query string."""
    if name not in EXPORTS:
        raise ValueError(name)
    frame = filter_range(loaded.frame, window["start"], window["end"])
    if name == "top_terms":
        return _csv(terms.top_terms(frame))
    if name == "query_terms":
        return _csv(terms.term_frequency(frame))
    if name == "document_frequency":
        return _csv(ranked if ranked is not None else docfreq.document_frequency(index))
    if name == "activity":
        rep = build(loaded, index, dataset="", window=window, ranked=ranked)
        return _csv(pd.DataFrame(rep["activity"], columns=["date", "searches", "zero_results"]))
    stats = performance.summary(frame)
    rows = [(k, v) for k, v in stats.items() if not isinstance(v, dict)]
    rows += [(f"latency_ms_{k}", v) for k, v in stats["latency_ms"].items()]
    rows += [("range", window["label"]), ("timezone", "UTC")]
    return _csv(pd.DataFrame(rows, columns=["metric", "value"]))
