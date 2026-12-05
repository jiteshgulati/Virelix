# Search analytics: telemetry, privacy and analysis

Search Quality evaluations and paired algorithm benchmarks use separate controlled artifacts.
They do not write into the usage or benchmark-trace datasets described below. See the [evaluation
methodology and report](search-quality.md).

This document describes how Virelix records searches, what it deliberately does not record, how
response time is measured, how controlled benchmark traces are collected, and how the recorded data
is analysed.

## 1. Two datasets

| Dataset | Produced by | Contains | Enabled |
|---|---|---|---|
| **Usage** | Real searches in the app | Shared-corpus searches by members who opted in | Off until the Owner turns collection on **and** a member opts in |
| **Benchmark** | `scripts/benchmark_trace.py` or *Search analytics → Collect benchmark trace* | A fixed, non-sensitive query set run against the real engine | Always available |

The two are stored in separate files, labelled in every event (`dataset`) and never mixed in a
calculation or chart.

## 2. Query-event schema (version 1)

One JSON object per line in `data/analytics/usage_events.jsonl` or
`data/analytics/benchmark_events.jsonl`. The authoritative definition is
[`backend/telemetry/events.py`](../backend/telemetry/events.py).

```json
{"schema_version":1,"event_id":"3f0c5c2e9a1b4d7f8e6a2b1c0d9e8f7a","dataset":"usage",
 "timestamp":"2026-11-28T12:00:00.123Z","query":"python programming",
 "normalized_terms":["python","programming"],"token_count":2,"matching_mode":"any","categories":[],
 "result_count":8,"response_time_ms":2.4183,"source":"shared_corpus"}
```

| Field | Meaning |
|---|---|
| `event_id` | 32 hex characters. For usage events, the ID the browser generated for the submission |
| `timestamp` | UTC, millisecond precision, trailing `Z` |
| `query` | The submitted query, trimmed: exactly what the engine parsed |
| `normalized_terms` | Distinct effective terms in query order. New events exclude discarded question wording. |
| `token_count` | Original normalized token count before query filtering, repeats included |
| `matching_mode` | `any`, `all` or `phrase` |
| `categories` | Subject filters (shared-corpus metadata) |
| `result_count` | All matching documents, before pagination (`0` is valid and recorded) |
| `response_time_ms` | Measured backend search time, unrounded to 4 decimals (section 5) |
| `source` | Always `shared_corpus` |
| `benchmark_run`, `query_class`, `repetition` | Benchmark events only |

Not stored, ever: user ID, name, email, session, IP address, sort order, page, attachment names or
contents, which documents were opened.

## 3. What counts as a search event

An event is one **intentional, eligible search submission**.

| Action | Event? |
|---|---|
| Submitting a query (search box, home page, Enter) | Yes |
| Refining with the follow-up box | Yes (a new submission) |
| Re-running the same query by submitting it again, or with *Reopen* in history | Yes, each time |
| Opening a results link in a new tab | Yes |
| A query that matches nothing | Yes, `result_count: 0` |
| Next page, sorting, changing filters, switching tabs | No |
| Loading the extractive overview, facets, background requests | No |
| Reloading the page, back/forward to the same results | No: the same history entry keeps its submission ID, and a stored ID is never written twice |
| A retried request | No: same ID |
| An empty or invalid query | No: it still gets its validation error |

How it works: the search page creates a random 32-hex submission ID for each submission, keeps it in
the browser history entry, and sends it as `event=<id>` together with `record=1` on the first page
of results only. The server writes an event only when both are present, and the log refuses an
`event_id` it already holds. Members' personal search history (`record=1`) is a separate feature
with its own setting and is never used as an analytics source.

## 4. Privacy and collection policy

* **Consent.** Usage collection is off by default at two levels: the Owner switches it on for the
  installation (*Ownership & platform → Search analytics collection*), and each member decides in
  *Settings → Privacy → Contribute my searches to Search Analytics* (off by default). The settings page
  states what is recorded, what never is, who can see it and how long it is kept. Turning the
  member setting off stops recording immediately.
* **Private files.** A search that read the member's private index (they have attachments and *My
  attachments* was searched) is not recorded at all — not even its terms. A member with no
  attachments has no private index, so their search is shared-only and eligible.
