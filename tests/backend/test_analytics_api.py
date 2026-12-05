"""Search analytics API: real figures from real searches, access control, privacy, validation, freshness."""

from __future__ import annotations

import importlib.util
import unittest
import uuid
from urllib.parse import urlencode

from tests.backend.helpers import ServerTestCase

HAS_ANALYSIS = all(importlib.util.find_spec(m) for m in ("pandas", "matplotlib"))


def submit(client, q, **extra):
    params = {"q": q, "record": "1", "event": uuid.uuid4().hex, "sources": "corpus", **extra}
    status, data, _ = client.get("/api/search?" + urlencode(params))
    assert status == 200, data
    return data


@unittest.skipUnless(HAS_ANALYSIS, "pandas and matplotlib aren't installed")
class AnalyticsApiTests(ServerTestCase):
    corpus_files = ["01-inverted-index-fundamentals.txt", "07-hash-tables.txt", "10-binary-search.txt",
                    "19-password-hashing.txt"]

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

    def setUp(self):
        self.app.analytics.logs["usage"].reset()
        self.app.analytics.logs["benchmark"].reset()
        with self.app.analytics.settings.update() as s:
            s["collection_enabled"] = True
        if not hasattr(type(self), "_admin"):
            type(self)._admin = self.make_admin("an-admin@virelix.test")
            m = self.signup("an-member@virelix.test")
            m.patch("/api/me/prefs", {"share_search_analytics": True})
            type(self)._member = m
        self.admin, self.member = type(self)._admin, type(self)._member

    def summary(self, **params):
        status, data, _ = self.admin.get("/api/admin/analytics/summary?" + urlencode(params or {"range": "all"}))
        self.assertEqual(status, 200, data)
        return data

    def test_figures_match_the_searches_that_were_made(self):
        totals = [submit(self.member, q)["total"] for q in
                  ("hash table", "hash", "binary search", "quokkaphile", "Hash  TABLE")]
        r = self.summary(range="all")
        s = r["summary"]
        self.assertEqual(s["searches"], 5)
        self.assertEqual(s["unique_queries"], 4)                   # "hash table" twice, different spelling
        self.assertEqual(s["zero_results"], sum(1 for t in totals if t == 0))
        self.assertEqual(s["zero_results"], 1)
        self.assertAlmostEqual(s["success_rate"], 4 / 5)
        self.assertEqual([(t["term"], t["frequency"]) for t in r["top_terms"]],
                         [("hash", 3), ("table", 2), ("binary", 1), ("quokkaphile", 1), ("search", 1)])
        events, _ = self.app.analytics.logs["usage"].read_events()
        latencies = sorted(e["response_time_ms"] for e in events)
        self.assertAlmostEqual(s["latency_ms"]["min"], latencies[0])
        self.assertAlmostEqual(s["latency_ms"]["max"], latencies[-1])
        self.assertAlmostEqual(s["latency_ms"]["median"], latencies[2])
        self.assertEqual(r["records"]["rejected"], 0)
        self.assertEqual(r["range"]["timezone"], "UTC")

    def test_new_events_and_index_changes_refresh_the_analysis(self):
        submit(self.member, "hash")
        self.assertEqual(self.summary()["summary"]["searches"], 1)
        submit(self.member, "hash")
        self.assertEqual(self.summary()["summary"]["searches"], 2)            # cache invalidated by the new event
        status, before, _ = self.admin.get("/api/admin/analytics/document-frequency?q=xylophonic")
        self.assertEqual(before["total"], 0)
        owner = self.owner()
        status, _, _ = owner.upload("/api/admin/documents", "zz-xylo.txt", b"Title: Xylo\n---\nxylophonic xylophonic notes")
        self.assertEqual(status, 201)
        _, after, _ = self.admin.get("/api/admin/analytics/document-frequency?q=xylophonic")
        self.assertEqual([(t["term"], t["df"], t["cf"]) for t in after["items"]], [("xylophonic", 1, 2)])
        owner.post("/api/admin/documents/remove", {"doc_ids": [d["doc_id"] for d in self.app.corpus.list_documents("Xylo", "", "title_asc")]})

    def test_document_frequency_endpoint(self):
        _, d, _ = self.admin.get("/api/admin/analytics/document-frequency?per_page=5")
        self.assertEqual((d["per_page"], d["page"], len(d["items"])), (5, 1, 5))
        self.assertEqual([x["rank"] for x in d["items"]], [1, 2, 3, 4, 5])
        self.assertEqual(d["index"]["documents"], len(self.app.corpus.snapshot()[0].documents))
        _, by_term, _ = self.admin.get("/api/admin/analytics/document-frequency?sort=term&per_page=5")
        terms = [x["term"] for x in by_term["items"]]
        self.assertEqual(terms, sorted(terms))
        _, desc, _ = self.admin.get("/api/admin/analytics/document-frequency?sort=df&order=asc&per_page=5")
        self.assertTrue(all(x["df"] == 1 for x in desc["items"]))
        for bad in ("sort=popularity", "order=up"):
            status, _, _ = self.admin.get("/api/admin/analytics/document-frequency?" + bad)
            self.assertEqual(status, 400, bad)

    def test_private_attachment_terms_never_reach_analytics(self):
        self.member.upload("/api/attachments", "diary.txt", b"Glimmerquartz private diary entry.")
        submit(self.member, "glimmerquartz", sources="corpus,attachments")
        _, d, _ = self.admin.get("/api/admin/analytics/document-frequency?q=glimmerquartz")
        self.assertEqual(d["total"], 0)
        r = self.summary()
        self.assertEqual(r["summary"]["searches"], 0)
        for name in ("top_terms", "query_terms", "activity", "performance", "document_frequency"):
            status, body, _ = self.admin.get(f"/api/admin/analytics/export/{name}.csv?range=all")
            self.assertEqual(status, 200, name)
            self.assertNotIn("glimmerquartz", body.decode("utf-8-sig").lower())
            self.assertNotIn("diary", body.decode("utf-8-sig").lower())
        self.member.delete("/api/attachments")

    def test_validation_and_unknown_resources(self):
        for qs in ("range=90d", "range=custom&from=2026-11-05&to=2026-11-01", "range=custom&from=11-01&to=2026-11-02",
                   "dataset=private"):
            status, data, _ = self.admin.get("/api/admin/analytics/summary?" + qs)
            self.assertEqual(status, 400, qs)
        status, _, _ = self.admin.get("/api/admin/analytics/charts/secrets")
        self.assertEqual(status, 404)
        status, _, _ = self.admin.get("/api/admin/analytics/export/users.csv")
        self.assertEqual(status, 404)
        status, data, _ = self.admin.get("/api/admin/analytics/charts/top-terms?range=all")
        self.assertEqual((status, data["error"]["code"]), (404, "no_data"))   # no observations: no picture

    def test_custom_range_includes_both_days(self):
        submit(self.member, "hash")
        events, _ = self.app.analytics.logs["usage"].read_events()
        day = events[0]["timestamp"][:10]
        r = self.summary(range="custom", **{"from": day, "to": day})
        self.assertEqual(r["summary"]["searches"], 1)
        self.assertEqual(r["activity"], [{"date": day, "searches": 1, "zero_results": 0}])

    def test_charts_and_exports(self):
        submit(self.member, "hash table")
        for chart in ("top-terms", "latency", "document-frequency"):
            status, body, resp = self.admin.get(f"/api/admin/analytics/charts/{chart}?range=all&download=1")
            self.assertEqual(status, 200, chart)
            self.assertEqual(resp.getheader("Content-Type"), "image/png")
            self.assertTrue(body.startswith(b"\x89PNG"))
            self.assertIn("attachment;", resp.getheader("Content-Disposition"))
        status, body, resp = self.admin.get("/api/admin/analytics/export/top_terms.csv?range=all")
        self.assertEqual(status, 200)
        self.assertEqual(body.decode("utf-8-sig").splitlines()[1:], ["1,hash,1,1,0.5", "2,table,1,1,0.5"])

    def test_csv_downloads_keep_encoding_cache_headers_and_owner_boundary(self):
        submit(self.member, "hash table")
        aggregate = "/api/admin/analytics/export/top_terms.csv?range=all"
        raw = "/api/owner/analytics/export/raw.csv?dataset=usage"
        for client, path, disposition in (
            (self.admin, aggregate, r'^attachment; filename="virelix-top-terms-usage-all\.csv"$'),
            (self.owner(), raw, r'^attachment; filename="virelix-usage-events-\d{8}\.csv"$'),
        ):
            with self.subTest(path=path):
                status, body, response = client.get(path)
                self.assertEqual(status, 200)
                self.assertTrue(body.startswith(b"\xef\xbb\xbf"))
                self.assertEqual(response.getheader("Content-Type"), "text/csv; charset=utf-8")
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                self.assertRegex(response.getheader("Content-Disposition"), disposition)
        self.assertEqual(self.admin.get(raw)[0], 403)

    def test_benchmark_dataset_is_separate(self):
        self.admin.post("/api/admin/analytics/benchmark", {"repetitions": 1})
        submit(self.member, "hash")
        bench = self.summary(dataset="benchmark", range="all")
        usage = self.summary(dataset="usage", range="all")
        self.assertEqual(usage["summary"]["searches"], 1)
        self.assertEqual(bench["summary"]["searches"], self.app.analytics.logs["benchmark"].stats()["events"])
        self.assertIn("by_query_class", bench)
        self.assertNotIn("by_query_class", usage)

    def test_members_cannot_reach_any_analytics_resource(self):
        member = self.signup(f"an-deny-{uuid.uuid4().hex[:6]}@virelix.test")
        for path in ("/api/admin/analytics/summary", "/api/admin/analytics/document-frequency",
                     "/api/admin/analytics/charts/latency", "/api/admin/analytics/export/top_terms.csv"):
            status, _, _ = member.get(path)
            self.assertEqual(status, 403, path)

    def test_admin_overview_reports_the_same_numbers(self):
        submit(self.member, "hash")
        submit(self.member, "quokkaphile")
        _, ov, _ = self.admin.get("/api/admin/overview")
        s = self.summary(range="all")["summary"]
        self.assertTrue(ov["search"]["available"])
        self.assertEqual(ov["search"]["searches"], s["searches"])
        self.assertAlmostEqual(ov["search"]["mean_latency_ms"], s["latency_ms"]["mean"])
        self.assertAlmostEqual(ov["search"]["zero_result_rate"], 0.5)


if __name__ == "__main__":
    unittest.main()
