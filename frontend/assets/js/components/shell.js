// Application shell: sidebar navigation, top bar, notifications, account menu, mobile drawer.
import { html, mount, on, initials, $ } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { session } from "../core/store.js";
import { get, post, patch, del, sessionAge } from "../core/api.js";
import { navigate, resetShell } from "../core/router.js";
import { syncSession } from "../core/sync.js";
import { applyPrefs } from "../core/prefs.js";
import { datetime, relative, roleLabel, safePath } from "../core/format.js";
import { toast, toastError } from "./feedback.js";
import { themeRows, selectThemeRow } from "./appearance.js";

const WORKSPACE = [
  { id: "home", href: "/", label: "Home", icon: "home" },
  { id: "search", href: "/search", label: "Search", icon: "search" },
  { id: "history", href: "/history", label: "Search history", icon: "history" },
  { id: "saved", href: "/saved", label: "Saved results", icon: "bookmark" },
  { id: "collections", href: "/collections", label: "Collections", icon: "stack" },
  { id: "files", href: "/files", label: "Your files", icon: "paperclip" },
];
const ADMIN = [
  { id: "admin", href: "/admin", label: "Overview", icon: "activity" },
  { id: "admin-docs", href: "/admin/documents", label: "Global documents", icon: "folder" },
  { id: "admin-index", href: "/admin/index", label: "Index management", icon: "index" },
  { id: "admin-users", href: "/admin/users", label: "Users", icon: "users" },
  { id: "admin-analytics", href: "/admin/analytics", label: "Search analytics", icon: "chart" },
  { id: "admin-quality", href: "/admin/quality", label: "Search quality", icon: "target" },
  { id: "admin-system", href: "/admin/system", label: "System", icon: "monitor" },
];
const OWNER = [
  { id: "owner-admins", href: "/owner/admins", label: "Admin management", icon: "key" },
  { id: "owner-platform", href: "/owner/platform", label: "Ownership & platform", icon: "crown" },
];
const FOOT = [
  { id: "settings", href: "/settings", label: "Settings", icon: "settings" },
  { id: "help", href: "/help", label: "Help", icon: "help" },
];
const ACCOUNT_LINKS = [
  ["/settings/account", "Profile & account", "user"],
  ["/settings/appearance", "Appearance", "palette"],
  ["/settings", "Settings", "settings"],
  ["/help", "Help", "help"],
];
const NOTIFICATION_ICONS = { account: "user", security: "shield", role: "key", corpus: "file" };
const NOTIFICATION_TITLES = { "Invitation accepted": "Admin invitation accepted", "Document added to the corpus": "Shared document added", "Documents removed from the corpus": "Shared documents removed" };
const SECTION = (nav) => (nav?.startsWith("owner") ? "Governance" : nav?.startsWith("admin") ? "Administration" : "Workspace");

function navList(items, collapsed) {
  return html`<ul class="vx-nav">${items.map((i) => html`<li><a href="${i.href}" data-nav="${i.id}" aria-label="${i.label}"
    ${collapsed ? html`data-bs-toggle="tooltip" data-bs-placement="right" data-bs-title="${i.label}"` : ""}>
    ${icon(i.icon)}<span class="nav-text">${i.label}</span></a></li>`)}</ul>`;
}

function navGroups(user, collapsed = false) {
  const role = user.role;
  return html`
    <div class="vx-nav-group"><div class="vx-nav-label"><span>Workspace</span></div>${navList(WORKSPACE, collapsed)}</div>
    ${role !== "user" ? html`<div class="vx-nav-group"><div class="vx-nav-label"><span>Administration</span></div>${navList(ADMIN, collapsed)}</div>` : ""}
    ${role === "owner" ? html`<div class="vx-nav-group"><div class="vx-nav-label"><span>Governance</span></div>${navList(OWNER, collapsed)}</div>` : ""}`;
}

export function wordmark(size = "sm", href = "/") {
  const brand = html`<span class="vx-wordmark ${size}">
    <img class="wordmark-ink" src="/assets/brand/virelix-wordmark.svg" alt="" width="86" height="28">
    <img class="wordmark-inverse" src="/assets/brand/virelix-wordmark-inverse.svg" alt="" width="86" height="28">
    <img class="wordmark-compact" src="/favicon.svg" alt="" width="34" height="34">
  </span>`;
  return href ? html`<a class="vx-brand-link" href="${href}" aria-label="Virelix home">${brand}</a>`
    : html`<span aria-hidden="true">${brand}</span>`;
}

