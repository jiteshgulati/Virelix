import { html, mount, $, on } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { get, post } from "../../core/api.js";
import { date, time, datetime, num, plural, roleLabel } from "../../core/format.js";
import { errorBlock, loading, pageHead } from "../../components/states.js";
import { confirmDialog, toast, toastError, setBusy } from "../../components/feedback.js";

const ACTIONS = {
  owner_granted: "Owner role granted", owner_revoked: "Owner role revoked", admin_invited: "Admin invited", admin_invite_resent: "Invitation resent",
  admin_invite_revoked: "Invitation revoked", admin_invite_accepted: "Invitation accepted", admin_removed: "Admin removed",
  user_suspended: "User suspended", user_reactivated: "User reactivated", document_uploaded: "Document uploaded", document_removed: "Document removed",
  "ai.policy_updated": "AI integration policy updated",
  index_initialized: "Index built", index_rebuilt: "Search index rebuilt", corpus_reloaded: "Corpus reloaded",
  owner_conflict_detected: "Owner configuration conflict detected", owner_released: "Owner role released (manual)",
  "analytics.collection_enabled": "Search analytics collection on", "analytics.collection_disabled": "Search analytics collection off",
  "analytics.benchmark_run": "Benchmark trace collected", "analytics.reset": "Search analytics data deleted",
  "analytics.raw_export": "Raw search events exported",
};

function auditPanel(items) {
  return html`<section class="vx-panel vx-audit" aria-labelledby="audit-title">
    <div class="vx-panel-head"><div>
      <h2 class="section-title" id="audit-title">Privileged-action log</h2>
      <p class="meta mt-1">Recent changes by administrators and the Owner.</p>
    </div><span class="vx-audit-count meta">${items.length ? `Latest ${plural(items.length, "record")}` : "No records"}</span></div>
    ${items.length ? html`<div class="vx-table-wrap vx-audit-scroll" role="region" aria-label="Privileged actions table" tabindex="0">
      <table class="vx-table vx-audit-table">
        <caption class="visually-hidden">Recent privileged actions</caption>
        <thead><tr><th scope="col">When</th><th scope="col">Action</th><th scope="col">Target</th><th scope="col">Actor</th></tr></thead>
        <tbody>${items.map((item) => html`<tr>
          <td><time datetime="${item.at}"><span>${date(item.at)}</span><span>${time(item.at)}</span></time></td>
          <td class="vx-audit-action">${ACTIONS[item.action] ?? item.action.replaceAll("_", " ").replaceAll(".", " ")}</td>
          <td>${item.target || "—"}</td>
          <td><div class="vx-audit-actor"><span>${item.actor_email || "System"}</span>
            ${item.actor_role ? html`<span class="vx-role-chip">${roleLabel(item.actor_role)}</span>` : ""}</div></td>
        </tr>`)}</tbody>
      </table></div>`
      : html`<div class="vx-audit-empty"><strong>No privileged actions recorded yet.</strong>
        <p class="meta mt-1">New administrative changes will appear here.</p></div>`}
  </section>`;
}