* **No identities.** Events carry no account information; the log can't be joined back to users.
* **Free text can still be personal.** A member might type something personal into the search box.
  That is why collection needs explicit opt-in, why raw query text is readable only by the Owner, and
  why Admins see aggregates. Virelix doesn't try to "detect" sensitive text, because pattern matching
  can't guarantee privacy.
* **Access.**

  | | Member | Admin | Owner |
  |---|:-:|:-:|:-:|
  | Own opt-in setting and the collection notice | ✅ | ✅ | ✅ |
  | Aggregate statistics, charts and aggregate CSV exports | ⛔ | ✅ | ✅ |
  | Run a benchmark trace | ⛔ | ✅ | ✅ |
  | Switch collection on or off, delete a dataset | ⛔ | ⛔ | ✅ |
  | Export individual (raw) events | ⛔ | ⛔ | ✅ |
  | Another person's history, files, saved results | ⛔ | ⛔ | ⛔ |

  Every rule is enforced by the server; switching, deleting, exporting and benchmark runs are
  written to the privileged-action log.
* **Retention.** Events older than `VIRELIX_ANALYTICS_RETENTION_DAYS` (default 90, range 1–3650) are
  deleted at start-up and then at most every six hours while events are being written.
* **Deletion.** The Owner can delete the usage or benchmark dataset from *Ownership & platform*.
  Stopping the server and deleting `data/analytics/` removes everything.
* **Storage.** `data/analytics/` inside the data folder, which is git-ignored, like every other runtime
  file. Nothing in it is ever committed.

## 5. Response-time measurement

`response_time_ms` is measured with `time.perf_counter()` around `SearchService.search`: query
parsing and normalisation, posting-list retrieval, scoring, filtering, sorting, pagination and
snippet generation for the returned page. It excludes the network, the session lookup and JSON
serialisation, so it is **backend search time, not page-load time**. The stored value is the raw
measurement (4 decimals); the API's `response_time_ms` shows the same measurement rounded to
2 decimals. Unsuccessful searches (invalid queries) aren't timed or recorded. Writing an event happens
after the measurement and costs one buffered line append.

## 6. Persistence and failure handling

* JSON Lines, UTF-8, `\n` line endings on every platform; one lock serialises writes in the server
  process, and the existing data-folder lock keeps a second server away from the same files.
* Each append is flushed but not `fsync`-ed, so a machine crash can lose the last few events; a line
  cut short is reported as damaged by readers and removed by the next retention pass.
* If an event can't be written (disk full, permissions), the search still succeeds, the event is
  **not** reported as stored, and the failure is counted (`write_failures` in the policy endpoint).
* A missing file simply means no events yet.

## 7. Benchmark traces

`scripts/benchmark_trace.py` indexes the corpus in a temporary data folder (a running server and its
`data/` folder are never touched) and runs the query set in
[`backend/telemetry/benchmark.py`](../backend/telemetry/benchmark.py) through `SearchService.search`
with the search page's own arguments (shared corpus, relevance order, first page of 10), so timings have
exactly the usage-event scope. The 26 queries cover common terms, single and multi-word queries,
*all terms*, rare terms, exact phrases and three zero-result queries; each run repeats the whole set
(default 3 times), which also produces repeated identical submissions. Each class was checked against
the sample corpus (for example, `quokkaphile` matches nothing and `the` matches all 31 documents).

Each run records its conditions in `benchmark_run.json`: corpus documents, vocabulary size, total
tokens, index generation, Python version and implementation, operating system, CPU architecture and
count, the timer and its resolution, and the timing scope.

```bash
python scripts/benchmark_trace.py --repetitions 3            # → analysis/output/benchmark/ (git-ignored)
```

Admins can also collect a trace from the dashboard; it is stored as the server's benchmark dataset.

**Limits.** The sample corpus has 31 documents, so these are spot measurements of a small index on
one machine. They are not a performance benchmark of large collections. The first query of a run
includes cold-start effects (reading document text for snippets) and is reported as measured.

## 8. Telemetry endpoints

