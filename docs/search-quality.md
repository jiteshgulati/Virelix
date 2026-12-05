# Virelix Search Quality report

This report records the original unfiltered query policy. The current query
policy and its before-and-after measurements are documented in the
[query preprocessing study](query-preprocessing.md).

## Objective and system

This experiment measures ranking quality on fixed information needs and
compares production inverted-index retrieval with a sequential scan. Virelix
decodes shared text files, extracts metadata, normalizes Unicode, case and
punctuation, and builds positional postings. The production ranker sums term
frequencies for the distinct query terms. Equal scores use case-folded title
and document ID. The runner calls production retrieval in Any term, All terms
and Exact phrase modes and reads complete rankings. It does not enable stop-word
removal, use AI or include workspace documents.
[Retrieval architecture](architecture.md)

## Corpus and judgments

| Snapshot | Documents | Tokens | Vocabulary | Query–document grades |
| --- | ---: | ---: | ---: | ---: |
| Checked-in sample | 31 | 7,285 | 2,073 | 1,178 of 1,178 |
| Local shared corpus | 32 | 10,256 | 2,497 | 1,216 of 1,216 |

The 38 queries represent specific and broad information needs, frequent and rare
terms, phrases and queries without known relevant documents. The frozen grades
came from direct inspection of corpus content against the written intents.
Grade 0 means irrelevant, 1 means partially relevant, and 2 means highly
relevant. Grade 2 is the binary cutoff. Judgment coverage is complete for each
listed snapshot. **The judgments remain provisional and have no independent
human review.** The bundled review process lets contributors audit grades
without looking at retrieval ranks. Invalid inputs appear in the separate
robustness set and never enter relevance averages.
[Dataset and review process](../evaluation/README.md)

## Measured relevance

| Snapshot | Precision@5 | Recall@5 | MRR | No known relevant document |
| --- | ---: | ---: | ---: | ---: |
| Checked-in sample | 0.195 | 0.976 | 0.971 | 3 |
| Local shared corpus | 0.200 | 0.977 | 0.954 | 2 |

- Precision@5 divides the number of relevant results in the first five ranks
  by five, including when fewer than five results were returned. All 38
  evaluation queries contribute.
- Recall@5 divides the same numerator by the independently judged total of
  relevant documents. Queries without relevant documents are undefined and
  excluded. The local average uses 36 queries and the checked-in average uses 35.
- Reciprocal rank is one divided by the first relevant rank in the complete
  result list, or zero if a known relevant document was missed. MRR excludes
  queries with no known relevant document using the same denominators as recall.
- Both snapshots returned matches for one query without a relevant document.
  The controlled `quaternion interpolation` query returned zero results.

| Matching mode, local corpus | Queries | Precision@5 | Recall@5 | MRR |
| --- | ---: | ---: | ---: | ---: |
| Any term | 18 | 0.200 | 0.948 | 0.927 |
| All terms | 10 | 0.200 | 1.000 | 1.000 |
| Exact phrase | 10 | 0.200 | 1.000 | 0.950 |

Queries differ across modes, so these groups describe this workload and cannot
establish one mode's general superiority. For example, `postings list` under
All terms placed a known relevant document first. Exact phrase `term frequency`
put the primary explanation at rank two. Term repetition in an adjacent topic
can outrank a document whose subject is more directly aligned with the intent.

- **Broad terminology.** `index` found one of two relevant documents at rank
  five or earlier. `database` found two of three. Word counts do not resolve
  which meaning of a common term the searcher intends.
- **Natural questions.** `why does the rarest posting list go first` placed
  the first relevant result at rank three. With stop-word removal disabled,
  Any term matching returned all 32 local documents for the unrelated bonsai
  question because some query words occur in the collection.
- **Interpretation.** Many information needs have one grade-2 document in a
  small corpus. Even when that document is first, Precision@5 is 0.200. Results
  depend on this corpus and the provisional threshold. These numbers do not
  estimate quality for live usage or unfamiliar collections.

The generated [per-query CSV](../analysis/output/search-quality/per_query_metrics.csv)
and [ranked results](../analysis/output/search-quality/ranked_results.json) contain
all result IDs, scores, grades and first relevant ranks. The report also generates
[aggregate](../analysis/output/search-quality/quality-overview.png),
[per-query](../analysis/output/search-quality/per-query-quality.png) and
[by-query-type](../analysis/output/search-quality/quality-by-query-type.png) charts.

## Performance protocol

Both algorithms warmed for five rounds, then processed each of the 38 frozen
queries in 30 rounds. A seeded shuffle determined order, and measured pairs
alternated which algorithm ran first. The independent baseline reads each
document's own prepared term histogram and checks its tokens for phrase
matching. It has no global postings. Both paths use the same preprocessed text,
query, term counts, phrase semantics and full sort. Every one of the 1,140
measured pairs per snapshot matched on ordered document IDs, scores, per-term
counts, missing terms and number of documents searched.

The measurements use `perf_counter_ns` in a warm Python process and separate
query parsing, retrieval, production result-row construction for at most ten
hits, and index I/O. The retrieval comparison excludes HTTP and JSON response
encoding. Published throughput divides the number of operations by summed
timed seconds, excluding warm-ups. Standard deviations are population values.
Percentiles interpolate linearly at zero-based position `(n − 1) × q`;
P95 requires 30 samples and P99 requires 1,000. Indexed speedup divides the
sequential median by the indexed median.

| Retrieval, 32 documents | Mean ms | Median ms | Min ms | Max ms | Std dev ms | P95 ms | P99 ms | Operations/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Inverted index | 0.07694 | 0.05409 | 0.00728 | 1.61006 | 0.09524 | 0.19794 | 0.33563 | 12,997 |
| Sequential scan | 0.10907 | 0.08239 | 0.01565 | 1.22378 | 0.09949 | 0.27821 | 0.54158 | 9,168 |

