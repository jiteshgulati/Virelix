// History-API router with auth/role guards, lazy views and accessible transitions.
import { session } from "./store.js";
import { announce, setTitle } from "./dom.js";
import { applyQueryParams } from "./api.js";

const ROUTES = [
  // public / auth layout
  { path: "/login", view: "auth/login", layout: "auth", guest: true, title: "Sign in" },
  { path: "/register", view: "auth/register", layout: "auth", guest: true, title: "Create account" },
  { path: "/connect-google", view: "auth/connect-google", layout: "auth", auth: true, title: "Connect Google" },
  { path: "/verify-email", view: "auth/verify", layout: "auth", title: "Verify email" },
  { path: "/verify-pending", view: "auth/pending", layout: "auth", title: "Check your email" },
  { path: "/forgot-password", view: "auth/forgot", layout: "auth", title: "Forgot password" },
  { path: "/reset-password", view: "auth/reset", layout: "auth", title: "Choose a new password" },
  { path: "/invite", view: "auth/invite", layout: "auth", title: "Admin invitation" },
  { path: "/terms", view: "auth/terms", layout: "auth", title: "Terms of Service" },
  { path: "/privacy", view: "auth/privacy", layout: "auth", title: "Privacy Policy" },
  { path: "/dev/mailbox", view: "dev/mailbox", layout: "auth", title: "Development mailbox" },
  // workspace
  { path: "/", view: "home", auth: true, nav: "home", title: "" },
  { path: "/search", view: "search", auth: true, nav: "search", title: "Search" },
  { path: "/documents/:id", view: "document", auth: true, nav: "search", title: "Document" },
  { path: "/attachments/:id", view: "document", auth: true, nav: "files", title: "Attachment", kind: "attachment" },
  { path: "/history", view: "history", auth: true, nav: "history", title: "Search history" },
  { path: "/saved", view: "saved", auth: true, nav: "saved", title: "Saved results" },
  { path: "/collections", view: "collections", auth: true, nav: "collections", title: "Collections" },
  { path: "/collections/:id", view: "collection", auth: true, nav: "collections", title: "Collection" },
  { path: "/files", view: "files", auth: true, nav: "files", title: "Your files" },
  { path: "/answers", view: "answers", auth: true, nav: "home", title: "AI Answers" },
  { path: "/research", view: "research", auth: true, nav: "home", title: "Research Mode" },
  { path: "/settings", view: "settings", auth: true, nav: "settings", title: "Settings" },
  { path: "/settings/:section", view: "settings", auth: true, nav: "settings", title: "Settings" },
  { path: "/help", view: "help", auth: true, nav: "help", title: "Help" },
  // admin
  { path: "/admin", view: "admin/overview", auth: true, role: "admin", nav: "admin", title: "Overview" },
  { path: "/admin/documents", view: "admin/documents", auth: true, role: "admin", nav: "admin-docs", title: "Global documents" },
  { path: "/admin/index", view: "admin/index", auth: true, role: "admin", nav: "admin-index", title: "Index management" },
  { path: "/admin/users", view: "admin/users", auth: true, role: "admin", nav: "admin-users", title: "User management" },
  { path: "/admin/analytics", view: "admin/analytics", auth: true, role: "admin", nav: "admin-analytics", title: "Search analytics" },
  { path: "/admin/quality", view: "admin/quality", auth: true, role: "admin", nav: "admin-quality", title: "Search quality" },
  { path: "/admin/system", view: "admin/system", auth: true, role: "admin", nav: "admin-system", title: "System monitoring" },
  // owner
  { path: "/owner/admins", view: "owner/admins", auth: true, role: "owner", nav: "owner-admins", title: "Admin management" },
  { path: "/owner/platform", view: "owner/platform", auth: true, role: "owner", nav: "owner-platform", title: "Ownership & platform" },
].map((r) => ({ ...r, re: new RegExp("^" + r.path.replace(/:(\w+)/g, "(?<$1>[^/]+)") + "/?$") }));

let shell = null;          // { mountView(route), viewEl, update(route) }
let cleanup = null;
let renderToken = 0;
let renderShell = null;    // injected to avoid circular import
let firstRender = true;    // leave focus alone on the initial page load (skip link stays first)
const googlePage = (path) => /^\/(login|register|connect-google)\/?$/.exec(path)?.[1];
const googleDocument = googlePage(location.pathname);

export function configure({ shellFactory }) { renderShell = shellFactory; }

function match(pathname) {
  for (const r of ROUTES) {
    const m = r.re.exec(pathname);
    if (m) return { route: r, params: m.groups || {} };
  }
  return null;
}

