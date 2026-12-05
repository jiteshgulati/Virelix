"""Known-answer relevance, benchmark and administrative integration tests."""
import json
import tempfile
import threading
import time
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from backend.config import ROOT
from backend.search.benchmarking import (ScanDocument, assert_equivalent, compare, latency, percentile,
                                         prepare_documents, scan_documents)
from backend.search.engine import QueryError, parse_query, search
from backend.search.evaluation import (EvaluationError, aggregate, evaluate, load_dataset, manifest, metrics,
                                       snapshot_for, validate_artifact)
from backend.search.index import build_index
from backend.search.loader import Document, load_corpus
from tests.backend.helpers import ServerTestCase
from tests.fixtures import sample_corpus


class MetricTests(unittest.TestCase):
    def test_fixed_depth_and_first_relevance_after_five(self):
        grades = {key: 2 if key == "g" else 0 for key in "abcdefg"}
        stats = metrics(list("abcdefg"), grades, 2)
        self.assertEqual((stats["precision_at_5"], stats["recall_at_5"], stats["reciprocal_rank"]), (0, 0, 1 / 7))
        stats = metrics(["g"], grades, 2)
        self.assertEqual((stats["precision_at_5"], stats["recall_at_5"], stats["reciprocal_rank"]), (.2, 1, 1))

    def test_partial_recall_and_threshold(self):
        grades = dict(a=2, b=2, c=2, d=2, e=2, f=2, g=1, h=0)
        stats = metrics(["h", "c", "g", "a"], grades, 2)
        self.assertEqual((stats["relevant"], stats["top_five_relevant"], stats["first_relevant_rank"]), (6, 2, 2))
        self.assertEqual((stats["precision_at_5"], stats["recall_at_5"]), (.4, 1 / 3))
        self.assertEqual(metrics(["g"], grades, 1)["recall_at_5"], 1 / 7)

    def test_undefined_and_macro_denominators(self):
        empty = metrics(["b"], {"a": 0, "b": 1}, 2)
        self.assertIsNone(empty["recall_at_5"])
        self.assertIsNone(empty["reciprocal_rank"])
        missed = metrics([], {"a": 2}, 2)
        self.assertEqual(missed["reciprocal_rank"], 0)
        found = metrics(["a"], {"a": 2}, 2)
        overall = aggregate([{**empty, "returned": 1}, {**missed, "returned": 0}, {**found, "returned": 1}])
        self.assertAlmostEqual(overall["precision_at_5"], 1 / 15)
        self.assertEqual(overall["recall_at_5"], .5)
        self.assertEqual(overall["reciprocal_rank"], .5)
        self.assertEqual(overall["no_relevant_with_results"], 1)

    def test_invalid_or_missing_judgments_and_rankings(self):
        for ranked, grades, threshold, complete in (
            (["a", "a"], {"a": 2}, 2, True), (["unknown"], {"a": 0}, 2, True),
            ([], {"a": 0}, 2, False), ([], {"a": True}, 2, True), ([], {"a": 1}, 0, True),
        ):
            with self.subTest(ranked=ranked, grades=grades):
                with self.assertRaises(EvaluationError):
                    metrics(ranked, grades, threshold, complete=complete)

    def test_percentiles_and_sample_reliability(self):
        self.assertEqual(percentile([0, 10], .95), 9.5)
        self.assertIsNone(latency([10] * 29)["p95_ms"])
        self.assertIsNone(latency([10] * 999)["p99_ms"])
        self.assertEqual(latency([0] * 1000)["p99_ms"], 0)
        self.assertIsNone(latency([0])["operations_per_second"])


class DatasetTests(unittest.TestCase):
    def test_schema_rejects_duplicates_missing_references_and_incomplete_grades(self):
        source = ROOT / "evaluation"
        filenames = ("queries.json", "qrels.json", "corpus_manifest.json")
        cases = [
            ("queries.json", lambda d: d["queries"].append(d["queries"][0])),
            ("qrels.json", lambda d: d["grades"][next(iter(d["grades"]))].pop()),
            ("corpus_manifest.json", lambda d: d["snapshots"][0]["documents"].append("doc-missing")),
        ]
        for changed, modify in cases:
            with self.subTest(filename=changed), tempfile.TemporaryDirectory() as folder:
                target = Path(folder)
                for name in filenames:
                    data = json.loads((source / name).read_text(encoding="utf-8"))
                    if name == changed:
                        modify(data)
                    (target / name).write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(EvaluationError):
                    load_dataset(target)

    def test_fingerprints_and_repeatability_of_production_ranking(self):
        data = load_dataset(ROOT / "evaluation")
        with sample_corpus() as folder:
            docs = load_corpus(folder).documents
        index = build_index(docs)
        baseline = manifest(docs, index)
        self.assertEqual(baseline, manifest(list(reversed(docs)), index))
        changed = [replace(docs[0], text=docs[0].text + " New content."), *docs[1:]]
        with self.assertRaises(EvaluationError):
            snapshot_for(data, manifest(changed, build_index(changed)))
        runs = [evaluate(index, docs, data, "test") for _ in range(2)]
        self.assertEqual(runs[0]["queries"], runs[1]["queries"])
        self.assertEqual(runs[0]["summary"], runs[1]["summary"])
        self.assertEqual(runs[0]["coverage"], {"judged": 31 * 38, "expected": 31 * 38})
        altered = {**runs[0], "summary": {}}
        with self.assertRaises(EvaluationError):
            validate_artifact(altered, "evaluation")

    def test_robustness_is_separate_and_preserves_query_semantics(self):
        rows = json.loads((ROOT / "evaluation" / "robustness.json").read_text(encoding="utf-8"))
        for row in rows:
            text = " ".join([row["query"]] * row.get("repeat", 1))
            if not row["accepted"]:
                with self.assertRaises(QueryError):
                    parse_query(text, row["mode"])
            else:
                parsed = parse_query(text, row["mode"])
                for name in ("tokens", "terms"):
                    if name in row:
                        self.assertEqual(getattr(parsed, name), tuple(row[name]))

    def test_independent_scan_matches_positions_counts_and_ties(self):
        docs = [Document("doc-z", "z.txt", "Same", "a b a a"), Document("doc-a", "a.txt", "same", "a a a b"),
                Document("doc-b", "b.txt", "Bee", "a b")]
        prepared = [ScanDocument(doc, tokens, Counter(tokens)) for doc, tokens in prepare_documents(docs)]
        index = build_index(docs)
        for text in ['"a a"', '"a b a"', "zz", "a b", 'b "a a"']:
            for mode in ("any", "all", "phrase"):
                query = parse_query(text, mode)
                assert_equivalent(search([("corpus", index)], query), scan_documents(prepared, query))
        self.assertEqual([h.doc_id for h in scan_documents(prepared, parse_query("a a", "phrase"))["hits"]],
                         ["doc-a", "doc-z"])
        measures, samples = compare(index, docs, [{"id": "q1", "text": "a b", "mode": "phrase"}],
                                    seed=1, repetitions=3, warmups=2)
        self.assertEqual(len(samples), 3)
        self.assertEqual(measures["indexed"]["samples"], 3)
        self.assertIn("presentation_ns", samples[0])
        self.assertTrue(all(s["indexed_ns"] >= 0 for s in samples))
        self.assertEqual(samples[0]["posting_lists"], 2)
        self.assertEqual(samples[0]["posting_entries"], 6)
        self.assertEqual(samples[0]["candidates_before_phrase"], 3)


