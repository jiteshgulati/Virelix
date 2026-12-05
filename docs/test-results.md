# Verified test results

## Rationalization and performance pass (2026-12-03 UTC)

These are local runs against the working tree of `refactor/codebase-cleanup`, with the uncommitted
changes included. The report, decision register and limitations are in
[engineering-audit.md](engineering-audit.md), Part A. Every run used temporary data folders.

| Suite | Environment | Result |
|---|---|---|
| Backend unit, API, search and security tests | WSL2 Ubuntu, Python 3.14.7 | **314/314 passed** (45 s) |
| Backend tests | Native Windows, Python 3.11 | **314 run, OK, 1 skipped** (the Unix-only permission test) |
| Browser suite (Playwright, Chromium), every spec | WSL2, headless Chromium | **106/106 passed** on the first run (10.2 min, 1 worker) |
| Browser suite | Native Windows, Google Chrome | **105 passed, 1 failed** in the full run. The failure is a pre-existing race in `google-auth.spec.js:311`: `page.goto` is called while the sign-out navigation is still in flight. Run alone 8 times, the baseline tree fails 2 of 8 with the identical `net::ERR_ABORTED`, and this tree passes 8 of 8. |
| Start-up smoke test | WSL2 and native Windows | **Passed on both** |
| Security probe (14 checks: headers, CSRF, roles, upload limits, path traversal, Owner protection) | WSL2 | **14/14 passed**; report identical to the earlier pass |
| 281-probe retrieval dump | WSL2 | Byte-identical to the baseline tree |
| Relevance evaluation (controlled set of 38 queries and natural-questions set) | WSL2 and native Windows | Per-query metrics byte-identical; P@5 0.200, R@5 0.977, MRR 0.954 |
| Index against linear-scan benchmark | WSL2 | 380 equivalent retrieval pairs |
| Browser suite, every spec | WSL2, Firefox 159 (Playwright build) | 99 passed, 7 failed; the same 7 fail on the baseline tree (Firefox and harness limitations, and one pre-existing Firefox-only overflow on `/owner/admins` at 320 px) |
| Visual regression, 9 viewports × 3 themes plus the authenticated pages | WSL2, headless Chromium | No design differences. The only differences are the text caret, 1-pixel anti-aliasing, and one raster-tile-seam variant explained in the audit (§A6). Horizontal overflow is 0 px at all 108 viewport captures. |
| Clean package built from `scripts/release-files.txt` | WSL2 | **302 files**; no `.env`, `data/`, keys or generated output; 314/314 backend tests and the smoke test pass from the extracted package |

New tests:

| Module | Tests | Covers |
|---|---:|---|
| `tests/backend/test_http_contracts.py` | 12 | Weak `ETag` format and stability; `304` for GET and HEAD with weak, strong, list and `*` validators; a full body for other validators; a new `ETag` after an edit; no validator on the HTML document; refused paths stay `404`; the same behaviour in production caching mode; gzip only when accepted (including `q=0`), byte-identical after decoding, never for fonts or the document, with `Vary: Accept-Encoding`, on `HEAD` and on `304`, recompressed after an edit |
| `tests/backend/test_frontend_entry.py` | 2 | The `modulepreload` list equals the static import graph of `main.js`, with no duplicates and every file present, and it comes before the entry script |

## Search analytics run (2026-11-28 UTC)

Recorded from local runs against `feature/search-analytics`, which includes `feature/analytics-backend`.
GitHub Actions results are linked from the pull requests.

| Suite | Command | Result |
|---|---|---|
| Backend, Linux, with pandas and matplotlib | `python -m unittest discover -s tests/backend -t .` | **215/215 passed**, 0 skipped |
| Backend, Linux, standard library only | same, without `requirements.txt` installed | **215 run, 184 passed, 31 skipped** (the analysis tests skip with an install message) |
| Backend, native Windows (Python 3.14.7, regular interpreter, no packages) | `py -m unittest discover -s tests/backend -t .` | **215 run, OK, 32 skipped** (31 analysis tests and the Unix-only permission test) |
| Backend, native Windows, virtual environment with pandas 3.1.1 and matplotlib 3.11.2 | same, in the venv | **214 passed, 1 failed, 1 skipped**: every analysis, telemetry and API test passed. The failure is the existing `test_datadir_lock` PID check: a Windows venv's `python.exe` is a launcher that starts the interpreter as a child process, so the lock holder's PID differs from the child's. It passes with the regular interpreter (above); not caused by this change |
| Start-up smoke test, Linux and native Windows | `python scripts/smoke_test.py` | **Passed** on both |
| Benchmark trace and analysis CLI, Linux and native Windows | `python scripts/benchmark_trace.py`, `python -m analysis …` | **Passed** on both (Windows: 26 searches, report and figures written) |
| Browser (Playwright, Chromium), every spec including screenshots | `cd tests/e2e && npx playwright test` | **63/63 passed**, 0 failed, 0 flaky (10.9 min, 1 worker) |