export function createShell(outer) {
  const root = document.createElement("div");
  outer.replaceChildren(root);
  const user = session.user;
  const collapsed = document.documentElement.dataset.sidebar === "collapsed";
  mount(root, html`
  <div class="vx-app">
    <aside class="vx-sidebar desktop" aria-label="Primary">
      <div class="vx-sidebar-head">
        ${wordmark()}
        <button type="button" class="vx-btn icon sm quiet" data-toggle-sidebar aria-label="${collapsed ? "Expand sidebar" : "Collapse sidebar"}" aria-pressed="${collapsed}">${icon("panel", "sm")}</button>
      </div>
      <nav class="vx-sidebar-scroll" aria-label="Main navigation" tabindex="0" data-sidebar-nav>${navGroups(user, collapsed)}</nav>
      <div class="vx-sidebar-foot">
        <div data-sidebar-foot>${navList(FOOT, collapsed)}</div>
        <a class="vx-sidebar-account" href="/settings/account" data-sidebar-account></a>
      </div>
    </aside>

    <div class="offcanvas offcanvas-start" tabindex="-1" id="vx-drawer" aria-labelledby="vx-drawer-title">
      <div class="offcanvas-header">
        <h2 class="visually-hidden" id="vx-drawer-title">Navigation</h2>${wordmark()}
        <button type="button" class="btn-close" data-bs-dismiss="offcanvas" aria-label="Close navigation"></button>
      </div>
      <nav class="offcanvas-body vx-sidebar-scroll" aria-label="Mobile navigation" tabindex="0">${navGroups(user)}</nav>
      <div class="vx-sidebar-foot">
        ${navList(FOOT)}
        <a class="vx-sidebar-account" href="/settings/account" data-sidebar-account></a>
      </div>
    </div>

    <div class="vx-main">
      <header class="vx-topbar" data-topbar>
        <button type="button" class="vx-btn icon quiet mobile-only" data-bs-toggle="offcanvas" data-bs-target="#vx-drawer" aria-controls="vx-drawer" aria-label="Open navigation">${icon("menu")}</button>
        <div class="crumb"><span class="trail" data-crumb-section></span><span class="trail" aria-hidden="true">/</span><strong data-crumb-title></strong></div>
        <div class="spacer"></div>
        <span class="vx-local"><i aria-hidden="true"></i> Local workspace</span>
        <div class="dropdown">
          <button type="button" class="vx-btn icon quiet vx-bell" data-bs-toggle="dropdown" data-bs-auto-close="outside" aria-expanded="false" aria-controls="vx-notification-menu" aria-label="Notifications" data-bell>
            ${icon("bell")}<span class="dot" data-unread hidden></span></button>
          <div class="dropdown-menu dropdown-menu-end vx-notifs" id="vx-notification-menu" data-notifs></div>
        </div>
        <div class="dropdown">
          <button type="button" class="vx-account-btn" data-bs-toggle="dropdown" aria-expanded="false" aria-controls="vx-account-menu" data-account>
            <span class="vx-avatar" aria-hidden="true" data-avatar></span><span class="visually-hidden" data-account-name></span><span class="visually-hidden"> account menu</span></button>
          <div class="dropdown-menu dropdown-menu-end vx-account-menu" id="vx-account-menu" data-account-menu></div>
        </div>
      </header>
      <main id="main" tabindex="-1"><div class="vx-view" data-view></div></main>
    </div>
  </div>`);

  const viewEl = $("[data-view]", root);
  const drawerEl = $("#vx-drawer", root);
  const drawer = window.bootstrap.Offcanvas.getOrCreateInstance(drawerEl);
  let tooltips = [];

  const initTooltips = () => {
    tooltips.forEach((t) => t.dispose());
    tooltips = document.documentElement.dataset.sidebar === "collapsed"
      ? Array.from(root.querySelectorAll('.vx-sidebar [data-bs-toggle="tooltip"]')).map((el) => new window.bootstrap.Tooltip(el))
      : [];
  };

  const accountMenu = $("[data-account-menu]", root);
  let accountIdentity = "";
  let themePending = false;
  const renderAccount = () => {
    const u = session.user;
    if (!u) return;
    const identity = JSON.stringify([u.id, u.name, u.email, u.role]);
    if (accountIdentity !== identity) {
      accountIdentity = identity;
      const letters = initials(u.name);
      $("[data-avatar]", root).textContent = letters;
      $("[data-account-name]", root).textContent = u.name.split(" ")[0];
      for (const sidebarAccount of root.querySelectorAll("[data-sidebar-account]")) mount(sidebarAccount, html`<span class="vx-avatar" aria-hidden="true">${letters}</span>
        <span class="sidebar-user"><strong>${u.name}</strong> <small>${roleLabel(u.role)}</small></span>
        <span class="visually-hidden">Account settings</span>${icon("arrowUpRight", "sm")}`);
      mount(accountMenu, html`
      <div class="vx-account-identity">
        <span class="vx-avatar" aria-hidden="true">${letters}</span>
        <div class="vx-account-details">
          <strong>${u.name}</strong><span class="vx-account-email">${u.email}</span>
          <span class="vx-role-chip">${u.role === "user" ? "User" : roleLabel(u.role)}</span>
        </div>
      </div>
      <div class="dropdown-divider"></div>
      <div class="vx-quick-theme" role="group" aria-label="Appearance preferences">
        <div class="vx-account-group-label" aria-hidden="true">Theme</div>
        ${themeRows()}
      </div>
      <div class="dropdown-divider"></div>
      <div role="group" aria-label="Account actions">
        ${ACCOUNT_LINKS.map(([href, label, glyph]) => html`<a class="dropdown-item vx-account-row" href="${href}">${icon(glyph, "sm")}<span>${label}</span></a>`)}
        <button type="button" class="dropdown-item vx-account-row" data-logout>${icon("logout", "sm")}<span>Sign out</span></button>
      </div>`);
    }
    selectThemeRow(accountMenu, u.prefs.theme || "light");
  };

  const renderUnread = () => {
    const dot = $("[data-unread]", root);
    const n = session.unread;
    dot.hidden = !n;
    $("[data-bell]", root).setAttribute("aria-label", n ? `Notifications, ${n} unread` : "Notifications");
  };

  const notificationMenu = $("[data-notifs]", root);
  let notificationRequest = 0;
  const loadNotifications = async ({ refocus = false } = {}) => {
    const request = ++notificationRequest;
    const userId = session.user?.id;
    const current = () => request === notificationRequest && session.user?.id === userId && alive();
    if (!refocus) mount(notificationMenu, html`<header><strong>Notifications</strong></header><div class="p-3" role="status">Loading notifications…</div>`);
    try {
      const data = await get("/api/notifications");
      if (!current()) return;
      session.set({ unread: data.unread });
      mount(notificationMenu, html`<header>
        <div><h2 tabindex="-1">Notifications</h2><span class="meta">${data.unread ? `${data.unread} unread` : "You're up to date"}</span></div>
        <div class="vx-notif-actions">
          <button type="button" class="vx-btn sm quiet" data-mark-read ${data.unread ? "" : "disabled"}>Mark all read</button>
          <button type="button" class="vx-btn sm quiet" data-clear-notifs ${data.items.length ? "" : "disabled"}>Clear</button></div></header>
        ${data.items.length ? html`<ul class="list">${data.items.map((n) => {
          const title = NOTIFICATION_TITLES[n.title] ?? n.title;
          const inner = html`<span class="vx-notif-icon">${icon(NOTIFICATION_ICONS[n.kind] ?? "bell", "sm")}${n.read ? "" : html`<span class="pip" aria-hidden="true"></span>`}</span>
            <div><div class="t">${title}</div>${n.body ? html`<p class="b">${n.body}</p>` : ""}
              <div class="w"><time datetime="${n.created_at}" title="${datetime(n.created_at)}">${relative(n.created_at)}</time>
                ${n.read ? "" : html`<span class="vx-notif-unread">Unread</span>`}</div></div>`;
          const link = safePath(n.link);
          return html`<li>${link ? html`<a class="vx-notif ${n.read ? "" : "unread"}" href="${link}">${inner}</a>`
            : html`<div class="vx-notif ${n.read ? "" : "unread"}">${inner}</div>`}</li>`;
        })}</ul>` : html`<div class="vx-notif-empty">
          ${icon("bell")}<strong>No notifications yet</strong><p class="meta">New updates will appear here.</p></div>`}
        <footer><a href="/settings/notifications">Notification settings</a><p>In-app only. Virelix doesn't send email or push notifications.</p></footer>`);
      if (refocus && notificationMenu.classList.contains("show")) $("h2", notificationMenu).focus();
    } catch (err) {
      if (current()) mount(notificationMenu, html`<header><strong>Notifications</strong></header><div class="p-3"><div class="vx-notice danger" role="alert">${icon("alert")}<div>${err.message}</div></div></div>`);
    }
  };

  const refreshUnread = async () => {
    try { const d = await get("/api/notifications", { quiet401: true }); session.set({ unread: d.unread }); renderUnread(); } catch { /* ignore */ }
  };

  // events
  const offs = [];
  offs.push(on(root, "click", "[data-quick-theme]", async (e, btn) => {
    e.stopPropagation();
    if (themePending || btn.getAttribute("aria-pressed") === "true") return;
    const theme = btn.dataset.quickTheme;
    const userId = session.user?.id;
    themePending = true;
    const group = btn.closest(".vx-quick-theme");
    group.setAttribute("aria-busy", "true");
    try {
      const result = await patch("/api/me/prefs", { theme });
      if (session.user?.id !== userId || !alive()) return;
      applyPrefs(result.prefs);
      session.set({ user: { ...session.user, prefs: result.prefs } });
    } catch (err) { toastError(err); }
    finally {
      themePending = false;
      group.removeAttribute("aria-busy");
    }
  }));
  offs.push(on(root, "click", "[data-logout]", async () => {
    try { await post("/api/auth/logout"); } catch { /* session may already be gone */ }
    session.set({ user: null, unread: 0 });
    resetShell();
    navigate("/login", { replace: true });
    toast("You've been signed out.", { tone: "info" });
  }));
  offs.push(on(root, "click", "[data-toggle-sidebar]", async (e, btn) => {
    const next = document.documentElement.dataset.sidebar === "collapsed" ? "expanded" : "collapsed";
    applyPrefs({ sidebar: next });
    lastSidebar = next;
    btn.setAttribute("aria-pressed", String(next === "collapsed"));
    btn.setAttribute("aria-label", next === "collapsed" ? "Expand sidebar" : "Collapse sidebar");
    rebuildNav();
    try {
      const r = await patch("/api/me/prefs", { sidebar: next });
      session.set({ user: { ...session.user, prefs: r.prefs } });
    } catch (err) { toastError(err); }
  }));
  offs.push(on(root, "click", "[data-mark-read]", async () => {
    try { await post("/api/notifications/read", {}); await loadNotifications({ refocus: true }); } catch (err) { toastError(err); }
  }));
  offs.push(on(root, "click", "[data-clear-notifs]", async () => {
    try { await del("/api/notifications"); await loadNotifications({ refocus: true }); } catch (err) { toastError(err); }
  }));
  const bell = $("[data-bell]", root);
  bell.addEventListener("show.bs.dropdown", () => loadNotifications());
  notificationMenu.addEventListener("click", (e) => {
    if (e.target.closest("a[href]")) window.bootstrap.Dropdown.getOrCreateInstance(bell).hide();
  });
  drawerEl.addEventListener("click", (e) => { if (e.target.closest("a[href]")) drawer.hide(); });
  const alive = () => document.body.contains(root);

  function rebuildNav() {
    const isCollapsed = document.documentElement.dataset.sidebar === "collapsed";
    const nav = $("[data-sidebar-nav]", root);
    const scrollTop = nav.scrollTop;
    mount(nav, navGroups(session.user, isCollapsed));
    nav.scrollTop = scrollTop;
    mount($("[data-sidebar-foot]", root), navList(FOOT, isCollapsed));
    markActive(current);
    keepActiveVisible();
    initTooltips();
  }

  function keepActiveVisible() {
    const nav = $("[data-sidebar-nav]", root);
    const active = $('[aria-current="page"]', nav);
    if (!active || !nav.clientHeight) return;
    const item = active.getBoundingClientRect();
    const visible = nav.getBoundingClientRect();
    if (item.top < visible.top + 3) nav.scrollTop += item.top - visible.top - 3;
    else if (item.bottom > visible.bottom - 3) nav.scrollTop += item.bottom - visible.bottom + 3;
  }

  let current = null;
  let lastRefresh = 0;
  function markActive(route) {
    root.querySelectorAll("[data-nav]").forEach((a) => {
      if (a.dataset.nav === route?.nav) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
  }

  let lastSidebar = document.documentElement.dataset.sidebar;
  renderAccount();
  renderUnread();
  initTooltips();
  const unsub = session.subscribe(() => {
    if (!alive()) { unsub(); tooltips.forEach((t) => t.dispose()); return; }
    renderAccount(); renderUnread();
    if (document.documentElement.dataset.sidebar !== lastSidebar) {
      lastSidebar = document.documentElement.dataset.sidebar;
      const btn = $("[data-toggle-sidebar]", root);
      btn.setAttribute("aria-pressed", String(lastSidebar === "collapsed"));
      btn.setAttribute("aria-label", lastSidebar === "collapsed" ? "Expand sidebar" : "Collapse sidebar");
      rebuildNav();
    }
  });

  return {
    viewEl,
    update(route) {
      const changed = current?.nav !== route.nav;
      current = route;
      markActive(route);
      if (changed) keepActiveVisible();
      $("[data-crumb-section]", root).textContent = SECTION(route.nav);
      $("[data-crumb-title]", root).textContent = route.title || "Home";
      // Re-read the account at most every 15 seconds of navigation, and not when the session was
      // read moments ago (the boot that built this shell already did).
      if (Date.now() - lastRefresh > 15000 && sessionAge() > 15000) { lastRefresh = Date.now(); syncSession(); }
    },
    refreshUnread,
  };
}
