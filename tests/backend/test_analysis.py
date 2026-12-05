"""pandas analysis and matplotlib charts. Every expected value is worked out by hand in the test."""

from __future__ import annotations

import gc
import importlib.util
import json
import math
import tempfile
import unittest
import weakref
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from tests.fixtures import sample_corpus

HAS_ANALYSIS = all(importlib.util.find_spec(m) for m in ("pandas", "matplotlib"))
SKIP = "pandas and matplotlib aren't installed (python -m pip install -r requirements.txt)"

if HAS_ANALYSIS:
    import pandas as pd
    from matplotlib._pylab_helpers import Gcf

    from analysis import charts, docfreq, performance, report, terms, zipf
    from analysis.records import filter_range, load_events
    from backend.search import index as ix, loader

T0 = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


def ev(query, *, n=1, ms=1.0, ts=None, eid=None, mode="any", **over):
    """A valid schema-1 event; ``n`` result count, ``ms`` latency."""
    global _SEQ
    _SEQ += 1
    e = {"schema_version": 1, "event_id": eid or f"{_SEQ:032x}", "dataset": "usage",
         "timestamp": (ts or T0).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "query": query,
         "normalized_terms": query.lower().split(), "token_count": len(query.split()), "matching_mode": mode,
         "categories": [], "result_count": n, "response_time_ms": ms, "source": "shared_corpus"}
    e.update(over)
    return e


_SEQ = 0


def lines(*events):
    return [json.dumps(e) if isinstance(e, dict) else e for e in events]


@unittest.skipUnless(HAS_ANALYSIS, SKIP)
class RecordTests(unittest.TestCase):
    def test_every_rejected_line_is_counted_with_its_reason(self):
        good = ev("hash table")
        nan_latency = json.dumps(ev("x")).replace('"response_time_ms": 1.0', '"response_time_ms": NaN')
        loaded = load_events(lines(
            good,
            "{not json", "[1, 2]",
            ev("a", schema_version=2),
            {k: v for k, v in ev("b").items() if k != "query"},
            ev("c", timestamp="2026-11-20 12:00:00"),            # no UTC offset
            ev("d", timestamp="yesterday"),
            ev("   "),
            ev("e", mode="fuzzy"),
            ev("f", n=-1), ev("g", n=True), ev("h", n=2.5),
            ev("i", ms=-0.1), nan_latency, ev("j", ms="fast"),
            dict(good),                                            # retried event: same ID
        ))
        self.assertEqual(loaded.total_lines, 16)
        self.assertEqual(loaded.accepted, 1)
        self.assertEqual(loaded.summary()["rejected_by_reason"], {
            "malformed_json": 2, "unsupported_schema": 1, "missing_field": 1, "invalid_timestamp": 2,
            "invalid_query": 1, "invalid_mode": 1, "invalid_result_count": 3, "invalid_latency": 3,
            "duplicate_event_id": 1})
        row = loaded.frame.iloc[0]
        self.assertEqual(row["query"], "hash table")
        self.assertEqual(str(row["timestamp"].tz), "UTC")

    def test_repeated_intentional_submissions_are_kept(self):
        loaded = load_events(lines(ev("python"), ev("python"), ev("python")))
        self.assertEqual(loaded.accepted, 3)

    def test_missing_file_and_empty_input(self):
        self.assertEqual(load_events(Path(tempfile.gettempdir()) / "no-such-virelix-log.jsonl").accepted, 0)
        loaded = load_events([])
        self.assertTrue(loaded.frame.empty)
        self.assertEqual(loaded.summary(), {"lines": 0, "accepted": 0, "rejected": 0, "rejected_by_reason": {}})

    def test_offsets_are_converted_to_utc_and_ranges_are_half_open(self):
        loaded = load_events(lines(ev("a", ts=T0), ev("b", timestamp="2026-11-21T01:30:00+05:30"),
                                   ev("c", ts=T0 + timedelta(days=1))))
        self.assertEqual(loaded.frame["timestamp"].iloc[1], pd.Timestamp("2026-11-20T20:00:00Z"))
        inside = filter_range(loaded.frame, T0, T0 + timedelta(days=1))
        self.assertEqual(list(inside["query"]), ["a", "b"])          # end is exclusive


