import { html, mount, $, $$, on } from "../core/dom.js";
import { get, post, qs } from "../core/api.js";
import { icon } from "../core/icons.js";
import { openModal, toast } from "./feedback.js";
import { errorBlock } from "./states.js";

export async function capabilities() {
  const state = await get("/api/ai/capabilities");
  // A listed model can accept an explicit first attempt. The status only says
  // "connected" after the corresponding provider operation succeeds.
  return { ...state, ...state?.can_try };
}
export const capabilityDescription = (state) => ({
  not_configured: "The AI service is not configured for this workspace.",
  disabled: "This feature is turned off for this workspace.",
  unverified: "Ready to test.",
  connected: "Connected",
  configured: "Public catalog search is enabled.",
  credentials_rejected: "The AI service could not connect. Contact the Virelix Owner.",
  permission_denied: "The AI service denied access. Contact the Virelix Owner.",
  capacity_unavailable: "The AI service is busy. Try again shortly.",
  temporarily_unavailable: "The service is temporarily unavailable. Try again shortly.",
  rate_limited: "The request limit was reached. Try again later.",
  unsupported: "This capability is unavailable for this workspace.",
  request_rejected: "The AI service could not process this request.",
  provider_required: "No verifiable source links were returned. Try a more specific query.",
}[state] || "The service could not be reached. Try again shortly.");
export const privateNotice = "Relevant excerpts from your selected private files will be sent to the external AI service.";

function externalUrl(value) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : "";
  } catch { return ""; }
}

function thumbnailUrl(value) {
  const safe = externalUrl(value);
  if (!safe) return "";
  const url = new URL(safe);
  return ["https://upload.wikimedia.org", "https://thumb.wikimedia.org"].includes(url.origin) ? safe : "";
}

function sourceLink(source, text = source.title) {
  const name = text === source.title ? text : `${text}: ${source.title}`;
  if (source.doc_id && source.source === "corpus") {
    return html`<a href="/documents/${encodeURIComponent(source.doc_id)}" aria-label="${name}">${text}</a>`;
  }
  if (source.doc_id && source.source === "attachment") {
    return html`<a href="/attachments/${encodeURIComponent(source.doc_id)}" aria-label="${name}">${text}</a>`;
  }
  const url = externalUrl(source.url);
  return url ? html`<a class="vx-source-link" href="${url}" target="_blank" rel="noopener noreferrer" aria-label="${name}">${text} ${icon("arrowUpRight", "sm")}</a>` : source.title;
}

const label = (source) => ({ corpus: "Shared corpus", attachment: "Private attachment", web: "Web source" }[source] || source);
let renderId = 0;

function prose(text, citations = "") {
  const blocks = text.trim().split(/\n\s*\n/);
  return blocks.map((block, index) => {
    const tail = index === blocks.length - 1 ? citations : "";
    const lines = block.split("\n");
    if (lines.length > 1 && lines.every((line) => /^\s*[-*]\s+\S/.test(line))) {
      return html`<ul>${lines.map((line, i) => html`<li>${line.replace(/^\s*[-*]\s+/, "")}${i === lines.length - 1 ? tail : ""}</li>`)}</ul>`;
    }
    return html`<p>${block}${tail}</p>`;
  });
}

