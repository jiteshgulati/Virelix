import { html, mount, $, on } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { get, post, qs } from "../../core/api.js";
import { session } from "../../core/store.js";
import { updateQuery } from "../../core/router.js";
import { num, datetime, plural, modeLabel } from "../../core/format.js";
import { empty, errorBlock, loading, pageHead } from "../../components/states.js";
import { toast, toastError, setBusy } from "../../components/feedback.js";

const RANGES = [["7d", "Last 7 days"], ["30d", "Last 30 days"], ["all", "All time"], ["custom", "Custom"]];
const DATASETS = [["usage", "Usage"], ["benchmark", "Benchmark trace"]];
const EXPORTS = [["top_terms", "Top terms"], ["query_terms", "All query terms"], ["activity", "Activity by day"],
  ["performance", "Performance summary"]];
const DF_COLS = [["rank", "Rank", false], ["term", "Term", false], ["df", "Documents (df)", true], ["cf", "Occurrences (cf)", true]];
const DEFAULTS = { dataset: "usage", range: "30d" };

const pct = (v) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(1)}%`);
const ms = (v) => (v === null || v === undefined ? "—" : `${v < 1 ? v.toFixed(3) : v.toFixed(2)} ms`);
const isDay = (s) => /^\d{4}-\d{2}-\d{2}$/.test(s || "");

function segment(name, value, options, label) {
  return html`<div class="vx-segment" role="radiogroup" aria-label="${label}">${options.map(([v, l]) => html`<label>
    <input type="radio" name="${name}" value="${v}" ${value === v ? "checked" : ""}><span>${l}</span></label>`)}</div>`;
}

/** Searches per day as an SVG bar chart, with the same numbers in a visually hidden table. */
function activityChart(days) {
  if (!days.length) return html`<p class="meta">No days in this range.</p>`;
  const W = 720, H = 160, pad = 24, max = Math.max(1, ...days.map((d) => d.searches));
  const bw = (W - pad) / days.length;
  const barW = Math.min(bw * 0.7, 36);
  const bx = (i) => (pad + i * bw + (bw - barW) / 2).toFixed(1);
  const step = Math.max(1, Math.ceil(days.length / 8));
  return html`<figure class="vx-activity m-0">
    <svg viewBox="0 0 ${W} ${H + 22}" role="img" aria-label="Searches per day, ${days[0].date} to ${days[days.length - 1].date} (UTC). Highest: ${num(max)}.">
      <line x1="${pad}" y1="${H}" x2="${W}" y2="${H}" class="axis"/>
      <text x="0" y="12" class="lbl">${num(max)}</text><text x="0" y="${H}" class="lbl">0</text>
      ${days.map((d, i) => {
        const h = Math.round((d.searches / max) * (H - 16));
        const zh = Math.round((d.zero_results / max) * (H - 16));
        return html`<g><title>${d.date}: ${plural(d.searches, "search", "searches")}, ${num(d.zero_results)} with no results</title>
          <rect x="${bx(i)}" y="${H - h}" width="${Math.max(1, barW).toFixed(1)}" height="${h}" class="bar"/>
          ${zh ? html`<rect x="${bx(i)}" y="${H - zh}" width="${Math.max(1, barW).toFixed(1)}" height="${zh}" class="zero"/>` : ""}
          ${i % step === 0 ? html`<text x="${(pad + i * bw + bw / 2).toFixed(1)}" y="${H + 16}" class="lbl" text-anchor="middle">${d.date.slice(5)}</text>` : ""}</g>`;
      })}
    </svg>
    <figcaption class="meta mt-1"><span class="vx-key bar"></span> searches <span class="vx-key zero ms-3"></span> with no results · days in UTC</figcaption>
    <table class="visually-hidden"><caption>Searches per day (UTC)</caption><thead><tr><th>Date</th><th>Searches</th><th>No results</th></tr></thead>
      <tbody>${days.map((d) => html`<tr><td>${d.date}</td><td>${d.searches}</td><td>${d.zero_results}</td></tr>`)}</tbody></table>
  </figure>`;
}

function chartFigure(name, params, alt, caption) {
  const src = `/api/admin/analytics/charts/${name}${qs(params)}`;
  return html`<figure class="vx-chart-figure m-0">
    <img class="vx-chart" src="${src}" alt="${alt}" decoding="async" data-chart>
    <figcaption class="d-flex flex-wrap justify-content-between gap-2 mt-2"><span class="meta">${caption}</span>
      <a class="vx-btn sm" href="${src}${src.includes("?") ? "&" : "?"}download=1" download>${icon("download", "sm")} Download PNG</a></figcaption>
  </figure>`;
}

export default async function analytics(root, ctx) {
  root.classList.add("wide");
  const q = ctx.query;
  const st = {
    dataset: DATASETS.some(([v]) => v === q.get("dataset")) ? q.get("dataset") : DEFAULTS.dataset,
    range: RANGES.some(([v]) => v === q.get("range")) ? q.get("range") : DEFAULTS.range,
    from: isDay(q.get("from")) ? q.get("from") : "", to: isDay(q.get("to")) ? q.get("to") : "",
    df: { q: "", sort: "rank", order: "", page: 1 },
    version: 0,
  };
  if (st.range === "custom" && !(st.from && st.to)) st.range = DEFAULTS.range;
  const params = () => ({ dataset: st.dataset, range: st.range, ...(st.range === "custom" ? { from: st.from, to: st.to } : {}) });

  mount(root, html`${pageHead({ eyebrow: "Administration", title: "Search analytics",
      lede: "How the shared corpus is searched: query volume, top searched terms, response times and the document-frequency profile of the index." })}
    <div class="vx-panel vx-panel-pad mb-4 vx-analytics-controls" data-controls></div>
    <div data-body>${loading(8)}</div>`);
  const controls = $("[data-controls]", root);
  const body = $("[data-body]", root);

  function renderControls() {
    const today = new Date().toISOString().slice(0, 10);
    mount(controls, html`<form class="d-flex flex-wrap gap-3 align-items-end" data-filters novalidate>
      <div><div class="eyebrow mb-1" id="ds-l">Dataset</div>${segment("dataset", st.dataset, DATASETS, "Dataset")}</div>
      <div><div class="eyebrow mb-1">Period</div>${segment("range", st.range, RANGES, "Period")}</div>
      <div class="gap-2 align-items-end ${st.range === "custom" ? "d-flex" : "d-none"}" data-custom>
        <label class="vx-field-sm"><span class="meta">From</span><input type="date" class="form-control form-control-sm" name="from" value="${st.from}" max="${today}"></label>
        <label class="vx-field-sm"><span class="meta">To</span><input type="date" class="form-control form-control-sm" name="to" value="${st.to}" max="${today}"></label>
        <button type="submit" class="vx-btn sm primary">Apply</button>
      </div>
      <div class="ms-auto d-flex gap-2">
        <button type="button" class="vx-btn sm" data-clear ${st.dataset === DEFAULTS.dataset && st.range === DEFAULTS.range ? "disabled" : ""}>Clear filters</button>
        <button type="button" class="vx-btn sm" data-refresh>${icon("refresh", "sm")} Refresh</button>
      </div>
    </form>
    <p class="meta mt-2 mb-0" data-range-note>Dates and times are in UTC. The period applies to searches; document frequency always describes the current index.</p>`);
  }

  async function load() {
    renderControls();
    updateQuery({ dataset: st.dataset !== DEFAULTS.dataset ? st.dataset : "", range: st.range !== DEFAULTS.range ? st.range : "",
      from: st.range === "custom" ? st.from : "", to: st.range === "custom" ? st.to : "" });
    body.setAttribute("aria-busy", "true");
    mount(body, loading(8));
    let r;
    try { r = await get(`/api/admin/analytics/summary${qs(params())}`); }
    catch (err) {
      body.removeAttribute("aria-busy");
      if (!ctx.isCurrent()) return;
      if (err.code === "analysis_unavailable") {
        mount(body, html`<div class="vx-notice warn">${icon("info")}<div><strong>Search analytics isn't installed on this server.</strong> ${err.message}</div></div>`);
        return;
      }
      mount(body, errorBlock(err));
      return;
    }
    body.removeAttribute("aria-busy");
    if (!ctx.isCurrent()) return;
    st.version += 1;
    render(r);
  }

  function emptyState(r) {
    if (st.dataset === "benchmark") {
      return empty({ glyph: "∅", title: "No benchmark searches in this period",
        body: "Collect a benchmark trace to run the fixed, non-sensitive query set against the live index and record its real response times.",
        actions: html`<button type="button" class="vx-btn primary" data-benchmark>${icon("activity", "sm")} Collect benchmark trace</button>` });
    }
    const off = !r.policy.collection_enabled;
    return empty({ glyph: "∅", title: off ? "Usage collection is off" : "No recorded searches in this period",
      body: off ? (session.user.role === "owner"
        ? "Turn collection on in Ownership & platform. Only members who opt in contribute, and only their shared-corpus searches."
        : "The Owner hasn't turned on usage collection. Only members who opt in would contribute, and only their shared-corpus searches.")
        : "Searches appear here once members who opted in search the shared corpus. Try a longer period, or look at the benchmark trace.",
      actions: html`<button type="button" class="vx-btn" data-go-benchmark>${icon("activity", "sm")} View benchmark trace</button>
        ${off && session.user.role === "owner" ? html`<a class="vx-btn" href="/owner/platform">Collection settings</a>` : ""}` });
  }

  function render(r) {
    const s = r.summary, lat = s.latency_ms, has = s.searches > 0;
    const p = { ...params(), v: st.version };
    const dfFit = r.document_frequency.fit_df, cfFit = r.document_frequency.fit_cf;
    const label = st.dataset === "benchmark" ? "Benchmark trace" : "Usage";
    mount(body, html`<div class="vx-stack-lg">
      <div class="d-flex flex-wrap gap-2 align-items-center">
        <span class="vx-badge ${st.dataset === "benchmark" ? "info" : "ok"}"><span class="pip"></span>${label}</span>
        <span class="meta">${r.range.label} (UTC)${r.range.first_event ? ` · first search ${datetime(r.range.first_event)}, last ${datetime(r.range.last_event)}` : ""}</span>
        ${r.records.rejected ? html`<span class="vx-badge warn" title="${Object.entries(r.records.rejected_by_reason).map(([k, v]) => `${v} ${k.replaceAll("_", " ")}`).join(", ")}">${plural(r.records.rejected, "unreadable record")} skipped</span>` : ""}
        ${st.dataset === "benchmark" ? html`<button type="button" class="vx-btn sm ms-auto" data-benchmark>${icon("activity", "sm")} Collect benchmark trace</button>` : ""}
      </div>
      ${st.dataset === "usage" && !r.policy.collection_enabled && has ? html`<div class="vx-notice">${icon("info")}<div><strong>Collection is currently off.</strong> These are searches recorded while it was on.</div></div>` : ""}

      <div class="vx-figures emphasis">
        <div><div class="eyebrow">Searches</div><div class="figure">${num(s.searches)}</div><div class="note">${num(s.unique_queries)} unique queries</div></div>
        <div><div class="eyebrow">Search success rate</div><div class="figure">${pct(s.success_rate)}</div><div class="note">${has ? html`
          <div>${num(s.with_results)} with results</div><div>${num(s.zero_results)} with no results (${pct(s.zero_result_rate)})</div>` : "No searches"}</div></div>
        <div><div class="eyebrow">Mean response</div><div class="figure">${ms(lat.mean)}</div><div class="note">median ${ms(lat.median)}</div></div>
        <div><div class="eyebrow">P95 response</div><div class="figure">${ms(lat.p95)}</div><div class="note">${has ? `of ${plural(lat.sample_size, "search", "searches")}` : "No measurements"}</div></div>
      </div>
      <p class="meta">Success rate is the share of searches that returned at least one document; it says nothing about relevance. Response time is backend search time (parsing, retrieval, ranking and snippets), not page-load time. P95: 95% of searches were at least this fast.</p>

      ${has ? html`
      <section class="vx-panel" aria-labelledby="act-h"><div class="vx-panel-head"><h2 class="section-title" id="act-h">Search activity</h2><span class="meta">per day · UTC</span></div>
        <div class="vx-panel-body">${activityChart(r.activity)}</div></section>

      <section class="vx-panel" aria-labelledby="tt-h"><div class="vx-panel-head"><h2 class="section-title" id="tt-h">Top searched terms</h2><span class="meta">${plural(r.distinct_terms, "distinct term")}</span></div>
          <div class="vx-panel-body vx-grid-2 vx-analytics-pair">
            ${chartFigure("top-terms", p, `Horizontal bar chart of the top ${r.top_terms.length} searched terms by occurrences`, "Occurrences of each normalised term across submitted queries")}
            <div class="vx-stack"><div class="vx-table-wrap"><table class="vx-table"><caption class="visually-hidden">Top searched terms</caption>
              <thead><tr><th class="num">#</th><th>Term</th><th class="num">Occurrences</th><th class="num">Queries</th></tr></thead>
              <tbody>${r.top_terms.map((t) => html`<tr><td class="num tabular">${t.rank}</td><td><span class="vx-term">${t.term}</span></td><td class="num tabular">${num(t.frequency)}</td><td class="num tabular">${num(t.queries)}</td></tr>`)}</tbody></table></div>
            <p class="meta">Terms are normalised with the search engine's own tokenizer. <strong>Occurrences</strong> counts every use of the term (a word typed twice counts twice); <strong>Queries</strong> counts submissions containing it. Ties are listed alphabetically.</p></div>
          </div></section>
      <section class="vx-panel" aria-labelledby="perf-h"><div class="vx-panel-head"><h2 class="section-title" id="perf-h">Search performance</h2></div>
          <div class="vx-panel-body vx-grid-2 vx-analytics-pair">
            ${chartFigure("latency", p, `Histogram of backend search times for ${s.searches} searches, with mean, median and p95 marked`, "Backend search time per search, in milliseconds")}
            <div class="vx-stack"><dl class="vx-ledger">
              <div><dt>Mean · median</dt><dd class="tabular">${ms(lat.mean)} · ${ms(lat.median)}</dd></div>
              <div><dt>P95</dt><dd class="tabular">${ms(lat.p95)} <span class="meta">(${s.p95_method})</span></dd></div>
              <div><dt>Fastest · slowest</dt><dd class="tabular">${ms(lat.min)} · ${ms(lat.max)}</dd></div>
              <div><dt>Matching modes</dt><dd>${Object.entries(r.modes).map(([m, n]) => `${modeLabel(m)} ${num(n)}`).join(" · ")}</dd></div>
            </dl>
            ${r.by_query_class ? html`<div class="vx-table-wrap"><table class="vx-table"><caption class="meta text-start">Benchmark query classes</caption>
              <thead><tr><th>Class</th><th class="num">Searches</th><th class="num">Median</th><th class="num">P95</th></tr></thead>
              <tbody>${r.by_query_class.map((c) => html`<tr><td>${c.query_class.replaceAll("_", " ")}</td><td class="num tabular">${num(c.searches)}</td><td class="num tabular">${ms(c.median)}</td><td class="num tabular">${ms(c.p95)}</td></tr>`)}</tbody></table></div>` : ""}</div>
          </div></section>` : html`<section class="vx-panel vx-panel-pad">${emptyState(r)}</section>`}

      <section class="vx-panel" aria-labelledby="df-h"><div class="vx-panel-head"><h2 class="section-title" id="df-h">Document frequency</h2>
        <span class="meta">current index · generation ${r.index.generation} · ${num(r.index.documents)} documents · ${num(r.index.vocabulary)} terms</span></div>
        <div class="vx-panel-body vx-stack">
          ${chartFigure("document-frequency", { v: st.version }, "Document frequency against term rank on linear axes, and on log-log axes with a fitted C over rank to the power s curve and a 1 over rank reference", "Left: linear axes. Right: log–log axes with the least-squares fit and a 1/rank reference.")}
          <div class="vx-grid-2">
            <dl class="vx-ledger">
              <div><dt>Fit, document frequency</dt><dd class="tabular">${dfFit ? html`df ≈ ${dfFit.C.toFixed(1)} / rank<sup>${dfFit.s.toFixed(3)}</sup> · R² ${dfFit.r_squared?.toFixed(3) ?? "—"}` : "Too few terms"}</dd></div>
              <div><dt>Fit, occurrences (classical)</dt><dd class="tabular">${cfFit ? html`cf ≈ ${cfFit.C.toFixed(1)} / rank<sup>${cfFit.s.toFixed(3)}</sup> · R² ${cfFit.r_squared?.toFixed(3) ?? "—"}` : "Too few terms"}</dd></div>
              <div><dt>Range of df</dt><dd class="tabular">${dfFit ? `${dfFit.min_frequency}–${dfFit.max_frequency} · ${dfFit.distinct_frequencies} distinct values` : "—"}</dd></div>
              <div><dt>In one document only</dt><dd class="tabular">${num(r.document_frequency.terms_in_one_document)} terms</dd></div>
            </dl>
            <div class="meta vx-stack">
              <p><strong>Document frequency</strong> counts the distinct documents that contain a term; occurrences inside one document don't add to it. Zipf's law predicts frequency ≈ C / rank<sup>s</sup> with s near 1, which is a straight line on log–log axes.</p>
              <p>With ${num(r.index.documents)} documents, df can't exceed ${num(r.index.documents)} and many terms tie, so the curve flattens at the top and steps at the tail. A good straight-line fit suggests a Zipf-like pattern; it isn't proof that the corpus follows Zipf's law.</p>
            </div>
          </div>
          <div data-df-table></div>
        </div></section>

      <section class="vx-panel vx-panel-pad" aria-labelledby="ex-h">
        <h2 class="section-title mb-2" id="ex-h">Exports</h2>
        <p class="meta mb-3">Aggregate CSV files for the selected dataset and period. They never contain individual queries${session.user.role === "owner" ? "; the Owner's raw export is in Ownership & platform" : ""}.</p>
        <div class="d-flex flex-wrap gap-2">${EXPORTS.map(([n, l]) => html`<a class="vx-btn sm" href="/api/admin/analytics/export/${n}.csv${qs(params())}" download>${icon("download", "sm")} ${l}</a>`)}
          <a class="vx-btn sm" href="/api/admin/analytics/export/document_frequency.csv" download>${icon("download", "sm")} Document frequency</a></div>
      </section>

      <p class="meta">Computed ${datetime(r.freshness.computed_at)} · events last updated ${r.freshness.events_updated_at ? datetime(r.freshness.events_updated_at) : "never"} · index built ${datetime(r.freshness.index_built_at)}. ${r.freshness.note}</p>
    </div>`);
    body.querySelectorAll("img[data-chart]").forEach((img) => img.addEventListener("error", () => {
      img.replaceWith(Object.assign(document.createElement("p"), { className: "meta", textContent: "This chart couldn't be loaded. Use Refresh to try again." }));
    }, { once: true }));
    loadDf();
  }

  async function loadDf() {
    const slot = $("[data-df-table]", body);
    if (!slot) return;
    try {
      const d = await get(`/api/admin/analytics/document-frequency${qs({ q: st.df.q, sort: st.df.sort, order: st.df.order, page: st.df.page, per_page: 25 })}`);
      if (!ctx.isCurrent()) return;
      mount(slot, html`<form class="d-flex flex-wrap gap-2 align-items-center mb-2" data-df-search role="search">
          <label class="visually-hidden" for="df-q">Filter terms</label>
          <input id="df-q" class="form-control form-control-sm vx-w-sm" name="q" value="${d.q}" placeholder="Filter terms, e.g. index" maxlength="100">
          <button type="submit" class="vx-btn sm">Filter</button>
          ${d.q ? html`<button type="button" class="vx-btn sm quiet" data-df-clear>Clear</button>` : ""}
          <span class="meta ms-auto tabular">${plural(d.total, "term")} · page ${d.page} of ${d.pages}</span></form>
        ${d.items.length ? html`<div class="vx-table-wrap"><table class="vx-table"><caption class="visually-hidden">Document frequency by term, sorted by ${d.sort} ${d.order === "asc" ? "ascending" : "descending"}</caption>
          <thead><tr>${DF_COLS.map(([key, lbl, isNum]) => html`<th class="${isNum || key === "rank" ? "num" : ""}" aria-sort="${d.sort === key ? (d.order === "asc" ? "ascending" : "descending") : "none"}">
            <button type="button" class="vx-th-btn" data-df-sort="${key}">${lbl}${d.sort === key ? (d.order === "asc" ? " ↑" : " ↓") : ""}</button></th>`)}</tr></thead>
          <tbody>${d.items.map((t) => html`<tr><td class="num tabular">${t.rank}</td><td><span class="vx-term">${t.term}</span></td><td class="num tabular">${num(t.df)}</td><td class="num tabular">${num(t.cf)}</td></tr>`)}</tbody></table></div>
          <div class="d-flex justify-content-end gap-1 mt-2"><button type="button" class="vx-btn sm" data-df-page="${d.page - 1}" ${d.page <= 1 ? "disabled" : ""}>Prev</button>
            <button type="button" class="vx-btn sm" data-df-page="${d.page + 1}" ${d.page >= d.pages ? "disabled" : ""}>Next</button></div>`
          : html`<p class="meta">No term contains “${d.q}”.</p>`}
        <p class="meta mt-2">${d.definition} Rank orders terms by df, then alphabetically.</p>`);
    } catch (err) { mount(slot, errorBlock(err, false)); }
  }

  const offs = [
    on(controls, "change", "input[name=dataset], input[name=range]", (e, input) => {
      if (input.name === "dataset") st.dataset = input.value;
      if (input.name === "range") {
        if (input.value === "custom") { $("[data-custom]", controls).classList.replace("d-none", "d-flex"); $("input[name=from]", controls).focus(); return; }
        st.range = input.value;
      }
      load();
    }),
    on(controls, "submit", "[data-filters]", (e) => {
      e.preventDefault();
      const from = $("input[name=from]", controls).value, to = $("input[name=to]", controls).value;
      if (!isDay(from) || !isDay(to)) { toast("Choose both a start and an end date.", { tone: "info" }); return; }
      if (from > to) { toast("The start date must be on or before the end date.", { tone: "info" }); return; }
      Object.assign(st, { range: "custom", from, to });
      load();
    }),
    on(controls, "click", "[data-refresh]", () => load()),
    on(controls, "click", "[data-clear]", () => { Object.assign(st, { ...DEFAULTS, from: "", to: "" }); load(); }),
    on(body, "click", "[data-retry]", () => load()),
    on(body, "click", "[data-go-benchmark]", () => { st.dataset = "benchmark"; load(); }),
    on(body, "click", "[data-benchmark]", async (e, btn) => {
      setBusy(btn, true);
      try {
        const run = await post("/api/admin/analytics/benchmark", { repetitions: 3 });
        toast(`Benchmark trace collected: ${plural(run.events, "search", "searches")} over ${plural(run.corpus_documents, "document")}.`);
        st.dataset = "benchmark";
        load();
      } catch (err) { setBusy(btn, false); toastError(err); }
    }),
    on(body, "submit", "[data-df-search]", (e, form) => { e.preventDefault(); st.df.q = form.q.value.trim(); st.df.page = 1; loadDf(); }),
    on(body, "click", "[data-df-clear]", () => { st.df.q = ""; st.df.page = 1; loadDf(); }),
    on(body, "click", "[data-df-page]", (e, btn) => { st.df.page = Number(btn.dataset.dfPage); loadDf(); }),
    on(body, "click", "[data-df-sort]", (e, btn) => {
      const key = btn.dataset.dfSort;
      const natural = DF_COLS.find(([k]) => k === key)[2] ? "desc" : "asc";
      st.df.order = st.df.sort === key ? ((st.df.order || natural) === "asc" ? "desc" : "asc") : natural;
      st.df.sort = key; st.df.page = 1; loadDf();
    }),
  ];
  await load();
  return () => offs.forEach((off) => off());
}
