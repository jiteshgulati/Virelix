"""Search analytics reports for the Admin dashboard: pandas analysis and matplotlib charts, cached.

The analysis itself lives in the ``analysis`` package. This module only chooses the inputs (which
event log, which date range, the current shared index), caches results and enforces limits.

Freshness: a cached result is keyed by the event file's size and modification time and by the
shared index generation, so a new search event, a retention prune, a reset or an index rebuild makes
the next request recompute. Nothing needs to be run by hand after a search.

pandas and matplotlib are optional at runtime: without them every method raises a 503 explaining
how to install them, and search keeps working.
"""

from __future__ import annotations

import threading
from collections import OrderedDict

from backend.web import HttpError, bad_request

CHARTS = {"top-terms": "Top searched terms", "document-frequency": "Document frequency versus term rank",
          "latency": "Search latency distribution"}
DF_SORTS = {"rank": ("rank", True), "term": ("term", True), "df": ("df", False), "cf": ("cf", False)}
CACHE_SIZE = 32


def _analysis():
    try:
        from analysis import charts, docfreq, report, records, terms   # noqa: F401
    except ImportError:
        return None
    import analysis
    return analysis


def unavailable() -> HttpError:
    return HttpError(503, "analysis_unavailable",
                     "Search analytics needs pandas and matplotlib on the server. Install them with "
                     "\"python -m pip install -r requirements.txt\" and restart Virelix.")


