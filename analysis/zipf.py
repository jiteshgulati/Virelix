"""Rank-frequency exploration on log-log axes.

Zipf's law says a term's frequency is roughly inversely proportional to its rank:

    frequency(rank) ≈ C / rank^s        ⇔        log10 frequency ≈ log10 C − s · log10 rank

Classical Zipf analysis uses *occurrence* (collection) frequency. This project's specification asks
for the **document-frequency** rank distribution, which is bounded by the number of documents (31 in
the sample corpus) and therefore has a much shorter range and many ties. Both fits are reported so
the difference is visible; neither is a statistical test. A straight-ish log-log line suggests a
Zipf-like pattern; it does not prove that the corpus follows Zipf's law.

The fit is ordinary least squares on (log10 rank, log10 frequency) over every term with frequency > 0.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def fit(ranked: pd.DataFrame, column: str = "df") -> dict | None:
    """Least-squares fit of log10(column) against log10(rank). ``None`` if fewer than 3 usable points."""
    data = ranked.loc[ranked[column] > 0, ["rank", column]]
    if len(data) < 3:
        return None
    x = np.log10(data["rank"].to_numpy(dtype=float))
    y = np.log10(data[column].to_numpy(dtype=float))
    slope, intercept = np.polyfit(x, y, 1)
    predicted = slope * x + intercept
    ss_res = float(np.sum((y - predicted) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    values = data[column]
    return {
        "column": column,
        "terms": int(len(data)),
        "s": float(-slope),
        "C": float(10 ** intercept),
        "r_squared": float(1 - ss_res / ss_tot) if ss_tot > 0 else None,
        "max_frequency": int(values.max()),
        "min_frequency": int(values.min()),
        "distinct_frequencies": int(values.nunique()),
        "terms_at_frequency_1": int((values == 1).sum()),
        "largest_tie": int(values.value_counts().max()),
    }


def reference(ranks, C: float, s: float) -> np.ndarray:
    """The fitted curve C / rank^s at the given ranks."""
    r = np.asarray(ranks, dtype=float)
    return C / np.power(r, s)
