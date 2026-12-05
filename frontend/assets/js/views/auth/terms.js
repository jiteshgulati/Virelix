import { html } from "../../core/dom.js";
import { authLayout } from "../../components/auth-layout.js";

export default function terms(root, ctx) {
  authLayout(root, ctx, html`
    <div><div class="eyebrow">Virelix</div><h1 class="mt-2">Terms of Service</h1>
      <p class="sub">The terms that apply when you use your Virelix workspace.</p></div>
    <div class="vx-stack">
      <section><h2 class="section-title">Your workspace</h2>
        <p>Virelix lets you search a shared document corpus, work with private files, and organize results. Provide accurate account information, keep your credentials secure, and contact the operator if you discover unauthorized activity.</p></section>
      <section><h2 class="section-title">Acceptable use</h2>
        <p>Upload only material you have permission to use. If you are authorized to add a document to the shared corpus, make sure you have permission to share it with members. Do not access someone else’s account or files, bypass access controls, distribute harmful material, or disrupt the service.</p></section>
      <section><h2 class="section-title">Search and AI</h2>
        <p>Search results depend on the available documents. Optional AI responses may contain errors or omit context. Check the cited material and use your own judgment before relying on the output.</p></section>
      <section><h2 class="section-title">Availability and contact</h2>
        <p>Features can be limited by maintenance, changes to external services, or security requirements. Virelix does not promise uninterrupted availability. Contact <a href="mailto:jiteshgulati805@gmail.com">jiteshgulati805@gmail.com</a> for account or service questions.</p></section>
      <p><a href="/privacy">Privacy Policy</a> · <a href="/register">Back to registration</a></p>
    </div>`);
}
