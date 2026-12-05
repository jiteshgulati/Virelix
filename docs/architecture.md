# Virelix requirements and architecture

Project PST_AD_164 · Search Engine Backend (Mini Elasticsearch) · Team G393. How each academic requirement maps to code,
tests and documentation is in [§13](#13-academic-requirements-and-evidence).

## 1. Problem statement

People who work with a body of documents, such as course notes, technical articles or reports, need to
find which documents discuss a topic, see *where* and *why* a document matched, and keep what they
find. General web search can't see a private corpus, and opaque relevance scores make it hard to trust
or debug results. The academic goal is to build, from first principles, the core of a search engine:
document loading, text preprocessing, an inverted index, term-frequency retrieval and ranking, and
later query analysis and evaluation. Virelix wraps that engine in a usable product with accounts,
roles and personal workspaces.

## 2. Objectives

| # | Objective | Status |
|---|---|---|
| O1 | Load a TXT corpus robustly, with stable IDs and metadata | Done |
| O2 | Preprocess text consistently for documents and queries | Done |
| O3 | Build, validate and inspect the inverted index | Done |
| O4 | Provide a usable search interface that is honest about what it does | Done |
| O5 | Query processing, posting-list retrieval, term-frequency ranking and snippets | Done |
| O6 | Query logging; pandas analysis; Zipf-like and top-term charts | Done |
| O7 | Precision@5, Recall@5 and MRR; edge cases; performance benchmarking | Done |

## 3. Target users

- **Members (students, researchers):** search the shared corpus, read documents, save and organise them, explore private notes.
- **Admins (course staff, maintainers):** curate the shared corpus, (re)build the document index, moderate member accounts.
- **Owner (project lead):** one designated account that governs who holds Admin access.
- **Evaluators:** review code, tests and documentation against the PRD.

## 4. Functional requirements

| ID | Requirement | Status |
|---|---|---|
| FR1 | Discover `.txt` documents in a configured folder; report counts, sizes and skipped files with reasons | Done |
| FR2 | Assign stable document IDs (`doc-` + SHA-1 of case-folded filename) | Done |
| FR3 | Extract titles and metadata from an optional `Key: value` header; fall back to first line, then filename | Done |
| FR4 | Handle empty, unsupported, binary, oversized, non-UTF-8, unreadable files and missing folders | Done |
| FR5 | Preprocess: NFKC, case folding, apostrophe joining, punctuation to space, whitespace collapse, tokenise | Done |
| FR6 | Inverted index: terms → postings (doc ID, TF, positions); document records; vocabulary stats; validated, versioned JSON persistence; automatic lifecycle | Done |
| FR7 | Search UI: query, clear, categories, floating filters, sort, pagination, result actions, follow-up refine | Done |
| FR8 | Extractive overview with genuine references; save answer | Done |
| FR9 | Accounts: register, verify email, sign in or out, remember me, reset password, change password, sessions | Done |
| FR10 | Roles: Member/Admin/Owner enforced in the backend; Owner from `OWNER_EMAIL`; Admin by invitation | Done |
| FR11 | Workspace: history, saved results, collections, private attachments, preferences, in-app notifications | Done |
| FR12 | Admin: overview, global documents, index management, users, analytics, search quality, system | Done |
| FR13 | Ranked retrieval with TF (posting-list retrieval; any, all, exact phrase); private per-user index; snippets | Done |
| FR14 | Consented query logging, benchmark traces and pandas/matplotlib analysis | Done ([search-analytics.md](search-analytics.md)) |
| FR15 | Retrieval evaluation (Precision@5, Recall@5, MRR) and benchmarking | Done ([search-quality.md](search-quality.md)) |

## 5. Non-functional requirements

- **Stack:** Python 3 standard library backend; HTML5, CSS3, Bootstrap 5 and vanilla ES modules frontend; JSON and filesystem persistence; no build step.
- **Security:** scrypt password hashing, hashed single-use tokens, HttpOnly SameSite=Strict session cookies, CSRF double-submit plus Origin check, login throttling, strict CSP, static allow-list, per-user isolation, audit log.
- **Integrity:** atomic writes (temp file, fsync, `os.replace`), per-store locks, server-side validation on every input.
- **Honesty:** no fabricated scores, results, analytics, deliveries or AI output; unavailable features say so. Scores are raw term-frequency counts, never shown as percentages.
- **Accessibility:** WCAG 2.1 AA target. Semantic HTML, labels, focus management, ≥4.5:1 text contrast, reduced-motion support; automated axe checks.
- **Responsiveness:** usable from 320 px to 1920 px; verified at 1920, 1440, 1024, 768, 390 and 320.
- **Performance:** the corpus and its index are held in memory. Measured locally (Python 3.14, WSL2, OneDrive-synced folder, 31 documents, 2,073 terms): loading the files takes about 240 ms and building the index about 17 ms. Retrieval and ranking for a typical two-word query take well under a millisecond (median about 0.04 ms in Any mode, 0.01 ms in All or Exact phrase). Every search response reports its own `response_time_ms`, measured with a monotonic clock. Formal benchmarks are in [search-quality.md](search-quality.md) and [engineering-audit.md](engineering-audit.md).

## 6. Core modules

```
            ┌──────────────── Browser (SPA, ES modules) ─────────────────┐
            │ router · api client (CSRF) · views · Bootstrap components  │
            └───────────────▲───────────────────────────┬────────────────┘
                 JSON / raw-text uploads (same origin)   │ static assets (allow-listed)
            ┌───────────────┴───────────────────────────▼────────────────┐
            │ server.py  ThreadingHTTPServer · security headers · SPA     │
            │ app.py     router · session resolution · CSRF · role gate   │
            ├────────────┬──────────────┬──────────────┬─────────────────┤
            │ auth       │ governance   │ corpus       │ workspace       │
            │ (accounts, │ (invitations,│ (shared docs,│ (history, saved,│
            │ sessions,  │ users, audit)│ index        │ collections,    │
            │ tokens)    │              │ lifecycle)   │ attachments)    │
            ├────────────┴──────────────┴──────┬───────┴─────────────────┤
            │ services/search.py: shared + private index → ranked results │
            │ search/: loader · preprocess · index · engine · overview   │
            ├───────────────────────────────────┴────────────────────────┤
            │ storage.py: atomic JSON stores in data/ · corpus/ folder   │
            └────────────────────────────────────────────────────────────┘
```

| Module | Responsibility |
|---|---|
| `backend/search/loader.py` | Discovery, decoding, metadata, stable IDs, load report |
| `backend/search/preprocess.py` | Normalisation and tokenisation (shared by documents and queries) |
| `backend/search/index.py` | `Posting`, `DocumentRecord`, `InvertedIndex` (with `validate`), `build_index` |
| `backend/search/engine.py` | Query parsing, posting-list retrieval (any, all, exact phrase), term-frequency scoring and deterministic ranking |
| `backend/search/overview.py` | Extractive overview over ranked hits; opening excerpts |
| `backend/services/search.py` | Combines the shared index and the caller's private index; filters, sorts, paginates; measures response time |
| `backend/services/auth.py` | Registration, verification, login, sessions, reset, owner reconciliation |
| `backend/services/governance.py` | Owner-only invitations; Admin user management; suspension |
| `backend/services/corpus.py` | Shared corpus; index lifecycle (load, validate, rebuild atomically on change), status and inspection |
| `backend/services/workspace.py` | Per-user history, saved items, collections, attachments, preferences; private per-user attachment index |
| `backend/services/mailer.py` | SMTP transactional mail or an isolated development mailbox |
| `frontend/assets/js/core` | Router with guards, API client, safe templating, preferences |

## 7. Frontend/backend interaction

- The browser loads one HTML shell; the router lazy-loads view modules (`/assets/js/views/*.js`). The shell lists the static import graph of `main.js` as `modulepreload` hints, so those modules download in parallel; a backend test keeps the list in step with the source.
- Static assets carry a weak `ETag` (file size and modification time). A browser revalidating an unchanged asset receives `304 Not Modified` without a body. Text assets (CSS, JavaScript, SVG, JSON, text) are gzip-encoded for clients that send `Accept-Encoding: gzip`, compressed once per file version and kept in memory, with `Vary: Accept-Encoding`; fonts are already compressed. `Cache-Control` is `no-cache` in development and `public, max-age=3600` in production; the HTML shell is never given a validator because sign-in pages can carry a per-response nonce. API responses are `no-store`.
- On boot, on any `403`, on navigation (at most every 15 s, and not within 15 s of the last session read) and on back/forward-cache restores, the client calls `GET /api/auth/session` so role and status changes made by the server are reflected immediately.
- On boot the client calls `GET /api/auth/session`. Every response sets a non-HttpOnly `vx_csrf` cookie if one is missing.
- State-changing requests send `X-CSRF-Token` matching that cookie. The server also rejects mismatched `Origin` headers.
- The session is an HttpOnly `vx_session` cookie (random 256-bit token; only its SHA-256 is stored).
- File uploads send raw bytes (`Content-Type: text/plain`, `X-Filename`), so no multipart parsing is needed.
- Role checks happen in the route table (`auth="user"|"admin"|"owner"`) **and** again inside services for privileged operations.

## 8. Data structures

```python
# Inverted index (backend/search/index.py)
postings:  dict[str, dict[str, Posting]]      # term -> doc_id -> Posting
Posting(doc_id: str, tf: int, positions: list[int])
DocumentRecord(doc_id, title, filename, length, unique_terms, metadata, modified)
stats(): documents, vocabulary_size, total_tokens, postings, average_document_length, hapax_terms

# Loader
Document(doc_id, filename, title, text, metadata, size_bytes, modified, encoding, warnings)
LoadReport(folder, documents[], skipped[SkippedFile(filename, reason, detail)], loaded_at)
```

Persistent JSON stores in `data/`: `users.json` (id → user), `sessions.json` (token-hash → session),
`tokens.json` (token-hash → verify or reset record), `invitations.json`, `workspace.json`
(user → history, saved, collections, attachment metadata), `notifications.json`, `dev_outbox.json`,
`audit.log.jsonl`, `index/shared-index.json`, `attachments/<user>/<id>.txt`, `removed_documents/`.

## 8a. Ranked retrieval

**Query processing.** Queries share the index tokenizer (NFKC, case folding, apostrophe joining,
punctuation to space). The query policy keeps the submitted text, the original token sequence,
any required phrases, and the distinct effective terms in first-seen order. Ordinary queries skip
selected grammatical words and question framing. Queries are limited to 300 characters and
24 distinct normalized terms before filtering. [Query preprocessing](query-preprocessing.md)

**Retrieval** reads only the posting lists of the query terms. Document text is never scanned
to find matches.

| Mode | Candidate set |
|---|---|
| Any term (default for new accounts) | Union of the effective terms' posting lists. When quotes are present, intersect the quoted terms and verify every quoted sequence. Other effective terms can contribute to the score. |
| All terms | Intersection of the effective terms, starting from the term with the lowest document frequency. Verify every quoted sequence. |
| Exact phrase | All-terms intersection, then a positional check that the tokens occur consecutively and in order (repeated tokens handled) |

**Scoring.** `Score(d, q) = Σ tf(t, d)` over the distinct effective terms `t` of `q`. Repeating a word in the
query doesn't raise any score. Titles are indexed with the body (a title taken from the first line
isn't counted twice). A score is a count of occurrences, not a probability or percentage.

**Ranking.** Score descending, then case-folded title, then document ID, so the order is fully
deterministic. Title and date sorts are alternatives. Category filters apply before ranking, and
pagination applies after ranking to the complete result set. Only the requested page's documents
are read to build result views.

**Shared index lifecycle** (`CorpusService`):

| Situation | Behaviour |
|---|---|
| Start-up, index file current | Loaded and validated (TF matches positions, postings reference known documents, lengths agree) |
| Missing, unreadable, older format, failed validation, or built from a different corpus | Rebuilt from the loaded documents and saved |
| Document uploaded or removed, or corpus reloaded | Rebuilt immediately, so search always reflects the current corpus |
| Administrator rebuild | Same path; the generation number increases |
| Rebuild fails | The previous index stays in service; the error is shown on the admin index page |

Every rebuild builds a complete new index, validates it, writes it atomically (temp file, fsync,
`os.replace`) and only then swaps it in under the service lock. Searches take a consistent snapshot
(index and documents together) and never trigger a rebuild.

**Private index.** Each member's attachments get a separate in-memory index, built only from that
member's files and cached until their set of attachments changes (upload, removal, clearing or
24-hour expiry). It's never merged into the shared index, never written to disk, and never
reachable through administration endpoints. Admins and the Owner can't see other members'
attachments in search, vocabulary or postings. Results from both indexes are merged by score,
because each score is a plain count within one document.

