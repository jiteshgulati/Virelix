"""Controlled, in-process search benchmarks. Production requests never scan documents."""
from __future__ import annotations

import math
import platform
import random
import statistics
import time
import tracemalloc
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.search.engine import Hit, candidate_ids, parse_query, search
from backend.search.evaluation import EvaluationError, manifest, run_metadata, snapshot_for
from backend.search.index import DocumentRecord, InvertedIndex, indexable_text
from backend.search.loader import load_corpus
from backend.search.preprocess import QUERY_POLICY, tokenize
from backend.services.search import SearchService

BOUNDARY = ("Warm in-memory matching, scoring and complete relevance sort. Query parsing and first-page result construction "
            "are measured separately. HTTP and response encoding are excluded.")
NS_PER_MS = 1_000_000


@dataclass(frozen=True)
class ScanDocument:
    doc: object
    tokens: tuple
    counts: Counter


def prepare_documents(documents, remove_stopwords=False):
    for doc in documents:
        yield doc, tuple(tokenize(indexable_text(doc), remove_stopwords=remove_stopwords))


def scan_documents(prepared, query, categories=None):
    """Inspect each document's preprocessed tokens and its own term histogram."""
    hits = []
    seen = set()
    required = set(query.required_terms)
    for item in prepared:
        doc = item.doc
        tf = {term: item.counts[term] for term in query.terms if term in item.counts}
        seen.update(tf)
        if not tf or not required.issubset(tf):
            continue
        if categories and (doc.metadata.get("category") or "").casefold() not in categories:
            continue
        if any(len(phrase) > 1 and not any(
            term == phrase[0] and item.tokens[i:i + len(phrase)] == phrase for i, term in enumerate(item.tokens)
        ) for phrase in query.phrases):
            continue
        hits.append(Hit(doc.doc_id, "corpus", sum(tf.values()), tf,
                        [term for term in query.terms if term not in tf], doc.title, doc.metadata, doc.modified))
    return {"hits": sorted(hits, key=lambda hit: (-hit.score, hit.title.casefold(), hit.doc_id)),
            "terms_without_matches": [term for term in query.terms if term not in seen], "searched": len(prepared)}


def assert_equivalent(indexed, scanned):
    def compact(result):
        return ([(hit.doc_id, hit.score, hit.tf, hit.missing) for hit in result["hits"]],
                result["searched"], result["terms_without_matches"])
    if compact(indexed) != compact(scanned):
        raise EvaluationError("Indexed and sequential retrieval returned different results.")


def percentile(values, fraction):
    """Linear interpolation over sorted samples at position (n - 1) × fraction."""
    if not values or not 0 <= fraction <= 1:
        raise ValueError("Percentiles require samples and a fraction between zero and one.")
    ordered = sorted(values)
    location = (len(ordered) - 1) * fraction
    left, right = math.floor(location), math.ceil(location)
    return ordered[left] + (ordered[right] - ordered[left]) * (location - left)


def latency(values):
    if not values or any(type(value) is not int or value < 0 for value in values):
        raise ValueError("Benchmark samples must be nonnegative integer nanoseconds.")
    count, elapsed = len(values), sum(values)
    return {"samples": count, "mean_ms": statistics.mean(values) / NS_PER_MS,
            "median_ms": statistics.median(values) / NS_PER_MS, "min_ms": min(values) / NS_PER_MS,
            "max_ms": max(values) / NS_PER_MS, "stdev_ms": statistics.pstdev(values) / NS_PER_MS,
            "p95_ms": percentile(values, .95) / NS_PER_MS if count >= 30 else None,
            "p99_ms": percentile(values, .99) / NS_PER_MS if count >= 1000 else None,
            "operations_per_second": count * 1e9 / elapsed if elapsed else None}


def timed(call):
    start = time.perf_counter_ns()
    result = call()
    return result, time.perf_counter_ns() - start


