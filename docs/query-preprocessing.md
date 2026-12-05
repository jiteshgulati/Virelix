# Query preprocessing and search relevance

See [contextual retrieval and refinements](contextual-retrieval.md) for the
subsequent title evidence, explicit narrowing and external search study.

## Search behaviour

Virelix keeps the entered query for display and search history, subject to the
existing whitespace trim. The engine applies the index's Unicode normalization,
case folding and tokenization. Ordinary searches remove recognized framing such
as `what is`, `explain the concept of` and `tell me about`, along with selected
articles, auxiliaries, pronouns and prepositions. It only drops `work` in a
recognized `how does … work` frame, for example. It preserves negation terms,
technical abbreviations, and grammatical words in recognized technical contexts
such as `Python for loop`, `Python is operator`, `SQL IS NULL`, `AND OR NOT`,
`EXPLAIN ANALYZE` and `#define`. Go, R and C are retained.

| Mode | Matching rule |
| --- | --- |
| Any terms | Match at least one effective term when no phrase is quoted. If phrases are quoted, each must appear, and unquoted effective terms contribute to the score when present. |
| All terms | Require all effective terms and every quoted phrase. |
| Exact phrase | Require the entire normalized query sequence consecutively and in order, including stop words and repeated terms. |

Each balanced pair of straight, curly or full-width double quotes, or backticks,
protects its sequence from filtering in Any and All. Positional postings verify
adjacency. For example, `"to be or not to be"` keeps every token. Bare `the` and
`what is` get a request for a more specific query. Quoting `"the"` or using Exact
phrase searches for it literally. The original input still determines the 300
character and 24 distinct normalized term limits.

The ranker sums occurrences of each distinct effective term in the document's
indexed text, subject to the existing title handling. A repeated query term
contributes once. Required phrase adjacency controls eligibility. A phrase's
distinct tokens contribute their document-wide counts, with no additional
phrase bonus. Scores tie by case-folded title and document ID in relevance
sorting. Snippets use effective terms and highlight full phrase spans when
the phrase appears in the displayed text. The retrieval explanation shows the
actual per-term contributions. The same policy applies to the shared index and
authorized private attachments. The index format, document token positions and
search history storage are unaffected by the query policy.

This is a lexical heuristic for English framing. Semantic inference, synonym
expansion and Boolean operators are outside its scope. `not` stays a searchable
token. The tokenizer still normalizes `C++` and `C#` to `c` and `.NET` to `net`,
and supports ASCII digits and its existing Latin, Greek and Cyrillic character
ranges. Mixed natural and technical wording can remain ambiguous. Quotes and
Exact phrase can specify literal requirements.

## Measured relevance

The local shared snapshot had 32 documents. The [frozen paired dataset](../evaluation/natural-questions/README.md)
had 28 queries and complete coverage of all 896 query–document pairs. Each
question shares its keyword equivalent's information need and grades. The
binary threshold is grade 2 and there has been no independent human review.
Each group's 14 queries contribute to Precision@5. Recall@5 and unrestricted MRR
each use the 13 queries with known relevant documents in each group.

| Query group | Precision@5 before → after | Recall@5 before → after | MRR before → after |
| --- | ---: | ---: | ---: |
| Natural questions | 0.129 → 0.186 | 0.692 → 1.000 | 0.469 → 0.885 |
| Keyword controls | 0.186 → 0.186 | 1.000 → 1.000 | 0.885 → 0.885 |
| All 28 | 0.157 → 0.186 | 0.846 → 1.000 | 0.677 → 0.885 |

All 14 enhanced questions matched the ordered document IDs and scores of
their keyword equivalents. The separate 38-query evaluation retained aggregate
metrics of 0.200 Precision@5, 0.977 Recall@5 and 0.954 MRR. All 10 exact-phrase
rankings were identical. Three of its other queries had changed ranked lists,
with fewer matches for `history of information retrieval`, `how to prune a
bonsai tree` and `why does the rarest posting list go first`.

| Question | Before | After |
| --- | --- | --- |
| What is an inverted index? | 32 results. The frontend toolkit ranked first with `17 what + 30 is + 23 an = 70`. *Inverted Index Fundamentals* ranked second with `3 is + 3 an + 3 inverted + 9 index = 18`. | 11 results. The toolkit had no effective match. *Inverted Index Fundamentals* ranked first with `3 inverted + 9 index = 12`. |
| How does binary search work? | 29 results. The frontend toolkit ranked first with 22. *Binary Search and Sorted Arrays* ranked second with 15. | 19 results. *Binary Search and Sorted Arrays* ranked first with 15. |
| What is a REST API? | 32 results. The frontend toolkit scored 129 and *REST API Design Principles* ranked second with 19. | 3 results. The toolkit still ranked first with 9 and the REST article still ranked second with 4. Both effective terms match independently in Any terms. |
| How to prune a bonsai tree? | 32 results for a question without any relevant document. | Two irrelevant results remain because Any terms permits `prune` or `tree` to match independently. |