export function navigate(to, { replace = false } = {}) {
  const url = new URL(to, location.origin);
  if (url.origin !== location.origin) { location.href = to; return; }
  const target = url.pathname + url.search + url.hash;
  // Each Google intent needs its own document and SDK configuration.
  if (session.googleAuth && googlePage(url.pathname) !== googleDocument) {
    location[replace ? "replace" : "assign"](target);
    return;
  }
  if (target === location.pathname + location.search + location.hash && !replace) return render();
  history[replace ? "replaceState" : "pushState"]({}, "", target);
  return render();
}

export function currentPath() { return location.pathname + location.search; }

export function updateQuery(params, { replace = true } = {}) {
  const url = new URL(location.href);
  applyQueryParams(url.searchParams, params);
  // Replacing keeps this entry's state (e.g. the search submission ID); a new entry starts empty.
  history[replace ? "replaceState" : "pushState"](replace ? (history.state || {}) : {}, "", url.pathname + url.search);
}

async function loadView(name) {
  const mod = await import(`../views/${name}.js`);
  return mod.default;
}

export async function render() {
  const token = ++renderToken;
  const found = match(location.pathname);
  const root = document.getElementById("root");
  const user = session.user;

  if (found?.route.auth && !user) {
    const next = encodeURIComponent(location.pathname + location.search);
    return navigate(`/login${location.pathname === "/" ? "" : `?next=${next}`}`, { replace: true });
  }
  if (found?.route.guest && user) {
    return navigate("/", { replace: true });
  }

  cleanup?.();
  cleanup = null;
  const focusAtNavigation = document.activeElement;

  let route = found?.route;
  let viewName = route?.view || "notfound";
  let layout = route?.layout || (user ? "app" : "auth");
  if (route?.role && !session.hasRole(route.role)) viewName = "forbidden";

  let container;
  if (layout === "auth") {
    shell = null;
    root.replaceChildren();
    container = root;
  } else {
    if (!shell) shell = renderShell(root);
    shell.update(route || { nav: null, title: "Not found" });
    container = shell.viewEl;
    container.className = "vx-view";
  }

  const disposers = [];
  const ctx = {
    params: found?.params || {},
    query: new URLSearchParams(location.search),
    route: route || {},
    navigate,
    isCurrent: () => token === renderToken,
    onCleanup(dispose) {
      if (token === renderToken) disposers.push(dispose);
      else dispose();
    },
  };

  let view;
  try {
    view = await loadView(viewName);
  } catch (err) {
    console.error(err);
    view = await loadView("error");
  }
  if (token !== renderToken) return;
  container.replaceChildren();
  setTitle(route?.title ?? "Not found");
  cleanup = () => {
    for (const dispose of disposers.splice(0)) {
      try { dispose(); } catch (err) { console.error(err); }
    }
  };
  try {
    const result = await view(container, ctx);
    if (typeof result === "function") ctx.onCleanup(result);
    if (!ctx.isCurrent()) return;
  } catch (err) {
    console.error(err);
    if (!ctx.isCurrent()) return;
    cleanup?.();
    const errorView = await loadView("error");
    if (!ctx.isCurrent()) return;
    errorView(container, { ...ctx, error: err });
  }
  window.scrollTo({ top: 0 });
  const heading = container.querySelector("h1");
  const focus = document.activeElement;
  // An asynchronous view can finish after the user has moved into the
  // persistent sidebar or top bar. Keep that newer interaction in focus.
  if (heading && !firstRender && !container.contains(focus) && (focus === focusAtNavigation || focus === document.body)) {
    heading.setAttribute("tabindex", "-1");
    heading.focus({ preventScroll: true });
  }
  firstRender = false;
  announce(document.title);
}

export function startRouter() {
  window.addEventListener("popstate", render);
  document.addEventListener("click", (e) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest("a[href]");
    if (!a || a.target || a.hasAttribute("download") || a.dataset.native !== undefined) return;
    const url = new URL(a.href, location.href);
    if (url.hash && url.pathname === location.pathname && url.search === location.search) {
      // In-page anchor (e.g. the skip link): move focus, don't re-render.
      const target = document.getElementById(decodeURIComponent(url.hash.slice(1)));
      if (target) { e.preventDefault(); target.focus(); target.scrollIntoView({ block: "start" }); }
      return;
    }
    if (url.origin !== location.origin || url.pathname.startsWith("/api/") || url.pathname.startsWith("/assets/")) return;
    e.preventDefault();
    navigate(url.pathname + url.search + url.hash);
  });
  return render();
}

export function resetShell() { shell = null; }
