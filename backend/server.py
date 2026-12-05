"""HTTP server: API dispatch, whitelisted static assets and SPA fallback."""

from __future__ import annotations

import gzip
import mimetypes
import sys
import threading
from base64 import b64encode
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from backend import __version__
from backend.app import MAX_RAW_UPLOAD, App
from backend.security import new_token
from backend.services.google_identity import BUTTON_WIDTHS
from backend.storage import DataDirInUse, DataDirLock
from backend.web import HttpError, Request, Response, error_response

SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self'; "
                                "img-src 'self' data: https://upload.wikimedia.org https://thumb.wikimedia.org; "
                                "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; "
                                "form-action 'self'; frame-ancestors 'none'"),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(self), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
GOOGLE_PAGES = {"login", "register", "connect-google"}
GOOGLE_WEB = "https://accounts.google.com/gsi/"
# Allow only the sizing attributes rendered by GIS for supported button widths.
GOOGLE_SIZING_STYLES = " ".join(
    f"'sha256-{b64encode(sha256(f'width:{width}px; max-width:400px; min-width:min-content;'.encode()).digest()).decode()}'"
    for width in BUTTON_WIDTHS
)
GOOGLE_CSP = (SECURITY_HEADERS["Content-Security-Policy"]
              .replace("script-src 'self'", f"script-src 'self' {GOOGLE_WEB}client")
              .replace("style-src 'self'", f"style-src 'self' {GOOGLE_WEB}style; "
                                         f"style-src-attr 'unsafe-hashes' {GOOGLE_SIZING_STYLES}")
              .replace("connect-src 'self'", f"connect-src 'self' {GOOGLE_WEB}; frame-src {GOOGLE_WEB}"))
STATIC_TYPES = {".css", ".js", ".woff2", ".svg", ".png", ".ico", ".txt", ".webmanifest", ".json"}
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/svg+xml", ".svg")
ROOT_FILES = {"favicon.svg", "robots.txt"}   # the only files served from outside assets/


def static_target(frontend: Path, index_html: Path, rel: str) -> Path | None:
    """The file answering a non-API GET for ``rel`` (decoded, without the leading slash), or None for 404.

    Files are served only from ``assets/`` (plus ``ROOT_FILES``), inside the frontend folder and with an
    allow-listed suffix. Any other path that names a file is refused; everything else is a client-side
    route and receives the application document.
    """
    if rel.startswith("assets/") or rel in ROOT_FILES:
        candidate = (frontend / rel).resolve()
        if candidate.is_relative_to(frontend) and candidate.is_file() and candidate.suffix in STATIC_TYPES:
            return candidate
        return None
    if "." in rel.rsplit("/", 1)[-1]:
        return None
    return index_html


def asset_etag(stat) -> str:
    """A weak validator for a static file, from its size and modification time.

    Browsers send it back in ``If-None-Match`` and receive 304 Not Modified while the
    file is unchanged, so repeat visits revalidate instead of downloading every asset.
    """
    return f'W/"{stat.st_size:x}-{stat.st_mtime_ns:x}"'


COMPRESSIBLE = {".css", ".js", ".svg", ".json", ".txt", ".webmanifest"}   # fonts and images are already compressed
_compressed: dict[tuple, bytes] = {}
_compressed_lock = threading.Lock()


def accepts_gzip(header: str | None) -> bool:
    """True when ``Accept-Encoding`` lists ``gzip`` with a non-zero quality."""
    for part in (header or "").split(","):
        name, _, params = part.partition(";")
        if name.strip().lower() != "gzip":
            continue
        for param in params.split(";"):
            key, _, value = param.partition("=")
            if key.strip().lower() == "q":
                try:
                    return float(value) > 0
                except ValueError:
                    return False
        return True
    return False


def gzipped(path: Path, stat, body: bytes) -> bytes:
    """Gzip bytes for one version of a static file, compressed once and kept in memory.

    Keyed by path, size and modification time, so an edited file is compressed afresh.
    The output is deterministic (no timestamp in the gzip header).
    """
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    with _compressed_lock:
        cached = _compressed.get(key)
    if cached is None:
        cached = gzip.compress(body, compresslevel=6, mtime=0)
        with _compressed_lock:
            if len(_compressed) >= 512:
                _compressed.clear()
            _compressed[key] = cached
    return cached


