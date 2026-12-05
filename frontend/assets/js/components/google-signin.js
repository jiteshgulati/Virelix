import { post } from "../core/api.js";
import { html, initials, $ } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { applyPrefs, prefersReducedMotion } from "../core/prefs.js";
import { session } from "../core/store.js";
import { bindReveal, passwordField, textField } from "./auth-layout.js";
import { clearFieldErrors, formError, openModal, setBusy, showFieldErrors } from "./feedback.js";

let library;
let documentAttempt;
let credentialHandler;

function loadGoogle() {
  if (!library) {
    library = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://accounts.google.com/gsi/client";
      script.async = true;
      script.nonce = document.querySelector('script[src="/assets/js/main.js"]')?.nonce || "";
      const fail = () => {
        clearTimeout(timeout);
        script.remove();
        reject(new Error("Google sign-in is temporarily unavailable. Try again or use your password."));
      };
      const timeout = setTimeout(fail, 10000);
      script.onload = () => {
        clearTimeout(timeout);
        const api = window.google?.accounts?.id;
        if (api) resolve(api);
        else fail();
      };
      script.onerror = fail;
      document.head.appendChild(script);
    }).catch((err) => { library = null; throw err; });
  }
  return library;
}

function googleAttempt(intent) {
  if (!documentAttempt) {
    const requestedAt = performance.now();
    documentAttempt = Promise.all([loadGoogle(), post("/api/auth/google/challenge", { intent })])
      .then(([api, challenge]) => {
        const attempt = {
          api, intent, widths: challenge.button_widths,
          deadline: requestedAt + challenge.expires_in * 1000, submitted: false,
        };
        api.initialize({
          client_id: challenge.client_id, nonce: challenge.nonce, ux_mode: "popup",
          use_fedcm_for_button: true, callback: (result) => credentialHandler?.(attempt, result),
        });
        return attempt;
      });
  }
  return documentAttempt;
}

export function googleButton({ divider = true } = {}) {
  if (!session.googleAuth) {
    return session.googleAuthRequested ? html`<p class="meta">Google sign-in is temporarily unavailable.</p>` : "";
  }
  return html`<div class="vx-google" data-google>
    ${divider ? html`<div class="vx-google-divider" aria-hidden="true">or</div>` : ""}
    <div data-google-button class="vx-google-button"></div>
    <p data-google-message role="status" class="meta" hidden></p>
    <button type="button" data-google-retry class="vx-btn sm quiet" hidden>Try Google again</button>
  </div>`;
}

export function acceptSession(user) {
  session.set({ user, unread: user.unread_notifications || 0 });
  applyPrefs(user.prefs);
}

export function verificationPending(ctx, response, { google = false, next = "" } = {}) {
  try { sessionStorage.setItem("vx-verification-result", response.verification?.status || ""); } catch { /* private mode */ }
  const query = new URLSearchParams({ email: response.email });
  if (google) query.set("google", "1");
  if (next) query.set("next", next);
  ctx.navigate(`/verify-pending?${query}`, { replace: true });
}

