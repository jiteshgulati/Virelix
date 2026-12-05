"""Bounded HTTPS clients for Virelix AI and external catalogs."""
from __future__ import annotations

import http.client
import io
import json
import math
import re
import socket
import ssl
import time
import uuid
import wave
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from backend.search.terminology import code_catalog_query, image_subject, image_subject_evidence
from backend.web import HttpError

GROQ = "https://api.groq.com/openai/v1"
GROQ_USER_AGENT = "Virelix/0.1 (Groq integration)"
GPT_MODELS = {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}
SCHEMA_MODELS = GPT_MODELS | {"qwen/qwen3.8-27b", "meta-models/muse-spark-open"}
SPEECH_MODELS = {"whisper-large-v3-turbo", "whisper-large-v3"}
AUDIO_SECONDS = 20
AUDIO_RATE = 16000
AUDIO_MAX = AUDIO_RATE * AUDIO_SECONDS * 2 + 44


def objects(value):
    return (item for item in value if isinstance(item, dict)) if isinstance(value, list) else iter(())


def string(value, limit=500):
    return value.strip()[:limit] if isinstance(value, str) else ""


def absolute_url(value, *, host=None):
    if not isinstance(value, str) or not value or len(value) > 2048 or re.search(r"[\x00-\x20\x7f\\]", value):
        return ""
    try:
        p = urlsplit(value)
        if p.scheme not in {"http", "https"} or not p.hostname or p.username is not None or p.port not in {None, 80, 443}:
            return ""
        if host and (p.scheme != "https" or p.hostname != host or p.port not in {None, 443}):
            return ""
    except ValueError:
        return ""
    return value


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain(value, limit=1600):
    parser = _PlainText()
    parser.feed(string(value, limit * 4))
    parser.close()
    return " ".join(" ".join(parser.parts).split())[:limit]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ProviderError(HttpError):
    pass


def provider_error(code, *, provider_status=None, retry_after=None):
    responses = {
        "provider_credentials": (503, "The provider rejected its credentials. Contact the Virelix Owner."),
        "provider_permission": (503, "The external service denied access. Contact the Virelix Owner."),
        "provider_model": (503, "This AI capability is unavailable. Contact the Virelix Owner."),
        "provider_request": (502, "The AI service could not process this request. Contact the Virelix Owner if the problem persists."),
        "provider_payload": (413, "The provider rejected the request size. Choose less content and try again."),
        "provider_credits": (503, "The provider cannot process paid requests right now."),
        "provider_capacity": (503, "The external service is busy. Try again shortly."),
        "provider_rate": (429, "The provider is limiting requests. Try again later."),
        "provider_timeout": (504, "The provider took too long to respond. Try again."),
        "provider_unavailable": (503, "The provider is temporarily unavailable."),
        "provider_network": (503, "Virelix could not reach the provider. Check server connectivity and TLS trust."),
        "provider_dns": (503, "Virelix could not resolve the provider's address. Check server DNS."),
        "provider_tls": (503, "Virelix could not verify the provider's TLS connection. Check the server trust store."),
        "provider_response": (502, "The provider returned an incomplete or invalid response."),
        "ai_cancelled": (409, "The request was cancelled."),
    }
    status, message = responses[code]
    extra = {}
    if provider_status is not None:
        extra["provider_status"] = provider_status
    if retry_after:
        extra["retry_after_seconds"] = retry_after
    return ProviderError(status, code, message, **extra)


def check_active(deadline, cancel):
    if cancel and cancel.is_set():
        raise provider_error("ai_cancelled")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise provider_error("provider_timeout")
    return remaining


def groq_failure_code(error):
    """Recognize stable vendor codes without keeping or returning the raw error."""
    try:
        body = json.loads(error.read(8192))
        code = body["error"]["code"]
        if isinstance(code, str):
            return {
                "invalid_api_key": "provider_credentials",
                "model_decommissioned": "provider_model",
                "model_not_found": "provider_model",
                "model_permission_denied": "provider_permission",
                "insufficient_quota": "provider_credits",
            }.get(code)
    except (ValueError, TypeError, KeyError, OSError, http.client.HTTPException):
        pass
    return None


