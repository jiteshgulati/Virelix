import { html, mount, $, on } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { get, del, qs } from "../core/api.js";
import { bytes, relative, num, plural, date } from "../core/format.js";
import { confirmDialog, toast, toastError } from "../components/feedback.js";
import { searchbar, bindSearchbar } from "../components/searchbar.js";
import { uploadAttachment } from "../components/workspace.js";
import { empty, errorBlock, loadingList, pageHead } from "../components/states.js";

export default async function files(root, ctx) {
  mount(root, html`${pageHead({ eyebrow: "Search your files", title: "Your files", lede: "Attach plain-text files to explore them privately. They're searchable only by you and never join the shared corpus.",
    actions: html`<button type="button" class="vx-btn primary" data-upload-button>${icon("upload", "sm")} Upload .txt</button>
      <button type="button" class="vx-btn danger" data-clear disabled>${icon("trash", "sm")} Clear attachments</button>` })}
    <div class="vx-stack-lg">
      <div class="vx-private-cards">
        <label class="vx-dropzone" data-drop>
          ${icon("upload", "lg")}<strong>Choose .txt files</strong><span class="meta">or drop them here</span>
          <span class="meta" data-limits></span>
          <input type="file" accept=".txt,text/plain" multiple class="visually-hidden" data-input>
        </label>
        <section class="vx-private-note" aria-labelledby="private-title">
          ${icon("lock", "lg")}<div><h2 class="section-title" id="private-title">Private by design</h2>
          <p>Only you can search these files. Attachments expire automatically and cannot be saved to collections.</p></div>
        </section>
      </div>
      <section aria-labelledby="att-h" class="vx-stack">
        <div class="vx-attachment-tools"><h2 class="section-title" id="att-h">Attached files</h2>
          ${searchbar({ id: "files-q", label: "Search your attachments" })}</div>
        <div data-list>${loadingList(2)}</div>
      </section>
    </div>`);
  const list = $("[data-list]", root);
  const clearBtn = $("[data-clear]", root);
  const drop = $("[data-drop]", root);
  const fileInput = $("[data-input]", root);
  let limits = null;
  let items = [];

  bindSearchbar(root, { onSubmit: (q) => ctx.navigate(`/search${qs({ q, sources: "attachments", mode: "any" })}`) });

  const render = () => {
    clearBtn.disabled = !items.length;
    if (limits) {
      mount($("[data-limits]", root), html`${bytes(limits.max_bytes)} per file · ${num(items.length)} of ${num(limits.max_files)} attached · Kept for ${num(limits.ttl_hours)} hours`);
    }
    mount(list, items.length ? html`<div class="vx-panel"><div class="vx-table-wrap"><table class="vx-table">
      <caption class="visually-hidden">Private attachments</caption>
      <thead><tr><th scope="col">File</th><th scope="col" class="num">Size</th><th scope="col">Added</th><th scope="col">Expires</th><th scope="col"><span class="visually-hidden">Actions</span></th></tr></thead>
      <tbody>${items.map((a) => html`<tr>
        <td><a class="row-title" href="/attachments/${a.id}${qs({ from: "/files" })}">${a.title}</a>
          <div class="meta"><span class="mono">${a.filename} · ${plural(a.words, "word")}</span>
          ${a.warnings?.length ? html` <span class="vx-badge warn" title="${a.warnings.join(" ")}">Encoding note</span>` : ""}</div></td>
        <td class="num">${bytes(a.size_bytes)}</td><td class="meta">${date(a.uploaded_at)}</td><td class="meta">${relative(a.expires_at)}</td>
        <td class="actions"><a class="vx-btn sm quiet" href="/attachments/${a.id}${qs({ from: "/files" })}">${icon("eye", "sm")} View</a>
          <button type="button" class="vx-btn icon sm quiet" data-remove="${a.id}" data-name="${a.filename}" aria-label="Remove ${a.filename}">${icon("trash", "sm")}</button></td></tr>`)}</tbody>
    </table></div></div>`
      : empty({ glyph: "⎘", title: "No files attached", body: "Attach a .txt file to search it alongside the shared corpus. PDF, Word and image parsing aren't supported." }));
  };

  const load = async () => {
    try {
      const d = await get("/api/attachments");
      if (!ctx.isCurrent()) return;
      items = d.items; limits = d.limits; render();
    }
    catch (err) { mount(list, errorBlock(err)); $("[data-retry]", list)?.addEventListener("click", load); }
  };

  const handleFiles = async (fileList) => {
    const chosen = Array.from(fileList || []);
    for (const file of chosen) {
      if (!/\.txt$/i.test(file.name)) { toast(html`<strong>${file.name}</strong> isn't a .txt file. Only plain text is supported.`, { tone: "danger" }); continue; }
      if (limits && file.size > limits.max_bytes) { toast(html`<strong>${file.name}</strong> is larger than ${bytes(limits.max_bytes)}.`, { tone: "danger" }); continue; }
      try { await uploadAttachment(file); toast(html`Attached <strong>${file.name}</strong>.`); }
      catch (err) { toastError(err); }
    }
    await load();
  };

  $("[data-upload-button]", root).addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => { handleFiles(fileInput.files); fileInput.value = ""; });
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("drag")));
  drop.addEventListener("drop", (e) => { e.preventDefault(); handleFiles(e.dataTransfer.files); });

  const off = on(list, "click", "[data-remove]", async (e, btn) => {
    if (!(await confirmDialog({ title: "Remove attachment?", message: `“${btn.dataset.name}” will be deleted from your private files.`, confirmLabel: "Remove" }))) return;
    try { await del(`/api/attachments/${btn.dataset.remove}`); toast("Attachment removed.", { tone: "info" }); load(); } catch (err) { toastError(err); }
  });
  clearBtn.addEventListener("click", async () => {
    if (!(await confirmDialog({ title: "Clear all attachments?", message: `${plural(items.length, "file")} will be deleted from your private files.`, confirmLabel: "Clear attachments" }))) return;
    try { const r = await del("/api/attachments"); toast(`Removed ${plural(r.removed, "file")}.`, { tone: "info" }); load(); } catch (err) { toastError(err); }
  });
  await load();
  return off;
}