async function finishOnboarding({ google_step: step, ticket, email, name }, ctx) {
  const linking = step === "link";
  const result = await openModal({
    title: linking ? "Connect your account" : "Create your account",
    size: "vx-google-dialog modal-dialog-scrollable",
    animate: !prefersReducedMotion(),
    body: html`<form id="vx-google-onboarding" class="vx-google-onboarding">
      <p class="vx-google-description" id="vx-google-description">${linking
        ? "A Virelix account already uses this email. Confirm your password once to connect Google."
        : "Continue with your Google account."}</p>
      <div data-form-error hidden></div>
      <div class="vx-google-profile">
        <div class="vx-google-identity">
          <span class="vx-avatar" aria-hidden="true">${initials(name || email)}</span>
          <div>
            ${linking && name ? html`<strong>${name}</strong>` : ""}
            <span class="vx-google-provider">${icon("check", "sm")} Google account</span>
          </div>
        </div>
        ${linking ? "" : textField({ id: "google-name", name: "name", label: "Full name", value: name,
          autocomplete: "name", maxlength: 80, hint: "Your name can be changed anytime in Account Settings." })}
        <div class="vx-field">
          <label class="vx-label" for="google-email">Email</label>
          <input class="vx-input" id="google-email" type="email" value="${email}" readonly
            autocomplete="${linking ? "username" : "off"}">
        </div>
      </div>
      ${linking ? html`<div class="vx-google-password">
        ${passwordField({ id: "google-link-password", name: "password", label: "Virelix password", autocomplete: "current-password" })}
        <a href="/forgot-password" target="_blank" rel="noopener">Forgot password?</a>
      </div>` : html`<label class="vx-check">
        <input type="checkbox" name="accept_terms" required>
        <span>I agree to the <a href="/terms" target="_blank" rel="noopener">Terms of Service</a> and have read the
          <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a>.</span>
      </label>`}
      <span class="visually-hidden" role="status" data-google-progress></span>
    </form>`,
    footer: html`<button type="button" class="vx-btn" data-bs-dismiss="modal">Cancel</button>
      <button type="submit" class="vx-btn primary" form="vx-google-onboarding"><span data-google-label>${linking
        ? "Connect and continue" : "Continue to Virelix"}</span> ${icon("arrowRight", "sm")}</button>`,
    onMount: (el, done) => {
      el.setAttribute("aria-describedby", "vx-google-description");
      const form = $("#vx-google-onboarding", el);
      const submit = $('[type="submit"]', el);
      const password = form.elements.password;
      const progress = $("[data-google-progress]", el);
      let busy = false;
      bindReveal(form);
      el.addEventListener("shown.bs.modal", () => {
        (password || (name ? form.elements.accept_terms : form.elements.name)).focus();
      }, { once: true });
      el.addEventListener("hide.bs.modal", (event) => { if (busy) event.preventDefault(); });
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (busy) return;
        busy = true;
        setBusy(submit, true);
        const pending = linking ? "Connecting your account…" : "Creating your workspace…";
        $("[data-google-label]", submit).textContent = pending;
        progress.textContent = pending;
        formError(form, null);
        clearFieldErrors(form);
        const data = linking ? { ticket, password: password.value }
          : { ticket, name: form.elements.name.value, accept_terms: form.elements.accept_terms.checked };
        if (password) password.value = "";
        try {
          const response = await post("/api/auth/google/continue", data, { quiet401: true });
          busy = false;
          done({ response });
        } catch (err) {
          busy = false;
          if (!ctx.isCurrent()) {
            done(null);
          } else if (err.status === 401 || err.status === 409 || err.code === "google_context"
              || (!linking && err.status === 429)) {
            done({ error: err });
          } else if (!showFieldErrors(form, err)) {
            formError(form, err.message);
            password?.focus();
          }
        } finally {
          progress.textContent = "";
          setBusy(submit, false);
        }
      });
      ctx.onCleanup(() => { if (!busy) done(null); });
    },
  });
  if (result?.error) throw result.error;
  return result?.response;
}

