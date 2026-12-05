import { html, mount, $, $$ } from "../core/dom.js";
import { get, patch, post } from "../core/api.js";
import { datetime, num } from "../core/format.js";
import { errorBlock } from "./states.js";
import { capabilityDescription } from "./intelligence.js";

const LABELS = {
  enabled: "Virelix AI", answers: "AI Answers and Overview", research: "Research Mode",
  web: "Web search", voice: "Voice transcription", private: "Private excerpts with consent", catalogs: "Code and image search",
  connection: "Catalog tests", connection_generation: "Generation tests", overview: "AI Overview", code: "Code search", images: "Image search",
  research_plan: "Research planning", research_web: "Research web retrieval", research_synthesis: "Research synthesis",
};
const ERRORS = {
  provider_credentials: "Credentials rejected", provider_model: "Model or request rejected", provider_credits: "Provider billing unavailable",
  provider_rate: "Provider rate limit reached", provider_timeout: "Connection timed out", provider_unavailable: "Provider unavailable",
  provider_response: "Invalid provider response",
  web_sources_missing: "No verified web source metadata",
  provider_permission: "Access denied", provider_request: "Request settings rejected",
  provider_network: "Provider unreachable", provider_capacity: "Provider at capacity",
  provider_dns: "Provider address could not be resolved", provider_tls: "TLS verification failed",
  provider_payload: "Request too large",
};

export async function aiIntegration(root, ctx) {
  mount(root, html`<p class="meta">Loading integration settings…</p>`);
  let data;
  try { data = await get("/api/owner/ai"); }
  catch (err) { if (ctx.isCurrent()) mount(root, errorBlock(err, false)); return; }
  if (!ctx.isCurrent()) return;
  mount(root, html`<div class="vx-stack-lg">
    <section class="vx-panel vx-panel-pad vx-ai-configuration">
      <h2 class="section-title">AI service</h2>
      <div data-ai-connection></div>
      <button type="button" class="vx-btn" data-ai-connection-test ${data.configured && data.deployment_enabled ? "" : "disabled"}>Test connection</button>
      <p class="meta" data-ai-connection-status role="status"></p>
      <details><summary>Provider diagnostics</summary><div data-ai-diagnostics></div></details>
    </section>
    <form class="vx-panel vx-panel-pad vx-ai-form" data-ai-policy>
      <h2 class="section-title">Permitted capabilities</h2>
      <p class="meta">Deployment-level limits also apply. Private excerpts still require the user's consent for each request.</p>
      <div class="vx-ai-scope">
        ${Object.entries(data.policy).map(([kind, enabled]) => html`<label class="vx-check"><input type="checkbox" name="${kind}" ${enabled ? "checked" : ""}>${LABELS[kind]}</label>`)}
      </div>
      <button class="vx-btn primary" type="submit">Save AI policy</button><p class="meta" role="status" data-ai-policy-status></p>
    </form>
    <section class="vx-panel vx-panel-pad vx-ai-configuration">
      <h2 class="section-title">Usage and limits</h2>
      <p class="meta">Process totals since the server started. Counters include request and timing metadata only.</p>
      <div data-ai-measurements></div>
    </section>
  </div>`);
  const connection = $("[data-ai-connection]", root);
  const test = $("[data-ai-connection-test]", root);
  const form = $("[data-ai-policy]", root);
  const testStatus = $("[data-ai-connection-status]", root);
  const policyStatus = $("[data-ai-policy-status]", root);

  function render() {
    mount(connection, html`<dl class="vx-ledger">
      <div><dt>Configuration</dt><dd>${data.configured ? "Configured" : "Needs configuration"} · ${data.deployment_enabled ? "Enabled" : "Disabled"}</dd></div>
      <div><dt>Last successful request</dt><dd>${data.last_success ? datetime(data.last_success) : "None recorded"}</dd></div>
      ${Object.keys(data.models).map((kind) => html`<div><dt>${LABELS[kind]}</dt><dd>${capabilityDescription(data.status?.[kind])}</dd></div>`)}
    </dl>`);
    mount($("[data-ai-diagnostics]", root), html`<dl class="vx-ledger mt-2">
      <div><dt>Provider</dt><dd>Groq</dd></div>
      <div><dt>Latest provider error</dt><dd>${ERRORS[data.last_error] || "None recorded"}${data.last_provider_status ? ` · HTTP ${data.last_provider_status}` : ""}</dd></div>
      ${Object.entries(data.models).map(([kind, model]) => html`<div><dt>${LABELS[kind]}</dt>
        <dd><span class="mono">${model || "No model configured"}</span></dd></div>`)}
    </dl>`);
    const limits = data.limits;
    mount($("[data-ai-measurements]", root), html`<p class="meta">${limits.user_per_minute} requests/user/min · ${limits.platform_per_minute} platform requests/min · ${limits.concurrency} concurrent ·
      ${limits.research_per_hour} research runs/user/hour · ${limits.research_seconds}s research deadline · ${num(limits.output_tokens)} output tokens/call</p>
      ${Object.keys(data.usage).length ? html`<div class="vx-table-wrap" tabindex="0" role="region" aria-label="AI usage">
        <table class="vx-table vx-ai-usage"><caption class="visually-hidden">AI and provider usage</caption>
        <thead><tr><th scope="col">Operation</th><th scope="col">Success</th><th scope="col">Failed</th><th scope="col">Cancelled</th>
          <th scope="col">Mean provider time</th><th scope="col">Input tokens</th><th scope="col">Output tokens</th></tr></thead>
        <tbody>${Object.entries(data.usage).map(([key, count]) => html`<tr><th scope="row">${LABELS[key] || key}</th>
          <td>${count.successful}</td><td>${count.failed}</td><td>${count.cancelled}</td>
          <td>${Math.round(count.elapsed_ms / (count.successful + count.failed + count.cancelled))} ms</td>
          <td>${count.prompt_tokens ?? "—"}</td><td>${count.completion_tokens ?? "—"}</td></tr>`)}</tbody></table></div>`
        : html`<p class="meta">No provider activity yet.</p>`}`);
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = Object.fromEntries($$("input", form).map((el) => [el.name, el.checked]));
    const button = $("button", form);
    button.disabled = true;
    try {
      const updated = await patch("/api/owner/ai", input);
      if (ctx.isCurrent()) { data = updated; render(); policyStatus.textContent = "AI policy saved."; }
    } catch (err) { if (ctx.isCurrent()) policyStatus.textContent = err.message; }
    finally { button.disabled = false; }
  });
  test.addEventListener("click", async () => {
    test.disabled = true;
    testStatus.textContent = "Testing the AI connection…";
    try {
      const result = await post("/api/owner/ai/test", {});
      const missing = Object.entries(result.models_available).filter(([, available]) => !available).map(([kind]) => LABELS[kind]);
      const summary = result.generation_verified ? "Connected. Text generation verified." : "Connected to the service. Text generation is unavailable.";
      testStatus.textContent = missing.length ? `${summary} Unavailable features: ${missing.join(", ")}.` : summary;
    } catch (err) { testStatus.textContent = err.message; }
    finally {
      if (ctx.isCurrent()) {
        try { data = await get("/api/owner/ai"); if (ctx.isCurrent()) render(); } catch { /* preserve the test result */ }
      }
      test.disabled = false;
    }
  });
  render();
}
