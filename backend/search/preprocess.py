"""Text preprocessing.

Pipeline, applied in this order:

1. Unicode NFKC normalisation (folds full-width forms, ligatures such as "ﬁ").
2. Lowercase conversion (``str.casefold`` for language-aware folding).
3. Apostrophe removal inside words ("don't" -> "dont", "user's" -> "users").
4. Punctuation handling: every character that is not a letter or digit
   becomes a space, so "full-text", "full_text" and "full/text" all split.
5. Whitespace normalisation (runs of any whitespace collapse to one space).
6. Tokenisation on single spaces.

The search index keeps stop words and positions. The separate query policy
discards only selected framing and grammatical tokens during ordinary search.

``tokenize_with_offsets`` applies the same pipeline but also reports where each
token sits in the original text, so snippets can highlight exactly the words
the index matched.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable

_APOSTROPHES = re.compile(r"(?<=\w)['’`](?=\w)")
_NON_ALNUM = re.compile(r"[^0-9a-zÀ-ɏͰ-ϿЀ-ӿ]+")
_ALNUM_RUN = re.compile(r"[0-9a-zÀ-ɏͰ-ϿЀ-ӿ]+")
_WS = re.compile(r"\s+")
_QUOTED = re.compile(r'("[^"]*"|“[^”]*”|＂[^＂]*＂|`[^`]*`)')
_DEFINE_DIRECTIVE = re.compile(r"^\s*#\s*define\b", re.IGNORECASE)

QUERY_POLICY = "contextual-english-v1"
# The legacy list below is for optional document tokenization. The query policy
# is smaller and keeps negation, abbreviations and technical contexts intact.
QUERY_STOPWORDS = frozenset(
    """a an the am is are was were be been being what which how why who when where
    of to for from in on at with as me my you your it its please about do does did
    i we our can could would should and or between""".split()
)
_OPERATOR_WORDS = frozenset(("and", "or", "as", "for", "from", "in", "is", "on", "where", "with"))
_OPERATOR_CONTEXT = frozenset(("operator", "operators", "keyword", "keywords", "clause", "condition",
                               "statement", "loop", "null", "alias", "join"))
_SQL_CONTEXT = frozenset(("select", "where", "join", "query", "null", "insert", "update", "delete"))
_BOOLEAN_OPERATORS = frozenset(("and", "or", "not", "xor"))
_FRAMES = {
    "what": ("what is the difference between", "what are the differences between",
             "what do you mean by", "what is", "what are", "what does", "what do"),
    "how": ("how does", "how do", "how are", "how to"),
    "explain": ("explain the concept of", "explain the difference between", "explain"),
    "define": ("define",),
    "tell": ("tell me about",),
    "give": ("give me information about", "give me an overview of"),
}
_FRAMES = {word: tuple(tuple(frame.split()) for frame in frames) for word, frames in _FRAMES.items()}
_FRAMING_SUFFIX = {("how", "does"): "work", ("how", "do"): "work", ("what", "does"): "mean", ("what", "do"): "mean"}

# A compact English stop-word list (articles, auxiliaries, pronouns, prepositions).
STOPWORDS = frozenset(
    """a about above after again against all am an and any are as at be because been
    before being below between both but by can could did do does doing down during each
    few for from further had has have having he her here hers herself him himself his how
    i if in into is it its itself just me more most my myself no nor not now of off on once
    only or other our ours ourselves out over own same she should so some such than that the
    their theirs them themselves then there these they this those through to too under until
    up very was we were what when where which while who whom why will with would you your
    yours yourself yourselves""".split()
)


def normalize_text(text: str | None) -> str:
    """Return lowercase, punctuation-free, whitespace-normalised text."""
    if not text:
        return ""
    if not isinstance(text, str):
        raise TypeError("normalize_text expects str")
    text = unicodedata.normalize("NFKC", text).casefold()
    text = _APOSTROPHES.sub("", text)
    text = _NON_ALNUM.sub(" ", text)
    return _WS.sub(" ", text).strip()


def tokenize(text: str | None, *, remove_stopwords: bool = False, min_length: int = 1) -> list[str]:
    """Split text into normalised tokens, preserving order and duplicates."""
    normalized = normalize_text(text)
    if not normalized:
        return []
    tokens = normalized.split(" ")
    if min_length > 1:
        tokens = [t for t in tokens if len(t) >= min_length]
    if remove_stopwords:
        tokens = [t for t in tokens if t not in STOPWORDS]
    return tokens


def _strip_framing(parts: list[tuple[str, ...]], raw: str) -> None:
    first = parts[0]
    if not first:
        return
    if first[0] == "please" and len(first) > 1:
        first = first[1:]
    if (first[:2] in (("explain", "analyze"), ("explain", "analyse"), ("explain", "plan"))
            or first[:3] == ("explain", "query", "plan") or _DEFINE_DIRECTIVE.match(raw)):
        return
    for prefix in _FRAMES.get(first[0], ()):
        if first[:len(prefix)] != prefix or (len(first) == 1 and len(parts) == 1):
            continue
        parts[0] = first[len(prefix):]
        if (parts[-1] and parts[-1][-1] == _FRAMING_SUFFIX.get(prefix)
                and (any(parts[1::2]) or any(word not in QUERY_STOPWORDS for word in parts[-1][:-1]))):
            parts[-1] = parts[-1][:-1]
        return


def _filtered_words(words: tuple[str, ...], *, standalone: bool) -> Iterable[str]:
    sql = (("sql" in words and any(word in _SQL_CONTEXT for word in words))
           or (words[:1] == ("select",) and "from" in words))
    boolean = "boolean" in words or _BOOLEAN_OPERATORS.issuperset(words)
    for i, word in enumerate(words):
        if word not in QUERY_STOPWORDS:
            yield word
        elif word in _OPERATOR_WORDS and (
            (standalone and len(words) == 1) or sql or (boolean and word in ("and", "or"))
            or (i + 1 < len(words) and words[i + 1] in _OPERATOR_CONTEXT)
            or words[i:i + 3] == ("is", "not", "null")
        ):
            yield word


def query_tokens(text: str, *, literal: bool = False) -> tuple[
    tuple[str, ...], tuple[str, ...], tuple[tuple[str, ...], ...],
]:
    """Return the original token sequence, effective tokens and required phrases."""
    if literal:
        tokens = tuple(tokenize(text))
        return tokens, tokens, (tokens,) if tokens else ()
    parts = [tuple(tokenize(part)) for part in _QUOTED.split(text)]
    tokens = parts[0] if len(parts) == 1 else tuple(word for part in parts for word in part)
    _strip_framing(parts, text)
    phrases = tuple(dict.fromkeys(part for part in parts[1::2] if part))
    effective = tuple(word for i, part in enumerate(parts)
                      for word in (part if i % 2 else _filtered_words(part, standalone=len(parts) == 1)))
    return tokens, effective, phrases


def tokenize_with_offsets(text: str | None) -> list[tuple[str, int, int]]:
    """``[(token, start, end), …]`` where ``text[start:end]`` is the token's raw span.

    The token strings are the same as ``tokenize(text)``. Each base character is
    normalised together with any combining marks that follow it, so the
    normalised text can be mapped back to positions in the original.
    """
    if not text:
        return []
    if text.isascii() and not _APOSTROPHES.search(text):
        # ASCII folding preserves each character's position in the original text.
        return [(match.group(), match.start(), match.end()) for match in _ALNUM_RUN.finditer(text.lower())]
    chars: list[str] = []          # normalised characters
    origin: list[tuple] = []       # raw (start, end) of the cluster each came from
    i, n = 0, len(text)
    while i < n:
        j = i + 1
        while j < n and unicodedata.combining(text[j]):
            j += 1
        for ch in unicodedata.normalize("NFKC", text[i:j]).casefold():
            chars.append(ch)
            origin.append((i, j))
        i = j
    folded = "".join(chars)
    drop = {m.start() for m in _APOSTROPHES.finditer(folded)}
    if drop:
        chars = [c for k, c in enumerate(chars) if k not in drop]
        origin = [o for k, o in enumerate(origin) if k not in drop]
        folded = "".join(chars)
    return [(m.group(), origin[m.start()][0], origin[m.end() - 1][1]) for m in _ALNUM_RUN.finditer(folded)]


def unique_terms(tokens: Iterable[str]) -> list[str]:
    """Deduplicate while keeping first-seen order (useful for query terms)."""
    seen: set[str] = set()
    out = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def split_sentences(text: str) -> list[str]:
    """Rough sentence splitter used by the extractive overview preview."""
    text = _WS.sub(" ", text or "").strip()
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", text)
    return [p.strip() for p in parts if p.strip()]
