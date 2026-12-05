import { html, $, mount } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { post } from "../../core/api.js";
import { session } from "../../core/store.js";
import { authLayout } from "../../components/auth-layout.js";
import { setBusy, toastError } from "../../components/feedback.js";

export default function pending(root, ctx) {
  const email = ctx.query.get("email") || "";
  const google = ctx.query.get("google") === "1";
  let result;
  try {
    result = sessionStorage.getItem("vx-verification-result");
    sessionStorage.removeItem("vx-verification-result");
  } catch { /* private mode */ }
  const card = authLayout(root, ctx, html`
    <div class="vx-state">
      <div class="seal">${icon("mail", "lg")}</div>
      <div><h1>${result === "unavailable" ? "Email delivery is unavailable." :
        result !== "accepted" && session.devMailbox ? "Verify your email" : "Check your inbox."}</h1>
        <p class="sub">${result === "accepted" ? "We’ve submitted your verification email for delivery." :
          result === "unavailable" ? "Try requesting another verification email in a minute." :
            "Look for a verification email if you requested a link."}
          ${email ? html`Email address: <strong>${email}</strong>.` : ""}</p>
        <p class="sub">Check your spam or junk folder. Each link is valid for ${session.verificationHours} hours and works once.</p>
        ${google ? html`<p class="sub">Open the link in the browser you used to sign up with Google.</p>` : ""}</div>
    </div>
    ${session.devMailbox ? html`<div class="vx-notice warn">${icon("info")}<div><strong>Email isn't delivered by this installation.</strong> The development mailbox stores test links locally.</div></div>` : ""}
    <div class="vx-row">
      ${google ? html`<a class="vx-btn" href="/register">Restart Google sign-up</a>` :
        html`<button type="button" class="vx-btn" data-resend ${email ? "" : "disabled"}>${icon("send", "sm")} Resend verification email</button>`}
    </div>
    <div data-msg aria-live="polite"></div>
    <p class="alt"><a href="/login${email ? `?email=${encodeURIComponent(email)}` : ""}">Back to sign in</a></p>`);

  $("[data-resend]", card)?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    setBusy(button, true);
    try {
      const r = await post("/api/auth/resend-verification", { email });
      mount($("[data-msg]", card), html`<div class="vx-notice ok"><div>${r.message}</div></div>`);
    } catch (err) { toastError(err); }
    finally { setBusy(button, false); }
  });
}
