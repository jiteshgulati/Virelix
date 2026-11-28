# Limitations and Week 4 handoff

## What search analytics does not claim

| Area | Current state | Not done |
|---|---|---|
| Usage data | Collected only with the Owner switch and member opt-in; none exists until both are on | Representative usage: nothing has been collected from real users |
| Benchmark | 26 fixed queries × 3 over the 31-document sample corpus, one machine (WSL2, CPython 3.14) | Large corpora, concurrent load, warm/cold separation, cross-machine comparison |
| Timing | Backend search time (`SearchService.search`) | Network, rendering or end-to-end page time |
| Zipf | Least-squares fit on log–log axes (df and cf), R² | Goodness-of-fit testing, maximum-likelihood estimation, comparison with other distributions |
| Unique queries | Normalised token sequence; matching mode ignored | Semantic de-duplication |
| Privacy | No account data; opt-in; Owner-only raw access; retention | Automatic detection of personal data typed into queries (deliberately not attempted) |
| Persistence | JSON Lines, flushed per event, not `fsync`-ed | Durable logging across machine crashes |

Other notes:

- The usage log is read in full for each new snapshot (cached until it changes). Retention keeps it
  bounded; at very large volumes the loader would need incremental aggregation.
- Without pandas and matplotlib installed, Search analytics shows an installation notice and its
  API returns `503`; everything else works.

## Week 4 plan: evaluation and delivery

1. **Search-quality evaluation.** Write `data/evaluation/judgments.json` (queries with relevant
   document IDs), compute Precision@5, Recall@5 and MRR for the current ranking, and fill
   `/admin/quality` (`frontend/assets/js/views/admin/quality.js`). The benchmark query set in
   `backend/telemetry/benchmark.py` is a starting point for the evaluation queries, but relevance
   must be judged, not inferred from result counts.
2. **Performance evaluation.** Extend `scripts/benchmark_trace.py` with larger generated corpora
   and repeated runs; report distributions per corpus size using the existing analysis pipeline
   (`analysis/performance.py`, figure 3). Separate cold and warm runs explicitly.
3. **Telemetry review.** Re-check retention and consent wording with the final deployment target;
   decide whether usage collection should stay off in the delivered build.
4. **Delivery.** Final README, screenshots, demonstration and test results.

Code entry points: `backend/telemetry/benchmark.py`, `analysis/` (reuse `records`, `performance`,
`charts`), `backend/services/analytics_reports.py` (caching pattern for an evaluation report),
`frontend/assets/js/views/admin/quality.js`.