New tests:

| Module | Tests | Covers |
|---|---:|---|
| `tests/backend/test_query_logging.py` | 24 | Event fields and measured values, zero-result searches, repeated submissions, retry de-duplication (also hyphenated UUIDs), paging/sorting/history-only/overview exclusions, invalid queries, consent (Owner switch × member opt-in), history setting independence, private and mixed sources, members without attachments, no account data in events, 24 concurrent submissions, write failure, role checks on every operation, Owner switch audit, formula-safe raw export, dataset reset, benchmark run (hand-checked counts), event-log unit tests (missing file, damaged lines, retention prune, append failure, validation) |
| `tests/backend/test_analysis.py` | 21 | Rejection reasons for 15 kinds of bad lines, repeated submissions, UTC conversion and half-open ranges, the specification's term-frequency example, engine-tokenizer normalisation, repeated terms in one query, top-ten capping and tie order, mean/median/p95 (hand-computed 80.8), unique queries, empty data as unavailable, daily activity, histogram counts, the specification's document-frequency example, index updates, sample-corpus vocabulary, exact power-law recovery (s = 1.2, R² = 1), degenerate fits, period resolution, report JSON and exports, PNG generation without pyplot |
| `tests/backend/test_analytics_api.py` | 10 | Figures equal to the searches made, cache refresh on new events and on corpus upload, document-frequency paging/sorting/validation, private attachment terms absent from every endpoint and export, period validation, custom inclusive range, charts and CSV content, benchmark/usage separation, Member refusal, overview consistency |
| `tests/e2e/specs/telemetry.spec.js` | 1 | One event per submission; none for paging, sorting, filters, reloads, or with collection off |
| `tests/e2e/specs/analytics.spec.js` | 3 | Benchmark collection, figures, chart images, period filters, custom range, refresh, df sorting/filtering/paging, CSV and PNG downloads, clear filters; Member refusal (page and API), Owner navigation, keyboard, dark and OLED themes; 390 px layout |

Changed tests: `admin.spec.js` now expects the honest empty state of Search analytics (collection off,
zero searches, only the index figure) instead of the old "No analytics data yet" page;
`responsive-a11y.spec.js` adds `/admin/analytics`, the benchmark view, `/settings/privacy` and
`/owner/platform` to the overflow and axe checks; `screenshots.spec.js` collects a benchmark trace
before photographing Search analytics. No assertion was removed or weakened. The 160 earlier
backend tests and 58 earlier browser tests pass unchanged.

Defects found while integrating:

- **History state was erased on every URL update.** `updateQuery` replaced the history entry's state
  with `{}`, so a reload could not know it was the same submission. Fixed: replacing keeps the state.
- **A NaN latency was reported as a missing field.** pandas treats NaN as missing; rejected lines are
  now classified from the original JSON, so a NaN measurement is reported as `invalid_latency`.
- No defect was found in retrieval, ranking or snippet generation.

Environment: Python 3.14.4 (Linux, WSL2) and 3.14.7 (Windows 11) · pandas 3.1.1 · matplotlib 3.11.2 ·
numpy 2.5.5 · Node 24.21 · Playwright 1.65.1 · Chromium headless · axe-core 4.14. All tests use synthetic
accounts, temporary data folders and a copied corpus.

## Earlier run: ranked retrieval (2026-11-24 UTC)

Recorded against `feature/search-experience`, which includes `feature/ranked-retrieval`.