export function bindGoogle(root, ctx, { intent, getOptions, onSuccess }) {
  const region = $("[data-google]", root);
  if (!region) return;
  const slot = $("[data-google-button]", region);
  const message = $("[data-google-message]", region);
  const retry = $("[data-google-retry]", region);
  let timer;
  let expiryTimer;
  let attempt;
  let active = true;
  let renderFrame;
  let pending;
  let shown;
  let pickerHost;
  let failedSignature;

  function notice(text, canRetry = false) {
    message.textContent = text;
    message.hidden = !text;
    retry.hidden = !canRetry;
  }

  function releasePicker() {
    clearTimeout(timer);
    if (pickerHost && pickerHost !== shown?.host) pickerHost.remove();
    pickerHost = null;
  }

  async function receive(source, { credential }) {
    if (!active || source !== attempt || attempt.submitted) return;
    releasePicker();
    if (performance.now() >= attempt.deadline) {
      notice("This Google sign-in attempt expired. Start a new attempt.", true);
      return;
    }
    try {
      const options = getOptions?.() || {};
      if (!credential) throw new Error("Google did not return a credential. Choose an account to try again.");
      attempt.submitted = true;
      clearTimeout(expiryTimer);
      notice("Signing you in…");
      const data = { intent, credential, ...options };
      if (intent !== "link") data.onboarding = true;
      const result = await post("/api/auth/google", data, { quiet401: true });
      if (!active) return;
      if (result.google_step) notice("");
      const response = result.google_step ? await finishOnboarding(result, ctx) : result;
      if (!active) return;
      if (response) onSuccess(response);
      else {
        notice("Google sign-in was cancelled.", true);
        shown?.control.focus();
      }
    } catch (err) {
      if (active) notice(err.code === "google_invalid" && err.status === 401
        ? "We couldn't complete Google sign-in. Please try again." : err.message, true);
    }
  }

  function discardPending() {
    if (!pending) return;
    pending.stop();
    pending.host.remove();
    pending = null;
  }

  function render() {
    if (!attempt || !active) return;
    const width = attempt.widths.findLast((candidate) => candidate <= region.clientWidth);
    const theme = document.documentElement.dataset.theme === "light" ? "outline" : "outline_dark";
    const signature = `${width}:${theme}`;
    if (!width || pending?.signature === signature || failedSignature === signature) return;
    discardPending();
    failedSignature = undefined;
    if (shown?.signature === signature) return;

    // A late SDK render can append only to its own mount, even after disposal.
    const host = document.createElement("div");
    host.className = "vx-google-mount";
    host.inert = true;
    host.setAttribute("aria-hidden", "true");
    slot.append(host);
    let loadedFrame;
    const observer = new ResizeObserver(showWhenReady);
    const timeout = setTimeout(renderFailed, 7000);
    const job = { signature, host, stop };
    pending = job;

    function stop() {
      observer.disconnect();
      clearTimeout(timeout);
      host.removeEventListener("load", onLoad, true);
    }

    function renderFailed() {
      if (pending !== job) return;
      discardPending();
      failedSignature = signature;
      if (!shown) {
        notice("Google sign-in couldn’t start here. Try again or use your password.", true);
      }
    }

    function onLoad(event) {
      if (event.target.tagName === "IFRAME") {
        loadedFrame = event.target;
        observer.observe(loadedFrame);
        showWhenReady();
      }
    }

    function showWhenReady() {
      if (pending !== job) return;
      const control = host.querySelector("iframe, button");
      if (!control || (control.tagName === "IFRAME" && control !== loadedFrame)
          || control.getBoundingClientRect().height < 20) return;
      stop();
      pending = null;
      const focus = shown?.host.contains(document.activeElement) && shown.host !== pickerHost;
      if (shown?.host === pickerHost && pickerHost) {
        // Keep the iframe that started the picker connected until the attempt completes.
        pickerHost.inert = true;
        pickerHost.setAttribute("aria-hidden", "true");
      } else {
        shown?.host.remove();
      }
      shown = { signature, host, control };
      host.inert = false;
      host.removeAttribute("aria-hidden");
      if (focus) control.focus({ preventScroll: true });
    }

    host.addEventListener("load", onLoad, true);
    observer.observe(host);
    try {
      attempt.api.renderButton(host, {
        type: "standard", text: "continue_with", size: "medium", shape: "rectangular", logo_alignment: "center",
        theme, width: String(width),
        click_listener: () => {
          if (shown?.host !== host) return;
          if (attempt.submitted || performance.now() >= attempt.deadline) {
            notice("Start a new Google sign-in attempt.", true);
            return;
          }
          releasePicker();
          pickerHost = host;
          notice("");
          timer = setTimeout(() => notice("If you closed the Google window, you can start a new attempt.", true), 24000);
        },
      });
      showWhenReady();
    } catch {
      renderFailed();
    }
  }

  function queueRender() {
    if (renderFrame !== undefined) return;
    renderFrame = requestAnimationFrame(() => {
      renderFrame = undefined;
      render();
    });
  }

  async function start() {
    try {
      const prepared = await googleAttempt(intent);
      if (!active) return;
      if (prepared.intent !== intent) throw new Error("Start a new Google attempt from this page.");
      attempt = prepared;
      credentialHandler = receive;
      if (attempt.submitted) {
        notice("Start a new Google sign-in attempt.", true);
      } else {
        expiryTimer = setTimeout(() => {
          releasePicker();
          notice("This Google sign-in attempt expired. Start a new attempt.", true);
        }, Math.max(0, attempt.deadline - performance.now()));
      }
      queueRender();
    } catch (err) {
      if (active) notice(err.message, true);
    }
  }

  const resize = new ResizeObserver(queueRender);
  resize.observe(region);
  const themeObserver = new MutationObserver(queueRender);
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  // GIS uses one global configuration per document. A fresh document also
  // discards late callbacks from a closed or superseded account picker.
  retry.addEventListener("click", () => location.reload());
  ctx.onCleanup(() => {
    active = false;
    if (credentialHandler === receive) credentialHandler = null;
    releasePicker();
    cancelAnimationFrame(renderFrame);
    discardPending();
    shown?.host.remove();
    clearTimeout(expiryTimer);
    resize.disconnect();
    themeObserver.disconnect();
  });
  start();
}
