"""Use synthetic identities and an ephemeral signing key. No Google calls."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from dataclasses import replace
from importlib.util import find_spec
from io import StringIO
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from backend import security
from backend.services.google_identity import Identity
from tests.backend.helpers import OWNER_EMAIL, PASSWORD, ServerTestCase


@skipUnless(find_spec("google") and find_spec("google.auth"), "Install requirements-auth.txt to test Google authentication")
class GoogleAuthTests(ServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cfg.google_auth_enabled = True
        cls.cfg.google_client_id = "test.apps.googleusercontent.com"
        cls.cfg.public_base_url = f"http://127.0.0.1:{cls.port}"

    def setUp(self):
        self.app.google.requests._hits.clear()

    def start(self, client, intent="register"):
        status, result, _ = client.post("/api/auth/google/challenge", {"intent": intent}, origin=self.cfg.base_url)
        self.assertEqual(status, 200, result)
        return result["nonce"]

    def claims(self, nonce, *, email="case@gmail.com", subject="1234567890", **extra):
        return {"iss": "https://accounts.google.com", "aud": self.cfg.google_client_id, "exp": int(time.time()) + 300,
                "iat": int(time.time()), "nonce": nonce, "sub": subject, "email": email,
                "email_verified": True, "name": "Fixture Member", **extra}

    def exchange(self, client, claims, intent="register", **extra):
        with patch.object(self.app.google, "_claims", return_value=claims):
            return client.post("/api/auth/google", {"credential": "x" * 120, "intent": intent, **extra},
                               origin=self.cfg.base_url)

    def continue_google(self, browser, ticket, **data):
        return browser.post("/api/auth/google/continue", {"ticket": ticket, **data}, origin=self.cfg.base_url)

    def test_google_signup_can_accept_terms_after_selecting_an_account(self):
        browser = self.client()
        email = "google-terms@gmail.com"
        status, step, _ = self.exchange(browser, self.claims(self.start(browser), email=email, subject="terms"),
                                        onboarding=True, accept_terms=True)
        self.assertEqual((status, step["google_step"], step["email"]), (202, "terms", email))
        self.assertEqual(step["name"], "Fixture Member")
        self.assertIsNone(self.app.auth.find_by_email(email))
        ticket = step["ticket"]
        path = "/api/auth/google/continue"
        self.assertEqual(browser.post(path, {"ticket": ticket}, origin=self.cfg.base_url, csrf=False)[0], 403)
        self.assertEqual(browser.post(path, {"ticket": ticket}, origin="https://other.invalid")[0], 403)
        self.assertEqual(self.continue_google(self.client(), ticket, accept_terms=True)[0], 401)
        self.assertEqual(self.continue_google(browser, ticket, accept_terms=False)[1]["error"]["code"], "terms_required")
        failed = self.continue_google(browser, ticket, accept_terms=True, name="  ")
        self.assertEqual((failed[0], failed[1]["error"]["code"]), (400, "validation_error"))
        self.assertIsNone(self.app.auth.find_by_email(email))
        status, response, _ = self.continue_google(browser, ticket, accept_terms=True, name="  Edited   Google ",
                                                   role="owner", email="forged@gmail.com", subject="forged")
        self.assertEqual(status, 200, response)
        user = response["user"]
        self.assertEqual((user["email"], user["role"], user["has_password"]), (email, "user", False))
        self.assertEqual(user["name"], "Edited Google")
        self.assertEqual(browser.get("/api/auth/session")[1]["user"]["id"], user["id"])
        self.assertEqual(browser.patch("/api/me", {"name": "Custom profile"})[0], 200)
        self.assertEqual(browser.post("/api/auth/logout")[0], 200)
        self.assertEqual(self.continue_google(browser, ticket, accept_terms=True)[0], 401)
        for intent in ("login", "register"):
            claims = self.claims(self.start(browser, intent), email=email, subject="terms")
            status, response, _ = self.exchange(browser, claims, intent, onboarding=True)
            self.assertEqual(status, 200)
            self.assertEqual((response["user"]["id"], response["user"]["name"]), (user["id"], "Custom profile"))
            self.assertEqual(browser.post("/api/auth/logout")[0], 200)

    def test_login_onboarding_uses_name_components_and_requests_missing_name(self):
        for index, (parts, expected) in enumerate((({"given_name": " Nia ", "family_name": "Chen"}, "Nia Chen"),
                                                   ({"given_name": None, "family_name": None}, ""))):
            browser = self.client()
            email = f"google-name-{index}@gmail.com"
            claims = self.claims(self.start(browser, "login"), email=email, subject=f"google-name-{index}", **parts)
            claims["name"] = None
            status, step, _ = self.exchange(browser, claims, "login", onboarding=True)
            self.assertEqual((status, step["google_step"], step["name"]), (202, "terms", expected))
            if not expected:
                status, error, _ = self.continue_google(browser, step["ticket"], accept_terms=True)
                self.assertEqual(status, 400)
                self.assertIn("name", error["error"]["fields"])
                expected = "Name entered by user"
            status, result, _ = self.continue_google(browser, step["ticket"], accept_terms=True, name=expected)
            self.assertEqual(status, 200)
            self.assertEqual(result["user"]["name"], expected)

    def test_concurrent_google_profiles_cannot_create_duplicate_accounts(self):
        email = "concurrent-profile@gmail.com"
        attempts = []
        for intent in ("login", "register"):
            browser = self.client()
            claims = self.claims(self.start(browser, intent), email=email, subject="concurrent-profile")
            status, step, _ = self.exchange(browser, claims, intent, onboarding=True)
            self.assertEqual(status, 202)
            attempts.append((browser, step["ticket"]))

        def create_account(attempt):
            browser, ticket = attempt
            return self.continue_google(browser, ticket, accept_terms=True)[0]

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(create_account, attempts)), [200, 409])
        users = [user for user in self.app.db.users.read().values() if user.get("google_subject") == "concurrent-profile"]
        self.assertEqual([user["email"] for user in users], [email])

    def test_auth_page_connects_matching_account_only_after_password_proof(self):
        email = "auth-page-link@virelix.test"
        member = self.signup(email)
        account_id = member.get("/api/me")[1]["id"]
        self.assertEqual(member.patch("/api/me", {"name": "Original Workspace"})[0], 200)
        member.post("/api/collections", {"name": "Original collection"})
        with self.app.db.users.update() as users:
            users[account_id]["role"] = "admin"
        browser = self.client()
        claims = self.claims(self.start(browser, "login"), email=email, subject="auth-page-link")
        status, step, _ = self.exchange(browser, claims, "login", onboarding=True, remember=True)
        self.assertEqual((status, step["google_step"]), (202, "link"))
        self.assertEqual(step["name"], "Fixture Member")
        ticket = step["ticket"]
        self.assertEqual(self.continue_google(self.client(), ticket, password=PASSWORD)[0], 401)
        self.assertEqual(self.continue_google(browser, ticket, password="incorrect")[1]["error"]["code"], "invalid_password")
        self.assertFalse(browser.get("/api/auth/session")[1]["authenticated"])
        self.assertFalse(self.app.auth.get(account_id).get("google_subject"))

        def submit():
            tab = self.client()
            tab.cookies.update(browser.cookies)
            return self.continue_google(tab, ticket, password=PASSWORD)

        with ThreadPoolExecutor(2) as pool:
            results = sorted(pool.map(lambda _: submit(), range(2)), key=lambda item: item[0])
        self.assertEqual([entry[0] for entry in results], [200, 401])
        linked = results[0][1]["user"]
        self.assertEqual((linked["id"], linked["role"], linked["google_connected"]), (account_id, "admin", True))
        self.assertEqual(linked["name"], "Original Workspace")
        self.assertIn("Max-Age", results[0][2].getheader("Set-Cookie"))
        self.assertEqual(member.get("/api/collections")[1]["items"][0]["name"], "Original collection")
        claims = self.claims(self.start(browser, "login"), email=email, subject="auth-page-link")
        self.assertEqual(self.exchange(browser, claims, "login", onboarding=True)[1]["user"]["id"], account_id)

    def test_onboarding_ticket_expires_and_rechecks_account_status(self):
        email = "onboarding-suspended@virelix.test"
        member = self.signup(email)
        account_id = member.get("/api/me")[1]["id"]
        browser = self.client()

        def linking_ticket():
            claims = self.claims(self.start(browser), email=email, subject="onboarding-suspended")
            status, response, _ = self.exchange(browser, claims, onboarding=True)
            self.assertEqual((status, response["google_step"]), (202, "link"))
            return response["ticket"]

        expired = linking_ticket()
        digest = security.token_hash(expired)
        with self.app.google.challenge_lock:
            self.app.google.onboarding[digest] = replace(self.app.google.onboarding[digest], expires_at=0)
        self.assertEqual(self.continue_google(browser, expired, password=PASSWORD)[0], 401)
        ticket = linking_ticket()
        with self.app.db.users.update() as users:
            users[account_id]["status"] = "suspended"
        self.assertEqual(self.continue_google(browser, ticket, password=PASSWORD)[0], 409)
        self.assertFalse(self.app.auth.get(account_id).get("google_subject"))
        self.assertFalse(browser.get("/api/auth/session")[1]["authenticated"])

    def test_create_sign_in_and_replay(self):
        browser = self.client()
        claims = self.claims(self.start(browser), email="google-new@gmail.com", subject="500")
        wrong_context = self.exchange(self.client(), claims, accept_terms=True)
        self.assertEqual(wrong_context[0], 401)
        status, response, _ = self.exchange(browser, claims, accept_terms=True, role="owner", remember=True)
        self.assertEqual(status, 200, response)
        user = response["user"]
        self.assertEqual(user["role"], "user")
        self.assertTrue(user["google_connected"])
        self.assertFalse(user["has_password"])
        self.assertNotIn("google_subject", user)
        self.assertIsNone(self.app.auth.get(user["id"])["password_hash"])
        self.assertEqual(browser.post("/api/auth/logout")[0], 200)
        self.assertEqual(self.exchange(browser, claims, accept_terms=True)[0], 401)
        claims = self.claims(self.start(browser, "login"), email="current@gmail.com", subject="500")
        result = self.exchange(browser, claims, "login")[1]["user"]
        self.assertEqual((result["id"], result["email"]), (user["id"], "google-new@gmail.com"))
        self.assertEqual(browser.post("/api/auth/logout")[0], 200)
        self.assertEqual(browser.post("/api/auth/login", {"email": user["email"], "password": PASSWORD})[0], 401)
        with self.app.db.users.update() as users:
            users[user["id"]]["status"] = "suspended"
        self.assertEqual(self.exchange(browser, self.claims(self.start(browser, "login"), subject="500"), "login")[0], 403)

    def test_strict_origin_nonce_claims_and_terms(self):
        browser = self.client()
        self.assertEqual(browser.post("/api/auth/google/challenge", {"intent": "login"})[0], 403)
        self.assertEqual(browser.post("/api/auth/google/challenge", {"intent": "login"},
                                      origin="https://different.invalid")[0], 403)
        self.assertEqual(browser.post("/api/auth/google/challenge", {"intent": "login"},
                                      origin=self.cfg.base_url, csrf=False)[0], 403)
        nonce = self.start(browser)
        for invalid in ({"aud": "wrong"}, {"azp": "wrong"}, {"iss": "https://different.invalid"},
                        {"exp": 1}, {"nonce": None}, {"email_verified": False}, {"sub": None}):
            claims = dict(self.claims(nonce), **invalid)
            with self.subTest(invalid=invalid):
                self.assertEqual(self.exchange(browser, claims, accept_terms=True)[0], 401)
        self.assertEqual(self.exchange(browser, self.claims(nonce), accept_terms=False)[0], 400)
        self.assertEqual(self.exchange(browser, self.claims(nonce), accept_terms=True)[0], 401)
        self.assertEqual(self.exchange(browser, self.claims(self.start(browser), email=OWNER_EMAIL),
                                       accept_terms=True)[0], 409)
        with self.app.google.challenge_lock:
            nonce = self.start_expired_challenge(browser)
        self.assertEqual(self.exchange(browser, self.claims(nonce), accept_terms=True)[0], 401)

    def start_expired_challenge(self, browser):
        nonce = security.new_token()
        self.app.google.challenges[security.token_hash(nonce)] = (
            (security.token_hash(browser.cookies["vx_csrf"]), ""), "register", 1)
        return nonce

    def test_real_verifier_rejects_bad_signature_and_accepts_signed_credential(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from google.auth import crypt, jwt

        def signer():
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption())
            public = key.public_key().public_bytes(serialization.Encoding.PEM,
                                                   serialization.PublicFormat.SubjectPublicKeyInfo)
            return crypt.RSASigner.from_string(pem, key_id="fixture"), public.decode()

        trusted, public = signer()
        other, _ = signer()
        browser = self.client()
        claims = self.claims(self.start(browser), email="signed@gmail.com", subject="signed")
        certificates = SimpleNamespace(status=200, data=json.dumps({"fixture": public}).encode())
        with patch.object(self.app.google, "transport", return_value=certificates):
            issued = int(time.time())
            for signer_, overrides, expected in [
                (other, {}, 401),
                (trusted, {"iat": issued - 60, "exp": issued - 1}, 401),
                (trusted, {"iat": issued + 30}, 401),
                (trusted, {"iat": issued + 2}, 200),
            ]:
                credential = jwt.encode(signer_, dict(claims, **overrides)).decode()
                result = browser.post("/api/auth/google", {"credential": credential, "intent": "register",
                                                           "accept_terms": True}, origin=self.cfg.base_url)
                self.assertEqual(result[0], expected, result[1])

    def test_concurrent_callbacks_consume_a_challenge_once(self):
        browser = self.client()
        nonce = self.start(browser)
        latest = self.start(browser)
        self.assertFalse(nonce == latest)
        claims = self.claims(nonce, email="concurrent-google@gmail.com", subject="concurrent")
        data = {"credential": "x" * 120, "intent": "register", "accept_terms": True}

        def submit():
            tab = self.client()
            tab.cookies.update(browser.cookies)
            return tab.post("/api/auth/google", data, origin=self.cfg.base_url)[0]

        with patch.object(self.app.google, "_claims", return_value=claims), ThreadPoolExecutor(2) as pool:
            results = sorted(pool.map(lambda _: submit(), range(2)))
        self.assertEqual(results, [200, 401])

    def test_diagnostics_report_only_validation_stage(self):
        browser = self.client()
        nonce = self.start(browser)
        claims = self.claims(nonce, email="stage-fixture@gmail.com", subject="stage-fixture")
        output = StringIO()
        with patch.object(self.cfg, "google_diagnostics", True), redirect_stderr(output):
            result = self.exchange(self.client(), claims, accept_terms=True)
        self.assertEqual(result[0], 401)
        self.assertEqual(output.getvalue(), "[virelix] Google auth http=401 stage=challenge_browser\n")

    def test_link_conflict_preserves_account_and_prevents_duplicate_identity(self):
        email = "original@virelix.test"
        member = self.signup(email)
        baseline = member.get("/api/me")[1]
        member.post("/api/collections", {"name": "Keep this collection"})
        stranger = self.client()
        status, err, _ = self.exchange(stranger, self.claims(self.start(stranger), email=email, subject="600"),
                                       accept_terms=True)
        self.assertEqual((status, err["error"]["code"]), (409, "google_account_conflict"))
        self.assertEqual(self.exchange(member, self.claims(self.start(member, "link"), email=email, subject="600"),
                                       "link", password="wrong")[0], 400)
        self.assertEqual(self.exchange(member, self.claims(self.start(member, "link"), email="other@virelix.test",
                                                           subject="600"), "link", password=PASSWORD)[0], 409)
        status, linked, _ = self.exchange(member, self.claims(self.start(member, "link"), email=email, subject="600"),
                                          "link", password=PASSWORD)
        self.assertEqual(status, 200, linked)
        self.assertEqual(linked["user"]["id"], baseline["id"])
        self.assertEqual(linked["user"]["prefs"], baseline["prefs"])
        self.assertEqual(member.get("/api/collections")[1]["items"][0]["name"], "Keep this collection")
        second = self.signup("second@virelix.test")
        self.assertEqual(self.exchange(second, self.claims(self.start(second, "link"), email="second@virelix.test",
                                                           subject="600"), "link", password=PASSWORD)[0], 409)
        self.assertEqual(stranger.post("/api/me/google/disconnect", {"password": PASSWORD}, origin=self.cfg.base_url)[0], 401)
        self.assertEqual(member.post("/api/me/google/disconnect", {"password": "wrong"}, origin=self.cfg.base_url)[0], 400)
        self.assertFalse(member.post("/api/me/google/disconnect", {"password": PASSWORD},
                                     origin=self.cfg.base_url)[1]["user"]["google_connected"])

    def test_third_party_email_requires_same_browser_and_email_proof(self):
        email = "non-hosted@virelix.test"
        browser = self.client()
        self.assertEqual(self.exchange(browser, self.claims(self.start(browser), email=email, subject="700"),
                                       accept_terms=True)[0], 202)
        self.assertIsNone(self.app.auth.find_by_email(email))
        token = self.token_from(email, "google_verify")
        stranger = self.client()
        request = {"token": token}
        self.assertEqual(stranger.post("/api/auth/google/verify-email", request, origin=self.cfg.base_url)[0], 400)
        self.assertEqual(browser.post("/api/auth/google/verify-email", request, origin=self.cfg.base_url)[0], 200)
        self.assertEqual(browser.post("/api/me/google/disconnect", {"password": PASSWORD},
                                      origin=self.cfg.base_url)[0], 409)
        self.assertEqual(browser.post("/api/auth/logout")[0], 200)
        self.assertEqual(browser.post("/api/auth/google/verify-email", request, origin=self.cfg.base_url)[0], 400)
        self.assertEqual(browser.post("/api/auth/forgot-password", {"email": email})[0], 200)
        reset_link = self.token_from(email, "reset")
        result = browser.post("/api/auth/reset-password", {"token": reset_link, "password": PASSWORD,
                                                           "confirm_password": PASSWORD})
        self.assertEqual(result[0], 200, result[1])
        self.assertEqual(browser.post("/api/auth/login", {"email": email, "password": PASSWORD})[0], 200)

    def test_google_only_member_is_not_eligible_for_later_owner_bootstrap(self):
        identity = Identity("800", "future-owner@gmail.com", "Fixture Member", True)
        user = self.app.google._create(identity)
        with patch.object(self.app.auth, "configured_owner", identity.email):
            self.app.auth.reconcile_owner()
        self.assertEqual(self.app.auth.get(user["id"])["role"], "user")

    def test_scoped_headers_and_disabled_google(self):
        browser = self.client()
        _, document, login = browser.get("/login")
        self.assertIn("accounts.google.com/gsi/client", login.getheader("Content-Security-Policy"))
        self.assertEqual(login.getheader("Cross-Origin-Opener-Policy"), "same-origin-allow-popups")
        self.assertEqual(login.getheader("Cache-Control"), "no-store")
        self.assertIn(b' src="/assets/js/main.js" nonce=', document)
        for path in ("/", "/privacy", "/terms", "/verify-email"):
            status, _, response = browser.get(path)
            self.assertEqual(status, 200)
            self.assertNotIn("accounts.google.com", response.getheader("Content-Security-Policy"))
        with patch.object(self.cfg, "google_auth_enabled", False):
            self.assertFalse(browser.get("/api/auth/session")[1]["google_auth"])
            self.assertEqual(browser.post("/api/auth/google/challenge", {"intent": "login"}, origin=self.cfg.base_url)[0], 503)
