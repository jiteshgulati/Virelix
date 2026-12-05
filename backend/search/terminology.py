"""Conservative technical aliases for suggestions and public catalog queries."""

import re

from backend.search.preprocess import query_tokens, tokenize, unique_terms

ALIASES = {
    "api": "application programming interface", "rest": "representational state transfer",
    "dbms": "database management system", "os": "operating system",
    "cpu": "central processing unit", "gpu": "graphics processing unit",
    "ram": "random access memory", "http": "hypertext transfer protocol",
    "dns": "domain name system", "sql": "structured query language",
    "tcp": "transmission control protocol", "udp": "user datagram protocol",
    "oop": "object oriented programming", "ai": "artificial intelligence",
    "ml": "machine learning", "nlp": "natural language processing",
    "html": "hypertext markup language", "css": "cascading style sheets",
    "json": "javascript object notation",
}
_DEFINITION = re.compile(r"^(?:please\s+)?(?:what\s+(?:is|are)\b|define\b|explain\b|tell me about\b)", re.I)
_CODE_FRAME = re.compile(r"^(?:please\s+)?(?:what\s+(?:is|are)\s+(?:(?:a|an|the)\s+)?|"
                         r"explain\s+the\s+concept\s+of\s+|tell\s+me\s+about\s+)", re.I)
_CONTEXT = {
    "api": {"authentication", "endpoint", "endpoints", "http", "rest", "sdk", "software", "webhook"},
    "os": {"kernel", "process", "scheduling", "software", "system"},
    "ai": {"generative", "intelligence", "machine", "model", "models"},
    "ml": {"algorithm", "dataset", "learning", "machine", "model", "training"},
    "ram": {"computer", "memory", "hardware", "ddr", "storage"},
    "rest": {"api", "http", "endpoint", "endpoints", "webhook"},
    "sql": {"database", "query", "select", "join", "null", "table"},
    "cpu": {"hardware", "processor", "computer", "cores", "scheduling"},
    "gpu": {"graphics", "hardware", "computer", "processor", "rendering"},
    "http": {"get", "post", "protocol", "request", "response", "server"},
    "dns": {"domain", "lookup", "network", "resolver", "server"},
    "css": {"html", "stylesheet", "layout", "grid", "web"},
    "html": {"css", "markup", "web", "document", "element"},
    "json": {"javascript", "object", "schema", "serialization"},
    "tcp": {"connection", "network", "packet", "protocol", "udp"},
    "udp": {"datagram", "network", "packet", "protocol", "tcp"},
    "oop": {"class", "inheritance", "object", "programming"},
    "nlp": {"language", "linguistics", "model", "tokenization"},
    "dbms": {"database", "relational", "schema", "transaction"},
}
_VISUAL = frozenset("architecture diagram diagrams illustration illustrations flowchart logo logos icon icons".split())
_TECH_VISUAL = frozenset("architecture diagram diagrams flowchart".split())
_ALIAS_WORDS = {word: tuple(tokenize(alias)) for word, alias in ALIASES.items()}


def technical_terms(raw: str, terms: tuple[str, ...]) -> tuple[str, ...]:
    """Recognize an acronym in a definition request or with supporting context."""
    available = set(terms)
    definition = bool(_DEFINITION.match(raw.strip()))
    return tuple(word for word in terms if word in ALIASES and (
        (definition and len(available) == 1) or (len(available) > 1 and available - {word} <= _TECH_VISUAL)
        or available & _CONTEXT[word]
    ))


def alias_suggestions(raw: str, terms: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(ALIASES[word] for word in technical_terms(raw, terms)[:3])


def title_refinements(titles, acronyms: tuple[str, ...]) -> list[str]:
    phrases = {}
    for title in titles:
        words = tokenize(title)
        for first, second in zip(words, words[1:]):
            if first in ALIASES and second in ALIASES and (first in acronyms or second in acronyms):
                phrases.setdefault(f'"{first} {second}"', None)
    return list(phrases)[:3]


def image_subject(raw: str) -> tuple[str, tuple[str, ...]]:
    """Return the Commons search and the technical subjects it must support."""
    _, effective, phrases = query_tokens(raw)
    if phrases:
        return raw, ()
    terms = tuple(unique_terms(effective))
    acronyms = technical_terms(raw, terms)
    if not acronyms:
        return raw, ()
    # Keep qualifiers and expand one phrase per provider request. In a compound
    # subject such as REST API, a shared domain term can match in either form.
    subject = acronyms[-1]
    return " ".join(f'"{ALIASES[word]}" {word}' if word == subject else word for word in terms), acronyms


def image_subject_evidence(acronyms: tuple[str, ...], title: str, *metadata: str) -> int:
    """Prefer direct file titles over descriptive and categorical evidence."""
    fields = (tuple(tokenize(title)), *(tuple(tokenize(value)) for value in metadata if value))
    words = {word for field in fields for word in field}
    evidence = 0
    for acronym in acronyms:
        alias = _ALIAS_WORDS[acronym]
        for i, field in enumerate(fields):
            if any(field[j:j + len(alias)] == alias for j in range(len(field) - len(alias) + 1)):
                evidence = max(evidence, 3 if i == 0 else 2)
        if acronym in words and words & (_CONTEXT[acronym] | _VISUAL | set(alias)):
            evidence = max(evidence, 1)
    return evidence


def code_catalog_query(raw: str) -> str:
    """Remove clear question introductions without retokenizing code or GitHub qualifiers."""
    match = _CODE_FRAME.match(raw)
    if not match:
        return raw
    subject = raw[match.end():].strip()
    if not subject.endswith("??"):
        subject = subject.removesuffix("?").strip()
    return subject or raw