def retry_after_seconds(value):
    if value.isascii() and value.isdecimal() and len(value) < 8:
        return int(value)
    try:
        date = parsedate_to_datetime(value)
        return max(0, math.ceil(date.timestamp() - time.time())) if date.tzinfo is not None else 0
    except (TypeError, ValueError, OverflowError):
        return 0


class Transport:
    def __init__(self):
        self.opener = build_opener(_NoRedirect())

    def request(self, url, *, headers, deadline, cancel=None, data=None, retries=0):
        for attempt in range(retries + 1):
            retry_after = 0
            status = None
            try:
                with self.opener.open(Request(url, data=data, headers=headers),
                                      timeout=check_active(deadline, cancel)) as response:
                    chunks = bytearray()
                    while True:
                        check_active(deadline, cancel)
                        chunk = response.read1(65536)
                        if not chunk:
                            break
                        chunks.extend(chunk)
                        if len(chunks) > 2_000_000:
                            raise provider_error("provider_response")
                payload = json.loads(chunks)
                if not isinstance(payload, dict):
                    raise provider_error("provider_response")
                return payload
            except HTTPError as exc:
                status = exc.code
                delay = exc.headers.get("Retry-After", "")
                retry_after = retry_after_seconds(delay)
                code = {401: "provider_credentials", 403: "provider_permission", 402: "provider_credits",
                        400: "provider_request", 404: "provider_model", 413: "provider_payload", 422: "provider_request", 498: "provider_capacity",
                        429: "provider_rate"}.get(status, "provider_unavailable")
                if url.startswith(GROQ + "/") and status in {400, 403, 404, 429}:
                    code = groq_failure_code(exc) or code
                exc.close()
                if code == "provider_credits" or status not in {429, 498, 500, 502, 503, 504}:
                    raise provider_error(code, provider_status=status, retry_after=retry_after) from None
            except (OSError, URLError, http.client.HTTPException) as exc:
                reason = getattr(exc, "reason", exc)
                if isinstance(reason, ssl.SSLError):
                    raise provider_error("provider_tls") from None
                if isinstance(reason, socket.gaierror):
                    code = "provider_dns"
                else:
                    code = "provider_timeout" if isinstance(reason, TimeoutError) else "provider_network"
            except (ValueError, RecursionError):
                raise provider_error("provider_response") from None
            if attempt == retries:
                raise provider_error(code, provider_status=status, retry_after=retry_after)
            wait = max(retry_after, .3 * (2 ** attempt))
            if wait >= check_active(deadline, cancel):
                raise provider_error(code, provider_status=status, retry_after=retry_after)
            if cancel:
                cancel.wait(wait)
            else:
                time.sleep(wait)
        raise AssertionError("invalid retry limit")


def validate_wav(data):
    if len(data) > AUDIO_MAX:
        raise HttpError(413, "audio_too_large", "Record up to 20 seconds.")
    try:
        with wave.open(io.BytesIO(data), "rb") as audio:
            frames = audio.getnframes()
            if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, AUDIO_RATE):
                raise wave.Error("unsupported format")
            if not 1 <= frames <= AUDIO_RATE * AUDIO_SECONDS or len(audio.readframes(frames)) != frames * 2:
                raise wave.Error("invalid length")
    except (wave.Error, EOFError):
        raise HttpError(415, "invalid_audio", "Send up to 20 seconds of mono 16-bit PCM WAV audio at 16 kHz.") from None


