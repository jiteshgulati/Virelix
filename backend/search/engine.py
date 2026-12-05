"""Query processing, posting-list retrieval and term-frequency ranking.

Pipeline for one index
----------------------
1. ``parse_query`` uses the index's tokenizer, then removes query framing and
   selected stop words from ordinary searches. Exact and quoted phrases keep
   their full token sequences. Effective terms keep first-seen order.
2. ``retrieve`` reads the posting lists of the query terms only, so no document
   text is scanned:
     * ``any``    union of the posting lists unless a quoted phrase is required;
     * ``all``    intersection, starting from the rarest term (lowest df);
     * ``phrase`` intersection, then a positional check that the tokens occur
                  consecutively and in order.
3. Each candidate is scored with the term-frequency formula

        Score(d, q) = Σ_{t ∈ distinct terms of q} tf(t, d)

   Repeated query terms are scored once, so typing a word twice can't inflate
   a score. Phrase mode uses the same formula over its distinct terms.
4. ``rank`` orders hits: score descending, then normalised title, then document
   id, so equal scores always come out in the same order. Alternative sorts
   (title, date) are applied to the full result set before pagination.

A score is a count of query-term occurrences. It isn't a probability,
percentage or confidence value.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.search.preprocess import query_tokens, unique_terms

MODES = ("any", "all", "phrase")
SORTS = ("relevance", "title_asc", "title_desc", "date_desc", "date_asc")
SORT_ALIASES = {"coverage": "relevance"}   # name used by earlier clients
MAX_QUERY_CHARS = 300
MAX_TERMS = 24
MAX_REFINEMENTS = 5
MAX_REFINEMENT_CHARS = 200

RANKING_METHOD = ("Ranked by term frequency: each document's score is the total number of times "
                  "its distinct search terms occur in it. Ties are ordered by title.")


class QueryError(ValueError):
    """The query can't be searched; the message is safe to show to users."""


class RefinementError(QueryError):
    """A separate narrowing constraint could not be parsed."""


@dataclass(frozen=True)
class ParsedQuery:
    raw: str
    mode: str
    tokens: tuple[str, ...]  # original normalised sequence, including duplicates
    terms: tuple[str, ...]   # distinct effective terms, in scoring order
    phrases: tuple[tuple[str, ...], ...] = ()
    ignored_terms: tuple[str, ...] = ()

    @property
    def required_terms(self) -> tuple[str, ...]:
        if self.mode != "any":
            return self.terms
        return tuple(unique_terms(term for phrase in self.phrases for term in phrase))


@dataclass
class Hit:
    doc_id: str
    source: str
    score: int
    tf: dict                       # term -> tf for matched terms, in query order
    missing: list
    title: str
    metadata: dict = field(default_factory=dict)
    modified: str = ""

    @property
    def matched(self) -> list:
        return list(self.tf)


def normalise_mode(mode: str | None, default: str = "any") -> str:
    mode = (mode or default).strip().lower()
    if mode not in MODES:
        raise QueryError("Unknown matching mode. Use any, all or phrase.")
    return mode


def normalise_sort(sort: str | None) -> str:
    sort = SORT_ALIASES.get((sort or "relevance").strip().lower(), (sort or "relevance").strip().lower())
    if sort not in SORTS:
        raise QueryError("Unknown sort option.")
    return sort


def parse_query(raw, mode: str = "any") -> ParsedQuery:
    if raw is None or not isinstance(raw, str) or not raw.strip():
        raise QueryError("Enter a search query.")
    if len(raw) > MAX_QUERY_CHARS:
        raise QueryError(f"Queries are limited to {MAX_QUERY_CHARS} characters.")
    mode = normalise_mode(mode)
    tokens, effective, phrases = query_tokens(raw, literal=mode == "phrase")
    if not tokens:
        raise QueryError("That query has no searchable words or numbers.")
    original_terms = unique_terms(tokens)
    if len(original_terms) > MAX_TERMS:
        raise QueryError(f"Use {MAX_TERMS} distinct terms or fewer.")
    terms = tuple(unique_terms(effective))
    if not terms:
        raise QueryError("Enter a more specific search, or put literal words in quotes.")
    ignored = tuple(term for term in original_terms if term not in terms)
    return ParsedQuery(raw.strip(), mode, tokens, terms, phrases, ignored)