| Method & path | Role | Purpose |
|---|---|---|
| `GET /api/analytics/notice` | member | Collection state, what is and isn't recorded, retention, the caller's opt-in |
| `GET /api/admin/analytics/policy` | admin | Collection state, retention, event counts per dataset, opted-in member count, write failures |
| `POST /api/admin/analytics/benchmark` `{repetitions: 1–10}` | admin | Run the benchmark set now; returns the run record |
| `GET /api/admin/analytics/benchmark/runs` | admin | Run records, newest first |
| `POST /api/owner/analytics/collection` `{enabled}` | owner | Switch usage collection |
| `POST /api/owner/analytics/reset` `{dataset}` | owner | Delete `usage` or `benchmark` events |
| `GET /api/owner/analytics/export/raw.csv?dataset=` | owner | Individual events as CSV (no account data; formula-like cells prefixed with `'`) |

## 9. Analysis pipeline (pandas)

The [`analysis/`](../analysis/) package turns an event log and the shared index into one snapshot.
The server calls it for the dashboard; the same code runs from the command line.

1. **Load and validate** (`analysis/records.py`). Each line is parsed and checked; accepted events
   become a DataFrame with a UTC `timestamp`, `int64` `result_count` and `float64`
   `response_time_ms`. A rejected line is never dropped silently: it is counted under the first rule it
   breaks — `malformed_json`, `unsupported_schema`, `missing_field` (absent or null),
   `invalid_timestamp` (no explicit UTC offset), `invalid_query`, `invalid_mode`,
   `invalid_result_count` (not a whole number ≥ 0; booleans rejected), `invalid_latency`
   (negative, NaN or infinite) or `duplicate_event_id` (the first copy is kept). The dashboard shows
   how many were skipped and why.
2. **Filter** by the chosen period: `start ≤ timestamp < end`, in UTC.
3. **Normalise and tokenise** each query with the engine's own `tokenize()`, then explode to one row
   per token occurrence (`analysis/terms.py`).
4. **Aggregate** term frequency, top terms, volume and latency statistics, and activity per day
   (`analysis/performance.py`).
5. **Rank** the shared index's vocabulary by document frequency and fit the rank–frequency curve
   (`analysis/docfreq.py`, `analysis/zipf.py`).
6. **Render** the three figures (`analysis/charts.py`) and **export** CSV files (`analysis/report.py`).

Treatment of edge cases: repeated intentional submissions are separate events and all count;
retried submissions were already merged by ID; a word repeated inside one query counts each time in
`frequency` and once in `queries`; an empty period gives zero searches and *unavailable* (not zero)
rates and latencies, and no charts.

## 10. Query-term frequency and top terms

* `frequency` — occurrences of a normalised term across all eligible queries in the period.
  Example: `python programming`, `python search`, `search engine`, `python` → python 3, search 2,
  engine 1, programming 1.
* `queries` — submissions containing the term at least once.
* Top terms: up to ten, by `frequency` descending, ties alphabetical; never padded.
* `unique_queries` counts distinct normalised queries (token sequence joined by spaces), so
  `Hash  TABLE` and `hash table` are the same query. Matching mode isn't part of the key.

## 11. Document frequency and the Zipf-like analysis

