# Virelix demonstration

Use a development server with a separate data directory. Choose an unused
directory and the checked-in corpus. Keep `VIRELIX_DEV_MAILBOX_KEY` local and use
synthetic email addresses for a member and the Owner.

```bash
VIRELIX_ENV=development VIRELIX_DATA_DIR=analysis/output/demo-data OWNER_EMAIL=owner@example.test python run.py
```

In PowerShell, set `$env:VIRELIX_ENV = "development"`,
`$env:VIRELIX_DATA_DIR = "analysis/output/demo-data"`, and
`$env:OWNER_EMAIL = "owner@example.test"`, then run `py run.py`.
Use the documented development mailbox to open the verification link.
[Account setup and roles](roles-and-onboarding.md)

1. Register a demo member, verify the address, and search for `inverted index`.
   Compare Any term, All terms, and Exact phrase. Open a result and inspect the
   highlighted words and raw counts in the Retrieval panel. Repeat `index` in
   the same matching mode to demonstrate that its frequency contributes once.
2. Use the floating filters for subject, source and matching mode. Save a
   result and add it to a collection. Upload a small synthetic text file with a
   unique term, search the private scope, and confirm an independent demo account
   sees none of the private results.
3. Sign in as the demo Owner. Use Global documents and Index management to
   inspect the corpus and rebuild the index. Use Search Analytics with the
   controlled benchmark trace selected. Keep usage collection off unless the
   demonstration specifically calls for consented usage.
4. In Search Quality, run an evaluation and open the query `term frequency`
   under Exact phrase. In the bundled evaluation it has one relevant document,
   at rank two, yielding 0.200 Precision@5, 1.000 Recall@5 and 0.500 reciprocal
   rank. The dashboard’s MRR averages reciprocal rank over eligible queries.
   The `quaternion interpolation` case has no known relevant documents and
   demonstrates the undefined Recall and reciprocal-rank display.
5. Run the retrieval benchmark, compare its medians and download the CSV.
   Explain that this comparison uses equivalent warm in-memory work. Follow
   [Search Quality](search-quality.md) to generate chart files.
6. If Groq is authorized, run Test connection in Settings → AI settings and
   use a synthetic or public query in AI Overview. If the provider is
   unavailable, the local results and the document excerpts remain usable.
