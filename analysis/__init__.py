"""Search analytics: query-log analysis with pandas and charts with matplotlib.

Modules
-------
records      load JSON Lines query events into a validated DataFrame, reporting every rejected line
terms        query normalisation (the search engine's own tokenizer), term frequency, top terms
docfreq      document frequency and rank from the shared inverted index
zipf         rank-frequency fit on log-log axes (a Zipf-like exploration, not a proof)
performance  search volume, success rate and latency statistics; activity per day
charts       the three matplotlib figures (top terms, document frequency vs rank, latency)
report       one snapshot combining all of the above, plus CSV exports
__main__     command line: ``python -m analysis --help``

pandas and matplotlib are required only for this package; the search engine and web server run on
the standard library alone.
"""

ANALYSIS_VERSION = 1