## 8b. Search telemetry

```
GET /api/search?…&record=1&event=<submission id>
  └─ App.h_search ── SearchService.search (timed with perf_counter) ── results returned
        └─ AnalyticsService.record_search ── eligibility: submission ID · Owner switch · member opt-in ·
                                             no private index read ── EventLog.append (JSON Lines)
data/analytics/usage_events.jsonl      opted-in shared-corpus searches (no account data)
data/analytics/benchmark_events.jsonl  controlled query set (scripts/benchmark_trace.py or the dashboard)
```

`backend/telemetry/` holds the event schema, the append-only store (one lock, ID de-duplication,
damaged-line tolerance, retention pruning) and the benchmark runner. `backend/services/analytics.py`
applies the collection policy and owns the Owner/Admin operations. Full policy, schema and timing
definition: [search-analytics.md](search-analytics.md).

## Controlled evaluation and benchmarking

`backend/search/evaluation.py` validates the frozen dataset and shared-corpus fingerprint, calls the
production search engine for complete ranking and computes per-query and macro metrics.
`backend/search/benchmarking.py` compares indexed retrieval with an independent full scan over
preprocessed documents, verifies ranking and score equivalence, and measures index stages and
controlled synthetic collections.

`backend/services/quality.py` runs one bounded administrative evaluation or benchmark at a time.
The worker persists validated artifacts atomically and serves them through the existing Admin
authorization. The CLI and pandas/matplotlib reports use the same measurement functions. These
paths have no dependency on Groq, workspace data or the query-event logger.

