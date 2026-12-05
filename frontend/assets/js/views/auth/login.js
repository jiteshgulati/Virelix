import { html, $ } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { post } from "../../core/api.js";
import { session } from "../../core/store.js";
import { applyPrefs } from "../../core/prefs.js";
import { authLayout, passwordField, textField, bindReveal, safeNext } from "../../components/auth-layout.js";
import { googleButton, bindGoogle, verificationPending } from "../../components/google-signin.js";
import { setBusy, showFieldErrors, clearFieldErrors, formError, toast } from "../../components/feedback.js";

export default function login(root, ctx) {
  const next = safeNext(new URLSearchParams(location.hash.slice(1)).get("next") || ctx.query.get("next"));
  const card = authLayout(root, ctx, html`
    <div class="vx-auth-heading"><div class="eyebrow">Account / Sign in</div><h1 aria-label="Sign in">Welcome back.</h1><p class="sub">Sign in to your Virelix workspace.</p></div>
    <form novalidate data-login>
      <div data-form-error hidden></div>
      ${textField({ id: "email", name: "email", label: "Email", type: "email", autocomplete: "email", value: ctx.query.get("email") || "", placeholder: "you@example.com" })}
      ${passwordField({ id: "password", name: "password", label: "Password", autocomplete: "current-password", placeholder: "Enter your password" })}
      <div class="vx-auth-options">
        <label class="vx-check"><input type="checkbox" name="remember"> Remember me for 30 days</label>
        <a href="/forgot-password" class="small">Forgot password?</a>
      </div>
      <button type="submit" class="vx-btn primary block">Sign in ${icon("arrowRight", "sm")}</button>
    </form>
    ${googleButton()}
    <p class="alt">New to Virelix? <a href="/register${next !== "/" ? `#next=${encodeURIComponent(next)}` : ""}">Create an account</a></p>`);

  const form = $("[data-login]", card);
  bindGoogle(card, ctx, { intent: "login",
    getOptions: () => ({ remember: form.remember.checked }),
    onSuccess: (res) => {
      if (res.verification) verificationPending(ctx, res, { google: true, next });
      else finish(res.user);
    } });
  bindReveal(form);
  function finish(user) {
    session.set({ user, unread: user.unread_notifications || 0 });
    applyPrefs(user.prefs);
    toast(html`Signed in as <strong>${user.name}</strong>.`);
    ctx.navigate(next, { replace: true });
  }
  if (matchMedia("(pointer: fine)").matches) {
    $(ctx.query.get("email") ? "#password" : "#email", form).focus({ preventScroll: true });
  }
  if (ctx.query.get("reset") === "1") formError(form, "Password updated. Sign in with your new password.", "ok");
  if (ctx.query.get("verified") === "1") formError(form, "Email verified. You can sign in now.", "ok");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearFieldErrors(form);
    formError(form, null);
    const email = form.email.value.trim();
    const password = form.password.value;
    const local = {};
    if (!email) local.email = "Enter your email address.";
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) local.email = "Enter a valid email address.";
    if (!password) local.password = "Enter your password.";
    if (Object.keys(local).length) { showFieldErrors(form, { fields: local }); return; }
    const btn = form.querySelector("[type=submit]");
    setBusy(btn, true);
    try {
      const res = await post("/api/auth/login", { email, password, remember: form.remember.checked });
      finish(res.user);
    } catch (err) {
      setBusy(btn, false);
      if (err.code === "email_unverified") {
        formError(form, html`${err.message} <button type="button" class="vx-btn sm ms-1" data-resend>${icon("send", "sm")} Resend link</button>`, "warn");
        $("[data-resend]", form).addEventListener("click", async (ev) => {
          const b = ev.currentTarget;
          setBusy(b, true);
          try {
            const res = await post("/api/auth/resend-verification", { email });
            verificationPending(ctx, { ...res, email });
          } catch (ex) { setBusy(b, false); formError(form, ex.message); }
        });
      } else if (!showFieldErrors(form, err)) {
        formError(form, err.message);
        if (err.code === "invalid_credentials") form.password.select();
      }
    }
  });
}