def parse_refinements(values) -> tuple[ParsedQuery, ...]:
    if not isinstance(values, (list, tuple)) or len(values) > MAX_REFINEMENTS:
        raise RefinementError(f"Use up to {MAX_REFINEMENTS} refinements.")
    parsed = {}
    for value in values:
        if not isinstance(value, str) or len(value) > MAX_REFINEMENT_CHARS:
            raise RefinementError(f"A refinement must have at most {MAX_REFINEMENT_CHARS} characters.")
        try:
            value.encode("utf-8")
            query = parse_query(value, "all")
        except UnicodeEncodeError:
            raise RefinementError("Enter a refinement with valid text.") from None
        except QueryError as exc:
            raise RefinementError(str(exc)) from exc
        key = (frozenset(query.terms), frozenset(query.phrases))
        parsed.setdefault(key, query)
    return tuple(parsed.values())


def contains_phrase(index, doc_id: str, tokens: tuple[str, ...]) -> bool:
    """True if ``tokens`` occur consecutively in ``doc_id`` (positions from the index)."""
    if len(tokens) == 1:
        return True
    position_sets = [set(index.postings[t][doc_id].positions) for t in tokens]
    first = index.postings[tokens[0]][doc_id].positions
    return any(all(p + i in position_sets[i] for i in range(1, len(tokens))) for p in first)


def candidate_ids(lists: dict, required: tuple[str, ...]) -> set[str]:
    """Collect candidates before positional and category checks."""
    if not required:
        candidates = set()
        for per in lists.values():
            candidates.update(per)
        return candidates
    ordered = sorted((lists[term] for term in required), key=len)
    candidates = set(ordered[0])
    for per in ordered[1:]:
        if not candidates:
            break
        candidates.intersection_update(per)
    return candidates


def retrieve(index, query: ParsedQuery, source: str, categories: set | None = None,
             *, refinements: tuple[ParsedQuery, ...] = ()) -> list[Hit]:
    """Candidate documents and their term-frequency scores, from posting lists only."""
    lists = {t: index.postings.get(t, {}) for t in query.terms}
    candidates = candidate_ids(lists, query.required_terms)
    phrases = query.phrases
    if refinements:
        required = tuple(unique_terms(t for constraint in refinements for t in constraint.terms))
        added = {t: index.postings.get(t, {}) for t in required if t not in lists}
        for per in sorted((lists[t] if t in lists else added[t] for t in required), key=len):
            candidates.intersection_update(per)
            if not candidates:
                return []
        phrases += tuple(phrase for constraint in refinements for phrase in constraint.phrases)
    if phrases:
        candidates = {d for d in candidates
                      if all(contains_phrase(index, d, phrase) for phrase in phrases)}

    hits = []
    for doc_id in candidates:
        record = index.documents[doc_id]
        if categories and (record.metadata.get("category") or "").casefold() not in categories:
            continue
        tf = {t: lists[t][doc_id].tf for t in query.terms if doc_id in lists[t]}
        hits.append(Hit(doc_id=doc_id, source=source, score=sum(tf.values()), tf=tf,
                        missing=[t for t in query.terms if t not in tf], title=record.title,
                        metadata=record.metadata, modified=record.modified))
    return hits


def rank(hits: list[Hit], sort: str = "relevance") -> list[Hit]:
    """Deterministic ordering over the complete result set (apply before paginating)."""
    sort = normalise_sort(sort)
    by_title = lambda h: (h.title.casefold(), h.doc_id)
    out = sorted(hits, key=by_title)                     # final tie-breakers first (stable sort)
    if sort == "relevance":
        out.sort(key=lambda h: -h.score)
    elif sort == "title_desc":
        out = sorted(hits, key=by_title, reverse=True)
    elif sort in ("date_desc", "date_asc"):
        date = lambda h: h.metadata.get("date") or h.modified or ""
        out.sort(key=date, reverse=sort == "date_desc")
    return out


def search(indexes: list, query: ParsedQuery, *, sort: str = "relevance", categories=None,
           refinements: tuple[ParsedQuery, ...] = ()) -> dict:
    """Search several indexes (``[(source, index), …]``) and rank the merged hits.

    Scores from different indexes are comparable because each is a plain count
    of term occurrences in one document.
    """
    wanted = {c.casefold() for c in categories} if categories else None
    hits: list[Hit] = []
    searched = 0
    seen_terms: set = set()
    for source, index in indexes:
        if index is None:
            continue
        searched += len(index.documents)
        seen_terms.update(t for t in query.terms if index.postings.get(t))
        hits.extend(retrieve(index, query, source, wanted, refinements=refinements))
    return {
        "hits": rank(hits, sort),
        "searched": searched,
        "terms_without_matches": [t for t in query.terms if t not in seen_terms],
    }
