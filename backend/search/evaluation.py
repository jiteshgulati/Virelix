"""Frozen shared-corpus relevance datasets and deterministic production-engine evaluation."""
from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

from backend.search.engine import QueryError, parse_query, search
from backend.search.preprocess import QUERY_POLICY

METRIC_KEYS = ("precision_at_5", "recall_at_5", "reciprocal_rank")


class EvaluationError(ValueError):
    """Data or configuration mismatch safe to describe to an administrator."""


def fingerprint(obj):
    encoded = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def document_identity(doc):
    return {"id": doc.doc_id, "title": doc.title, "category": doc.metadata.get("category") or "",
            "digest": fingerprint({"title": doc.title, "text": doc.text, "metadata": doc.metadata})}


def identities(documents):
    return sorted((document_identity(doc) for doc in documents), key=lambda row: row["id"])


def ranking_settings(index):
    return {"ranking": "term frequency", "ties": "case-folded title, document ID",
            "preprocessing": "NFKC, casefold, internal apostrophe removal, punctuation and whitespace normalization",
            "remove_stopwords": bool(index.settings.get("remove_stopwords", False))}


def manifest(documents, index):
    rows = identities(documents)
    if {row["id"] for row in rows} != set(index.documents):
        raise EvaluationError("The index and shared documents differ. Rebuild the index first.")
    return {"fingerprint": fingerprint(rows), "document_count": len(rows),
            "tokens": sum(record.length for record in index.documents.values()),
            "vocabulary": len(index.postings), "settings": ranking_settings(index),
            "documents": [{**row, "tokens": index.documents[row["id"]].length} for row in rows]}


def _json(path):
    try:
        def no_duplicates(pairs):
            obj = dict(pairs)
            if len(obj) != len(pairs):
                raise EvaluationError("An evaluation file contains duplicate keys.")
            return obj
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as err:
        raise EvaluationError("An evaluation data file is unreadable.") from err


def load_dataset(folder: Path):
    query_data = _json(folder / "queries.json")
    qrels = _json(folder / "qrels.json")
    scopes = _json(folder / "corpus_manifest.json")
    if not all(isinstance(item, dict) for item in (query_data, qrels, scopes)):
        raise EvaluationError("Invalid evaluation dataset structure.")
    version, threshold = query_data.get("version"), qrels.get("threshold")
    queries, columns, grades, rationale = query_data.get("queries"), qrels.get("documents"), qrels.get("grades"), qrels.get("rationale")
    snapshots = scopes.get("snapshots")
    if (not isinstance(version, str) or not version or type(threshold) is not int or threshold not in {1, 2}
            or qrels.get("review") not in ("provisional", "reviewed") or not isinstance(queries, list) or not 1 <= len(queries) <= 200
            or not isinstance(columns, list) or not 1 <= len(columns) <= 1000 or not isinstance(grades, dict)
            or not isinstance(rationale, dict) or not isinstance(snapshots, list) or not snapshots):
        raise EvaluationError("Invalid evaluation dataset structure.")
    if any(not isinstance(doc, str) or not re.fullmatch(r"doc-[a-z0-9-]{1,64}", doc) for doc in columns) or len(set(columns)) != len(columns):
        raise EvaluationError("Invalid or duplicate judgment document identifiers.")
    ids = set()
    for q in queries:
        fields = ("id", "text", "mode", "type", "intent")
        if not isinstance(q, dict) or any(not isinstance(q.get(k), str) or not q[k].strip() or len(q[k]) > 300 for k in fields):
            raise EvaluationError("An evaluation query is invalid.")
        if q["id"] in ids:
            raise EvaluationError("An evaluation query identifier is duplicated.")
        ids.add(q["id"])
        try:
            parsed = parse_query(q["text"], q["mode"])
        except QueryError:
            raise EvaluationError("An evaluation query cannot be searched.") from None
        if parsed.mode != q["mode"]:
            raise EvaluationError("Evaluation matching modes must use their canonical names.")
        row = grades.get(q["id"])
        if not isinstance(row, list) or len(row) != len(columns) or any(type(n) is not int or n not in (0, 1, 2) for n in row):
            raise EvaluationError("Relevance judgments are incomplete or invalid.")
        if not isinstance(rationale.get(q["id"]), str) or not rationale[q["id"]].strip():
            raise EvaluationError("Each evaluation query needs a judgment rationale.")
    if ids != set(grades) or ids != set(rationale):
        raise EvaluationError("Judgments reference a query outside the dataset.")
    covered = set()
    seen = set()
    for snapshot in snapshots:
        if (not isinstance(snapshot, dict) or not isinstance(snapshot.get("fingerprint"), str)
                or not isinstance(snapshot.get("documents"), list) or not snapshot["documents"]
                or not all(isinstance(doc, str) for doc in snapshot["documents"])
                or not isinstance(snapshot.get("settings"), dict)):
            raise EvaluationError("A corpus snapshot is invalid.")
        fingerprints = snapshot["fingerprint"]
        members = set(snapshot["documents"])
        if (not re.fullmatch(r"[0-9a-f]{64}", fingerprints) or fingerprints in seen
                or len(members) != len(snapshot["documents"]) or not members <= set(columns)):
            raise EvaluationError("A corpus snapshot references unknown or duplicate documents.")
        seen.add(fingerprints)
        covered |= members
    if covered != set(columns):
        raise EvaluationError("A judgment document is outside all frozen snapshots.")
    return {"version": version, "threshold": threshold, "review": qrels["review"], "queries": queries,
            "columns": columns, "grades": grades, "rationale": rationale, "snapshots": snapshots,
            "fingerprint": fingerprint([query_data, qrels, scopes])}


