# Controlled relevance judgments

The [natural-question dataset](natural-questions/README.md) compares keyword
queries and their question equivalents using the same judgments for each pair.

Version 1.0 covers 38 information needs and three matching modes. The queries
were selected to include distinctive and frequent terms, phrases, broad questions,
ambiguous intent and cases with no answer. Each query states the information
need, independent of how the engine interprets the query string.

- `queries.json` holds query IDs, text, matching modes, query types and intents.
- `qrels.json` holds the ordered document IDs and one aligned grade per
  query–document pair. The per-query rationale identifies the intended evidence
  and explains important distinctions.
- `corpus_manifest.json` identifies two accepted shared-corpus snapshots by
  fingerprint and document ID. The 31-document sample can be reproduced from a
  clean checkout. The exact 32-document local snapshot adds a shared corpus file
  already present in the local copy. The file contents are outside this fixture.
- `robustness.json` exercises invalid input and normalization. These cases are
  exercised by the tests and excluded from all relevance averages.

Grades are 0 for irrelevant, 1 for partial coverage, and 2 for a clear answer to
the stated intent. The binary threshold is 2. All document columns have a grade
for every query. The 31-document snapshot selects only its own columns. The
provisional draft used direct inspection of the corpus and was frozen before
the measured runs. No independent human review has been completed.

## Review process

1. Copy the three dataset files into a new directory outside the shared corpus.
   Record the source version and select the snapshot you can reproduce.
2. Review the information need in `queries.json` and the corpus documents in a
   neutral order, without opening ranked output. A generated `corpus_manifest.json`
   maps stable IDs to document titles, lengths and content digests.
3. Record disagreements by query ID and document ID with a concise reason.
   Keep grade 1 for partial coverage. Resolve disagreements against the original
   information need and retain a review record in the repository.
4. Update the grade cells and relevant rationales with the agreed judgments.
   Change the dataset version, and change the review status to `reviewed` only
   after the documented review is complete.
5. Run `python scripts/search_quality.py validate --dataset PATH --corpus PATH`,
   then evaluate into a fresh output directory. Preserve earlier artifacts for
   comparison.

A changed collection requires a matching manifest and independently judged
coverage. Run the evaluation commands only after freezing the revised dataset.