function codeMarkup(example) {
  const fence = /^\s*```([\w+#.-]{0,24})[ \t]*\r?\n([\s\S]*?)\r?\n```\s*$/.exec(example);
  const code = fence ? fence[2] : example;
  const language = fence?.[1];
  const parts = code.split(/("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\b\d+(?:\.\d+)?\b)/);
  return html`<div class="vx-ai-code">
    <div class="vx-ai-code-head"><strong>AI-generated example</strong>
      ${language ? html`<span class="meta mono">${language}</span>` : ""}
      <button type="button" class="vx-btn sm quiet" data-copy-code>${icon("copy", "sm")} Copy code</button></div>
    <pre tabindex="0" role="region" aria-label="Example code"><code>${parts.map((part, index) =>
      index % 2 ? html`<span class="vx-code-literal">${part}</span>` : part)}</code></pre>
  </div>`;
}

export function answerMarkup(answer, title = "AI-generated answer", { question = "", overview = false, research = false } = {}) {
  const prefix = `vx-cite-${++renderId}`;
  const sections = answer.sections;
  const outline = sections.map((section, index) => ({ heading: section.heading, index })).filter((entry) => entry.heading);
  const side = answer.sources.length || (research && outline.length > 2);
  return html`<article class="vx-ai-answer ${overview ? "is-overview" : "vx-panel vx-panel-pad"}" aria-labelledby="${prefix}-title">
    ${question ? html`<p class="vx-ai-question">${question}</p>` : ""}
    <header class="vx-ai-head">
      ${overview ? html`<h3 class="section-title" id="${prefix}-title" tabindex="-1">${title}</h3>`
        : html`<h2 class="section-title" id="${prefix}-title" tabindex="-1">${title}</h2>`}
      ${sections.length ? html`<button type="button" class="vx-btn sm quiet" data-copy-ai>${icon("copy", "sm")} ${research ? "Copy report" : "Copy answer"}</button>` : ""}
    </header>
    <div class="vx-ai-reading ${side ? "has-sources" : ""}">
      <div class="vx-ai-main">
        ${sections.length ? "" : html`<p class="meta">${answer.limitations?.length ? "Only the retrieved evidence is available for this request." : "The available evidence is insufficient to answer this question."}</p>`}
        ${sections.map((section, index) => html`<section class="vx-ai-section" data-ai-section>
          ${section.heading ? overview ? html`<h4>${section.heading}</h4>`
            : html`<h3 id="${prefix}-section-${index}" tabindex="-1">${section.heading}</h3>` : ""}
          <div data-ai-text="${section.text}">${prose(section.text, section.citations.map((id) =>
            html` <button type="button" class="vx-ai-cite" data-ai-cite="${prefix}-${id}" aria-label="Open source ${id}">${id}</button>`))}</div>
          ${section.code_example ? codeMarkup(section.code_example) : ""}
        </section>`)}
        ${answer.limitations?.length ? html`<section class="vx-ai-section" data-ai-limitations><h3>Limitations</h3><ul>${answer.limitations.map((item) => html`<li>${item}</li>`)}</ul></section>` : ""}
        ${sections.length ? html`<p class="meta vx-ai-accuracy">AI can make mistakes. Check important claims against the sources.</p>` : ""}
      </div>
      ${side ? html`<aside class="vx-ai-aside" aria-label="${research ? "Report navigation and sources" : "Supporting sources"}">
        ${research && outline.length > 2 ? html`<nav class="vx-ai-outline" aria-label="Report outline"><h3>In this report</h3>
          <ul>${outline.map((entry) => html`<li><a href="#${prefix}-section-${entry.index}">${entry.heading}</a></li>`)}</ul></nav>` : ""}
        ${answer.sources.length ? html`<div class="vx-ai-references">
          ${overview ? html`<h4>Sources</h4>` : html`<h3>Sources</h3>`}
          ${answer.sources.map((source) => html`<details id="${prefix}-${source.id}">
            <summary><span class="vx-ai-ref-id mono">${source.id}</span><span class="vx-ai-ref-title">${source.title}
              <span class="meta">${label(source.source)}</span></span></summary>
            <div class="vx-ai-excerpt">${source.excerpt ? html`<p>${source.excerpt}</p>` : ""}
              ${sourceLink(source, source.doc_id ? "Open document" : "Open source")}</div>
          </details>`)}</div>` : ""}
      </aside>` : ""}
    </div>
  </article>`;
}

export function bindAnswerActions(root) {
  const write = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      toast("Copied.");
    } catch { toast("Select and copy the text from the page.", { tone: "info" }); }
  };
  const offs = [
    on(root, "click", "[data-ai-cite]", (event, button) => {
      const detail = document.getElementById(button.dataset.aiCite);
      if (!detail || !root.contains(detail)) return;
      detail.open = true;
      $("summary", detail).focus();
    }),
    on(root, "click", "[data-copy-ai]", (event, button) => {
      const pieces = $$("[data-ai-section]", button.closest("article")).map((section) =>
        [$("h3, h4", section)?.textContent, $("[data-ai-text]", section)?.dataset.aiText, $("code", section)?.textContent].filter(Boolean).join("\n"));
      const limits = $$("[data-ai-limitations] li", button.closest("article"));
      if (limits.length) pieces.push(["Limitations", ...limits.map((item) => `- ${item.textContent}`)].join("\n"));
      write(pieces.join("\n\n"));
    }),
    on(root, "click", "[data-copy-code]", (event, button) => write($("code", button.closest(".vx-ai-code")).textContent)),
  ];
  return () => offs.forEach((off) => off());
}

