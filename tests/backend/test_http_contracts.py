"""HTTP contracts of the standard-library server: static assets, API dispatch and start-up.

These are characterization tests: they pin behaviour that browsers, the source
package and deployment notes already rely on, so internal refactoring of the
server and request handlers cannot change it unnoticed.
"""

from __future__ import annotations

import gzip
import http.client
import json
import shutil
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from backend.config import Config
from backend.storage import DataDirLock
from tests.backend.helpers import OWNER_EMAIL, ServerTestCase

INDEX = b'<!doctype html><html><body><script type="module" src="/assets/js/main.js"></script></body></html>'
FILES = {
    "index.html": INDEX,
    "favicon.svg": b'<svg xmlns="http://www.w3.org/2000/svg"/>',
    "robots.txt": b"User-agent: *\n",
    "assets/js/main.js": b"export default 1;\n",
    "assets/css/site.css": b"body{}\n",
    "assets/fonts/face.woff2": b"wOF2fixture",
    "assets/data/manifest.json": b"{}",
    # Present on disk but never served: suffixes outside the static allow-list.
    "assets/js/main.js.map": b"{}",
    "assets/notes.py": b"SECRET = 1\n",
    "assets/archive.zip": b"PK",
}


def build_frontend() -> Path:
    folder = Path(tempfile.mkdtemp(prefix="virelix-frontend-"))
    for rel, data in FILES.items():
        target = folder / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return folder


class FixtureFrontendCase(ServerTestCase):
    corpus_files = ["01-inverted-index-fundamentals.txt"]
    env = "development"

    @classmethod
    def setUpClass(cls):
        cls.frontend = build_frontend()
        cls.config_overrides = {"frontend_dir": cls.frontend, "env": cls.env}
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.frontend, ignore_errors=True)


class StaticAssetContractTests(FixtureFrontendCase):
    def test_allowed_assets_are_served_with_their_types(self):
        expected = {
            "/assets/js/main.js": "text/javascript; charset=utf-8",
            "/assets/css/site.css": "text/css; charset=utf-8",
            "/assets/fonts/face.woff2": "font/woff2",
            "/assets/data/manifest.json": "application/json; charset=utf-8",
            "/favicon.svg": "image/svg+xml; charset=utf-8",
            "/robots.txt": "text/plain; charset=utf-8",
        }
        c = self.client()
        for path, ctype in expected.items():
            with self.subTest(path=path):
                status, body, resp = c.get(path)
                self.assertEqual(status, 200)
                self.assertEqual(resp.getheader("Content-Type"), ctype)
                self.assertEqual(body if isinstance(body, bytes) else json.dumps(body).encode(),
                                 FILES[path.lstrip("/")])
                self.assertEqual(resp.getheader("Cache-Control"), "no-cache")
                self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff")

    def test_unlisted_suffixes_and_missing_assets_are_not_found(self):
        c = self.client()
        for path in ("/assets/js/main.js.map", "/assets/notes.py", "/assets/archive.zip", "/assets/js/missing.js",
                     "/assets/js", "/assets/", "/assets/%2e%2e/index.html", "/assets/..%2findex.html"):
            with self.subTest(path=path):
                status, body, resp = c.get(path)
                self.assertEqual((status, body), (404, b"Not found"))
                self.assertEqual(resp.getheader("Content-Type"), "text/plain; charset=utf-8")

    def test_client_routes_fall_back_to_the_application_document(self):
        c = self.client()
        for path in ("/", "/search", "/search?q=index&mode=all", "/documents/abc-123", "/settings/", "/no/such/route"):
            with self.subTest(path=path):
                status, body, resp = c.get(path)
                self.assertEqual((status, body), (200, INDEX))
                self.assertEqual(resp.getheader("Content-Type"), "text/html; charset=utf-8")
                self.assertEqual(resp.getheader("Cache-Control"), "no-cache")
                self.assertIn("frame-ancestors 'none'", resp.getheader("Content-Security-Policy"))

    def test_file_like_paths_outside_assets_are_not_found(self):
        c = self.client()
        for path in ("/index.html", "/page.php", "/docs/readme.md", "/.env", "/run.py"):
            with self.subTest(path=path):
                self.assertEqual(c.get(path)[:2], (404, b"Not found"))

    def test_head_sends_headers_without_a_body(self):
        c = self.client()
        for path in ("/assets/js/main.js", "/search"):
            with self.subTest(path=path):
                _, full, got = c.get(path)
                status, body, head = c.request("HEAD", path)
                self.assertEqual((status, body), (200, b""))
                self.assertEqual(head.getheader("Content-Length"), str(len(full)))
                self.assertEqual(head.getheader("Content-Type"), got.getheader("Content-Type"))

    def test_other_methods_on_static_paths_are_rejected(self):
        c = self.client()
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                status, body, _ = c.request(method, "/search", {}, csrf=False)
                self.assertEqual(status, 405)
                self.assertEqual(body["error"], {"code": "method_not_allowed", "message": "Method not allowed."})