def snapshot_for(dataset, current):
    expected = set(d["id"] for d in current["documents"])
    for snapshot in dataset["snapshots"]:
        if snapshot["fingerprint"] == current["fingerprint"] and set(snapshot["documents"]) == expected:
            if snapshot["settings"] == current["settings"]:
                return snapshot
    raise EvaluationError("The shared corpus or ranking settings differ from the evaluation dataset.")


def metrics(ranked_ids, grades, threshold, *, complete=True):
    """P@5 includes no-relevance queries. Recall and MRR exclude them."""
    if (type(threshold) is not int or threshold not in (1, 2) or not complete or not grades
            or any(type(grade) is not int or grade not in (0, 1, 2) for grade in grades.values())):
        raise EvaluationError("Complete relevance judgments and a valid threshold are required.")
    if len(set(ranked_ids)) != len(ranked_ids) or any(doc not in grades for doc in ranked_ids):
        raise EvaluationError("A ranked list contains a duplicate or unjudged document.")
    expected = sum(grade >= threshold for grade in grades.values())
    top_hits = sum(grades[doc] >= threshold for doc in ranked_ids[:5])
    first = next((i for i, doc in enumerate(ranked_ids, 1) if grades[doc] >= threshold), None)
    return {"relevant": expected, "top_five_relevant": top_hits, "first_relevant_rank": first,
            "precision_at_5": top_hits / 5, "recall_at_5": top_hits / expected if expected else None,
            "reciprocal_rank": (1 / first if first else 0.0) if expected else None}


def aggregate(rows):
    result = {"queries": len(rows), "no_relevant": sum(row["relevant"] == 0 for row in rows),
              "no_relevant_with_results": sum(row["relevant"] == 0 and row["returned"] > 0 for row in rows)}
    for metric in METRIC_KEYS:
        values = [row[metric] for row in rows if row[metric] is not None]
        result[metric] = mean(values) if values else None
        result[f"{metric}_queries"] = len(values)
    return result


def run_metadata(corpus, dataset, revision):
    return {"id": uuid.uuid4().hex, "executed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source_revision": revision, "dataset_version": dataset["version"], "dataset_fingerprint": dataset["fingerprint"],
            "corpus": {key: value for key, value in corpus.items() if key != "documents"}}


def evaluate(index, documents, dataset, revision, check=lambda: None, *,
             query_parser=parse_query, query_policy=QUERY_POLICY):
    corpus = manifest(documents, index)
    snapshot_for(dataset, corpus)
    ids = set(index.documents)
    rows = []
    for q in dataset["queries"]:
        check()
        judgments = {doc: grade for doc, grade in zip(dataset["columns"], dataset["grades"][q["id"]]) if doc in ids}
        hits = search([("corpus", index)], query_parser(q["text"], q["mode"]))["hits"]
        scores = metrics([hit.doc_id for hit in hits], judgments, dataset["threshold"])
        rows.append({**q, "rationale": dataset["rationale"][q["id"]], "returned": len(hits), **scores,
                     "ranked": [{"id": hit.doc_id, "title": hit.title, "score": hit.score, "grade": judgments[hit.doc_id]}
                                for hit in hits],
                     "judgments": [{"id": doc, "title": index.documents[doc].title, "grade": grade}
                                   for doc, grade in sorted(judgments.items()) if grade > 0]})
    groups = {}
    for field in ("mode", "type"):
        buckets = defaultdict(list)
        for row in rows:
            buckets[row[field]].append(row)
        groups[field] = {key: aggregate(items) for key, items in sorted(buckets.items())}
    return {"schema": 1, "kind": "evaluation", **run_metadata(corpus, dataset, revision),
            "review": dataset["review"], "threshold": dataset["threshold"], "excluded": 0, "query_policy": query_policy,
            "coverage": {"judged": len(ids) * len(rows), "expected": len(ids) * len(rows)},
            "summary": aggregate(rows), "groups": groups, "queries": rows}


