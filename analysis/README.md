# analysis/ — query-log analysis with pandas and matplotlib

Turns a query-event log (JSON Lines, schema in [`backend/telemetry/events.py`](../backend/telemetry/events.py))
and the shared inverted index into statistics, figures and CSV reports. The Search analytics page
calls this package through the server; the command line runs the same code.

| Module | Does |
|---|---|
| `records.py` | Loads events into a DataFrame, validates every field, counts each rejected line by reason, filters by UTC period |
| `terms.py` | Normalises queries with the engine's tokenizer; term frequency (`frequency` = occurrences, `queries` = submissions containing the term); top ten |
| `docfreq.py` | Document frequency (`df`), collection frequency (`cf`) and rank from the shared index's posting lists |
| `zipf.py` | Least-squares fit of log frequency against log rank: `f ≈ C / rank^s`, with R² |
| `performance.py` | Searches, unique queries, success and zero-result rates, latency mean/median/p95/min/max, activity per day, latency histogram |
| `charts.py` | The three matplotlib figures (Agg canvas, no pyplot) |
| `report.py` | One snapshot (`build`), period resolution, formula-safe CSV exports |
| `__main__.py` | `python -m analysis` |

```bash
python -m pip install -r requirements.txt
python scripts/benchmark_trace.py                                   # collect a benchmark trace
python -m analysis --events analysis/output/benchmark/benchmark_events.jsonl --dataset benchmark
python -m analysis --help
```

Outputs go to `analysis/output/` (git-ignored). Definitions, the privacy policy and the
interpretation of the Zipf-like fit are in [docs/search-analytics.md](../docs/search-analytics.md);
verified example output is in [docs/analytics/](../docs/analytics/).
