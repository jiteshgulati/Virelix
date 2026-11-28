#!/usr/bin/env python3
"""Collect a controlled benchmark trace against the real search engine, in an isolated data folder.

    python scripts/benchmark_trace.py                       # 3 repetitions of the fixed query set
    python scripts/benchmark_trace.py --repetitions 5 --out-dir analysis/output/benchmark

The sample corpus (or --corpus) is indexed from scratch in a temporary data folder, so a running
server and its data/ folder are never touched. The trace (JSON Lines, schema in
backend/telemetry/events.py) and the run's experimental conditions (Python, OS, CPU count, corpus
and vocabulary size, timing scope) are written to --out-dir.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")

from backend.app import App  # noqa: E402
from backend.config import from_env  # noqa: E402
from backend.telemetry.benchmark import MAX_REPETITIONS  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--corpus", type=Path, default=ROOT / "corpus", help="corpus folder (default: the sample corpus)")
    ap.add_argument("--repetitions", type=int, default=3, help=f"times the query set is executed (1-{MAX_REPETITIONS})")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "analysis" / "output" / "benchmark",
                    help="where benchmark_events.jsonl and benchmark_run.json are written")
    args = ap.parse_args(argv)

    work = Path(tempfile.mkdtemp(prefix="virelix-benchmark-"))
    try:
        cfg = from_env(data_dir=work / "data", corpus_dir=args.corpus.resolve(), owner_email="", quiet=True,
                       dev_mailbox=False)
        app = App(cfg)
        record = app.analytics.run_benchmark(None, args.repetitions)
        events, damaged = app.analytics.logs["benchmark"].read_events()
        args.out_dir.mkdir(parents=True, exist_ok=True)
        out_events = args.out_dir / "benchmark_events.jsonl"
        with out_events.open("w", encoding="utf-8", newline="\n") as fh:
            for e in events:
                fh.write(json.dumps(e, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
        (args.out_dir / "benchmark_run.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                                                         encoding="utf-8", newline="\n")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"{record['events']} benchmark searches ({record['queries_in_set']} queries x {record['repetitions']}) "
          f"over {record['corpus_documents']} documents, {record['vocabulary_size']} terms")
    print(f"trace: {out_events}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
