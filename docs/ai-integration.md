# Groq and external research

## Run Virelix

From the checkout, run `python run.py` and open the local URL printed by the
server. Standard document search, saved results, and the extractive overview
work without an AI key. The integration uses Python's standard library and
introduces no production dependencies.

To enable Groq, set `GROQ_API_KEY` in the server environment or the ignored
local `.env` file at the project root. The launcher reads that file before
building configuration, regardless of the current directory. Explicit
environment variables take precedence, including blank values. Restart after
changing deployment settings. The Owner can
then view or restrict the deployment's permitted capabilities in
**Settings → AI settings**. Provider names and model identifiers appear in
the Owner-only **Provider diagnostics** section. Test connection reads Groq's model catalog and
runs one short, synthetic generation through the configured chat model. Web,
research and voice report their own verification state after a successful
operation. A model listing alone leaves inference status unverified.

| Environment variable | Default and purpose |
| --- | --- |
| `GROQ_API_KEY` | Empty. Server-side provider credential. |
| `GROQ_ENABLED` | On when a key is present. Set to 0 to disable Groq on this deployment. |
| `GROQ_CHAT_MODEL` | `openai/gpt-oss-20b` for answers and overview. |
| `GROQ_RESEARCH_MODEL` | `openai/gpt-oss-120b` for research planning and synthesis. |
| `GROQ_WEB_MODEL` | `openai/gpt-oss-20b`. Browser search requires a supported GPT-OSS model. |
| `GROQ_TRANSCRIPTION_MODEL` | `whisper-large-v3-turbo`. Also accepts `whisper-large-v3`. |
| `GROQ_TIMEOUT_SECONDS` | 20 seconds per provider call, bounded from 2 to 45. |
| `GROQ_MAX_RETRIES` | 1 retry, bounded from 0 to 2. Retries on transient faults respect the remaining time and available provider retry hints. |
| `GROQ_MAX_OUTPUT_TOKENS` | 2,400 per completion, bounded from 256 to 4,096. This includes model reasoning when applicable. |
| `GROQ_USER_REQUESTS_PER_MINUTE` | 6 per account. |
| `GROQ_PLATFORM_REQUESTS_PER_MINUTE` | 24 total workload starts and 24 Groq operation starts per rolling minute. Retries are bounded separately. |
| `GROQ_MAX_CONCURRENT` | 4 simultaneous AI or catalog requests. |
| `GROQ_RESEARCH_PER_HOUR` | 4 research runs per account, with one active run at a time. |
| `GROQ_RESEARCH_TIMEOUT_SECONDS` | 55 seconds. No new operation starts beyond that deadline. |
| `GROQ_WEB_ENABLED`, `GROQ_VOICE_ENABLED`, `GROQ_PRIVATE_ENABLED` | On. Set any to 0 to prevent that capability from being enabled by Owner policy. |
| `VIRELIX_EXTERNAL_SEARCH_ENABLED` | On. Public GitHub and Wikimedia catalogs run independently of Groq. |
| `VIRELIX_PROVIDER_CONTACT` | Blank by default. Set the operator's public email or project URL for API identification. |

## Boundaries and data handling

- **All** keeps the original local retrieval, ranking, timing, analytics and
  private-index isolation. A search under All does not send its query to a
  provider. External tabs disclose the provider and wait for an explicit search
  action.
- **Overview and answers** run the existing ranker against the shared corpus or
  resolve explicitly selected documents. The evidence has fixed document,
  passage and character limits. Virelix validates citation IDs and text
  structure. This verifies reference integrity, while the reader still needs to
  review factual claims against the excerpts.
- **Private files** use the account's attachment service and require explicit
  per-request consent. Browser search and public catalogs receive the typed
  question only. Selected private excerpts are sent solely to the Groq
  composition call. Avoid including details you do not want shared in a
  question for an external source. Conversation turns live in the current view.
  Research job data is bounded and held in memory for up to ten minutes of
  eligibility after completion. Neither is included in saved searches or
  shared search analytics.
- **Research** plans up to two subquestions, uses local ranked retrieval and
  optional provider searches, deduplicates bounded evidence and synthesizes a
  report. Progress describes the running stage. A failed synthesis can return
  available evidence. Cancellation prevents subsequent operations and discards
  the in-flight result. An outbound operation already accepted by a provider
  may continue and incur usage. Standard answers are non-streaming and can be
  dismissed while waiting.
- **Public sources** include GitHub public repository metadata and descriptions, and Wikimedia
  Commons images with available license and creator credits. Code search is at
  repository level and synthesis labels example code. It does not index
  repository files or execute code. Scholarly documents in the shared index
  remain searchable under All. Web answer links come only from
  Groq tool metadata. If Groq does not supply usable source metadata, the tab
  reports that failure.
- **Voice** needs HTTPS or localhost and a browser with AudioWorklet and
  microphone permission. It captures up to 20 seconds, validates the WAV on
  the server, and returns editable text. Virelix does not persist the recording.
- **Usage data** in Owner settings contains process-lifetime aggregate counts,
  elapsed times and provider-reported tokens. AI policy flags persist under
  the existing data directory. Search telemetry rules and data export
  boundaries are unchanged.

Groq's published data controls distinguish inference from troubleshooting and
abuse-monitoring retention. Verify the organization settings before
communicating a zero-retention commitment. Browser search uses a provider tool
and its own availability rules. [Groq data policy](https://console.groq.com/docs/your-data)
and [browser search](https://console.groq.com/docs/tool-use/built-in-tools/browser-search).

## Verify locally

Run `python -m unittest discover -s tests/backend -t .` and
`python scripts/smoke_test.py`. From `tests/e2e`, install the documented
development dependencies and run `npx playwright test`. The AI tests mock
outbound responses. Public catalog verification and live inference are separate.

With an authorized key and quota, `python scripts/smoke_ai.py --live` sends a
synthetic structured answer request. Add `--web` for an additional public
browser-search request. The live smoke prints only check status and sanitized
errors.

## Connection troubleshooting

The deployment's explicit environment takes precedence over `.env`, including
an explicitly empty `GROQ_API_KEY`. Check the running service's configuration
state in **Settings → AI settings** and restart the process after any
configuration change. An earlier live check from the project network produced
HTTP 403 with Python's default urllib User-Agent. The same key and endpoint
returned HTTP 200 with Virelix's application User-Agent. The centralized
client retains that application identifier.

The Owner test lists models and sends a small text-generation request to
`https://api.groq.com/openai/v1`. Catalog access establishes authentication,
and the generated completion establishes inference. A deployment can have
different model permissions for chat, web, research and transcription.
[Groq model permissions](https://console.groq.com/docs/model-permissions)

Diagnostics report the upstream HTTP status and a sanitized category when
available. For 400 or 422, verify the model and request capabilities. For 401,
check the configured project credential. For 403, verify model permissions
and the deployment network. For 404, verify the configured model. For 413,
reduce the supplied content. For 429, wait for the indicated retry window or
review the project quota. DNS, TLS trust, timeouts and upstream outages have
separate messages. TLS verification stays enabled, and retries respect a
bounded deadline and the provider's Retry-After value.
[Groq errors](https://console.groq.com/docs/errors) · [Groq rate limits](https://console.groq.com/docs/rate-limits)
