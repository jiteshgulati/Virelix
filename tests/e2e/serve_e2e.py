"""Start an isolated Virelix server for browser tests.

Copies the sample corpus into a throwaway folder and uses a fresh data folder,
so destructive tests (uploads, removals, suspensions) never touch real data.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests.fixtures import copy_sample_corpus  # noqa: E402

work = Path(tempfile.mkdtemp(prefix="virelix-e2e-"))
copy_sample_corpus(work / "corpus")
google_fixture = os.environ.get("E2E_GOOGLE_FIXTURE") == "1"
os.environ.update({
    "VIRELIX_ENV": "development",
    "MAIL_MODE": "development",
    "GOOGLE_AUTH_ENABLED": "true" if google_fixture else "false",
    "GOOGLE_CLIENT_ID": "fixture.apps.googleusercontent.com",
    "VIRELIX_PUBLIC_URL": "",
    "GROQ_API_KEY": "",
    "VIRELIX_CORPUS_DIR": str(work / "corpus"),
    "VIRELIX_DATA_DIR": str(work / "data"),
    "VIRELIX_PORT": os.environ.get("E2E_PORT", "8799"),
    "OWNER_EMAIL": "owner@virelix.test",
    "VIRELIX_REGISTER_RATE_LIMIT": "100000",
    "VIRELIX_QUIET": "1",
    "VIRELIX_DEV_MAILBOX_KEY": os.environ.get("E2E_DEV_KEY", "e2e-developer-key"),
})

from run import main  # noqa: E402
from backend.services.google_identity import GoogleIdentity  # noqa: E402


def fixture_claims(self, credential):
    try:
        data = json.loads(credential)
    except json.JSONDecodeError:
        raise self._invalid() from None
    if data.get("source") != "isolated-browser-test":
        raise self._invalid()
    linking = data.get("scenario") == "link"
    return {"iss": "https://accounts.google.com", "aud": self.cfg.google_client_id, "iat": int(time.time()),
            "exp": int(time.time()) + 300, "sub": "synthetic-browser-link" if linking else "synthetic-browser-account",
            "nonce": data["nonce"], "email": "link-fixture@gmail.com" if linking else "browser-fixture@gmail.com", "email_verified": True,
            "name": "Browser fixture"}

try:
    if google_fixture:
        with patch.object(GoogleIdentity, "_claims", fixture_claims):
            main()
    else:
        main()
finally:
    shutil.rmtree(work, ignore_errors=True)