class ProductionAssetCachingTests(FixtureFrontendCase):
    env = "production"

    def test_assets_are_cacheable_but_the_document_is_revalidated(self):
        c = self.client()
        self.assertEqual(c.get("/assets/js/main.js")[2].getheader("Cache-Control"), "public, max-age=3600")
        self.assertEqual(c.get("/search")[2].getheader("Cache-Control"), "no-cache")

    def test_production_assets_revalidate_with_the_same_caching_policy(self):
        c = self.client()
        etag = c.get("/assets/css/site.css")[2].getheader("ETag")
        status, body, resp = c.get("/assets/css/site.css", headers={"If-None-Match": etag})
        self.assertEqual((status, body), (304, b""))
        self.assertEqual(resp.getheader("Cache-Control"), "public, max-age=3600")


class AssetRevalidationTests(FixtureFrontendCase):
    """Static assets carry a validator; an unchanged asset is answered with 304 and no body."""

    def test_assets_have_a_weak_validator(self):
        c = self.client()
        for path in ("/assets/js/main.js", "/assets/css/site.css", "/assets/fonts/face.woff2", "/favicon.svg", "/robots.txt"):
            with self.subTest(path=path):
                etag = c.get(path)[2].getheader("ETag")
                self.assertRegex(etag, r'^W/"[0-9a-f]+-[0-9a-f]+"$')
                self.assertEqual(c.get(path)[2].getheader("ETag"), etag)  # stable while the file is unchanged

    def test_matching_validator_returns_not_modified_without_a_body(self):
        c = self.client()
        etag = c.get("/assets/js/main.js")[2].getheader("ETag")
        strong = etag.removeprefix("W/")
        for header in (etag, strong, f'"other", {etag}', "*"):
            for method in ("GET", "HEAD"):
                with self.subTest(header=header, method=method):
                    status, body, resp = c.request(method, "/assets/js/main.js", headers={"If-None-Match": header})
                    self.assertEqual((status, body), (304, b""))
                    self.assertEqual(resp.getheader("ETag"), etag)
                    self.assertEqual(resp.getheader("Cache-Control"), "no-cache")
                    self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff")
                    self.assertIsNone(resp.getheader("Content-Length"))

    def test_other_validators_receive_the_full_asset(self):
        c = self.client()
        for header in ('"stale"', 'W/"0-0"', ""):
            with self.subTest(header=header):
                status, body, resp = c.get("/assets/js/main.js", headers={"If-None-Match": header})
                self.assertEqual((status, body), (200, FILES["assets/js/main.js"]))
                self.assertEqual(resp.getheader("Content-Type"), "text/javascript; charset=utf-8")

    def test_a_changed_file_gets_a_new_validator(self):
        c = self.client()
        path = self.frontend / "assets" / "css" / "site.css"
        before = c.get("/assets/css/site.css")[2].getheader("ETag")
        try:
            path.write_bytes(b"body{color:red}\n")
            status, body, resp = c.get("/assets/css/site.css", headers={"If-None-Match": before})
            self.assertEqual((status, body), (200, b"body{color:red}\n"))
            self.assertNotEqual(resp.getheader("ETag"), before)
        finally:
            path.write_bytes(FILES["assets/css/site.css"])

    def test_the_application_document_is_never_revalidated_by_validator(self):
        c = self.client()
        for path in ("/", "/search", "/settings/"):
            with self.subTest(path=path):
                status, body, resp = c.get(path, headers={"If-None-Match": "*"})
                self.assertEqual((status, body), (200, INDEX))
                self.assertIsNone(resp.getheader("ETag"))

    def test_refused_paths_stay_not_found(self):
        c = self.client()
        for path in ("/assets/js/main.js.map", "/assets/notes.py", "/assets/js/missing.js"):
            with self.subTest(path=path):
                self.assertEqual(c.get(path, headers={"If-None-Match": "*"})[:2], (404, b"Not found"))


