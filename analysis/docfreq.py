"""Document frequency from the shared inverted index.

``df``   number of distinct documents whose posting list contains the term (a term repeated inside one
         document still counts that document once): ``len(index.postings[term])``.
``cf``   collection frequency, total occurrences across documents: the sum of ``tf`` in the postings.
``rank`` 1..n after sorting by ``df`` descending, then term alphabetically, so equal document
         frequencies get consecutive, deterministic ranks.

Only the shared index is ever passed in; members' private attachment indexes are separate objects
and never reach analytics. The result describes one index snapshot (its ``generation``), not a
period of time.
"""

from __future__ import annotations

import pandas as pd


def document_frequency(index) -> pd.DataFrame:
    rows = [(term, len(postings), sum(p.tf for p in postings.values())) for term, postings in index.postings.items()]
    frame = pd.DataFrame(rows, columns=["term", "df", "cf"])
    if frame.empty:
        frame["rank"] = pd.Series(dtype="int64")
        return frame[["rank", "term", "df", "cf"]]
    frame = frame.astype({"df": "int64", "cf": "int64"})
    frame = frame.sort_values(["df", "term"], ascending=[False, True], kind="mergesort").reset_index(drop=True)
    frame.insert(0, "rank", range(1, len(frame) + 1))
    return frame


def snapshot_info(index) -> dict:
    stats = index.stats() if hasattr(index, "stats") else {}
    return {"generation": index.settings.get("generation"), "documents": len(index.documents),
            "vocabulary": len(index.postings), "total_tokens": stats.get("total_tokens"),
            "built_at": stats.get("built_at")}
