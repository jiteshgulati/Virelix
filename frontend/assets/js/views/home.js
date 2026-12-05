import { html, mount, $, on } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { get, del, qs } from "../core/api.js";
import { relative, bytes, num } from "../core/format.js";
import { wordmark } from "../components/shell.js";
import { mountArtwork } from "../components/artwork.js";
import { mountSilk } from "../components/virelix-silk.js";
import { capabilities } from "../components/intelligence.js";
import { searchbar, bindSearchbar } from "../components/searchbar.js";
import { uploadAttachment } from "../components/workspace.js";
import { toast, toastError } from "../components/feedback.js";

export default async function home(root, ctx) {
  root.className = "vx-home";
  mount(root, html`
    <section class="vx-hero" data-silk-host aria-labelledby="home-title">
      <div class="vx-hero-backdrop" aria-hidden="true"><canvas class="vx-artwork" aria-hidden="true"></canvas></div>
      <div class="vx-hero-brand" data-silk-avoid>${wordmark("hero", "")}</div>
      <div class="vx-hero-center">
        <div class="vx-hero-content" data-silk-clear>
          <h1 id="home-title" data-silk-avoid>Find what matters.<br><span>Go deeper.</span></h1>
          <p data-silk-avoid>Search the shared corpus and your private files.</p>
          <div class="vx-hero-search" data-silk-avoid>
            ${searchbar({ size: "lg", attach: true, voice: true, id: "home-q", label: "Search Virelix" })}
            <div class="vx-chips vx-home-chips" data-attachments aria-live="polite"></div>
            <div class="vx-search-caption">
              <span>Plain-text documents · Private attachments</span>
              <a href="/help#search">Ranked by term frequency</a>
            </div>
          </div>
        </div>
      </div>
    </section>
    <div class="vx-home-inner">
      <section aria-labelledby="workspace-title" class="vx-home-workspace">
        <h2 id="workspace-title">Your research workspace</h2>
        <nav class="vx-entries" aria-label="Ways to work">
          <a class="vx-entry inverted" href="/files">
            <span class="entry-icons">${icon("paperclip", "lg")}${icon("arrowRight", "sm")}</span>
            <span class="entry-copy"><span class="name">Search your files</span><span class="desc">Bring your own text documents. Find the passages that matter.</span></span>
          </a>
          <a class="vx-entry" href="/collections">
            <span class="entry-icons">${icon("stack", "lg")}${icon("arrowRight", "sm")}</span>
            <span class="entry-copy"><span class="name">Collections</span><span class="desc">Organize saved documents into your own reading lists.</span></span>
          </a>
          <div class="vx-entry entry-pair">
            <a href="/answers">
              <span class="entry-icons">${icon("sparkle", "lg")} <span class="vx-stamp" data-ai-off hidden>Unavailable</span></span>
              <span class="entry-copy"><span class="name">AI Answers</span><span class="desc">Generated answers with sources.</span></span>
            </a>
            <a class="entry-secondary" href="/research">${icon("compass", "sm")} Research Mode <span class="meta" data-research-off hidden>· Unavailable</span></a>
          </div>
        </nav>
      </section>
      <div class="vx-home-foot">
        <section aria-labelledby="recent-h">
          <div class="vx-home-section-head"><h2 id="recent-h">Recent searches</h2><a class="meta" href="/history">All history</a></div>
          <div data-recent><div class="vx-skeleton vx-skel-line w-75 mt-3"></div><div class="vx-skeleton vx-skel-line w-50"></div></div>
        </section>
        <section aria-labelledby="corpus-h">
          <div class="vx-home-section-head"><h2 id="corpus-h">In the corpus</h2></div>
          <div data-corpus></div>
        </section>
      </div>
    </div>`);

  ctx.onCleanup(mountArtwork($("canvas", root), mountSilk, { colorVar: "--vx-ink", labelVar: "--vx-ink2" }));
  const capabilityRequest = capabilities().catch(() => ({}));
  capabilityRequest.then((flags) => {
    if (!ctx.isCurrent()) return;
    $("[data-ai-off]", root).hidden = Boolean(flags.answers);
    $("[data-research-off]", root).hidden = Boolean(flags.research);
  });
  const { destroy } = bindSearchbar(root, { capabilityRequest, onSubmit: (q) => ctx.navigate(`/search${qs({ q })}`) });
  ctx.onCleanup(destroy);

  const chips = $("[data-attachments]", root);
  const renderAttachments = (items) => {
    if (!ctx.isCurrent()) return;
    mount(chips, items.length ? html`${items.map((a) => html`<span class="vx-chip">${icon("paperclip", "sm")}
      <span class="label" title="${a.filename}">${a.filename}</span><span class="meta">${bytes(a.size_bytes)}</span>
      <button type="button" data-remove-att="${a.id}" aria-label="Remove ${a.filename}">${icon("x", "sm")}</button></span>`)}
      <span class="meta">Private · included in your searches</span>` : "");
  };
  const loadAttachments = async () => {
    try { renderAttachments((await get("/api/attachments")).items); } catch { /* non-critical */ }
  };
  $("[data-attach-input]", root).addEventListener("change", async (e) => {
    const files = Array.from(e.target.files || []);
    e.target.value = "";
    for (const file of files) {
      try {
        await uploadAttachment(file);
        toast(html`Attached <strong>${file.name}</strong> privately.`);
      } catch (err) { toastError(err); }
    }
    loadAttachments();
  });
  const off = on(root, "click", "[data-remove-att]", async (e, btn) => {
    try { await del(`/api/attachments/${btn.dataset.removeAtt}`); toast("Attachment removed.", { tone: "info" }); loadAttachments(); }
    catch (err) { toastError(err); }
  });

  ctx.onCleanup(off);
  loadAttachments();

  const [hist, facets] = await Promise.allSettled([get("/api/history"), get("/api/search/facets")]);
  if (!ctx.isCurrent()) return;
  const recent = hist.status === "fulfilled" ? hist.value.items.slice(0, 2) : [];
  mount($("[data-recent]", root), hist.status === "rejected"
    ? html`<p class="meta mt-3">History couldn't be loaded.</p>`
    : recent.length ? html`<ul class="vx-recent">${recent.map((h) => html`<li><a href="/search${qs({ q: h.query, mode: h.mode })}">
        ${icon("history", "sm")}<span class="q">${h.query}</span><span class="meta tabular">${relative(h.at)}</span>${icon("arrowRight", "sm")}</a></li>`)}</ul>`
      : html`<p class="meta mt-3">${hist.value.recording ? "Searches you run will appear here." : "History recording is off in Privacy settings."}</p>`);
  if (facets.status === "fulfilled") {
    const f = facets.value;
    const corpus = f.sources.find((s) => s.id === "corpus");
    mount($("[data-corpus]", root), html`<div class="vx-corpus-count"><span class="figure">${num(corpus.count)}</span>
      <span>Shared documents<br>across ${num(f.categories.length)} subjects</span></div>
      ${f.categories.length ? html`<details class="vx-subjects"><summary>Browse subjects</summary>
        <div class="vx-chips mt-2">${f.categories.map((c) => html`<a class="vx-badge text-decoration-none" href="/search${qs({ q: c.name, mode: "any", categories: c.name })}">${c.name} <span class="mono">${num(c.count)}</span></a>`)}</div></details>` : ""}`);
  } else {
    mount($("[data-corpus]", root), html`<p class="meta mt-3">Corpus details couldn't be loaded.</p>`);
  }
}