| Suite | Command | Result |
|---|---|---|
| Backend (unittest, standard library) | `python -m unittest discover -s tests/backend -t .` | **160/160 passed**, 0 skipped (37.0s) |
| Backend on native Windows (Python 3.14.7) | `py -m unittest discover -s tests/backend -t .` | **159 passed, 1 skipped** (the skip is a Unix-only file-permission test) |
| Start-up smoke test (Linux and native Windows) | `python scripts/smoke_test.py` | **Passed** on both: server start, sign-in, ranked search, second-instance refusal |
| Browser (Playwright, Chromium) | `cd tests/e2e && npx playwright test` | **59/59 passed**, 0 failed, 0 flaky (9.2m, 1 worker) |
| `feature/ranked-retrieval` from a fresh clone | backend suite and smoke test | **144/144 passed**; smoke test passed |

Previous baseline: 117 backend and 55 browser tests. Assertions changed on purpose because behaviour
changed: results now carry a score (the old "no score field" check now checks that the score equals
the sum of its term frequencies); the method text describes ranking; the admin index is built
automatically, so the test expects it to be current after an upload instead of "not initialised";
three browser checks follow the new *Any term* default. No assertion was removed or weakened.

Environment: Python 3.14.4 (Linux) and 3.14.7 (Windows) · Node 24.21 · Playwright 1.65.1 · Chromium
headless · Linux (WSL2) · axe-core 4.14 (WCAG 2.0/2.1 A and AA; serious and critical impacts fail).
All tests use synthetic `@virelix.test` / `@example.test` accounts, temporary data folders and a
copied corpus; none touch `data/` or a running instance.

### Backend tests by module

| Module | Passed | Covers |
|---|---:|---|
| `tests/backend/test_api_auth.py` | 14 | Registration, verification, sign-in, sessions, password reset |
| `tests/backend/test_api_roles.py` | 9 | Member, Admin and Owner permissions |
| `tests/backend/test_api_workspace.py` | 15 | Search history, saved items, collections, attachments, admin corpus |
| `tests/backend/test_datadir_lock.py` | 6 | One server per data folder, crash recovery |
| `tests/backend/test_governance_security.py` | 24 | Owner designation, invitations, security headers, terminology |
| `tests/backend/test_index.py` | 10 | Index build, statistics, persistence, validation, headerless titles |
| `tests/backend/test_loader.py` | 14 | Corpus discovery, decoding, metadata, stable IDs |
| `tests/backend/test_preprocess.py` | 16 | Normalisation and tokenisation |
| `tests/backend/test_search_api.py` | 13 | Ranked API results, modes, validation, pagination, overview, private-index isolation |
| `tests/backend/test_search_engine.py` | 24 | Query parsing, hand-counted ranking, phrases, posting-list evidence, index lifecycle |
| `tests/backend/test_snippets.py` | 15 | Offset tokenizer parity, snippet windows, boundaries, ellipses, phrases, fallback |

#### Hand-counted ranking fixture

| Document | Text | python | programming | Score | Any term | All terms |
|---|---|---:|---:|---:|---|---|
| A | Python Python Python programming programming | 3 | 2 | **5** | 1st | 1st |
| B | Python programming | 1 | 1 | **2** | 2nd | 2nd |
| C | Python search | 1 | 0 | **1** | 3rd | excluded |

The same fixture is checked through the HTTP API (`test_search_api.py`). Repeating a query word
(`python python python`) gives the same scores as `python`.

### Evidence that retrieval uses postings

`PostingRetrievalEvidenceTests` wraps the index's postings in a recorder and makes tokenising any
document text raise an error. A phrase search still returns the right document, and the recorder
shows that only the two query terms' posting lists were read.

### Measured timings (local, 31 documents, 2,073 terms)

| Operation | Median |
|---|---:|
| Build the shared index | 16.7 ms |
| Retrieve and rank, *Any term* (5 two- and three-word queries × 200) | 0.040 ms (p95 0.087 ms) |
| Retrieve and rank, *All terms* | 0.009 ms (p95 0.031 ms) |
| Retrieve and rank, *Exact phrase* | 0.008 ms (p95 0.035 ms) |

These are spot measurements on one machine, not a benchmark; formal performance measurement is
planned for Week 4. Each search response reports its own `response_time_ms`.

### Browser tests

