"""Search volume, outcome and latency statistics over eligible events.

Definitions
-----------
searches          eligible events (repeated intentional submissions included)
unique_queries    distinct normalised queries (engine tokens joined by spaces; mode not considered)
with_results      events with ``result_count >= 1``
zero_results      events with ``result_count == 0``
success_rate      with_results / searches: whether a search returned anything. It is not a measure
                  of relevance or accuracy.
latency           ``response_time_ms`` (backend search time, see docs/search-analytics.md):
                  mean, median, p95, min, max. Percentiles use pandas ``quantile`` with linear
                  interpolation between closest ranks (numpy's default "linear" method).

With no events every rate and latency value is ``None`` (unavailable), never 0. Values are
computed from unrounded measurements; rounding is left to display.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from analysis.records import to_utc
from analysis.terms import normalized_query

P95_METHOD = "pandas Series.quantile(0.95, interpolation='linear')"


def summary(frame: pd.DataFrame) -> dict:
    n = int(len(frame))
    out = {"searches": n, "unique_queries": 0, "with_results": 0, "zero_results": 0,
           "success_rate": None, "zero_result_rate": None,
           "latency_ms": {"mean": None, "median": None, "p95": None, "min": None, "max": None, "sample_size": n},
           "p95_method": P95_METHOD}
    if not n:
        return out
    lat = frame["response_time_ms"].astype(float)
    zero = int((frame["result_count"] == 0).sum())
    out.update({
        "unique_queries": int(frame["query"].map(normalized_query).nunique()),
        "with_results": n - zero,
        "zero_results": zero,
        "success_rate": (n - zero) / n,
        "zero_result_rate": zero / n,
        "latency_ms": {"mean": float(lat.mean()), "median": float(lat.median()),
                       "p95": float(lat.quantile(0.95, interpolation="linear")),
                       "min": float(lat.min()), "max": float(lat.max()), "sample_size": n},
    })
    return out


def activity(frame: pd.DataFrame, start=None, end=None) -> pd.DataFrame:
    """Searches and zero-result searches per UTC day; every day in the range is present (0 if none)."""
    cols = {"date": pd.Series(dtype="object"), "searches": pd.Series(dtype="int64"), "zero_results": pd.Series(dtype="int64")}
    if frame.empty and (start is None or end is None):
        return pd.DataFrame(cols)
    day = frame["timestamp"].dt.floor("D")
    daily = (frame.assign(day=day, zero=(frame["result_count"] == 0).astype("int64"))
             .groupby("day").agg(searches=("event_id", "size"), zero_results=("zero", "sum")))
    first = to_utc(start).floor("D") if start is not None else day.min()
    last = (to_utc(end) - pd.Timedelta(microseconds=1)).floor("D") if end is not None else day.max()
    if pd.isna(first) or pd.isna(last) or last < first:
        return pd.DataFrame(cols)
    days = pd.date_range(first, last, freq="D", tz="UTC")
    daily = daily.reindex(days, fill_value=0)
    out = pd.DataFrame({"date": [d.strftime("%Y-%m-%d") for d in days],
                        "searches": daily["searches"].astype("int64").to_numpy(),
                        "zero_results": daily["zero_results"].astype("int64").to_numpy()})
    return out


def latency_histogram(frame: pd.DataFrame, max_bins: int = 24) -> dict | None:
    """Histogram of response times. Bin edges from numpy's 'auto' rule, capped at ``max_bins``."""
    if frame.empty:
        return None
    lat = frame["response_time_ms"].to_numpy(dtype=float)
    edges = np.histogram_bin_edges(lat, bins="auto")
    if len(edges) - 1 > max_bins:
        edges = np.histogram_bin_edges(lat, bins=max_bins)
    if len(edges) < 2 or edges[0] == edges[-1]:
        edges = np.array([lat.min() - 0.0005, lat.max() + 0.0005])
    counts, edges = np.histogram(lat, bins=edges)
    return {"edges_ms": [float(e) for e in edges], "counts": [int(c) for c in counts]}
