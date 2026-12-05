# Virelix release readiness

The public hostname is [virelix.search-platform.workers.dev](https://virelix.search-platform.workers.dev/). It does not yet serve a working application. See [Public deployment](#public-deployment).

## Source distribution

From the source root, run:

```sh
python scripts/package_source.py
```

The command writes `dist/virelix-source.zip`. It uses the reviewed list in `scripts/release-files.txt`, so the archive can be rebuilt from the extracted source without Git. Review new files explicitly before adding them to the release list.

The archive includes the Python and browser source, dependency declarations and lockfile, vendored third-party notices and licenses, test suites, the prepared shared technical corpus with its attribution manifest and notices, the frozen-corpus checksum list, evaluation fixtures and documentation, and curated analytics examples. The archive excludes live environment files, runtime storage, Git metadata, installed dependencies, developer recordings, and generated working reports.

Install dependencies with `python -m pip install -r requirements.txt` and start an extracted copy with `python run.py`. The separate `virelix-release-evidence.zip` contains measured evaluation artifacts from the release corpus and synthetic benchmarks. See [Search Quality](search-quality.md) for the reproducible evaluation and benchmark commands.

The repository includes third-party license notices and has no top-level license covering the project itself. Confirm the project's distribution terms before publishing the source externally.

## Public deployment

**The public application is blocked by unavailable backend routes.** A read-only recheck on 2026-12-03 found the same state: `GET /` returned 200 with HTML, while `GET /api/health` and `GET /login` returned 404 with empty bodies. The read-only HTTPS checks on 2026-11-30 returned these responses.

| Request | Observed result |
| --- | --- |
| `GET /` | 200 with Virelix HTML served by Cloudflare. It differs from the candidate's HTML. |
| `GET /assets/js/main.js` | 200. The module matches the candidate byte for byte. |
| `GET /login` | 404 with an empty response. |
| `GET /api/health`, `/api/auth/session`, `/api/search` | 404 with empty responses. |
| `GET /api/ai/capabilities`, `/api/dev/mailbox` | 404 with empty responses. |

Chromium opened the sign-in screen from the root HTML and observed the session request fail with 404. The direct login URL also returned 404 in the browser. The public responses establish that the frontend is being served and that the necessary API routes are unavailable at that hostname. The upstream target, mounted storage, runtime variables, and live AI connection could not be verified. The repository has CI test workflows and has no Worker script, routing configuration, or deployment workflow to inspect.

The source package runs the Python HTTP server to serve both the SPA and its same-origin API. A deployment needs an API route to the Python origin that preserves the external host for the Origin check and forwards cookies and CSRF headers. Direct frontend URLs need the SPA HTML. On the origin, keep `VIRELIX_DATA_DIR` and a writable `VIRELIX_CORPUS_DIR` on durable backed-up storage and run one server per data directory. Use `VIRELIX_ENV=production`, set `VIRELIX_SECURE_COOKIES=1` for HTTPS, set `VIRELIX_PUBLIC_URL` to the URL above, and provide any provider credentials through the host's secret settings. See [Cloudflare's routing documentation](https://developers.cloudflare.com/workers/static-assets/routing/) and [Virelix's configuration guide](../README.md#configuration-env).

A local restart probe used two real `run.py` processes with the same temporary storage and a synthetic account. The verified account could sign in after restart, the collection and its first document were still present, and ranked results and scores matched. With production settings, the server emitted a Secure cookie and refused developer-mailbox access. This verifies filesystem persistence and settings locally. This was the pre-authentication-integration audit. See [authentication and transactional email](authentication.md) for the current SMTP implementation and remaining deployment requirements.

## Focused corrections and review

- Collection creation and its optional first document now use one workspace write. An unavailable shared document or private attachment still produces the established 404 and leaves no empty collection. The HTTP regression checks the list and persisted bytes, tests duplicate-name precedence, and verifies that retrying with a valid document succeeds. It also fails against the prior implementation.
- The previous Matplotlib assertion could fail if another dependency or test had already imported `pyplot`. The chart test now checks that PNGs are valid, no figure manager is registered even temporarily, existing managers are untouched, and the chart figures can be collected. The former assertion was reproduced with pyplot preloaded. The revised test also passes with a pre-existing active figure. The render path still constructs an Agg canvas directly.
- The large-module review covered HTTP dispatch and guards, account lifecycle, corpus and persistence, AI workflow and provider adapters, and the frontend views, CSS and Living Silk. The genuine overlap in this change was collection-item validation and insertion. The route table and authorization order, AI orchestration and transports, and frontend rendering and interaction modules already serve distinct roles. There were no source moves, dependency changes, or UI edits in this pass.

Git review was local on `refactor/codebase-cleanup`, with base revision `c1998a96d7ed61488cc694bc487bace57aa295f6`. The working tree has 79 modified tracked files, six earlier font-related removals and 47 untracked files. Earlier changes cover the frontend and brand assets, optional AI, evaluation and analytics, and their associated documentation and tests. Review this release pass as three changes covering the collection transaction, the Matplotlib assertion, and source packaging and deployment documentation. The only untracked source candidate excluded from the manifest was the supplemental local corpus document. Git history and the index were kept intact.

## Local verification

These results are from the 2026-11-30 release candidate, before the authentication integration. They are kept as a historical record. Current results are in [Verified test results](test-results.md) and [Engineering audit](engineering-audit.md).

Checks used the extracted source and isolated fixture storage. Ordinary AI tests use controlled provider responses.

| Check | Result |
| --- | --- |
| Backend on Linux under WSL, Python 3.14.4 | 244 passed. |
| Backend on native Windows, Python 3.14.7 | 243 passed. One POSIX file-permissions check skipped as designed. |
| Backend on WSL, Python 3.11.16 with pandas 2.2.0 and Matplotlib 3.8.0 | 244 passed. The chart test also passed with pyplot already open. |
| Backend without pandas and Matplotlib, Python 3.14.4 | 212 passed. The 32 tests requiring analysis packages skipped. |
| Startup smoke | Passed on WSL with both Python versions and on native Windows, including ranked search and refusal of a second server on the same data directory. |
| Browser | All 90 Playwright tests passed in Chromium on WSL. Includes role boundaries, the workspace, search, AI with controlled responses, and responsive layouts from 320 px through 1920 px. |
| Accessibility | Axe reported zero serious or critical violations in the scanned Light, Dark, OLED, authentication, Search Quality and Owner AI settings views. Keyboard navigation and focus restoration passed. |
| Frozen Search Quality dataset | Validated 38 queries on 31 files. Per-query metrics, order and scores matched the pre-release source on the same corpus. |
| Evaluation and benchmarking from the ZIP | Completed 1,140 equivalent indexed and sequential retrieval pairs and four synthetic corpus sizes. |
| Controlled telemetry trace | Recorded 26 benchmark searches in isolated storage. |
| Visual comparison | Candidate frontend files matched the pre-release bytes. 33 of 34 representative screenshots matched pixel for pixel. The Collections screenshot differed by a single digit in its relative timestamp. |
| Dependency installation | `npm ci` resolved the checked-in Playwright and axe-core versions in a fresh directory. The source packager also ran on native Windows. |

The standard 31-document corpus fingerprint is `3994ae5c9b5abbf681ec13a55c1d1d4f71da0621b3e2af80f15839a2421ea8ce`. The 38-query fixture fingerprint is `1c71d661f59f2344861444d6562c6bfa74abd6501043e1e27da135e1115b5b58`. The measured performance evidence is machine-specific. The relevance judgments remain provisional.

The archive contained only files on the reviewed manifest. Release checks rebuilt it byte for byte and rejected credential paths, relative traversal and symlinks in a temporary fixture. Checksums of the original local environment file and runtime storage matched their pre-audit values.

Reproduce the local checks from the extracted archive:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests/backend -t .
python scripts/smoke_test.py
python scripts/prepare_corpus.py freeze --destination analysis/output/original-corpus
python scripts/search_quality.py validate --corpus analysis/output/original-corpus
python scripts/search_quality.py all --corpus analysis/output/original-corpus
cd tests/e2e
npm ci
npx playwright install chromium
npx playwright test
```

Stop and review before public rollout. The public API routes, durable storage and runtime environment require verification from the hosting control plane, followed by a live API smoke run. The tests above cover the source package and local behavior.
