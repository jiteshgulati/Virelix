"""Google Identity Services credential verification and explicit account linking."""

import hmac
import importlib.util
import re
import sys
import threading
from dataclasses import dataclass, replace
from time import monotonic
from types import SimpleNamespace
from urllib.request import Request, urlopen

from backend import security as sec
from backend.services.auth import DEFAULT_PREFS
from backend.services.common import conflict, now
from backend.web import HttpError, bad_request

CHALLENGE_SECONDS = 300
MAX_CHALLENGES = 2048
ISSUED_AT_SKEW_SECONDS = 5
ISSUERS = ("accounts.google.com", "https://accounts.google.com")
BUTTON_WIDTHS = (200, 224, 240, 256, 280, 304, 320, 336, 350, 368, 386, 400)


def _display_name(value):
    return " ".join(sec.clean_text(value, max_len=80, field="Full name").split())


def _verified_name(claims):
    def read(value):
        try:
            return _display_name(value)
        except ValueError:
            return ""

    name = read(claims.get("name"))
    if name:
        return name
    given = read(claims.get("given_name"))
    family = read(claims.get("family_name"))
    return read(f"{given} {family}") or given or family


class CertificateTransport:
    """Cache Google's public certificates. ID tokens stay in the local verifier."""

    def __init__(self):
        self.lock = threading.Lock()
        self.response = None
        self.expires = 0

    def __call__(self, url, method="GET", body=None, headers=None, **_options):
        from google.auth.exceptions import TransportError
        with self.lock:
            if self.response and self.expires > now():
                return self.response
            try:
                with urlopen(Request(url, data=body, headers=headers or {}, method=method), timeout=4) as reply:
                    data = reply.read(65_537)
                    if len(data) > 65_536:
                        raise TransportError("Invalid public certificate response")
                    response = SimpleNamespace(status=reply.status, data=data, headers=reply.headers)
                    max_age = re.search(r"\bmax-age=(\d{1,8})", reply.headers.get("Cache-Control", ""))
                    if reply.status == 200 and max_age:
                        self.response = response
                        self.expires = now() + min(int(max_age[1]), 3600)
                    return response
            except (OSError, ValueError) as exc:
                raise TransportError("Cannot retrieve Google's public certificates") from exc


@dataclass(frozen=True)
class Identity:
    subject: str
    email: str
    name: str
    authoritative: bool


@dataclass(frozen=True)
class Onboarding:
    identity: Identity
    browser_hash: str
    expires_at: float
    remember: bool
    user_id: str | None


