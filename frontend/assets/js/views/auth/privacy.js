import { html } from "../../core/dom.js";
import { authLayout } from "../../components/auth-layout.js";

export default function privacy(root, ctx) {
  authLayout(root, ctx, html`
    <div><div class="eyebrow">Virelix</div><h1 class="mt-2">Privacy Policy</h1>
      <p class="sub">How Virelix uses your information when you sign in and use your workspace.</p></div>
    <div class="vx-stack">
      <section><h2 class="section-title">Accounts and sign-in</h2>
        <p>Virelix stores your name, email address, account status, preferences, and sign-in timestamps. If you use Google, Virelix receives your name, email, and a stable Google account identifier. That identifier links your account. Virelix verifies the Google credential on the server and does not keep it or request access to Gmail, Drive, or Calendar.</p>
        <p>Passwords use salted scrypt hashes. Session and security cookies keep you signed in and protect form submissions. Session records include the connection address and browser information. The Remember me option allows a session to last up to 30 days by default. You can end active sessions in Settings.</p></section>
      <section><h2 class="section-title">Documents and activity</h2>
        <p>The shared corpus is visible to members. Your private text attachments stay in your workspace and expire after 24 hours by default. Virelix also stores your saved results, collections, and personal search history. You can turn off history and clear it in Settings. Administrators can see account and role information. Workspace access is restricted to its account.</p>
        <p>Optional search analytics require your consent and platform collection to be enabled. This records eligible shared-corpus queries without your account ID. Searches using private files are excluded. Usage events are kept for 90 days by default. Administrators see aggregates, and the Owner can access and manage authorized exports and retention data.</p></section>
      <section><h2 class="section-title">External services</h2>
        <p>When Google sign-in is enabled, the button loads resources from Google, which receives browser and connection information. Google handles account selection and identity verification when you use the button. Gmail processes transactional verification, password, and invitation messages when SMTP is configured. Optional AI and external search services receive the query or content needed for the action you choose. Sending private excerpts or recorded audio requires separate confirmation.</p></section>
      <section><h2 class="section-title">Retention and requests</h2>
        <p>Account information and saved workspace data are retained while the account exists. You can remove individual workspace items or clear search history. Verification and reset links expire and can only be used once. Contact the operator to request account deletion or ask about stored information. Virelix does not offer self-service account deletion.</p>
        <p>Email <a href="mailto:jiteshgulati805@gmail.com">jiteshgulati805@gmail.com</a> with privacy or data requests.</p></section>
      <p><a href="/terms">Terms of Service</a> · <a href="/login">Sign in</a></p>
    </div>`);
}
