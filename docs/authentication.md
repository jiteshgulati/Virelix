# Authentication and transactional email

Virelix supports password accounts and optional Google Identity Services. Both methods create the same Virelix session. A Google account is associated with its stable subject identifier. The browser exchanges a Google ID token during the sign-in attempt. The server verifies it with Google's public certificates and does not keep the token or request access to other Google services.

## Local configuration

Use the project-root `.env`. The loader resolves it independently of the startup directory, and explicit environment variables have priority. `VIRELIX_PUBLIC_URL` is the canonical origin for Google callbacks and links in mail. No OAuth client secret is needed for the JavaScript popup callback. Virelix still issues random, hashed session and recovery tokens. This integration does not use `VIRELIX_SECRET_KEY` to sign them.

```sh
python -m pip install -r requirements.txt -r requirements-auth.txt
python run.py --host 127.0.0.1 --port 8000
```

Use `py` on Windows if that is your Python launcher. Open [localhost:8000](http://localhost:8000/login). With Google enabled, use the configured hostname exactly. `127.0.0.1` is a different origin from `localhost`.

| Variable | Purpose |
| --- | --- |
| `GOOGLE_AUTH_ENABLED`, `GOOGLE_CLIENT_ID` | Enable Google sign-in and identify the Google Web application client. |
| `VIRELIX_PUBLIC_URL` | Set to `http://localhost:8000` for local Google testing or the public HTTPS origin in production. |
| `MAIL_MODE` | `smtp` sends real mail, `development` enables the loopback-only test mailbox in development, and `off` disables mail. When unset, the existing development-only default applies. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_STARTTLS` | Use `smtp.gmail.com`, `587`, and `true` for Gmail. Implicit TLS is supported on port 465 when STARTTLS is off. |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Gmail username and app password. The adapter removes spaces from a Gmail app password. |
| `MAIL_FROM_NAME`, `MAIL_FROM_EMAIL` | Sender display name and envelope sender. Use the authenticated address or a Gmail-authorized sender. |

Gmail acceptance means that the SMTP server accepted responsibility for the message. Recipient delivery and spam-folder placement are determined by mail infrastructure. Gmail applies account-specific restrictions and sending limits. Use [Google's Gmail SMTP settings](https://support.google.com/mail/answer/7104828), [app password guidance](https://support.google.com/accounts/answer/185833), and [Gmail limits](https://support.google.com/mail/answer/22839).

## Google Cloud setup

Use the existing Virelix Web application client. Add `http://localhost`, `http://localhost:8000`, and the public origin `https://virelix.search-platform.workers.dev` as authorized JavaScript origins as applicable. The selected flow uses a popup credential callback and no redirect URI. Google Identity Services supplies the button and account picker. Its script, frame, connection and popup exceptions apply only to the Virelix authentication pages that need them. See [Google Identity Services setup](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid).

Verify the OAuth branding, support contact, audience, and Publishing status in the Google Cloud console. While the project is in Testing, use an authorized test account when required by Google. Configure the public homepage, [Privacy Policy](https://virelix.search-platform.workers.dev/privacy), and [Terms of Service](https://virelix.search-platform.workers.dev/terms). The owner should confirm authorized domain eligibility, domain verification and production consent-screen requirements in the console. Virelix makes no assumption that the application is published or verified.

The official **Continue with Google** button uses Google's medium, rectangular style with a centered logo. Google disables account personalization for medium and small buttons. Light uses `outline`, Dark and OLED use `outline_dark`, and System follows the effective appearance. Virelix requests a supported width up to 400 CSS pixels. The app-owned mount matches the provider document's canvas color scheme so Chrome does not paint a white fallback canvas. Google still renders the button and its focus treatment. [Google button UX](https://developers.google.com/identity/gsi/web/guides/personalized-button) · [JavaScript API reference](https://developers.google.com/identity/gsi/web/reference/js-reference) · [CSS Color Adjustment](https://www.w3.org/TR/css-color-adjust-1/#color-scheme-effect)

Appearance and resize changes share one render queue. A replacement stays inactive until its frame is ready, and Dark and OLED share the same button configuration. A theme change preserves the active picker, the browser-bound challenge and any retry message. Starting another attempt clears the earlier feedback.

Virelix retains FedCM for the button with the existing popup credential callback. The chooser is controlled by Chrome or Google and may show the requesting hostname, such as `localhost`, or eligible verified branding. The application cannot set the browser chooser’s colour scheme or replace its origin label with the Virelix wordmark. The production origin remains `https://virelix.search-platform.workers.dev`. [FedCM migration guide](https://developers.google.com/identity/gsi/web/guides/fedcm-migration)

In isolated native Windows Chrome profiles without a Google session, both the current configuration and a test-only non-FedCM configuration opened Google's popup and reopened it after cancellation. The non-FedCM popup identified the app as Virelix. Signed-in account selection and credential exchange were outside that comparison, so the working FedCM configuration remains in place. FedCM also supports sign-in in Chrome without third-party cookies. [Google button UX](https://developers.google.com/identity/gsi/web/guides/personalized-button)

## Account flows

- **Password registration.** Virelix creates a pending account and attempts verification email delivery. The registration response distinguishes SMTP acceptance, delivery unavailable, and the local mailbox. A pending password account can request a new link. Verification links work once and default to 24 hours. SMTP links carry tokens in URL fragments.
- **Google registration.** Choose Continue with Google on either authentication page. After Google verification, confirm the prefilled display name and accept the Terms of Service in the dialog. Virelix gets the name from the signed display-name claim or signed first- and last-name claims. It asks for a name only when those claims contain no usable name. The verified email is read-only. Virelix accepts verified Gmail and matching hosted Workspace domains as sufficient email proof. When further proof is needed, open the verification link in the browser that began registration. Virelix creates the user and Google association together and establishes the usual session. Google registration creates a member account. The designated Owner still uses the established password-based bootstrap.
- **Returning Google sign-in.** Virelix resolves the linked Google subject on both authentication pages, checks account status, and issues a fresh Virelix session. Name edits in Account Settings persist across Google sign-ins. Signing out ends the Virelix session.
- **Connect at sign-in.** When the verified Google email matches an active, verified password account, the authentication page asks for its current Virelix password. Virelix connects Google to the existing account and signs in after that proof succeeds. The account keeps its identity, display name, role, settings and workspace data. A short-lived, one-time ticket binds this step to the initiating browser. Google credentials are verified once and discarded. When Google is not authoritative for the email, the dialog uses the Google display name and withholds the existing Virelix account's name until sign-in.
- **Connect and disconnect from Settings.** Settings → Account remains available for managing sign-in methods. Connecting here also requires the current password and a matching verified account email. Disconnecting requires the current password. An account with Google as its only method can first set a password through email recovery.
- **Password recovery.** The public request has the same response for known and unknown addresses. SMTP work uses a bounded queue so the response does not wait for an address-specific provider result. Links default to 30 minutes. Completing a reset signs out every Virelix session for the account. SMTP mode can also send password-change and password-reset notices if Security notifications are enabled.
- **Admin invitations.** The Owner's email action reports SMTP acceptance or failure. An invitation is tied to its designated address and requires an authenticated account to accept it.

## Isolation and verification

Ordinary tests use a local mailbox, mocked SMTP, and synthetic Google claims or locally signed test credentials. They do not send email or authenticate with a personal Google account. The application smoke test forces the isolated local mailbox even if the developer's `.env` enables SMTP.

```sh
python -m unittest discover -s tests/backend -t .
python scripts/smoke_test.py
cd tests/e2e
npm ci
npx playwright install chromium
npx playwright test
```

For live testing, stop the current development server and run the following from the repository in native Windows PowerShell. Reuse the same temporary data directory for registration and returning sign-in.

```powershell
$env:VIRELIX_DATA_DIR = Join-Path $env:TEMP ('Virelix-google-' + [guid]::NewGuid())
$env:VIRELIX_GOOGLE_DIAGNOSTICS = '1'
py -3.11 run.py --host 127.0.0.1 --port 8000
```

1. Open `http://localhost:8000/register` in Chrome. Choose Continue with Google, then select an authorized Gmail account. Confirm the prefilled name and read-only email, accept the terms, and check that the workspace opens.
2. Change the name in Account Settings, sign out, then continue with Google on `/login` using the same account. Verify the workspace opens directly with the customized name.
3. To check linking, use a different authorized Google identity or a fresh temporary data directory. Register with email and password for that identity, verify the email, and sign out. Continue with Google on `/login` and confirm the Virelix password once. Sign out and repeat Google sign-in to confirm that it now opens the existing workspace directly.
4. For SMTP, examine acceptance in the application and check inbox receipt separately. On a rejected Google credential, record only the sanitized diagnostic line described below.

## Production routing and legal review

The Python HTTP server needs persistent writable data storage, trusted certificates, outbound HTTPS to Google's cert endpoint, and network access to the configured SMTP endpoint. Keep `VIRELIX_ENV=production`, `VIRELIX_SECURE_COOKIES=1` and `VIRELIX_PUBLIC_URL=https://virelix.search-platform.workers.dev`. Put credentials in the Python runtime's secret configuration. The developer mailbox is disabled in production.

Cloudflare currently returns the frontend at the public root. Read-only checks returned 404 on the API health route and direct login and legal URLs. The production Python origin and storage could not be verified. Configure same-origin forwarding to the conventional Python origin, preserve the public host for Origin validation, pass cookies and CSRF headers, and serve the SPA at direct frontend routes. Preserve Virelix’s route-scoped security headers. Keep account storage on a durable volume and use one server per data directory. There is no assumption that this filesystem and `smtplib` architecture runs inside a Worker. See the [release audit](release-readiness.md) and [Cloudflare routing](https://developers.cloudflare.com/workers/static-assets/routing/).

A repeat read-only check confirmed `200` at the public root and `404` at `/api/health` and `/login` on 2026-12-02. Production authentication remains unverified.

Before publication, the operator should confirm the legal entity and contact, retention and backup schedules, the process for account deletion and data requests, and applicable legal requirements. The current pages describe the application's implemented behavior and provide an operator contact. They do not imply an automated account deletion mechanism.

## Implementation and live verification

- `backend/config.py`, `backend/app.py`, `backend/server.py`, and `backend/security.py` configure the transports, wire the browser and account endpoints, scope security headers, and keep sensitive link queries out of request logs.
- `backend/services/google_identity.py`, `auth.py`, `mailer.py`, `governance.py`, and `common.py` implement identity verification, single-use sign-in challenges, deliberate linking, password recovery, transactional mail, and account status.
- `frontend/assets/js/components/google-signin.js`, `auth-layout.js`, the authentication views and router, Account settings, and Admin management expose the flows using the existing interface. Privacy and Terms are public routes. Living Silk and the wordmark use the established assets and renderer.
- `requirements-auth.txt`, the CI workflow, the startup smoke script, and the backend and browser tests support optional installation and credential-free regression coverage. The release manifest includes the new source, tests, and guide.

On 2026-12-01, a localhost registration made one SMTP delivery attempt to the authorized sender inbox. Virelix returned HTTP 201 and Gmail accepted the message. Inbox receipt was unverified. Mocked tests verified resend, email verification, password recovery, password reset, and security notices without making additional live requests.

Google's public certificate endpoint and Identity Services script returned HTTP 200. Google returned HTTP 403 for the official button and reported that the configured Web client does not allow the exact `http://localhost:8000` origin. The application showed the error state and kept password sign-in available. Check the authorized origins on that existing client, then choose an authorized account on localhost to verify a genuine Google credential and Virelix session. No Google Cloud configuration was changed during the audit.

The branding panel matched the previous build pixel for pixel in eight controlled desktop comparisons covering Login and Sign-up in Light, Dark, OLED and System appearances. Mobile verification covered a 320 px registration layout.

Verification on WSL passed 259 backend tests and the startup smoke test. The 17 targeted Google, SMTP, and environment tests also passed on Python 3.11. The full Chromium run passed 92 tests, including the existing accessibility checks. A final 15-case authentication and governance rerun passed and included the additional browser test that establishes a real Virelix session using a simulated Google credential. The local environment and existing runtime data matched their pre-test checksums.

## Native Windows session failure and fix

Two failures were reproduced against the localhost app on 2026-12-01.

- A delayed anonymous `GET /api/health` response could replace the CSRF cookie after the browser had read it for the registration header. With both values present and different, `POST /api/auth/register` returned `403 csrf_failed`.
- After Google Identity Services wrote its `g_state` cookie, Chrome sent both Virelix cookies and the Google cookie. When the Google cookie appeared first, Python's whole-header cookie parser discarded the later session and CSRF cookies. A successful `POST /api/auth/login` returned 200, then `GET /api/auth/session` reported an anonymous session and the Google challenge returned `403 csrf_failed`. Google can recreate its state cookie after browser storage is cleared.

Anonymous CSRF issuance now occurs through `GET /api/auth/session`. Health and error responses cannot overwrite it. The browser shares one bootstrap request per document and serializes cookie-less requests between tabs when Web Locks are supported. If a mutation is rejected for stale CSRF, Virelix refreshes session state and asks for another submission. The original POST is never replayed. The server parses cookies independently, so unrelated cookie values cannot hide the application cookies. The existing double-submit check, Origin validation and cookie attributes still apply.

An isolated native Windows server and Chrome used the existing localhost origin. The old overlapping-request reproduction reached validation with HTTP 400 after the fix, and a valid registration created the account. Email verification, password sign-in, sign-out, password recovery, password reset, and a subsequent registration after session expiry succeeded. Gmail accepted one verification message and one password-recovery message to the authorized recipient. The test consumed the links captured from the outgoing messages in memory. Inbox receipt was not verified.

The active Windows process owned this repository's data-directory lock and was started after the previous authentication integration. The configured client ID matched the one served by the app, and the real Google button returned HTTP 200 for `http://localhost:8000`, superseding the earlier 403 observation. Google registration and return sign-in passed with controlled provider responses. A genuine Google account selection and credential exchange still need an interactive test. The existing Windows server on `127.0.0.1:8000` requires a restart to load this session fix.

The final native Python 3.11 backend suite passed 261 tests with one expected Windows skip, and the native startup smoke test passed. All 14 targeted Chromium cases passed, including an overlapping bootstrap, a rejected POST that was not replayed, and sign-in with Google-style cookie data already present. The broader Chromium run recorded 95 passes and one timeout in the Admin and Owner navigation test. That test passed in 41.9 seconds when rerun against the final code with the same timeout. The Secure and HttpOnly flags were verified with HTTPS-mode configuration. The form, theme, artwork, and CSS source files matched the previous build byte for byte.

## Diagnosing a genuine Google credential rejection

The browser's `401 google_invalid` response is deliberately generic. For local troubleshooting, start a native Windows development server with sanitized validation-stage output:

```powershell
$env:VIRELIX_GOOGLE_DIAGNOSTICS = '1'
py -3.11 run.py --host 127.0.0.1 --port 8000
```

Open `http://localhost:8000/login`. Click **Continue with Google** and select an authorized Google account. If the exchange fails, share only the single `[virelix] Google auth http=… stage=…` line. Do not export browser network payloads. Diagnostics apply only in development. They emit fixed status and stage names, with no credentials, nonces, account identifiers, or provider exception details. Remove the PowerShell environment override with `Remove-Item Env:VIRELIX_GOOGLE_DIAGNOSTICS` when finished.

| Stage | Meaning |
| --- | --- |
| `token_signature`, `token_signing_key`, `token_verifier` | Google credential verification failed before the app checked the challenge. |
| `certificate_transport` | The server could not retrieve Google's public certificates. |
| `token_issued_in_future`, `token_expired` | Token timestamp validation failed. Compare the native system clock against a trusted source. |
| `token_issuer`, `token_audience`, `token_authorized_party`, `token_subject`, `token_email` | A required verified identity claim was invalid. |
| `token_nonce_missing`, `token_nonce_format` | Google verification returned a credential without the expected signed nonce format. |
| `challenge_missing_or_used`, `challenge_expired`, `challenge_browser`, `challenge_intent` | The signed nonce did not resolve to a live challenge for this browser and action. |
| `onboarding_terms`, `onboarding_link` | Credential and challenge verification succeeded. Complete the confirmation on the authentication page. |
| `onboarding_ticket` | The confirmation has expired, was already completed, or was started by a different browser. Start again with the Google button. |
| `google_account_conflict` | Credential and challenge verification succeeded, but this account is ineligible for the requested Google action. Use the account's existing sign-in method. |
| `session_established` | The backend created a Virelix session. The browser should open the workspace, and `GET /api/auth/session` should report an authenticated account. |

Sign-in, registration, and linking each use a separate document and initialize Google Identity Services once. **Try Google again** reloads the authentication page to obtain a fresh challenge. A duplicate callback can issue at most one exchange per document attempt. The server still checks the signature, issuer, audience, authorized party, required identity claims, exact nonce, browser binding, intent and one-time consumption. Challenge lifetime uses a monotonic clock. A five-second allowance applies only to token issuance time. Expired tokens are still rejected at the original expiration time.

An isolated native Windows reproduction of the previous code reached `POST /api/auth/google` with verified fixture claims and returned `404 google_account_missing` when the identity had never been registered and the request started on the sign-in page. The newer browser flow offers the first-time confirmation from either page. This result does not establish why a previously linked genuine credential was rejected. That diagnosis requires the result of an interactive Google account selection.