In the four-document API regression fixture, unfiltered `What is API?` ranked B
first at `20 what + 20 is + 1 api = 41`, followed by D at 24, A at 8 and C at 2.
The current engine reads only the `api` posting list. `What is API?` and `api`
both return A at 8, C at 2 and B at 1, and D has no matching term.

The keyword controls cover the chosen information needs. Other unquoted
keyword queries may change. The 32-document local snapshot contains one
additional pre-existing shared document outside the packaged 31-document
sample. On that 31-document sample, replayed unfiltered versus current natural
questions scored 0.129 → 0.186 Precision@5, 0.692 → 1.000 Recall@5 and
0.662 → 0.923 MRR. Those results are saved in `sample-legacy` and `sample-after`
under the same output directory.

## Measured retrieval work and latency

Tests ran with native Windows AMD64 Python 3.11.9, using five warm-ups, 30
measured repetitions, a fixed seed of 164 and alternating indexed and
sequential execution order. Both paths used preprocessed in-memory documents.
The sequential path inspected each document and was checked against the indexed
results on every measured repetition. This yielded 840 comparisons per run,
420 for the natural-question subset reported below. Each comparison used the
same corpus, query text and matching mode.

| Natural-question median latency | Before | After |
| --- | ---: | ---: |
| Parse and normalize query | 31.85 µs | 54.85 µs |
| Indexed matching, scoring and sorting | 87.95 µs | 49.00 µs |
| Sequential matching, scoring and sorting | 122.10 µs | 86.80 µs |
| Construct first page of result rows, including snippets | 28.48 ms | 2.94 ms |

Rows are separate measurements. Page construction includes up to ten documents,
and the pages and matched spans changed. The figures measure this workload and
hardware within the Python process, before HTTP handling.

| Mean work proxy per natural question | Unfiltered replay | Current policy |
| --- | ---: | ---: |
| Posting lists looked up, including absent terms | 4.71 | 1.79 |
| Sum of posting-list lengths | 38.86 | 7.93 |
| Candidate documents before positional checks | 14.79 | 5.57 |
| Candidates in Any terms | 20.60 | 6.90 |
| Candidates in All terms | 0.25 | 2.25 |

All terms can return more candidates because they no longer have to contain
framing words. The sum of posting-list lengths counts available posting entries.
Work counters were added during the change. The unfiltered counters came from
a replay whose ranked IDs and
scores exactly matched the pre-change run. The latency table uses the actual
pre-change timings. These warm runs on a small corpus are sensitive to timing
variation. Earlier evaluation artifacts without the current query policy are
shown as stale when viewed in the application.

## Reproduce

From the project root, use Python 3.11 or newer. Run the corresponding command
without `--legacy-query-terms` into a separate directory for the current policy.

```sh
python scripts/search_quality.py validate --dataset evaluation/natural-questions
python scripts/search_quality.py evaluate --dataset evaluation/natural-questions --legacy-query-terms --out-dir analysis/output/query-preprocessing/legacy-replay
python scripts/search_quality.py benchmark --dataset evaluation/natural-questions --legacy-query-terms --out-dir analysis/output/query-preprocessing/legacy-replay --warmups 5 --repetitions 30 --seed 164
python scripts/search_quality.py evaluate --dataset evaluation/natural-questions --out-dir analysis/output/query-preprocessing/after
python scripts/search_quality.py benchmark --dataset evaluation/natural-questions --out-dir analysis/output/query-preprocessing/after --warmups 5 --repetitions 30 --seed 164
python scripts/search_quality.py evaluate --out-dir analysis/output/query-preprocessing/main-after
```

The actual pre-change artifacts are in `analysis/output/query-preprocessing/before`
and `main-before`. Each evaluation produces `evaluation_summary.json`,
`ranked_results.json` and `per_query_metrics.csv`. The two benchmark runs produce
`benchmark_summary.json`, `benchmark_samples.csv` and `index_benchmarks.csv`.
These local output directories are ignored by Git. The pre-change and current
measurements share the following corpus and dataset fingerprints.

| Identifier | SHA-256 |
| --- | --- |
| Measured corpus | `3122368af484865d6ad9b9e2956fe57b626c07169b6dd722800a45a3778f04c2` |
| Paired dataset | `450c2d2f342a3284ecdebdf5659b7a0f19d5b4399bfd199842b113f05afcf812` |
| Measured source before change | `39cdccf8bb68f6b9b120042769c779070880f111bc7c530422f56df4ecc2161f` |
| Measured source after change | `321f1423fcc3d683f7117f01a10c7193f5ed89f257b8c91b6251c3aa5245c3f2` |

## Regression tests

```sh
python -m unittest discover -s tests/backend -t .
python scripts/smoke_test.py
```

From `tests/e2e`, run the installed Chromium suite against its isolated test
server. Run analytics and telemetry in a single worker because both use the
shared analytics settings and test server.

```sh
npx playwright test search.spec.js ranked.spec.js workspace.spec.js search-quality.spec.js intelligence.spec.js
npx playwright test analytics.spec.js telemetry.spec.js responsive-a11y.spec.js --workers=1
```
