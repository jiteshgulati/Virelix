"""Command line: analyse a query-event log against the shared index and write charts and CSV reports.

    python -m analysis --events analysis/output/benchmark/benchmark_events.jsonl --dataset benchmark
    python -m analysis --events data/analytics/usage_events.jsonl --range 30d --out-dir analysis/output/usage

The index is built from --corpus (default: the sample corpus), or loaded from --index (a saved
``shared-index.json``). Outputs: report.json, the three PNG figures, and the aggregate CSV files.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis import charts, docfreq, report as rep  # noqa: E402
from analysis.records import filter_range, load_events  # noqa: E402
from backend.search import index as ix, loader  # noqa: E402


def load_index(args):
    if args.index:
        return ix.InvertedIndex.load(args.index)
    loaded = loader.load_corpus(args.corpus)
    return ix.build_index(loaded.documents)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m analysis", description=__doc__.split("\n\n")[0])
    ap.add_argument("--events", type=Path, required=True, help="JSON Lines query-event log")
    ap.add_argument("--dataset", choices=("usage", "benchmark"), default="usage")
    ap.add_argument("--corpus", type=Path, default=ROOT / "corpus")
    ap.add_argument("--index", type=Path, help="saved shared index (instead of building from --corpus)")
    ap.add_argument("--range", dest="range_key", choices=rep.RANGES, default="all")
    ap.add_argument("--from", dest="start", help="YYYY-MM-DD (with --range custom)")
    ap.add_argument("--to", dest="end", help="YYYY-MM-DD (with --range custom)")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "analysis" / "output" / "report")
    args = ap.parse_args(argv)

    try:
        window = rep.resolve_range(args.range_key, args.start, args.end)
    except rep.RangeError as exc:
        ap.error(str(exc))
    index = load_index(args)
    loaded = load_events(args.events)
    ranked = docfreq.document_frequency(index)
    report = rep.build(loaded, index, dataset=args.dataset, window=window, ranked=ranked)
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for name in rep.EXPORTS:
        (out / f"{name}.csv").write_text(rep.export_csv(name, loaded, index, window=window, ranked=ranked),
                                         encoding="utf-8", newline="")
    frame = filter_range(loaded.frame, window["start"], window["end"])
    label = f"{'Benchmark trace' if args.dataset == 'benchmark' else 'Usage'} · {window['label']} (UTC) · {len(frame)} searches"
    figures = {
        "top_terms.png": charts.top_terms_chart(rep.terms.top_terms(frame), subtitle=label),
        "document_frequency_rank.png": charts.rank_frequency_chart(
            ranked, report["document_frequency"]["fit_df"],
            subtitle=f"Shared index · {report['index']['documents']} documents · {report['index']['vocabulary']:,} terms"),
        "latency.png": charts.latency_chart(frame, report["summary"], report["latency_histogram"], subtitle=label),
    }
    for name, png in figures.items():
        if png is None:
            print(f"skipped {name}: no observations in this range")
        else:
            (out / name).write_bytes(png)
    s = report["summary"]
    print(f"{loaded.accepted} events loaded ({loaded.rejected_total} rejected), {s['searches']} in range")
    if s["searches"]:
        lat = s["latency_ms"]
        print(f"latency ms: mean {lat['mean']:.3f} · median {lat['median']:.3f} · p95 {lat['p95']:.3f}")
        print("top terms: " + ", ".join(f"{t['term']} ({t['frequency']})" for t in report["top_terms"]))
    fit = report["document_frequency"]["fit_df"]
    if fit:
        print(f"document frequency: {fit['terms']:,} terms, log-log fit s = {fit['s']:.3f}, R² = {fit['r_squared']:.3f}")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
