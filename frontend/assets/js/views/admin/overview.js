import { html, mount, $ } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { get } from "../../core/api.js";
import { session } from "../../core/store.js";
import { num, bytes, datetime, plural } from "../../core/format.js";
import { errorBlock, loading, pageHead } from "../../components/states.js";

export const indexStateBadge = (state) => ({
  current: html`<span class="vx-badge ok"><span class="pip"></span>Current</span>`,
  stale: html`<span class="vx-badge warn"><span class="pip"></span>Out of date</span>`,
  unavailable: html`<span class="vx-badge danger"><span class="pip"></span>Unavailable</span>`,
}[state] || html`<span class="vx-badge">${state}</span>`);

export default async function overview(root, ctx) {
  const owner = session.user.role === "owner";
  mount(root, html`${pageHead({ eyebrow: "Administration", title: "Overview", lede: "Live status of the shared corpus, search index and accounts." })}
    <div data-body>${loading(6)}</div>`);
  const body = $("[data-body]", root);
  const load = async () => {
    let d;
    try { d = await get("/api/admin/overview"); } catch (err) { mount(body, errorBlock(err)); $("[data-retry]", body)?.addEventListener("click", load); return; }
    if (!ctx.isCurrent()) return;
    const c = d.corpus.counts;
    const s = d.index.stats;
    mount(body, html`<div class="vx-stack-lg">
      ${d.corpus.error ? html`<div class="vx-notice danger">${icon("alert")}<div><strong>Corpus folder problem.</strong> ${d.corpus.error}</div></div>` : ""}
      <div class="vx-admin-top">
      <section class="vx-index-hero" aria-labelledby="overview-index-title">
        <div class="vx-index-hero-head"><span class="eyebrow">Index status</span>${indexStateBadge(d.index.state)}</div>
        <h2 id="overview-index-title" class="visually-hidden">Document index status</h2>
        <dl class="vx-index-hero-stats">
          <div><dt>Indexed documents</dt><dd class="figure">${num(s?.documents)}</dd></div>
          <div><dt>Vocabulary terms</dt><dd class="figure">${num(s?.vocabulary_size)}</dd></div>
          <div><dt>Postings</dt><dd class="figure">${num(s?.postings)}</dd></div>
        </dl>
        <div class="vx-index-hero-foot"><p class="meta">${s ? html`Last built ${datetime(s.built_at)}` : "No shared index build is available."}</p>
          <a class="vx-btn sm" href="/admin/index">${icon("index", "sm")} Index management</a></div>
      </section>
      <div class="vx-figures">
        <div><div class="eyebrow">Shared documents</div><div class="figure">${num(c.loaded)}</div><div class="note">loaded of ${num(c.discovered)} files found · ${bytes(c.total_bytes)}</div></div>
        <div><div class="eyebrow">Skipped files</div><div class="figure">${num(c.skipped)}</div><div class="note">${c.skipped ? Object.entries(c.skipped_by_reason).map(([k, v]) => `${v} ${k.replace("_", " ")}`).join(", ") : "Every file loaded cleanly"}</div></div>
        <div><div class="eyebrow">Vocabulary</div><div class="figure">${s ? num(s.vocabulary_size) : "—"}</div><div class="note">${s ? `distinct terms · ${num(s.total_tokens)} tokens` : "Index unavailable"}</div></div>
        <div><div class="eyebrow">Accounts</div><div class="figure">${num(d.users.total)}</div><div class="note">${num(d.users.by_role.admin)} admin · ${num(d.users.by_status.suspended)} suspended · ${num(d.users.by_status.unverified)} unverified</div></div>
      </div>
      </div>
      <div class="vx-split">
        <section class="vx-panel"><div class="vx-panel-head"><h2 class="section-title">Document index</h2>${indexStateBadge(d.index.state)}</div>
          <div class="vx-panel-body"><dl class="vx-ledger">
            <div><dt>State</dt><dd>${{ current: "Built from the current corpus", stale: "Last rebuild failed; the previous index is in use", unavailable: "Not available" }[d.index.state]}</dd></div>
            <div><dt>Indexed documents</dt><dd class="tabular">${s ? num(s.documents) : "—"} of ${num(d.index.corpus_documents)}</dd></div>
            <div><dt>Postings</dt><dd class="tabular">${s ? num(s.postings) : "—"}</dd></div>
            <div><dt>Last built</dt><dd>${s ? `${datetime(s.built_at)} · ${s.build_ms} ms` : "—"}</dd></div>
            <div><dt>Ranking</dt><dd>${d.index.retrieval_enabled ? "Term frequency (sum of query-term occurrences)" : "Unavailable until the index is built"}</dd></div>
          </dl><a class="vx-btn mt-3" href="/admin/index">${icon("index", "sm")} Manage index</a></div></section>
        <section class="vx-panel"><div class="vx-panel-head"><h2 class="section-title">Search activity</h2>${d.search.available ? html`<span class="meta">usage · all time</span>` : ""}</div>
          <div class="vx-panel-body">${!d.search.available
            ? html`<p class="meta">Search analytics needs pandas and matplotlib on the server (<span class="mono">python -m pip install -r requirements.txt</span>).</p>`
            : html`<dl class="vx-ledger">
              <div><dt>Recorded searches</dt><dd class="tabular">${num(d.search.searches)} <span class="meta">${d.search.collection_enabled ? "· collection on" : "· collection off"}</span></dd></div>
              <div><dt>Mean response</dt><dd class="tabular">${d.search.mean_latency_ms === null ? "—" : `${d.search.mean_latency_ms.toFixed(2)} ms`}</dd></div>
              <div><dt>No-result searches</dt><dd class="tabular">${d.search.zero_result_rate === null ? "—" : `${(d.search.zero_result_rate * 100).toFixed(1)}%`}</dd></div>
              <div><dt>Benchmark trace</dt><dd class="tabular">${plural(d.search.benchmark_events, "search", "searches")}</dd></div>
            </dl>`}
            <a class="vx-btn mt-3" href="/admin/analytics">${icon("chart", "sm")} Open search analytics</a></div></section>
      </div>
      <div class="vx-split">
        <section class="vx-panel"><div class="vx-panel-head"><h2 class="section-title">Corpus health</h2></div>
          <div class="vx-panel-body vx-stack">
            ${d.corpus.skipped.length ? html`<ul class="vx-list mx-0">${d.corpus.skipped.slice(0, 6).map((f) => html`<li class="px-0"><div class="grow"><div class="mono">${f.filename}</div><div class="sub">${f.reason.replace("_", " ")}${f.detail ? ` · ${f.detail}` : ""}</div></div></li>`)}</ul>`
              : html`<div class="vx-notice ok">${icon("check")}<div>No skipped files. ${d.corpus.warnings.length ? plural(d.corpus.warnings.length, "file") + " decoded with warnings." : "No encoding warnings."}</div></div>`}
            <p class="meta">Loaded ${datetime(d.corpus.loaded_at)} from the corpus folder. ${plural(d.corpus.categories.length, "subject")} in metadata.</p>
          </div></section>
      </div>
      <section aria-labelledby="sc-h"><h2 class="eyebrow mb-3" id="sc-h">Workspaces</h2><div class="vx-shortcuts">
        ${[["/admin/documents", "folder", "Global documents", "Upload, preview and remove shared .txt files."],
           ["/admin/index", "index", "Index management", "Inspect vocabulary and postings; rebuild."],
           ["/admin/users", "users", "Users", "Find accounts, suspend or reactivate members."],
           ["/admin/analytics", "chart", "Search analytics", "Query volume, top terms, response times and document frequency."],
           ["/admin/quality", "target", "Search quality", "Retrieval evaluation. No evaluation data yet."],
           ["/admin/system", "monitor", "System", "Process, storage and email status."],
           ...(owner ? [["/owner/admins", "key", "Admin management", "Invite and remove Admins."]] : [])]
          .map(([href, ic, t, dsc]) => html`<a class="vx-shortcut" href="${href}">${icon(ic)}<div><div class="t">${t}</div><div class="d">${dsc}</div></div></a>`)}
      </div></section>
    </div>`);
  };
  await load();
}