class GoogleIdentity:
    def __init__(self, cfg, auth):
        self.cfg = cfg
        self.auth = auth
        self.db = auth.db
        self.transport = CertificateTransport()
        self.challenge_lock = threading.Lock()
        self.challenges = {}
        self.onboarding = {}
        self.requests = sec.RateLimiter(limit=24, window=60)

    @property
    def available(self):
        client_id = self.cfg.google_client_id
        return bool(self.cfg.google_auth_enabled
                    and self.cfg.valid_public_origin
                    and re.fullmatch(r"[A-Za-z0-9-]+\.apps\.googleusercontent\.com", client_id)
                    and importlib.util.find_spec("google")
                    and importlib.util.find_spec("google.auth"))

    def _require_available(self):
        if not self.available:
            raise HttpError(503, "google_unavailable", "Google sign-in is temporarily unavailable.")

    def diagnostic(self, status, stage):
        if self.cfg.is_development and self.cfg.google_diagnostics:
            print(f"[virelix] Google auth http={status} stage={stage}", file=sys.stderr, flush=True)

    def _invalid(self, stage="credential_format"):
        self.diagnostic(401, stage)
        return HttpError(401, "google_invalid", "This Google sign-in attempt is invalid or expired. Try again.")

    def _limit(self, client, browser):
        if not self.requests.allow(f"ip:{client}") or not self.requests.allow(f"google:{client}:{sec.token_hash(browser)}"):
            raise HttpError(429, "rate_limited", "Too many Google sign-in attempts. Try again in a minute.", retry_after=60)

    def challenge(self, intent, browser, client, user):
        self._require_available()
        self._limit(client, browser)
        key = (sec.token_hash(browser), user["id"] if user else "")
        if (user and intent != "link") or (not user and intent not in ("login", "register")):
            raise HttpError(403, "google_context", "Start this action from the appropriate Virelix page.")
        nonce = sec.new_token()
        with self.challenge_lock:
            issued = monotonic()
            expired = [digest for digest, attempt in self.challenges.items() if attempt[2] <= issued]
            for digest in expired:
                del self.challenges[digest]
            if len(self.challenges) >= MAX_CHALLENGES:
                raise HttpError(503, "google_unavailable", "Google sign-in is temporarily busy. Try again shortly.")
            self.challenges[sec.token_hash(nonce)] = (key, intent, issued + CHALLENGE_SECONDS)
        self.diagnostic(200, "challenge_issued")
        return {"nonce": nonce, "client_id": self.cfg.google_client_id,
                "expires_in": CHALLENGE_SECONDS, "button_widths": BUTTON_WIDTHS}

    def _claims(self, credential):
        from google.auth.exceptions import GoogleAuthError, TransportError
        from google.oauth2.id_token import verify_oauth2_token
        try:
            return verify_oauth2_token(
                credential, self.transport, self.cfg.google_client_id,
                clock_skew_in_seconds=ISSUED_AT_SKEW_SECONDS,
            )
        except TransportError:
            self.diagnostic(503, "certificate_transport")
            raise HttpError(503, "google_unavailable", "Google sign-in is temporarily unavailable.") from None
        except (ValueError, GoogleAuthError, KeyError, TypeError) as exc:
            message = str(exc)
            stages = (("Token used too early", "token_issued_in_future"),
                      ("Token expired", "token_expired"),
                      ("Wrong issuer", "token_issuer"),
                      ("Token has wrong audience", "token_audience"),
                      ("Could not verify token signature", "token_signature"),
                      ("Certificate for key id", "token_signing_key"))
            stage = next((stage for prefix, stage in stages if message.startswith(prefix)), "token_verifier")
            raise self._invalid(stage) from None

    def _identity(self, credential, browser, intent, user):
        if not isinstance(credential, str) or not 100 <= len(credential) <= 8192:
            raise self._invalid()
        claims = self._claims(credential)
        nonce, subject, email = (claims.get(key) for key in ("nonce", "sub", "email"))
        if claims.get("iss") not in ISSUERS:
            raise self._invalid("token_issuer")
        if claims.get("aud") != self.cfg.google_client_id:
            raise self._invalid("token_audience")
        if claims.get("azp", self.cfg.google_client_id) != self.cfg.google_client_id:
            raise self._invalid("token_authorized_party")
        current_time = now()
        issued, expires = claims.get("iat"), claims.get("exp")
        if type(issued) is not int or issued > current_time + ISSUED_AT_SKEW_SECONDS:
            raise self._invalid("token_issued_in_future")
        # The verifier's skew applies to both timestamps. Only iat gets a grace period here.
        if type(expires) is not int or expires <= current_time or expires <= issued:
            raise self._invalid("token_expired")
        if nonce is None:
            raise self._invalid("token_nonce_missing")
        if not isinstance(nonce, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", nonce):
            raise self._invalid("token_nonce_format")
        if not isinstance(subject, str) or not re.fullmatch(r"[!-~]{1,255}", subject):
            raise self._invalid("token_subject")
        if not isinstance(email, str) or claims.get("email_verified") is not True:
            raise self._invalid("token_email")
        email = sec.normalize_email(email)
        if not sec.valid_email(email):
            raise self._invalid("token_email")
        key = (sec.token_hash(browser), user["id"] if user else "")
        digest = sec.token_hash(nonce)
        with self.challenge_lock:
            attempt = self.challenges.get(digest)
            if not attempt:
                raise self._invalid("challenge_missing_or_used")
            if attempt[2] <= monotonic():
                raise self._invalid("challenge_expired")
            if attempt[0] != key:
                raise self._invalid("challenge_browser")
            if attempt[1] != intent:
                raise self._invalid("challenge_intent")
            del self.challenges[digest]
        self.diagnostic(200, "credential_verified")
        name = _verified_name(claims)
        hosted_domain = claims.get("hd")
        authoritative = email.endswith("@gmail.com") or (
            isinstance(hosted_domain, str) and bool(hosted_domain) and email.rsplit("@", 1)[1] == hosted_domain.lower()
        )
        return Identity(subject, email, name, authoritative)

    @staticmethod
    def _linked(users, subject):
        return next((user for user in users.values() if user.get("google_subject") == subject), None)

    def _check_new(self, users, identity):
        if identity.email == self.auth.configured_owner:
            raise conflict("Use the password form for the designated Owner account, then connect Google in Account settings.",
                           "google_account_conflict")
        if any(record["email"] == identity.email for record in users.values()):
            raise conflict("Use your existing sign-in method for this Virelix account.", "google_account_conflict")
        if self._linked(users, identity.subject):
            raise conflict("This Google account is already connected. Sign in to continue.", "google_identity_conflict")

    def _create(self, identity):
        with self.db.users.update() as users:
            self._check_new(users, identity)
            started = now()
            user = {"id": sec.new_id("usr"), "name": identity.name, "email": identity.email,
                    "google_subject": identity.subject, "registration_method": "google",
                    "role": "user", "status": "active", "email_verified": True, "verified_at": started,
                    "created_at": started, "updated_at": started, "last_login_at": None,
                    "password_hash": None, "password_changed_at": None, "terms_accepted_at": started,
                    "prefs": dict(DEFAULT_PREFS)}
            users[user["id"]] = user
        return user

    def _offer_onboarding(self, identity, browser, remember, user=None):
        ticket = sec.new_token()
        name = identity.name
        if user and identity.authoritative:
            name = user["name"]
        with self.challenge_lock:
            issued = monotonic()
            for digest, step in list(self.onboarding.items()):
                if step.expires_at <= issued:
                    del self.onboarding[digest]
            if len(self.onboarding) >= MAX_CHALLENGES:
                raise HttpError(503, "google_unavailable", "Google sign-in is temporarily busy. Try again shortly.")
            self.onboarding[sec.token_hash(ticket)] = Onboarding(
                identity, sec.token_hash(browser), issued + CHALLENGE_SECONDS, remember, user["id"] if user else None)
        return "onboarding", {"google_step": "link" if user else "terms", "ticket": ticket,
                              "email": identity.email, "name": name}

    def exchange(self, data, browser, client, user=None):
        self._require_available()
        self._limit(client, browser)
        intent = data.get("intent")
        if (user and intent != "link") or (not user and intent not in ("login", "register")):
            raise HttpError(403, "google_context", "Start this action from the appropriate Virelix page.")
        identity = self._identity(data.get("credential"), browser, intent, user)
        if intent == "link":
            return "linked", self._change_link(user, data.get("password"), identity)
        users = self.db.users.read()
        linked = self._linked(users, identity.subject)
        if linked:
            return "login", linked
        remember = data.get("remember") is True
        onboarding = data.get("onboarding") is True
        if onboarding:
            existing = next((record for record in users.values() if record["email"] == identity.email), None)
            if (existing and existing["status"] == "active" and existing.get("email_verified")
                    and existing.get("password_hash") and not existing.get("google_subject")):
                return self._offer_onboarding(identity, browser, remember, existing)
        self._check_new(users, identity)
        if onboarding:
            return self._offer_onboarding(identity, browser, remember)
        if intent == "login":
            raise HttpError(404, "google_account_missing", "There is no account connected to Google. Create an account to continue.")
        if data.get("accept_terms") is not True:
            raise bad_request("Accept the Terms of Service before continuing.", "terms_required")
        return self._register(identity, browser, client, remember)

    def _register(self, identity, browser, client, remember):
        if not self.auth.register_limiter.allow(client):
            raise HttpError(429, "rate_limited", "Too many sign-up attempts. Try again later.", retry_after=900)
        if not identity.name:
            identity = replace(identity, name="Virelix member")
        if identity.authoritative:
            return "login", self._create(identity)
        # The extra email proof is only offered for a still-unclaimed identity.
        self._check_new(self.db.users.read(), identity)
        return "pending", self._verify_third_party_email(identity, browser, remember)

    def continue_onboarding(self, data, browser, client):
        self._require_available()
        self._limit(client, browser)
        ticket = data.get("ticket")
        if not isinstance(ticket, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", ticket):
            raise self._invalid("onboarding_ticket")
        digest = sec.token_hash(ticket)
        with self.challenge_lock:
            step = self.onboarding.get(digest)
            if (not step or step.expires_at <= monotonic()
                    or not hmac.compare_digest(step.browser_hash, sec.token_hash(browser))):
                raise self._invalid("onboarding_ticket")
            identity = step.identity
            if not step.user_id:
                if data.get("accept_terms") is not True:
                    raise bad_request("Accept the Terms of Service before continuing.", "terms_required")
                try:
                    name = _display_name(data.get("name", identity.name))
                except ValueError as error:
                    raise bad_request("Please check your full name.", "validation_error",
                                      fields={"name": str(error)}) from None
                identity = replace(identity, name=name)
            # Claim the ticket before touching the account. Concurrent or replayed POSTs cannot complete it twice.
            del self.onboarding[digest]
        if not step.user_id:
            status, result = self._register(identity, browser, client, step.remember)
            return status, result, step.remember
        try:
            user = self.auth.get(step.user_id)
            if not user or user["status"] != "active" or not user.get("email_verified"):
                raise conflict("Sign in again and retry.", "google_context")
            linked = self._change_link(user, data.get("password"), step.identity)
        except HttpError as error:
            if error.code in ("invalid_password", "too_many_attempts"):
                with self.challenge_lock:
                    if step.expires_at > monotonic() and len(self.onboarding) < MAX_CHALLENGES:
                        self.onboarding[digest] = step
            raise
        return "login", linked, step.remember

    def _verify_third_party_email(self, identity, browser, remember):
        if not self.auth.resend_cooldown.allow(f"google:{identity.email}"):
            raise HttpError(429, "rate_limited", "Please wait a minute before requesting another link.", retry_after=60)
        token = sec.new_token()
        browser_hash = sec.token_hash(browser)
        with self.db.tokens.update() as tokens:
            for key, record in list(tokens.items()):
                if record["kind"] == "google_signup" and (record["expires_at"] <= now() or (
                        record["browser"] == browser_hash and record["email"] == identity.email)):
                    del tokens[key]
            tokens[sec.token_hash(token)] = {"kind": "google_signup", "user_id": "",
                                             "email": identity.email, "name": identity.name,
                                             "subject": identity.subject, "browser": browser_hash,
                                             "remember": remember, "used_at": None,
                                             "expires_at": now() + self.cfg.verify_token_hours * 3600}
        link = f"{self.cfg.base_url}/verify-email?google=1#token={token}"
        status = self.auth.mailer.send(identity.email, "Verify your Virelix account",
            f"Hello {identity.name},\n\nOpen this link in the same browser where you signed up with Google:\n{link}\n\n"
            f"It expires in {self.cfg.verify_token_hours} hours and works once. If you didn't sign up, ignore this email.",
            link=link, kind="google_verify")["status"]
        return {"email": identity.email, "status": status}

    def complete(self, token, browser, client):
        self._require_available()
        self._limit(client, browser)
        if not isinstance(token, str) or not 20 <= len(token) <= 100:
            raise bad_request("This link is invalid.", "token_invalid")
        with self.db.tokens.update() as tokens:
            record = tokens.get(sec.token_hash(token))
            self.auth._check_token(record, "google_signup")
            if not hmac.compare_digest(record["browser"], sec.token_hash(browser)):
                raise bad_request("Open this link in the browser where you signed up with Google.", "google_verification_browser")
            user = self._create(Identity(record["subject"], record["email"], record["name"], False))
            record["used_at"] = now()
            return user, record["remember"]

    def unlink(self, user, password):
        return self._change_link(user, password, None)

    def _change_link(self, user, password, identity):
        password_hash = user.get("password_hash")
        if not password_hash:
            raise conflict("Set a password before changing your connected Google account.", "password_required")
        wait = self.auth.password_throttle.retry_after(user["id"], "google-link")
        if wait:
            raise HttpError(429, "too_many_attempts", "Too many incorrect passwords. Try again later.", retry_after=wait)
        if not isinstance(password, str) or len(password) > 128 or not sec.verify_password(password, password_hash):
            self.auth.password_throttle.fail(user["id"], "google-link")
            raise bad_request("Your current password is incorrect.", "invalid_password")
        self.auth.password_throttle.succeed(user["id"], "google-link")
        with self.db.users.update() as users:
            current = users[user["id"]]
            if current["status"] != "active" or current.get("password_hash") != password_hash or not current.get("email_verified"):
                raise conflict("Sign in again and retry.", "google_context")
            if identity:
                if identity.email != current["email"]:
                    raise conflict("Choose the Google account that uses your verified Virelix email.", "google_email_mismatch")
                if current.get("google_subject"):
                    raise conflict("Disconnect your existing Google account first.", "google_identity_conflict")
                if self._linked(users, identity.subject):
                    raise conflict("This Google account is already connected to Virelix.", "google_identity_conflict")
                current["google_subject"] = identity.subject
            else:
                current.pop("google_subject", None)
            current["updated_at"] = now()
            result = dict(current)
        self.auth.notifier.push(result["id"], "security", "Google account connected" if identity else "Google account disconnected")
        return result