| Spec | Test | Time |
|---|---|---:|
| `admin.spec.js` | Administration › analytics, quality and system pages are truthful | 3.8s |
| `admin.spec.js` | Administration › bulk selection exposes selected-item actions | 3.9s |
| `admin.spec.js` | Administration › document index: rebuild, inspect vocabulary and postings | 4.3s |
| `admin.spec.js` | Administration › global documents: upload, filter, preview, remove | 4.7s |
| `admin.spec.js` | Administration › overview shows real corpus figures and working shortcuts | 2.8s |
| `auth.spec.js` | Authentication › a used verification link is rejected | 1.2s |
| `auth.spec.js` | Authentication › forgot password → reset link → sign in with the new password | 6.7s |
| `auth.spec.js` | Authentication › password visibility toggle | 1.2s |
| `auth.spec.js` | Authentication › register → verify by emailed link → sign in → sign out | 4.5s |
| `auth.spec.js` | Authentication › registration validates input and never offers a role choice | 1.2s |
| `auth.spec.js` | Authentication › unauthenticated visitors are sent to sign-in with a return path | 842ms |
| `auth.spec.js` | Authentication › wrong password shows a generic error | 1.5s |
| `professional.spec.js` | Appearance defaults › first-time visitors and new accounts get the light theme, even on a dark OS | 3.3s |
| `professional.spec.js` | Developer mailbox › is not linked from the application | 1.7s |
| `professional.spec.js` | Developer mailbox › requires the console key; the key never stays in the address bar | 1.1s |
| `professional.spec.js` | Injection safety › highlighting never breaks HTML entities or emits markup from text | 520ms |
| `professional.spec.js` | Injection safety › notification and return links only accept same-origin paths | 2.2s |
| `professional.spec.js` | Injection safety › stored and reflected HTML is rendered as text and never executes | 4.2s |
| `professional.spec.js` | Live privilege changes › removing Admin access updates the open session immediately | 8.4s |
| `professional.spec.js` | Role-based interfaces and product language › admin and owner: correct navigation groups and professional copy | 36.8s |
| `professional.spec.js` | Role-based interfaces and product language › member: personal workspace only, and professional copy everywhere | 27.7s |
| `professional.spec.js` | Role-based interfaces and product language › public pages contain no academic schedule language | 8.0s |
| `ranked.spec.js` | Ranked search results › attachment text is rendered as text, never as markup | 3.1s |
| `ranked.spec.js` | Ranked search results › full ranked set is paginated and re-sorted, not just the visible page | 4.9s |
| `ranked.spec.js` | Ranked search results › scores are shown, explained, ordered and equal to the per-term counts | 3.6s |
| `ranked.spec.js` | Ranked search results › snippets highlight the matched words around where they occur | 3.9s |
| `responsive-a11y.spec.js` | Accessibility › auth pages pass axe | 6.5s |
| `responsive-a11y.spec.js` | Accessibility › keyboard: skip link, slash shortcut and dialog focus return | 4.1s |
| `responsive-a11y.spec.js` | Accessibility › no serious axe violations on key pages (dark) | 24.5s |
| `responsive-a11y.spec.js` | Accessibility › no serious axe violations on key pages (light) | 25.2s |
| `responsive-a11y.spec.js` | Responsive layouts › filter panel becomes a bottom sheet on phones | 3.2s |
| `responsive-a11y.spec.js` | Responsive layouts › long unbroken user text never widens the page on a 320px phone | 9.5s |
| `responsive-a11y.spec.js` | Responsive layouts › mobile navigation drawer opens, navigates and closes | 3.5s |
| `responsive-a11y.spec.js` | Responsive layouts › no horizontal overflow at 1024px | 19.5s |
| `responsive-a11y.spec.js` | Responsive layouts › no horizontal overflow at 1440px | 19.3s |
| `responsive-a11y.spec.js` | Responsive layouts › no horizontal overflow at 1920px | 19.6s |
| `responsive-a11y.spec.js` | Responsive layouts › no horizontal overflow at 320px | 18.5s |
| `responsive-a11y.spec.js` | Responsive layouts › no horizontal overflow at 390px | 19.0s |
| `responsive-a11y.spec.js` | Responsive layouts › no horizontal overflow at 768px | 19.4s |
| `roles.spec.js` | Roles and governance › admins can suspend and reactivate a member; suspension ends the member's session | 9.7s |
| `roles.spec.js` | Roles and governance › members see no administration navigation and are refused admin pages | 2.4s |
| `roles.spec.js` | Roles and governance › owner invites an admin; invitation is email-bound, single-use and revocable | 15.0s |
| `roles.spec.js` | Roles and governance › revoked invitations stop working; resend issues a new link | 9.3s |
| `roles.spec.js` | Roles and governance › the OWNER_EMAIL account becomes Owner after verification | 1.6s |
| `screenshots.spec.js` | documentation screenshots | 1.3m |
| `search.spec.js` | Search workspace › category tabs: extractive overview with references, unavailable sources stated honestly | 4.1s |
| `search.spec.js` | Search workspace › empty, invalid and no-result queries are handled | 3.9s |
| `search.spec.js` | Search workspace › floating filter panel: focus, escape, apply, persistence and reset | 4.9s |
| `search.spec.js` | Search workspace › home has no category tabs; submitting a query opens results with tabs | 2.7s |
| `search.spec.js` | Search workspace › missing documents show a clear state | 2.3s |
| `search.spec.js` | Search workspace › save, collect, view document, refine and history | 12.3s |
| `search.spec.js` | Search workspace › sorting and pagination work over real results | 3.8s |
| `workspace.spec.js` | Personal workspace and settings › account: profile update, password change validation, history toggle | 5.4s |
| `workspace.spec.js` | Personal workspace and settings › appearance preferences apply immediately and persist | 7.5s |
| `workspace.spec.js` | Personal workspace and settings › attachments are invisible to other members | 4.6s |
| `workspace.spec.js` | Personal workspace and settings › collections: create, rename, duplicate names, delete with confirmation | 8.6s |
| `workspace.spec.js` | Personal workspace and settings › notifications show truthful in-app state | 1.9s |
| `workspace.spec.js` | Personal workspace and settings › private attachments: validate, attach, search privately, view, remove | 3.9s |
| `workspace.spec.js` | Personal workspace and settings › unavailable entry points explain themselves | 3.4s |

