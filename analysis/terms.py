"""Query-term frequency from eligible search events.

Normalisation reuses the search engine's tokenizer (``backend.search.preprocess.tokenize``: NFKC,
case folding, apostrophe joining, punctuation to spaces), so a term here is exactly a term the engine
searched for.

Two metrics, deliberately named apart:

``frequency``  occurrences of the normalised term across all eligible submitted queries. A query
               that repeats a word counts it each time (``python python`` adds 2 to ``python``).
``queries``    number of submitted queries whose tokens include the term (each query counts once).

Every submission is counted, including repeated identical queries, because each is a separate
intentional search; duplicate *event IDs* were already removed when the log was loaded.
Top terms are ordered by ``frequency`` descending, then alphabetically, and never padded.
"""

from __future__ import annotations

import pandas as pd

from backend.search.preprocess import tokenize


def normalized_query(query: str) -> str:
    """Canonical form used to count unique queries: the token sequence joined by single spaces."""
    return " ".join(tokenize(query))


def term_occurrences(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per token occurrence: ``event_id``, ``position``, ``term``."""
    if frame.empty:
        return pd.DataFrame({"event_id": pd.Series(dtype="object"), "position": pd.Series(dtype="int64"),
                             "term": pd.Series(dtype="object")})
    tokens = frame[["event_id"]].assign(term=frame["query"].map(tokenize))
    exploded = tokens.explode("term").dropna(subset=["term"])
    exploded["position"] = exploded.groupby("event_id").cumcount()
    return exploded[["event_id", "position", "term"]].reset_index(drop=True)


def term_frequency(frame: pd.DataFrame) -> pd.DataFrame:
    """``term, frequency, queries, share`` for every term, ordered for ranking."""
    occ = term_occurrences(frame)
    if occ.empty:
        return pd.DataFrame({"term": pd.Series(dtype="object"), "frequency": pd.Series(dtype="int64"),
                             "queries": pd.Series(dtype="int64"), "share": pd.Series(dtype="float64")})
    out = occ.groupby("term").agg(frequency=("event_id", "size"), queries=("event_id", "nunique")).reset_index()
    out["share"] = out["frequency"] / out["frequency"].sum()
    out = out.sort_values(["frequency", "term"], ascending=[False, True], kind="mergesort").reset_index(drop=True)
    out.insert(0, "rank", range(1, len(out) + 1))
    return out


def top_terms(frame: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    return term_frequency(frame).head(n).reset_index(drop=True)