The index handled this workload **1.52× faster by median**. On the checked-in
sample the medians were 0.04746 and 0.06835 ms, a 1.44× ratio.

| Index stages, 32 documents | Measured |
| --- | ---: |
| Load source documents | 15.36 ms |
| Preprocess text | 8.96 ms |
| Construct index from prepared text | 16.04 ms |
| Serialize index | 20.87 ms |
| Load serialized index | 40.96 ms |
| Validate loaded index | 4.97 ms |
| Preprocess, build, serialize and validate | 50.84 ms |
| Serialized index / term–document postings | 209,856 bytes / 5,535 |
| Peak traced Python allocation for build | 1,735,464 bytes |

The memory number comes from a separate `tracemalloc` pass and measures Python
allocations during construction. It excludes the already-prepared documents
and total process memory. File cache was not cleared. The system was WSL Linux
x86-64, Python 3.14.4 on an AMD Ryzen 7 5700U. Background test and desktop
activity may have affected timings. These figures compare local retrieval
algorithms on this workload. They are not a network latency or production
capacity estimate.
[Latency plot](../analysis/output/search-quality/retrieval-latency.png)

### Measured optimization

Result-row construction was more expensive than matching and sorting on this
workload. A separate same-process paired trial over 456 result-page samples
per implementation measured a median of 1.625 ms before and 1.366 ms after
using direct highlight offsets on ASCII text without joining apostrophes
(about 16% lower). The trial alternated implementations and checked complete
offset equality on every document. The production query and index normalization
are unchanged. Apostrophe joins and Unicode still use the existing offset
mapping. The comparison measures this one result-building workload.
[Paired trial record](../analysis/output/search-quality/snippet-profile.json)

### Synthetic scalability

Each temporary synthetic corpus uses seed 164, variable lengths, a repeated
vocabulary and narrow, broad, phrase and absent-term queries. Five queries ×
12 measured rounds give 60 samples per algorithm per scale.

| Documents | Indexed median ms | Scan median ms | Index build ms | Serialized bytes |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 0.069 | 0.124 | 11.93 | 243,945 |
| 500 | 0.308 | 0.809 | 87.02 | 1,207,769 |
| 1,000 | 0.651 | 1.642 | 184.48 | 2,424,084 |
| 5,000 | 3.257 | 8.041 | 1,257.99 | 12,114,117 |

Build time and index size grew with the corpus. Median indexed retrieval grew too,
as several queries match many documents and need scoring and ordering. These
four sizes describe the sample and do not establish an asymptotic bound.
[Scalability plot](../analysis/output/search-quality/synthetic-scaling.png)

## Reproduction and review

From the project root, use Python 3.11 or later. Windows users can substitute
`py` for `python`. Add `--corpus PATH`, `--dataset PATH` or `--out-dir PATH`
to select an isolated snapshot and output. A clean checkout of the reviewed
files defaults to the checked-in 31-document corpus.

```bash
python -m pip install -r requirements.txt
python scripts/search_quality.py validate
python scripts/search_quality.py all --repetitions 30 --warmups 5 --seed 164
python scripts/search_quality.py evaluate
python scripts/search_quality.py benchmark --repetitions 30 --warmups 5 --seed 164
python scripts/search_quality.py scale --scales 100 500 1000 5000 --scale-repetitions 12 --seed 164
python scripts/search_quality.py charts
python -m unittest discover -s tests/backend -t .
python scripts/smoke_test.py
python run.py
```

For browser tests, run `npm ci`, `npx playwright install chromium` and
`npx playwright test` from `tests/e2e`. The CLI writes JSON, CSV, chart PNGs
and a generated report to `analysis/output/search-quality/`. The second measured
snapshot is in `analysis/output/search-quality-sample/`. Both output locations
are Git-ignored. The CLI supports separate commands for partial runs. Use a new
output directory when comparing different inputs to keep artifacts together.

| Provenance | Value |
| --- | --- |
| Git base revision | `c1998a96d7ed61488cc694bc487bace57aa295f6` |
| Measured source fingerprint, including local changes | `sha256:39cdccf8bb68f6b9b120042769c779070880f111bc7c530422f56df4ecc2161f` |
| Dataset fingerprint | `1c71d661f59f2344861444d6562c6bfa74abd6501043e1e27da135e1115b5b58` |
| Local corpus fingerprint | `3122368af484865d6ad9b9e2956fe57b626c07169b6dd722800a45a3778f04c2` |
| Checked-in corpus fingerprint | `3994ae5c9b5abbf681ec13a55c1d1d4f71da0621b3e2af80f15839a2421ea8ce` |

## Application verification and limitations

The administrative UI produces its own report from the active shared index.
It accepts one run at a time, keeps the previous successful report after a
failure, and flags mismatched corpus, ranking settings or dataset. The Admin
and Owner route guard applies to runs, reads and downloads. State-changing
requests also require CSRF validation. The worker accesses the shared
snapshot, never consults account history or attachments, and keeps the reports
outside shared query telemetry. No server-side dependencies were added.
[API contracts](api.md) · [Demonstration](demo-search-quality.md)

Ordinary tests mock external providers and run with isolated storage.
The browser suite covers visual and keyboard behavior, the stale and failed
states, downloads and member denial. Local verification used WSL and Chromium.
The backend suite passed 240 tests and the startup smoke test passed. The full
browser suite passed 88 tests. A focused run after the mobile query-dialog
refinement passed all 13 affected tests. The dashboard had zero serious or
critical axe violations in Light, Dark, OLED or System appearance.
Native Windows, macOS and GitHub Actions execution require separate runs.
Independent review of the relevance labels and measurement on larger real
corpora would improve external validity.