def compare(index, documents, queries, *, repetitions, warmups, seed, check=lambda: None, phases=True,
            query_parser=parse_query):
    if not 1 <= repetitions <= 500 or not 0 <= warmups <= 20 or not queries:
        raise EvaluationError("Choose a bounded benchmark workload.")
    doc_by_id = {doc.doc_id: doc for doc in documents}
    if set(doc_by_id) != set(index.documents):
        raise EvaluationError("The index and shared documents differ. Rebuild the index first.")
    prepared = tuple(ScanDocument(doc, tokens, Counter(tokens)) for doc, tokens in
                     prepare_documents(documents, index.settings.get("remove_stopwords", False)))
    parsed = []
    for row in queries:
        query = query_parser(row["text"], row["mode"])
        lists = {term: index.postings.get(term, {}) for term in query.terms}
        work = {"posting_lists": len(lists), "posting_entries": sum(map(len, lists.values())),
                "candidates_before_phrase": len(candidate_ids(lists, query.required_terms))}
        parsed.append((row, query, work))
    indexes = [("corpus", index)]
    rng = random.Random(seed)
    samples = []
    for iteration in range(-warmups, repetitions):
        order = list(parsed)
        rng.shuffle(order)
        for position, (row, query, work) in enumerate(order):
            check()
            if iteration < 0:
                search(indexes, query)
                scan_documents(prepared, query)
                continue
            if (iteration + position) % 2:
                scanned, scan_ns = timed(lambda: scan_documents(prepared, query))
                indexed, index_ns = timed(lambda: search(indexes, query))
            else:
                indexed, index_ns = timed(lambda: search(indexes, query))
                scanned, scan_ns = timed(lambda: scan_documents(prepared, query))
            assert_equivalent(indexed, scanned)
            sample = {"iteration": iteration + 1, "query": row["id"], "mode": row["mode"],
                      **work, "indexed_ns": index_ns, "sequential_ns": scan_ns}
            if phases:
                _, sample["normalization_ns"] = timed(lambda: query_parser(row["text"], row["mode"]))
                # Production row construction includes snippets, opening excerpts and result metadata.
                page = indexed["hits"][:10]
                _, sample["presentation_ns"] = timed(lambda: [
                    SearchService._result_view(hit, doc_by_id[hit.doc_id], query, index=index) for hit in page])
            samples.append(sample)
    report = {key.removesuffix("_ns"): latency([row[key] for row in samples])
              for key in samples[0] if key.endswith("_ns")}
    median = report["indexed"]["median_ms"]
    report["median_speedup"] = report["sequential"]["median_ms"] / median if median else None
    return report, samples


def _build_prepared(prepared, remove_stopwords, check):
    index = InvertedIndex()
    index.settings = {"remove_stopwords": remove_stopwords}
    for doc, tokens in prepared:
        check()
        index.add_document(DocumentRecord(doc.doc_id, doc.title, doc.filename, 0, 0,
                                          {k: v for k, v in doc.metadata.items() if k != "summary"}, doc.modified), tokens)
    return index


def index_performance(documents, *, remove_stopwords=False, loading_ns=None, memory=False, check=lambda: None):
    def preprocess():
        prepared = []
        for doc, tokens in prepare_documents(documents, remove_stopwords):
            check()
            prepared.append((doc, tokens))
        return prepared

    prepared, preprocess_ns = timed(preprocess)
    built, build_ns = timed(lambda: _build_prepared(prepared, remove_stopwords, check))
    with TemporaryDirectory(prefix="virelix-index-bench-") as folder:
        check()
        path = Path(folder) / "measured-index.json"
        _, save_ns = timed(lambda: built.save(path))
        index_bytes = path.stat().st_size
        check()
        loaded, load_ns = timed(lambda: InvertedIndex.load(path))
        issues, validate_ns = timed(loaded.validate)
        if issues or loaded.documents != built.documents:
            raise EvaluationError("The serialized test index failed validation.")
    peak = None
    if memory:
        check()
        # This pass is separate, so instrumentation never contaminates build timings.
        tracemalloc.start()
        try:
            _build_prepared(prepared, remove_stopwords, check)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    total_tokens = sum(doc.length for doc in built.documents.values())
    totals_ns = preprocess_ns + build_ns + save_ns + validate_ns
    return {"documents": len(documents), "tokens": total_tokens, "vocabulary": len(built.postings),
            "postings": sum(len(values) for values in built.postings.values()), "index_bytes": index_bytes,
            "input_bytes": sum(doc.size_bytes for doc in documents), "peak_python_build_bytes": peak,
            "loading_ms": loading_ns / NS_PER_MS if loading_ns is not None else None,
            "preprocessing_ms": preprocess_ns / NS_PER_MS, "build_ms": build_ns / NS_PER_MS,
            "serialize_ms": save_ns / NS_PER_MS, "load_index_ms": load_ns / NS_PER_MS,
            "validate_ms": validate_ns / NS_PER_MS, "rebuild_phases_ms": totals_ns / NS_PER_MS,
            "documents_per_second": len(documents) * 1e9 / totals_ns if totals_ns else None,
            "tokens_per_second": total_tokens * 1e9 / totals_ns if totals_ns else None}, built


