import { html, mount, $, $$, on, highlight, highlightRanges, announce, setTitle } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { get, post, qs } from "../core/api.js";
import { session } from "../core/store.js";
import { updateQuery, currentPath } from "../core/router.js";
import { date, num, plural, sourceLabel, modeLabel } from "../core/format.js";
import { searchbar, bindSearchbar } from "../components/searchbar.js";
import { retrievalPanel } from "../components/retrieval.js";
import { createFilterPanel, countActive } from "../components/filter-panel.js";
import { toggleSave, collectionPicker, copyLink } from "../components/workspace.js";
import { toast, toastError, setBusy } from "../components/feedback.js";
import { empty, errorBlock } from "../components/states.js";
import { capabilities, externalPanel, mountOverview } from "../components/intelligence.js";

const TABS = [
  { id: "all", label: "All", icon: "layers" },
  { id: "overview", label: "AI Overview", icon: "quote" },
  { id: "web", label: "Web", icon: "globe" },
  { id: "code", label: "Code", icon: "code" },
  { id: "images", label: "Images", icon: "image" },
];
const EXTERNAL_TABS = new Set(["web", "code", "images"]);
const SORTS = [
  ["relevance", "Relevance"], ["title_asc", "Title A–Z"], ["title_desc", "Title Z–A"], ["date_desc", "Newest first"], ["date_asc", "Oldest first"],
];
const SORT_ALIASES = { coverage: "relevance" }; // links saved before ranking was introduced
const MODE_GUIDE = [["any", "Any term", "hashing sorting → documents with either word, most occurrences first."],
  ["all", "All terms", "inverted index → only documents containing both words."],
  ["phrase", "Exact phrase", "search engine → the words together, in order."]];

/** "index ×9 + inverted ×3" — the parts of a score, in query order. */
const scoreParts = (r) => Object.entries(r.term_frequencies || {}).map(([t, n]) => `${t} ×${n}`).join(" + ");
const FKEY = "vx-search-filters";

/** A random 32-hex submission ID. It lets the server store each intentional search once for Search
 *  Analytics, even if the request is retried or the page is reloaded. */
function newSubmissionId() {
  if (crypto.randomUUID) return crypto.randomUUID().replaceAll("-", "");
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
}

function readFilters(query, prefs) {
  let stored = {};
  try { stored = JSON.parse(sessionStorage.getItem(FKEY) || "{}"); } catch { /* ignore */ }
  const list = (v) => (v ? v.split(",").filter(Boolean) : null);
  return {
    sources: list(query.get("sources")) || stored.sources || prefs.default_sources,
    mode: query.get("mode") || stored.mode || prefs.default_mode,
    categories: list(query.get("categories")) || stored.categories || [],
  };
}

function readRefinements(query) {
  try {
    const values = JSON.parse(query.get("refine") || "[]");
    if (Array.isArray(values) && values.length <= 5 && values.every((v) => typeof v === "string" && v.length <= 200)) return values;
  } catch { /* Ignore malformed URL state. */ }
  return [];
}

function pageList(page, pages) {
  const out = new Set([1, pages, page, page - 1, page + 1]);
  const list = [...out].filter((p) => p >= 1 && p <= pages).sort((a, b) => a - b);
  const withGaps = [];
  list.forEach((p, i) => { if (i && p - list[i - 1] > 1) withGaps.push("…"); withGaps.push(p); });
  return withGaps;
}