@unittest.skipUnless(HAS_ANALYSIS, SKIP)
class TermFrequencyTests(unittest.TestCase):
    def test_specification_example(self):
        frame = load_events(lines(ev("python programming"), ev("python search"), ev("search engine"), ev("python"))).frame
        tf = terms.term_frequency(frame)
        self.assertEqual(list(zip(tf["term"], tf["frequency"])),
                         [("python", 3), ("search", 2), ("engine", 1), ("programming", 1)])   # ties alphabetical
        self.assertEqual(list(tf["rank"]), [1, 2, 3, 4])

    def test_normalisation_uses_the_engine_tokenizer(self):
        frame = load_events(lines(ev("Full-Text SEARCH"), ev("don't panic!"), ev("ﬁle"))).frame
        tf = terms.term_frequency(frame).set_index("term")["frequency"].to_dict()
        self.assertEqual(tf, {"full": 1, "text": 1, "search": 1, "dont": 1, "panic": 1, "file": 1})

    def test_repeated_terms_within_a_query(self):
        frame = load_events(lines(ev("python python python"), ev("python"))).frame
        row = terms.term_frequency(frame).iloc[0]
        self.assertEqual((row["term"], row["frequency"], row["queries"]), ("python", 4, 2))

    def test_top_ten_is_capped_ordered_and_never_padded(self):
        words = ["kiwi", "apple", "mango", "fig", "date", "lime", "pear", "plum", "grape", "melon", "berry", "cherry"]
        events = [ev(w) for w in words] + [ev("plum"), ev("plum"), ev("fig")]
        top = terms.top_terms(load_events(lines(*events)).frame)
        self.assertEqual(list(top["term"]),
                         ["plum", "fig", "apple", "berry", "cherry", "date", "grape", "kiwi", "lime", "mango"])
        self.assertEqual(list(top["frequency"]), [3, 2, 1, 1, 1, 1, 1, 1, 1, 1])
        few = terms.top_terms(load_events(lines(ev("alpha beta"))).frame)
        self.assertEqual(list(few["term"]), ["alpha", "beta"])
        self.assertTrue(terms.top_terms(load_events([]).frame).empty)


@unittest.skipUnless(HAS_ANALYSIS, SKIP)
class PerformanceTests(unittest.TestCase):
    def test_summary_statistics(self):
        frame = load_events(lines(ev("a", ms=1.0), ev("b", ms=2.0), ev("c", ms=3.0, n=0), ev("d", ms=4.0),
                                  ev("e", ms=100.0))).frame
        s = performance.summary(frame)
        self.assertEqual((s["searches"], s["with_results"], s["zero_results"]), (5, 4, 1))
        self.assertAlmostEqual(s["success_rate"], 0.8)
        self.assertAlmostEqual(s["zero_result_rate"], 0.2)
        lat = s["latency_ms"]
        self.assertAlmostEqual(lat["mean"], 22.0)                  # 110 / 5
        self.assertAlmostEqual(lat["median"], 3.0)
        self.assertAlmostEqual(lat["p95"], 80.8)                   # position 0.95 * 4 = 3.8 → 4 + 0.8 * (100 - 4)
        self.assertEqual((lat["min"], lat["max"], lat["sample_size"]), (1.0, 100.0, 5))

    def test_unique_queries_use_normalised_text(self):
        frame = load_events(lines(ev("Python  Programming"), ev("python programming"), ev("python"))).frame
        self.assertEqual(performance.summary(frame)["unique_queries"], 2)

    def test_empty_data_is_unavailable_not_zero(self):
        s = performance.summary(load_events([]).frame)
        self.assertEqual(s["searches"], 0)
        self.assertIsNone(s["success_rate"])
        self.assertIsNone(s["zero_result_rate"])
        self.assertTrue(all(v is None for k, v in s["latency_ms"].items() if k != "sample_size"))
        self.assertIsNone(performance.latency_histogram(load_events([]).frame))

    def test_activity_fills_every_day_of_the_range(self):
        frame = load_events(lines(ev("a", ts=T0), ev("b", ts=T0, n=0), ev("c", ts=T0 + timedelta(days=2)))).frame
        act = performance.activity(frame, T0.replace(hour=0) - timedelta(days=1), T0.replace(hour=0) + timedelta(days=4))
        self.assertEqual(list(act["date"]), ["2026-11-19", "2026-11-20", "2026-11-21", "2026-11-22", "2026-11-23"])
        self.assertEqual(list(act["searches"]), [0, 2, 0, 1, 0])
        self.assertEqual(list(act["zero_results"]), [0, 1, 0, 0, 0])

    def test_histogram_counts_every_measurement(self):
        frame = load_events(lines(*[ev(f"q{i}", ms=float(i)) for i in range(1, 41)])).frame
        h = performance.latency_histogram(frame)
        self.assertEqual(sum(h["counts"]), 40)
        self.assertLessEqual(h["edges_ms"][0], 1.0)
        self.assertGreaterEqual(h["edges_ms"][-1], 40.0)


