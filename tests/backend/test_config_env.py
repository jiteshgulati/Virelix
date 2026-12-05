import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend import config


class EnvironmentConfigTests(unittest.TestCase):
    def test_mail_and_google_configuration_preserve_process_precedence(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"MAIL_MODE": "smtp", "SMTP_PORT": "587"}, clear=True):
            root = Path(directory)
            (root / ".env").write_text(
                "MAIL_MODE=development\nSMTP_PORT=0\nSMTP_STARTTLS=true\n"
                "VIRELIX_PUBLIC_URL=http://localhost:8000/\nGOOGLE_AUTH_ENABLED=true\n"
                "GOOGLE_CLIENT_ID=fixture.apps.googleusercontent.com\nSMTP_PASSWORD='local fixture'\n",
                encoding="utf-8",
            )
            with patch.object(config, "ROOT", root):
                settings = config.from_env()
            self.assertEqual((settings.mail.mode, settings.mail.port), ("smtp", 587))
            self.assertTrue(settings.mail.starttls)
            self.assertTrue(settings.google_auth_enabled)
            self.assertTrue(settings.valid_public_origin)
            self.assertFalse(settings.dev_mailbox)
            self.assertNotIn("local fixture", repr(settings))

    def test_production_origin_requires_https_and_secure_cookies(self):
        cfg = config.Config(env="production", public_base_url="https://example.test", secure_cookies=True)
        self.assertTrue(cfg.valid_public_origin)
        for origin in ("http://example.test", "https://example.test/a", "https://example.test:invalid"):
            cfg.public_base_url = origin
            self.assertFalse(cfg.valid_public_origin)

    def test_project_dotenv_loads_before_ai_configuration(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            root = Path(directory)
            (root / ".env").write_text(
                'export GROQ_API_KEY="synthetic-dotenv-value" # local only\nGROQ_ENABLED=true\nGROQ_TIMEOUT_SECONDS=8 # comment\n',
                encoding="utf-8-sig",
            )
            with patch.object(config, "ROOT", root):
                settings = config.from_env()
            self.assertEqual(settings.ai.api_key, "synthetic-dotenv-value")
            self.assertTrue(settings.ai.enabled)
            self.assertEqual(settings.ai.timeout, 8)
            self.assertNotIn("synthetic-dotenv-value", repr(settings))

    def test_explicit_deployment_variables_take_precedence(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"GROQ_API_KEY": "", "GROQ_ENABLED": "0"}, clear=True):
            root = Path(directory)
            (root / ".env").write_text("GROQ_API_KEY=synthetic-local-value\nGROQ_ENABLED=true\n", encoding="utf-8")
            with patch.object(config, "ROOT", root):
                settings = config.from_env()
            self.assertFalse(settings.ai.api_key)
            self.assertFalse(settings.ai.enabled)