class QualityApiTests(ServerTestCase):
    def test_controlled_jobs_and_locked_downloads(self):
        admin = self.make_admin("quality-admin@example.test")
        member = self.signup("quality-member@example.test")
        self.assertEqual(member.get("/api/admin/quality")[0], 403)
        self.assertEqual(member.post("/api/admin/quality/evaluation", {})[0], 403)
        self.assertEqual(member.get("/api/admin/quality/download/evaluation.json")[0], 403)
        self.assertEqual(admin.post("/api/admin/quality/evaluation", {}, csrf=False)[0], 403)
        self.assertEqual(admin.post("/api/admin/quality/benchmark", {"repetitions": 51})[0], 400)
        self.assertEqual(admin.get("/api/admin/quality/download/unknown.json")[0], 404)
        self.assertTrue(member.upload("/api/attachments", "quality-secret.txt", b"Never disclose private evaluation text.")[0] < 300)
        before = admin.get("/api/admin/quality")[1]
        self.assertIsNone(before["evaluation"])
        self.assertTrue(before["can_run"])
        gate = threading.Event()
        entered = threading.Event()
        def delayed(*args, **kwargs):
            entered.set()
            if not gate.wait(4):
                raise RuntimeError("test fixture timed out")
            return evaluate(*args, **kwargs)

        with patch("backend.services.quality.evaluate", side_effect=delayed):
            try:
                self.assertEqual(admin.post("/api/admin/quality/evaluation", {})[0], 202)
                self.assertTrue(entered.wait(4))
                self.assertEqual(admin.post("/api/admin/quality/benchmark", {})[0], 409)
            finally:
                gate.set()
            complete = self.wait_for_run(admin)
        report_id = complete["evaluation"]["id"]
        self.assertFalse(complete["evaluation"]["stale"])
        self.assertEqual(complete["evaluation"]["summary"]["queries"], 38)
        self.assertNotIn("quality-secret", json.dumps(admin.get("/api/admin/quality/results/evaluation")[1]))
        self.assertIn("attachment;", admin.get("/api/admin/quality/download/per-query.csv")[2].getheader("Content-Disposition"))
        self.assertTrue((self.cfg.data_dir / "search-quality.json").is_file())
        self.assertEqual(admin.post("/api/admin/quality/benchmark", {"repetitions": 1})[0], 202)
        measured = self.wait_for_run(admin)["benchmark"]
        self.assertEqual(measured["retrieval"]["indexed"]["samples"], 38)
        saved = admin.get("/api/admin/quality/results/benchmark")[1]
        with self.assertRaises(EvaluationError):
            validate_artifact({**saved, "samples": saved["samples"][:-1]}, "benchmark")
        with patch("backend.services.quality.evaluate", side_effect=OSError):
            self.assertEqual(admin.post("/api/admin/quality/evaluation", {})[0], 202)
            failed = self.wait_for_run(admin)
        self.assertIn("failed", failed["last_failure"])
        self.assertEqual(failed["evaluation"]["id"], report_id)
        status, _, _ = admin.upload("/api/admin/documents", "quality-extra.txt",
                                    b"Title: Extra sample\nCategory: Test\n---\nA new shared document.")
        self.assertEqual(status, 201)
        stale = admin.get("/api/admin/quality")[1]
        self.assertTrue(stale["evaluation"]["stale"])
        self.assertFalse(stale["can_run"])
        self.assertEqual(admin.post("/api/admin/quality/evaluation", {})[0], 409)
        self.assertEqual(self.app.analytics.logs["usage"].read_lines(), [])
        self.assertEqual(self.app.analytics.logs["benchmark"].read_lines(), [])

    def wait_for_run(self, client):
        for _ in range(80):
            state = client.get("/api/admin/quality")[1]
            if not state["running"]:
                return state
            time.sleep(.05)
        self.fail("Search Quality job did not complete")
