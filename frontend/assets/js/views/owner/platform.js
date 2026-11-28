import { html, mount, $, on } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { get, post } from "../../core/api.js";
import { datetime, num, plural } from "../../core/format.js";
import { errorBlock, loading, pageHead } from "../../components/states.js";
import { confirmDialog, toast, toastError, setBusy } from "../../components/feedback.js";

const CONFLICTS = {
  multiple_owners: "More than one account holds the Owner role.",
  owner_without_configuration: "An Owner account exists but OWNER_EMAIL isn't set.",
  configuration_mismatch: "The established Owner account doesn't match OWNER_EMAIL.",
  owner_unverified: "The Owner account isn't verified.",
};

const ACTIONS = {
  owner_granted: "Owner role granted", owner_revoked: "Owner role revoked", admin_invited: "Admin invited", admin_invite_resent: "Invitation resent",
  admin_invite_revoked: "Invitation revoked", admin_invite_accepted: "Invitation accepted", admin_removed: "Admin removed",
  user_suspended: "User suspended", user_reactivated: "User reactivated", document_uploaded: "Document uploaded", document_removed: "Document removed",
  index_initialized: "Index built", corpus_reloaded: "Corpus reloaded",
  owner_conflict_detected: "Owner configuration conflict detected", owner_released: "Owner role released (manual)",
  "analytics.collection_enabled": "Search analytics collection on", "analytics.collection_disabled": "Search analytics collection off",
  "analytics.benchmark_run": "Benchmark trace collected", "analytics.reset": "Search analytics data deleted",
  "analytics.raw_export": "Raw search events exported",
};

function analyticsPanel(a) {
  const u = a.datasets.usage, b = a.datasets.benchmark;
  return html`<section class="vx-panel vx-panel-pad" aria-labelledby="sa-gov-h">
    <div class="d-flex flex-wrap gap-3 align-items-start justify-content-between mb-2">
      <div><h2 class="section-title" id="sa-gov-h">Search analytics collection</h2>
        <p class="meta mt-1">When on, searches from members who opted in (Settings → Privacy) are recorded without any account details. Searches that include private files are never recorded.</p></div>
      <button type="button" class="vx-btn ${a.collection_enabled ? "" : "primary"}" data-collection="${a.collection_enabled ? "off" : "on"}">${icon(a.collection_enabled ? "pause" : "activity", "sm")} ${a.collection_enabled ? "Turn collection off" : "Turn collection on"}</button>
    </div>
    <dl class="vx-ledger">
      <div><dt>Usage collection</dt><dd>${a.collection_enabled ? html`<span class="vx-badge ok"><span class="pip"></span>On</span>` : html`<span class="vx-badge"><span class="pip"></span>Off</span>`} <span class="meta ms-1">${a.changed_at ? `changed ${datetime(a.changed_at)}` : "never enabled"} · ${plural(a.opted_in_members, "member")} opted in</span></dd></div>
      <div><dt>Usage events</dt><dd class="tabular">${num(u.events)} <span class="meta">recorded searches</span></dd></div>
      <div><dt>Benchmark events</dt><dd class="tabular">${num(b.events)} <span class="meta">from ${plural(a.benchmark_runs, "controlled run")}</span></dd></div>
      <div><dt>Retention</dt><dd>${a.retention_days} days <span class="meta">(VIRELIX_ANALYTICS_RETENTION_DAYS)</span></dd></div>
      <div><dt>Stored in</dt><dd class="mono">${a.storage}</dd></div></dl>
    <div class="d-flex flex-wrap gap-2 mt-3">
      <a class="vx-btn" href="/api/owner/analytics/export/raw.csv?dataset=usage" download data-raw-export>${icon("download", "sm")} Export raw usage queries (CSV)</a>
      <button type="button" class="vx-btn danger" data-reset="usage" ${u.events ? "" : "disabled"}>${icon("trash", "sm")} Delete usage data</button>
      <button type="button" class="vx-btn danger" data-reset="benchmark" ${b.events ? "" : "disabled"}>${icon("trash", "sm")} Delete benchmark data</button>
    </div>
    <p class="meta mt-2">Only the Owner can read or export individual queries. Admins see aggregate statistics in Search analytics.</p>
  </section>`;
}

