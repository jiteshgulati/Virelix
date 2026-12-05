"""Transactional SMTP delivery and the isolated development mailbox."""

from __future__ import annotations

import re
import smtplib
import ssl
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from email.headerregistry import Address
from email.message import EmailMessage
from html import escape

from backend.security import new_id, valid_email
from backend.services.common import iso, now

ACTIONS = {
    "verify": ("Every discovery starts somewhere.", "Verify email address"),
    "google_verify": ("Every discovery starts somewhere.", "Verify email address"),
    "reset": ("Reset your password.", "Reset password"),
    "invite": ("You’re invited to Virelix.", "Open invitation"),
    "security": ("Your Virelix password was updated.", "Open password recovery"),
}


class DevMailbox:
    provider = "development-mailbox"
    local = True
    MAX = 200

    def __init__(self, db, *, enabled: bool, quiet: bool = False):
        self.db = db
        self.enabled = enabled
        self.quiet = quiet

    @property
    def status(self):
        return "development" if self.enabled else "unavailable"

    def send(self, to: str, subject: str, text: str, link: str | None = None, kind: str = "general") -> dict:
        if not self.enabled:
            return {"status": "unavailable"}
        message = {"id": new_id("msg"), "to": to, "subject": subject, "text": text, "link": link,
                   "kind": kind, "created_at": iso(now()), "provider": self.provider}
        with self.db.outbox.update() as box:
            box.insert(0, message)
            del box[self.MAX:]
        if not self.quiet:
            print(f"\n[virelix dev mailbox] {subject}\n  to:   {to}\n  link: {link or '—'}\n", file=sys.stderr)
        return {**message, "status": "development"}

    def list(self) -> list:
        return self.db.outbox.read()

    def clear(self) -> None:
        with self.db.outbox.update() as box:
            box.clear()

    def submit(self, operation) -> bool:
        if not self.enabled:
            return False
        operation()
        return True


def message_for(cfg, to, subject, text, link, kind):
    message = EmailMessage()
    message["From"] = Address(display_name=cfg.from_name, addr_spec=cfg.from_email)
    message["To"] = Address(addr_spec=to)
    message["Subject"] = subject
    message.set_content(f"{text}\n\nQuestions? Contact {cfg.from_email}.")
    heading, action = ACTIONS.get(kind, (subject, "Continue to Virelix"))
    safe_link = escape(link or "", quote=True)
    button = (f'<p><a href="{safe_link}" style="display:inline-block;background:#202020;color:#fff;'
              f'padding:13px 18px;border-radius:5px;text-decoration:none;font-weight:600">{escape(action)}</a></p>'
              f'<p style="font-size:13px;color:#505050">If the button does not open, copy this link:<br>'
              f'<span style="overflow-wrap:anywhere">{safe_link}</span></p>') if link else ""
    text_without_link = text.replace(link, "", 1) if link else text
    paragraphs = "".join(f"<p>{escape(part).replace(chr(10), '<br>')}</p>"
                         for part in text_without_link.split("\n\n") if part.strip())
    message.add_alternative(
        '<!doctype html><html lang="en"><body style="margin:0;background:#f5f5f5;color:#202020;'
        'font:16px/1.55 Arial,sans-serif"><div style="margin:0 auto;max-width:540px;padding:32px 24px;'
        'background:#fff"><p style="margin-top:0;font-weight:700">Virelix</p>'
        f'<h1 style="font-size:26px;line-height:1.2">{escape(heading)}</h1>{paragraphs}{button}'
        f'<p style="font-size:13px;color:#505050">Questions? Contact {escape(cfg.from_email)}.</p></div></body></html>',
        subtype="html")
    return message


class SmtpMailer:
    provider = "smtp"
    local = False
    TIMEOUT = 4

    def __init__(self, cfg, *, quiet=False):
        self.cfg = cfg
        self.quiet = quiet
        self.password = re.sub(r"\s+", "", cfg.password) if cfg.host.lower() == "smtp.gmail.com" else cfg.password
        self.enabled = (bool(self.password and cfg.username and valid_email(cfg.from_email) and cfg.port)
                        and bool(re.fullmatch(r"[A-Za-z0-9.-]+", cfg.host))
                        and not any(c in cfg.from_name for c in "\r\n")
                        and (cfg.starttls or cfg.port == 465))
        self._connections = threading.BoundedSemaphore(3)
        self._queue = threading.BoundedSemaphore(12)
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mail")
        self._tls = ssl.create_default_context()

    @property
    def status(self):
        return "ready" if self.enabled else "unavailable"

    def submit(self, operation) -> bool:
        if not self.enabled or not self._queue.acquire(blocking=False):
            return False
        try:
            self._executor.submit(self._run, operation)
        except RuntimeError:
            self._queue.release()
            return False
        return True

    def _run(self, operation):
        try:
            operation()
        except Exception:
            self._diagnostic("worker_failed")
        finally:
            self._queue.release()

    def _diagnostic(self, code, status=None):
        if not self.quiet:
            print(f"[virelix] SMTP {code}" + (f" ({status})" if status else ""), file=sys.stderr)

    def send(self, to, subject, text, link=None, kind="general"):
        if not self.enabled or not self._connections.acquire(blocking=False):
            return {"status": "unavailable"}
        try:
            message = message_for(self.cfg, to, subject, text, link, kind)
            for attempt in range(2):
                retry = self._send_message(message)
                if retry is None:
                    return {"status": "accepted"}
                if not retry or attempt:
                    return {"status": "unavailable"}
                time.sleep(0.25)
        except ValueError:
            self._diagnostic("invalid_headers")
            return {"status": "unavailable"}
        finally:
            self._connections.release()

    def _send_message(self, message):
        connection = None
        sending = False
        try:
            cfg = self.cfg
            if cfg.starttls:
                connection = smtplib.SMTP(cfg.host, cfg.port, timeout=self.TIMEOUT)
                connection.starttls(context=self._tls)
            else:
                connection = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=self.TIMEOUT, context=self._tls)
            connection.login(cfg.username, self.password)
            sending = True
            if connection.send_message(message):
                self._diagnostic("recipient_refused")
                return False
            return None
        except (ssl.SSLCertVerificationError, smtplib.SMTPNotSupportedError):
            self._diagnostic("tls_unavailable")
            return False
        except smtplib.SMTPResponseException as exc:
            self._diagnostic("rejected", exc.smtp_code)
            return 400 <= exc.smtp_code < 500
        except (OSError, smtplib.SMTPException):
            self._diagnostic("transport_unavailable")
            return not sending
        finally:
            if connection is not None:
                try:
                    connection.close()
                except OSError:
                    pass


def make_mailer(cfg, db):
    if cfg.mail.mode == "smtp":
        mailer = SmtpMailer(cfg.mail, quiet=cfg.quiet)
        mailer.enabled = mailer.enabled and cfg.valid_public_origin
        return mailer
    enabled = cfg.is_development and (cfg.mail.mode == "development" or not cfg.mail.mode and cfg.dev_mailbox)
    return DevMailbox(db, enabled=enabled, quiet=cfg.quiet)