class AnalyticsReports:
    def __init__(self, analytics, corpus):
        self.analytics = analytics
        self.corpus = corpus
        self._lock = threading.Lock()
        self._cache: OrderedDict = OrderedDict()

    @property
    def available(self) -> bool:
        return _analysis() is not None

    # -- inputs ------------------------------------------------------------------
    def _modules(self):
        if _analysis() is None:
            raise unavailable()
        from analysis import charts, docfreq, records, report
        return charts, docfreq, records, report

    def _window(self, query: dict) -> dict:
        _, _, _, report = self._modules()
        try:
            return report.resolve_range(query.get("range") or "30d", query.get("from"), query.get("to"))
        except report.RangeError as exc:
            raise bad_request(str(exc), "invalid_range")

    def _dataset(self, query: dict) -> str:
        ds = query.get("dataset") or "usage"
        if ds not in self.analytics.logs:
            raise bad_request("dataset must be usage or benchmark.", "validation_error")
        return ds

    def _index(self):
        index, _ = self.corpus.snapshot()
        if index is None:
            raise HttpError(503, "index_unavailable", "The shared index isn't available right now.")
        return index

    def _cached(self, key, compute):
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
            value = compute()
            self._cache[key] = value
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
            return value

    def _ranked(self, index):
        _, docfreq, _, _ = self._modules()
        return self._cached(("ranked", index.settings.get("generation"), id(index)), lambda: docfreq.document_frequency(index))

    def _loaded(self, dataset: str):
        _, _, records, _ = self._modules()
        log = self.analytics.logs[dataset]
        return self._cached(("events", dataset, log.version()), lambda: records.load_events(log.read_lines()))

    def _inputs(self, query: dict):
        dataset, window = self._dataset(query), self._window(query)
        index = self._index()
        return dataset, window, index, self._loaded(dataset), self._ranked(index)

    def _key(self, kind, dataset, window, index):
        return (kind, dataset, window["key"], str(window["start"]), str(window["end"]),
                self.analytics.logs[dataset].version(), index.settings.get("generation"), id(index))

    # -- outputs -------------------------------------------------------------------
    def summary(self, query: dict) -> dict:
        _, _, _, report = self._modules()
        dataset, window, index, loaded, ranked = self._inputs(query)
        rep = self._cached(self._key("summary", dataset, window, index),
                           lambda: report.build(loaded, index, dataset=dataset, window=window, ranked=ranked))
        log_stats = self.analytics.logs[dataset].stats()
        return {**rep, "freshness": {"computed_at": rep["generated_at"], "events_updated_at": log_stats["updated_at"],
                                     "index_built_at": rep["index"].get("built_at"),
                                     "index_generation": rep["index"].get("generation"),
                                     "note": "Recomputed automatically when new events are recorded or the index is rebuilt."},
                "policy": {"collection_enabled": self.analytics.collection_enabled(),
                           "retention_days": self.analytics.retention_days}}

    def document_frequency(self, query: dict, page: int, per_page: int) -> dict:
        index = self._index()
        ranked = self._ranked(index)
        sort = query.get("sort") or "rank"
        if sort not in DF_SORTS:
            raise bad_request("sort must be rank, term, df or cf.", "validation_error")
        order = query.get("order")
        if order not in (None, "", "asc", "desc"):
            raise bad_request("order must be asc or desc.", "validation_error")
        col, asc = DF_SORTS[sort]
        if order:
            asc = order == "asc"
        frame = ranked
        q = (query.get("q") or "").strip().lower()[:100]
        if q:
            frame = frame[frame["term"].str.contains(q, regex=False)]
        frame = frame.sort_values([col, "rank"], ascending=[asc, True], kind="mergesort")
        total = len(frame)
        pages = max(1, -(-total // per_page))
        page = min(page, pages)
        rows = frame.iloc[(page - 1) * per_page: page * per_page]
        return {"items": rows.to_dict(orient="records"), "total": int(total), "page": page, "pages": pages,
                "per_page": per_page, "sort": sort, "order": "asc" if asc else "desc", "q": q,
                "index": {"generation": index.settings.get("generation"), "documents": len(index.documents),
                          "vocabulary": len(index.postings)},
                "definition": "Document frequency (df) = number of distinct shared documents containing the term; "
                              "cf = total occurrences across those documents."}

    def chart(self, name: str, query: dict) -> tuple[bytes, str]:
        if name not in CHARTS:
            raise HttpError(404, "not_found", "No such chart.")
        charts, _, records, report = self._modules()
        dataset, window, index, loaded, ranked = self._inputs(query)

        def render():
            frame = records.filter_range(loaded.frame, window["start"], window["end"])
            label = f"{'Benchmark trace' if dataset == 'benchmark' else 'Usage'} · {window['label']} (UTC) · {len(frame)} searches"
            if name == "top-terms":
                return charts.top_terms_chart(report.terms.top_terms(frame), subtitle=label)
            rep = report.build(loaded, index, dataset=dataset, window=window, ranked=ranked)
            if name == "latency":
                return charts.latency_chart(frame, rep["summary"], rep["latency_histogram"], subtitle=label)
            return charts.rank_frequency_chart(
                ranked, rep["document_frequency"]["fit_df"],
                subtitle=f"Shared index · generation {index.settings.get('generation')} · {len(index.documents)} documents · "
                         f"{len(index.postings):,} terms")
        png = self._cached(self._key("chart:" + name, dataset, window, index), render)
        if png is None:
            raise HttpError(404, "no_data", "There are no observations to chart for this selection.")
        suffix = "shared-index" if name == "document-frequency" else f"{dataset}-{window['key']}"
        return png, f"virelix-{name}-{suffix}.png"

    def export(self, name: str, query: dict) -> tuple[str, str]:
        _, _, _, report = self._modules()
        if name not in report.EXPORTS:
            raise HttpError(404, "not_found", "No such export.")
        dataset, window, index, loaded, ranked = self._inputs(query)
        text = report.export_csv(name, loaded, index, window=window, ranked=ranked)
        suffix = "shared-index" if name == "document_frequency" else f"{dataset}-{window['key']}"
        return text, f"virelix-{name.replace('_', '-')}-{suffix}.csv"

    def overview(self) -> dict:
        """Small, consistent summary for the Admin overview (same cache as the dashboard)."""
        if not self.available:
            return {"available": False}
        try:
            rep = self.summary({"dataset": "usage", "range": "all"})
        except HttpError:
            return {"available": False}
        s = rep["summary"]
        return {"available": True, "dataset": "usage", "range": "All time", "searches": s["searches"],
                "mean_latency_ms": s["latency_ms"]["mean"], "zero_result_rate": s["zero_result_rate"],
                "collection_enabled": rep["policy"]["collection_enabled"],
                "benchmark_events": self.analytics.logs["benchmark"].stats()["events"]}
