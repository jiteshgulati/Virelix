import { html, mount, $, on } from "../../core/dom.js";
import { get, post } from "../../core/api.js";
import { datetime, num } from "../../core/format.js";
import { openModal } from "../../components/feedback.js";
import { loading, pageHead } from "../../components/states.js";

const PATH = "/api/admin/quality";
const METRICS = [
  ["Precision@5", "precision_at_5", "Relevant documents among the first five results."],
  ["Recall@5", "recall_at_5", "Share of known relevant documents found in the first five."],
  ["MRR", "reciprocal_rank", "Average reciprocal rank of the first relevant result."],
];
const labels = { any: "Any term", all: "All terms", phrase: "Exact phrase" };
const metric = (value) => Number.isFinite(value) ? value.toFixed(3) : "—";
const ms = (value) => Number.isFinite(value) ? value.toFixed(3) + " ms" : "—";

function summary(report) {
  return html`<section aria-labelledby="quality-summary">
    <h2 class="section-title mb-3" id="quality-summary">Evaluation results</h2>
    ${report?.review === "provisional" ? html`<p class="vx-quality-note">Judgments are provisional and awaiting independent review.</p>` : ""}
    ${report?.stale ? html`<p class="vx-quality-note">The saved evaluation is stale. Its corpus, settings or dataset have changed.</p>` : ""}
    ${!report ? html`<p class="vx-quality-note">No evaluation data yet. Run an evaluation to measure this corpus.</p>` : ""}
    <div class="vx-figures vx-quality-figures">
      ${METRICS.map(([name, property, explanation]) => html`<div>
        <div class="eyebrow">${name}</div>
        <div class="figure" aria-label="${report ? name : name + " not computed"}">${metric(report?.summary[property])}</div>
        <p class="note">${explanation}</p></div>`)}
      <div><div class="eyebrow">Evaluated queries</div><div class="figure">${report ? num(report.summary.queries) : "—"}</div>
        <p class="note">${report ? `${report.summary.no_relevant} with no known relevant documents` : "Measured in completed runs"}</p></div>
    </div>
  </section>`;
}

function performance(report) {
  const retrieval = report?.retrieval;
  const index = report?.index;
  const figures = report ? [
    ["Indexed median", ms(retrieval.indexed.median_ms)],
    ["Sequential median", ms(retrieval.sequential.median_ms)],
    ["Observed speedup", Number.isFinite(retrieval.median_speedup) ? retrieval.median_speedup.toFixed(2) + "×" : "—"],
    ["Paired samples", num(retrieval.indexed.samples)],
  ] : [];
  return html`<section class="vx-panel vx-panel-pad vx-stack" aria-labelledby="quality-performance">
    <h2 class="section-title" id="quality-performance">Retrieval performance</h2>
    ${report ? html`
      ${report.stale ? html`<p class="vx-quality-note">The saved benchmark is stale.</p>` : ""}
      <div class="vx-figures vx-quality-figures">
        ${figures.map(([label, value]) => html`<div><div class="eyebrow">${label}</div><div class="figure">${value}</div></div>`)}
      </div>
      <p class="meta">Warm in-memory search, including matching, scoring and sorting. These times exclude HTTP and snippets.</p>
      <h3 class="section-title">Index performance</h3>
      <dl class="vx-ledger">
        <div><dt>Shared corpus</dt><dd>${num(index.documents)} documents · ${num(index.tokens)} tokens</dd></div>
        <div><dt>Build from prepared text</dt><dd>${ms(index.build_ms)}</dd></div>
        <div><dt>Serialized index</dt><dd>${num(index.index_bytes)} bytes</dd></div>
        <div><dt>Indexed / sequential P95</dt><dd>${ms(retrieval.indexed.p95_ms)} / ${ms(retrieval.sequential.p95_ms)}</dd></div>
      </dl>
      <div class="vx-row gap-2 flex-wrap">
        <a class="vx-btn sm" href="${PATH}/download/benchmark.json" download>Benchmark report</a>
        <a class="vx-btn sm" href="${PATH}/download/benchmark-samples.csv" download>Latency samples</a>
      </div>` : html`<p class="meta">No retrieval benchmark has been completed.</p>`}
  </section>`;
}