def build_index(docs: dict):
    with tempfile.TemporaryDirectory() as d:
        for name, text in docs.items():
            Path(d, name).write_text(text, encoding="utf-8")
        return ix.build_index(loader.load_corpus(Path(d)).documents)


@unittest.skipUnless(HAS_ANALYSIS, SKIP)
class DocumentFrequencyTests(unittest.TestCase):
    def test_specification_example(self):
        index = build_index({"a.txt": "Title: A\n---\npython python search", "b.txt": "Title: B\n---\npython database",
                             "c.txt": "Title: C\n---\nsearch engine"})
        ranked = docfreq.document_frequency(index)
        body = ranked[ranked["term"].isin(["python", "search", "database", "engine"])]
        self.assertEqual(list(zip(body["term"], body["df"], body["cf"])),
                         [("python", 2, 3), ("search", 2, 2), ("database", 1, 1), ("engine", 1, 1)])
        self.assertEqual(list(ranked["rank"]), list(range(1, len(ranked) + 1)))
        ordered = list(zip(ranked["df"], ranked["term"]))
        self.assertEqual(ordered, sorted(ordered, key=lambda x: (-x[0], x[1])))

    def test_reflects_the_index_it_is_given(self):
        before = docfreq.document_frequency(build_index({"a.txt": "zebra apple"}))
        after = docfreq.document_frequency(build_index({"a.txt": "zebra apple", "b.txt": "zebra"}))
        df = lambda r, t: int(r.loc[r["term"] == t, "df"].iloc[0])
        self.assertEqual((df(before, "zebra"), df(after, "zebra")), (1, 2))

    def test_sample_corpus_figures(self):
        with sample_corpus() as folder:
            index = ix.build_index(loader.load_corpus(folder).documents)
        ranked = docfreq.document_frequency(index)
        self.assertEqual(len(ranked), 2073)
        self.assertEqual(int(ranked["df"].max()), 31)
        self.assertEqual(int((ranked["df"] == 1).sum()), sum(1 for p in index.postings.values() if len(p) == 1))


@unittest.skipUnless(HAS_ANALYSIS, SKIP)
class ZipfTests(unittest.TestCase):
    def test_exact_power_law_is_recovered(self):
        ranks = list(range(1, 51))
        frame = pd.DataFrame({"rank": ranks, "df": [1000 / r ** 1.2 for r in ranks]})
        fit = zipf.fit(frame)
        self.assertAlmostEqual(fit["s"], 1.2, places=6)
        self.assertAlmostEqual(fit["C"], 1000, places=3)
        self.assertAlmostEqual(fit["r_squared"], 1.0, places=9)

    def test_too_little_data_and_non_positive_values(self):
        self.assertIsNone(zipf.fit(pd.DataFrame({"rank": [1, 2], "df": [5, 3]})))
        fit = zipf.fit(pd.DataFrame({"rank": [1, 2, 3, 4], "df": [8, 4, 0, 2]}))
        self.assertEqual(fit["terms"], 3)                     # the zero can't be placed on log axes
        flat = zipf.fit(pd.DataFrame({"rank": [1, 2, 3], "df": [2, 2, 2]}))
        self.assertAlmostEqual(flat["s"], 0.0)
        self.assertIsNone(flat["r_squared"])                  # no variance to explain