class AssetCompressionTests(FixtureFrontendCase):
    """Text assets are gzip-encoded for clients that accept it; decoded bytes are identical."""

    def test_text_assets_are_gzipped_when_accepted(self):
        for path in ("/assets/js/main.js", "/assets/css/site.css", "/assets/data/manifest.json", "/favicon.svg", "/robots.txt"):
            with self.subTest(path=path):
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
                conn.request("GET", path, headers={"Accept-Encoding": "gzip, deflate, br"})
                resp = conn.getresponse()
                raw = resp.read()
                conn.close()
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.getheader("Content-Encoding"), "gzip")
                self.assertEqual(resp.getheader("Vary"), "Accept-Encoding")
                self.assertEqual(gzip.decompress(raw), FILES[path.lstrip("/")])
                self.assertEqual(int(resp.getheader("Content-Length")), len(raw))

    def test_identity_without_gzip_in_accept_encoding(self):
        c = self.client()
        for header in (None, "identity", "br", "gzip;q=0", "deflate, gzip;q=0.0"):
            with self.subTest(header=header):
                status, body, resp = c.request("GET", "/assets/js/main.js", headers={"Accept-Encoding": header} if header else {})
                self.assertEqual((status, body), (200, FILES["assets/js/main.js"]))
                self.assertIsNone(resp.getheader("Content-Encoding"))
                self.assertEqual(resp.getheader("Vary"), "Accept-Encoding")

    def test_fonts_and_the_document_are_never_encoded(self):
        c = self.client()
        status, body, resp = c.request("GET", "/assets/fonts/face.woff2", headers={"Accept-Encoding": "gzip"})
        self.assertEqual((status, body), (200, FILES["assets/fonts/face.woff2"]))
        self.assertIsNone(resp.getheader("Content-Encoding"))
        status, body, resp = c.request("GET", "/search", headers={"Accept-Encoding": "gzip"})
        self.assertEqual((status, body), (200, INDEX))
        self.assertIsNone(resp.getheader("Content-Encoding"))

    def test_head_and_revalidation_with_gzip(self):
        c = self.client()
        status, body, resp = c.request("HEAD", "/assets/css/site.css", headers={"Accept-Encoding": "gzip"})
        self.assertEqual((status, body), (200, b""))
        self.assertEqual(resp.getheader("Content-Encoding"), "gzip")
        etag = resp.getheader("ETag")
        status, body, resp = c.request("GET", "/assets/css/site.css", headers={"Accept-Encoding": "gzip", "If-None-Match": etag})
        self.assertEqual((status, body), (304, b""))
        self.assertEqual(resp.getheader("Vary"), "Accept-Encoding")

    def test_an_edited_file_is_compressed_afresh(self):
        c = self.client()
        path = self.frontend / "assets" / "js" / "main.js"
        try:
            path.write_bytes(b"export default 2;\n")
            body = c.request("GET", "/assets/js/main.js", headers={"Accept-Encoding": "gzip"})[1]
            self.assertEqual(gzip.decompress(body), b"export default 2;\n")
        finally:
            path.write_bytes(FILES["assets/js/main.js"])