function methodology(state) {
  const report = state.evaluation || state.benchmark;
  return html`<section class="vx-panel vx-panel-pad vx-stack" aria-labelledby="quality-method">
    <h2 class="section-title" id="quality-method">Evaluation methodology</h2>
    <p>Relevance uses a fixed shared corpus and independently drafted judgments. Private files, search history and external providers are excluded.</p>
    <p>Precision always divides by five. Recall and MRR exclude queries with no known relevant documents. MRR uses the complete ranking.</p>
    ${report ? html`<p class="meta">Dataset ${report.dataset_version} · ${num(report.corpus.document_count)} documents · ${state.evaluation ? `${num(state.evaluation.coverage.judged)} judgments · grade ${state.evaluation.threshold}+ counts as relevant` : "No completed relevance run"}</p>` : ""}
    ${state.benchmark ? html`<p class="meta">Benchmark workload · ${state.benchmark.workload.queries} queries · ${state.benchmark.workload.warmups} warm-up rounds · ${state.benchmark.workload.repetitions} measured rounds</p>` : ""}
    ${state.evaluation ? html`<p class="meta">Last successful evaluation · <time datetime="${state.evaluation.executed_at}">${datetime(state.evaluation.executed_at)}</time></p>` : ""}
    ${state.history.length ? html`<details><summary>Evaluation history</summary>
      <ul class="vx-list mt-2">${state.history.map((run) => html`<li>${run.kind === "benchmark" ? "Benchmark" : "Evaluation"}
        <time datetime="${run.executed_at}">${datetime(run.executed_at)}</time></li>`)}</ul></details>` : ""}
  </section>`;
}