function imageMarkup(source, preview = false) {
  const url = thumbnailUrl(source.thumbnail);
  return html`<div class="vx-media-thumb ${preview ? "preview" : ""}">
    <span class="meta">Thumbnail unavailable</span>
    ${url ? html`<img src="${url}" alt="${source.title}" loading="lazy" referrerpolicy="no-referrer">` : ""}
  </div>`;
}

function imageCredits(source) {
  const license = externalUrl(source.license_url);
  return html`<div class="meta vx-ai-meta">
    <span>${source.source}</span>${source.creator ? html`<span>${source.creator}</span>` : ""}
    ${source.license ? license ? html`<a href="${license}" target="_blank" rel="noopener noreferrer">${source.license}</a>`
      : html`<span>${source.license}</span>` : ""}
    ${source.width && source.height ? html`<span class="mono">${source.width} × ${source.height}</span>` : ""}</div>`;
}

function hideBrokenImage(event) {
  if (event.target instanceof HTMLImageElement) event.target.hidden = true;
}

const EXTERNAL = {
  web: ["Web search", "Search the web", "Searches external web sources and may return an AI-generated answer with links."],
  code: ["Code search", "Search repositories", "Find public repositories by name or topic."],
  images: ["Image search", "Find images", "Find images with available creator and license information."],
};

function externalResult(item) {
  const url = externalUrl(item.url);
  return html`<li>
    <div class="meta vx-ai-meta">
      ${[item.domain || (url && new URL(url).hostname) || item.source, item.language, item.license, item.date]
        .filter(Boolean).map((value) => html`<span>${value}</span>`)}
    </div>
    <h4>${sourceLink(item)}</h4>
    ${url ? html`<p class="vx-external-url meta">${url}</p>` : ""}
    ${item.excerpt ? html`<p class="vx-external-description">${item.excerpt}</p>` : ""}
  </li>`;
}

export function externalPanel(root, kind, question, { signal, enabled, canExplain, state }) {
  const [title, buttonLabel, description] = EXTERNAL[kind];
  const show = (content) => { if (!signal.aborted) mount(root, content); };
  show(html`<section class="vx-external ${kind === "images" ? "vx-image-results" : ""}">
    <header class="vx-external-head">
      <h2 class="section-title">${title}</h2>
      ${enabled ? html`<p class="meta">${description} Your query is sent to an external service when you search.</p>
        <button type="button" class="vx-btn primary" data-run-external>${buttonLabel}</button>`
        : html`<p class="meta">${capabilityDescription(state)}</p>`}
    </header>
    <div data-external-status role="status"></div><div data-external-results></div>
  </section>`);
  if (!enabled) return;
  let results = [];
  const button = $("[data-run-external]", root);
  const status = $("[data-external-status]", root);
  const output = $("[data-external-results]", root);
  button.addEventListener("click", async () => {
    button.disabled = true;
    status.textContent = "Searching…";
    output.setAttribute("aria-busy", "true");
    try {
      const data = await post(`/api/ai/external/${kind}`, { question }, { signal });
      if (signal.aborted) return;
      results = data.sources || [];
      status.textContent = results.length ? `${results.length} ${results.length === 1 ? "result" : "results"}`
        : kind === "images" ? "No matching images found. Try a more specific subject." : "No results found. Try a different query.";
      button.textContent = buttonLabel;
      mount(output, html`${data.answer ? html`<section class="vx-web-answer"><h3>AI-assisted web answer</h3>
        <div class="vx-ai-section">${prose(data.answer)}</div><p class="meta vx-ai-accuracy">AI can make mistakes. Check the cited web sources.</p></section>` : ""}
        ${results.length && kind === "images" ? html`<ul class="vx-image-grid">${results.map((item, index) => html`<li>
          <button class="vx-image-open" type="button" data-image-index="${index}" aria-label="Preview ${item.title}">
            ${imageMarkup(item)}<strong>${item.title}</strong></button>
          ${imageCredits(item)}
          ${externalUrl(item.url) ? html`<a href="${externalUrl(item.url)}" target="_blank" rel="noopener noreferrer"
            class="vx-source-link" aria-label="View source for ${item.title}">View source ${icon("arrowUpRight", "sm")}</a>` : ""}</li>`)}</ul>`
          : results.length ? html`<section aria-label="${kind === "web" ? "Web sources" : "Public repositories"}">
            <div class="vx-ai-head vx-external-results-head"><h3>${kind === "web" ? "Web sources" : "Public repositories"}</h3>
              ${kind === "code" && canExplain ? html`<a class="vx-btn quiet" href="/answers${qs({ q: question, catalog: "code" })}">Ask about these repositories ${icon("arrowRight", "sm")}</a>` : ""}</div>
            <ul class="vx-external-list">${results.map(externalResult)}</ul></section>` : ""}`);
    } catch (err) {
      if (signal.aborted) return;
      status.textContent = "";
      button.textContent = "Retry";
      mount(output, errorBlock(err, false));
    } finally {
      if (!signal.aborted) {
        button.disabled = false;
        output.removeAttribute("aria-busy");
      }
    }
  }, { signal });
  output.addEventListener("error", hideBrokenImage, { capture: true, signal });
  output.addEventListener("click", (event) => {
    const preview = event.target.closest("[data-image-index]");
    if (!preview) return;
    const source = results[Number(preview.dataset.imageIndex)];
    if (!source) return;
    const original = thumbnailUrl(source.original_url);
    openModal({ title: source.title, size: "modal-lg", animate: false, body: html`${imageMarkup(source, true)}${imageCredits(source)}
      <p class="mt-2">${sourceLink(source)}</p>
      ${original ? html`<a href="${original}" target="_blank" rel="noopener noreferrer" class="meta vx-source-link">Open original image ${icon("arrowUpRight", "sm")}</a>` : ""}`,
      onMount: (dialog) => dialog.addEventListener("error", hideBrokenImage, true) });
  }, { signal });
}