Optional AI lives in the intelligence service and provider adapter. That service can read authorized
retrieval evidence for explicit AI requests. It has no role in local ranking or evaluation.
[Search Quality](search-quality.md) · [Groq configuration](ai-integration.md)

## 9. Roles and permissions

The authoritative permission matrix and onboarding workflow are in [roles-and-onboarding.md](roles-and-onboarding.md).

## 10. API contracts

See [api.md](api.md). Errors always have the shape `{"error": {"code", "message", "fields"?}}` with accurate status codes.

## 11. Security boundaries

| Boundary | Control |
|---|---|
| Browser ↔ server | CSP `default-src 'self'` (no inline script or style), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer` |
| Anonymous → account | Validation, duplicate check, rate limit; role is always `user`; verification required before sign-in |
| Account → session | scrypt check, constant-time compare, dummy hash for unknown emails, 5-failure lockout, rotating CSRF |
| Member → Admin/Owner data | Route role gate (`403`); services re-check; admin APIs return no private workspace content |
| Admin → Owner operations | Owner-only routes plus `_require_owner` in the service; Admins can't change roles |
| Owner designation | Granted only to the *verified, active* account matching `OWNER_EMAIL`, and only while no Owner exists (checked inside the user-store lock). Never transferred or revoked automatically; a mismatch locks governance and is reported. See [roles-and-onboarding.md](roles-and-onboarding.md) |
| User ↔ user | Every workspace query is keyed by the session's user ID; foreign IDs return `404` |
| Files | Safe basenames, `.txt` only, size limits, NUL/binary rejection; attachments stored per user outside `frontend/` |
| Static serving | Only `frontend/assets/*` with allow-listed extensions; resolved path must stay inside `frontend/` |
| Search telemetry | No account data in events; searches that read a private index are never logged; Admins get aggregates only; raw export, switching and deletion are Owner-only and audited |
| Dev mailbox | Development mode only; loopback *socket* address (Host and forwarded headers ignored); console-printed developer key required; not linked from the UI |

## 12. Current scope

The intended public origin is `https://virelix.search-platform.workers.dev`. Its API routes were unavailable when last checked (2026-12-03), so the hosted application is not usable yet.
See the [release-readiness report](release-readiness.md) for observed routing, storage requirements and production verification limits.

The SMTP transport supports account verification, password recovery and invitations. The local development mailbox remains available for isolated tests. Google identities use the same sessions and workspace schemas. See [authentication architecture and deployment](authentication.md). The optional AI services leave search ordering to
the term-frequency engine. See [optional AI and external research](ai-integration.md).

## 13. Academic requirements and evidence

Virelix was built for the academic project above in four stages: search-engine foundation, ranked
retrieval, query logging and analysis, and evaluation. The table maps each stage's requirements to the
code, the tests that verify them and the documentation. Verified test counts are in
[test-results.md](test-results.md).

| Requirement | Implementation | Verified by | Documentation |
|---|---|---|---|
| Problem statement, objectives, users, functional and non-functional requirements | — | Review | §1–5 above |
| Organised repository, configuration template, ignore rules, start-up command, no secrets | `run.py`, `.env.example`, `.gitignore` | `StartupTests`, `scripts/smoke_test.py` | [README](../README.md) |
| About 30 meaningful `.txt` documents with metadata and an inventory | `corpus/` (31 documents, 12 subjects), `corpus/inventory.json` | `test_sample_corpus_loads_completely` | [corpus-inventory.md](corpus-inventory.md) |
| Robust loading: stable IDs, titles, metadata; empty, unsupported, binary, non-UTF-8, unreadable files and missing folders | `backend/search/loader.py` | `test_loader.py` | §4 (FR1–FR4) |
| Preprocessing shared by documents and queries | `backend/search/preprocess.py` | `test_preprocess.py`, `OffsetTokenizerTests` | §8a, [query-preprocessing.md](query-preprocessing.md) |
| Inverted index with term frequencies and positions; validated, versioned persistence; automatic rebuild on change | `backend/search/index.py`, `backend/services/corpus.py` | `test_index.py`, `CorpusIndexLifecycleTests` | §8, §8a |
| Retrieval from posting lists only (any, all, exact phrase), never a linear scan | `backend/search/engine.py` | `PostingRetrievalEvidenceTests`, `PhraseTests` | §8a |
| `Score(d, q) = Σ tf(t, d)` over distinct terms; deterministic ties; ranking before pagination | `engine.retrieve`, `engine.rank` | `RankingTests` (hand-counted fixture), `test_pagination_is_complete_stable_and_ranked_before_paging` | §8a |
| Query-aware snippets with safe, structured highlighting | `backend/search/snippets.py` | `SnippetTests`, `ranked.spec.js` | §8a |
| Private documents searched only by their owner | `WorkspaceService.private_index` | `PrivateIndexIsolationTests`, `workspace.spec.js` | §8a, §11 |
| Query logging: query, timestamp, result count, measured response time, in a structured log | `backend/telemetry/`, `AnalyticsService.record_search` | `test_query_logging.py`, `telemetry.spec.js` | [search-analytics.md](search-analytics.md) |
| Genuine benchmark traces | `scripts/benchmark_trace.py`, `backend/telemetry/benchmark.py` | `BenchmarkTests`, CI step | [search-analytics.md](search-analytics.md) §7 |
| pandas analysis: normalised terms, top ten, document frequency and rank; Zipf exploration; two to three matplotlib charts | `analysis/` | `test_analysis.py`, `test_analytics_api.py`, `analytics.spec.js` | [search-analytics.md](search-analytics.md) §9–13, [analysis/README.md](../analysis/README.md) |
| Precision@5, Recall@5 and MRR on judged queries; edge cases; performance | `backend/search/evaluation.py`, `backend/search/benchmarking.py`, `evaluation/` | `test_search_quality.py`, `search-quality.spec.js` | [search-quality.md](search-quality.md), [evaluation/README.md](../evaluation/README.md) |
| Report, demonstration and screenshots | — | `screenshots.spec.js` | [demo-search-quality.md](demo-search-quality.md), [screenshots/](screenshots/) |
| Product: roles enforced in the backend, a single Owner from a verified `OWNER_EMAIL`, Admins by invitation | `services/auth.py`, `services/governance.py` | `RoleAuthorizationTests`, `OwnerBootstrapTests`, `roles.spec.js` | [roles-and-onboarding.md](roles-and-onboarding.md) |
| Product: registration, verification, recovery, session security | `services/auth.py`, `backend/security.py` | `test_api_auth.py`, `auth.spec.js` | [authentication.md](authentication.md) |
| Product: responsive (320–1920 px) and accessible (axe, WCAG 2.1 A/AA) in every theme | `frontend/` | `responsive-a11y.spec.js` | [design-system.md](design-system.md) |
| Product: no academic schedule wording on any screen | `frontend/`, `backend/` | `TerminologyTests`, `professional.spec.js` | — |

The two developers each led parts of every stage and reviewed each other's pull requests. See
[team-responsibilities.md](team-responsibilities.md).

## 14. Known limitations

These are deliberate scope decisions or current limits, not defects.

- **Ranking.** Scores are raw term frequency, as the project requires: no length normalisation,
  TF-IDF, BM25 or field weighting, so titles count the same as body text.
- **Text processing.** No stemming or lemmatisation ("index" and "indexes" are different terms). The
  tokenizer covers ASCII digits and Latin, Greek and Cyrillic letters; other scripts are not tokenised.
- **Phrases and snippets.** Phrases match exact consecutive tokens, without proximity search. Each
  result shows one snippet window.
- **`response_time_ms`** covers parsing, retrieval, ranking and building the requested page of results.
  It excludes network time and the session lookup.
- **Private files.** At most 10 attachments of 512 KB each per member, kept for 24 hours. Their private
  index is held in memory and rebuilt after a restart on the member's next search.
- **Throttles.** Login and rate-limit counters are held in memory and reset when the server restarts.
- **Scale.** JSON files and an in-memory corpus suit a coursework-sized collection, not many users or
  large corpora. With the 1,500-document shared corpus, start-up takes about 9 s on a first start (index build and
  save) and about 4 s when the saved index is reloaded, measured on a local WSL2 machine. Analytics and evaluation limits are in [search-analytics.md](search-analytics.md) and
  [search-quality.md](search-quality.md).
- **`VIRELIX_SECRET_KEY`** is reserved. Tokens are random and stored only as SHA-256 hashes, so nothing
  is signed with it yet.