### Defects found and fixed in this pass

- **Titles from a document's first line were indexed twice.** A document without a metadata header takes its title from its first line, which is also part of the body, so those words had double term frequencies. Fixed in `index.indexable_text`.
- **Short snippets near the end of a document.** When the match was in the last sentence, the snippet could be under 160 characters. It now extends backwards to an earlier sentence.
- **Dark-theme contrast** of the new per-term counts failed axe; they now use the term text colour.
- **A test left a child process pipe open**, producing a `ResourceWarning` on Windows (`test_datadir_lock.py`).
- **Browser test races in the new spec**: reading result lists before they rendered. The reads now wait for results first.

### Cross-platform verification

- **Windows (native):** the full backend suite and `scripts/smoke_test.py` ran on Windows Python 3.14.7. The smoke test starts `run.py`, checks pages, assets and the `/data/…` 404, signs a synthetic account in, runs a ranked search, and confirms that a second instance on the same data folder is refused while the first keeps running.
- **Linux:** full backend and browser suites ran (WSL2 Ubuntu, Python 3.14.4).
- **macOS:** the backend suite passes in GitHub Actions on `macos-latest`. It hasn't been tested interactively on a Mac.
- **Continuous integration:** `.github/workflows/ci.yml` (replacing `tests.yml`) runs on every pull request and every push to `master`: backend tests and the smoke test on Ubuntu (Python 3.11 and 3.13), Windows and macOS, and the browser suite on Ubuntu. Earlier `tests.yml` run 45334933998 (commit `795d9fa`) passed all four of its jobs.
- **CI-found test races, fixed in `795d9fa`:** the first CI run exposed two browser tests that only passed on slower machines. One pressed the skip link before the app had rendered; the other's "Suspended" check also matched the member's own name. Both are fixed and repeat-tested.
- **Fixed:** the data-folder check called `os.kill(pid, 0)`, which on Windows *terminates* the process instead of probing it. It's now an OS-level file lock (`msvcrt.locking` on Windows, `fcntl.flock` elsewhere) that the OS releases if the server crashes (`test_datadir_lock.py`).

## Not covered by automation

- Real email delivery: none exists; the development mailbox is exercised instead.
- Browsers other than Chromium.
- Formal load and performance testing (the benchmark traces are spot measurements on one machine).
- Manual screen-reader passes (automated axe checks and keyboard tests only).
