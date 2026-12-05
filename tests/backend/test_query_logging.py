"""Search telemetry: event creation, submission semantics, consent, privacy, persistence and access."""

from __future__ import annotations

import csv
import io
import json
import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from backend.telemetry.benchmark import QUERY_SET
from backend.telemetry.events import REQUIRED, make_event, normalise_event_id, utc_timestamp
from backend.telemetry.store import EventLog, EventLogError
from tests.backend.helpers import ServerTestCase


def eid() -> str:
    return uuid.uuid4().hex


def search_url(q, event=None, record="1", **extra) -> str:
    params = {"q": q, "record": record, **extra}
    if event is not None:
        params["event"] = event
    return "/api/search?" + urlencode(params)


class QueryLoggingTests(ServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

    def setUp(self):
        self.owner()
        self.app.analytics.logs["usage"].reset()
        with self.app.analytics.settings.update() as s:
            s["collection_enabled"] = True

    def tearDown(self):
        with self.app.analytics.settings.update() as s:
            s["collection_enabled"] = False

    def member(self, email, opt_in=True):
        c = self.signup(email, "Member Person")
        if opt_in:
            status, data, _ = c.patch("/api/me/prefs", {"share_search_analytics": True})
            self.assertEqual(status, 200, data)
        return c

    def events(self):
        events, damaged = self.app.analytics.logs["usage"].read_events()
        self.assertEqual(damaged, 0)
        return events

    # -- creation ------------------------------------------------------------------
    def test_eligible_submission_is_recorded_with_measured_fields(self):
        c = self.member("log-a@virelix.test")
        before = datetime.now(timezone.utc)
        status, data, _ = c.get(search_url("  Inverted INDEX ", eid(), sources="corpus"))
        after = datetime.now(timezone.utc)
        self.assertEqual(status, 200, data)
        self.assertNotIn("elapsed_ms", data)            # internal fields never reach the client
        self.assertNotIn("token_count", data)
        [ev] = self.events()
        for field in REQUIRED:
            self.assertIn(field, ev)
        self.assertEqual(ev["query"], "Inverted INDEX")
        self.assertEqual(ev["normalized_terms"], ["inverted", "index"])
        self.assertEqual(ev["result_count"], data["total"])
        self.assertEqual(ev["matching_mode"], "any")
        self.assertEqual(ev["source"], "shared_corpus")
        self.assertEqual(ev["dataset"], "usage")
        self.assertGreaterEqual(ev["response_time_ms"], 0)
        self.assertAlmostEqual(round(ev["response_time_ms"], 2), data["response_time_ms"], delta=0.011)
        ts = datetime.fromisoformat(ev["timestamp"].replace("Z", "+00:00"))
        self.assertTrue(ev["timestamp"].endswith("Z"))
        self.assertLessEqual(before - timedelta(milliseconds=1), ts)
        self.assertLessEqual(ts, after)

    def test_zero_result_search_is_recorded(self):
        c = self.member("log-zero@virelix.test")
        status, data, _ = c.get(search_url("quokkaphile", eid(), sources="corpus"))
        self.assertEqual((status, data["total"]), (200, 0))
        [ev] = self.events()
        self.assertEqual(ev["result_count"], 0)

    def test_question_event_keeps_original_text_and_effective_terms(self):
        c = self.member("log-question@virelix.test")
        question = "What is an inverted index?"
        status, result, _ = c.get(search_url(question, eid(), sources="corpus"))
        self.assertEqual(status, 200)
        [event] = self.events()
        self.assertEqual(event["query"], question)
        self.assertEqual(event["normalized_terms"], ["inverted", "index"])
        self.assertEqual(event["token_count"], 5)
        self.assertEqual(event["result_count"], result["total"])

    def test_repeated_intentional_submissions_are_separate_events(self):
        c = self.member("log-rep@virelix.test")
        for _ in range(3):
            c.get(search_url("hash table", eid(), sources="corpus"))
        self.assertEqual([e["query"] for e in self.events()], ["hash table"] * 3)

    def test_retry_with_the_same_submission_id_is_stored_once(self):
        c = self.member("log-retry@virelix.test")
        same = eid()
        for _ in range(3):
            status, _, _ = c.get(search_url("hash table", same, sources="corpus"))
            self.assertEqual(status, 200)
        self.assertEqual(len(self.events()), 1)
        hyphenated = str(uuid.UUID(same))
        c.get(search_url("hash table", hyphenated, sources="corpus"))
        self.assertEqual(len(self.events()), 1)        # same ID written with hyphens

    def test_paging_sorting_filtering_and_overview_create_no_events(self):
        c = self.member("log-page@virelix.test")
        c.get(search_url('"the"', record="", page="2", sources="corpus"))
        c.get(search_url('"the"', record="", sort="title_asc", sources="corpus"))
        c.get(search_url('"the"', record="1", sources="corpus"))          # history only: no event ID
        c.get('/api/search/overview?q=%22the%22')
        self.assertEqual(self.events(), [])

    def test_invalid_and_malformed_submissions_create_no_events(self):
        c = self.member("log-invalid@virelix.test")
        status, data, _ = c.get(search_url("!!!", eid(), sources="corpus"))
        self.assertEqual((status, data["error"]["code"]), (400, "invalid_query"))
        status, _, _ = c.get(search_url("", eid(), sources="corpus"))
        self.assertEqual(status, 400)
        c.get(search_url("hash", "not-an-id", sources="corpus"))
        c.get(search_url("hash", "z" * 32, sources="corpus"))
        self.assertEqual(self.events(), [])

    # -- consent -------------------------------------------------------------------
    def test_nothing_is_recorded_without_both_owner_switch_and_member_opt_in(self):
        silent = self.member("log-silent@virelix.test", opt_in=False)
        silent.get(search_url("hash", eid(), sources="corpus"))
        self.assertEqual(self.events(), [])
        opted = self.member("log-optin@virelix.test")
        with self.app.analytics.settings.update() as s:
            s["collection_enabled"] = False
        opted.get(search_url("hash", eid(), sources="corpus"))
        self.assertEqual(self.events(), [])

    def test_new_accounts_have_not_opted_in(self):
        c = self.signup("log-default@virelix.test")
        status, me, _ = c.get("/api/me")
        self.assertFalse(me["prefs"]["share_search_analytics"])
        status, notice, _ = c.get("/api/analytics/notice")
        self.assertEqual(status, 200)
        self.assertFalse(notice["opted_in"])
        self.assertTrue(notice["collection_enabled"])

    def test_personal_history_setting_is_independent_of_analytics(self):
        c = self.member("log-hist@virelix.test")
        c.patch("/api/me/prefs", {"save_history": False})
        c.get(search_url("binary search", eid(), sources="corpus"))
        self.assertEqual(len(self.events()), 1)
        _, hist, _ = c.get("/api/history")
        self.assertEqual(hist["items"], [])
        other = self.signup("log-hist2@virelix.test")                  # history on, analytics off
        other.get(search_url("binary search", eid(), sources="corpus"))
        _, hist, _ = other.get("/api/history")
        self.assertEqual(len(hist["items"]), 1)
        self.assertEqual(len(self.events()), 1)

    # -- privacy -------------------------------------------------------------------
    def test_searches_that_read_private_files_are_never_recorded(self):
        c = self.member("log-private@virelix.test")
        status, _, _ = c.upload("/api/attachments", "secret.txt", b"Zephyrine quarterly salary notes for Pat.")
        self.assertEqual(status, 201)
        c.get(search_url("zephyrine", eid()))                                    # default: corpus + attachments
        c.get(search_url("zephyrine", eid(), sources="attachments"))             # private only
        c.get(search_url("zephyrine salary", eid(), sources="corpus,attachments"))
        self.assertEqual(self.events(), [])
        c.get(search_url("hash table", eid(), sources="corpus"))                 # shared only: eligible
        events = self.events()
        self.assertEqual([e["query"] for e in events], ["hash table"])
        raw = self.app.analytics.logs["usage"].path.read_text(encoding="utf-8")
        self.assertNotIn("zephyrine", raw.lower())
        self.assertNotIn("secret.txt", raw)

    def test_members_without_attachments_count_as_shared_only(self):
        c = self.member("log-noatt@virelix.test")
        c.get(search_url("hash table", eid()))       # both sources selected, but no private index exists
        self.assertEqual(len(self.events()), 1)

    def test_events_contain_no_account_information(self):
        email = "log-anon@virelix.test"
        c = self.member(email)
        c.get(search_url("password hashing", eid(), sources="corpus"))
        raw = self.app.analytics.logs["usage"].path.read_text(encoding="utf-8")
        user = self.app.auth.find_by_email(email)
        for secret in (email, user["id"], "Member Person", c.cookies.get("vx_session", "x" * 20)):
            self.assertNotIn(secret, raw)
        [ev] = self.events()
        self.assertFalse({"user", "user_id", "email", "session", "ip"} & set(ev))

    # -- concurrency and failures ------------------------------------------------------
    def test_concurrent_submissions_are_all_stored_intact(self):
        clients = [self.member(f"log-conc{i}@virelix.test") for i in range(4)]
        ids = [eid() for _ in range(24)]
        errors = []

        def go(i):
            status, _, _ = clients[i % 4].get(search_url(f"hash table {i % 3}", ids[i], sources="corpus"))
            if status != 200:
                errors.append(status)
        threads = [threading.Thread(target=go, args=(i,)) for i in range(24)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        lines = self.app.analytics.logs["usage"].read_lines()
        self.assertEqual(len(lines), 24)
        self.assertEqual(sorted(json.loads(x)["event_id"] for x in lines), sorted(ids))

    def test_a_write_failure_never_breaks_the_search(self):
        c = self.member("log-fail@virelix.test")
        log = self.app.analytics.logs["usage"]
        original = log.path
        blocker = original.parent / "blocked"
        blocker.mkdir(parents=True, exist_ok=True)
        log.path = blocker                               # a directory: opening it for append fails
        try:
            status, data, _ = c.get(search_url("hash table", eid(), sources="corpus"))
            self.assertEqual(status, 200)
            self.assertGreater(data["total"], 0)
            self.assertEqual(self.app.analytics.outcomes.get("write_failed", 0) >= 1, True)
            self.assertGreaterEqual(log.write_failures, 1)
        finally:
            log.path = original
            blocker.rmdir()
        self.assertEqual(self.events(), [])


class AccessTests(ServerTestCase):
    corpus_files = ["01-inverted-index-fundamentals.txt", "07-hash-tables.txt", "10-binary-search.txt"]

    def test_role_checks_on_every_analytics_operation(self):
        owner = self.owner()
        admin = self.make_admin("acc-admin@virelix.test")
        member = self.signup("acc-member@virelix.test")
        anon = self.client()
        owner_only = [("POST", "/api/owner/analytics/collection", {"enabled": True}),
                      ("POST", "/api/owner/analytics/reset", {"dataset": "usage"}),
                      ("GET", "/api/owner/analytics/export/raw.csv?dataset=usage", None)]
        admin_ops = [("GET", "/api/admin/analytics/policy", None), ("GET", "/api/admin/analytics/benchmark/runs", None),
                     ("POST", "/api/admin/analytics/benchmark", {"repetitions": 1})]
        for method, path, body in owner_only + admin_ops:
            status, _, _ = (member.get(path) if method == "GET" else member.post(path, body))
            self.assertEqual(status, 403, f"member {method} {path}")
            status, _, _ = (anon.get(path) if method == "GET" else anon.post(path, body))
            self.assertEqual(status, 401, f"anonymous {method} {path}")
        for method, path, body in owner_only:
            status, _, _ = (admin.get(path) if method == "GET" else admin.post(path, body))
            self.assertEqual(status, 403, f"admin {method} {path}")
        for method, path, body in admin_ops:
            status, _, _ = (admin.get(path) if method == "GET" else admin.post(path, body))
            self.assertIn(status, (200, 201), f"admin {method} {path}")
        status, policy, _ = owner.get("/api/admin/analytics/policy")
        self.assertEqual(status, 200)
        self.assertNotIn("query", json.dumps(policy["datasets"]))

    def test_owner_switch_validation_and_audit(self):
        owner = self.owner()
        status, data, _ = owner.post("/api/owner/analytics/collection", {"enabled": "yes"})
        self.assertEqual(status, 400)
        status, data, _ = owner.post("/api/owner/analytics/collection", {"enabled": True})
        self.assertEqual((status, data["collection_enabled"]), (200, True))
        owner.post("/api/owner/analytics/collection", {"enabled": False})
        actions = [a["action"] for a in self.app.db.read_audit()]
        self.assertIn("analytics.collection_enabled", actions)
        self.assertIn("analytics.collection_disabled", actions)

    def test_raw_export_is_owner_only_and_neutralises_formulas(self):
        owner = self.owner()
        owner.post("/api/owner/analytics/collection", {"enabled": True})
        m = self.signup("acc-csv@virelix.test")
        m.patch("/api/me/prefs", {"share_search_analytics": True})
        for q in ("=HYPERLINK(index)", "+index", "@index", "hash"):
            m.get(search_url(q, eid(), sources="corpus"))
        status, body, resp = owner.get("/api/owner/analytics/export/raw.csv?dataset=usage")
        self.assertEqual(status, 200)
        self.assertIn("attachment;", resp.getheader("Content-Disposition"))
        rows = list(csv.DictReader(io.StringIO(body.decode("utf-8-sig"))))
        self.assertEqual([r["query"] for r in rows], ["'=HYPERLINK(index)", "'+index", "'@index", "hash"])
        self.assertNotIn("acc-csv@virelix.test", body.decode("utf-8-sig"))
        status, _, _ = owner.get("/api/owner/analytics/export/raw.csv?dataset=../../users")
        self.assertEqual(status, 400)
        owner.post("/api/owner/analytics/collection", {"enabled": False})

    def test_reset_deletes_a_dataset(self):
        owner = self.owner()
        owner.post("/api/admin/analytics/benchmark", {"repetitions": 1})
        status, data, _ = owner.post("/api/owner/analytics/reset", {"dataset": "benchmark"})
        self.assertEqual(status, 200)
        self.assertEqual(data["removed"], len(QUERY_SET))
        self.assertEqual(self.app.analytics.logs["benchmark"].read_lines(), [])
        status, _, _ = owner.post("/api/owner/analytics/reset", {"dataset": "everything"})
        self.assertEqual(status, 400)


class BenchmarkTests(ServerTestCase):
    def test_benchmark_runs_the_fixed_query_set_through_the_real_engine(self):
        admin = self.make_admin("bench-admin@virelix.test")
        status, run, _ = admin.post("/api/admin/analytics/benchmark", {"repetitions": 2})
        self.assertEqual(status, 201, run)
        self.assertEqual(run["events"], 2 * len(QUERY_SET))
        self.assertEqual(run["corpus_documents"], 31)
        self.assertEqual(run["vocabulary_size"], 2073)
        self.assertIn("perf_counter", run["environment"]["timer"])
        events, _ = self.app.analytics.logs["benchmark"].read_events()
        self.assertEqual(len(events), 2 * len(QUERY_SET))
        self.assertTrue(all(e["dataset"] == "benchmark" and e["benchmark_run"] == run["run_id"] for e in events))
        self.assertTrue(all(e["response_time_ms"] >= 0 for e in events))
        by_query = {(e["query"], e["matching_mode"]): e["result_count"] for e in events}
        # Expected counts verified by hand against the sample corpus (see backend/telemetry/benchmark.py).
        self.assertEqual(by_query[("quokkaphile", "any")], 0)
        self.assertEqual(by_query[("blockchain", "any")], 0)
        self.assertEqual(by_query[("zzqxvv index", "all")], 0)
        self.assertEqual(by_query[('"the"', "any")], 31)
        self.assertEqual(by_query[("inverted index", "phrase")], 4)
        self.assertEqual(self.app.analytics.logs["usage"].read_lines(), [])   # never mixed with usage data
        for bad in (0, 11, "3", True):
            status, _, _ = admin.post("/api/admin/analytics/benchmark", {"repetitions": bad})
            self.assertEqual(status, 400, bad)


class EventLogUnitTests(unittest.TestCase):
    def event(self, ts=None, **kw):
        base = dict(dataset="usage", event_id=eid(), query="hash", terms=["hash"], token_count=1, mode="any",
                    categories=[], result_count=3, response_time_ms=0.5)
        base.update(kw)
        return make_event(**base, timestamp=ts)

    def test_missing_file_reads_as_empty(self):
        with TemporaryDirectory() as d:
            log = EventLog(Path(d) / "nope" / "events.jsonl")
            self.assertEqual(log.read_events(), ([], 0))
            self.assertEqual(log.stats()["events"], 0)
            self.assertTrue(log.append(self.event()))
            self.assertEqual(len(log.read_lines()), 1)

    def test_damaged_lines_are_counted_not_fatal(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "e.jsonl"
            good = json.dumps(self.event())
            p.write_text(f"{good}\n{{\"event_id\": \"cut-off\n[1,2]\n\n{good[:-1]}x\n", encoding="utf-8")
            events, damaged = EventLog(p).read_events()
            self.assertEqual((len(events), damaged), (1, 3))

    def test_prune_removes_expired_and_damaged_lines(self):
        with TemporaryDirectory() as d:
            log = EventLog(Path(d) / "e.jsonl")
            now = datetime(2026, 11, 28, tzinfo=timezone.utc)
            log.append(self.event(ts=utc_timestamp(now - timedelta(days=100))))
            log.append(self.event(ts=utc_timestamp(now - timedelta(days=10))))
            with log.path.open("a", encoding="utf-8") as fh:
                fh.write("not json\n")
            result = log.prune(90, now=now)
            self.assertEqual(result, {"kept": 1, "expired": 1, "damaged_removed": 1})
            self.assertEqual(len(log.read_lines()), 1)

    def test_append_failure_raises(self):
        with TemporaryDirectory() as d:
            log = EventLog(Path(d))                  # a directory can't be appended to
            with self.assertRaises(EventLogError):
                log.append(self.event())
            self.assertEqual(log.write_failures, 1)

    def test_event_validation(self):
        self.assertEqual(normalise_event_id("A" * 32), "a" * 32)
        self.assertIsNone(normalise_event_id("../etc/passwd"))
        self.assertIsNone(normalise_event_id(123))
        with self.assertRaises(ValueError):
            self.event(response_time_ms=-1)
        with self.assertRaises(ValueError):
            self.event(dataset="private")
        with self.assertRaises(ValueError):
            self.event(event_id="XYZ")


if __name__ == "__main__":
    unittest.main()
