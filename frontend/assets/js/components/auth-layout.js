import { html, mount } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { wordmark } from "./shell.js";
import { mountArtwork } from "./artwork.js";
import { mountSilk } from "./virelix-silk.js";
import { authAppearance, bindAuthAppearance } from "./appearance.js";

export function authLayout(root, ctx, content) {
  mount(root, html`<div class="vx-auth">
    <aside class="vx-auth-aside" aria-label="About Virelix" data-silk-host>
      <canvas class="vx-artwork" aria-hidden="true"></canvas>
      <div class="vx-auth-brand" data-silk-avoid>${wordmark("auth", "/login")}</div>
      <div class="vx-auth-intro" data-silk-clear data-silk-avoid>
        <span class="eyebrow">A document search workspace</span>
        <p class="vx-auth-headline">Every word.<br><span>Every connection.</span></p>
        <p class="vx-auth-description">Search the shared corpus and your private files. Understand exactly why each document matches.</p>
      </div>
      <span class="vx-auth-note" data-silk-avoid>Private by default</span>
    </aside>
    <main class="vx-auth-main" id="main" tabindex="-1">
      ${authAppearance()}
      <div class="vx-auth-card">
        ${content}
      </div>
      <footer class="vx-auth-footer"><span>Shared corpus · Private files</span><span><a href="/privacy">Privacy Policy</a> · <a href="/terms">Terms of Service</a></span></footer>
    </main>
  </div>`);
  ctx.onCleanup(bindAuthAppearance(root));
  ctx.onCleanup(mountArtwork(root.querySelector(".vx-auth-aside canvas"), mountSilk, {
    colorVar: "--vx-inv-ink3", labelVar: "--vx-inv-ink",
  }));
  return root.querySelector(".vx-auth-card");
}

export function passwordField({ id, name, label, autocomplete, hint = "", describedby = "", placeholder = "" }) {
  return html`<div class="vx-field">
    <label class="vx-label" for="${id}">${label}</label>
    <div class="vx-input-wrap">
      <input class="vx-input" type="password" id="${id}" name="${name}" autocomplete="${autocomplete}" required
        aria-describedby="${id}-err ${hint ? `${id}-hint` : ""} ${describedby}" maxlength="128" placeholder="${placeholder}">
      <button type="button" class="vx-btn icon sm quiet vx-reveal" data-reveal="${id}" aria-label="Show password" aria-pressed="false">${icon("eye", "sm")}</button>
    </div>
    ${hint ? html`<div class="vx-hint" id="${id}-hint">${hint}</div>` : ""}
    <div class="vx-error" id="${id}-err" data-error-for="${name}" role="alert"></div>
  </div>`;
}

export function bindReveal(root) {
  root.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-reveal]");
    if (!btn) return;
    const input = root.querySelector(`#${btn.dataset.reveal}`);
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    btn.setAttribute("aria-pressed", String(show));
    btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
    mount(btn, icon(show ? "eyeOff" : "eye", "sm"));
  });
}

export function textField({ id, name, label, type = "text", autocomplete = "", value = "", hint = "", maxlength = 254, placeholder = "" }) {
  return html`<div class="vx-field">
    <label class="vx-label" for="${id}">${label}</label>
    <input class="vx-input" type="${type}" id="${id}" name="${name}" autocomplete="${autocomplete}" value="${value}" required maxlength="${maxlength}" placeholder="${placeholder}"
      aria-describedby="${id}-err ${hint ? `${id}-hint` : ""}">
    ${hint ? html`<div class="vx-hint" id="${id}-hint">${hint}</div>` : ""}
    <div class="vx-error" id="${id}-err" data-error-for="${name}" role="alert"></div>
  </div>`;
}

export function safeNext(value) {
  if (!value || !value.startsWith("/") || /[\\\u0000-\u0020]/.test(value)) return "/";
  const target = new URL(value, location.origin);
  if (target.origin !== location.origin || target.pathname.startsWith("/api/")) return "/";
  return target.pathname + target.search + target.hash;
}

export function authToken(ctx) {
  return new URLSearchParams(location.hash.slice(1)).get("token") || ctx.query.get("token") || "";
}

export function strength(pw) {
  if (!pw) return 0;
  let s = 0;
  if (pw.length >= 10) s++;
  if (pw.length >= 14) s++;
  if (/[A-Za-z]/.test(pw) && /\d/.test(pw)) s++;
  if (/[^A-Za-z0-9]/.test(pw) || /[a-z]/.test(pw) && /[A-Z]/.test(pw)) s++;
  return pw.length < 10 ? Math.min(s, 1) : s;
}