def etag_matches(header: str | None, etag: str) -> bool:
    """Weak comparison of an ``If-None-Match`` header with ``etag`` (RFC 9110 section 13.1.2)."""
    if not header:
        return False
    if header.strip() == "*":
        return True
    tag = etag.removeprefix("W/")
    return any(candidate.strip().removeprefix("W/") == tag for candidate in header.split(","))


def make_handler(app: App):
    frontend = app.cfg.frontend_dir.resolve()
    index_html = frontend / "index.html"

    class Handler(BaseHTTPRequestHandler):
        server_version = "Virelix"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quieter, single-line logs
            if not app.cfg.quiet:
                sys.stderr.write(f"[virelix] {self.address_string()} {fmt % args}\n")

        def log_request(self, code="-", size="-"):
            self.log_message("%s %s %s", self.command, self.path.split("?", 1)[0], code)

        def _send(self, resp: Response, head_only: bool = False) -> None:
            self.send_response(resp.status)
            self.send_header("Content-Type", resp.content_type)
            self.send_header("Content-Length", str(len(resp.body)))
            for k, v in {**SECURITY_HEADERS, **resp.headers}.items():
                self.send_header(k, v)
            for cookie in resp.cookies:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            if not head_only:
                self.wfile.write(resp.body)

        def _send_not_modified(self, headers: dict) -> None:
            """304 for a revalidated static asset: validators and caching headers, no body."""
            self.send_response(304)
            for k, v in {**SECURITY_HEADERS, **headers}.items():
                self.send_header(k, v)
            self.end_headers()

        def _body(self) -> bytes:
            length = self.headers.get("Content-Length")
            if not length:
                return b""
            try:
                n = int(length)
            except ValueError:
                raise HttpError(400, "invalid_request", "Invalid Content-Length.")
            if n < 0 or n > MAX_RAW_UPLOAD:
                raise HttpError(413, "payload_too_large", "Request body is too large.")
            return self.rfile.read(n)

        def _dispatch(self, method: str) -> None:
            path = self.path.split("?", 1)[0]
            if path.startswith("/api/"):
                try:
                    body = self._body()
                except HttpError as err:
                    self.close_connection = True
                    self._send(error_response(err))
                    return
                req = Request.build(method, self.path, dict(self.headers.items()), body, self.client_address[0])
                self._send(app.handle(req), head_only=method == "HEAD")
                return
            if method not in {"GET", "HEAD"}:
                self._send(error_response(HttpError(405, "method_not_allowed", "Method not allowed.")))
                return
            self._static(path, head_only=method == "HEAD")

        def _static(self, path: str, head_only: bool) -> None:
            rel = unquote(path).lstrip("/")
            target = static_target(frontend, index_html, rel)
            if target is None:
                self._send(Response(404, b"Not found", "text/plain; charset=utf-8"), head_only)
                return
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in {"application/json", "image/svg+xml"}:
                ctype += "; charset=utf-8"
            cache = "no-cache" if target == index_html or app.cfg.is_development else "public, max-age=3600"
            headers = {"Cache-Control": cache}
            stat = None
            if target != index_html:  # the application document can carry a per-response nonce
                stat = target.stat()
                headers["ETag"] = asset_etag(stat)
                if target.suffix in COMPRESSIBLE:
                    headers["Vary"] = "Accept-Encoding"
                if etag_matches(self.headers.get("If-None-Match"), headers["ETag"]):
                    self._send_not_modified(headers)
                    return
            body = target.read_bytes()
            if stat is not None and target.suffix in COMPRESSIBLE and accepts_gzip(self.headers.get("Accept-Encoding")):
                body = gzipped(target, stat, body)
                headers["Content-Encoding"] = "gzip"
            if target == index_html and rel.rstrip("/") in GOOGLE_PAGES and app.google.available:
                nonce = new_token(24)
                body = body.replace(b'<script type="module" src="/assets/js/main.js">',
                                    f'<script type="module" src="/assets/js/main.js" nonce="{nonce}">'.encode(), 1)
                policy = GOOGLE_CSP.replace(f"{GOOGLE_WEB}style", f"{GOOGLE_WEB}style 'nonce-{nonce}'")
                headers.update({"Content-Security-Policy": policy, "Cache-Control": "no-store",
                                "Cross-Origin-Opener-Policy": "same-origin-allow-popups",
                                "Referrer-Policy": "origin"})
            self._send(Response(200, body, ctype, headers), head_only)

        def do_GET(self):
            self._dispatch("GET")

        def do_HEAD(self):
            self._dispatch("HEAD")

        def do_POST(self):
            self._dispatch("POST")

        def do_PATCH(self):
            self._dispatch("PATCH")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_DELETE(self):
            self._dispatch("DELETE")

    return Handler


class VirelixServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        # Browsers routinely abort in-flight requests when navigating; that isn't a server fault.
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


def create_server(cfg) -> tuple[VirelixServer, App]:
    app = App(cfg)
    server = VirelixServer((cfg.host, cfg.port), make_handler(app))
    return server, app


OWNER_CONFLICTS = {
    "multiple_owners": "more than one account holds the Owner role",
    "owner_without_configuration": "an Owner account exists but OWNER_EMAIL is not set",
    "configuration_mismatch": "the established Owner account doesn't match OWNER_EMAIL",
    "owner_unverified": "the Owner account isn't verified",
}


def owner_status_lines(app) -> list[str]:
    state = app.auth.owner_state()
    if state["config_error"]:
        return [f"  ! owner:  {state['config_error']}"]
    if state["conflict"]:
        return [
            f"  ! owner:  GOVERNANCE LOCKED: {OWNER_CONFLICTS[state['conflict']]}.",
            "            No privileges were changed and no data was modified. Owner-only pages are",
            "            disabled; the existing Owner keeps Admin access until this is resolved.",
            "            Fix: restore OWNER_EMAIL to the established Owner's address and restart, or",
            "            run  python scripts/owner_recovery.py status  for a deliberate, manual handover.",
        ]
    if not state["configured"]:
        return ["  ▸ owner:  OWNER_EMAIL not set; no Owner can be designated"]
    if state["owner_established"]:
        return ["  ▸ owner:  established (matches OWNER_EMAIL)"]
    if state["owner_account_registered"]:
        return ["  ▸ owner:  OWNER_EMAIL account registered; becomes Owner once its email is verified"]
    return ["  ▸ owner:  OWNER_EMAIL configured; register and verify that address to become Owner"]


def serve(cfg) -> None:
    try:
        lock = DataDirLock(Path(cfg.data_dir) / "server.lock").acquire()  # one server per data folder
    except DataDirInUse as exc:
        raise SystemExit(str(exc))
    try:
        server, app = create_server(cfg)
    except BaseException:
        lock.release()  # e.g. the port is taken: free the data folder for the caller's next attempt
        raise
    host, port = server.server_address[:2]
    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0", "::1") else host
    c = app.corpus.overview()["counts"]
    print(f"\n  Virelix {__version__} · {app.cfg.env}")
    print(f"  ▸ open:   http://{shown}:{port}")
    print(f"  ▸ corpus: {c['loaded']} documents loaded, {c['skipped']} skipped")
    print(f"  ▸ data:   {cfg.data_dir}")
    for line in owner_status_lines(app):
        print(line)
    if app.mailer.status == "development":
        print("  ▸ email:  not delivered. Verification, reset and invitation links print below.")
        print(f"            Developer mailbox (this machine only): http://{shown}:{port}/dev/mailbox#key={cfg.dev_mailbox_key}")
    elif cfg.mail.mode == "smtp":
        print(f"  ▸ email:  SMTP {app.mailer.status}")
    if host not in ("127.0.0.1", "::1", "localhost"):
        print(f"  ! bound to {host}: other devices on the network can reach this server.")
    print("  Press Ctrl+C to stop.\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Stopping Virelix.")
    finally:
        server.server_close()
        lock.release()