class Groq:
    def __init__(self, config, transport):
        self.config = config
        self.transport = transport

    def request(self, path, *, deadline, cancel=None, body=None, content_type="application/json"):
        return self.transport.request(GROQ + path, data=body, deadline=min(deadline, time.monotonic() + self.config.timeout),
                                      cancel=cancel, retries=self.config.retries,
                                      headers={"Authorization": "Bearer " + self.config.api_key,
                                               "Content-Type": content_type, "Accept": "application/json",
                                               "User-Agent": GROQ_USER_AGENT})

    def chat(self, model, messages, *, deadline, cancel=None, schema=None, web=False, max_tokens=None):
        data = {"model": model, "messages": messages, "max_completion_tokens": max_tokens or self.config.output_tokens}
        if model in GPT_MODELS:
            data.update(reasoning_effort="low", include_reasoning=False)
        if web:
            if model not in GPT_MODELS:
                raise provider_error("provider_model")
            data.update(tools=[{"type": "browser_search"}], tool_choice="required")
        if schema and model in SCHEMA_MODELS and not web:
            data["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "virelix_response", "strict": True, "schema": schema}}
        payload = self.request("/chat/completions", body=json.dumps(data).encode(), deadline=deadline, cancel=cancel)
        choice = next(objects(payload.get("choices")), {})
        message = choice.get("message")
        if not isinstance(message, dict) or not string(message.get("content")) or choice.get("finish_reason") == "length":
            raise provider_error("provider_response")
        return message, payload.get("usage")

    def transcribe(self, data, *, deadline):
        boundary = "virelix-" + uuid.uuid4().hex
        fields = b"".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
            for key, value in (("model", self.config.transcription_model), ("response_format", "json"))
        )
        header = f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="query.wav"\r\nContent-Type: audio/wav\r\n\r\n'
        body = fields + header.encode() + data + f"\r\n--{boundary}--\r\n".encode()
        payload = self.request("/audio/transcriptions", deadline=deadline, body=body,
                               content_type=f"multipart/form-data; boundary={boundary}")
        transcript = string(payload.get("text"), 300)
        if not transcript:
            raise provider_error("provider_response")
        return transcript, payload.get("usage")


