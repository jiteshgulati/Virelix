# Contextual retrieval and refinements

## Ranking and matching

The [ranked-retrieval architecture](architecture.md#8a-ranked-retrieval) and [academic requirements](architecture.md#13-academic-requirements-and-evidence)
define the custom positional inverted index, raw term frequency and deterministic
sorting. The relevance score is `Σ TF(t, d)` over the distinct effective scoring
terms in the original search. A hit with `api ×9` scores 9. Equal scores are
ordered by case-folded title and document ID. Existing title indexing and term
positions are preserved. Term coverage, title highlighting and positional
evidence describe a match without contributing extra points.

The [English preprocessing policy](query-preprocessing.md) still removes
question framing and low-information tokens from ordinary queries. Exact
phrase and quoted sequences still use positional matching. The terminology
registry recognizes technical abbreviations in a definition request or in
domain context such as `REST API authentication` and `OS process scheduling`.
Capitalization alone carries no weight. The registry supplies exact-phrase
alternatives and uses pairs of known acronyms from current result titles to
offer subject refinements, such as `"rest api"`. Users select those searches.
Original candidate selection and TF scoring have no automatic alias expansion.
Exact lexical aliases can have zero matches. `C++` and `C#` still normalize to
`c` in the local tokenizer, and `.NET` to `net`. Code search retains their spelling.

For the displayed page, a result can identify which scoring terms occur in its
title and whether every scoring term also occurs consecutively in query order.
The adjacency check uses positional postings. It runs only for ordinary,
unquoted matches with complete coverage. Indexed text includes any title tokens
added by the established indexing rule. The indicator describes adjacency in
that indexed text.

## Refine

Refine intersects the original candidate set with documents containing all the
additional effective terms and every quoted refinement phrase. Each successive
refinement is also required. Refinements are applied within the same authorized
indices, along with category and source filters, before sorting and pagination.
The original mode and exact phrase are retained. Refined hits keep their base
scores and base snippet highlighting. Users can remove individual refinements
or clear them. The URL retains applied expressions for refresh and browser
navigation. A new base submission clears them.

The API accepts a JSON array encoded as the `refine` query parameter, with up
to five expressions of 200 characters each. Semantically repeated constraints
are consolidated. Invalid, empty and stop-word-only expressions return
`400 invalid_refinement`. A valid constraint can yield zero results. Refined
requests do not write history or shared usage analytics. The browser also
avoids recording removal and other navigation within a refinement session.

| Local query and action | Result on the 32-document snapshot |
| --- | --- |
| `What is API?` | Three results. The frontend toolkit scored 9, REST API Design Principles 3, and Version Control with Git 1. |
| Former Refine with `authentication` | Four results, including Access Control Models, which had no `api` match. The toolkit score rose to 11 and REST API Design Principles to 4 because the input query changed. |
| Current Refine with `authentication` | Two results, the toolkit at 9 and REST API Design Principles at 3. Both occur in the original result set. |
| Current subject refinement `"rest api"` | REST API Design Principles is the only hit, with its original score of 3. |
| Explicit Exact phrase `application programming interface` | Zero hits. This exact wording is absent from the indexed snapshot. |

The frontend toolkit is a legitimate document and mentions API more often than
the dedicated REST article. Broad API results keep their existing order. The
subject refinement is an explicit way to narrow them. This study retains the
frozen corpus, including the toolkit. Corpus expansion can address coverage
gaps in a separately measured change.

## External search

- **Images.** For a recognized technical subject, Commons receives the original
  acronym alongside the expanded quoted alias and retains remaining qualifiers.
  The catalog returns at most 12 file candidates in one request. For contextual
  queries, the adapter checks file title, description, object name and categories
  for an alias or an acronym with corroborating terminology. Direct title
  evidence can move a candidate ahead of a descriptive mention. A sparse record
  can qualify on its title alone. Technical diagrams can use Commons' raster
  thumbnails of SVG files. Artwork and literal queries keep the original
  provider search expression. Duplicates share a page ID, file-page URL,
  canonical original/thumbnail path, or provider hash. Independently cropped,
  photographed or re-encoded versions with different identifiers may remain.
  Attribution, source links and license metadata come from Commons.
  [MediaWiki Imageinfo reference](https://www.mediawiki.org/wiki/API:Imageinfo)
- **Code.** GitHub still provides public repository results. The adapter can
  strip a clear introductory question frame while retaining the subject's
  raw syntax, including `C++`, `C#`, `.NET`, quotes and GitHub qualifiers.
  Repository descriptions remain distinct from any generated examples.
  [GitHub repository search](https://docs.github.com/en/search-github/searching-on-github/searching-for-repositories)
- **Web.** The existing browser-search integration retains the original
  question and can use a technical spelling hint. Provider source links are
  deduplicated by page, ignoring fragments and familiar tracking parameters
  while retaining substantive parameters and the original displayed URL.
  AI Overview keeps the original question and evidence flow.

Public search still requires the existing user action and external processing
disclosure. Refinements, private snippets and workspace metadata remain local.
The existing transport deadline, rate limits, request limits and stale-response
handling apply. This work uses no additional service or dependency.

### Live and controlled observations

- The original Commons adapter returned 12 results for `What is API?`, including
  four versions of the Parau Api artwork and unrelated food illustrations. The
  first result was `Paul Gauguin - Parau Api. What News - Google Art Project.jpg`.
- The updated adapter returned 10 Commons results for that question, with
  `Application Programming Interface.svg` first and no Parau Api records.
  Some retained images are applications, historical diagrams or examples of APIs.
- `Parau Api painting` returned eight Commons results after the change, led by
  the intended painting. Different photographs and reproductions remain where
  Commons has distinct file identities and hashes.
- The live GitHub request for `What is a C++ JSON parser?` returned 10 public
  repositories including `Tencent/rapidjson`. Repository search can also surface
  libraries in closely related languages. Fixtures cover syntax preservation,
  withheld license and descriptions, duplicate and distinct assets, empty
  results, invalid payloads, rate limits and timeouts.
- The first live Web request returned a provider HTTP 400. A separate request
  through the baseline parameters returned HTTP 200. A bounded verification
  request through the updated service then returned an answer and five distinct
  provider-supplied sources. The cause of the initial provider response remains
  unconfirmed. [Groq browser search reference](https://console.groq.com/docs/tool-use/built-in-tools/browser-search)

## Frozen-corpus measurements

Fresh baseline and updated runs used 32 shared documents and identical existing
judgments. The provisional judgments still await independent human review.
All ordered document IDs and TF scores matched across each workload, including
all 10 exact-phrase cases. Refinement is opt-in and was assessed separately.

| Workload | Precision@5 before → after | Recall@5 before → after | MRR before → after |
| --- | ---: | ---: | ---: |
| 28 questions and keyword controls | 0.186 → 0.186 | 1.000 → 1.000 | 0.885 → 0.885 |
| Main 38-query dataset | 0.200 → 0.200 | 0.977 → 0.977 | 0.954 → 0.954 |

The native Windows Python 3.11.9 benchmark used five warm-ups, 30 measured
repetitions and seed 164. All 840 indexed and sequential comparisons agreed in
each run. For the 420 natural-question samples, average candidate count stayed
at 5.57, average posting-list lookups at 1.79 and average available posting
entries at 7.93. The final repeat recorded these process-local medians.

| Measured phase | Baseline | Updated |
| --- | ---: | ---: |
| Query parsing | 66.00 µs | 75.75 µs |
| Indexed matching, scoring and sorting | 57.95 µs | 64.50 µs |
| First-page result construction, including snippets and matching evidence | 3.25 ms | 4.08 ms |

An earlier updated run recorded 57.55 µs for parsing and 51.10 µs for indexed
retrieval. These small warm workloads varied across runs. The timing samples
support output equivalence and unchanged posting work. An HTTP performance or
speedup claim would require separate measurements.

## Reproduction

From the project root, with native Windows Python 3.11, run the following
commands. The baseline uses the source before this change with output directories
`before` and `main-before`. The current results use `after` and `main-after`.
Use `python3` in place of `py -3.11` on Linux.

```powershell
py -3.11 scripts/search_quality.py evaluate --dataset evaluation/natural-questions --out-dir analysis/output/contextual-retrieval/after
py -3.11 scripts/search_quality.py benchmark --dataset evaluation/natural-questions --out-dir analysis/output/contextual-retrieval/after --warmups 5 --repetitions 30 --seed 164
py -3.11 scripts/search_quality.py evaluate --out-dir analysis/output/contextual-retrieval/main-after
py -3.11 -m unittest discover -s tests/backend -t .
py -3.11 scripts/smoke_test.py
```

The run directories contain the ranked IDs, scoring metrics and per-repetition
performance samples. `external-live.json` records the separate Commons and
GitHub observations. Corpus SHA-256 is
`3122368af484865d6ad9b9e2956fe57b626c07169b6dd722800a45a3778f04c2` and the
paired dataset SHA-256 is
`450c2d2f342a3284ecdebdf5659b7a0f19d5b4399bfd199842b113f05afcf812`.
