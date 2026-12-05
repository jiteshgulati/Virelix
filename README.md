# Virelix

**Search and research across a shared document collection and your private files.**

Virelix runs locally from source with Python alone (see [Getting started](#getting-started)). A public
hostname, `virelix.search-platform.workers.dev`, serves the frontend, but its API routes still returned
404 on 2026-12-03, so the hosted application is not usable yet. Deployment status and source
packaging are in the [release-readiness report](docs/release-readiness.md).

![Virelix search results](docs/screenshots/04-search-results.png)

## Overview

Teams that work from a body of documents (course notes, technical articles, reports) need to find
which documents discuss a topic, see **where and why** each one matched, and keep what they find.
Web search can't see a private collection, and opaque relevance scores are hard to trust or debug.

Virelix pairs a search engine built from first principles (document loading, text preprocessing
and an inverted index) with a complete product around it: accounts with three roles, a private
workspace for every user, and administration of the shared corpus. Local search uses the Python
standard library and a vanilla HTML/CSS/JavaScript front end with no build step. Analytics and
report charts use pandas and matplotlib.

> **Search is ranked by term frequency.** A document's score counts occurrences of its distinct
> search terms. Ordinary searches skip common wording and question framing. Quoted phrases and
> Exact phrase retain the complete sequence. Each result shows its score, matched-term counts and a
> highlighted passage. [Query preprocessing and evaluation](docs/query-preprocessing.md)

## Features

| Area | What works today |
|---|---|
| Search | Inverted-index retrieval ranked by term frequency (any term by default, all terms, exact phrase); score and per-term counts on every result; highlighted snippets; floating filters (source, matching mode, subject); relevance, title and date sorting over the full result set; pagination; response time; follow-up refinement |
| AI Overview | Saveable document excerpts and optional AI-generated overview with validated references to shared documents |
| Documents | Reader with highlighting, metadata, save and add-to-collection |
| Workspace | Search history, saved documents and excerpts, collections, private `.txt` attachments (24 h) searched through a private per-user index, in-app notifications |
| Accounts | Registration, email verification, sign-in with throttling, remember me, password reset and change, session management |
| Administration | Corpus overview, global documents (upload, preview, bulk removal), inverted-index status, inspection and rebuild, user suspension, system status |
| Search analytics | Opt-in query telemetry (Owner switch + member consent; no account data; private searches never logged); pandas analysis of volume, top searched terms, success rate and latency (mean, median, p95); document frequency and a Zipf-like log–log fit of the shared index; three matplotlib figures; activity per day; date periods; CSV and PNG exports; controlled benchmark traces |
| Search Quality | Controlled relevance evaluation, complete ranked judgments, indexed versus sequential timing, index performance and downloadable reports |
| Governance | Admin invitations, Admin removal, privileged-action log, search-analytics collection, deletion and authorized raw exports |
| Appearance | Light (default), dark, OLED and system themes; six accents; text size, density, sidebar and motion preferences; responsive from 320 px |

AI Answers, Research Mode, voice and external search depend on the configured service.
Password verification and recovery use SMTP when configured. Google sign-in is optional. The local mailbox is available for development and testing. See the [authentication and email guide](docs/authentication.md).

## Technology

| Layer | Technology |
|---|---|
| Backend | Python 3.11+ standard library (`http.server`, `hashlib.scrypt`, `json`, `threading`) |
| Storage | JSON files with atomic writes and per-store locks; the shared corpus as `.txt` files |
| Search engine | Custom loader, preprocessing pipeline and inverted index (`dict[term, dict[doc_id, Posting]]`) |
| Frontend | HTML5, CSS3, Bootstrap 5.3 (vendored), vanilla JavaScript ES modules, no bundler |
| Analysis | pandas and matplotlib for Search Analytics and Search Quality charts (see `requirements.txt`) |
| Testing | `unittest` (backend), Playwright and axe-core (browser, development only) |

## Architecture

```
Browser (single-page app: router · API client with CSRF · views · Bootstrap components)
   │  JSON over same-origin HTTP · raw-text uploads
   ▼
backend/server.py   HTTP server, security headers, static allow-list, data-folder lock
backend/app.py      route table · session resolution · CSRF and role checks · handlers
   ├── services/auth.py        accounts, sessions, verification, reset, Owner designation
   ├── services/google_identity.py   optional Google sign-in and explicit account linking
   ├── services/mailer.py      transactional SMTP and the development mailbox
   ├── services/governance.py  Admin invitations, Admin removal, suspension
   ├── services/workspace.py   history, saved items, collections, attachments, preferences
   ├── services/corpus.py      shared corpus and index lifecycle
   ├── services/search.py      shared and private indexes → ranked, filtered, paginated results
   ├── services/intelligence.py   optional AI workflows (Overview, Answers, Research, voice, Web, Code, Images)
   ├── services/providers.py   bounded HTTPS clients for Groq and the public catalogs
   ├── services/quality.py     controlled relevance evaluation and benchmarking
   ├── services/analytics.py   search telemetry policy, benchmark runs, retention, raw export
   └── services/analytics_reports.py   cached analysis snapshots, charts and CSV for the dashboard
backend/search/     loader · preprocess · index · engine · snippets · overview · terminology · evaluation · benchmarking
backend/telemetry/  events.py (schema) · store.py (JSON Lines log) · benchmark.py (controlled query set)
analysis/           pandas analysis and matplotlib figures (records · terms · docfreq · zipf · performance · charts · report)
backend/storage.py  atomic JSON stores in data/   ·   corpus/ sample documents
```

Details: [docs/architecture.md](docs/architecture.md) · [docs/api.md](docs/api.md)

## Getting started

Requirements include **Python 3.11 or newer**. Local search uses the standard library. Search Analytics and Search Quality chart generation use pandas and matplotlib from `requirements.txt`. A native Python installation can run the application directly.

**Windows** (PowerShell or Command Prompt)

```powershell
git clone https://github.com/jiteshgulati/Virelix.git
cd Virelix
copy .env.example .env     # then edit .env: set OWNER_EMAIL to the address that should own this installation
py -m pip install -r requirements.txt   # pandas and matplotlib for analytics and reports
py run.py                  # or: python run.py   →  http://localhost:8000
```

**Linux and macOS**

```bash
git clone https://github.com/jiteshgulati/Virelix.git
cd Virelix
cp .env.example .env      # then edit .env: set OWNER_EMAIL
python3 -m pip install -r requirements.txt   # pandas and matplotlib (a virtual environment is recommended)
python3 run.py            # →  http://localhost:8000
```

`py run.py --host 127.0.0.1 --port 9000` (or `python3 run.py …`) overrides the address. The console shows the URL,
corpus status, Owner status and, in development mode, where verification links appear.

### Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `OWNER_EMAIL` | unset | The single designated Owner of this installation |
| `VIRELIX_ENV` | `development` | `production` disables the developer mailbox |
| `VIRELIX_HOST` / `VIRELIX_PORT` | `127.0.0.1` / `8000` | Bind address. Keep loopback unless you mean to share it |
| `VIRELIX_SECURE_COOKIES` | `0` | Set to `1` behind HTTPS |
| `VIRELIX_PUBLIC_URL` | Local server URL | Set to the public HTTPS URL for links generated by the server |
| `VIRELIX_DATA_DIR` / `VIRELIX_CORPUS_DIR` | `data/`, `corpus/` | Storage locations |
| `VIRELIX_DEV_MAILBOX_KEY` | random per start | Key for the developer mailbox page |
| `VIRELIX_ANALYTICS_RETENTION_DAYS` | `90` | Search-analytics events older than this are deleted |
| `VIRELIX_SECRET_KEY` | unset | Reserved; nothing is signed with it yet |

Real environment variables take precedence over `.env`. Both `.env` and `data/` are git-ignored and
never leave your machine. Only one server may use a data folder at a time.

### Accounts and roles

1. Register with the address in `OWNER_EMAIL`. No email is delivered in development; the verification link is printed in the server console.
2. After verifying and signing in you are the **Owner**. Invite teammates as **Admins** from *Governance → Admin management*.
3. Everyone else who registers is a **Member**.

| | Member | Admin | Owner |
|---|:-:|:-:|:-:|
| Search, documents, own workspace and settings | ✅ | ✅ | ✅ |
| Administration: corpus, index, users, system, aggregate search analytics | ⛔ | ✅ | ✅ |
| Governance: Admin invitations and removal, audit log, analytics collection, deletion and raw export | ⛔ | ⛔ | ✅ |
| Another person's private data | ⛔ | ⛔ | ⛔ |

One shared installation has exactly one Owner; ownership never transfers automatically. See
[docs/roles-and-onboarding.md](docs/roles-and-onboarding.md).

## How search works

1. **Loading.** `.txt` files in `corpus/` are discovered and decoded (UTF-8 with fallbacks), given stable IDs (`doc-` + hash of the filename) and parsed for an optional `Key: value` metadata header.
2. **Preprocessing.** NFKC normalisation, case folding, apostrophe joining, punctuation to spaces, whitespace collapse, tokenisation. The same pipeline is applied to queries.
3. **Index.** An inverted index of terms → postings (document, term frequency, positions), with vocabulary statistics. It's loaded and validated at start-up, rebuilt automatically when it's missing, damaged or out of date and whenever documents are added or removed, and can be inspected and rebuilt in *Index management*. Each member's attachments get their own private index.
4. **Retrieval.** Only the posting lists of the query's words are read: their union for *Any term*, their intersection for *All terms*, and the intersection plus a position check for *Exact phrase*.
5. **Ranking.** `Score(d, q) = Σ tf(t, d)` over the query's distinct words, so a document mentioning "python" three times and "programming" twice scores 5 for `python programming`. Repeating a query word doesn't change any score. Equal scores are ordered by title, then document ID. Sorting and filters apply to the full result set before pagination.
6. **Snippets.** For each result on the page, the 160–240 character passage containing the most distinct query words is shown, cut at sentence or word boundaries with the words highlighted. When the words only occur in the title, the document's opening is shown instead.

## Shared corpus

The application ships with 1,500 searchable technical TXT documents. The
collection combines 32 originals, 560 MDN Web Docs articles, 330 official
Python 3.11.18 documentation sections and 578 English Wikipedia articles.
The documents are available to offline search after installation.
[Corpus inventory](docs/corpus-inventory.md) ·
[Attribution and licensing](corpus/licenses/README.md) ·
[Preparation and validation](docs/search-quality.md#real-corpus-expansion)

## Search Quality

Administrators and the Owner can run a controlled evaluation or retrieval benchmark in **Search
Quality**. The dashboard shows Precision@5, Recall@5 and Mean Reciprocal Rank, separates performance
from relevance, and flags previous reports when the corpus changes. The bundled judgments are
provisional. The [evaluation report and reproduction guide](docs/search-quality.md) describe the
dataset, measured results, report downloads and independent review workflow.

```bash
python -m pip install -r requirements.txt
python scripts/prepare_corpus.py freeze --destination analysis/output/original-corpus
python scripts/search_quality.py validate --corpus analysis/output/original-corpus
python scripts/search_quality.py all --corpus analysis/output/original-corpus
```

## Search analytics

* **What is recorded.** Nothing, until the Owner switches collection on *and* a member opts in under
  *Settings → Privacy*. Then each submitted shared-corpus search adds one event (query, normalised
  terms, mode, result count, measured backend time, UTC timestamp) to `data/analytics/`. No account
  data is stored, and a search that read a member's private files is never recorded. Paging,
  sorting, filters and reloads don't create events.
* **Benchmark traces.** `scripts/benchmark_trace.py` (or *Collect benchmark trace* on the dashboard)
  runs a fixed, non-sensitive set of 26 queries through the real engine and records the same fields,
  labelled separately from usage.
* **Analysis.** pandas computes volume, unique queries, top searched terms, success rate and
  latency (mean, median, p95); document frequency comes from the shared index's posting lists and is
  fitted on log–log axes to explore a Zipf-like distribution. matplotlib draws the three figures.
* **Access.** Admins see aggregates; only the Owner can export individual queries, switch collection
  or delete data. Everything is defined in [docs/search-analytics.md](docs/search-analytics.md).

## Screenshots

| | |
|---|---|
| ![Ranked results](docs/screenshots/04-search-results.png) Ranked results | ![Extractive overview](docs/screenshots/06-extractive-overview.png) Extractive overview |
| ![Document viewer](docs/screenshots/08-document-viewer.png) Document viewer | ![Index management](docs/screenshots/15-admin-index.png) Index management |
| ![Admin management](docs/screenshots/21-owner-admin-management.png) Admin management | ![Dark theme](docs/screenshots/23-dark-search.png) Dark theme |
| ![Search analytics](docs/screenshots/19-admin-analytics.png) Search analytics | ![Document frequency and log–log fit](docs/screenshots/19b-admin-analytics-document-frequency.png) Document frequency and log–log fit |

All screenshots are in [docs/screenshots/](docs/screenshots/). They are generated from synthetic accounts by
`npx playwright test screenshots` (run from `tests/e2e`); set `VIRELIX_SCREENSHOTS` to another folder to
capture without replacing them.

## Tests

```bash
python3 -m unittest discover -s tests/backend -t .     # backend (Windows: py -m unittest discover -s tests/backend -t .)
                                                       # analysis tests skip unless pandas and matplotlib are installed
python3 scripts/benchmark_trace.py                     # controlled benchmark trace (isolated data folder)
python3 -m analysis --events analysis/output/benchmark/benchmark_events.jsonl --dataset benchmark
cd tests/e2e && npm ci && npx playwright install chromium
npx playwright test                                    # browser; isolated server on port 8799
python3 scripts/smoke_test.py                          # start-up smoke test (from the project root)
```

Browser tests run their own server with a copied corpus, temporary data and synthetic accounts.
Node.js and Playwright are development tools only. Latest verified results: [docs/test-results.md](docs/test-results.md).

### Platform support

| Platform | Status |
|---|---|
| Windows (native Python 3.11) | Backend suite, start-up smoke test, Search Quality evaluation and the browser suite in installed Google Chrome pass on a real Windows install (2026-12-03). Use a Python version for which the packages in `requirements.txt` install |
| Linux (Python 3.14, WSL2 Ubuntu) | Backend and browser (Chromium) suites pass |
| macOS | Included in the CI workflow (`macos-latest`). Not tested interactively |
| CI | `.github/workflows/ci.yml` runs the backend suite and smoke test on Ubuntu (Python 3.11 and 3.13), Windows and macOS, and the browser suite on Ubuntu, for every pull request and every push to `master`. Results are recorded in [docs/test-results.md](docs/test-results.md) |

## Project structure

```
run.py                    entry point
backend/                  server, routing, security, storage, services, search engine, telemetry
frontend/                 index.html, CSS, ES-module JavaScript, brand assets, vendored Bootstrap and fonts
corpus/                   Shared technical TXT corpus, inventory and import licenses
evaluation/               frozen relevance datasets for Search Quality (38 queries, natural questions, robustness cases)
data/                     runtime data (git-ignored)
analysis/                 query-log analysis (pandas) and figures (matplotlib); python -m analysis
scripts/                  smoke_test.py · search_quality.py · benchmark_trace.py · package_source.py ·
                          prepare_corpus.py · benchmark_corpus.py · corpus_inventory.py · owner_recovery.py · smoke_ai.py · release-files.txt
tests/backend/  tests/e2e/
docs/                     technical documentation, curated benchmark output and screenshots (see Documentation)
```

## Documentation

| Topic | Document |
|---|---|
| Requirements, architecture, data structures, security boundaries, academic requirements map, known limitations | [architecture.md](docs/architecture.md) |
| HTTP API: routes, parameters, responses, errors | [api.md](docs/api.md) |
| Query preprocessing, stop words, ranking evidence | [query-preprocessing.md](docs/query-preprocessing.md) |
| Refinements and contextual external queries | [contextual-retrieval.md](docs/contextual-retrieval.md) |
| Search Quality evaluation, measured results and reproduction | [search-quality.md](docs/search-quality.md) · [demonstration script](docs/demo-search-quality.md) |
| Search analytics: telemetry, privacy and analysis | [search-analytics.md](docs/search-analytics.md) |
| Accounts, Google sign-in and transactional email | [authentication.md](docs/authentication.md) |
| Roles, permissions and onboarding | [roles-and-onboarding.md](docs/roles-and-onboarding.md) |
| Optional AI, voice and external research | [ai-integration.md](docs/ai-integration.md) |
| Design system | [design-system.md](docs/design-system.md) |
| Shared corpus inventory and subject distribution | [corpus-inventory.md](docs/corpus-inventory.md) |
| Source packaging and deployment status | [release-readiness.md](docs/release-readiness.md) |
| Verified test results | [test-results.md](docs/test-results.md) |
| Engineering decisions, performance measurements and verification evidence | [engineering-audit.md](docs/engineering-audit.md) |
| Contribution workflow | [CONTRIBUTING.md](CONTRIBUTING.md) |

## Development workflow

Work happens on short-lived branches (`feature/…`, `fix/…`, `docs/…`) merged into `master` through
reviewed pull requests, with Conventional Commit messages. Setup, conventions, testing and security
rules are in [CONTRIBUTING.md](CONTRIBUTING.md). Module ownership is in
[docs/team-responsibilities.md](docs/team-responsibilities.md).

## Team

**Jitesh Gulati**: Full-Stack Developer, Search Engine & Platform Engineering. GitHub: [@jiteshgulati](https://github.com/jiteshgulati)

**Chaitain Gupta**: Full-Stack Developer, Interface & Data Engineering. GitHub: [@chaitanya-gupta-07](https://github.com/chaitanya-gupta-07) (Chaitanya on GitHub)

The foundation was built by both developers working together on a shared computer. Each component
commit names its area lead as author and the other developer as co-author. Both developers share
requirements, integration, code review, testing, documentation and delivery.
See [docs/team-responsibilities.md](docs/team-responsibilities.md) for the full division of work.

## Security

scrypt password hashing; random 256-bit session tokens stored only as hashes; HttpOnly,
SameSite=Strict cookies; CSRF double-submit plus Origin checks; login and password-change
throttling; a strict Content-Security-Policy; an allow-list for static files; per-account isolation of
workspace data; a privileged-action audit log; and a developer mailbox restricted to development
mode, loopback connections and a console-printed key.

## Known limitations

- Ranking is raw term frequency by design: no TF-IDF, BM25, length normalisation, stemming or
  semantic matching. Phrases match exact consecutive words.
- Storage is JSON files with an in-memory corpus and index, sized for a coursework collection.
- The public hostname does not serve a working API yet (see the
  [release-readiness report](docs/release-readiness.md)). Run Virelix locally.
- AI Answers, Research Mode, voice and external search need a configured provider; local search does not.
- No licence has been chosen yet (see below).

The full list is in [architecture.md §14](docs/architecture.md#14-known-limitations).

## Licence

No licence has been chosen for Virelix yet, so all rights are reserved by the authors. Bundled
third-party components keep their own licences. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

---

## Academic project

Virelix is developed as **PST_AD_164: Search Engine Backend (Mini Elasticsearch)** by Team **G393**
(Jitesh Gulati and Chaitain Gupta). The project covers a search-engine foundation, ranked
retrieval, query logging and analysis, and retrieval evaluation. The application itself uses product
language throughout; academic material is kept in the documentation:

- [Academic requirements and evidence](docs/architecture.md#13-academic-requirements-and-evidence): each requirement mapped to its code, tests and documentation
- [Search Quality evaluation](docs/search-quality.md) and [demonstration script](docs/demo-search-quality.md)
- [Search analytics: telemetry, privacy and analysis](docs/search-analytics.md)
- [Team responsibilities](docs/team-responsibilities.md)

**Development assistance.** AI-based coding assistance was used during development of this project.
The team reviews, tests and is responsible for everything in the repository. Add or adjust this
statement to match your institution's disclosure requirements before submission.

## Optional AI and external research

Local document search starts normally without Groq. Configure the optional
server-side key, public catalogs and Owner controls using the
[AI integration guide](docs/ai-integration.md). Endpoint contracts are in the
[API reference](docs/api.md#ai-and-external-research).
