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

| Documents | 32 | 500 | 1,000 | 1,500 |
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

## Real corpus expansion

The archived academic PRD was recovered from two adjacent Virelix checkouts.
Both copies have SHA-256
`363724ac581fc626392fa7f2d6a04b25c28778424ff28b2d6f30020fa527258d`.
Its shared-corpus requirement is meaningful TXT documents loaded from a
predefined folder with metadata. The PRD describes the original teaching
sample and specifies no required publishers or technical subject quotas. The
current retrieval stack follows the original raw term-frequency baseline.

The [original checksum manifest](../evaluation/original-corpus-sha256.json)
freezes the precise 32 shared documents, including the supplemental toolkit
article. The original fixtures continue to use stable IDs and the same
judgments. To reconstruct the original snapshot outside the active corpus
and evaluate both workloads:

```sh
python scripts/prepare_corpus.py freeze --destination analysis/output/corpus-expansion/original
python scripts/search_quality.py evaluate --corpus analysis/output/corpus-expansion/original
python scripts/search_quality.py evaluate --dataset evaluation/natural-questions --corpus analysis/output/corpus-expansion/original --out-dir analysis/output/corpus-expansion/natural-questions
```

The release already contains the prepared documents and supports offline
search. Verify the included bytes or stage a fresh acquisition:

```sh
python scripts/prepare_corpus.py validate --stage corpus
python scripts/prepare_corpus.py acquire --target 1500
python scripts/prepare_corpus.py checkpoint --target 500 --destination analysis/output/corpus-expansion/checkpoint-500
python scripts/benchmark_corpus.py --corpus analysis/output/corpus-expansion/checkpoint-500 --original analysis/output/corpus-expansion/original --output analysis/output/corpus-expansion/500.json
```

The acquisition utility uses the [pinned source configuration](../evaluation/corpus-sources.json).
It checks both official archive checksums, uses bounded retries and a
persistent cache, and requests English Wikipedia article leads and revision
metadata in paced batches of up to 20. Cache reuse reproduces those same
responses. A fresh Wikipedia acquisition uses the source's current articles
and may produce different bytes or revisions. The
[distributed manifest](../corpus/licenses/provenance.json) lists the exact
prepared bytes and their source revisions. Use the shipped TXT and the
offline validation command to reproduce this search collection exactly.

Conversion uses authored prose and, in Python, licensed examples from rendered
documentation. Wikipedia contributes full introductory sections. The source
screens exclude alternate-rights indicators, navigation, irrelevant fragments,
unsupported encodings, incomplete metadata, residual boilerplate and exact
or punctuation-and-case-normalized content duplicates. Source categories
are interleaved and each checkpoint takes a deterministic prefix. Source
links and notices live in the document metadata and
[corpus notices](../corpus/licenses/README.md). The indexed text is the title
and body. The original documents have their existing attribution.

The [expanded workload](../evaluation/expanded/queries.json) covers Any,
All, exact phrases, quoted expressions, refinements, acronyms and no-result
controls. [Provisional positive judgments](../evaluation/expanded/known-relevant.json)
were recorded from source content before inspecting ranks. Unlabeled documents
can be relevant, and the judgments lack independent human review. The
expanded evaluation therefore reports retrieval agreement, empty controls and
known-positive coverage. Precision@5, Recall@5 and MRR are reserved for the
original fixture, where the judgments cover the whole collection.

### Acquisition results

| Source | Prepared documents | TXT bytes |
| --- | ---: | ---: |
| Original Virelix corpus | 32 | 73,163 |
| MDN Web Docs | 560 | 1,941,609 |
| Python 3.11.18 documentation | 330 | 1,630,514 |
| English Wikipedia | 578 | 951,604 |
| **Total** | **1,500** | **4,596,890** |

