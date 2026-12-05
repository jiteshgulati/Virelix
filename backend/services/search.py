"""Search orchestration: shared and private indexes → ranked, filtered, paginated results.

Only the posting lists of the query terms are read to find and score candidates.
Document text is read afterwards, and only for the results on the requested page
(and for the extractive overview).
"""

from __future__ import annotations

import math
import time

from backend.search import engine
from backend.search.overview import lead_excerpt, overview
from backend.search.preprocess import tokenize
from backend.search.snippets import document_tokens, make_snippet
from backend.search.terminology import ALIASES, technical_terms, title_refinements

SOURCES = ("corpus", "attachments")


class SearchService:
    def __init__(self, corpus, workspace):
        self.corpus = corpus
        self.workspace = workspace

    def _indexes(self, user_id: str, sources: list) -> tuple[list, dict]:
        """``[(source, index)]`` plus a ``(source, doc_id) -> Document`` lookup, for the caller only."""
        indexes, docs = [], {}
        if "corpus" in sources:
            index, by_id = self.corpus.snapshot()
            if index is None:
                raise engine.QueryError("The search index isn't available right now. Try again shortly.")
            indexes.append(("corpus", index))
            docs["corpus"] = by_id
        if "attachments" in sources:
            index, by_id = self.workspace.private_index(user_id)
            indexes.append(("attachment", index))
            docs["attachment"] = by_id
        return indexes, docs

    def search(self, user_id: str, raw_query: str, *, mode: str, sources: list, categories: list,
               sort: str, page: int, per_page: int, refine=()) -> dict:
        started = time.perf_counter()
        query = engine.parse_query(raw_query, mode)
        refinements = engine.parse_refinements(refine) if refine else ()
        sort = engine.normalise_sort(sort)
        indexes, docs = self._indexes(user_id, sources)
        found = engine.search(indexes, query, sort=sort, categories=categories, refinements=refinements)
        hits = found["hits"]
        total = len(hits)
        pages = max(1, math.ceil(total / per_page))
        page = max(1, min(page, pages))
        window = hits[(page - 1) * per_page: page * per_page]
        by_source = dict(indexes)
        results = [self._result_view(h, docs[h.source][h.doc_id], query, index=by_source[h.source]) for h in window]
        acronyms = technical_terms(query.raw, query.terms) if not query.phrases else ()
        suggestions = title_refinements((result["title"] for result in results), acronyms) if acronyms else []
        already_required = {phrase for constraint in refinements for phrase in constraint.phrases}
        elapsed_ms = (time.perf_counter() - started) * 1000
        return {
            "query": query.raw,
            "terms": list(query.terms),
            "ignored_terms": list(query.ignored_terms),
            "phrases": [list(phrase) for phrase in query.phrases],
            "refinements": [constraint.raw for constraint in refinements],
            "related_phrases": [ALIASES[word] for word in acronyms[:3]],
            "suggested_refinements": [phrase for phrase in suggestions if tuple(tokenize(phrase)) not in already_required],
            "mode": query.mode,
            "sort": sort,
            "page": page,
            "per_page": per_page,
            "pages": pages,
            "total": total,
            "searched": found["searched"],
            "terms_without_matches": found["terms_without_matches"],
            "ranking": "term_frequency",
            "method": engine.RANKING_METHOD,
            "results": results,
            "response_time_ms": round(elapsed_ms, 2),
            # Internal: the unrounded measurement and token count for search telemetry. The search
            # handler removes both before responding.
            "elapsed_ms": elapsed_ms,
            "token_count": len(query.tokens),
        }

    @staticmethod
    def _result_view(hit: engine.Hit, doc, query: engine.ParsedQuery, *, index) -> dict:
        meta = doc.metadata or {}
        title_words = set(tokenize(doc.title))
        return {
            "doc_id": hit.doc_id,
            "title": doc.title,
            "source": hit.source,
            "filename": doc.filename,
            "category": meta.get("category"),
            "author": meta.get("author"),
            "date": meta.get("date"),
            "tags": meta.get("tags") or [],
            "score": hit.score,
            "term_frequencies": dict(hit.tf),
            "matched_terms": hit.matched,
            "title_matches": [term for term in hit.tf if term in title_words],
            "terms_together": (not query.phrases and len(query.terms) > 1 and not hit.missing
                               and engine.contains_phrase(index, hit.doc_id, query.terms)),
            "missing_terms": hit.missing,
            "snippet": make_snippet(doc.text, query.terms, phrases=query.phrases, tokens=document_tokens(doc)),
            "excerpt": meta.get("summary") or lead_excerpt(doc.text),
            "excerpt_kind": "summary" if meta.get("summary") else "opening",
            "word_count": len(doc.text.split()),
        }

    def overview(self, raw_query: str, mode: str) -> dict:
        """Extractive overview over the shared corpus, using the same ranked retrieval."""
        query = engine.parse_query(raw_query, mode)
        index, by_id = self.corpus.snapshot()
        if index is None:
            raise engine.QueryError("The search index isn't available right now. Try again shortly.")
        hits = engine.search([("corpus", index)], query)["hits"]
        ranked_docs = [(h.doc_id, by_id[h.doc_id].title, "corpus", by_id[h.doc_id].text)
                       for h in hits[:20] if h.doc_id in by_id]
        return overview(ranked_docs, query.terms, query=query.raw, mode=query.mode, matching_documents=len(hits))