export default async function search(root, ctx) {
  root.classList.add("wide");
  const prefs = session.user.prefs;
  const defaults = { sources: prefs.default_sources, mode: prefs.default_mode, categories: [] };
  const refinements = readRefinements(ctx.query);
  const state = {
    q: (ctx.query.get("q") || "").trim(),
    tab: TABS.some((t) => t.id === ctx.query.get("tab")) ? ctx.query.get("tab") : "all",
    sort: (() => { const s = SORT_ALIASES[ctx.query.get("sort")] || ctx.query.get("sort"); return SORTS.some(([v]) => v === s) ? s : "relevance"; })(),
    page: Math.max(1, parseInt(ctx.query.get("page") || "1", 10) || 1),
    filters: readFilters(ctx.query, prefs),
    refinements,
    refining: Boolean(refinements.length || history.state?.vxRefining),
    record: !refinements.length && !history.state?.vxRefining,
    // Search submission identity. Arriving at a results URL counts as a submission; a reload or
    // back/forward to the same history entry reuses its ID, so it is never counted twice.
    submission: history.state?.vxSubmission || newSubmissionId(),
    sendSubmission: true,
  };
  let controller = null;
  let facets = { sources: [], categories: [], document_types: [] };
  let filterPanel = null;
  let methodPopover = null;
  const capabilityRequest = capabilities().catch(() => ({}));

  mount(root, html`
    <div class="vx-results-head">
      <h1 class="visually-hidden" data-h1>Search</h1>
      <div class="vx-results-tools">
        ${searchbar({ value: state.q, attach: false, voice: true, id: "results-q" })}
        <div class="vx-filter-anchor" data-filter-anchor>
          <button type="button" class="vx-btn vx-filter-btn" data-filter-trigger>${icon("filter", "sm")} Filter <span class="n" data-filter-count hidden></span></button>
        </div>
        <div class="dropdown">
          <button type="button" class="vx-btn" data-bs-toggle="dropdown" aria-expanded="false" data-sort-btn>${icon("sort", "sm")} <span data-sort-label></span></button>
          <div class="dropdown-menu dropdown-menu-end" data-sort-menu role="menu"></div>
        </div>
      </div>
      <div class="vx-tabs vx-results-tabs" role="tablist" aria-label="Result categories" data-tabs></div>
    </div>
    <div data-refinements></div>
    <div class="vx-results-body" id="results-panel" role="tabpanel" data-body tabindex="-1"></div>
    <div class="vx-followup" data-followup hidden>
      <form data-followup-form novalidate>
        ${icon("plus", "sm")}
        <label class="visually-hidden" for="followup">Narrow these results</label>
        <input id="followup" name="followup" maxlength="200" autocomplete="off" placeholder="Refine — require additional terms" aria-describedby="refine-note">
        <button type="submit" class="vx-btn primary sm">Refine</button>
      </form>
      <div class="note" id="refine-note">Keep only documents that match these terms too.</div>
    </div>`);

  const body = $("[data-body]", root);
  const tabsEl = $("[data-tabs]", root);
  const { input, destroy: destroySearchbar } = bindSearchbar(root, {
    capabilityRequest,
    onSubmit: (q) => { state.q = q; state.refinements = []; state.refining = false; state.page = 1; state.record = true; newSubmission(); sync(); run(); },
  });
  if (!state.q) input.focus();

  // ---------- chrome ----------
  function renderTabs() {
    tabsEl.hidden = !state.q;
    mount(tabsEl, html`${TABS.map((t) => html`<button type="button" class="vx-tab" role="tab" id="tab-${t.id}" data-tab="${t.id}"
      aria-selected="${state.tab === t.id}" aria-controls="results-panel" tabindex="${state.tab === t.id ? 0 : -1}">
      ${t.label}</button>`)}`);
    body.setAttribute("aria-labelledby", `tab-${state.tab}`);
  }
  function renderSort() {
    $("[data-sort-label]", root).textContent = SORTS.find(([v]) => v === state.sort)[1];
    mount($("[data-sort-menu]", root), html`<h6 class="dropdown-header">Order results by</h6>${SORTS.map(([v, l]) => html`
      <button type="button" class="dropdown-item" role="menuitemradio" aria-checked="${state.sort === v}" data-sort="${v}">
      ${state.sort === v ? icon("check", "sm") : html`<span class="vx-i sm"></span>`} ${l}</button>`)}
      <div class="dropdown-divider"></div><div class="px-3 pb-1 meta vx-sort-note">Relevance: how many times your words occur in each document.</div>`);
    const disabled = !state.q || state.tab !== "all";
    $("[data-sort-btn]", root).disabled = disabled;
  }
  function renderFilterCount() {
    const n = countActive(state.filters, defaults);
    const el = $("[data-filter-count]", root);
    el.hidden = !n;
    el.textContent = String(n);
    const trigger = $("[data-filter-trigger]", root);
    trigger.setAttribute("aria-label", n ? `Filter, ${n} active` : "Filter");
    trigger.disabled = EXTERNAL_TABS.has(state.tab);
  }
  function newSubmission() { state.submission = newSubmissionId(); state.sendSubmission = true; }

  function sync({ replace = true } = {}) {
    updateQuery({ q: state.q, tab: state.tab !== "all" ? state.tab : "", sort: state.sort !== "relevance" ? state.sort : "",
      page: state.page > 1 ? state.page : "", mode: state.filters.mode !== defaults.mode ? state.filters.mode : "",
      sources: state.filters.sources.join() !== defaults.sources.join() ? state.filters.sources : "",
      categories: state.filters.categories, refine: state.refinements.length ? JSON.stringify(state.refinements) : "" }, { replace });
    try { history.replaceState({ ...(history.state || {}), vxSubmission: state.submission, vxRefining: state.refining }, "", location.href); } catch { /* ignore */ }
    try { sessionStorage.setItem(FKEY, JSON.stringify(state.filters)); } catch { /* ignore */ }
    setTitle(state.q ? `“${state.q}”` : "Search");
    renderTabs();
    renderSort();
    renderFilterCount();
    $("[data-followup]", root).hidden = !state.q || state.tab !== "all";
    mount($("[data-refinements]", root), state.tab === "all" && state.refinements.length ? html`
      <div class="vx-applied" role="group" aria-label="Active refinements">
        ${state.refinements.map((value, i) => html`<button type="button" class="vx-btn sm quiet" data-remove-refinement="${i}"
          aria-label="Remove refinement ${value}">${value} ${icon("x", "sm")}</button>`)}
        ${state.refinements.length > 1 ? html`<button type="button" class="vx-btn sm quiet" data-clear-refinements>Clear refinements</button>` : ""}
      </div>` : "");
  }

  // ---------- content ----------
  async function run() {
    controller?.abort();
    methodPopover?.dispose();
    methodPopover = null;
    controller = new AbortController();
    const signal = controller.signal;
    if (!state.q) { body.removeAttribute("aria-busy"); return renderLanding(); }
    body.setAttribute("aria-busy", "true");
    mount(body, html`<div class="vx-results-meta"><div class="vx-skeleton vx-skel-line w-50"></div></div>${Array.from({ length: 4 }, () => html`
      <div class="vx-result"><span></span><div><div class="vx-skeleton vx-skel-line w-25"></div><div class="vx-skeleton vx-skel-line w-50"></div><div class="vx-skeleton vx-skel-line"></div><div class="vx-skeleton vx-skel-line w-75"></div></div></div>`)}`);
    try {
      if (state.tab === "overview") {
        const [flags] = await Promise.all([capabilityRequest, runOverview(signal)]);
        if (!signal.aborted && flags.answers) mountOverview(body, state.q, state.filters.mode, signal);
      } else if (EXTERNAL_TABS.has(state.tab)) {
        const flags = await capabilityRequest;
        if (signal.aborted) return;
        externalPanel(body, state.tab, state.q, { signal, canExplain: flags.answers,
          enabled: state.tab === "web" ? flags.web : flags.catalogs,
          state: flags.status?.[state.tab === "web" ? "web" : "catalogs"] });
      } else await runAll(signal);
    } catch (err) {
      if (signal.aborted || err.name === "AbortError") return;
      mount(body, err.code === "invalid_query"
        ? empty({ glyph: "?", title: "That query can't be searched", body: `${err.message} Try words or numbers, e.g. “inverted index”.` })
        : errorBlock(err));
    } finally {
      if (!signal.aborted) body.removeAttribute("aria-busy");
    }
  }

  function renderLanding() {
    mount(body, html`<div class="vx-stack-lg">
      <div><div class="eyebrow mb-2">Search</div><h2 class="page-title">What are you looking for?</h2>
        <p class="lede mt-2">Type words that should appear in a document. Results come from the shared corpus and your private attachments.</p></div>
      <div class="vx-grid-3">${MODE_GUIDE.map(([m, t, d]) => html`<div class="vx-panel vx-panel-pad"><div class="fw-semibold">${t}${m === defaults.mode ? html` <span class="vx-stamp">Your default</span>` : ""}</div><p class="meta mt-1">${d}</p></div>`)}</div>
      <div class="vx-notice">${icon("info")}<div><strong>Ranked by term frequency.</strong> Each result's score is the number of times your words occur in it, so documents that use them most come first. Each result shows the count for every word.</div></div>
    </div>`);
  }

  async function runAll(signal) {
    const params = { q: state.q, mode: state.filters.mode, sort: state.sort, page: state.page, per_page: prefs.per_page,
      sources: state.filters.sources, categories: state.filters.categories, record: state.record && state.page === 1 ? 1 : "", tab: "all",
      refine: state.refinements.length ? JSON.stringify(state.refinements) : "",
      event: state.record && state.sendSubmission && state.page === 1 ? state.submission : "" };
    const data = await get(`/api/search${qs(params)}`, { signal });
    if (signal.aborted) return;
    state.record = false;
    state.sendSubmission = false;
    if (data.page !== state.page || (data.refinements && data.refinements.length !== state.refinements.length)) {
      state.page = data.page;
      if (data.refinements) state.refinements = data.refinements;
      sync();
    }
    const showEx = prefs.show_excerpts !== false;
    const showTerms = prefs.show_matched_terms !== false;
    const offset = (data.page - 1) * data.per_page;
    const applied = html`${state.filters.mode !== defaults.mode ? html`<span class="vx-badge">${modeLabel(state.filters.mode)}</span>` : ""}
      ${state.filters.sources.join() !== defaults.sources.join() ? state.filters.sources.map((s) => html`<span class="vx-badge">${sourceLabel(s)}</span>`) : ""}
      ${state.filters.categories.map((c) => html`<span class="vx-badge accent">${c}</span>`)}`;
    const hasApplied = countActive(state.filters, defaults) > 0;
    const how = { all: "contain all of", any: "contain any of", phrase: "contain the phrase" }[data.mode];

    mount(body, html`<div class="vx-results-layout">
      <div class="vx-result-list">
      <div class="vx-results-meta">
        <div><strong class="tabular">${plural(data.total, "document")}</strong> ${how}
          ${data.mode === "phrase" ? html`<span class="vx-term">${(data.phrases?.[0] || data.terms).join(" ")}</span>` : data.terms.map((t) => html` <span class="vx-term">${t}</span>`)}
          <span class="ms-1">· searched ${num(data.searched)}</span></div>
        <span class="meta mono" title="Time the server took to find and rank these results">${num(data.response_time_ms)} ms</span>
      </div>
      ${hasApplied ? html`<div class="vx-applied">${applied}<button type="button" class="vx-btn sm quiet" data-clear-filters>Clear filters</button></div>` : ""}
      ${data.related_phrases?.length ? html`<p class="meta">Try an exact phrase ${data.related_phrases.map((phrase) => html`
        <a class="vx-btn sm quiet" href="/search${qs({ q: phrase, mode: "phrase", sort: state.sort, sources: state.filters.sources, categories: state.filters.categories })}">${phrase}</a>`)}</p>` : ""}
      ${data.suggested_refinements?.length && state.refinements.length < 5 ? html`<p class="meta">Narrow by subject ${data.suggested_refinements.map((phrase) => html`
        <button type="button" class="vx-btn sm quiet" data-add-refinement="${phrase}">${phrase}</button>`)}</p>` : ""}
      ${data.terms_without_matches.length && data.total ? html`<div class="vx-notice">${icon("info")}<div>No document contains ${data.terms_without_matches.map((t) => html`<span class="vx-term missing">${t}</span> `)}</div></div>` : ""}
      ${data.total ? html`<ol class="vx-results" start="${offset + 1}" aria-label="Results">${data.results.map((r, i) => resultItem(r, offset + i + 1, data, showEx, showTerms))}</ol>
        ${data.pages > 1 ? html`<nav class="vx-results-foot" aria-label="Result pages"><span class="meta tabular">Showing ${num(offset + 1)}–${num(offset + data.results.length)} of ${num(data.total)}</span>
          <ul class="pagination">
            <li class="page-item ${data.page === 1 ? "disabled" : ""}"><button class="page-link" data-page="${data.page - 1}" aria-label="Previous page" ${data.page === 1 ? "disabled" : ""}>${icon("arrowLeft", "sm")}</button></li>
            ${pageList(data.page, data.pages).map((p) => p === "…" ? html`<li class="page-item disabled"><span class="page-link">…</span></li>`
              : html`<li class="page-item ${p === data.page ? "active" : ""}"><button class="page-link" data-page="${p}" ${p === data.page ? html`aria-current="page"` : ""} aria-label="Page ${p}">${p}</button></li>`)}
            <li class="page-item ${data.page === data.pages ? "disabled" : ""}"><button class="page-link" data-page="${data.page + 1}" aria-label="Next page" ${data.page === data.pages ? "disabled" : ""}>${icon("arrowRight", "sm")}</button></li>
          </ul></nav>` : ""}`
      : noResults(data)}
      </div>
      ${retrievalPanel(data, { showTerms })}
    </div>`);
    const pop = $("[data-method]", body);
    const notes = [
      data.ignored_terms?.length && "Common wording was skipped for this search.",
      data.mode !== "phrase" && data.phrases?.length && "Quoted phrases must occur in order.",
      data.refinements?.length && "Refinements must also match. They leave the original score unchanged.",
      "Highlighted title words and adjacent terms show matching evidence.",
    ];
    methodPopover = new window.bootstrap.Popover(pop, {
      content: [`${data.method} A score is a count of occurrences, not a percentage.`, ...notes].filter(Boolean).join(" "),
      placement: "bottom", trigger: "focus click", customClass: "vx-popover",
    });
    pop.addEventListener("keydown", (e) => {
      if (e.key === "Escape") methodPopover?.hide();
    });
    announce(`${data.total} documents found`);
  }

  function noResults(data) {
    const suggestions = [];
    if (data.mode === "all" && data.terms.length > 1) suggestions.push(html`<button type="button" class="vx-btn" data-mode-go="any">Match any term instead</button>`);
    if (data.mode === "phrase") suggestions.push(html`<button type="button" class="vx-btn" data-mode-go="all">Match all terms anywhere</button>`);
    if (countActive(state.filters, defaults)) suggestions.push(html`<button type="button" class="vx-btn" data-clear-filters>Clear filters</button>`);
    return empty({ glyph: "∅", title: "No documents match", center: false,
      body: data.refinements?.length ? "No document matches the search and all active refinements. Remove a refinement to broaden the results."
        : data.terms_without_matches.length
        ? `None of the searched documents contain: ${data.terms_without_matches.join(", ")}. Check the spelling or try different words.`
        : "Each word appears somewhere, but no single document satisfies this matching mode and these filters.",
      actions: suggestions });
  }

  function resultItem(r, n, data, showEx, showTerms) {
    const terms = r.matched_terms;
    const href = r.source === "corpus"
      ? `/documents/${encodeURIComponent(r.doc_id)}${qs({ terms: terms.join(" "), from: currentPath() })}`
      : `/attachments/${encodeURIComponent(r.doc_id)}${qs({ terms: terms.join(" "), from: currentPath() })}`;
    const isCorpus = r.source === "corpus";
    return html`<li class="vx-result" data-doc="${r.doc_id}">
      <span class="ord" aria-hidden="true">${String(n).padStart(2, "0")}</span>
      <div>
        <div class="src">${isCorpus ? html`<span>${sourceLabel("corpus")}</span>` : html`<span class="private">${icon("lock", "sm")} Private attachment</span>`}
          ${r.category ? html`<span class="dot"></span><span>${r.category}</span>` : ""}
          ${r.date ? html`<span class="dot"></span><span>${date(r.date)}</span>` : ""}
          <span class="dot"></span><span class="mono">${r.filename}</span></div>
        <h3><a href="${href}">${highlight(r.title, r.title_matches || terms)}</a></h3>
        ${showEx ? snippetBlock(r, terms) : ""}
        <div class="foot">
          <div class="vx-provenance">
            <span class="vx-score" role="img" aria-label="Score ${r.score}: ${scoreParts(r)}" title="Score: total occurrences of your words in this document">score <b>${num(r.score)}</b></span>
            ${showTerms ? html`<span class="lbl">matched ${terms.length}/${data.terms.length}</span>
            ${r.terms_together ? html`<span class="lbl" title="All scoring terms occur together in query order">terms together</span>` : ""}
            ${terms.map((t) => html`<span class="vx-term" title="${t} occurs ${r.term_frequencies[t]} ${r.term_frequencies[t] === 1 ? "time" : "times"}">${t}<span class="tf">×${r.term_frequencies[t]}</span></span>`)}${r.missing_terms.map((t) => html`<span class="vx-term missing" title="Not in this document">${t}</span>`)}` : ""}</div>
          <div class="acts">
            ${isCorpus ? html`<button type="button" class="vx-btn sm quiet" data-save="${r.doc_id}" aria-pressed="${r.saved}" aria-label="${r.saved ? "Remove from Saved Results" : "Save result"}">${icon("bookmark", "sm")}<span data-label>${r.saved ? "Saved" : "Save"}</span></button>
              <button type="button" class="vx-btn sm quiet" data-collect="${r.doc_id}" data-title="${r.title}">${icon("stack", "sm")}<span class="hide-xs">Collection</span></button>` : ""}
            <div class="dropdown"><button type="button" class="vx-btn icon sm quiet" data-bs-toggle="dropdown" aria-expanded="false" aria-label="More actions for ${r.title}">${icon("more", "sm")}</button>
              <div class="dropdown-menu dropdown-menu-end">
                <a class="dropdown-item" href="${href}">${icon("eye", "sm")} View document</a>
                <a class="dropdown-item" href="${href}" target="_blank" rel="noopener">${icon("arrowUpRight", "sm")} Open in new tab</a>
                <button type="button" class="dropdown-item" data-copy="${isCorpus ? `/documents/${r.doc_id}` : `/attachments/${r.doc_id}`}">${icon("link", "sm")} Copy link</button>
                ${!isCorpus ? html`<div class="dropdown-divider"></div><div class="px-3 py-1 meta">Private attachments are temporary, so they can't be saved or collected.</div>` : ""}
              </div></div>
          </div>
        </div>
      </div></li>`;
  }

  function snippetBlock(r, terms) {
    const s = r.snippet;
    if (!s || !s.text) return html`<p class="excerpt"><span class="kind">${r.excerpt_kind === "summary" ? "Summary" : "Opening"}</span>${highlight(r.excerpt, terms)}</p>`;
    return html`<p class="excerpt" data-snippet="${s.kind}">${s.kind === "opening" ? html`<span class="kind">Opening</span>` : ""}${s.leading_ellipsis ? "…" : ""}${highlightRanges(s.text, s.highlights)}${s.trailing_ellipsis ? (/[.!?]["')\]’”]*$/.test(s.text) ? " …" : "…") : ""}</p>`;
  }

  async function runOverview(signal) {
    const data = await get(`/api/search/overview${qs({ q: state.q, mode: state.filters.mode })}`, { signal });
    if (signal.aborted) return;
    if (!data.passages.length) {
      mount(body, empty({ glyph: "“", title: "Nothing to quote for this query", body: data.matching_documents
        ? "Matching documents were found, but no single sentence contains your terms. Open the results under All."
        : "No shared-corpus document matches this query.", actions: html`<button type="button" class="vx-btn" data-tab-go="all">See all results</button>` }));
      return;
    }
    const refIndex = Object.fromEntries(data.references.map((r, i) => [r.doc_id, i + 1]));
    mount(body, html`<article class="vx-overview" aria-labelledby="ov-title">
      <div class="vx-overview-head"><h2 class="section-title" id="ov-title">Document excerpts</h2>
        <button type="button" class="vx-btn sm" data-save-overview>${icon("bookmark", "sm")} Save excerpts</button></div>
      <div class="vx-overview-body">
        <p class="meta">Quoted from the highest-ranked shared documents. ${plural(data.matching_documents, "document")} matched this search.</p>
        ${data.passages.map((p) => html`<div class="vx-quote"><span class="n">[${refIndex[p.doc_id]}]</span>
          <div><blockquote>${highlight(p.text, p.matched_terms)}</blockquote>
          <cite><a href="/documents/${encodeURIComponent(p.doc_id)}${qs({ terms: p.matched_terms.join(" "), from: currentPath() })}">${p.title}</a> · sentence ${p.sentence_index + 1}</cite></div></div>`)}
      </div>
      <ol class="vx-refs" aria-label="References">${data.references.map((r, i) => html`<li><span class="n">[${i + 1}]</span>
        <a href="/documents/${encodeURIComponent(r.doc_id)}">${r.title}</a><span class="meta">${sourceLabel(r.source)}</span></li>`)}</ol>
    </article>`);
  }

  // ---------- events ----------
  const offs = [
    on(tabsEl, "click", "[data-tab]", (e, btn) => selectTab(btn.dataset.tab)),
    on(tabsEl, "keydown", "[data-tab]", (e, btn) => {
      const ids = TABS.map((t) => t.id);
      let i = ids.indexOf(btn.dataset.tab);
      if (e.key === "ArrowRight") i = (i + 1) % ids.length;
      else if (e.key === "ArrowLeft") i = (i - 1 + ids.length) % ids.length;
      else if (e.key === "Home") i = 0;
      else if (e.key === "End") i = ids.length - 1;
      else return;
      e.preventDefault();
      selectTab(ids[i]);
      $(`[data-tab="${ids[i]}"]`, tabsEl).focus();
    }),
    on(root, "click", "[data-tab-go]", (e, btn) => selectTab(btn.dataset.tabGo)),
    on(root, "click", "[data-sort]", (e, btn) => { state.sort = btn.dataset.sort; state.page = 1; sync(); run(); }),
    on(root, "click", "[data-add-refinement]", (e, btn) => {
      setRefinements([...state.refinements, btn.dataset.addRefinement]);
      $("#followup", root).focus();
    }),
    on(root, "click", "[data-remove-refinement]", (e, btn) => {
      setRefinements(state.refinements.filter((_, i) => i !== Number(btn.dataset.removeRefinement)));
      $("#followup", root).focus();
    }),
    on(root, "click", "[data-clear-refinements]", () => { setRefinements([]); $("#followup", root).focus(); }),
    on(body, "click", "[data-page]", (e, btn) => {
      state.page = parseInt(btn.dataset.page, 10);
      sync(); run();
      body.focus({ preventScroll: true });
      window.scrollTo({ top: 0 });
    }),
    on(body, "click", "[data-mode-go]", (e, btn) => applyFilters({ ...state.filters, mode: btn.dataset.modeGo })),
    on(body, "click", "[data-clear-filters]", () => applyFilters(structuredClone(defaults))),
    on(body, "click", "[data-retry]", () => run()),
    on(body, "click", "[data-save]", (e, btn) => toggleSave(btn, btn.dataset.save, state.q)),
    on(body, "click", "[data-collect]", (e, btn) => collectionPicker(btn.dataset.collect, btn.dataset.title)),
    on(body, "click", "[data-copy]", (e, btn) => copyLink(btn.dataset.copy)),
    on(body, "click", "[data-save-overview]", async (e, btn) => {
      setBusy(btn, true);
      try {
        await post("/api/saved/overview", { query: state.q, mode: state.filters.mode });
        setBusy(btn, false);
        btn.disabled = true;
        btn.textContent = "Saved";
        toast(html`Excerpts saved. <a href="/saved">View Saved Results</a>`);
      } catch (err) { setBusy(btn, false); toastError(err); }
    }),
  ];
  $("[data-followup-form]", root).addEventListener("submit", (e) => {
    e.preventDefault();
    const extra = e.target.followup.value.trim();
    if (!extra) { e.target.followup.focus(); return; }
    if (state.refinements.some((value) => value.toLowerCase() === extra.toLowerCase())) {
      toast("That refinement is already active.", { tone: "info" }); return;
    }
    if (state.refinements.length >= 5) {
      toast("Remove a refinement before adding another.", { tone: "info" }); return;
    }
    e.target.followup.value = "";
    setRefinements([...state.refinements, extra]);
  });

  function setRefinements(values) {
    state.refinements = values;
    state.refining = true;
    state.page = 1;
    state.record = false;
    state.sendSubmission = false;
    sync({ replace: false }); run();
  }

  function selectTab(id) {
    if (state.tab === id) return;
    state.tab = id;
    state.page = 1;
    sync(); run();
  }
  function applyFilters(next) {
    state.filters = next;
    filterPanel?.setValue(next);
    state.page = 1; state.record = !state.refining;
    sync(); run();
    toast("Filters applied.", { tone: "info", timeout: 2000 });
  }

  ctx.onCleanup(() => {
    controller?.abort();
    destroySearchbar();
    offs.forEach((off) => off());
    filterPanel?.destroy();
    methodPopover?.dispose();
  });

  sync();
  const runPromise = run();
  try {
    facets = await get("/api/search/facets");
    if (!ctx.isCurrent()) return;
    filterPanel = createFilterPanel($("[data-filter-anchor]", root), { facets, value: state.filters, defaults, onApply: applyFilters });
  } catch {
    if (ctx.isCurrent()) $("[data-filter-trigger]", root).disabled = true;
  }
  await runPromise;
}