function analyticsPanel(a) {
  const u = a.datasets.usage, b = a.datasets.benchmark;
  return html`<section class="vx-panel vx-governance-analytics" aria-labelledby="sa-gov-h">
    <div class="vx-panel-head">
      <div><h2 class="section-title" id="sa-gov-h" tabindex="-1">Search analytics collection</h2>
        <p class="meta mt-1">Manage usage collection and the stored analytics datasets.</p></div>
      <button type="button" class="vx-btn ${a.collection_enabled ? "" : "primary"}" data-collection="${a.collection_enabled ? "off" : "on"}">${icon(a.collection_enabled ? "pause" : "activity", "sm")} ${a.collection_enabled ? "Turn collection off" : "Turn collection on"}</button>
    </div>
    <div class="vx-panel-body vx-governance-analytics-body">
      <div class="vx-governance-status">
        <div><strong>Usage collection is ${a.collection_enabled ? "on" : "off"}</strong>
          ${a.changed_at ? html`<div class="meta">Updated <time datetime="${a.changed_at}">${datetime(a.changed_at)}</time></div>` : ""}</div>
        <span class="vx-badge ${a.collection_enabled ? "ok" : ""}"><span class="pip" aria-hidden="true"></span>${a.collection_enabled ? "On" : "Off"}</span>
      </div>
      <dl class="vx-governance-metrics">
        <div><dt>Members opted in</dt><dd>${num(a.opted_in_members)}</dd></div>
        <div><dt>Usage events</dt><dd>${num(u.events)}</dd></div>
        <div><dt>Benchmark events</dt><dd>${num(b.events)}<span class="meta">${plural(a.benchmark_runs, "controlled run")}</span></dd></div>
        <div><dt>Data retention</dt><dd>${plural(a.retention_days, "day")}</dd></div>
      </dl>
      <p class="vx-governance-consent">${icon("lock", "sm")}<span>Usage collection records shared-corpus searches from members who opt in via Settings → Privacy. Account details and searches involving private files are excluded. The Owner can access individual query records. Admins can view aggregate statistics.</span></p>
    </div>
    <div class="vx-governance-data">
      <a class="vx-btn" href="/api/owner/analytics/export/raw.csv?dataset=usage" download data-raw-export>${icon("download", "sm")} Export raw usage queries (CSV)</a>
      <button type="button" class="vx-btn danger" data-reset="usage" ${u.events ? "" : "disabled"}>${icon("trash", "sm")} Delete usage data</button>
      <button type="button" class="vx-btn danger" data-reset="benchmark" ${b.events ? "" : "disabled"}>${icon("trash", "sm")} Delete benchmark data</button>
    </div>
  </section>`;
}

export default async function platform(root, ctx) {
  root.classList.add("wide", "vx-platform");
  mount(root, html`${pageHead({ eyebrow: "Governance", title: "Ownership & platform" })}
    <div class="vx-stack-lg"><div data-audit>${loading(3)}</div><div data-analytics-gov>${loading(3)}</div></div>`);
  const audit = $("[data-audit]", root);
  const slot = $("[data-analytics-gov]", root);
  const loadAudit = async () => {
    try {
      const { items } = await get("/api/owner/audit?limit=200");
      if (ctx.isCurrent()) mount(audit, auditPanel(items));
    } catch (err) {
      if (ctx.isCurrent()) mount(audit, errorBlock(err, false));
    }
  };
  const refresh = async (trigger) => {
    const policy = await get("/api/admin/analytics/policy");
    if (!ctx.isCurrent()) return;
    const hadFocus = trigger && document.activeElement === trigger;
    mount(slot, analyticsPanel(policy));
    if (hadFocus) (trigger.matches("[data-reset]") ? $("#sa-gov-h", slot) : $("[data-collection]", slot)).focus();
  };
  loadAudit();
  refresh().catch((err) => { if (ctx.isCurrent()) mount(slot, errorBlock(err, false)); });
  const offs = [
    on(slot, "click", "[data-collection]", async (e, btn) => {
      const enable = btn.dataset.collection === "on";
      if (enable && !(await confirmDialog({ title: "Turn on search analytics collection?", message: "Searches from members who have opted in will be recorded without account details and kept for the retention period. Members who haven't opted in are unaffected.", confirmLabel: "Turn on", tone: "primary" }))) return;
      setBusy(btn, true);
      try { await post("/api/owner/analytics/collection", { enabled: enable }); toast(enable ? "Collection turned on." : "Collection turned off."); await Promise.all([refresh(btn), loadAudit()]); }
      catch (err) { setBusy(btn, false); toastError(err); }
    }),
    on(slot, "click", "[data-reset]", async (e, btn) => {
      const ds = btn.dataset.reset;
      if (!(await confirmDialog({ title: `Delete ${ds} data?`, message: `Every recorded ${ds} event is permanently deleted. This can't be undone.`, confirmLabel: "Delete" }))) return;
      setBusy(btn, true);
      try { const r = await post("/api/owner/analytics/reset", { dataset: ds }); toast(`Deleted ${plural(r.removed, "event")}.`, { tone: "info" }); await Promise.all([refresh(btn), loadAudit()]); }
      catch (err) { setBusy(btn, false); toastError(err); }
    }),
  ];
  ctx.onCleanup(() => offs.forEach((off) => off()));
}
