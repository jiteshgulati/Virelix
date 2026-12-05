# Natural questions and keyword queries

Version `natural-questions-1.0` covers 14 information needs. Each has a keyword
query and a naturally phrased equivalent in the same search mode. The pairs
include Any terms and All terms, short questions, instructions, a comparison and
a question with no known relevant document. Exact phrase regression uses the
10 separate phrase cases in the [main dataset](../README.md).

The information needs, grades and written rationales reuse the corresponding
entries in the main dataset (`q01`, `q03`, `q05`, `q06`, `q09`, `q11`, `q13`,
`q17`, `q18`, `q21`, `q23`, `q27`, `q30`, `q36`). Both members of each pair
inherit the same judgments. The original grades came from corpus inspection
against the written information needs, and the paired dataset was frozen
before the preprocessing change. The grades remain provisional and have no
independent human review. Review against the corpus and the written intent
without consulting the rankings.

The binary relevance threshold is grade 2. The supported 31-document and
32-document snapshots have complete judgments for all 28 queries. Precision
uses five slots even for short result lists. Recall and MRR exclude the
no-known-relevant query in each family. The [study](../../docs/query-preprocessing.md)
records the measured snapshot and commands to reproduce the comparison.
