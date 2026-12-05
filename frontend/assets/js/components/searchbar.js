// Search field with single clear control, optional attachment and voice controls.
import { html, $ } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { toast } from "./feedback.js";
import { bindVoice } from "./voice.js";
import { capabilities } from "./intelligence.js";

export function searchbar({ value = "", size = "", attach = false, voice = false, id = "q", label = "Search documents" } = {}) {
  return html`<form class="vx-searchbar ${size}" role="search" data-searchbar novalidate>
    <span class="lead">${icon("search")}</span>
    <label class="visually-hidden" for="${id}">${label}</label>
    <input type="search" id="${id}" name="q" value="${value}" placeholder="Search documents, topics, or your files…" autocomplete="off"
      spellcheck="false" maxlength="300" data-search-input enterkeyhint="search" aria-describedby="${id}-hint">
    <span class="visually-hidden" id="${id}-hint">Press slash to focus search from anywhere.</span>
    <button type="button" class="vx-btn icon quiet" data-clear aria-label="Clear search" ${value ? "" : "hidden"}>${icon("x", "sm")}</button>
    ${attach ? html`<button type="button" class="vx-btn icon quiet" data-attach-label aria-label="Attach files"
        data-bs-title="Attach files">${icon("paperclip")}</button>
        <input type="file" accept=".txt,text/plain" multiple hidden data-attach-input>` : ""}
    ${voice ? html`<button type="button" class="vx-btn icon quiet vx-voice" data-voice aria-disabled="true"
        aria-label="Voice search unavailable" title="Voice search unavailable">${icon("micOff")}</button>` : ""}
    <button type="submit" class="vx-btn primary submit" aria-label="Search">${size === "lg" ? html`<span>Search</span>${icon("arrowUpRight", "sm")}` : icon("arrowRight")}</button>
  </form>`;
}

/** Wire clear/voice behaviour. onSubmit receives the trimmed query. */
export function bindSearchbar(root, { onSubmit, onClear, capabilityRequest } = {}) {
  const form = $("[data-searchbar]", root);
  const input = $("[data-search-input]", form);
  const clear = $("[data-clear]", form);
  const sync = () => { clear.hidden = !input.value; input.removeAttribute("aria-invalid"); };
  input.addEventListener("input", sync);
  clear.addEventListener("click", () => {
    input.value = "";
    sync();
    input.focus();
    onClear?.();
  });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (!q) {
      input.focus();
      input.setAttribute("aria-invalid", "true");
      toast("Type something to search for.", { tone: "info" });
      return;
    }
    input.removeAttribute("aria-invalid");
    onSubmit?.(q);
  });
  const attach = $("[data-attach-label]", form);
  const tooltip = attach && new window.bootstrap.Tooltip(attach, { trigger: "hover focus", placement: "top", container: "body" });
  attach?.addEventListener("click", () => {
    tooltip.hide();
    $("[data-attach-input]", form).click();
  });
  attach?.addEventListener("keydown", (e) => { if (e.key === "Escape") tooltip.hide(); });
  const destroyVoice = $("[data-voice]", form) ? bindVoice(form, input, capabilityRequest || capabilities()) : () => {};
  input.addEventListener("keydown", (e) => { if (e.key === "Escape" && input.value) { e.preventDefault(); clear.click(); } });
  return { form, input, destroy: () => { tooltip?.dispose(); destroyVoice(); } };
}
