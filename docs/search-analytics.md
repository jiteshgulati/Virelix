# Search analytics: telemetry, privacy and analysis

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
| `normalized_terms` | Distinct terms after the engine's own preprocessing (`backend/search/preprocess.py`), in query order |
| `token_count` | Tokens in the query, repeats included |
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
