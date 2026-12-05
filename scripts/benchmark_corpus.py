#!/usr/bin/env python3
"""Measure an isolated real corpus through production index and HTTP entry points."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gc
import http.client
import json
import os
from pathlib import Path
import platform
import statistics
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter, perf_counter_ns
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.config import Config, MailConfig  # noqa: E402
from backend.search.benchmarking import ScanDocument, assert_equivalent, latency, percentile, prepare_documents, scan_documents  # noqa: E402
from backend.search.engine import parse_query, parse_refinements, search  # noqa: E402
from backend.search.index import InvertedIndex, build_index  # noqa: E402
from backend.search.loader import load_corpus  # noqa: E402
from backend.server import create_server  # noqa: E402
from scripts.smoke_test import Client, EMAIL, KEY, PASSWORD  # noqa: E402

WORKLOAD = ROOT / "evaluation/expanded/queries.json"


def memory():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (field, ctypes.c_size_t) for field in
                ("peak", "rss", "peak_paged", "paged", "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile")
            ]

        counters = Counters()
        counters.size = ctypes.sizeof(counters)
        get_process = ctypes.windll.kernel32.GetCurrentProcess
        get_process.restype = wintypes.HANDLE
        read = ctypes.windll.psapi.GetProcessMemoryInfo
        read.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
        if not read(get_process(), ctypes.byref(counters), counters.size):
            raise ctypes.WinError()
        return {"rss_bytes": counters.rss, "peak_bytes": counters.peak}
    status = Path("/proc/self/status")
    if status.is_file():
        amounts = {}
        for line in status.read_text().splitlines():
            key, _, value = line.partition(":")
            if key in {"VmRSS", "VmHWM"}:
                amounts[key] = int(value.split()[0]) * 1024
        return {"rss_bytes": amounts["VmRSS"], "peak_bytes": amounts["VmHWM"]}
    return {"rss_bytes": None, "peak_bytes": None}


def http_search(port, row, cookies):
    params = {"q": row["text"], "mode": row["mode"], "sources": "corpus", "per_page": 10}
    if row.get("refinements"):
        params["refine"] = json.dumps(row["refinements"])
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    start = perf_counter_ns()
    try:
        conn.request("GET", "/api/search?" + urlencode(params), headers={"Cookie": cookies})
        response = conn.getresponse()
        payload = response.read()
        elapsed = perf_counter_ns() - start
        assert response.status == 200, (row, response.status, payload[:300])
    finally:
        conn.close()
    result = json.loads(payload)
    assert result["ranking"] == "term_frequency"
    return elapsed, result


def server_trial(corpus, data, original_count, queries):
    cfg = Config(port=0, corpus_dir=corpus, data_dir=data, secret_key="isolated-benchmark-only", quiet=True,
                 dev_mailbox_key=KEY, mail=MailConfig(mode="development"))
    started = perf_counter()
    server, app = create_server(cfg)
    try:
        status = app.corpus.index_status()
        assert status["state"] == "current", status
        assert status["stats"]["documents"] == original_count
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.025}, daemon=True)
        thread.start()
        port = server.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request("GET", "/api/health")
            response = conn.getresponse()
            assert response.status == 200
            response.read()
        finally:
            conn.close()
        boot_ms = (perf_counter() - started) * 1000
        current = memory()
        report = {"startup_ms": boot_ms, "event": status["last_event"]["event"], "memory": current}
        if queries:
            client = Client(port)
            assert client.call("GET", "/api/auth/session")[0] == 200
            assert client.call("POST", "/api/auth/register", {
                "name": "Corpus Measurement", "email": EMAIL, "password": PASSWORD,
                "confirm_password": PASSWORD, "accept_terms": True,
            })[0] == 201
            _, mailbox = client.call("GET", "/api/dev/mailbox", headers={"X-Dev-Mailbox-Key": KEY})
            verification = next(message["link"] for message in mailbox["messages"] if message["to"] == EMAIL)
            assert client.call("POST", "/api/auth/verify-email", {"token": verification.split("token=", 1)[1]})[0] == 200
            assert client.call("POST", "/api/auth/login", {"email": EMAIL, "password": PASSWORD})[0] == 200
            cookies = "; ".join(f"{key}={value}" for key, value in client.cookies.items())
            first = [http_search(port, row, cookies) for row in queries]
            expected = {row["id"]: (result["total"], [(hit["doc_id"], hit["score"]) for hit in result["results"]])
                        for row, (_, result) in zip(queries, first)}
            sequence = queries * 6
            serial = [http_search(port, row, cookies)[0] for row in sequence]
            start = perf_counter()
            with ThreadPoolExecutor(max_workers=4) as pool:
                concurrent = list(pool.map(lambda row: http_search(port, row, cookies), sequence))
            duration = perf_counter() - start
            for row, (_, result) in zip(sequence, concurrent):
                assert expected[row["id"]] == (result["total"], [(hit["doc_id"], hit["score"]) for hit in result["results"]])
            report.update(serial_http=latency(serial), concurrent_http=latency([ns for ns, _ in concurrent]),
                          concurrent_requests_per_second=len(sequence) / duration, memory_after_requests=memory(),
                          http_results=expected)
    finally:
        if "thread" in locals() and thread.is_alive():
            server.shutdown()
            thread.join()
        server.server_close()
    return report


def correctness(index, documents, original, queries):
    original_ids = {doc.doc_id for doc in original.documents}
    baseline = build_index(original.documents)
    original_postings = {
        (term, doc_id): (posting.tf, posting.positions)
        for term, postings in baseline.postings.items() for doc_id, posting in postings.items()
    }
    expanded_postings = {
        (term, doc_id): (posting.tf, posting.positions)
        for term, postings in index.postings.items() for doc_id, posting in postings.items() if doc_id in original_ids
    }
    assert original_postings == expanded_postings
    prepared = tuple(ScanDocument(doc, tokens, Counter(tokens)) for doc, tokens in prepare_documents(documents))
    results = {}
    indexed_samples = []
    sequential_samples = []
    for _ in range(10):
        for row in queries:
            query = parse_query(row["text"], row["mode"])
            ref = parse_refinements(row.get("refinements", []))
            started = perf_counter_ns()
            indexed = search([("corpus", index)], query, refinements=ref)
            indexed_samples.append(perf_counter_ns() - started)
            started = perf_counter_ns()
            sequential = scan_documents(prepared, query)
            if ref:
                eligibility = [{hit.doc_id for hit in scan_documents(prepared, condition)["hits"]} for condition in ref]
                sequential["hits"] = [hit for hit in sequential["hits"] if
                                      all(hit.doc_id in allowed for allowed in eligibility)]
            sequential_samples.append(perf_counter_ns() - started)
            assert_equivalent(indexed, sequential)
            if row.get("expect_empty"):
                assert not indexed["hits"], row
            assert all(hit.score == sum(hit.tf.values()) for hit in indexed["hits"])
            results[row["id"]] = {"matches": len(indexed["hits"]),
                                  "top_10": [[hit.doc_id, hit.score, hit.title] for hit in indexed["hits"][:10]]}
    return {"indexed": latency(indexed_samples), "sequential": latency(sequential_samples),
            "original_postings_unchanged": len(original_postings), "results": results}


def position_bytes(index):
    """Serialized JSON bytes used by the position arrays, including separators."""
    return sum(len(json.dumps(posting.positions, separators=(",", ":")))
               for postings in index.postings.values() for posting in postings.values())


def benchmark(corpus, original, queries):
    began = perf_counter()
    loaded = load_corpus(corpus)
    assert not loaded.skipped, loaded.counts
    n = len(loaded.documents)
    with TemporaryDirectory(prefix="virelix-corpus-measure-") as work:
        data = Path(work)
        cold, warm = [], []
        for number in range(3):
            run = data / str(number)
            cold.append(server_trial(corpus, run, n, None))
            gc.collect()
            warm.append(server_trial(corpus, run, n, queries if number == 2 else None))
            gc.collect()
        assert {sample["event"] for sample in cold} == {"rebuilt"}, cold
        assert {sample["event"] for sample in warm} == {"loaded"}, warm
        app_peak = memory()
        builds = []
        validations = []
        for _ in range(3):
            index = build_index(loaded.documents)
            builds.append(index.build_ms)
            started = perf_counter()
            assert not index.validate()
            validations.append((perf_counter() - started) * 1000)
            if len(builds) < 3:
                del index
        existing = data / "2/index/shared-index.json"
        persisted = InvertedIndex.load(existing)
        assert persisted.stats()["postings"] == index.stats()["postings"]
        del persisted
        stats = index.stats()
        doc_bytes = [doc.size_bytes for doc in loaded.documents]
        doc_words = [len(doc.text.split()) for doc in loaded.documents]
        retrieval = correctness(index, loaded.documents, load_corpus(original), queries)
        for row in queries:
            case = retrieval["results"][row["id"]]
            total, results = warm[-1]["http_results"][row["id"]]
            assert total == case["matches"] and results == [tuple(item[:2]) for item in case["top_10"]], (row, case, total, results)
        return {
            "platform": platform.platform(), "python": platform.python_version(), "corpus_bytes": sum(doc_bytes),
            "documents": stats["documents"], "tokens": stats["total_tokens"], "vocabulary": stats["vocabulary_size"],
            "posting_lists": len(index.postings), "postings": stats["postings"],
            "position_entries": sum(len(p.positions) for per in index.postings.values() for p in per.values()),
            "serialized_index_bytes": existing.stat().st_size, "position_array_bytes": position_bytes(index), "build_ms": builds, "validation_ms": validations,
            "document_bytes": {"min": min(doc_bytes), "mean": statistics.mean(doc_bytes),
                               "median": statistics.median(doc_bytes), "p95": percentile(doc_bytes, .95), "max": max(doc_bytes)},
            "document_words": {"min": min(doc_words), "mean": statistics.mean(doc_words),
                               "median": statistics.median(doc_words), "p95": percentile(doc_words, .95), "max": max(doc_words)},
            "cold": cold, "warm": warm, "app_process_peak": app_peak, "retrieval": retrieval,
            "elapsed_seconds": perf_counter() - began,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    queries = json.loads(WORKLOAD.read_bytes())
    report = benchmark(args.corpus, args.original, queries)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {report['documents']} documents in {report['elapsed_seconds']:.2f} seconds.")


if __name__ == "__main__":
    main()
