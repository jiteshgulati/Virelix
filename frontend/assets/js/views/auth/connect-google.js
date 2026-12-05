import { html, $ } from "../../core/dom.js";
import { session } from "../../core/store.js";
import { authLayout, bindReveal, passwordField } from "../../components/auth-layout.js";
import { acceptSession, bindGoogle, googleButton } from "../../components/google-signin.js";

export default function connectGoogle(root, ctx) {
  const card = authLayout(root, ctx, html`
    <div><h1>Connect your Google account</h1><p class="sub">Confirm your Virelix password and select the Google account that uses your verified Virelix email address.</p></div>
    ${session.googleAuth && session.user.has_password && !session.user.google_connected ? html`
      ${passwordField({ id: "google-password", name: "password", label: "Current password", autocomplete: "current-password" })}
      ${googleButton({ divider: false })}
    ` : html`<p class="sub">Check your sign-in methods in Account settings.</p>`}
    <p class="alt"><a href="/settings/account">Back to Account settings</a></p>`);
  bindReveal(card);
  bindGoogle(card, ctx, { intent: "link",
    getOptions: () => {
      const field = $("#google-password", card);
      if (!field.value) {
        field.focus();
        throw new Error("Enter your Virelix password before connecting Google.");
      }
      const password = field.value;
      field.value = "";
      return { password };
    },
    onSuccess: ({ user }) => { acceptSession(user); ctx.navigate("/settings/account", { replace: true }); },
  });
}
