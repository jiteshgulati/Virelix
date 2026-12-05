# Virelix API reference

Base path `/api`. JSON in, JSON out (`Content-Type: application/json`). Uploads send raw file bytes.

**Conventions**

- **Auth:** `public`, `user` (any signed-in, verified, active account), `admin` (Admin or Owner), `owner`.
- **CSRF:** every non-GET request needs header `X-CSRF-Token` equal to the `vx_csrf` cookie. Cross-origin `Origin` headers are rejected.
- **Errors:** `{"error": {"code": "snake_case", "message": "Human readable", "fields": {"field": "message"}}}`.
  Status codes: 400 validation · 401 not signed in · 403 forbidden/CSRF · 404 · 405 · 409 conflict · 413 too large · 415 unsupported type · 429 throttled (`Retry-After`) · 500.
- **Uploads:** `POST` with `Content-Type: text/plain` (or `application/octet-stream`) and `X-Filename: <url-encoded name>`.

## Authentication

| Method & path | Auth | Body / query | Response |
|---|---|---|---|
| `GET /health` | public | | `{status, version, time}` |
| `GET /auth/session` | public | | `{authenticated, user?, dev_mailbox, google_auth, google_auth_requested, verification_hours, reset_minutes}` |
| `POST /auth/register` | public | `{name, email, password, confirm_password, accept_terms: true}` | `201 {ok, email, verification}`. Role fields are ignored. `409 email_taken` |
| `POST /auth/verify-email` | public | `{token}` | `{ok, email, role}` · `400 token_invalid | token_used | token_expired` |
| `POST /auth/resend-verification` | public | `{email}` | generic `{ok, message}` (no account enumeration) |
| `POST /auth/login` | public | `{email, password, remember}` | `{ok, user}` + `Set-Cookie: vx_session` · `401 invalid_credentials` · `403 email_unverified | account_suspended` · `429 too_many_attempts` |
| `POST /auth/google/challenge` | public or authenticated for linking | `{intent: login·register·link}` | `{nonce, client_id, expires_in, button_widths}`. Five-minute browser-bound nonce. |
| `POST /auth/google` | public or authenticated for linking | `{intent, credential, accept_terms?, remember?, password?, onboarding?}` | Returns a normal session for a linked identity. With `onboarding: true`, either public intent can return `202 {google_step, ticket, email, name}` for first-time terms or password proof. Older clients can still submit registration consent in the initial exchange. |
| `POST /auth/google/continue` | signed-out browser that started onboarding | `{ticket, accept_terms: true, name?}` for `terms`, or `{ticket, password}` for `link` | A normal session or `202 {email, verification}` for extra email proof. Omitting `name` uses the validated Google name when present. Invalid names and wrong passwords can be retried on the same ticket subject to the existing limits. The ticket expires after five minutes and can complete only once. Email, subject and role always come from the validated server context. |
| `POST /auth/google/verify-email` | public | `{token}` | normal session after proof in the original browser |
| `POST /auth/logout` | user | | `{ok}`; session deleted server-side |
| `POST /auth/forgot-password` | public | `{email}` | generic `{ok, message, delivery}` |
| `POST /auth/reset-password/check` | public | `{token}` | `{ok, email (masked), expires_at}` |
| `POST /auth/reset-password` | public | `{token, password, confirm_password}` | `{ok}`; revokes every session for that account |

Google mutations require the canonical Origin and the normal CSRF header. Private account responses include `has_password` and `google_connected`; raw provider identifiers and credentials are never returned. Mail status `accepted` indicates SMTP acceptance, `ready` is conditional submission, `development` is the test mailbox, and `unavailable` means email could not be submitted. Public resend and password recovery return generic responses.

Start an anonymous API session with `GET /auth/session` before submitting protected requests. It initializes the `vx_csrf` cookie when needed. Send its value in `X-CSRF-Token` with the cookie on state-changing requests. Session establishment rotates the CSRF cookie. If a mutation returns `403 csrf_failed`, fetch the session again and wait for an explicit resubmission. Health and error responses do not initialize anonymous CSRF.