export default async function platform(root, ctx) {
  root.classList.add("wide");
  mount(root, html`${pageHead({ eyebrow: "Governance", title: "Ownership & platform", lede: "Who controls this installation, how it's secured, and every privileged action taken on it." })}<div data-body>${loading(6)}</div>`);
  const body = $("[data-body]", root);
  let p, audit, analytics;
  try { [p, audit, analytics] = await Promise.all([get("/api/owner/platform"), get("/api/owner/audit?limit=200"), get("/api/admin/analytics/policy")]); }
  catch (err) { mount(body, errorBlock(err, false)); return; }
  if (!ctx.isCurrent()) return;
  mount(body, html`<div class="vx-stack-lg">
    <div class="vx-grid-2">
      <section class="vx-panel vx-panel-pad"><h2 class="section-title mb-2">Ownership</h2><dl class="vx-ledger">
        <div><dt>Product</dt><dd>${p.product} <span class="mono meta">${p.version}</span></dd></div>
        <div><dt>Owner account</dt><dd>${p.owner.account.name} · ${p.owner.account.email}</dd></div>
        <div><dt>Designated by</dt><dd>${p.owner.source} <span class="mono meta">(${p.owner.email_masked})</span></dd></div>
        <div><dt>Environment</dt><dd class="mono">${p.environment}</dd></div>
        <div><dt>Accounts</dt><dd class="tabular">${num(p.counts.users)} total · ${num(p.counts.admins)} admin · ${num(p.counts.suspended)} suspended</dd></div></dl>
        ${p.owner.state.conflict ? html`<div class="vx-notice danger mt-3">${icon("alert")}<div><strong>Owner configuration conflict.</strong> ${CONFLICTS[p.owner.state.conflict]} No privileges were changed automatically.</div></div>` : ""}
        <div class="vx-notice mt-3">${icon("lock")}<div>Ownership is never transferred automatically, and it can't be changed from the interface. A deliberate handover is done by the server operator with <span class="mono">scripts/owner_recovery.py</span> while the server is stopped.</div></div></section>
      <section class="vx-panel vx-panel-pad"><h2 class="section-title mb-2">Security posture</h2><dl class="vx-ledger">
        <div><dt>Passwords</dt><dd>${p.security.password_hashing}</dd></div>
        <div><dt>Session cookie</dt><dd>HttpOnly · SameSite=${p.security.session_cookie.same_site} · Secure ${p.security.session_cookie.secure ? html`<span class="vx-badge ok">on</span>` : html`<span class="vx-badge warn">off (HTTP dev)</span>`}</dd></div>
        <div><dt>CSRF</dt><dd>${p.security.csrf}</dd></div>
        <div><dt>Signing key</dt><dd>${p.security.secret_key}</dd></div>
        <div><dt>Login throttle</dt><dd>${p.security.login_throttle}</dd></div>
        <div><dt>Email delivery</dt><dd>${p.security.email_delivery}</dd></div></dl></section>
    </div>
    <section class="vx-panel vx-panel-pad"><h2 class="section-title mb-2">Capabilities</h2>
      <dl class="vx-ledger">${p.capabilities.map((c) => html`<div><dt>${c.name}</dt><dd>${c.available
        ? html`<span class="vx-badge ok"><span class="pip"></span>Available</span>` : html`<span class="vx-badge"><span class="pip"></span>Not available</span>`}
        <span class="meta ms-1">${c.detail}</span></dd></div>`)}</dl></section>
    <div data-analytics-gov>${analyticsPanel(analytics)}</div>
    <section class="vx-panel"><div class="vx-panel-head"><h2 class="section-title">Privileged-action log</h2><span class="meta tabular">${num(audit.items.length)} most recent</span></div>
      ${audit.items.length ? html`<div class="vx-table-wrap"><table class="vx-table stack"><caption class="visually-hidden">Audit log</caption>
        <thead><tr><th>When</th><th>Action</th><th>Target</th><th>By</th></tr></thead>
        <tbody>${audit.items.map((a) => html`<tr><td data-label="When" class="meta tabular">${datetime(a.at)}</td>
          <td data-label="Action">${ACTIONS[a.action] || a.action}</td><td data-label="Target" class="mono">${a.target}</td>
          <td data-label="By">${a.actor_email} <span class="vx-role-chip">${a.actor_role}</span></td></tr>`)}</tbody></table></div>`
        : html`<div class="p-4 meta">No privileged actions recorded yet.</div>`}</section>
  </div>`);
  const slot = $("[data-analytics-gov]", body);
  const refresh = async () => { mount(slot, analyticsPanel(await get("/api/admin/analytics/policy"))); };
  const offs = [
    on(slot, "click", "[data-collection]", async (e, btn) => {
      const enable = btn.dataset.collection === "on";
      if (enable && !(await confirmDialog({ title: "Turn on search analytics collection?", message: "Searches from members who have opted in will be recorded without account details and kept for the retention period. Members who haven't opted in are unaffected.", confirmLabel: "Turn on", tone: "primary" }))) return;
      setBusy(btn, true);
      try { await post("/api/owner/analytics/collection", { enabled: enable }); toast(enable ? "Collection turned on." : "Collection turned off."); await refresh(); }
      catch (err) { setBusy(btn, false); toastError(err); }
    }),
    on(slot, "click", "[data-reset]", async (e, btn) => {
      const ds = btn.dataset.reset;
      if (!(await confirmDialog({ title: `Delete ${ds} data?`, message: `Every recorded ${ds} event is permanently deleted. This can't be undone.`, confirmLabel: "Delete" }))) return;
      setBusy(btn, true);
      try { const r = await post("/api/owner/analytics/reset", { dataset: ds }); toast(`Deleted ${plural(r.removed, "event")}.`, { tone: "info" }); await refresh(); }
      catch (err) { setBusy(btn, false); toastError(err); }
    }),
  ];
  return () => offs.forEach((off) => off());
}
