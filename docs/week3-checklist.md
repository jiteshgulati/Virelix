# Week 3 acceptance checklist: query logging and data analysis

PRD scope: record queries, timestamps, result counts and response times in a structured log;
collect benchmark traces; analyse the log with pandas (normalisation, term frequency, top ten,
document frequency, rank); explore Zipf's law on a rank–frequency plot; produce two to three
matplotlib charts; fix core search issues found while integrating.

Status values: **Done** (implemented and verified by the named tests), **Done (docs)** (documented),
**Not in scope** (deliberately left for later).

## PRD deliverables

| # | Requirement | Status | Where | Verified by |
|---|---|---|---|---|
| 1 | Record actual search queries | Done | `App.h_search` → `AnalyticsService.record_search`; `backend/telemetry/` | `test_query_logging` (event creation), `telemetry.spec.js` |
| 2 | Record timestamps | Done | UTC, millisecond, `Z` suffix | `test_eligible_submission_is_recorded_with_measured_fields` |
| 3 | Record result counts | Done | `result_count` = total before pagination; zero-result searches recorded | `test_zero_result_search_is_recorded` |
| 4 | Record actual response times | Done | `perf_counter` around `SearchService.search`, unrounded | `test_eligible_submission_is_recorded_with_measured_fields` |
| 5 | Structured log (CSV or JSON) | Done | JSON Lines, schema v1 (`backend/telemetry/events.py`); CSV exports | `EventLogUnitTests`, `test_raw_export_is_owner_only_and_neutralises_formulas` |
| 6 | Collect genuine benchmark traces | Done | `scripts/benchmark_trace.py`, dashboard button; `docs/analytics/benchmark_*.json*` | `BenchmarkTests`, CI step "Benchmark trace collection" |
| 7 | Load and process records with pandas | Done | `analysis/records.py` with per-reason rejection counts | `RecordTests` |
| 8 | Normalise and tokenise queries | Done | engine's `tokenize()` reused | `test_normalisation_uses_the_engine_tokenizer` |
| 9 | Search-term frequencies, top ten | Done | `analysis/terms.py` | `TermFrequencyTests` (spec example, ties, cap, no padding) |
| 10 | Document frequency, ranked dataset (term, df, rank) | Done | `analysis/docfreq.py` from shared posting lists | `DocumentFrequencyTests` (spec example, index updates, sample corpus) |
| 11 | Rank–frequency visualisation; Zipf exploration | Done | Figure 2 (linear and log–log, least-squares fit, 1/rank reference); `analysis/zipf.py` | `ZipfTests`; interpretation in `search-analytics.md` §11, §17 |
| 12 | Two to three matplotlib charts | Done | Three figures: top terms, df vs rank, latency | `test_charts_render_pngs_and_release_figures`, `test_charts_and_exports` |
| 13 | Fix core search issues found during integration | Done | No defect found in retrieval, ranking or snippets. Integration fixes: `updateQuery` no longer erases history state on replace; NaN latency classified correctly | Full regression suites (below) |

## Product integration

| Requirement | Status | Verified by |
|---|---|---|
| Search analytics dashboard with real metrics (volume, unique queries, mean/median/p95, success rate, zero results, activity, top terms, df table and figure, log–log view, latency distribution, freshness) | Done | `analytics.spec.js`, `test_analytics_api` |
| Controls: 7 days, 30 days, all time, custom range, refresh, clear, CSV export, chart download, df sorting, filtering and paging | Done | `analytics.spec.js` |
| Admin overview shows the same figures as the dashboard | Done | `test_admin_overview_reports_the_same_numbers` |
| Admin and Owner access; Member refused (UI and API) | Done | `test_role_checks_on_every_analytics_operation`, `test_members_cannot_reach_any_analytics_resource`, `analytics.spec.js` |
| Private searches and attachment vocabulary excluded | Done | `test_searches_that_read_private_files_are_never_recorded`, `test_private_attachment_terms_never_reach_analytics` |
| Consent: Owner switch and member opt-in, both off by default; notice shown | Done | `test_nothing_is_recorded_without_both_owner_switch_and_member_opt_in`, `telemetry.spec.js` |
| Paging, sorting, filters, overview, reloads and retries never create events | Done | `test_paging_sorting_filtering_and_overview_create_no_events`, `test_retry_with_the_same_submission_id_is_stored_once`, `telemetry.spec.js` |
| Raw queries Owner-only; aggregate exports contain no queries; CSV formula injection neutralised | Done | `test_raw_export_is_owner_only_and_neutralises_formulas`, `test_report_and_exports` |
| Retention, deletion, write-failure handling, concurrent writes | Done | `test_prune_removes_expired_and_damaged_lines`, `test_reset_deletes_a_dataset`, `test_a_write_failure_never_breaks_the_search`, `test_concurrent_submissions_are_all_stored_intact` |
| Light, dark and OLED themes; phone layout; keyboard; axe | Done | `analytics.spec.js`, `responsive-a11y.spec.js` (analytics and privacy pages added) |
| No academic wording in the product | Done | `professional.spec.js`, `TerminologyTests` |
| Existing search, workspace and governance behaviour unchanged | Done | 160 earlier backend tests and 58 earlier browser tests still pass |

## Not in scope this week

Search-quality evaluation (P@5, R@5, MRR), formal performance evaluation and large-corpus
benchmarks, ranking changes (TF-IDF, BM25), semantic or hybrid search, generative answers. See
[week4-handoff.md](week4-handoff.md).
