#!/usr/bin/env python3
"""Stage, reproduce or integrate the reviewed external corpus using Python alone."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
import gzip
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tarfile
from tempfile import NamedTemporaryFile
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.search.loader import MAX_FILE_BYTES, load_file, parse_document_text, stable_doc_id  # noqa: E402
from backend.search.preprocess import tokenize, tokenize_with_offsets  # noqa: E402
from backend.search.snippets import make_snippet  # noqa: E402

SOURCES = ROOT / "evaluation/corpus-sources.json"
ORIGINAL = ROOT / "evaluation/original-corpus-sha256.json"
# These are the existing corpus-wide snippet regression inputs. This checks
# presentation compatibility without examining ordering or relevance.
SNIPPET_QUERIES = ("inverted index", "hash sorting", "binary search tree", "precision recall", "the")
LOCK = ROOT / "corpus/licenses/provenance.json"
RIGHTS = re.compile(
    r"\bcopyright\s*(?:[©(]|\d{4}|notice)|©\s*(?:\d|[A-Z])|\ball rights reserved\b|"
    r"\b(?:reproduced|adapted|reprinted|used) (?:with (?:the )?permission|under licen[cs]e|from (?:the )?w3c)\b|"
    r"\bpublic.domain\s+(?:source|material)|\bfair use\b|\bCC[- ]BY(?:[- ]SA)?\b",
    re.I,
)
MODIFICATIONS = {
    "mdn": "Markdown converted to plain text; macros, media, quotations, code blocks and related links removed.",
    "python": "Rendered HTML converted to plain text, with navigation, quotations and cross-reference lists omitted; coherent sections selected.",
    "wikipedia": "Article lead extracted as plain text; illustrations, references and quotations excluded.",
}


@dataclass
class Candidate:
    source: str
    title: str
    original_title: str
    category: str
    tags: tuple[str, ...]
    key: str
    url: str
    revision: str
    revision_url: str
    history_url: str
    body: str
    source_hash: str
    source_date: str = ""
    locator: str = ""


def digest(value):
    return sha256(value).hexdigest()


def json_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    temporary.replace(path)


def normalized(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


class Acquisition:
    def __init__(self, cache, agent):
        self.cache = cache
        self.agent = agent
        self.last_request = 0
        self.requests = Counter()
        self.download_seconds = 0

    def request(self, url, path, *, wiki=False):
        if path.is_file():
            return
        self.cache.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        started = time.perf_counter()
        try:
            for attempt in range(3):
                if wiki:
                    time.sleep(max(0, 1.1 - (time.monotonic() - self.last_request)))
                self.last_request = time.monotonic()
                self.requests[urlsplit(url).netloc] += 1
                retry_after = 0
                try:
                    request = Request(url, headers={"User-Agent": self.agent})
                    with urlopen(request, timeout=45) as response, temporary.open("wb") as output:
                        stream = gzip.GzipFile(fileobj=response) if response.headers.get("Content-Encoding") == "gzip" else response
                        shutil.copyfileobj(stream, output)
                    temporary.replace(path)
                    return
                except HTTPError as error:
                    if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                        raise
                    header = error.headers.get("Retry-After", "")
                    if header and not header.isdecimal():
                        from email.utils import parsedate_to_datetime
                        retry_after = max(0, (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds())
                    elif header:
                        retry_after = int(header)
                    if retry_after > 60:
                        raise
                except (URLError, TimeoutError):
                    if attempt == 2:
                        raise
                time.sleep(max(retry_after, 2 ** attempt))
        finally:
            self.download_seconds += time.perf_counter() - started
            temporary.unlink(missing_ok=True)

    def archive(self, config):
        path = self.cache / config["archive_cache"]
        self.request(config["archive"], path)
        if digest(path.read_bytes()) != config["sha256"]:
            raise ValueError(f"Official archive checksum differs: {path}")
        return path

    def wiki(self, config, **params):
        query = urlencode(dict(action="query", format="json", formatversion=2, maxlag=5,
                               prop="extracts|pageprops|revisions", exintro=1, explaintext=1,
                               exlimit=20, rvprop="ids|timestamp|content", rvslots="main", **params))
        path = self.cache / ("wiki-" + digest(query.encode())[:24] + ".json")
        self.request(config["api"] + "?" + query, path, wiki=True)
        result = json.loads(path.read_bytes())
        if "error" in result:
            path.unlink()
            raise ValueError(f"Wikimedia API returned {result['error'].get('code')}")
        return result.get("query", {}).get("pages", [])


def tidy(body):
    body = body.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    body = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", body)
    body = "\n".join(line.rstrip() for line in body.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", body).strip()


class PlainHTML(HTMLParser):
    """Capture prose and section IDs from rendered Sphinx documentation."""

    SKIP = {"script", "style", "nav", "img", "figure", "svg", "blockquote", "aside"}
    BLOCK = {"p", "dl", "dt", "dd", "li", "ul", "ol", "tr", "pre", "br", "div"}
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.main = False
        self.section = []
        self.parts = []
        self.heading = None
        self.headings = []
        self.heading_parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        cls = set(attrs.get("class", "").split())
        active = attrs.get("role") == "main"
        old_main = self.main
        self.main = self.main or active
        skip = (bool(self.stack and self.stack[-1][2]) or tag in self.SKIP or
                bool(cls & {"headerlink", "toctree-wrapper", "footnote", "sphinxsidebar"}))
        if tag not in self.VOID:
            self.stack.append((tag, old_main, skip))
        if not self.main or skip:
            return
        if tag == "section":
            self.section.append(attrs.get("id", ""))
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading = (int(tag[1]), self.section[-1] if self.section else "")
            self.heading_parts = []
        if tag in self.BLOCK:
            self.parts.append("\n" if tag in {"li", "dt", "tr", "br"} else "\n\n")
        if tag == "li":
            self.parts.append("- ")
        if tag in {"td", "th"}:
            self.parts.append("  ")

    def handle_data(self, data):
        if self.main and not (self.stack and self.stack[-1][2]):
            if self.heading:
                self.heading_parts.append(data)
            else:
                self.parts.append(data)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1][0] != tag:
            return
        _, old_main, skip = self.stack.pop()
        if self.main and not skip:
            if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and self.heading:
                self.headings.append((*self.heading, "".join(self.heading_parts).strip(), len(self.parts)))
                self.parts.extend(("\n\n", "".join(self.heading_parts).strip(), "\n\n"))
                self.heading = None
            if tag in self.BLOCK:
                self.parts.append("\n" if tag in {"li", "dt", "tr"} else "\n\n")
            if tag == "section" and self.section:
                self.section.pop()
        self.main = old_main


def markdown(body):
    body = re.split(r"(?im)^#{1,4}\s+(?:see also|specifications|browser compatibility|external links|references)\s*$", body)[0]
    body = re.sub(r"(?ms)^\s*```[^\n]*\n.*?^\s*```[^\n]*$", "", body)
    body = re.sub(r"(?m)^ *(?:>|\|).*\n?", "", body)
    body = re.sub(r"(?s)<!--.*?-->", "", body)
    body = re.sub(r"!?\[([^\]]*)\]\((?:[^()]|\([^()]*\))*\)", r"\1", body)
    body = re.sub(
        r'\{\{\s*(?:cssxref|jsxref|domxref|glossary|httpheader|httpmethod|httpstatus|rfc|'
        r'HTMLElement|HTMLAttrxRef|SVGElement|SVGAttr|WebExtAPIRef|MathMLElement|'
        r'WebAssemblyInstruction|attr|Element)\(\"([^"\n]*)\"[^\n]*?\)\s*\}\}',
        r"\1", body, flags=re.I,
    )
    body = re.sub(r"\{\{[^\n]*?\}\}", "", body)
    body = re.sub(r"(?i)</?(?:div|span|sup|sub|kbd|em|strong|code|p|a|br)(?:\s[^>]*)?/?>", "", body)
    body = re.sub(r"(?m)^#{1,6}\s+|^\s*(?:---+|\*\*\*+)\s*$", "", body)
    body = re.sub(r"(?m)^\s*\[!\w+\]\s*", "", body)
    body = body.replace("`", "").replace("**", "")
    return tidy(unescape(body))


def mdn_category(parts):
    area, *rest = parts
    if area == "api":
        interface = rest[0]
        if any(word in interface for word in ("audio", "video", "speech", "media", "canvas", "webgl", "analyser", "oscillator", "gainnode")):
            return "Browser Media APIs"
        if any(word in interface for word in ("storage", "indexeddb", "cache", "cookie", "file", "filesystem")):
            return "Web Storage"
        if any(word in interface for word in ("fetch", "request", "response", "websocket", "headers", "eventsource", "url", "streams")):
            return "Web APIs"
        if any(word in interface for word in ("performance", "worker", "observer", "scheduler")):
            return "Web Performance"
        if any(word in interface for word in ("document", "element", "node", "event", "dom", "html")):
            return "DOM"
        return "Browser APIs"
    if area == "http":
        return "HTTP"
    if area == "security":
        return "Security"
    return {"accessibility": "Accessibility and HCI", "css": "CSS", "html": "HTML",
            "javascript": "JavaScript", "performance": "Web Performance", "media": "Browser Media APIs"}.get(area)


def mdn_documents(acq, config, reject):
    path = acq.archive(config)
    revision = config["revision"]
    with tarfile.open(path, "r|gz") as archive:
        for entry in archive:
            parts = PurePosixPath(entry.name).parts
            if not (entry.isfile() and len(parts) >= 7 and parts[1:4] == ("files", "en-us", "web")
                    and parts[-1] == "index.md"):
                continue
            category = mdn_category(parts[4:-1])
            if not category:
                continue
            raw = archive.extractfile(entry).read()
            try:
                _, _, rest = raw.decode("utf-8").partition("---\n")
            except UnicodeDecodeError:
                reject("mdn", "invalid_source_utf8", entry.name)
                continue
            header, separator, body = rest.partition("\n---\n")
            fields = dict(re.findall(r"(?m)^(title|slug|page-type):[ \t]*(.+)$", header))
            title = fields.get("title", "").strip("'\"")
            slug = fields.get("slug", "")
            if not separator or not title or not slug.startswith("Web/"):
                reject("mdn", "invalid_frontmatter", entry.name)
                continue
            if RIGHTS.search(body) or re.search(r"(?i)\b(?:exploit development|payload injection|shellcode|bypass authentication)\b", body):
                reject("mdn", "rights_or_content_exception", slug)
                continue
            if re.search(r"(?i)\b(disambiguation|glossary|index of)\b", title) or "landing" in fields.get("page-type", ""):
                reject("mdn", "navigation", slug)
                continue
            location = "/".join(parts[1:])
            url = "https://developer.mozilla.org/en-US/docs/" + quote(slug, safe="/()-_.")
            yield Candidate("mdn", title, title, category, (category, parts[4]), slug, url, revision,
                            f"https://github.com/mdn/content/blob/{revision}/{location}",
                            f"https://github.com/mdn/content/commits/{revision}/{location}", markdown(body),
                            digest(raw), locator=location)


PYTHON_CATEGORIES = {
    "Data Structures": "array bisect collections enum graphlib heapq queue weakref",
    "Databases": "dbm sqlite3",
    "Computer Networks": "asyncio http.client http.cookies http.server ipaddress selectors socket socketserver urllib.parse urllib.request",
    "Operating Systems": "concurrent.futures contextvars multiprocessing os platform signal subprocess threading time",
    "File Handling": "bz2 csv fnmatch glob gzip io lzma pathlib shutil tarfile tempfile zipfile",
    "Software Engineering": "argparse configparser dataclasses doctest importlib inspect logging pdb pydoc timeit traceback unittest unittest.mock warnings",
    "Data Formats": "base64 codecs datetime decimal fractions json numbers pickle re reprlib string struct textwrap unicodedata",
    "Python": "builtins contextlib copy copyreg dis functools gc itertools operator random statistics sys types typing",
}
PYTHON_KNOWN = {name: category for category, names in PYTHON_CATEGORIES.items() for name in names.split()}


def python_documents(acq, config, reject):
    revision = config["revision"]
    with ZipFile(acq.archive(config)) as archive:
        for entry in sorted(archive.namelist()):
            parts = PurePosixPath(entry).parts
            if len(parts) != 3 or not entry.endswith(".html"):
                continue
            _, area, filename = parts
            module = filename.removesuffix(".html")
            if area not in {"tutorial", "reference", "library", "howto"}:
                continue
            if module in {"index", "contents", "bugs", "about", "security_warnings", "c_api"} or (
                    area == "howto" and module in {"urllib2", "ipaddress", "pyporting", "curses", "clinic", "enum"}):
                continue
            category = PYTHON_KNOWN.get(module, "Python")
            raw = archive.read(entry)
            parser = PlainHTML()
            try:
                parser.feed(raw.decode("utf-8"))
            except UnicodeDecodeError:
                reject("python", "invalid_source_utf8", entry)
                continue
            if not parser.headings:
                reject("python", "navigation", entry)
                continue
            level, _, original_title, start = parser.headings[0]
            if level != 1:
                reject("python", "navigation", entry)
                continue
            page = "/".join(parts[1:])
            page_url = f"https://docs.python.org/3.11/{page}"
            fixed_url = f"https://docs.python.org/release/{revision}/{page}"
            sections = parser.headings
            whole = tidy("".join(parser.parts[start + 3:]))
            ends = [len(parser.parts)] * len(sections)
            pending = []
            for index, (level, _, _, start) in enumerate(sections):
                while pending and sections[pending[-1]][0] >= level:
                    ends[pending.pop()] = start
                pending.append(index)
            covered_until = 0
            for index, (level, anchor, heading, start) in enumerate(sections):
                if (index and (level == 1 or not anchor)) or start < covered_until:
                    continue
                end = ends[index]
                subtree = whole if index == 0 else tidy("".join(parser.parts[start + 3:end]))
                if len(subtree.split()) <= 1800:
                    body = subtree
                    covered_until = end
                else:
                    boundary = sections[index + 1][3] if index + 1 < len(sections) else end
                    body = tidy("".join(parser.parts[start + 3:boundary]))
                key = page + ("#" + anchor if index else "")
                title = original_title if index == 0 else f"{original_title} · {heading}"
                if re.search(r"(?i)^(?:see also|references|credits|contents|table of contents)$", heading):
                    reject("python", "navigation", key)
                    continue
                if RIGHTS.search(body):
                    reject("python", "rights_or_content_exception", key)
                    continue
                yield Candidate("python", title, heading, category, (category, module, area), key,
                                page_url + ("#" + quote(anchor) if index else ""), revision,
                                fixed_url + ("#" + quote(anchor) if index else ""),
                                "https://github.com/python/cpython/tree/v" + revision + "/Doc",
                                body, digest(raw), locator=key)


def wiki_batches(acq, config):
    for category, titles in config["extra_titles"].items():
        yield category, acq.wiki(config, titles="|".join(titles), redirects=1)
    for category, topics in config["topics"].items():
        for topic in topics:
            yield category, acq.wiki(config, generator="categorymembers", gcmtitle="Category:" + topic,
                                     gcmtype="page", gcmlimit=20)


def wiki_documents(acq, config, reject):
    publisher = "https://en.wikipedia.org"
    for category, pages in wiki_batches(acq, config):
        for page in pages:
            title = page["title"]
            revisions = page.get("revisions", [])
            if ("disambiguation" in page.get("pageprops", {}) or not revisions or page.get("ns") != 0 or
                    re.search(r"(?i)^(?:list of |comparison of |outline of |index of |timeline of |glossary of )", title)):
                reject("wikipedia", "navigation_or_missing", title)
                continue
            revision = revisions[0]
            raw = revision["slots"]["main"].get("content", "")
            body = tidy(page.get("extract", ""))
            if (not raw or RIGHTS.search(body) or re.search(
                    r"(?i)\{\{\s*(?:copyvio|copy-paste|cc.by|attribution|source-attribution|free-content|"
                    r"paragraph-copied|from|pd-notice|wikiquote|quotebox|quote box)\b", raw) or
                    re.search(r'[“"][^”"\n]{100,}[”"]', body)):
                reject("wikipedia", "rights_or_attributed_text", title)
                continue
            revision_id = str(revision["revid"])
            url = publisher + "/wiki/" + quote(title.replace(" ", "_"), safe="_()!-.'")
            yield Candidate("wikipedia", title, title, category, (category,), str(page["pageid"]),
                            url, revision_id, publisher + "/w/index.php?oldid=" + revision_id,
                            url + "?action=history", body, digest(raw.encode()), revision["timestamp"][:10],
                            str(page["pageid"]))


def frozen_original(destination=None):
    records = json.loads(ORIGINAL.read_bytes())
    if destination:
        destination.mkdir(parents=True, exist_ok=True)
    for record in records:
        path = ROOT / "corpus" / record["filename"]
        if digest(path.read_bytes()) != record["sha256"] or stable_doc_id(path.name) != record["doc_id"]:
            raise ValueError(f"Original document changed: {path}")
        if destination:
            target = destination / path.name
            if target.exists() and digest(target.read_bytes()) != record["sha256"]:
                raise ValueError(f"Original snapshot conflict: {target}")
            if not target.exists():
                shutil.copy2(path, target)
    return records


def interleave(groups):
    while groups:
        for key in list(groups):
            group = groups[key]
            yield group.popleft()
            if not group:
                del groups[key]


def by_topic(candidates):
    subjects = defaultdict(lambda: defaultdict(deque))
    for item in candidates:
        if item.source == "mdn":
            parts = item.key.split("/")
            depth = 4 if len(parts) > 3 and parts[2] in {"Reference", "Guides"} else 3
            family = "/".join(parts[:depth])
        elif item.source == "python":
            family = item.key.split("#", 1)[0]
        else:
            family = item.key
        subjects[item.category][family].append(item)
    groups = {}
    for category, families in subjects.items():
        ordered = sorted(families, key=lambda key: digest(key.encode())) if candidates[0].source != "wikipedia" else families
        groups[category] = deque(interleave({key: families[key] for key in ordered}))
    return interleave(groups)


def render(candidate, filename, source, acquired):
    metadata = {
        "Title": candidate.title,
        "Author": source["author"],
        "Category": candidate.category,
        "Tags": ", ".join(dict.fromkeys(candidate.tags)),
        "Source": candidate.url,
        "Summary": f"Adapted from {source['organization']}. {source['license']} "
                   f"({source['license_url']}). {MODIFICATIONS[candidate.source]}",
    }
    if candidate.source_date:
        metadata["Date"] = candidate.source_date
    if any(not v or "\n" in v or "\r" in v for v in metadata.values()):
        raise ValueError("missing_or_invalid_metadata")
    output = ("\n".join(f"{k}: {v}" for k, v in metadata.items()) + "\n---\n" + candidate.body + "\n").encode("utf-8")
    if len(output) > MAX_FILE_BYTES:
        raise ValueError("unsupported_file_size")
    record = {
        "filename": filename,
        "doc_id": stable_doc_id(filename),
        "title": candidate.title,
        "original_title": candidate.original_title,
        "source": candidate.source,
        "organization": source["organization"],
        "attribution": source["author"],
        "category": candidate.category,
        "canonical_url": candidate.url,
        "revision": candidate.revision,
        "revision_url": candidate.revision_url,
        "history_url": candidate.history_url,
        "source_locator": candidate.locator,
        "license": source["license"],
        "license_url": source["license_url"],
        "license_policy": source["policy"],
        "acquired": acquired,
        "source_date": candidate.source_date or None,
        "conversion": MODIFICATIONS[candidate.source],
        "source_sha256": candidate.source_hash,
        "sha256": digest(output),
        "body_sha256": digest(candidate.body.encode("utf-8")),
        "words": len(candidate.body.split()),
        "bytes": len(output),
    }
    return output, record


def select_candidates(pool, original, config, reject):
    originals = [load_file(ROOT / "corpus" / row["filename"]) for row in original]
    seen = {
        "duplicate_content": {digest(normalized(doc.text).encode()) for doc in originals},
        "duplicate_filename": {doc.filename.casefold() for doc in originals},
        "duplicate_id": {doc.doc_id for doc in originals},
        "duplicate_url": {doc.metadata.get("source", "").casefold() for doc in originals},
        "duplicate_revision": set(),
    }
    for source in config:
        candidates = pool.get(source, [])
        for candidate in by_topic(candidates):
            body = candidate.body
            if not 95 <= len(body.split()) <= 2200 or len(set(normalized(body).split())) < 45:
                reject(source, "length_or_low_information", candidate.key)
                continue
            if ("{{" in body or "}}" in body or "\ufffd" in body or re.search(r"(?im)^\s*<(?:div|span|table)\b", body)
                    or re.search(r"(?im)^\s*(?:this article (?:needs|may|is a stub)|this section (?:needs|is empty))\b", body)):
                reject(source, "residual_markup_or_boilerplate", candidate.key)
                continue
            if urlsplit(candidate.url).scheme != "https" or not urlsplit(candidate.url).hostname:
                reject(source, "invalid_url", candidate.key)
                continue
            filename = (source + "-" + digest(candidate.key.encode())[:18] + ".txt")
            keys = {"duplicate_content": digest(normalized(body).encode()),
                    "duplicate_url": candidate.url.casefold(), "duplicate_filename": filename.casefold(),
                    "duplicate_id": stable_doc_id(filename),
                    "duplicate_revision": (source, candidate.revision, candidate.locator)}
            collision = next((name for name, key in keys.items() if key in seen[name]), None)
            if collision:
                reject(source, collision, candidate.key)
                continue
            try:
                output, record = render(candidate, filename, config[source], datetime.now(timezone.utc).date().isoformat())
            except (ValueError, UnicodeError) as error:
                reject(source, str(error), candidate.key)
                continue
            for name, key in keys.items():
                seen[name].add(key)
            yield source, output, record


def validate_stage(stage, rows):
    if len({row["doc_id"] for row in rows}) != len(rows):
        raise ValueError("Manifest contains duplicate IDs")
    for row in rows:
        path = stage / row["filename"]
        if path.name != row["filename"] or path.is_symlink() or digest(path.read_bytes()) != row["sha256"]:
            raise ValueError(f"Invalid staged document: {path}")
        document = load_file(path)
        if (document.encoding != "utf-8" or document.warnings or document.doc_id != row["doc_id"]
                or document.metadata.get("source") != row["canonical_url"] or
                digest(document.text.encode()) != row["body_sha256"]):
            raise ValueError(f"Loader rejected staged document: {path}")


def install(stage, destination, rows):
    validate_stage(stage, rows)
    existing = {path.name.casefold(): path for path in destination.glob("*.txt")}
    for row in rows:
        path = existing.get(row["filename"].casefold())
        if path and (path.is_symlink() or path.name != row["filename"] or digest(path.read_bytes()) != row["sha256"]):
            raise ValueError(f"Existing TXT conflicts with this import: {path}")
    destination.mkdir(parents=True, exist_ok=True)
    for row in rows:
        name = row["filename"]
        if name.casefold() not in existing:
            temporary = None
            try:
                with NamedTemporaryFile(dir=destination, prefix=".corpus-import-", suffix=".tmp", delete=False) as target:
                    temporary = Path(target.name)
                    target.write((stage / name).read_bytes())
                os.link(temporary, destination / name)
            except FileExistsError as error:
                raise ValueError(f"A concurrent change created {name}; existing content preserved") from error
            finally:
                if temporary:
                    temporary.unlink(missing_ok=True)


def snippet_compatible(output, queries):
    _, body = parse_document_text(output.decode("utf-8"))
    if len(" ".join(body.split())) < 240:
        return True
    tokens = tuple(tokenize_with_offsets(body))
    for terms in queries:
        snippet = make_snippet(body, terms, tokens=tokens)
        if snippet["kind"] == "match" and not 160 <= len(snippet["text"]) <= 240:
            return False
    return True


def blend(by_source, config, limit, reject):
    """Take the same deterministic prefix for every requested corpus size."""
    queues = {name: deque(rows) for name, rows in by_source.items() if rows}
    selected = Counter()
    queries = [tuple(dict.fromkeys(tokenize(query))) for query in SNIPPET_QUERIES]
    for _ in range(limit):
        while queues:
            active = [source for source in queues if selected[source] < config[source]["target"]] or list(queues)
            name = min(active, key=lambda source: (selected[source] + 1) / config[source]["target"])
            output, record = queues[name].popleft()
            if not queues[name]:
                del queues[name]
            if not snippet_compatible(output, queries):
                reject(name, "snippet_format_incompatible", record["source_locator"])
                continue
            selected[name] += 1
            yield output, record
            break
        else:
            return


def collect(config, args, acq, original):
    providers = {"mdn": mdn_documents, "python": python_documents, "wikipedia": wiki_documents}
    rejected = []
    failures = []

    def reject(source, reason, key):
        rejected.append({"source": source, "reason": reason, "source_key": key})

    pool = {}
    conversion = {}
    for source in ("wikipedia", "mdn", "python"):
        if source not in args.sources:
            continue
        started = time.perf_counter()
        network = acq.download_seconds
        pool[source] = []
        iterator = providers[source](acq, config[source], reject)
        try:
            for candidate in iterator:
                pool[source].append(candidate)
        except (OSError, ValueError) as error:
            failures.append({"source": source, "error": str(error)})
        conversion[source] = round(time.perf_counter() - started - (acq.download_seconds - network), 3)
    started = time.perf_counter()
    by_source = defaultdict(list)
    for source, output, row in select_candidates(pool, original, config, reject):
        by_source[source].append((output, row))
    deduplication = time.perf_counter() - started
    started = time.perf_counter()
    selected = list(blend(by_source, config, args.target - len(original), reject))
    screening = time.perf_counter() - started
    return selected, {
        "candidates": {key: len(pool[key]) for key in pool},
        "eligible": {key: len(by_source[key]) for key in pool},
        "selected": dict(Counter(row["source"] for _, row in selected)),
        "rejections": dict(Counter(item["reason"] for item in rejected)),
        "rejected_records": rejected,
        "acquisition_failures": failures,
        "requests": dict(acq.requests),
        "acquisition_seconds": round(acq.download_seconds, 3),
        "conversion_seconds_by_source": conversion,
        "deduplication_seconds": round(deduplication, 3),
        "snippet_screening_and_selection_seconds": round(screening, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("acquire", "validate", "freeze", "checkpoint", "integrate"))
    parser.add_argument("--cache", type=Path, default=ROOT / "analysis/output/corpus-expansion/cache")
    parser.add_argument("--stage", type=Path, default=ROOT / "analysis/output/corpus-expansion/staged")
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--manifest", type=Path, default=LOCK)
    parser.add_argument("--target", type=int, default=1500)
    parser.add_argument("--sources", nargs="+", choices=("mdn", "python", "wikipedia"), default=("mdn", "python", "wikipedia"))
    parser.add_argument("--dry-run", action="store_true", help="Validate without writing corpus TXT files.")
    args = parser.parse_args()
    try:
        original = frozen_original()
        if args.target < len(original):
            parser.error("The target must retain all original documents.")
        if args.action == "freeze":
            if not args.dry_run:
                frozen_original(args.destination or args.stage / "original")
            print(f"Verified {len(original)} original documents.")
            return 0
        if args.action == "acquire":
            config = json.loads(SOURCES.read_bytes())
            acq = Acquisition(args.cache, config["wikipedia"]["user_agent"])
            selected, report = collect(config, args, acq, original)
            if not args.dry_run:
                args.stage.mkdir(parents=True, exist_ok=True)
                for output, record in selected:
                    (args.stage / record["filename"]).write_bytes(output)
                json_write(args.stage / "provenance.json", [record for _, record in selected])
                started = time.perf_counter()
                validate_stage(args.stage, [record for _, record in selected])
                report["validation_seconds"] = round(time.perf_counter() - started, 3)
                json_write(args.stage / "acquisition-report.json", report)
            display = {key: value for key, value in report.items() if key != "rejected_records"}
            print(json.dumps(display, indent=2))
            return 0 if len(selected) == args.target - len(original) else 1
        manifest = args.stage / "provenance.json" if args.action in {"checkpoint", "integrate"} else args.manifest
        rows = json.loads(manifest.read_bytes())[:args.target - len(original)]
        if len(rows) + len(original) != args.target:
            raise ValueError("The reviewed manifest does not cover the requested size")
        validate_stage(args.stage, rows)
        if not args.dry_run and args.action == "checkpoint":
            if args.destination is None or args.destination.resolve() == (ROOT / "corpus").resolve():
                parser.error("Checkpoints require a separate --destination.")
            frozen_original(args.destination)
            install(args.stage, args.destination, rows)
        if not args.dry_run and args.action == "integrate":
            destination = ROOT / "corpus"
            install(args.stage, destination, rows)
            json_write(args.manifest, rows)
        print(f"Verified {len(original)} originals and {len(rows)} imports.")
        return 0
    except (OSError, ValueError) as error:
        print(f"Corpus preparation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
