import re
import smtplib
import ssl
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

from backend.config import MailConfig
from backend.services.mailer import SmtpMailer
from tests.backend.helpers import PASSWORD, ServerTestCase


def config():
    return MailConfig(mode="smtp", username="sender@example.test", password="test app password",
                      from_email="sender@example.test", from_name="Virelix")


class SmtpTransportTest(TestCase):
    def test_tls_before_authentication_and_message_has_safe_alternatives(self):
        mailer = SmtpMailer(config(), quiet=True)
        connection = Mock()
        connection.send_message.return_value = {}
        with patch("smtplib.SMTP", return_value=connection) as smtp:
            status = mailer.send("member@example.test", "Verify your Virelix account",
                                "Hello <img> & friend.\n\nExpires in 24 hours.",
                                "https://example.test/verify-email#token=synthetic", "verify")
        self.assertEqual(status, {"status": "accepted"})
        smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=mailer.TIMEOUT)
        self.assertEqual([call[0] for call in connection.mock_calls], ["starttls", "login", "send_message", "close"])
        self.assertEqual(connection.starttls.call_args.kwargs["context"].verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(connection.starttls.call_args.kwargs["context"].check_hostname)
        connection.login.assert_called_once_with("sender@example.test", "testapppassword")
        message = connection.send_message.call_args.args[0]
        self.assertEqual(message["From"].addresses[0].display_name, "Virelix")
        self.assertIn("Expires in 24 hours", message.get_body(preferencelist=("plain",)).get_content())
        self.assertIn("&lt;img&gt; &amp; friend", message.get_body(preferencelist=("html",)).get_content())
        self.assertIn("synthetic", message.get_body(preferencelist=("html",)).get_content())

    def test_plaintext_fails_closed_and_header_injection_never_connects(self):
        cfg = config()
        cfg.starttls = False
        self.assertFalse(SmtpMailer(cfg).enabled)
        mailer = SmtpMailer(config(), quiet=True)
        with patch("smtplib.SMTP") as smtp:
            status = mailer.send("member@example.test\nBcc: hidden@example.test", "Test", "Body")
        self.assertEqual(status, {"status": "unavailable"})
        smtp.assert_not_called()

    def test_auth_failure_is_sanitized_and_connection_closed(self):
        mailer = SmtpMailer(config(), quiet=False)
        connection = Mock()
        connection.login.side_effect = smtplib.SMTPAuthenticationError(535, b"private diagnostic")
        with patch("smtplib.SMTP", return_value=connection), patch("builtins.print") as log:
            result = mailer.send("member@example.test", "Test", "Body")
        self.assertEqual(result, {"status": "unavailable"})
        self.assertIn("535", str(log.call_args))
        self.assertNotIn("private diagnostic", str(log.call_args))
        connection.send_message.assert_not_called()
        connection.close.assert_called_once()

    def test_pre_delivery_timeout_retries_but_ambiguous_send_timeout_does_not(self):
        mailer = SmtpMailer(config(), quiet=True)
        with patch("smtplib.SMTP", side_effect=TimeoutError), patch("time.sleep") as delayed:
            result = mailer.send("member@example.test", "Test", "Body")
        self.assertEqual(result["status"], "unavailable")
        delayed.assert_called_once()
        connection = Mock()
        connection.send_message.side_effect = TimeoutError
        with patch("smtplib.SMTP", return_value=connection) as smtp:
            result = mailer.send("member@example.test", "Test", "Body")
        self.assertEqual(result["status"], "unavailable")
        smtp.assert_called_once()


class SmtpAuthFlowTests(ServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.mail = SmtpMailer(config(), quiet=True)
        cls.app.mailer = cls.app.auth.mailer = cls.app.gov.mailer = cls.mail

    @classmethod
    def tearDownClass(cls):
        cls.mail._executor.shutdown()
        super().tearDownClass()

    def test_registration_failure_resend_verification_and_reset(self):
        email = "mail-flow@example.test"
        client = self.client()
        connection = Mock()
        connection.login.side_effect = smtplib.SMTPAuthenticationError(535, b"private diagnostic")
        with patch("smtplib.SMTP", return_value=connection):
            status, result, _ = self.register(client, email)
        self.assertEqual(status, 201)
        self.assertEqual(result["verification"]["status"], "unavailable")
        self.assertFalse(self.app.auth.find_by_email(email)["email_verified"])
        self.assertEqual(client.get("/api/dev/mailbox")[0], 404)
        self.assertFalse(client.get("/api/auth/session")[1]["dev_mailbox"])
        queued = Event()
        messages = []

        def accept(message):
            messages.append(message)
            queued.set()
            return {}

        connection.login.side_effect = None
        connection.send_message.side_effect = accept
        with patch("smtplib.SMTP", return_value=connection):
            status, pending, _ = client.post("/api/auth/resend-verification", {"email": email})
            self.assertEqual(status, 200)
            self.assertEqual(pending["verification"]["status"], "ready")
            self.assertTrue(queued.wait(3))
            self.assertEqual(client.post("/api/auth/resend-verification", {"email": email})[0], 429)
            self.assertEqual(len(messages), 1)
            token = self.extract(messages[0])
            self.assertNotIn(token, str(result))
            self.assertEqual(client.post("/api/auth/verify-email", {"token": token})[0], 200)
            self.assertEqual(client.post("/api/auth/verify-email", {"token": token})[0], 400)
            queued.clear()
            known = client.post("/api/auth/forgot-password", {"email": email})[:2]
            unknown = client.post("/api/auth/forgot-password", {"email": "unknown@example.test"})[:2]
            self.assertEqual(known, unknown)
            self.assertTrue(queued.wait(3))
            self.assertEqual(len(messages), 2)
            token = self.extract(messages[-1])
            queued.clear()
            self.assertEqual(client.post("/api/auth/reset-password", {
                "token": token, "password": "Even-longer-75", "confirm_password": "Even-longer-75"})[0], 200)
            self.assertTrue(queued.wait(3))
            self.assertEqual(str(messages[-1]["Subject"]), "Your Virelix password was reset")
            self.assertEqual(client.post("/api/auth/login", {"email": email, "password": PASSWORD})[0], 401)
            self.assertEqual(client.post("/api/auth/login", {"email": email, "password": "Even-longer-75"})[0], 200)
        self.assertEqual(self.app.db.outbox.read(), [])

    def test_smtp_acceptance_is_reported_without_claiming_inbox_delivery(self):
        connection = Mock()
        connection.send_message.return_value = {}
        with patch("smtplib.SMTP", return_value=connection):
            status, result, _ = self.register(self.client(), "mail-accepted@example.test")
        self.assertEqual(status, 201)
        self.assertEqual(result["verification"]["status"], "accepted")
        self.assertFalse(result["verification"]["delivered"])

    @staticmethod
    def extract(message):
        body = message.get_body(preferencelist=("plain",)).get_content()
        return re.search(r"#token=([A-Za-z0-9_-]+)", body)[1]