class ApiDispatchContractTests(ServerTestCase):
    corpus_files = ["01-inverted-index-fundamentals.txt"]

    def raw(self, request: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as sock:
            sock.sendall(request)
            chunks = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        return b"".join(chunks)

    def test_unknown_endpoints_and_methods(self):
        c = self.client()
        status, body, resp = c.get("/api/no-such-endpoint")
        self.assertEqual((status, body["error"]["code"], body["error"]["message"]),
                         (404, "not_found", "No such API endpoint."))
        self.assertEqual(resp.getheader("Cache-Control"), "no-store")
        status, body, _ = c.request("DELETE", "/api/health", csrf=False)
        self.assertEqual((status, body["error"]["code"]), (405, "method_not_allowed"))

    def test_malformed_and_oversized_request_bodies(self):
        bad_length = self.raw(b"POST /api/auth/login HTTP/1.1\r\nHost: x\r\nContent-Length: ten\r\n"
                              b"Connection: close\r\n\r\n")
        self.assertTrue(bad_length.startswith(b"HTTP/1.1 400"))
        self.assertIn(b'"code":"invalid_request"', bad_length)
        too_large = self.raw(b"POST /api/auth/login HTTP/1.1\r\nHost: x\r\nContent-Length: 999999999\r\n"
                             b"Connection: close\r\n\r\n")
        self.assertTrue(too_large.startswith(b"HTTP/1.1 413"))
        self.assertIn(b'"code":"payload_too_large"', too_large)

    def test_json_body_validation_messages(self):
        c = self.client()
        c.get("/api/auth/session")
        cases = [
            ({"Content-Type": "text/plain"}, b'{"email": "a"}', 415, "unsupported_media_type",
             "Send JSON with Content-Type: application/json."),
            ({"Content-Type": "application/json"}, b"{not json", 400, "invalid_request", "Request body is not valid JSON."),
            ({"Content-Type": "application/json"}, b"[1, 2]", 400, "invalid_request", "Request body must be a JSON object."),
            ({"Content-Type": "application/json"}, b"\xff\xfe", 400, "invalid_request", "Request body is not valid JSON."),
        ]
        for headers, payload, status, code, message in cases:
            with self.subTest(payload=payload):
                got, body, _ = c.request("POST", "/api/auth/login", raw=payload, headers=headers)
                self.assertEqual((got, body["error"]["code"], body["error"]["message"]), (status, code, message))


class SearchParameterContractTests(ServerTestCase):
    corpus_files = ["01-inverted-index-fundamentals.txt"]

    def setUp(self):
        self.c = self.signup(f"contract-{self._testMethodName[-24:]}@example.com")

    def error(self, **params):
        status, body, _ = self.c.get("/api/search?" + urlencode(params))
        return status, body["error"]["code"], body["error"]["message"]

    def test_refinement_messages_and_precedence(self):
        self.assertEqual(self.error(q="index", refine="not json"),
                         (400, "invalid_refinement", "Supply a valid list of refinements."))
        # Deep nesting is rejected either by the JSON parser or by the item check, depending on the Python version.
        self.assertEqual(self.error(q="index", refine="[" * 5000 + "]" * 5000)[:2], (400, "invalid_refinement"))
        self.assertEqual(self.error(q="index", refine='{"a": 1}'),
                         (400, "invalid_refinement", "Supply refinements as a list of search expressions."))
        self.assertEqual(self.error(q="index", refine=json.dumps(["x" * 199] * 61)),
                         (400, "invalid_refinement", "The refinements are too long."))
        self.assertEqual(self.error(q="index", refine=json.dumps(["a", "b", "c", "d", "e", "f"])),
                         (400, "invalid_refinement", "Use up to 5 refinements."))
        # The refinement parameter is checked before the query itself.
        self.assertEqual(self.error(q="", refine="not json"),
                         (400, "invalid_refinement", "Supply a valid list of refinements."))
        self.assertEqual(self.error(q="", refine="[]"), (400, "invalid_query", "Enter a search query."))
        self.assertEqual(self.error(q="index", mode="fuzzy"),
                         (400, "invalid_query", "Unknown matching mode. Use any, all or phrase."))
        self.assertEqual(self.error(q="index", sort="random"), (400, "invalid_query", "Unknown sort option."))
        self.assertEqual(self.error(q="index", page="two"), (400, "invalid_request", "'page' must be a whole number."))

    def test_refined_searches_are_not_recorded(self):
        refined = self.c.get("/api/search?" + urlencode({"q": "inverted index", "refine": '["posting"]', "record": "1"}))[1]
        self.assertEqual(refined["refinements"], ["posting"])
        self.assertNotIn("elapsed_ms", refined)
        self.assertNotIn("token_count", refined)
        self.assertEqual(self.c.get("/api/history")[1]["items"], [])
        self.c.get("/api/search?" + urlencode({"q": "inverted index", "record": "1"}))
        self.assertEqual([item["query"] for item in self.c.get("/api/history")[1]["items"]], ["inverted index"])


class StartupLockTests(unittest.TestCase):
    def test_failed_start_releases_the_data_folder_lock(self):
        from backend import server
        folder = Path(tempfile.mkdtemp(prefix="virelix-start-"))
        self.addCleanup(shutil.rmtree, folder, True)
        cfg = Config(port=0, data_dir=folder / "data", corpus_dir=folder / "corpus", quiet=True,
                     owner_email=OWNER_EMAIL, secret_key="test")
        failure = None
        with patch.object(server, "create_server", side_effect=OSError("address already in use")):
            try:
                server.serve(cfg)
            except OSError as exc:
                failure = exc  # a caller that keeps the error (e.g. to retry another port) keeps its frames alive
        self.assertEqual(str(failure), "address already in use")
        lock = folder / "data" / "server.lock"
        self.assertFalse(lock.exists())
        self.assertFalse(DataDirLock.is_held(lock))


if __name__ == "__main__":
    unittest.main()
