import { html, mount, $, $$ } from "../core/dom.js";
import { get, post, del, qs } from "../core/api.js";
import { icon } from "../core/icons.js";
import { unavailable, pageHead, errorBlock } from "./states.js";
import { capabilities, capabilityDescription, privateNotice, answerMarkup, bindAnswerActions } from "./intelligence.js";

const PHASE = {
  planning: "Understanding your question…",
  retrieving: "Retrieving relevant sources…",
  synthesizing: "Preparing findings…",
};

export async function aiWorkspace(root, ctx, research = false) {
  root.classList.add("wide", "vx-ai-page");
  const title = research ? "Research Mode" : "AI Answers";
  mount(root, html`${pageHead({ title })}<div data-ai-workspace aria-live="polite"><p class="meta">Checking availability…</p></div>`);
  const slot = $("[data-ai-workspace]", root);
  let flags;
  try {
    flags = await capabilities();
  } catch (err) {
    if (ctx.isCurrent()) mount(slot, errorBlock(err, false));
    return;
  }
  if (!ctx.isCurrent()) return;
  if (!flags[research ? "research" : "answers"]) {
    mount(slot, unavailable({ iconName: research ? "compass" : "sparkle", stamp: "", title: title + " is unavailable",
      body: capabilityDescription(flags.status?.[research ? "research" : "answers"]),
      actions: html`<a class="vx-btn" href="/search${qs({ tab: "overview", q: ctx.query.get("q") })}">Search documents</a>` }));
    return;
  }

  const pageSignal = new AbortController();
  let active = null;
  let lastBody = null;
  let topic = "";
  let completedJob = null;
  const selected = new Map();
  const pick = ctx.query.get("document");
  const kind = ctx.query.get("source") === "attachment" ? "attachment" : "corpus";
  const code = flags.catalogs && ctx.query.get("catalog") === "code";
  const initial = ctx.query.get("q")?.slice(0, 500) || "";
  mount(slot, html`<div class="vx-ai-turns" data-ai-turns></div>
    <div class="vx-ai-actions vx-ai-conversation-actions" data-ai-conversation-actions hidden>
      <button type="button" class="vx-btn sm" data-ai-retry hidden>Regenerate</button>
      <button type="button" class="vx-btn sm quiet" data-ai-reset>New conversation</button>
    </div>
    <form class="vx-panel vx-panel-pad vx-ai-form" data-ai-form>
    <label class="vx-label" for="ai-question" data-ai-label>${research ? "Research question" : "Your question"}</label>
    <textarea class="vx-input" id="ai-question" name="question" maxlength="500" rows="3" required aria-describedby="ai-disclosure">${initial}</textarea>
    <fieldset class="vx-ai-scope">
      <legend class="vx-label">Sources</legend>
      <div class="vx-ai-source-options">
        <label class="vx-check"><input type="checkbox" name="shared" ${pick || code ? "" : "checked"}> Shared documents</label>
        ${flags.web ? html`<label class="vx-check"><input type="checkbox" name="web"> Web sources</label>` : ""}
        ${flags.catalogs ? html`<label class="vx-check"><input type="checkbox" name="code" ${code ? "checked" : ""}> Public repositories</label>` : ""}
      </div>
      <details class="vx-ai-pick" ${pick ? "open" : ""}><summary>Choose specific documents</summary>
        <div class="vx-ai-lookup"><label class="visually-hidden" for="ai-doc-lookup">Find shared documents</label>
          <input id="ai-doc-lookup" class="vx-input" maxlength="150" placeholder="Find shared documents">
          <button type="button" class="vx-btn" data-ai-lookup>Find</button></div>
        <div data-ai-matches aria-live="polite"></div>
        ${flags.private ? html`<button type="button" class="vx-btn sm" data-ai-private>Choose private files</button><div data-ai-private-list></div>` : ""}
        <div data-ai-selected class="vx-stack" aria-live="polite"></div>
      </details>
    </fieldset>
    <p class="meta" id="ai-disclosure">An external AI service processes your question and relevant evidence. If you select Web or public repositories, those services receive your question.</p>
    <label class="vx-check vx-ai-consent" data-ai-consent hidden><input name="privateConsent" type="checkbox"> ${privateNotice}</label>
    <div class="vx-ai-actions">
      <button type="submit" class="vx-btn primary" data-ai-submit>${research ? "Start research" : "Generate answer"}</button>
      <button type="button" class="vx-btn" data-ai-stop hidden>${research ? "Cancel research" : "Stop waiting"}</button>
    </div></form>
    <p class="meta vx-ai-request-status" data-ai-status role="status"></p>
    <details class="vx-ai-history" data-ai-history hidden>
      <summary>${research ? "Earlier reports" : "Earlier answers"}</summary>
      <div class="vx-ai-turns" data-ai-previous></div>
    </details>`);
  slot.removeAttribute("aria-live");
  const form = $("[data-ai-form]", root);
  const question = form.elements.question;
  const status = $("[data-ai-status]", root);
  const output = $("[data-ai-turns]", root);
  const history = $("[data-ai-history]", root);
  const earlier = $("[data-ai-previous]", root);
  const primary = $("[data-ai-submit]", root);
  const stop = $("[data-ai-stop]", root);
  const conversationActions = $("[data-ai-conversation-actions]", root);
  const retry = $("[data-ai-retry]", root);
  const reset = $("[data-ai-reset]", root);
  const consent = $("[data-ai-consent]", root);
  const privateConsent = form.elements.privateConsent;
  const off = bindAnswerActions(slot);

  function refreshSelected() {
    const entries = [...selected.values()];
    consent.hidden = !entries.some((doc) => doc.source === "attachment");
    privateConsent.checked = false;
    mount($("[data-ai-selected]", root), html`${entries.map((doc) => html`<span class="vx-ai-selection">
      ${icon(doc.source === "attachment" ? "lock" : "file", "sm")} <span>${doc.title}</span>
      <button type="button" class="vx-btn icon sm quiet" data-ai-unselect="${doc.doc_id}" aria-label="Remove ${doc.title}">${icon("x", "sm")}</button></span>`)}`);
  }

  function add(doc) {
    if (!selected.has(doc.doc_id) && selected.size === 5) {
      status.textContent = "Choose up to five documents.";
      return;
    }
    selected.set(doc.doc_id, doc);
    refreshSelected();
  }

  function picker(target, documents) {
    mount(target, documents.length ? html`<ul class="vx-ai-options">${documents.map((doc, i) => html`<li>
      <button type="button" class="vx-btn sm quiet" data-ai-option="${i}">${icon("plus", "sm")} ${doc.title}</button></li>`)}</ul>`
      : html`<p class="meta">No matching documents.</p>`);
    for (const button of $$("[data-ai-option]", target)) button.addEventListener("click", () => add(documents[Number(button.dataset.aiOption)]));
  }

  const lookup = $("#ai-doc-lookup", root);
  const find = $("[data-ai-lookup]", root);
  find.addEventListener("click", async () => {
    if (!lookup.value.trim()) { lookup.focus(); return; }
    const matches = $("[data-ai-matches]", root);
    find.disabled = true;
    try {
      const data = await get(`/api/search${qs({ q: lookup.value.trim(), sources: "corpus", per_page: 5, mode: "any" })}`, { signal: pageSignal.signal });
      if (ctx.isCurrent()) picker(matches, data.results);
    } catch (err) {
      if (ctx.isCurrent()) mount(matches, errorBlock(err, false));
    } finally { find.disabled = false; }
  });
  lookup.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); find.click(); }
  });
  $("[data-ai-private]", root)?.addEventListener("click", async (event) => {
    const target = $("[data-ai-private-list]", root);
    event.currentTarget.disabled = true;
    try {
      const data = await get("/api/attachments", { signal: pageSignal.signal });
      if (ctx.isCurrent()) picker(target, data.items.map((item) => ({ doc_id: item.id, title: item.title, source: "attachment" })));
    } catch (err) {
      if (ctx.isCurrent()) mount(target, errorBlock(err, false));
    } finally {
      const button = $("[data-ai-private]", root);
      if (button) button.disabled = false;
    }
  });
  if (pick && (kind !== "attachment" || flags.private)) {
    const path = kind === "attachment" ? "/api/attachments/" : "/api/documents/";
    get(path + encodeURIComponent(pick), { signal: pageSignal.signal }).then((doc) => {
      if (ctx.isCurrent()) add({ doc_id: pick, title: doc.title, source: kind });
    }).catch((err) => { if (ctx.isCurrent()) status.textContent = err.message; });
  }

  function busy(value) {
    primary.disabled = value;
    stop.hidden = !value;
    retry.disabled = value;
  }

  function clearJob() {
    if (completedJob) del("/api/ai/research/" + completedJob, { quiet401: true }).catch(() => {});
    completedJob = null;
  }

  async function run(body) {
    if (active) return;
    if (body.documents.some((doc) => doc.source === "attachment") && !privateConsent.checked) {
      status.textContent = "Confirm that the external AI service may process the selected private excerpts.";
      privateConsent.focus();
      return;
    }
    body.private_consent = privateConsent.checked;
    privateConsent.checked = false;
    const operation = { controller: new AbortController(), job: null, cancelled: false };
    active = operation;
    const { signal } = operation.controller;
    const cancelJob = () => {
      if (operation.job) del("/api/ai/research/" + operation.job, { quiet401: true }).catch(() => {});
    };
    operation.cancel = () => { operation.cancelled = true; operation.controller.abort(); cancelJob(); };
    clearJob();
    busy(true);
    lastBody = { ...body, private_consent: false };
    conversationActions.hidden = false;
    retry.textContent = research ? "Run again" : "Regenerate";
    status.textContent = research ? "Starting research…" : "Reading evidence and generating the answer…";
    try {
      let data;
      let partial = false;
      if (research) {
        // Keep the start response observable so a cancel during startup still reaches the server.
        operation.job = (await post("/api/ai/research", body, { quiet401: true })).id;
        if (operation.cancelled) { cancelJob(); return; }
        const path = "/api/ai/research/" + operation.job;
        while (!signal.aborted) {
          const job = await get(path, { signal });
          if (job.status === "failed") throw new Error(job.error);
          if (job.status === "cancelled") { status.textContent = "Research cancelled."; return; }
          if (job.result) {
            data = job.result;
            partial = job.status === "partial";
            completedJob = operation.job;
            break;
          }
          status.textContent = PHASE[job.phase] || "Working…";
          await new Promise((resolve) => setTimeout(resolve, 750));
        }
      } else {
        data = await post("/api/ai/answers", body, { signal });
      }
      if (signal.aborted || !data || !ctx.isCurrent()) return;
      topic ||= body.question;
      status.textContent = partial ? "The report is incomplete. Available sources are shown."
        : research ? "Research finished." : data.insufficient ? "There was insufficient evidence for an answer." : "Answer ready.";
      const turn = document.createElement("div");
      mount(turn, answerMarkup(data, research ? "Research report" : "AI-generated answer", { question: body.question, research }));
      if (output.firstElementChild) {
        earlier.prepend(output.firstElementChild);
        history.hidden = false;
        if (earlier.childElementCount > 3) earlier.lastElementChild.remove();
      }
      output.append(turn);
      question.value = "";
      $("[data-ai-label]", root).textContent = "Ask a follow-up";
      primary.textContent = "Send follow-up";
      $("h2", turn).focus();
    } catch (err) {
      if (!signal.aborted && ctx.isCurrent()) {
        retry.textContent = "Retry";
        status.textContent = err.message;
      }
    } finally {
      if (active === operation) {
        active = null;
        if (ctx.isCurrent()) { busy(false); retry.hidden = false; }
      }
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!question.value.trim()) { question.focus(); return; }
    const body = { question: question.value.trim(), topic, shared: form.elements.shared.checked,
      web: Boolean(form.elements.web?.checked),
      code: Boolean(form.elements.code?.checked), documents: [...selected.values()].map(({ doc_id, source }) => ({ doc_id, source })) };
    run(body);
  });
  form.addEventListener("click", (event) => {
    const remove = event.target.closest("[data-ai-unselect]");
    if (remove) { selected.delete(remove.dataset.aiUnselect); refreshSelected(); find.focus(); }
  });
  stop.addEventListener("click", () => {
    if (!active) return;
    active.cancel();
    active = null;
    busy(false);
    status.textContent = research ? "Cancellation requested." : "Stopped waiting for the answer.";
    retry.hidden = false;
    primary.focus();
  });
  retry.addEventListener("click", () => {
    if (!lastBody) return;
    const currentIds = [...selected.keys()].join(",");
    if (lastBody.documents.map((doc) => doc.doc_id).join(",") !== currentIds) {
      status.textContent = "The selected documents changed. Submit a new question to use them.";
      return;
    }
    run({ ...lastBody });
  });
  reset.addEventListener("click", () => {
    active?.cancel();
    active = null;
    clearJob();
    topic = "";
    lastBody = null;
    output.replaceChildren();
    earlier.replaceChildren();
    history.hidden = true;
    history.open = false;
    selected.clear();
    refreshSelected();
    form.elements.shared.checked = true;
    for (const name of ["web", "code"]) if (form.elements[name]) form.elements[name].checked = false;
    question.value = "";
    retry.hidden = conversationActions.hidden = true;
    primary.textContent = research ? "Start research" : "Generate answer";
    $("[data-ai-label]", root).textContent = research ? "Research question" : "Your question";
    status.textContent = "Conversation cleared.";
    busy(false);
    question.focus();
  });
  ctx.onCleanup(() => { pageSignal.abort(); active?.cancel(); clearJob(); off(); });
}
