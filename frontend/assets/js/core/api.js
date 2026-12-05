// Fetch wrapper: JSON in/out, CSRF header on state-changing requests, typed errors.
export class ApiError extends Error {
  constructor(status, code, message, extra = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = extra.fields || {};
    this.extra = extra;
  }
}

const listeners = new Set();
export const onUnauthenticated = (fn) => listeners.add(fn);

function csrfToken() {
  return document.cookie.match(/(?:^|;\s*)vx_csrf=([A-Za-z0-9_-]{32})(?:;|$)/)?.[1] || "";
}

let sessionRequest;
let sessionReadAt = 0;
/** Milliseconds since the session was last read from the server (Infinity before the first read). */
export const sessionAge = () => (sessionReadAt ? Date.now() - sessionReadAt : Infinity);

export function getSession() {
  if (!sessionRequest) {
    const read = () => api("/api/auth/session", { quiet401: true }).then((s) => { sessionReadAt = Date.now(); return s; });
    // Cookies are shared across tabs. Serialize cookie-less bootstrap requests
    // so each later tab sends the cookie installed by the preceding one.
    sessionRequest = (csrfToken() || !navigator.locks
      ? read() : navigator.locks.request("virelix-session-bootstrap", read))
      .finally(() => { sessionRequest = null; });
  }
  return sessionRequest;
}

async function ensureCsrf() {
  if (!csrfToken()) await getSession();
  if (!csrfToken()) {
    throw new ApiError(403, "csrf_unavailable", "Virelix couldn't start a secure session. Allow cookies for this site and try again.");
  }
}

const forbiddenListeners = new Set();
export const onForbidden = (fn) => forbiddenListeners.add(fn);

export async function api(path, { method = "GET", body, rawBody, file, filename, signal, quiet401 = false, headers: extra = {} } = {}) {
  const headers = { Accept: "application/json", ...extra };
  const init = { method, headers, credentials: "same-origin", signal };
  const mutating = method !== "GET" && method !== "HEAD";
  if (mutating) {
    await ensureCsrf();
    headers["X-CSRF-Token"] = csrfToken();
  }
  if (file) {
    headers["Content-Type"] = "text/plain";
    headers["X-Filename"] = encodeURIComponent(filename || file.name || "document.txt");
    init.body = file instanceof ArrayBuffer ? file : await file.arrayBuffer();
  } else if (rawBody !== undefined) {
    init.body = rawBody;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  let resp;
  try {
    resp = await fetch(path, init);
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new ApiError(0, "network_error", "Can't reach the Virelix server. Check that it is running and try again.");
  }
  let data = null;
  const text = await resp.text();
  if (text) {
    try { data = JSON.parse(text); } catch { data = null; }
  }
  if (!resp.ok) {
    const e = data?.error || {};
    const { code, message, ...extra } = e;
    if (mutating && resp.status === 403 && code === "csrf_failed") {
      // Refresh session state for the next deliberate action. Never replay a mutation.
      await getSession();
      if (csrfToken()) throw new ApiError(403, code, "Your session was refreshed. Submit again to continue.", extra);
      throw new ApiError(403, "csrf_unavailable", "Virelix couldn't refresh this session. Allow cookies for this site and try again.");
    }
    const error = new ApiError(resp.status, code || "http_error", message || `Request failed (${resp.status}).`, extra);
    if (resp.status === 401 && !quiet401) listeners.forEach((fn) => fn(error));
    if (resp.status === 403 && error.code === "forbidden") forbiddenListeners.forEach((fn) => fn(error));
    throw error;
  }
  return data;
}

export const get = (p, o) => api(p, o);
export const post = (p, body, o = {}) => api(p, { ...o, method: "POST", body: body ?? {} });
export const patch = (p, body, o = {}) => api(p, { ...o, method: "PATCH", body });
export const del = (p, o = {}) => api(p, { ...o, method: "DELETE" });
export const upload = (p, file, o = {}) => api(p, { ...o, method: "POST", file });

export function applyQueryParams(searchParams, params) {
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "" || (Array.isArray(v) && !v.length)) searchParams.delete(k);
    else searchParams.set(k, Array.isArray(v) ? v.join(",") : String(v));
  }
}

export function qs(params) {
  const searchParams = new URLSearchParams();
  applyQueryParams(searchParams, params);
  const s = searchParams.toString();
  return s ? `?${s}` : "";
}