## Account

| Method & path | Auth | Notes |
|---|---|---|
| `GET /me` | user | Profile, prefs, unread count. `role` is the *effective* role (an Owner shows as `admin` while governance is locked by a configuration conflict) |
| `PATCH /me` | user | `{name}` |
| `POST /me/password` | user | `{current_password, new_password, confirm_password}`; other sessions revoked; 5 wrong current passwords → `429` for 15 min |
| `POST /me/google/disconnect` | user | `{password}`. Requires a usable password to preserve a sign-in method. |
| `PATCH /me/prefs` | user | Any of: `theme` (light·dark·oled·system), `accent`, `text_size`, `density`, `sidebar`, `motion`, `save_history`, `share_search_analytics`, `default_mode`, `per_page` (10·20·30), `default_sources`, `show_excerpts`, `show_matched_terms`, `notify_*`. Unknown keys → 400 |
| `GET /me/sessions` · `DELETE /me/sessions/{id}` · `POST /me/sessions/revoke-others` | user | Session management |
| `GET /notifications` · `POST /notifications/read {ids?}` · `DELETE /notifications` | user | In-app only |

## Search and documents

| Method & path | Auth | Notes |
|---|---|---|
| `GET /search` | user | `q` (≤300 chars, ≤24 distinct terms), `mode` (any·all·phrase; default is the member's saved preference, `any` for new accounts), `sort` (relevance·title_asc·title_desc·date_desc·date_asc; default `relevance`; the earlier name `coverage` is accepted as `relevance`), `page`, `per_page` (5–50), `sources` (corpus,attachments), `categories` (comma list), `record=1` adds to history. Returns `{query, terms, ignored_terms, phrases, mode, sort, total, page, pages, per_page, searched, terms_without_matches, ranking: "term_frequency", method, response_time_ms, results[]}`. Each result: `doc_id, title, source (corpus·attachment), filename, category, author, date, tags, score, term_frequencies {term: tf}, matched_terms, missing_terms, excerpt, excerpt_kind, word_count, saved`. See *Ranking* below |
| `GET /search/overview` | user | `q`, `mode` (default `any`). Passages come from the highest-ranked shared-corpus documents. Returns `{kind: "extractive_preview", passages[{text, doc_id, title, sentence_index, matched_terms}], references[], matching_documents, method}` |
| `GET /search/facets` | user | Sources with counts, categories with counts, document types with `supported` |
| `GET /documents/{doc_id}` | user | Full text and metadata, `saved`, `collections` (IDs containing it) · `404 document_not_found` |

The search response's `query` contains the submitted text after the existing trim. `terms` contains the distinct effective terms used for retrieval and scoring. `ignored_terms` lists original terms with no remaining scoring occurrence in the query, and `phrases` contains the token sequence of each required phrase. Ordinary Any and All search filter unquoted wording. Quoted phrases are mandatory in both modes, and Exact phrase uses the entire token sequence. An ordinary query without any searchable terms returns `400 invalid_query` with guidance to refine the query or use quotes. The original query is used in search history.

`refine` accepts a URL-encoded JSON array, such as `["authentication", "\"rest api\""]`, with at most five expressions and 200 characters each. All effective refinement terms and quoted sequences must match before sorting and pagination. The response's `refinements` lists applied expressions. Refined requests preserve base scores and are excluded from history and shared analytics. Invalid expressions return `400 invalid_refinement`. `related_phrases` offers an alternate exact-phrase search. `suggested_refinements` offers title phrases for explicit narrowing. Individual results include `title_matches` and `terms_together` as supporting evidence. [Contextual retrieval policy](contextual-retrieval.md)

## Workspace

| Method & path | Auth | Notes |
|---|---|---|
| `GET /history` · `DELETE /history/{id}` · `DELETE /history` | user | `{items, recording}`. Consecutive identical searches update one entry |
| `GET /saved` | user | Items include `available` (document still in corpus) |
| `POST /saved` | user | `{doc_id, query?}` · `409 already_saved` |
| `POST /saved/overview` | user | `{query, mode}`. Passages are recomputed by the server; client text is ignored |
| `DELETE /saved/{id}` · `DELETE /saved/by-doc/{doc_id}` | user | |
| `GET /collections` · `POST /collections {name, description?, doc_id?}` | user | Names unique per user (case-insensitive) · `409 duplicate_name` |
| `GET·PATCH·DELETE /collections/{id}` | user | Rename via `{name, description?}` |
| `POST /collections/{id}/items {doc_id}` · `DELETE /collections/{id}/items/{doc_id}` | user | `409 duplicate_item` |
| `GET /attachments` | user | Items and limits (`.txt`, 512 KB, 10 files, 24 h) |
| `POST /attachments` (raw upload) | user | `415 unsupported_type | binary_file` · `413 file_too_large` · `409 limit_reached` |
| `GET·DELETE /attachments/{id}` · `DELETE /attachments` | user | Only the owner's attachments; others get 404 |
| `POST /invitations/accept {token}` | user | Email-bound; makes the caller an Admin |
| `GET /invitations/peek?token=` | public | `{email (masked unless it's you), status, expires_at}` |

## Administration (Admin and Owner)

| Method & path | Notes |
|---|---|
| `GET /admin/overview` | Corpus counts and skipped files, index status, user counts by role and status |
| `GET /admin/documents` | `q`, `category`, `sort` (title_asc·title_desc·modified_desc·size_desc·size_asc·words_desc) |
| `POST /admin/documents` (raw upload) | `.txt` ≤1 MB; safe filename; `409 duplicate_filename` |
| `POST /admin/documents/remove {doc_ids[]}` | All-or-nothing; files move to `data/removed_documents/` |
| `GET /admin/documents/{doc_id}` | Metadata and full text |
| `POST /admin/corpus/reload` | Re-scan the corpus folder |
| `GET /admin/index` | `{state: current·stale·unavailable, error, stats, generation, last_event {event: loaded·rebuilt, reason}, corpus_documents, retrieval_enabled, ranking: "term_frequency", note}`. `stale` only appears while a failed rebuild left the previous index in service |
| `POST /admin/index/rebuild` | Rebuild, validate and atomically replace the shared index (the generation increases). `remove_stopwords: true` → `400 unsupported_option`. `500 index_rebuild_failed` keeps the previous index |
| `GET /admin/index/vocabulary` | `q`, `sort` (term·df·cf), `page`, `per_page`. Shared index only; private attachment terms never appear · `503 index_unavailable` |
| `GET /admin/index/postings?term=` | `{term, df, cf, postings[{doc_id, title, tf, positions, positions_total}]}` |
| `GET /admin/index/documents` | Per-document token length and unique terms |
| `GET /admin/users` | `q`, `role`, `status` (active·suspended·unverified) |
| `GET /admin/users/{id}` | Account details (never workspace contents) |
| `POST /admin/users/{id}/suspend {reason?}` · `POST /admin/users/{id}/reactivate` | Members only, never yourself; suspension revokes sessions |
| `GET /admin/system` | Measured process, storage, corpus, index, sessions, email and governance status (no paths, secrets or personal data) |

## Search Quality (Admin and Owner)

The evaluation worker reads only the shared index and a versioned relevance dataset. State-changing requests require the existing session and CSRF header.

| Method and route | Behaviour |
| --- | --- |
| `GET /api/admin/quality` | Returns `running`, `can_run`, `reason`, `last_failure`, current corpus fingerprint and count, recent run metadata, and the latest `evaluation` and `benchmark` summaries. Each summary includes a `stale` flag. An absent report is `null`. |
| `POST /api/admin/quality/evaluation` | Accepts an empty JSON object and returns `202` with `{"running":"evaluation"}`. |
| `POST /api/admin/quality/benchmark` | Accepts an empty object or an integer `repetitions` from 1 to 50, with a default of 30. Returns `202` with `{"running":"benchmark"}`. |
| `GET /api/admin/quality/results/evaluation` | Returns the latest completed evaluation artifact, including full ranked results, document scores, grades, rationales and metric denominators. |
| `GET /api/admin/quality/results/benchmark` | Returns the latest completed benchmark artifact, including workload, timing boundaries, aggregate statistics, samples and index measurements. |
| `GET /api/admin/quality/download/{name}` | Allows `evaluation.json`, `per-query.csv`, `benchmark.json` and `benchmark-samples.csv`; serves an attachment. |

Unknown or absent reports return `404`. A duplicate start or a corpus/dataset mismatch returns `409`. An unauthenticated request returns `401` and a member request returns `403`. The last successful report remains available after subsequent failures. Browser jobs use one shared slot and a cooperative runtime bound. For metrics, workload and artifact provenance, see [Search Quality](search-quality.md).

## Owner

| Method & path | Notes |
|---|---|
| `GET /owner/invitations` | All invitations with computed `expired` status |
| `POST /owner/invitations {email}` | `409 invite_pending | already_admin` · `400` for the Owner's own or designated address |
| `POST /owner/invitations/{id}/resend` | New token (old link stops working), new expiry |
| `POST /owner/invitations/{id}/revoke` | |
| `GET /owner/admins` · `POST /owner/admins/{id}/remove` | Remove Admin access |
| `GET /owner/platform` | Ownership (masked `OWNER_EMAIL`, `state.conflict`), security posture, capability availability |
| `GET /owner/audit?limit=` | Privileged-action log, newest first |

## Search telemetry

Policy, schema and counting rules: [search-analytics.md](search-analytics.md).

| Method & path | Auth | Notes |
|---|---|---|
| `GET /search` with `record=1&event=<id>` | user | `event` is a 32-hex (or UUID) submission ID. The search is logged only if the Owner has enabled collection, the member opted in (`share_search_analytics` preference) and no private index was read. Duplicate IDs are stored once |
| `GET /analytics/notice` | user | `{collection_enabled, retention_days, collected[], not_collected[], visible_to, opted_in}` |
| `GET /admin/analytics/policy` | admin | `{collection_enabled, changed_at, retention_days, opted_in_members, datasets{usage,benchmark}{events,bytes,updated_at,version}, benchmark_runs, write_failures, timing_scope, storage}` |
| `POST /admin/analytics/benchmark` | admin | `{repetitions: 1–10}` (default 3) → `201` run record (environment, corpus and vocabulary size, timing scope) · `400 validation_error` |
| `GET /admin/analytics/benchmark/runs` | admin | `{runs[]}` newest first |
| `POST /owner/analytics/collection` | owner | `{enabled: bool}` → policy · audited |
| `POST /owner/analytics/reset` | owner | `{dataset: usage·benchmark}` → `{dataset, removed}` · audited |
| `GET /owner/analytics/export/raw.csv` | owner | `dataset=usage·benchmark` → `text/csv` attachment, no account data, formula-like cells prefixed with `'` · audited |
| `GET /admin/analytics/summary` | admin | `dataset=usage·benchmark`, `range=7d·30d·all·custom`, `from`/`to` (`YYYY-MM-DD`). Snapshot from the pandas pipeline: `summary` (searches, unique_queries, with/zero results, success and zero-result rates, latency mean/median/p95/min/max, sample size), `top_terms`, `activity`, `latency_histogram`, `modes`, `records`, `index`, `document_frequency` (fits for df and cf), `range`, `freshness`, `policy`; `by_query_class` for benchmark data · `400 invalid_range` · `503 analysis_unavailable` without pandas/matplotlib |
| `GET /admin/analytics/document-frequency` | admin | `q`, `sort=rank·term·df·cf`, `order`, `page`, `per_page` (5–100) → `{items[{rank, term, df, cf}], total, page, pages, index}` (shared index only) |
| `GET /admin/analytics/charts/{top-terms·document-frequency·latency}` | admin | `image/png` (matplotlib); `download=1` for an attachment · `404 no_data` when there is nothing to plot |
| `GET /admin/analytics/export/{top_terms·query_terms·activity·performance·document_frequency}.csv` | admin | Aggregate CSV for the period; never contains individual queries |
| `GET /admin/overview` | admin | Also returns `search` `{available, searches, mean_latency_ms, zero_result_rate, collection_enabled, benchmark_events}` (usage, all time) |

## AI and external research

All routes require an authenticated account and the standard CSRF header on POST,
PATCH and DELETE. No response includes provider credentials or raw provider
diagnostics. Local search retains its existing request and response contract.

| Method and path | Request and response |
| --- | --- |
| `GET /api/ai/capabilities` | Effective availability booleans, per-feature `status`, and `can_try`. A successful cached model listing permits first use. Groq features become verified after their own operation succeeds. The public catalog adapters remain independent. |
| `POST /api/ai/overview` | `question`, optional `topic`, optional Virelix `mode`. Searches the shared corpus only. Offline extract remains at `GET /api/search/overview`. |
| `POST /api/ai/answers` | Same question fields, plus optional source options listed below. Returns `sections`, `sources` and `insufficient`. |
| `POST /api/ai/external/{kind}` | `question`. Kind is `web`, `code` or `images`. Returns `sources`. Web also returns an AI-assisted `answer` when verified tool metadata is available. |
| `POST /api/ai/research` | Same source options as answers. Returns a job `id` and running status with HTTP 202. |
| `GET /api/ai/research/{job}` | Returns `status`, `phase`, optional answer-shaped `result` with `limitations`, and an optional safe `error`. Each job is accessible to its originating account only. |
| `DELETE /api/ai/research/{job}` | Requests cancellation of a running job or clears a completed job. |
| `POST /api/ai/transcription` | Raw mono 16-bit PCM WAV at 16 kHz, up to 20 seconds. Requires `Content-Type: audio/wav` and `X-Virelix-Audio-Consent: yes`. Returns `text`. |
| `GET /api/owner/ai` | Owner only. Current deployment status, policy, model identifiers, aggregate process-lifetime measurements and limits. |
| `PATCH /api/owner/ai` | Owner only. Persist a subset of boolean `enabled`, `answers`, `research`, `web`, `voice`, `private` and `catalogs` flags. |
| `POST /api/owner/ai/test` | Owner only. Checks the live model catalog, then verifies one short generation with the configured chat model. Other features are tested separately. |

An answer or research request can set `shared` (defaults to true), `web`
and `code` (default false), and `documents` (up to five
`{"source":"corpus"|"attachment","doc_id":"…"}` entries). An attachment always
requires `private_consent: true` for that request. Identifiers are resolved
server-side for the caller. At most two external sources may be selected. All
citation IDs in a returned section are validated against the response's
`sources` registry. A source can link to a local Virelix document or to a URL
returned by the selected external provider.

Provider failures use the existing JSON error shape with stable codes such as
`ai_unavailable`, `ai_rate_limit`, `ai_busy`, `provider_credentials`,
`provider_model`, `provider_rate`, `provider_timeout`, `provider_response`,
or `web_sources_missing`. Transport diagnostics can include numeric
`provider_status` and `retry_after_seconds`. The Owner status reports the
latest sanitized upstream failure and the timestamp of the last successful
request. Private documents and research jobs outside the
caller's account are unavailable even to administrators and the Owner.
