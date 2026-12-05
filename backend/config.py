"""Runtime configuration.

Values come from environment variables, optionally pre-loaded from a local
``.env`` file (never committed). Nothing secret is hard-coded here.
"""

from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path) -> None:
    """Minimal ``KEY=value`` loader. Existing environment variables win."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", key):
            continue
        value = value.strip()
        if value.startswith(('"', "'")):
            end = value.find(value[0], 1)
            if end < 0:
                continue
            value = value[1:end]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
        os.environ.setdefault(key, value)


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    if not value:
        return default
    p = Path(value)
    return p if p.is_absolute() else (ROOT / p)


def _bounded(name: str, default: int, low: int, high: int) -> int:
    try:
        return min(high, max(low, int(os.environ.get(name, str(default)))))
    except ValueError:
        return default


@dataclass
class AIConfig:
    api_key: str = field(default="", repr=False)
    enabled: bool = True
    chat_model: str = "openai/gpt-oss-20b"
    research_model: str = "openai/gpt-oss-120b"
    web_model: str = "openai/gpt-oss-20b"
    transcription_model: str = "whisper-large-v3-turbo"
    timeout: int = 20
    retries: int = 1
    output_tokens: int = 2400
    user_per_minute: int = 6
    platform_per_minute: int = 24
    concurrency: int = 4
    research_per_hour: int = 4
    research_seconds: int = 55
    browser_enabled: bool = True
    voice_enabled: bool = True
    private_enabled: bool = True
    catalogs_enabled: bool = True
    contact: str = ""

    @classmethod
    def from_env(cls):
        return cls(
            api_key=os.environ.get("GROQ_API_KEY", "").strip(),
            enabled=_bool("GROQ_ENABLED", True),
            chat_model=os.environ.get("GROQ_CHAT_MODEL", cls.chat_model).strip(),
            research_model=os.environ.get("GROQ_RESEARCH_MODEL", cls.research_model).strip(),
            web_model=os.environ.get("GROQ_WEB_MODEL", cls.web_model).strip(),
            transcription_model=os.environ.get("GROQ_TRANSCRIPTION_MODEL", cls.transcription_model).strip(),
            timeout=_bounded("GROQ_TIMEOUT_SECONDS", 20, 2, 45),
            retries=_bounded("GROQ_MAX_RETRIES", 1, 0, 2),
            output_tokens=_bounded("GROQ_MAX_OUTPUT_TOKENS", 2400, 256, 4096),
            user_per_minute=_bounded("GROQ_USER_REQUESTS_PER_MINUTE", 6, 1, 60),
            platform_per_minute=_bounded("GROQ_PLATFORM_REQUESTS_PER_MINUTE", 24, 1, 180),
            concurrency=_bounded("GROQ_MAX_CONCURRENT", 4, 1, 12),
            research_per_hour=_bounded("GROQ_RESEARCH_PER_HOUR", 4, 1, 30),
            research_seconds=_bounded("GROQ_RESEARCH_TIMEOUT_SECONDS", 55, 10, 90),
            browser_enabled=_bool("GROQ_WEB_ENABLED", True),
            voice_enabled=_bool("GROQ_VOICE_ENABLED", True),
            private_enabled=_bool("GROQ_PRIVATE_ENABLED", True),
            catalogs_enabled=_bool("VIRELIX_EXTERNAL_SEARCH_ENABLED", True),
            contact="".join(c for c in os.environ.get("VIRELIX_PROVIDER_CONTACT", "").strip()
                            if 32 <= ord(c) < 127)[:200],
        )

@dataclass
class MailConfig:
    mode: str = ""
    host: str = "smtp.gmail.com"
    port: int = 587
    starttls: bool = True
    username: str = ""
    password: str = field(default="", repr=False)
    from_name: str = "Virelix"
    from_email: str = ""

    @classmethod
    def from_env(cls):
        try:
            port = int(os.environ.get("SMTP_PORT", "587"))
        except ValueError:
            port = 0
        username = os.environ.get("SMTP_USERNAME", "").strip()
        return cls(
            mode=os.environ.get("MAIL_MODE", "").strip().lower(),
            host=os.environ.get("SMTP_HOST", "smtp.gmail.com").strip(),
            port=port if 1 <= port <= 65535 else 0,
            starttls=_bool("SMTP_STARTTLS", True),
            username=username,
            password=os.environ.get("SMTP_PASSWORD", "").strip(),
            from_name=os.environ.get("MAIL_FROM_NAME", "Virelix").strip(),
            from_email=os.environ.get("MAIL_FROM_EMAIL", username).strip(),
        )


@dataclass
class Config:
    host: str = "127.0.0.1"
    port: int = 8000
    env: str = "development"
    owner_email: str = ""
    secret_key: str = ""
    corpus_dir: Path = ROOT / "corpus"
    data_dir: Path = ROOT / "data"
    frontend_dir: Path = ROOT / "frontend"
    secure_cookies: bool = False
    dev_mailbox: bool = True
    dev_mailbox_key: str = ""                    # required to read the development mailbox; generated if unset
    public_base_url: str = ""
    max_upload_bytes: int = 1024 * 1024          # shared corpus TXT upload
    max_attachment_bytes: int = 512 * 1024       # private attachment
    max_attachments: int = 10
    attachment_ttl_hours: int = 24
    session_hours: int = 12
    remember_days: int = 30
    verify_token_hours: int = 24
    reset_token_minutes: int = 30
    invite_hours: int = 72
    register_rate_limit: int = 20               # sign-ups per client address per hour
    analytics_retention_days: int = 90           # search telemetry older than this is deleted
    quiet: bool = False
    extra: dict = field(default_factory=dict)
    ai: AIConfig = field(default_factory=AIConfig)
    mail: MailConfig = field(default_factory=MailConfig)
    google_client_id: str = ""
    google_auth_enabled: bool = False
    google_diagnostics: bool = False

    @property
    def is_development(self) -> bool:
        return self.env == "development"

    @property
    def base_url(self) -> str:
        if self.public_base_url:
            return self.public_base_url.rstrip("/")
        host = "localhost" if self.host in {"127.0.0.1", "0.0.0.0", "::"} else self.host
        return f"http://{host}:{self.port}"

    @property
    def valid_public_origin(self) -> bool:
        try:
            url = urlsplit(self.base_url)
            url.port  # noqa: B018 -- evaluated only to reject a non-numeric or out-of-range port
        except ValueError:
            return False
        return (bool(url.hostname) and url.scheme in {"http", "https"} and not
                (url.username is not None or url.path or url.query or url.fragment) and
                (self.is_development or url.scheme == "https" and self.secure_cookies))


def from_env(**overrides) -> Config:
    load_dotenv(ROOT / ".env")
    env = os.environ.get("VIRELIX_ENV", "development").strip().lower()
    secret = os.environ.get("VIRELIX_SECRET_KEY", "")
    if not secret:
        # Ephemeral secret: fine for local development, documented in README.
        secret = secrets.token_hex(32)
    cfg = Config(
        host=os.environ.get("VIRELIX_HOST", "127.0.0.1"),
        port=int(os.environ.get("VIRELIX_PORT", "8000")),
        env=env,
        owner_email=os.environ.get("OWNER_EMAIL", "").strip().lower(),
        secret_key=secret,
        corpus_dir=_path("VIRELIX_CORPUS_DIR", ROOT / "corpus"),
        data_dir=_path("VIRELIX_DATA_DIR", ROOT / "data"),
        secure_cookies=_bool("VIRELIX_SECURE_COOKIES", False),
        dev_mailbox=_bool("VIRELIX_DEV_MAILBOX", env == "development"),
        dev_mailbox_key=os.environ.get("VIRELIX_DEV_MAILBOX_KEY", "").strip(),
        public_base_url=os.environ.get("VIRELIX_PUBLIC_URL", ""),
        quiet=_bool("VIRELIX_QUIET", False),
        ai=AIConfig.from_env(),
        mail=MailConfig.from_env(),
        google_auth_enabled=_bool("GOOGLE_AUTH_ENABLED", False),
        google_diagnostics=_bool("VIRELIX_GOOGLE_DIAGNOSTICS", False),
        google_client_id=os.environ.get("GOOGLE_CLIENT_ID", "").strip(),
        register_rate_limit=int(os.environ.get("VIRELIX_REGISTER_RATE_LIMIT", "20")),
        analytics_retention_days=min(3650, max(1, int(os.environ.get("VIRELIX_ANALYTICS_RETENTION_DAYS", "90")))),
    )
    for key, value in overrides.items():
        setattr(cfg, key, value)
    if cfg.env != "development" and "dev_mailbox" not in overrides:
        # The development mailbox exposes token links; never in other environments.
        cfg.dev_mailbox = False
    if cfg.mail.mode:
        cfg.dev_mailbox = cfg.is_development and cfg.mail.mode == "development"
    return cfg
