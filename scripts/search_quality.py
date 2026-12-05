#!/usr/bin/env python3
"""Validate, evaluate and benchmark a frozen shared corpus without starting the application."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.search.benchmarking import benchmark, scale, timed
from backend.search.engine import parse_query
from backend.search.evaluation import EvaluationError, evaluate, load_dataset, manifest, snapshot_for, validate_artifact
from backend.search.index import build_index
from backend.search.loader import LoaderError, load_corpus
from backend.search.preprocess import QUERY_POLICY
from backend.services.quality import benchmark_csv, evaluation_csv, source_revision
from backend.storage import atomic_write_bytes, atomic_write_text


def write_json(folder, name, value):
    atomic_write_text(folder / name, json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def legacy_query(text, mode):
    """Replay the pre-filter token policy in controlled experiments only."""
    parsed = parse_query(text, "phrase")
    return replace(parsed, mode=mode, phrases=parsed.phrases if mode == "phrase" else ())


def git_head():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                       stderr=subprocess.DEVNULL, timeout=3).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def reporting(folder, evaluation, performance, scaling):
    from analysis.quality_charts import render

    def fmt(value, precision=3):
        return f"{value:.{precision}f}" if value is not None else "—"

    figures = render(evaluation, performance, scaling)
    for name, content in figures.items():
        atomic_write_bytes(folder / name, content)
    lines = ["# Search Quality evaluation", ""]
    if evaluation:
        summary = evaluation["summary"]
        lines += ["## Relevance", "",
                  f"{evaluation['corpus']['document_count']} documents, {summary['queries']} queries, "
                  f"{evaluation['coverage']['judged']} of {evaluation['coverage']['expected']} pairs judged. "
                  f"Judgment status is **{evaluation['review']}**.", "",
                  f"Precision@5 **{fmt(summary['precision_at_5'])}**, Recall@5 **{fmt(summary['recall_at_5'])}**, "
                  f"MRR **{fmt(summary['reciprocal_rank'])}**.", "",
                  f"{summary['no_relevant']} queries had no known relevant documents. Of those, "
                  f"{summary['no_relevant_with_results']} returned matches. Recall and MRR omit these queries.", "",
                  "| Query | Mode | Relevant | Returned | P@5 | R@5 | RR |", "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
        for q in evaluation["queries"]:
            query = q["text"].replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {query} | {q['mode']} | {q['relevant']} | {q['returned']} | "
                         f"{fmt(q['precision_at_5'])} | {fmt(q['recall_at_5'])} | {fmt(q['reciprocal_rank'])} |")
        lines += ["", f"Corpus fingerprint: `{evaluation['corpus']['fingerprint']}`",
                  f"Dataset fingerprint: `{evaluation['dataset_fingerprint']}`",
                  f"Source fingerprint: `{evaluation['source_revision']}`",
                  f"Base Git revision: `{evaluation.get('git_head') or 'unavailable'}`", ""]
    if performance:
        rr = performance["retrieval"]
        ix = performance["index"]
        lines += ["## Performance", "",
                  f"Warm indexed median **{rr['indexed']['median_ms']:.4f} ms**, sequential median "
                  f"**{rr['sequential']['median_ms']:.4f} ms**, observed median ratio **{fmt(rr['median_speedup'], 2)}×**.",
                  f"The workload produced {rr['indexed']['samples']:,} paired samples. {performance['workload']['boundary']}", "",
                  f"Index construction from preprocessed text took {ix['build_ms']:.2f} ms. "
                  f"The serialized index occupied {ix['index_bytes']:,} bytes. "
                  f"Python index-build allocation peaked at {ix['peak_python_build_bytes']:,} bytes in a separate instrumentation pass." 
                  if ix["peak_python_build_bytes"] is not None else
                  f"Index construction from preprocessed text took {ix['build_ms']:.2f} ms. "
                  f"The serialized index occupied {ix['index_bytes']:,} bytes.", "",
                  "These times are specific to this machine and workload. Retrieval-only samples exclude HTTP, cold disk and Groq.", ""]
    if scaling:
        lines += ["## Synthetic scaling", "",
                  "| Documents | Indexed median (ms) | Sequential median (ms) | Build (ms) | Bytes |",
                  "| ---: | ---: | ---: | ---: | ---: |"]
        for row in scaling["scales"]:
            ix, rr = row["index"], row["retrieval"]
            lines.append(f"| {ix['documents']:,} | {rr['indexed']['median_ms']:.4f} | "
                         f"{rr['sequential']['median_ms']:.4f} | {ix['build_ms']:.2f} | {ix['index_bytes']:,} |")
        lines += ["", f"Seed {scaling['seed']}. Each size is an isolated synthetic corpus with its own index.", ""]
    if figures:
        lines += ["## Figures", "", *[f"![{name.removesuffix('.png').replace('-', ' ')}]({name})" for name in figures], ""]
    atomic_write_text(folder / "evaluation_report.md", "\n".join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("validate", "evaluate", "benchmark", "scale", "charts", "all"))
    parser.add_argument("--corpus", type=Path, default=ROOT / "corpus")
    parser.add_argument("--dataset", type=Path, default=ROOT / "evaluation")
    parser.add_argument("--legacy-query-terms", action="store_true",
                        help="Replay the old unfiltered query terms for evaluation and benchmarking.")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "analysis" / "output" / "search-quality")
    parser.add_argument("--repetitions", type=int, default=30)
    parser.add_argument("--warmups", type=int, default=5)
    parser.add_argument("--seed", type=int, default=164)
    parser.add_argument("--scales", type=int, nargs="+", default=[100, 500, 1000, 5000])
    parser.add_argument("--scale-repetitions", type=int, default=12)
    args = parser.parse_args()
    query_parser = legacy_query if args.legacy_query_terms else parse_query
    query_policy = "unfiltered-query-terms" if args.legacy_query_terms else QUERY_POLICY
    if not 1 <= args.repetitions <= 500 or not 0 <= args.warmups <= 20 or not 1 <= args.scale_repetitions <= 500:
        parser.error("Use 1–500 repetitions and 0–20 warmups.")
    if len(args.scales) > 8 or any(not 1 <= size <= 10000 for size in args.scales):
        parser.error("Provide up to eight synthetic sizes between 1 and 10000.")
    out = args.out_dir
    ev = perf = scaling = None
    try:
        if args.action in {"validate", "evaluate", "benchmark", "all"}:
            dataset = load_dataset(args.dataset)
            loaded, loading_ns = timed(lambda: load_corpus(args.corpus))
            index = build_index(loaded.documents)
            corpus = manifest(loaded.documents, index)
            snapshot_for(dataset, corpus)
            print(f"Validated {len(dataset['queries'])} queries over {corpus['document_count']} documents.")
            if args.action == "validate":
                return 0
            write_json(out, "corpus_manifest.json", corpus)
            revision = source_revision()
            head = git_head()
            if args.action in {"evaluate", "all"}:
                ev = evaluate(index, loaded.documents, dataset, revision, query_parser=query_parser, query_policy=query_policy)
                ev["git_head"] = head
                write_json(out, "evaluation_summary.json", {k: v for k, v in ev.items() if k != "queries"})
                write_json(out, "ranked_results.json", ev)
                atomic_write_text(out / "per_query_metrics.csv", evaluation_csv(ev))
                print("Relevance metrics measured.")
            if args.action in {"benchmark", "all"}:
                perf = benchmark(index, loaded.documents, dataset, revision, repetitions=args.repetitions,
                                 warmups=args.warmups, seed=args.seed, loading_ns=loading_ns, memory=True,
                                 query_parser=query_parser, query_policy=query_policy)
                perf["git_head"] = head
                write_json(out, "benchmark_summary.json", perf)
                atomic_write_text(out / "benchmark_samples.csv", benchmark_csv(perf))
                atomic_write_text(out / "index_benchmarks.csv",
                                  ",".join(perf["index"]) + "\n" + ",".join(str(v) if v is not None else "" for v in perf["index"].values()) + "\n")
                print(f"Measured {len(perf['samples'])} equivalent retrieval pairs.")
        if args.action in {"scale", "all"}:
            scaling = scale(args.scales, seed=args.seed, repetitions=args.scale_repetitions, warmups=args.warmups)
            write_json(out, "scalability.json", scaling)
            print(f"Measured {len(args.scales)} synthetic collection sizes.")
        if args.action in {"charts", "all"}:
            def read(name):
                path = out / name
                return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
            ev, perf, scaling = ev or read("ranked_results.json"), perf or read("benchmark_summary.json"), scaling or read("scalability.json")
            if not any((ev, perf, scaling)):
                raise EvaluationError("Generate evaluation or benchmark data before creating charts.")
            if ev:
                validate_artifact(ev, "evaluation")
            if perf:
                validate_artifact(perf, "benchmark")
            reporting(out, ev, perf, scaling)
    except (EvaluationError, LoaderError, OSError, ValueError, ImportError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Artifacts: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