export default function quality(root, ctx) {
  root.classList.add("wide");
  mount(root, html`${pageHead({ eyebrow: "Administration", title: "Search quality",
    lede: "Measure how well search finds relevant documents and how quickly it retrieves them." })}
    <div class="vx-row gap-2 flex-wrap vx-quality-actions">
      <button type="button" class="vx-btn primary" data-quality-run="evaluation" disabled>Run evaluation</button>
      <button type="button" class="vx-btn" data-quality-run="benchmark" disabled>Run benchmark</button>
      <button type="button" class="vx-btn quiet" data-quality-refresh>Refresh results</button>
    </div>
    <p class="vx-quality-status meta" data-quality-status role="status">Loading Search Quality…</p>
    <div data-quality-content class="vx-stack-lg">${loading(3)}</div>
    <div data-quality-results class="mt-4" hidden></div>`);
  const scope = new AbortController();
  const content = $("[data-quality-content]", root);
  const status = $("[data-quality-status]", root);
  const results = $("[data-quality-results]", root);
  let currentReport = null;
  let timer;
  let inFlight = false;
  let busy = false;
  let rows = [];
  let mode = "";
  let sort = "original";

  function drawRows() {
    const sorted = rows.filter((row) => !mode || row.mode === mode);
    if (sort !== "original") sorted.sort((a, b) => (a[sort] ?? 2) - (b[sort] ?? 2) || a.id.localeCompare(b.id));
    mount($("tbody", results), sorted.length ? html`${sorted.map((row) => html`<tr>
      <th scope="row"><button type="button" class="vx-btn quiet sm vx-quality-query" data-inspect-query="${row.id}">${row.text}</button></th>
      <td>${labels[row.mode] || row.mode}</td><td class="num">${num(row.relevant)}</td><td class="num">${num(row.returned)}</td>
      <td class="num">${metric(row.precision_at_5)}</td><td class="num">${metric(row.recall_at_5)}</td>
      <td class="num">${metric(row.reciprocal_rank)}</td></tr>`)}` : html`<tr><td colspan="7">No queries match this mode.</td></tr>`);
  }

  function drawResults() {
    mount(results, html`<section class="vx-panel vx-panel-pad vx-stack" aria-labelledby="quality-queries">
      <h2 class="section-title" id="quality-queries">Per-query results</h2>
      <div class="vx-row gap-3 flex-wrap">
        <label class="meta">Matching mode <select class="vx-input" data-quality-mode>
          <option value="">All modes</option>${Object.entries(labels).map(([key, label]) => html`<option value="${key}">${label}</option>`)}</select></label>
        <label class="meta">Sort by <select class="vx-input" data-quality-sort>
          <option value="original">Dataset order</option><option value="precision_at_5">Lowest precision first</option>
          <option value="recall_at_5">Lowest recall first</option><option value="reciprocal_rank">Lowest reciprocal rank first</option></select></label>
        <a class="vx-btn sm" href="${PATH}/download/per-query.csv" download>Download CSV</a>
        <a class="vx-btn sm quiet" href="${PATH}/download/evaluation.json" download>Evaluation report</a>
      </div>
      <div class="vx-table-wrap" role="region" aria-label="Per-query evaluation results" tabindex="0">
        <table class="vx-table vx-quality-table"><caption class="visually-hidden">Evaluation results by query</caption>
          <thead><tr><th scope="col">Query</th><th scope="col">Matching mode</th><th scope="col" class="num">Relevant</th>
            <th scope="col" class="num">Returned</th><th scope="col" class="num">Precision@5</th><th scope="col" class="num">Recall@5</th>
            <th scope="col" class="num">Reciprocal rank</th></tr></thead><tbody></tbody></table></div>
    </section>`);
    $("[data-quality-mode]", results).value = mode;
    $("[data-quality-sort]", results).value = sort;
    drawRows();
    results.hidden = false;
  }

  async function refresh() {
    if (inFlight || scope.signal.aborted) return;
    inFlight = true;
    clearTimeout(timer);
    try {
      const state = await get(PATH, { signal: scope.signal });
      if (scope.signal.aborted) return;
      status.textContent = state.running ? (state.running === "benchmark" ? "Benchmark running…" : "Evaluation running…")
        : state.last_failure || state.reason || (state.evaluation ? "Completed reports are available." : "");
      root.querySelectorAll("[data-quality-run]").forEach((button) => { button.disabled = !state.can_run || !!state.running || busy; });
      mount(content, html`${summary(state.evaluation)}${performance(state.benchmark)}${methodology(state)}`);
      if (state.evaluation?.id && state.evaluation.id !== currentReport) {
        const data = await get(PATH + "/results/evaluation", { signal: scope.signal });
        if (scope.signal.aborted) return;
        currentReport = data.id;
        rows = data.queries;
        drawResults();
      }
      if (state.running) timer = setTimeout(refresh, 900);
    } catch (error) {
      if (!scope.signal.aborted) status.textContent = error.message || "Search Quality could not be loaded.";
    } finally { inFlight = false; }
  }

  const listen = (type, selector, handler) => ctx.onCleanup(on(root, type, selector, handler));
  listen("change", "[data-quality-mode], [data-quality-sort]", (event, select) => {
    if (select.hasAttribute("data-quality-mode")) mode = select.value;
    else sort = select.value;
    drawRows();
  });
  listen("click", "[data-inspect-query]", (event, button) => {
    const row = rows.find((item) => item.id === button.dataset.inspectQuery);
    if (!row) return;
    openModal({ title: row.text, size: "modal-lg modal-dialog-scrollable", animate: false, body: html`<div class="vx-stack">
      <p><strong>Information need</strong> ${row.intent}</p><p>${row.rationale}</p>
      <p class="meta">First relevant result · ${row.first_relevant_rank === null ? "None retrieved" : `Rank ${row.first_relevant_rank}`}</p>
      ${row.ranked.length ? html`<div class="vx-table-wrap" role="region" aria-label="Ranked documents" tabindex="0">
        <table class="vx-table vx-quality-ranked"><caption class="visually-hidden">Ranked documents and judgments</caption>
          <thead><tr><th scope="col">Rank</th><th scope="col">Document</th><th scope="col">Score</th><th scope="col">Grade</th></tr></thead>
          <tbody>${row.ranked.map((doc, i) => html`<tr><td>${i + 1}</td><th scope="row">${doc.title}</th><td>${doc.score}</td><td>${doc.grade}</td></tr>`)}</tbody></table></div>`
        : html`<p>No documents were returned for this query.</p>`}
      ${row.judgments?.some((doc) => !row.ranked.some((hit) => hit.id === doc.id)) ? html`<details><summary>Judged documents outside the ranking</summary>
        <ul>${row.judgments.filter((doc) => !row.ranked.some((hit) => hit.id === doc.id)).map((doc) =>
          html`<li>${doc.title} · Grade ${doc.grade}</li>`)}</ul></details>` : ""}
    </div>` });
  });
  listen("click", "[data-quality-refresh]", refresh);
  listen("click", "[data-quality-run]", async (event, button) => {
    if (busy || inFlight) return;
    busy = true;
    root.querySelectorAll("[data-quality-run]").forEach((item) => { item.disabled = true; });
    status.textContent = "Starting…";
    try {
      await post(PATH + "/" + button.dataset.qualityRun, {}, { signal: scope.signal });
    } catch (error) {
      if (!scope.signal.aborted) {
        status.textContent = error.message;
        root.querySelectorAll("[data-quality-run]").forEach((item) => { item.disabled = false; });
      }
      return;
    } finally { busy = false; }
    refresh();
  });
  ctx.onCleanup(() => { scope.abort(); clearTimeout(timer); });
  refresh();
}
