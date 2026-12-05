"""Groq and catalog integrations use fixtures. Normal tests never contact providers."""
import io
import json
import socket
import ssl
import threading
import time
import wave
from email.message import Message
from email.utils import formatdate
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from backend.services.providers import GROQ, GROQ_USER_AGENT, check_active, provider_error, retry_after_seconds, web_sources
from backend.web import HttpError
from tests.backend.helpers import ServerTestCase


def chat_response(value, **metadata):
    return {"choices": [{"finish_reason": "stop", "message": {
        "content": json.dumps(value) if isinstance(value, dict) else value, **metadata,
    }}], "usage": {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23}}


def grounded(ref="S1"):
    return {"insufficient": False, "sections": [
        {"heading": "", "text": "An inverted index maps terms to their postings.", "citations": [ref], "code_example": ""},
    ]}


class IntelligenceApiTests(ServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ai = cls.app.intelligence

    def setUp(self):
        self.ai.config.api_key = "fixture-only-secret"
        self.ai.config.user_per_minute = 30
        self.ai.config.platform_per_minute = 60
        self.ai.requests.clear()
        self.ai.research_requests.clear()
        self.ai.calls.clear()
        self.ai.usage.clear()
        self.ai.last_success = self.ai.last_error = None
        self.ai.model_ids = self.ai.catalog_error = None
        self.ai.catalog_until = 0
        self.ai.feature_checks.clear()
        with self.ai.policy.update() as policy:
            policy.clear()
        self.client_one = self.signup(f"member-{self._testMethodName}@example.test")

    def test_offline_search_and_role_access(self):
        self.ai.config.api_key = ""
        with patch.object(self.ai.groq.transport, "request", side_effect=AssertionError("unexpected outbound call")):
            status, local, _ = self.client_one.get("/api/search?q=inverted+index")
            self.assertEqual(status, 200)
            self.assertGreater(local["total"], 0)
            self.assertFalse(self.client_one.get("/api/ai/capabilities")[1]["answers"])
            self.assertEqual(self.client_one.post("/api/ai/answers", {"question": "index"})[0], 503)
            self.assertEqual(self.client().get("/api/ai/capabilities")[0], 401)
            self.assertEqual(self.client_one.get("/api/owner/ai")[0], 403)
            self.assertEqual(self.client_one.post("/api/ai/answers", {"question": "index"}, csrf=False)[0], 403)

    def test_overview_grounds_results_and_validates_citations(self):
        with patch.object(self.ai.groq.transport, "request", return_value=chat_response(grounded())) as send:
            status, data, _ = self.client_one.post("/api/ai/overview", {"question": "inverted index"})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["sections"][0]["citations"], ["S1"])
        self.assertTrue(all(s["source"] == "corpus" for s in data["sources"]))
        request = json.loads(send.call_args.kwargs["data"])
        self.assertEqual(send.call_args.args[0], GROQ + "/chat/completions")
        self.assertIn("json_schema", request["response_format"])
        self.assertNotIn("tools", request)
        evidence = json.loads(request["messages"][1]["content"])["evidence"]
        self.assertEqual(data["sources"][0]["excerpt"], evidence[0]["excerpt"])
        self.assertLessEqual(len(evidence), 8)
        with patch.object(self.ai.groq.transport, "request", return_value=chat_response(grounded("S900"))):
            status, error, _ = self.client_one.post("/api/ai/overview", {"question": "inverted index"})
        self.assertEqual((status, error["error"]["code"]), (502, "provider_response"))
        with patch.object(self.ai.groq.transport, "request", side_effect=AssertionError("no evidence")):
            self.assertTrue(self.client_one.post("/api/ai/overview", {"question": "xyzzyunmatchedz"})[1]["insufficient"])

    def test_capabilities_distinguish_catalog_and_successful_inference(self):
        def request(url, **options):
            self.assertEqual(options["headers"]["User-Agent"], GROQ_USER_AGENT)
            if url == GROQ + "/models":
                return {"data": [{"id": self.ai.config.chat_model}]}
            return chat_response(grounded())

        with patch.object(self.ai.groq.transport, "request", side_effect=request) as provider:
            before = self.client_one.get("/api/ai/capabilities")[1]
            self.assertEqual(before["status"]["answers"], "unverified")
            self.assertTrue(before["can_try"]["answers"])
            self.assertFalse(before["answers"])
            self.assertEqual(before["status"]["research"], "unsupported")
            self.assertTrue(before["catalogs"])
            self.assertEqual(self.client_one.post("/api/ai/answers", {"question": "inverted index"})[0], 200)
            after = self.client_one.get("/api/ai/capabilities")[1]
            self.assertEqual(after["status"]["answers"], "connected")
            self.assertTrue(after["answers"])
            self.assertEqual(provider.call_count, 2)

    def test_failed_catalog_disables_groq_controls_only(self):
        for code, state in (("provider_credentials", "credentials_rejected"), ("provider_permission", "permission_denied"),
                            ("provider_rate", "rate_limited"), ("provider_network", "temporarily_unavailable")):
            with self.subTest(code=code):
                self.ai.catalog_until = 0
                with patch.object(self.ai.groq.transport, "request", side_effect=provider_error(code)) as provider:
                    flags = self.client_one.get("/api/ai/capabilities")[1]
                    self.assertEqual(flags["status"]["answers"], state)
                    self.assertFalse(flags["can_try"]["answers"])
                    self.assertTrue(flags["catalogs"])
                    self.assertEqual(flags, self.client_one.get("/api/ai/capabilities")[1])
                    provider.assert_called_once()

    def test_private_files_require_per_request_consent_and_ownership(self):
        document = self.client_one.upload("/api/attachments", "private.txt", b"Only this private attachment contains orbitplume.")[1]
        attachment = {"source": "attachment", "doc_id": document["id"]}
        body = {"question": "What mentions orbitplume?", "shared": False, "documents": [attachment]}
        outsider = self.make_admin("outsider@example.test")
        with patch.object(self.ai.groq.transport, "request", return_value=chat_response(grounded())) as send:
            self.assertEqual(self.client_one.post("/api/ai/answers", body)[1]["error"]["code"], "private_consent_required")
            body["private_consent"] = True
            self.assertEqual(outsider.post("/api/ai/answers", body)[0], 404)
            self.assertEqual(self.owner().post("/api/ai/answers", body)[0], 404)
            send.assert_not_called()
            status, result, _ = self.client_one.post("/api/ai/answers", body)
            self.assertEqual(status, 200, result)
            self.assertIn("orbitplume", send.call_args.kwargs["data"].decode())
            del body["private_consent"]
            self.assertEqual(self.client_one.post("/api/ai/answers", body)[0], 400)
            send.assert_called_once()
        self.assertNotIn("orbitplume", json.dumps(self.owner().get("/api/owner/ai")[1]))

    def test_web_uses_validated_tool_metadata_without_structured_schema(self):
        reply = chat_response("A web answer claiming https://invented.example", executed_tools=[{
            "browser_results": [{"title": "Evidence", "url": "https://example.org/article", "content": "An excerpt"},
                                {"title": "Invalid", "url": "javascript:alert(1)"}],
        }])
        with patch.object(self.ai.groq.transport, "request", return_value=reply) as send:
            status, data, _ = self.client_one.post("/api/ai/external/web", {"question": "web evidence"})
        self.assertEqual(status, 200, data)
        self.assertEqual([s["url"] for s in data["sources"]], ["https://example.org/article"])
        payload = json.loads(send.call_args.kwargs["data"])
        self.assertEqual(payload["tools"], [{"type": "browser_search"}])
        self.assertNotIn("response_format", payload)
        with patch.object(self.ai.groq.transport, "request", return_value=chat_response("https://invented.example")):
            self.assertEqual(self.client_one.post("/api/ai/external/web", {"question": "test"})[1]["error"]["code"],
                             "web_sources_missing")

    def test_private_access_is_revalidated_before_combined_synthesis(self):
        document = self.client_one.upload("/api/attachments", "expiring.txt", b"A private synthetic document.")[1]
        attachment = {"source": "attachment", "doc_id": document["id"]}
        def send(url, **request):
            options = json.loads(request["data"])
            self.assertEqual(options["tools"], [{"type": "browser_search"}])
            self.assertNotIn(document["title"], options["messages"][1]["content"])
            self.assertEqual(self.client_one.delete("/api/attachments/" + document["id"])[0], 200)
            return chat_response("A related public result.", executed_tools=[{
                "browser_results": [{"title": "Public evidence", "url": "https://example.org/record", "content": "An excerpt"}],
            }])

        body = {"question": "Find a related publication", "shared": False, "web": True,
                "documents": [attachment], "private_consent": True}
        with patch.object(self.ai.groq.transport, "request", side_effect=send) as request:
            self.assertEqual(self.client_one.post("/api/ai/answers", body)[0], 404)
            request.assert_called_once()

    def test_catalogs_and_owner_connection(self):
        samples = {
            "api.github.com": {"items": [{"full_name": "example/open-lib", "html_url": "https://github.com/example/open-lib",
                                          "language": "Python", "license": {"spdx_id": "MIT"}}]},
            "commons.wikimedia.org": {"query": {"pages": [{"title": "File:Network.png", "imageinfo": [{
                "mime": "image/png", "descriptionurl": "https://commons.wikimedia.org/wiki/File:Network.png",
                "thumburl": "https://upload.wikimedia.org/test.png", "extmetadata": {"Artist": {"value": "<b>Creator</b>"}}}]}]}},
            "api.groq.com": {"data": [{"id": self.ai.config.chat_model}]},
        }
        def mock(url, **options):
            if url == GROQ + "/chat/completions":
                request = json.loads(options["data"])
                self.assertEqual(request["max_completion_tokens"], 256)
                return chat_response(grounded())
            return samples[url.split("/")[2]]

        with patch.object(self.ai.groq.transport, "request", side_effect=mock):
            for kind, field, expected in [("code", "license", "MIT"),
                                           ("images", "creator", "Creator")]:
                status, data, _ = self.client_one.post(f"/api/ai/external/{kind}", {"question": "index"})
                self.assertEqual(status, 200, data)
                self.assertEqual(data["sources"][0][field], expected)
            status, data, _ = self.owner().post("/api/owner/ai/test", {})
            self.assertEqual(status, 200)
            self.assertTrue(data["models_available"]["answers"])
            self.assertTrue(data["generation_verified"])
            self.assertNotIn("fixture-only-secret", json.dumps(self.owner().get("/api/owner/ai")[1]))
            platform = self.owner().get("/api/owner/platform")[1]
            capabilities = {item["name"]: item["available"] for item in platform["capabilities"]}
            self.assertTrue(capabilities["AI Answers and Research Mode"])
            self.assertTrue(capabilities["Search evaluation"])
            self.assertEqual(self.owner().patch("/api/owner/ai", {"catalogs": False})[0], 200)
            self.assertEqual(self.client_one.post("/api/ai/external/images", {"question": "images"})[0], 503)

    def test_removed_source_fails_without_contacting_an_external_service(self):
        with patch.object(self.ai.groq.transport, "request", side_effect=AssertionError("unexpected external request")):
            self.assertEqual(self.client_one.post("/api/ai/external/academic", {"question": "search"})[0], 404)
            for mode in ("answers", "research"):
                self.assertEqual(self.client_one.post(f"/api/ai/{mode}", {"question": "search", "academic": True})[0], 400)

    def test_image_context_prioritizes_supported_subject_and_deduplicates_asset_identity(self):
        def asset(name, pageid, *, index, description="", digest="", license_name=""):
            path = name.replace(" ", "_")
            metadata = {key: {"value": value} for key, value in
                        {"ImageDescription": description, "LicenseShortName": license_name}.items() if value}
            return {"pageid": pageid, "index": index, "title": "File:" + name, "imageinfo": [{
                "mime": "image/png", "sha1": digest, "extmetadata": metadata,
                "descriptionurl": "https://commons.wikimedia.org/wiki/File:" + path,
                "url": "https://upload.wikimedia.org/wikipedia/commons/a/ab/" + path,
                "thumburl": "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/" + path + "/500px-" + path,
            }]}

        artwork = asset("Parau Api painting.png", 1, index=1, description="<b>Oil on canvas</b>")
        illustration = asset("Application programming interface.png", 2, index=3, digest="a" * 31, license_name="CC BY 4.0")
        copy = asset("API architecture copy.png", 3, index=4, digest="a" * 31)
        similar = asset("API architecture alternate.png", 4, index=2, digest="b" * 31)
        repeated = dict(similar, index=5)
        svg = asset("API flowchart.svg", 5, index=6, digest="c" * 31)
        svg["imageinfo"][0].update(mime="image/svg+xml", thumburl=svg["imageinfo"][0]["thumburl"] + ".png")
        payload = {"query": {"pages": [artwork, similar, illustration, copy, repeated, svg]}}
        with patch.object(self.ai.catalogs, "read", return_value=payload) as read:
            route = "/api/ai/external/images"
            status, body, _ = self.client_one.post(route, {"question": "What is API?"})
            self.assertEqual(status, 200)
            self.assertEqual(read.call_args.args[1]["gsrsearch"], '"application programming interface" api')
            self.assertEqual([row["title"] for row in body["sources"]], [illustration["title"][5:], similar["title"][5:], svg["title"][5:]])
            self.assertEqual(body["sources"][0]["license"], "CC BY 4.0")
            self.assertEqual((body["sources"][1]["excerpt"], body["sources"][1]["license"]), ("", ""))

            body = self.client_one.post(route, {"question": "Parau Api painting"})[1]
            self.assertEqual(read.call_args.args[1]["gsrsearch"], "Parau Api painting filetype:bitmap")
            self.assertEqual(body["sources"][0]["title"], "Parau Api painting.png")
            self.assertEqual(body["sources"][0]["excerpt"], "Oil on canvas")
            self.client_one.post(route, {"question": '"Parau Api" painting'})
            self.assertEqual(read.call_args.args[1]["gsrsearch"], '"Parau Api" painting filetype:bitmap')

    def test_images_empty_malformed_rate_limit_and_timeout_are_distinct(self):
        route = "/api/ai/external/images"
        with patch.object(self.ai.catalogs, "read", side_effect=[{}, {"query": {"pages": {}}},
                    provider_error("provider_rate", retry_after=3), provider_error("provider_timeout")]) as read:
            self.assertEqual(self.client_one.post(route, {"question": "What is API?"})[:2], (200, {"sources": []}))
            for expected_status, expected_code in [(502, "provider_response"), (429, "provider_rate"), (504, "provider_timeout")]:
                status, data, _ = self.client_one.post(route, {"question": "What is API?"})
                self.assertEqual((status, data["error"]["code"]), (expected_status, expected_code))
            self.assertEqual(read.call_count, 4)

    def test_code_preserves_technical_syntax_and_web_preserves_original_question(self):
        with patch.object(self.ai.catalogs, "read", return_value={"items": []}) as read:
            for query, expected in [
                ('What is a C++ JSON parser language:C++?', 'C++ JSON parser language:C++'),
                ('C# .NET "SQL IS NULL"', 'C# .NET "SQL IS NULL"'),
                ('Python for loop HTTP GET', 'Python for loop HTTP GET'),
            ]:
                self.assertEqual(self.client_one.post("/api/ai/external/code", {"question": query})[0], 200)
                self.assertEqual(read.call_args.args[1]["q"], expected)
        urls = [{"url": url} for url in ["https://example.org/api?utm_source=x#intro", "https://example.org/api#types",
                                         "https://example.org/api?id=1", "https://example.org/api?id=2"]]
        tool = [{"browser_results": urls}]
        self.assertEqual([item["url"] for item in web_sources({"executed_tools": tool})], [urls[i]["url"] for i in (0, 2, 3)])
        with patch.object(self.ai.groq.transport, "request", return_value=chat_response("API resources", executed_tools=tool)) as send:
            question = "What is API?"
            self.assertEqual(self.client_one.post("/api/ai/external/web", {"question": question})[0], 200)
            messages = json.loads(send.call_args.kwargs["data"])["messages"]
            self.assertEqual(messages[1]["content"], question)
            self.assertIn("application programming interface", messages[0]["content"])

    def test_research_uses_selected_public_repositories(self):
        repo = {"title": "example/search", "excerpt": "A public search toolkit.",
                "url": "https://github.com/example/search", "source": "GitHub"}
        with (patch.object(self.ai.catalogs, "code", return_value=[repo]) as search,
              patch.object(self.ai.groq.transport, "request", side_effect=[
                  chat_response({"queries": ["search"]}), chat_response(grounded()),
              ])):
            status, data, _ = self.client_one.post("/api/ai/research", {"question": "search toolkit", "shared": False, "code": True})
            self.assertEqual(status, 202, data)
            job = self.wait_job("/api/ai/research/" + data["id"], "complete")
            self.assertEqual(job["result"]["sources"][0]["url"], repo["url"])
            search.assert_called_once()

    def test_usage_limits_and_provider_errors(self):
        self.ai.config.user_per_minute = 1
        transport = self.ai.groq.transport
        with patch.object(transport, "request", return_value=chat_response(grounded())):
            self.assertEqual(self.client_one.post("/api/ai/answers", {"question": "index"})[0], 200)
            self.assertEqual(self.client_one.post("/api/ai/answers", {"question": "index"})[0], 429)
        for status, code in [(400, "provider_request"), (401, "provider_credentials"), (402, "provider_credits"),
                             (403, "provider_permission"), (404, "provider_model"), (413, "provider_payload"),
                             (422, "provider_request"), (429, "provider_rate"), (498, "provider_capacity"),
                             (503, "provider_unavailable")]:
            headers = Message()
            headers["Retry-After"] = "60"
            error = HTTPError(GROQ, status, "provider secret body", headers, io.BytesIO(b"secret"))
            with patch.object(transport.opener, "open", side_effect=error) as send:
                with self.assertRaises(HttpError) as exc:
                    transport.request(GROQ, headers={}, deadline=time.monotonic() + 1, retries=2)
            self.assertEqual(exc.exception.code, code)
            self.assertEqual(exc.exception.extra["provider_status"], status)
            self.assertEqual(exc.exception.extra["retry_after_seconds"], 60)
            self.assertNotIn("secret", exc.exception.message)
            send.assert_called_once()
        with patch.object(transport.opener, "open", side_effect=TimeoutError):
            with self.assertRaises(HttpError) as exc:
                transport.request(GROQ, headers={}, deadline=time.monotonic() + 1)
        self.assertEqual(exc.exception.code, "provider_timeout")
        with patch.object(transport.opener, "open", side_effect=URLError("synthetic network failure")):
            with self.assertRaises(HttpError) as exc:
                transport.request(GROQ, headers={}, deadline=time.monotonic() + 1)
        self.assertEqual(exc.exception.code, "provider_network")

    def test_retry_after_date_and_network_failure_classification(self):
        with patch("backend.services.providers.time.time", return_value=1_700_000_000):
            self.assertEqual(retry_after_seconds(formatdate(1_700_000_019, usegmt=True)), 19)
            self.assertEqual(retry_after_seconds(formatdate(1_699_999_999, usegmt=True)), 0)
            self.assertEqual(retry_after_seconds("invalid provider header"), 0)
        transport = self.ai.groq.transport
        for reason, code in [(socket.gaierror("fixture"), "provider_dns"),
                             (ssl.SSLCertVerificationError("fixture"), "provider_tls")]:
            with patch.object(transport.opener, "open", side_effect=URLError(reason)) as send:
                with self.assertRaises(HttpError) as caught:
                    transport.request(GROQ, headers={}, deadline=time.monotonic() + 1)
            self.assertEqual(caught.exception.code, code)
            self.assertNotIn("fixture", caught.exception.message)
            send.assert_called_once()

    def test_research_bounds_progress_and_cancel(self):
        entered = threading.Event()
        def stop_research(model, messages, *, deadline, cancel, schema, **_):
            entered.set()
            cancel.wait(3)
            check_active(deadline, cancel)
            return {"content": json.dumps({"queries": ["index"]})}, {}

        with patch.object(self.ai.groq, "chat", side_effect=stop_research):
            status, data, _ = self.client_one.post("/api/ai/research", {"question": "inverted index"})
            self.assertEqual(status, 202)
            self.assertTrue(entered.wait(2))
            path = "/api/ai/research/" + data["id"]
            self.assertEqual(self.client_one.get(path)[1]["phase"], "planning")
            self.assertEqual(self.owner().get(path)[0], 404)
            self.assertEqual(self.client_one.post("/api/ai/research", {"question": "index"})[0], 429)
            self.assertEqual(self.client_one.delete(path)[1]["status"], "cancelling")
            self.wait_job(path, "cancelled")

        with patch.object(self.ai.groq.transport, "request", side_effect=[
            chat_response({"queries": ["postings", "ranking", "ignored extra"]}), chat_response(grounded()),
        ]) as send:
            status, data, _ = self.client_one.post("/api/ai/research", {"question": "inverted index"})
            self.assertEqual(status, 202)
            job = self.wait_job("/api/ai/research/" + data["id"], "complete")
            self.assertEqual(job["result"]["sections"][0]["citations"], ["S1"])
            self.assertEqual(send.call_count, 2)

    def wait_job(self, path, expected):
        for _ in range(50):
            status, job, _ = self.client_one.get(path)
            self.assertEqual(status, 200, job)
            if job["status"] == expected:
                return job
            time.sleep(.025)
        self.fail(f"research did not reach {expected}: {job['status']}")

    def test_transcription_consent_format_and_upload(self):
        headers = {"Content-Type": "audio/wav"}
        with patch.object(self.ai.groq.transport, "request", return_value={"text": "inverted index"}) as send:
            response = self.client_one.post("/api/ai/transcription", raw=b"invalid", headers=headers)
            self.assertEqual(response[1]["error"]["code"], "audio_consent_required")
            headers["X-Virelix-Audio-Consent"] = "yes"
            self.assertEqual(self.client_one.post("/api/ai/transcription", raw=b"invalid", headers=headers)[0], 415)
            self.assertEqual(self.client_one.post("/api/ai/transcription", raw=b"0" * 650_000, headers=headers)[0], 413)
            send.assert_not_called()
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as audio:
                audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                audio.writeframes(b"\x00\x00" * 160)
            status, data, _ = self.client_one.post("/api/ai/transcription", raw=buffer.getvalue(), headers=headers)
            self.assertEqual((status, data), (200, {"text": "inverted index"}))
            self.assertIn(buffer.getvalue(), send.call_args.kwargs["data"])