export function mountOverview(root, topic, mode, signal) {
  const tool = document.createElement("section");
  tool.className = "vx-panel vx-panel-pad vx-overview-ai";
  mount(tool, html`<form class="vx-ai-form">
    <h2 class="section-title">AI Overview</h2>
    <p class="meta">An external AI service processes your question and relevant excerpts from shared documents. Private files stay local.</p>
    <div class="vx-ai-actions"><button type="button" class="vx-btn primary" data-generate>Generate overview</button>
      <button type="button" class="vx-btn quiet" data-overview-reset hidden>Clear conversation</button></div>
    <div data-overview-status role="status"></div>
    <div data-overview-output></div>
    <div class="vx-ai-form" data-overview-followup hidden>
      <label class="vx-label" for="vx-overview-question">Ask a follow-up</label>
      <div class="vx-ai-lookup">
        <input class="vx-input" id="vx-overview-question" name="question" maxlength="500">
        <button type="submit" class="vx-btn">Send follow-up</button>
      </div>
    </div>
  </form>`);
  root.prepend(tool);
  const output = $("[data-overview-output]", tool);
  const status = $("[data-overview-status]", tool);
  const generate = $("[data-generate]", tool);
  const reset = $("[data-overview-reset]", tool);
  const followup = $("[data-overview-followup]", tool);
  const form = $("form", tool);
  const unbind = bindAnswerActions(tool);
  signal.addEventListener("abort", unbind, { once: true });
  let lastQuestion = topic;
  const request = async (question) => {
    if (generate.disabled) return;
    lastQuestion = question;
    generate.disabled = true;
    reset.disabled = true;
    status.textContent = "Reading shared-corpus evidence…";
    try {
      const answer = await post("/api/ai/overview", { question, topic: question === topic ? "" : topic, mode }, { signal });
      if (signal.aborted) return;
      mount(output, answerMarkup(answer, "AI-generated overview", { overview: true }));
      status.textContent = "Overview ready.";
      generate.textContent = "Regenerate";
      reset.hidden = false;
      followup.hidden = false;
      form.elements.question.value = "";
    } catch (err) {
      if (!signal.aborted) {
        status.textContent = `${err.message} The document extract remains available when passages match.`;
        generate.textContent = "Retry";
      }
    } finally {
      if (!signal.aborted) generate.disabled = reset.disabled = false;
    }
  };
  generate.addEventListener("click", () => request(lastQuestion), { signal });
  reset.addEventListener("click", () => {
    lastQuestion = topic;
    output.replaceChildren();
    followup.hidden = true;
    reset.hidden = true;
    status.textContent = "";
    form.elements.question.value = "";
    generate.textContent = "Generate overview";
    generate.focus();
  }, { signal });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const question = form.elements.question.value.trim();
    if (question) request(question);
  }, { signal });
}