def web_sources(message):
    """Read tool metadata only. Never promote links from the generated answer."""
    seen = set()
    candidates = []
    for tool in objects(message.get("executed_tools")):
        candidates.extend(objects(tool.get("browser_results")))
        if isinstance(tool.get("search_results"), dict):
            candidates.extend(objects(tool["search_results"].get("results")))
    for annotation in objects(message.get("annotations")):
        if annotation.get("type") == "url_citation":
            item = annotation.get("url_citation", annotation)
            if isinstance(item, dict):
                candidates.append(item)
    sources = []
    for item in candidates:
        url = absolute_url(item.get("url"))
        if not url:
            continue
        parsed = urlsplit(url)
        query = tuple((key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
                      if not key.lower().startswith("utm_") and key.lower() not in {"fbclid", "gclid"})
        domain = parsed.hostname
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        key = (parsed.scheme, domain, port, parsed.path or "/", query)
        if key in seen:
            continue
        seen.add(key)
        sources.append({"title": plain(item.get("title"), 220) or domain, "url": url, "domain": domain,
                        "excerpt": plain(item.get("content") or item.get("snippet"), 900),
                        "date": string(item.get("published_date"), 48), "source": "web"})
        if len(sources) == 8:
            break
    return sources


_BITMAP = {"image/jpeg", "image/png", "image/webp", "image/gif"}


def _image_asset_keys(page, info, source, original, thumb):
    keys = {("file-page", unquote(urlsplit(source).path).replace(" ", "_"))}
    if type(page.get("pageid")) is int and page["pageid"] > 0:
        keys.add(("page-id", page["pageid"]))
    digest = info.get("sha1")
    if isinstance(digest, str) and re.fullmatch(r"[a-zA-Z0-9]{25,40}", digest):
        keys.add(("hash", digest.lower()))
    if original:
        keys.add(("asset", unquote(urlsplit(original).path)))
    if thumb:
        path = unquote(urlsplit(thumb).path)
        match = re.fullmatch(r"(/wikipedia/commons)/thumb(/[^/]+/[^/]+/[^/]+)/[^/]+", path)
        keys.add(("asset", "".join(match.groups()) if match else path))
    return keys


def _metadata(info, key):
    meta = info.get("extmetadata")
    entry = meta.get(key) if isinstance(meta, dict) else None
    return entry.get("value") if isinstance(entry, dict) else None


class Catalogs:
    """Public repository and image search. All destinations are fixed."""
    def __init__(self, config, transport):
        self.config = config
        self.transport = transport

    def read(self, url, params, deadline, **headers):
        contact = self.config.contact
        agent = "Virelix/0.1 (document search)"
        if contact:
            agent += " (" + contact + ")"
        return self.transport.request(url + "?" + urlencode(params), deadline=deadline,
                                      headers={"User-Agent": agent, "Accept": "application/json", **headers})

    def code(self, query, deadline):
        data = self.read("https://api.github.com/search/repositories", {"q": code_catalog_query(query), "per_page": 10}, deadline,
                         Accept="application/vnd.github+json")
        if not isinstance(data.get("items"), list):
            raise provider_error("provider_response")
        results = []
        for item in objects(data["items"]):
            url = absolute_url(item.get("html_url"), host="github.com")
            title = string(item.get("full_name"))
            license_info = item.get("license")
            if url and title and not item.get("private"):
                results.append({"title": title, "url": url, "source": "GitHub",
                                "excerpt": string(item.get("description"), 900), "language": string(item.get("language")),
                                "license": string(license_info.get("spdx_id")) if isinstance(license_info, dict) else ""})
        return results[:10]

    def images(self, query, deadline):
        subject, acronyms = image_subject(query)
        data = self.read("https://commons.wikimedia.org/w/api.php", {
            "action": "query", "generator": "search", "gsrnamespace": 6,
            "gsrsearch": subject if acronyms else subject + " filetype:bitmap",
            "gsrlimit": 12, "prop": "imageinfo", "iiprop": "url|size|mime|sha1|extmetadata", "iiurlwidth": 500,
            "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl|ImageDescription|Categories|ObjectName",
            "format": "json", "formatversion": 2,
        }, deadline)
        if "error" in data:
            raise provider_error("provider_response")
        query_data = data.get("query", {})
        if not isinstance(query_data, dict) or not isinstance(query_data.get("pages", []), list):
            raise provider_error("provider_response")
        candidates = []
        pages = sorted(objects(query_data.get("pages")), key=lambda row: row.get("index") if type(row.get("index")) is int else 999)
        for page in pages:
            info = next(objects(page.get("imageinfo")), {})
            original = absolute_url(info.get("descriptionurl"), host="commons.wikimedia.org")
            thumb = (absolute_url(info.get("thumburl"), host="thumb.wikimedia.org")
                     or absolute_url(info.get("thumburl"), host="upload.wikimedia.org"))
            full = absolute_url(info.get("url"), host="upload.wikimedia.org")
            mime = string(info.get("mime"))
            # Commons renders SVG diagrams as PNG thumbnails. Only a raster
            # thumbnail is eligible for display. The original remains a link.
            raster_svg = mime == "image/svg+xml" and urlsplit(thumb).path.lower().endswith(".png")
            if not original or not (mime in _BITMAP and (thumb or full) or acronyms and raster_svg):
                continue
            title = string(page.get("title")).removeprefix("File:") or "Image"
            excerpt = plain(_metadata(info, "ImageDescription"), 900)
            evidence = 0
            if acronyms:
                evidence = image_subject_evidence(acronyms, title, excerpt, plain(_metadata(info, "Categories"), 1800),
                                                  plain(_metadata(info, "ObjectName"), 240))
                if not evidence:
                    continue
            view = {"title": title, "url": original, "thumbnail": thumb, "original_url": full, "source": "Wikimedia Commons",
                    "excerpt": excerpt, "license": plain(_metadata(info, "LicenseShortName"), 120),
                    "license_url": absolute_url(_metadata(info, "LicenseUrl")), "creator": plain(_metadata(info, "Artist"), 180),
                    "width": info.get("width") if type(info.get("width")) is int else None,
                    "height": info.get("height") if type(info.get("height")) is int else None}
            candidates.append((evidence, _image_asset_keys(page, info, original, full, thumb), view))
        seen = set()
        results = []
        for _, keys, view in sorted(candidates, key=lambda candidate: -candidate[0]):
            if not seen & keys:
                results.append(view)
            seen.update(keys)
        return results[:12]