Stack Exchange access was available, but its API attribution terms require a
visible source indication and can impose further display requirements. The
allocation was reassigned to the three verified sources to preserve the
existing application interface. [Stack Exchange API terms](https://stackoverflow.com/legal/api-terms-of-use).

The reviewed pipeline rejected 5,934 candidate occurrences. Counts include
5,201 length or low-information failures, 478 residual markup or boilerplate
failures, 99 source-rights or attribution exceptions, 83 normalized content
duplicates, 70 navigation or missing records and three excerpts that
failed the existing corpus snippet-length contract. Candidates can recur across
Wikipedia categories. A separate selection pass left eligible surplus outside
the collection to meet the size and source mix. The final loader skipped
zero files. The three snippet incompatibilities were replaced with other
licensed sections from the same source. The 500-document prefix remained
byte-identical, and the 1,000- and 1,500-document checkpoints were repeated. [Subject counts](corpus-inventory.md) and [individual source records](../corpus/licenses/provenance.json).

The official GitHub archive and the PSF's published 3.11.18 documentation
archive were used after a GitHub API probe returned 403 and an archive probe
for 3.11.9 returned 404. The archive file writes took 14.4 seconds for MDN and 4.8 seconds for Python.
The Wikipedia requests took 172.4 seconds including
pacing. The final conversion with cached sources took 38.1 seconds,
deduplication took 5.0 seconds, snippet screening and selection took 4.6 seconds, and
loader validation took 0.26 seconds on staged files. The initial live integration
took 39.1 seconds. No archive, API cache, staging directory, temporary index or
private runtime files are needed in the source package.

### Measured retrieval and scalability

WSL2, Ubuntu, CPython 3.11.16, Ryzen 7 5700U and 6.7 GiB visible RAM.
All four corpus directories were staged on the same local temporary volume.
Startup samples are three cold-index rebuilds and three warm-index reloads
through the Python server and first health response. Cold refers to an absent
index file. The OS file cache was left in its normal state. Index build
includes tokenization. Each checkpoint uses 240 indexed and 240 sequential
timings over the same 24 queries, plus 144 authenticated loopback searches
under each HTTP load profile, including response construction and
serialization. Four-client throughput includes Python thread contention.
Peak memory is process working set observed through startup and traffic,
before the separate sequential comparison. Timing also reflects activity
from other local tests during the run.

| Metric | Original | 500 | 1,000 | 1,500 |
| --- | ---: | ---: | ---: | ---: |
| Documents | 32 | 500 | 1,000 | 1,500 |
| Corpus TXT bytes | 73,163 | 1,670,465 | 3,174,701 | 4,596,890 |
| Mean / median TXT size (KiB) | 2.23 / 1.65 | 3.26 / 1.97 | 3.10 / 1.92 | 2.99 / 1.89 |
| Indexed tokens / positional entries | 10,256 | 231,151 | 435,989 | 628,546 |
| Vocabulary / posting lists | 2,497 | 11,679 | 15,901 | 19,153 |
| Term–document postings | 5,535 | 88,829 | 166,691 | 240,259 |
| Serialized position arrays (bytes) | 45,010 | 994,530 | 1,863,172 | 2,669,446 |
| Serialized index bytes | 209,957 | 3,321,348 | 6,186,949 | 8,883,207 |
| Median index build (ms) | 53.67 | 689.72 | 1,221.93 | 2,190.75 |
| Median index validation (ms) | 17.31 | 193.40 | 310.64 | 487.86 |
| Median cold / warm startup (ms) | 260.43 / 135.12 | 3,151.29 / 1,389.48 | 2,746.35 / 1,672.76 | 3,694.23 / 1,877.25 |
| HTTP median / p95 (ms) | 6.25 / 14.40 | 10.39 / 30.22 | 5.20 / 12.28 | 5.86 / 15.00 |
| Indexed median / p95 (ms) | 0.05 / 0.22 | 0.22 / 1.91 | 0.23 / 1.91 | 0.35 / 4.87 |
| Sequential median / p95 (ms) | 0.09 / 0.75 | 1.67 / 5.09 | 1.95 / 5.42 | 3.41 / 9.47 |
| Four-client HTTP median / p95 (ms) | 27.81 / 58.42 | 38.79 / 76.81 | 24.65 / 44.74 | 27.47 / 55.13 |
| Four-client search throughput (requests/s) | 111.1 | 87.1 | 137.4 | 116.7 |
| Peak observed / post-traffic working set (MiB) | 54.50 / 54.50 | 109.84 / 109.84 | 161.54 / 161.54 | 208.51 / 208.51 |

The expanded set contains 628,546 indexed positions, one per indexed token.
TXT sizes range from 899 to 21,122 bytes. Document bodies range from 95 to
2,974 words, with a mean of 401 words, median of 232 and p95 of 1,357.
The longest document is the unchanged original toolkit article.

All 5,535 term–document postings belonging to the originals retained their
term frequencies and positions at each checkpoint. All 960 repeated pairs
agreed on indexed and sequential result order, per-term frequencies and raw
scores. Exact phrases and two refinement cases agreed with the sequential
phrase and intersection checks. The out-of-vocabulary and absent-phrase
controls each returned zero documents. The phrase `application programming
interface` returned 3 results. The storage refinement returned 5 and the
HTTP refinement returned 4.

The 13 queries with provisional labels have 15 known-positive pairs. Of those
queries, 10 retrieved a known-positive document in the first five and 11
did so in the first ten. The expanded evaluation counts unlabeled matches
without adjudicating their relevance. Broad lexical matches can put an
answer below other documents, as seen for the unquoted API question and
the file-handling and classification examples. Exact adjacency and
refinement constrain the match through the existing scoring rules.

| Frozen workload | Queries | Precision@5 | Recall@5 | MRR |
| --- | ---: | ---: | ---: | ---: |
| Main, including 10 phrase cases | 38 | 0.2000 | 0.9769 | 0.9537 |
| Paired natural questions and keywords | 28 | 0.1857 | 1.0000 | 0.8846 |

The frozen corpus and dataset fingerprints, ordered IDs, raw scores and
evaluation metrics matched before and after expansion. The production
Search Quality page remains bound to the historical judgments and reports
a corpus mismatch when those judgments are used with the expanded collection.

### Checkpoint decisions

| Documents | 32 | 500 | 1,000 | 1,500 |
| --- | --- |
| 32 | Continue. All original hashes, both frozen evaluations, backend regression and startup smoke passed. The original sample establishes performance and resource headroom and retains its existing attribution. |
| 500 | Continue. Validated imported provenance, loader, HTTP startup smoke, index persistence and exact retrieval. Peak working set about 110 MiB and maximum startup 3.45 s. |
| 1,000 | Continue. The same checks passed, including concurrent HTTP retrieval. Peak working set about 162 MiB and maximum startup 3.56 s. |
| 1,500 | Continue. The reviewed set passed the same checks, native Windows startup and index reload, and the content and checksum audit. Peak working set about 209 MiB and maximum startup 5.12 s on WSL. |

The [predeclared limits](../evaluation/expanded/gate.json) were 10 s
startup, 100 ms single-client HTTP p95, 250 ms four-client HTTP p95,
600 MiB peak and 450 MiB steady working set. An earlier staging run
exceeded the existing smoke test's 10 s startup window while another
checkpoint and Chromium were running. The final reviewed run passed that
unchanged smoke test in 6.14 s total, including registration, search and
the second-server lock check. Native CPython 3.11.9 measured a median
cold-index startup of 5.59 s and a warm startup of 3.54 s for the same
1,500 files. Native single-client and four-client HTTP p95 were 27.49 ms
and 55.95 ms. Native peak working set was 192 MiB.