@unittest.skipUnless(HAS_ANALYSIS, SKIP)
class ReportAndChartTests(unittest.TestCase):
    def setUp(self):
        self.index = build_index({"a.txt": "python search engine", "b.txt": "python database", "c.txt": "search"})

    def test_ranges(self):
        now = datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc)
        w = report.resolve_range("7d", now=now)
        self.assertEqual((w["start"], w["end"]), (datetime(2026, 11, 22, tzinfo=timezone.utc), datetime(2026, 11, 29, tzinfo=timezone.utc)))
        c = report.resolve_range("custom", "2026-11-01", "2026-11-01", now=now)
        self.assertEqual(c["end"] - c["start"], timedelta(days=1))   # both end dates included
        for bad in (("custom", "2026-11-05", "2026-11-01"), ("custom", "11/01/2026", "2026-11-02"), ("90d", None, None)):
            with self.assertRaises(report.RangeError):
                report.resolve_range(*bad, now=now)

    def test_report_and_exports(self):
        loaded = load_events(lines(ev("=cmd python"), ev("python", n=0), ev("search engine")))
        rep = report.build(loaded, self.index, dataset="usage", window=report.resolve_range("all"))
        self.assertEqual(rep["summary"]["searches"], 3)
        self.assertEqual(rep["top_terms"][0]["term"], "python")
        self.assertEqual(rep["index"]["documents"], 3)
        json.dumps(rep)                                       # JSON-ready, no numpy scalars
        csv_text = report.export_csv("query_terms", loaded, self.index, window=report.resolve_range("all"))
        self.assertNotIn("=cmd python", csv_text)              # aggregate exports carry terms, never queries
        self.assertTrue(csv_text.startswith("rank,term,frequency,queries,share"))
        self.assertEqual(report.csv_safe("=1+1"), "'=1+1")
        self.assertEqual(report.csv_safe("-2"), "'-2")
        perf = report.export_csv("performance", loaded, self.index, window=report.resolve_range("all"))
        self.assertIn("zero_results,1", perf)

    def test_charts_render_pngs_and_release_figures(self):
        loaded = load_events(lines(ev("python search", ms=1.5), ev("python", ms=0.5, n=0), ev("database", ms=2.5)))
        rep = report.build(loaded, self.index, dataset="usage", window=report.resolve_range("all"))
        ranked = docfreq.document_frequency(self.index)
        managers = Gcf.get_all_fig_managers()
        create_figure = charts._figure
        figures = []

        def track_figure(size):
            figure = create_figure(size)
            figures.append(weakref.ref(figure))
            return figure

        with patch.object(charts, "_figure", track_figure), patch.object(Gcf, "set_active", wraps=Gcf.set_active) as register:
            pngs = [charts.top_terms_chart(terms.top_terms(loaded.frame)),
                    charts.rank_frequency_chart(ranked, rep["document_frequency"]["fit_df"]),
                    charts.latency_chart(loaded.frame, rep["summary"], rep["latency_histogram"])]
        register.assert_not_called()
        for png in pngs:
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(Gcf.get_all_fig_managers(), managers)
        self.assertEqual(len(figures), len(pngs))
        gc.collect()
        self.assertTrue(all(reference() is None for reference in figures))
        empty = load_events([]).frame
        self.assertIsNone(charts.top_terms_chart(terms.top_terms(empty)))
        self.assertIsNone(charts.latency_chart(empty, performance.summary(empty), None))
        self.assertIsNone(charts.rank_frequency_chart(ranked.iloc[0:0], None))
        long_label = charts._short("x" * 80)
        self.assertEqual(len(long_label), 28)
        self.assertTrue(math.isclose(len(pngs), 3))


if __name__ == "__main__":
    unittest.main()
