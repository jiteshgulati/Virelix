# Virelix engineering audit

This is the engineering record for the Virelix codebase: decisions, measurements, verification evidence
and open issues, most recent first. Measured figures belong to the tree and date of the pass that
recorded them; they are not re-measured by later passes unless a later section says so.

- **Repository rationalization (2026-12-05):** documentation and repository organisation only. The
  application was not changed.
- **Part A:** repository rationalization and performance pass (2026-12-03).
- **Part B:** behaviour-preserving refinement audit (2026-12-03, earlier that day), summarised.
- **Part C:** the first codebase cleanup audit, summarised.

The complete original texts of Parts B and C, including every table and command, were never committed.
They are kept outside the repository with the local verification archive (`analysis/output/`, which is
Git-ignored). Section references (§) inside a part refer to that part's own numbering.

## Repository rationalization (2026-12-05)

Scope: documentation and repository organisation. No backend, frontend, corpus or configuration file
changed. Production files were compared by SHA-256 before and after, and all match.

- **Consolidated and removed:**
  - The six weekly checklists and handoffs. Their requirement-to-evidence mapping now lives in
    [architecture.md §13](architecture.md#13-academic-requirements-and-evidence). The limitations that
    are still true are in [§14](architecture.md#14-known-limitations); superseded ones, such as "stop
    words kept", were not carried over.
  - The search-quality pull-request draft. Its results are in [search-quality.md](search-quality.md).
  - The frontend migration report. Its lasting design differences are in
    [design-system.md](design-system.md).
  - Parts B and C of this audit, now summarised below.
- **Screenshots.** `docs/screenshots/` held images from 2026-11-28 that showed the interface before the
  redesign. They were regenerated, unchanged in method, by the existing `screenshots.spec.js` against
  the current code with synthetic accounts.
- **Kept with a stated purpose:** every other document, all tests, evaluation datasets, scripts and the
  curated benchmark output in `docs/analytics/`.
- **Local-only, never distributed:** the design handoff prototype (`design-reference/`, local Git
  exclude), runtime data, `.env`, generated output and caches.

Verification results are in [test-results.md](test-results.md).

## Part A — Repository rationalization and performance pass (2026-12-03)

### A1. Summary and overall assessment

**Overall assessment: CONTINUE — WITH LIMITATIONS.** The safe changes are complete and verified. The
limitations listed in §A11 remain, so this pass does not claim complete release readiness. Nothing was
committed, pushed, merged or deployed.

What changed, in order of effect:

- **Search requests are faster.** Snippet offsets for each loaded document are now computed once instead
  of on every request. HTTP search median fell from 6.06 ms to 3.50 ms and p95 from 17.3 ms to 4.4 ms.
  AI evidence preparation got faster for the same reason. Rankings, scores, snippets and provider payloads
  are byte-identical.
- **Pages load with less data.** CSS, JavaScript and SVG are gzip-encoded, and unchanged assets are
  revalidated with `304 Not Modified`. A cold home page transfers 62% less (671 → 253 KiB) and a reload
  96% less (671 → 28 KiB).
- **The application starts sooner.** `modulepreload` hints fetch the entry module graph in parallel, and the
  redundant second session read is gone (38 → 37 requests). On the constrained profile, first contentful
  paint fell from 4.0 s to 1.8 s cold and from 3.9 s to 1.1 s warm. On desktop it fell from 248 ms to
  120 ms on a warm reload.
- **Voice recording starts sooner.** The audio worklet loads while the microphone opens. Click-to-recording
  fell from 31 ms to 23 ms on desktop and from 87 ms to 59 ms constrained. The audio format and encoder are
  untouched.
- **The audit reports are consolidated.** The three overlapping audit documents are now one. The README,
  architecture and release-readiness documents now match the verified state, including the fact that the
  public deployment's API was unavailable.

No source file was deleted and no directory was moved. No dependency, provider, model, font, colour,
layout or design element changed. Living Silk was not touched.

### A2. Baseline

| Item | Value |
| --- | --- |
| Branch and base commit | `refactor/codebase-cleanup` at `c1998a96d7ed61488cc694bc487bace57aa295f6` |
| Baseline working tree | Tree `6cd7f72c`. It includes the earlier uncommitted work and the Part B refinements. |
| Change set of this pass | Code verified as tree `f7f09042`. Every code, test and frontend file in the final working tree is identical to that tree. Only documentation and the release manifest changed after verification. |
| How the baseline was protected | The tree object was recorded with a temporary Git index and extracted with `git archive`. The real index, staged state and stash were never touched. |
| Baseline evidence | The earlier refinement pass verified tree `6cd7f72c` that same day (see Part B). This pass measured it again where a comparison needed fresh numbers. |
| Runtime data and credentials | `data/` and `.env` were not read for testing. Every run used temporary data folders. The `data/` content digest is unchanged (§A8). |

### A3. Repository rationalization

**Inventory.** The repository holds 311 tracked and untracked source files, excluding ignored paths.

| Area | Files | Classification |
| --- | --- | --- |
| `backend/` | 35 Python modules | Essential application source |
| `frontend/` | 37 ES modules, 2 stylesheets, `index.html`, brand SVGs, vendored Bootstrap, 2 font families with licences | Essential application source |
| `corpus/` | 31 sample documents and `inventory.json`, plus one untracked supplemental document | Application data. The supplemental document is deliberately left out of the release. |
| `evaluation/` | Frozen relevance datasets | Required evaluation evidence |
| `analysis/` | pandas and matplotlib analysis | Essential (Search Analytics and Search Quality) |
| `scripts/` | Smoke test, Search Quality, benchmark trace, packaging, corpus inventory, owner recovery, AI smoke test, release manifest | Development, testing and release infrastructure |
| `tests/` | 24 backend modules and 19 Playwright specs, plus fixtures | Testing infrastructure |
| `docs/` | Technical documentation, academic checklists and handoffs, curated analytics examples, 34 screenshots | Public documentation and academic evidence |
| Root | `run.py`, `README.md`, `CONTRIBUTING.md`, `THIRD_PARTY_NOTICES.md`, requirements files, `.env.example`, `.gitignore`, the CI workflow | Configuration and startup |
| Ignored | `data/`, `.env`, `dist/`, `analysis/output/`, `__pycache__/`, `.ruff_cache/`, `node_modules/`, `design-reference/` (local Git exclude) | Local-only, generated or sensitive. These are never packaged. |

**Structure.** The existing layout already separates these areas:

- entry point;
- backend services;
- search engine;
- telemetry;
- frontend;
- corpus;
- evaluation;
- analysis;
- tests;
- scripts;
- documentation.

It matches the brief's reference layout, so no directory was moved. Moving files would have produced a
large diff, changed import paths, and broken links in historical documents, with no engineering benefit.

**Source files.** No source file was removed, and none is obsolete:

- Every JavaScript module is either statically imported, loaded by route name (all 32 views), or loaded by
  URL (`main.js`, `boot-theme.js` and the audio worklet).
- Every brand asset is referenced.
- vulture finds no unused Python modules.
- Every script has a documented purpose.

**Documentation.**

| Change | Files | Justification |
| --- | --- | --- |
| Merged | `docs/codebase-audit.md` and `docs/codebase-refinement-audit.md` into this document (Parts B and C) | Two overlapping audit reports already existed, and this pass would have added a third. Their content was kept word for word (summarised on 2026-12-05), and copies of the originals are in `analysis/output/codebase-refinement/doc-backups/`. Both files were untracked, so neither appears in Git history. |
| Corrected | `README.md` | The README presented the public hostname as the application URL. A read-only check on 2026-12-03 found the API routes still return 404, so it now says the hosted application is not usable yet. Other updates: the module list in the architecture section, the platform-support table (native Windows browser verification), the project structure (`evaluation/`, all scripts), and a new documentation index. |
| Corrected | `docs/architecture.md`, `docs/release-readiness.md` | Deployment wording now matches the observed state. Added static-asset caching, compression and module preloading. Labelled the historical 2026-11-30 verification table. |
| Extended | `docs/test-results.md` | Added this pass's verified results as a new dated section. No separate results file was created. |
| Retained | Week checklists and handoffs, team responsibilities, design system, frontend migration report, search-quality and analytics reports, demonstration script | These are academic deliverables or the only source of their information. |
| Retained (STOP; removed on 2026-12-05) | `docs/search-quality-pr.md` | A pull-request draft. The PR it describes might not be open yet, so removing the file could lose the authors' text. Recommendation: delete it after the PR is opened. |

### A4. Source-code changes

| File | Problem found | Change | Preservation evidence |
| --- | --- | --- | --- |
| `backend/search/snippets.py`, `backend/services/search.py`, `backend/services/intelligence.py` | Profiling 200 authenticated searches showed about 82% of request time in `tokenize_with_offsets`. Each result's whole document was re-tokenized on every request, and most corpus text takes the slower non-ASCII path. The AI evidence path tokenized every document twice. | `document_tokens(doc)` computes the offsets once per loaded document text and stores them on the document object itself. They are recomputed if the text object is replaced. `make_snippet` accepts the precomputed tokens. | The 281-probe retrieval dump is byte-identical. It covers snippets, scores, order and term frequencies. Provider request bodies are byte-identical. Private documents remain in their owner's per-user index; no shared cache was introduced. |
| `backend/server.py` | Static assets had no validator, so every load downloaded all 38 requests (about 670 KiB) again. Text assets were sent uncompressed. | Assets get a weak `ETag` from size and modification time; a matching `If-None-Match` receives 304 with no body. Text assets are gzip-encoded when the client accepts gzip; compressed bytes are cached per file version, with `Vary: Accept-Encoding`. | `Cache-Control` values are unchanged. The HTML document never gets a validator or encoding, because it can carry a per-response nonce. 404, 405, traversal and allow-list behaviour are unchanged. Covered by 12 new contract tests. Decoded bytes are identical. |
| `frontend/index.html`, `tests/backend/test_frontend_entry.py` | The 12-module static import graph of `main.js` was fetched one import level at a time. | Added `modulepreload` hints for exactly that graph. A new test recomputes the graph from source and fails if the list drifts. | Module execution order is still defined by the import graph. The CSP still allows the preloads (`script-src 'self'`). The visual comparison is in §A6. |
| `frontend/assets/js/core/api.js`, `frontend/assets/js/components/shell.js` | Every full page load read `/api/auth/session` twice: once at boot, then again on the shell's first navigation refresh. | `sessionAge()` records when the session was last read. The navigation refresh is skipped when that read is under 15 seconds old. The 15-second throttle, the 403 handler and the back/forward cache resync are unchanged. | Requests per page load fell from 38 to 37. The browser suite, including role-change and session-bootstrap tests, passes. |
| `frontend/assets/js/components/voice.js` | The capture worklet started loading only after the microphone permission and device start-up had finished. | The worklet loads while the microphone opens. Errors are handled exactly as before. | Recording format, sample rate, channel count, encoding, the 20-second limit, consent text, cancellation and track release are unchanged. `toWav` is untouched, so the bytes sent for identical input are identical. |

### A5. Performance comparison

All figures are medians, with p95 where shown, and before → after. Before is baseline tree `6cd7f72c`;
after is the final tree. Both were measured back to back on the same machine, under WSL2 with headless
Chromium (Playwright 1.65.1), on temporary data. "Constrained" means Chrome DevTools Protocol emulation:
4× CPU slowdown, 150 ms latency, 1.6 Mbit/s down and 750 kbit/s up. It is emulation, not a real device.

**Backend: search request latency.** `perf.py` starts each tree on a fresh temporary data folder, signs in a
synthetic account and times 100 searches per run. There were 5 runs per tree, alternating the order.

| Measure | Before | After | Change |
| --- | ---: | ---: | ---: |
| HTTP search, median | 6.06 ms | 3.50 ms | −42% |
| HTTP search, p95 | 17.31 ms | 4.45 ms | −74% |
| Engine-reported `response_time_ms`, median | 3.75 ms | 1.28 ms | −66% |
| Ready to serve `/api/health` | 0.245 s | 0.225 s | within noise |
| Resident memory after 100 searches | 53,880 KB | 54,016 KB | +136 KB (the per-document token memo) |

Under cProfile, the median time spent inside `App.handle` for a search fell from 9.99 ms to 3.49 ms, and the
p95 from 17.5 ms to 5.24 ms.

**Backend: application-side AI time.** The provider transport was replaced by an in-process stub, so these
figures measure only Virelix's own work. That work is evidence retrieval and prompt assembly before the
call, then validation and the response after it. The figures are 40 requests per endpoint, measured after
warm-up.

| Endpoint | Before the provider call | After the provider returns | Total (median / p95) |
| --- | --- | --- | --- |
| `POST /api/ai/overview` | 4.94 → 2.80 ms | 0.85 → 0.76 ms | 5.89 / 7.17 → 3.68 / 4.50 ms |
| `POST /api/ai/answers` | 5.17 → 2.85 ms | 0.80 → 0.70 ms | 6.06 / 7.43 → 3.65 / 4.75 ms |

The request body sent to the provider was compared by SHA-256 for every question and is byte-identical
before and after. The same evidence, excerpts and citation labels are sent, so answer quality and citation
handling cannot have changed through this path.

No live provider call was made in this pass, so provider-side time was not re-measured. The one bounded
live check from the earlier pass is in Part B. Provider time, which is network and inference, dominates
end-to-end AI latency by orders of magnitude over the application-side time above.

**Frontend.** Each metric is the median of 9 runs, with p95 in brackets. Both trees ran back to back on a
quiet machine (load average about 1).

| Scenario and metric | Desktop before | Desktop after | Constrained before | Constrained after |
| --- | ---: | ---: | ---: | ---: |
| Home, cold: first contentful paint | 304 (372) ms | 292 (340) ms | 3,996 (4,180) ms | 1,804 (1,828) ms |
| Home, cold: largest contentful paint | 528 (640) ms | 484 (604) ms | 5,084 (5,568) ms | 2,660 (2,796) ms |
| Home, cold: bytes transferred | 670.7 KiB | 253.2 KiB | 674.3 KiB | 256.8 KiB |
| Home, cold: requests | 38 | 37 | 38 | 37 |
| Home, warm reload: first contentful paint | 248 (300) ms | 120 (136) ms | 3,916 (4,028) ms | 1,116 (1,148) ms |
| Home, warm reload: bytes transferred | 670.7 KiB | 28.4 KiB | 674.3 KiB | 32.0 KiB |
| Search page, cold: first result visible | 499 (617) ms | 483 (504) ms | 5,284 (5,479) ms | 2,542 (2,615) ms |
| Home, cold: long-task total | 0 (124) ms | 0 (144) ms | 498 (1,341) ms | 429 (591) ms |
| `/api/auth/session` reads per page load | 2 | 1 | 2 | 1 |
| Voice: click to recording state | 31.4 (72.6) ms | 23.1 (61.9) ms | 86.7 (179.2) ms | 59.4 (98.3) ms |
| Voice: WAV encoding of 3 s | 12.2 ms | 11.5 ms | 52.7 ms | 35.1 ms |
| Voice: upload size for 3 s | 94.1 KiB | 94.7 KiB | 94.7 KiB | 94.7 KiB |
| Living Silk, idle: main-thread task time per second | 186 ms | 159 ms | 699 ms | 644 ms |
| Living Silk, pointer active: task time per second | 475 ms | 427 ms | 995 ms | 995 ms |

How to read the table:

- **Transfer.** Cold transfer falls by about 62% because CSS and JavaScript are now gzip-encoded. A warm
  reload transfers about 96% less, because unchanged assets are answered with `304 Not Modified`.
- **Constrained profile.** The cold first paint more than halves there, because both bandwidth and
  round trips are the bottleneck.
- **Voice.** The encoding code is unchanged, so the encoding and upload-size differences are run-to-run
  noise. The recording fixture is a fake device, so upload size varies by a few hundred bytes with capture
  timing.
- **Living Silk.** The Silk code is unchanged and its differences are also noise. Under 4× CPU emulation in
  headless Chromium (software canvas), active Silk occupies the main thread almost completely, both before
  and after. This was not changed, because the artwork is frozen (§A10). It is listed as a limitation in
  §A11.
- **An earlier, discarded run.** A first after-run of this tree overlapped other work on the machine. It
  showed higher long-task and Silk figures across all scenarios, including the ones gzip cannot affect, such
  as voice encoding and Silk. The pair was therefore rerun on a quiet machine, and the rerun is what the
  table reports. Both raw files are kept with the artifacts (`fperf-opt2-loaded.json`).

### A6. Cross-device verification

**Coverage.** The deterministic capture renders 348 screenshots per tree.

- **Viewports.** 108 captures, at 1920, 1440, 1280, 1024, 768, 430, 390, 360 and 320 px wide. Each width
  shows home, search, document, settings, administration and sign-in, in light and dark themes.
- **Every application page.** 190 captures in light, dark, OLED and system-resolved themes.
- **Unauthenticated pages and interaction states.** These include the filter panel, account menu and focus
  rings.

Fonts, the page clock and time-bearing API fields are fixed, so the output does not depend on when the
data was created.

| Check | Result |
| --- | --- |
| Horizontal overflow (`scrollWidth − innerWidth`) at all 108 viewport captures | 0 px on every capture, before and after |
| Baseline against itself (3 captures of the same tree) | 4–6 of 348 differ, each under 15 pixels: the text caret and 1-pixel anti-aliasing |
| Baseline against final (2 captures of the final tree) | 5 and 10 of 348 differ, all of the same kind and size. Each one is absent from the other capture of the same final tree. Two captures of the final tree differ from each other on 7 of 348. |
| Admin users page, light theme | 6 pixels on the anti-aliased edge of one glyph and one rounded corner, at most 5/255 per channel. They appeared once in each final-tree capture, on one of the two light-theme variants of the page, and never in the 3 baseline captures. They all lie on Chromium's 256-pixel raster-tile seam (x = 255–257). A targeted check found that 6 loads per tree render pixel-identically. After a forced full repaint, both trees render pixel-identically to each other again, with the same 24 pixels at x ≥ 256 moved by the repaint itself. The page DOM is identical apart from random account ids. **Classification:** the anti-aliasing at that tile seam depends on how often the page was repainted, and the final tree repaints the navigation one time fewer. There is no change to typography, colour, spacing, layout or the Living Silk artwork. |
| Browser audit (27 routes: keyboard order, skip link, focus return, Escape handling, refinement history, themes, escaping of user text) | Identical results on both trees; 0 console errors and 0 page errors |
| Constrained device emulation (4× CPU, 150 ms, 1.6 Mbit/s) | See §A5. Every load metric improves; the Silk and voice code paths are unchanged. |
| Firefox 159 (Playwright build), full browser suite | **99 of 106 pass on both trees. The same 7 fail on both, so none is a regression.** Six are Firefox or harness limitations: the Chromium-only fake microphone, the unsupported `clipboard-read` permission, two Firefox page crashes inside the axe scan, 1-pixel width rounding in the Google button check, and a hover-transition timing poll. One is a pre-existing layout defect: `/owner/admins` is 343 px wide in a 320 px Firefox viewport. Chromium passes the same check. See §A10 and §A11. |
| Google Chrome, native Windows | **105 passed, 1 failed** in the full run. The failure is a pre-existing race in `google-auth.spec.js:311`: `page.goto` is called while the sign-out navigation is still in flight. Run alone 8 times, the baseline tree fails 2 of 8 with the identical `net::ERR_ABORTED`, and this tree passes 8 of 8. |

### A7. Search-engine integrity

No code that tokenizes queries, filters stop words, selects candidates, matches phrases or computes scores
was changed. Inside `backend/search/`, only `snippets.py` was changed, and only to accept precomputed
offsets. The score is still the sum of the indexed occurrences of the distinct effective scoring terms.

| Check | Before | After |
| --- | --- | --- |
| 281-probe retrieval dump (results, order, scores, term frequencies, snippets, phrases, refinement, stop-word-only queries) | SHA-256 `43e171fdf63f736c…` | Identical |
| Controlled relevance set, 38 queries: per-query metrics | P@5 0.200, R@5 0.977, MRR 0.954 | Byte-identical CSV |
| Controlled and natural-questions sets: ranked results and summaries | — | Identical apart from the run id, timestamp and source hash |
| Index against linear-scan benchmark | 380 equivalent retrieval pairs | 380 equivalent retrieval pairs |
| AI evidence payloads (4 questions, 2 endpoints) | — | Byte-identical |

The snippet memo is stored on each loaded document object, so it lives exactly as long as that document.
A private attachment's memo stays inside its owner's per-user index; there is no process-wide cache that
could carry text between accounts. The memo is recomputed if a document's text is replaced.

### A8. Test results

| Suite | Environment | Before | After |
| --- | --- | --- | --- |
| Backend tests | WSL2, Python 3.14.7 | 300/300 (Part B) | **314/314** (12 new HTTP contract tests, 2 new entry-point tests) |
| Backend tests | Native Windows, Python 3.11 | 300, OK, 1 skipped (Part B) | **314 run, OK, 1 skipped** (the Unix-only permission test) |
| Browser suite, Chromium | WSL2 | 106/106 (Part B, after reruns) | **106/106 on the first run** |
| Browser suite, Google Chrome | Native Windows | 106/106 (Part B) | **105 passed, 1 failed** in the full run. The failure is a pre-existing race in `google-auth.spec.js:311`: `page.goto` is called while the sign-out navigation is still in flight. Run alone 8 times, the baseline tree fails 2 of 8 with the identical `net::ERR_ABORTED`, and this tree passes 8 of 8. |
| Browser suite, Firefox 159 | WSL2 | 99 passed, 7 failed | 99 passed, the same 7 failed (pre-existing; §A6) |
| Smoke test | WSL2 and native Windows | Passed | **Passed on both** |
| Security probe (14 checks) | WSL2 | 14/14 | **14/14**, identical report |
| Relevance evaluation | WSL2 and native Windows | — | Per-query metrics byte-identical across trees and platforms |
| Visual regression (348 captures) and browser audit (27 routes) | WSL2 | — | No design differences (§A6) |
| Clean package | WSL2 | — | **302 files**; no `.env`, `data/`, keys or generated output; 314/314 backend tests and the smoke test pass from the extracted package |

**Data protection.**

- The real `data/` folder was never used: every server ran on a temporary data folder and a copy of the
  corpus.
- The `data/` content digest was checked again at the end (see the final status below).
- `.env` was not read by any test.
- No credentials, tokens or personal data appear in this report or in the artifacts.

### A9. GitHub readiness

| Check | Result |
| --- | --- |
| Secrets in tracked and untracked files | No Groq, Google OAuth client-secret, GitHub token, AWS key, Slack token or private-key patterns found |
| Secrets in history | The same patterns were searched in every line added by every commit: 0 matches. No `.env`, key or credential file was ever added, except `.env.example`. |
| `.env.example` | Contains placeholders only. `OWNER_EMAIL` is an `example.com` address. |
| `.gitignore` | Covers runtime data (except `data/.gitkeep`), `.env*` except the template, keys, Python caches, `node_modules`, test outputs, logs, generated analysis output and local assistant or editor state |
| CI | Backend on Ubuntu (Python 3.11 and 3.13), Windows (3.13) and macOS (3.13): tests, smoke test, benchmark trace and dataset validation. A separate Playwright Chromium job runs the full browser suite and keeps traces on failure. |
| Review routing | `.github/CODEOWNERS` and a pull-request template are present |
| Release package | `scripts/package_source.py` builds from the reviewed manifest `scripts/release-files.txt` (updated in this pass). It never includes `.env`, `data/`, `dist/` or generated output. See §A8 for the clean-package check. |
| Licence | **None chosen.** The README says so ("all rights are reserved by the authors"). Choosing a licence is the authors' decision, so no file was added. |
| Security policy | There is no `SECURITY.md`. Recommended before the repository is made public. |
| Commits | None made by this pass. The branch still has the earlier uncommitted work from the refactor (see the final status in §A8). |

### A10. Continue-or-stop decision register

| Component | Proposed change | Risk | Decision | Justification and evidence | Outcome |
| --- | --- | --- | --- | --- | --- |
| Snippet tokenization | Compute document offsets once | Low | CONTINUE | Measured hotspot; identical retrieval dump and provider payloads | Implemented |
| Static assets | `ETag` and 304 | Low | CONTINUE | Measured re-download of every asset; contract tests; `Cache-Control` unchanged | Implemented |
| Static assets | gzip for text assets | Medium | CONTINUE | Cold transfer cut by about 62%; byte-identical after decoding; negotiation and caching tests | Implemented |
| Module loading | `modulepreload` for the entry graph | Low | CONTINUE | Removes import-level round trips; a test keeps the list in step with the source | Implemented |
| Session bootstrap | Skip the redundant session read | Low | CONTINUE | Measured duplicate request; refresh rules unchanged | Implemented |
| Voice start-up | Load the worklet in parallel with microphone start-up | Low | CONTINUE | Measured serial step; audio pipeline untouched | Implemented |
| Living Silk | Reduce idle drawing cost | High (frozen design) | STOP | Already 30 fps when idle, paused offscreen and when the tab is hidden, static under reduced motion, DPR capped at 2. Remaining cost is drawing the animation itself; reducing it would change the artwork. | Not changed. Measured in §A5. |
| Voice encoding | Change format or sample rate, or skip encoding | High | STOP | Encoding takes about 11–36 ms and the format is the provider contract. Changing it risks transcription accuracy. | Not changed |
| Provider transport | Persistent HTTPS connections to Groq | Medium–high | STOP | Would save a TLS handshake per call but requires replacing `urllib` (losing proxy support) in a security-sensitive client. Application time is about 5 ms against seconds of provider time. | Recommended for separate approval |
| AI responses | Streaming | High | STOP | Needs a new API contract and UI. Out of scope. | Not changed |
| Docs | Merge the two audit reports into this one | Low | CONTINUE | Content kept word for word, backups kept, links updated | Implemented |
| Docs | Delete `search-quality-pr.md` | Medium | STOP | It may hold the authors' text for an unopened PR | Retained. Removed on 2026-12-05 after its text was backed up and its results confirmed in `search-quality.md` |
| Repository | Move directories to match the reference layout | Medium | STOP | The layout already separates every concern; a move would add churn with no benefit | Not changed |
| Secrets | Scan history and tracked files | — | CONTINUE | No credential patterns in any commit or file; `.env` never committed | Nothing to remediate |
| Firefox layout | Fix the 23 px overflow on `/owner/admins` at 320 px in Firefox | Medium (visual) | STOP | A pre-existing defect present on the baseline; Chromium is unaffected. Fixing it changes layout CSS, which is an approved-design change outside this pass. | Reported; needs the authors' approval |
| Visual comparison | Classify the 6-pixel admin users difference | Low | CONTINUE | Traced to raster-tile-seam anti-aliasing that depends on repaint history: a forced repaint makes both trees pixel-identical, and the DOM is identical | No design change (§A6) |
| Persistence | `JsonStore` reads and per-request session and workspace writes | Medium | STOP | Changing them would alter durability and concurrency guarantees | Not changed |

### A11. Limitations

1. **No live provider calls in this pass.**
   - Groq answer latency, browser search and real transcription accuracy were not re-measured.
   - The changed AI paths send byte-identical provider requests.
   - The WAV encoder is untouched.
   - The voice start-up reordering was exercised only with Chromium's fake microphone. No physical
     microphone is available to the headless browser.
2. **No physical devices.** Phone, tablet and low-end conditions were covered by viewport emulation and
   Chrome DevTools Protocol CPU and network throttling, not by real hardware. WebKit (Safari's engine) is not
   installed here and was not tested. Firefox 159 ran the full browser suite on both trees with identical results (§A6). It found one pre-existing Firefox-only overflow on `/owner/admins` at 320 px, which was left unchanged (§A10).
3. **Living Silk under heavy CPU emulation.** With 4× CPU slowdown and a software canvas, active Silk keeps
   the main thread almost fully busy. This happens before and after this pass. Real devices draw it with GPU
   compositing, so the headless figure overstates the cost. The artwork is frozen, so no change was made.
4. **Provider transport.** Each Groq call still opens a new HTTPS connection. Reusing connections is left for
   a separate decision (§A10).
5. **Measurement environment.** All timing comparisons come from one WSL2 machine. The native Windows runs
   verify correctness, not timing.
6. **Repository policy files.** There is no `LICENSE` and no `SECURITY.md`. Both are decisions for the
   authors.
7. **Public deployment.** At the 2026-12-03 read-only check, the hostname served the frontend but returned
   404 for `/api/health` and `/login`. This pass made no deployment changes.
8. **Retained draft.** `docs/search-quality-pr.md` stays until its pull request exists. *(Removed on 2026-12-05; its text is in the local backup.)*
9. **Earlier findings.** Part B §13 item 2, the duplicate session read, is resolved by this pass. The
   earlier pass deferred it as a behaviour change. This pass made it because the brief asked for redundant
   requests to be removed, and the refresh rules themselves are unchanged. Items 1 and 3–6 remain open.
10. **Pre-existing test race.** `google-auth.spec.js` navigates to `/login` without waiting for the sign-out navigation to finish, so it can fail with `net::ERR_ABORTED` on a fast machine. That is 2 of 8 isolated runs on the baseline under native Windows Chrome. Recommended fix: wait for the `/login` URL after signing out. The test was not edited in this pass.
11. **Raster variant at a tile seam.** Six pixels on the light admin users page can differ by up to 5/255
    between the trees, depending on repaint history (§A6). This is not a design change. It is listed so
    that a future pixel comparison does not mistake it for one.

### A12. Reproduction

The harness scripts are kept outside the repository in `~/virelix-refinement/`, with copies in the ignored
`analysis/output/engineering-audit/harness/`.

```bash
# Snapshots of the working tree without touching the real index
~/virelix-refinement/snapshot.sh <name>

# Backend
python -m unittest discover -s tests/backend -t .
python scripts/smoke_test.py
python scripts/search_quality.py evaluate --out-dir <dir>
python scripts/search_quality.py evaluate --dataset evaluation/natural-questions --out-dir <dir>
python scripts/search_quality.py benchmark --out-dir <dir> --repetitions 10 --warmups 2

# Equivalence and measurement (harness)
python retrieval_dump.py <tree> <out.json>           # 281 probes; compare SHA-256
python perf.py <python> <out.json> <treeA> <treeB> 5  # start-up, memory, HTTP search latency
python ai_overhead.py <tree> <out.json> 40            # application-side AI time, provider stubbed
python security_probe.py <tree> <out.json>            # 14 security checks
RUNS=9 fperf/run_pair.sh <treeA> <treeB>              # frontend, desktop and constrained profiles
visual/run_visual_final_opt2.sh                       # screenshots, pixel comparison, browser audit

# Browser suite
cd tests/e2e && npx playwright test
```

## Part B — Behaviour-preserving refinement audit (2026-12-03, summary)

Run on `refactor/codebase-cleanup` at base commit `c1998a96`, on the working tree as found, with no commit,
stash or reset.

**Changes.** 12 files, 349 insertions and 45 deletions, of which 279 lines are tests:

- `static_target()` was extracted from the static handler.
- `_refinements()` was extracted from `h_search`.
- One shared `csv_safe()` in `backend/security.py` replaces two byte-identical copies.
- Three imports moved to module level.
- An unused `escapeText` re-export was removed from `feedback.js`.
- Two test modules were added: `test_http_contracts.py` (13 tests) and `test_csv_safety.py` (3 tests).

No source file, route, setting, asset, document or test was deleted.

**Defect fixed.** If the server failed after taking the data-folder lock, for example because the port
was in use, `serve()` kept the lock, so a retry in the same process reported the folder as in use. A
regression test fails on the baseline and passes after the fix.

| Measure | Baseline | Modified |
| --- | --- | --- |
| Backend tests, WSL (Python 3.14.7) | 284 passed | 300 passed |
| Backend tests, native Windows (Python 3.11.9) | 284, OK, 1 skipped | 300, OK, 1 skipped |
| Browser suite, WSL Chromium | 106 passed | 106 passed. Native Windows Chrome on the modified tree also passed 106/106. |
| Backend statement coverage | 87% | 88% (`server.py` 66% → 77%) |
| 281-probe retrieval dump | SHA-256 `43e171fd…` | Identical |
| Evaluation, 38 queries (P@5, R@5, MRR) | 0.200, 0.977, 0.954 | Identical |
| Evaluation, 28 queries without questions | 0.186, 1.000, 0.885 | Identical |
| Indexed against sequential retrieval | 1,140 equivalent pairs | 1,140 equivalent pairs |
| Screenshots (5 themes, 46 pages, 7 viewports) | 322 captured | 316 identical; 6 differ by 1–22 px, all within the baseline's own run-to-run noise |
| HTTP search latency, median | 11.3 ms | 11.4 ms (equivalent) |

**Security.** The 14-check probe gave identical results on both trees:

- route authorisation across 104 routes;
- workspace isolation;
- CSRF and Origin checks;
- cookie flags and server-side sign-out;
- login throttling (429 on the sixth failure) with non-revealing errors;
- hashed passwords and tokens;
- rejection of bad tokens;
- upload type, size and name checks;
- security headers;
- Owner protection.

Static serving returns 404 for traversal, `/.env`, `/index.html` and suffixes that are not allow-listed,
and 405 for other methods. No new vulnerability was found.

**Open issues recorded.**

1. `POST /api/saved/overview` reports an invalid query as `invalid_request`, where `/api/search` uses
   `invalid_query`. This is a contract change for a versioned release.
2. *(Resolved in Part A.)* The duplicate session read on page load.
3. A Bootstrap modal ignores a dismiss click made during its opening transition.
4. `search-quality.spec.js` can approach its 45 s timeout on a loaded machine.
5. The unused names `ROLES` (`services/common.py`) and `AnalyticsService.dir` remain.
6. Manual checks are still outstanding: Google account selection with a real account, delivery to a real
   inbox, live AI features, and production deployment.

## Part C — First codebase cleanup audit (summary)

Run on the same branch and base commit, from separate source snapshots with temporary data and
synthetic accounts.

**Changes.**

- Duplicated logic was consolidated:
  - the two analytics CSV responses;
  - a repeated optional-module import;
  - four collection lookups;
  - the two query serialisers;
  - the private-file upload helper;
  - identical CSS selectors;
  - repeated coordinate projection in the Living Silk renderer, with unchanged geometry and frame
    schedule.
- Three unused Python imports and one unused JavaScript import were removed.
- No file was moved or deleted, and no dependency changed. Dynamic consumers were kept: route-loaded
  views, the audio worklet loaded by URL, fonts and vendored assets.

| Measure | Before | After |
| ---: | ---: | ---: |
| Application, analysis and script source files | 113 | 113 |
| Physical source lines | 15,876 | 15,873 |
| Backend suite | 242 passed | 243 passed |
| Native Windows backend suite | 241 passed, 1 skipped | 242 passed, 1 skipped |
| Chromium browser suite | 90 passed | 90 passed |
| Controlled visual comparisons | 34 reference captures | 34 pixel-identical |

**Behaviour evidence.**

- The same 98 routes with the same methods, roles and CSRF rules.
- 152 paired HTTP probes matched, covering modes, filters, sorts, pagination, scores, excerpts and
  cross-account visibility.
- Identical 38-query evaluation (P@5 0.200, R@5 0.9769, MRR 0.9537).
- A deterministic canvas trace matched over 163 draws and 457 labels.
- Runtime data and environment digests were unchanged.

**Pre-existing behaviour kept.** Creating a collection with a missing initial document returns 404 but
leaves the empty collection behind. Changing it would alter the current transaction behaviour.