* `df(t)` = number of distinct shared documents whose posting list contains `t`, read directly from
  the inverted index (`len(postings[t])`); repeating a word inside a document doesn't add to it.
  Example: A `python python search`, B `python database`, C `search engine` → python 2, search 2,
  database 1, engine 1 (python's collection frequency `cf` is 3).
* Ranks run 1..n by `df` descending, then term alphabetically, so tied terms get consecutive ranks.
* Only the shared index is used: members' private indexes are separate objects that the analysis
  never receives. The result describes the index **as it is now** (its generation is shown); the
  date filter doesn't apply to it, and a corpus change (upload, removal, rebuild) produces a new
  generation, which invalidates the cached analysis.

Zipf's law describes word frequency falling roughly as `f(rank) ≈ C / rank^s` with `s` close to 1,
which is a straight line on log–log axes: `log f = log C − s · log rank`. Virelix fits that line by
ordinary least squares over every term (all frequencies are ≥ 1, so all can be placed on log axes)
and reports `s`, `C` and R². It reports the fit for document frequency, as the specification asks,
and also for collection (occurrence) frequency, the quantity classical Zipf analysis uses. They
differ: df is capped at the number of documents, so with a small corpus the top of the curve is
flat (stop words appear in every document) and the tail is a staircase of ties (most terms appear
in one document). A high R² means the points lie close to a straight line on these axes. It is an
exploration of a Zipf-like pattern, not a statistical test, and it doesn't prove the corpus follows
Zipf's law.

## 12. Search performance metrics

| Metric | Definition |
|---|---|
| Searches | Eligible events in the period |
| Search success rate | Searches with ≥ 1 result ÷ searches. Not a relevance measure |
| Zero-result rate | Searches with 0 results ÷ searches |
| Mean, median, min, max | Of `response_time_ms` |
| P95 | `Series.quantile(0.95, interpolation="linear")`: the value at position 0.95 × (n − 1) of the sorted measurements, interpolated between neighbours |

All statistics use the unrounded measurements; values are rounded only for display. With no
measurements a value is shown as “—” (unavailable), never 0. The dashboard always shows the sample size.

## 13. Figures

| Figure | Content | Axes |
|---|---|---|
| 1. Top searched terms | Horizontal bars, top ten terms, value labels | x: occurrences in submitted queries; y: term (longest labels shortened to 28 characters) |
| 2. Document frequency versus term rank | Left: linear axes (step line). Right: log–log scatter, the least-squares fit `C / rank^s`, and a dashed `df(1) / rank` reference (s = 1) | x: term rank; y: document frequency |
| 3. Search latency distribution | Histogram (numpy's `auto` bin rule, at most 24 bins) with mean, median and p95 lines | x: backend search time per search (ms); y: searches |

Figures are drawn with matplotlib's object-oriented API on the Agg canvas, so they work without a
display, in CI and inside the server, and no figure outlives the request. With no observations a
figure isn't drawn (the API answers `404 no_data`) instead of showing an empty or placeholder chart.

## 14. Dashboard

*Administration → Search analytics* (Admin and Owner):

* **Dataset** (usage or benchmark trace) and **period** (last 7 days, last 30 days, all time, or a
  custom inclusive range; all in UTC). *Clear filters* restores usage / last 30 days; *Refresh*
  re-reads the server. The selection is kept in the address bar.
* Figures: searches and unique queries, success rate and zero-result count, mean and median, p95.
* Search activity per day (with no-result searches), top searched terms (figure and table),
  latency figure and statistics, matching-mode counts, and per-class statistics for benchmark runs.
* Document frequency: figure 2, the fits, and a sortable, filterable, paginated term table.
* Exports: top terms, all query terms, activity, performance summary, document frequency (CSV), and a
  PNG download for each figure. None of the aggregate exports contains an individual query.
* A *Collect benchmark trace* button and clear empty states that say why there is no data.

The Admin overview shows recorded searches, mean response and no-result rate from the same cached
snapshot, so the two pages always agree.

## 15. Analytics endpoints

All require Admin or Owner. Period parameters: `dataset=usage|benchmark`, `range=7d|30d|all|custom`,
`from`/`to` (`YYYY-MM-DD`, with `custom`). Invalid values return `400`.

| Method & path | Response |
|---|---|
| `GET /api/admin/analytics/summary` | Snapshot: `summary`, `top_terms`, `activity`, `latency_histogram`, `modes`, `records` (accepted/rejected by reason), `index`, `document_frequency` (`fit_df`, `fit_cf`, top 20), `range`, `freshness`, `policy`; `by_query_class` for benchmark data |
| `GET /api/admin/analytics/document-frequency` | `q`, `sort=rank·term·df·cf`, `order=asc·desc`, `page`, `per_page` (5–100) → `{items[{rank, term, df, cf}], total, page, pages, index}` |
| `GET /api/admin/analytics/charts/{top-terms·document-frequency·latency}` | `image/png`; `download=1` sends it as an attachment · `404 no_data` without observations |
| `GET /api/admin/analytics/export/{top_terms·query_terms·activity·performance·document_frequency}.csv` | `text/csv` attachment |

Results are cached per (dataset, period, event-file version, index generation), so the dashboard is
fast and still never stale. Without pandas and matplotlib these endpoints answer
`503 analysis_unavailable`; search and every other page keep working.

## 16. Reproducible commands

```bash
python -m pip install -r requirements.txt                    # pandas, matplotlib (Windows: py -m pip ...)
python scripts/benchmark_trace.py --repetitions 3             # trace → analysis/output/benchmark/
python -m analysis --events analysis/output/benchmark/benchmark_events.jsonl \
                   --dataset benchmark --out-dir analysis/output/report
python -m analysis --events data/analytics/usage_events.jsonl --range 30d   # usage data (read-only; safe while the server runs)
```

`python -m analysis` writes `report.json`, `top_terms.png`, `document_frequency_rank.png`,
`latency.png` and the five CSV files.

## 17. Verified results (benchmark trace, 28 November 2026)

Source: one run of `scripts/benchmark_trace.py --repetitions 3` and `python -m analysis` on that
trace. All files are in [docs/analytics/](analytics/): the trace (`benchmark_events.jsonl`), the run's
conditions (`benchmark_run.json`), `report.json`, the CSV exports and the three figures. This is
**benchmark data from a fixed query set, not usage by people**; no usage data is published.

**Conditions.** 31 shared documents, 2,073 terms, 7,285 tokens, index generation 1; CPython 3.14.4
on Linux (WSL2, x86_64, 16 logical CPUs); `time.perf_counter()` (resolution 1 ns); 26 queries × 3
repetitions = 78 searches, run consecutively on an otherwise idle machine.

| Metric | Value |
|---|---|
| Searches · unique queries | 78 · 25 (`inverted index` appears in two matching modes) |
| Returned results · no results | 69 · 9 (the three zero-result queries × 3) |
| Search success rate · zero-result rate | 88.5% · 11.5% |
| Response time: mean · median | 4.728 ms · 3.491 ms |
| P95 · min · max | 11.455 ms · 0.015 ms · 13.788 ms |

![Top searched terms](analytics/top_terms.png)

Top terms by occurrences: index 12, search 9, inverted 6, then seven terms with 3 (acid, algorithms,
binary, blockchain, caching, cap, concordance — the alphabetical tie-break picks these from the
terms with 3).

![Search latency distribution](analytics/latency.png)

| Query class | Searches | Median | P95 |
|---|---:|---:|---:|
| Zero result | 9 | 0.019 ms | 0.050 ms |
| Rare term | 12 | 0.980 ms | 1.164 ms |
| All terms | 12 | 1.885 ms | 4.131 ms |
| Exact phrase | 12 | 3.594 ms | 6.172 ms |
| Single term (`python`) | 3 | 7.314 ms | 7.619 ms |
| Multi-word, any term | 18 | 7.834 ms | 12.291 ms |
| Common term | 12 | 10.367 ms | 11.885 ms |

Observation: time grows with the number of matching documents. A query that matches nothing
finishes in about 20 µs; queries matching most of the corpus take about 10 ms, because the
returned page's snippets are built from document text. These are measurements of a 31-document
index on one machine, not a statement about large collections; formal performance evaluation is
separate work.

![Document frequency versus term rank](analytics/document_frequency_rank.png)

**Document frequency.** 2,073 terms; df ranges from 1 to 31 with only 28 distinct values. Ten
terms reach df ≥ 26 (`a`, `and`, `the` are in all 31 documents), while 1,260 terms (61%) occur in
exactly one document. The least-squares fit on log–log axes is **df ≈ 140.8 / rank^0.676,
R² = 0.936**; for occurrence counts it is **cf ≈ 461.9 / rank^0.834, R² = 0.960**.

Interpretation: on log–log axes both distributions fall roughly along a straight line through the
middle ranks, which is the Zipf-like pattern. The exponents are below 1 and the document-frequency
curve departs from the line at both ends: it is flat at the top because df can't exceed 31, and it
ends in long horizontal runs because 1,260 terms tie at df = 1 (and smaller groups tie at 2, 3, …).
Collection frequency, which isn't capped by the number of documents, fits slightly better and its
slope is closer to s = 1. With 31 short, topic-diverse
documents these are indications, not evidence that the corpus obeys Zipf's law; a larger corpus
would be needed to test it.