def benchmark(index, documents, dataset, revision, *, repetitions=30, warmups=5, seed=164,
              loading_ns=None, memory=False, check=lambda: None, query_parser=parse_query, query_policy=QUERY_POLICY):
    corpus = manifest(documents, index)
    snapshot_for(dataset, corpus)
    retrieval, samples = compare(index, documents, dataset["queries"], repetitions=repetitions,
                                 warmups=warmups, seed=seed, check=check, query_parser=query_parser)
    indexing, _ = index_performance(documents, loading_ns=loading_ns, memory=memory, check=check,
                                    remove_stopwords=index.settings.get("remove_stopwords", False))
    return {"schema": 1, "kind": "benchmark", **run_metadata(corpus, dataset, revision), "query_policy": query_policy,
            "index": indexing, "retrieval": retrieval, "samples": samples,
            "workload": {"queries": len(dataset["queries"]), "repetitions": repetitions, "warmups": warmups,
                         "seed": seed, "boundary": BOUNDARY, "cache": "Warm process and in-memory index"},
            "runtime": {"python": platform.python_version(), "platform": platform.system(),
                        "architecture": platform.machine()}}


SYNTHETIC_QUERIES = [
    {"id": "frequent", "text": "search", "mode": "any"},
    {"id": "rare", "text": "calyptor", "mode": "any"},
    {"id": "required", "text": "index postings", "mode": "all"},
    {"id": "phrase", "text": "inverted index", "mode": "phrase"},
    {"id": "absent", "text": "zirconunset", "mode": "all"},
]


def synthetic_corpus(folder, size, seed):
    """Fixed PRNG, variable lengths, a skewed core and long-tail vocabulary."""
    if not 1 <= size <= 10000:
        raise EvaluationError("Use between 1 and 10000 synthetic documents.")
    rng = random.Random(seed)
    frequent = "search search search documents results index text information data system".split()
    vocabulary = [f"lexeme{i}" for i in range(512)]
    for number in range(size):
        tokens = [rng.choice(frequent if rng.randrange(10) < 6 else vocabulary)
                  for _ in range(rng.randrange(80, 241))]
        if number % 8 == 0:
            tokens.extend(("inverted", "index", "postings"))
        if number % 121 == 0:
            tokens.append("calyptor")
        (folder / f"synthetic-{number + 1:05d}.txt").write_text(
            f"Title: Synthetic document {number + 1}\n---\n{' '.join(tokens)}\n", encoding="utf-8")


def scale(sizes, *, seed, repetitions, warmups, check=lambda: None):
    results = []
    for size in sizes:
        check()
        with TemporaryDirectory(prefix="virelix-synthetic-") as folder:
            path = Path(folder)
            synthetic_corpus(path, size, seed)
            loaded, load_ns = timed(lambda: load_corpus(path))
            index_stats, index = index_performance(loaded.documents, loading_ns=load_ns, check=check)
            retrieval, _ = compare(index, loaded.documents, SYNTHETIC_QUERIES, repetitions=repetitions,
                                   warmups=warmups, seed=seed, check=check, phases=False)
            results.append({"index": index_stats, "retrieval": retrieval})
    return {"seed": seed, "repetitions": repetitions, "warmups": warmups,
            "queries": SYNTHETIC_QUERIES, "boundary": BOUNDARY, "scales": results}