def validate_artifact(report, kind):
    """Check the history envelope and the data shape used in downloads and the UI."""
    def count(value):
        return type(value) is int and value >= 0

    def number(value):
        return type(value) in (int, float) and 0 <= value < math.inf

    def strings(obj, keys):
        return isinstance(obj, dict) and all(isinstance(obj.get(key), str) and obj[key] for key in keys)

    corpus = report.get("corpus") if isinstance(report, dict) else None
    if (not strings(report, ("id", "executed_at", "dataset_version", "dataset_fingerprint", "source_revision"))
            or report.get("schema") != 1 or report.get("kind") != kind
            or not strings(corpus, ("fingerprint",)) or not isinstance(corpus.get("settings"), dict)
            or not all(count(corpus.get(key)) for key in ("document_count", "tokens", "vocabulary"))):
        raise EvaluationError("The saved report could not be read.")
    if kind == "evaluation":
        rows = report.get("queries")
        threshold = report.get("threshold")
        if (not isinstance(rows, list) or not 1 <= len(rows) <= 200 or report.get("review") not in ("provisional", "reviewed")
                or type(threshold) is not int or threshold not in (1, 2)
                or not count(report.get("excluded"))):
            raise EvaluationError("The saved evaluation results are incomplete.")
        seen = set()
        for row in rows:
            if (not strings(row, ("id", "text", "mode", "type", "intent", "rationale")) or row["id"] in seen
                    or row["mode"] not in ("any", "all", "phrase") or not count(row.get("returned"))
                    or not isinstance(row.get("ranked"), list) or row["returned"] != len(row["ranked"])
                    or not isinstance(row.get("judgments"), list)):
                raise EvaluationError("The saved evaluation contains an invalid query result.")
            seen.add(row["id"])
            for hit in row["ranked"] + row["judgments"]:
                if (not strings(hit, ("id", "title")) or type(hit.get("grade")) is not int or hit["grade"] not in (0, 1, 2)
                        or ("score" in hit and (not count(hit["score"]) or not hit["score"]))):
                    raise EvaluationError("The saved evaluation contains an invalid document result.")
            judged = {hit["id"]: hit["grade"] for hit in row["judgments"]}
            ranked = {hit["id"]: hit["grade"] for hit in row["ranked"]}
            if (len(judged) != len(row["judgments"]) or len(ranked) != row["returned"]
                    or len(judged.keys() | ranked.keys()) > corpus["document_count"]
                    or any("score" not in hit for hit in row["ranked"])
                    or any(grade != judged.get(doc, 0) for doc, grade in ranked.items())):
                raise EvaluationError("The saved ranking and judgments are inconsistent.")
            # Unlisted grades are zero. Add a zero-valued sentinel for queries with no judgments or hits.
            expected_metrics = metrics(list(ranked), {"": 0, **ranked, **judged}, threshold)
            if any(row.get(key, object()) != value for key, value in expected_metrics.items()):
                raise EvaluationError("The saved evaluation metrics are inconsistent.")
        try:
            pairs = len(rows) * corpus["document_count"]
            if report.get("summary") != aggregate(rows) or report.get("coverage") != {"judged": pairs, "expected": pairs}:
                raise EvaluationError("The saved evaluation summary is inconsistent.")
        except (TypeError, ValueError, OverflowError):
            raise EvaluationError("The saved evaluation summary is inconsistent.") from None
    elif kind == "benchmark":
        workload, retrieval, indexing, samples = (report.get(key) for key in ("workload", "retrieval", "index", "samples"))
        phases = ("indexed", "sequential", "normalization", "presentation")
        if (not strings(workload, ("boundary", "cache")) or not isinstance(retrieval, dict) or not isinstance(indexing, dict)
                or not all(count(workload.get(key)) for key in ("queries", "repetitions", "warmups"))
                or not isinstance(samples, list) or not 1 <= len(samples) <= 100_000
                or len(samples) != workload["queries"] * workload["repetitions"]
                or indexing.get("documents") != corpus["document_count"]
                or not all(count(indexing.get(key)) for key in ("index_bytes", "documents", "tokens", "vocabulary"))
                or not all(number(indexing.get(key)) for key in ("build_ms", "load_index_ms"))):
            raise EvaluationError("The saved benchmark results are incomplete.")
        for phase in phases:
            latency = retrieval.get(phase)
            if (not isinstance(latency, dict) or latency.get("samples") != len(samples)
                    or not all(number(latency.get(key)) for key in ("median_ms", "mean_ms", "min_ms", "max_ms", "stdev_ms"))
                    or any(latency.get(key) is not None and not number(latency[key]) for key in ("p95_ms", "p99_ms"))):
                raise EvaluationError("The saved benchmark timings are inconsistent.")
        if any(not strings(row, ("query", "mode")) or not count(row.get("iteration"))
               or any(not count(row.get(phase + "_ns")) for phase in phases) for row in samples):
            raise EvaluationError("The saved benchmark contains an invalid timing sample.")
    return report
