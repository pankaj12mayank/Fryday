// Centralized API client for Fryday with CSRF token handling and session management

import { enqueueMutation, isQueueableMutation } from "./offline.js";

const TOKEN_KEY = "fryday_token";
const USER_KEY = "fryday_user";
const CSRF_KEY = "fryday_csrf";

function getCookie(name) {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || localStorage.getItem("teampulse_token");
}

function getCsrfToken() {
  return getCookie("Fryday_csrf") || getCookie("teampulse_csrf") || localStorage.getItem(CSRF_KEY);
}

export function getStoredUser() {
  try {
    const raw = localStorage.getItem(USER_KEY) || localStorage.getItem("teampulse_user");
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function setAuthSession(token, user, csrfToken = null) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
  if (csrfToken) localStorage.setItem(CSRF_KEY, csrfToken);
}

export function clearAuthSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
  localStorage.removeItem(CSRF_KEY);
  localStorage.removeItem("teampulse_token");
  localStorage.removeItem("teampulse_user");
  localStorage.removeItem("teampulse_csrf");
  // Do not leave cached HR/PMO API responses on a shared machine after sign-out.
  try {
    navigator.serviceWorker?.controller?.postMessage({ type: "fryday:purge-api-cache" });
  } catch {
    // service worker unavailable
  }
}

async function handleResponse(res) {
  if (res.status === 401) {
    clearAuthSession();
    window.dispatchEvent(new CustomEvent("fryday:unauthorized"));
  }
  const contentType = res.headers.get("content-type") || "";
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    if (contentType.includes("application/json")) {
      const data = await res.json().catch(() => null);
      if (data?.detail) {
        msg = Array.isArray(data.detail)
          ? data.detail.map((d) => `${d.loc?.slice(-1)[0] || "field"}: ${d.msg}`).join("; ")
          : String(data.detail);
      }
    } else {
      const txt = await res.text().catch(() => "");
      if (txt) msg = txt;
    }
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  if (contentType.includes("application/json")) {
    return res.json();
  }
  return res;
}

export async function apiFetch(path, options = {}) {
  const token = getToken();
  const method = (options.method || "GET").toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  const isFormData = options.body instanceof FormData;
  if (!isFormData && options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const body =
    options.body && !isFormData && typeof options.body !== "string"
      ? JSON.stringify(options.body)
      : options.body;

  let res;
  try {
    res = await fetch(path, { ...options, credentials: "same-origin", headers, body });
  } catch (err) {
    const offlineErr = new Error(
      navigator.onLine
        ? "The server could not be reached. Check your connection and try again."
        : "You are offline. This action needs a connection before it can be saved."
    );
    offlineErr.cause = err;
    offlineErr.offline = true;
    // A network failure means the server was not reached, regardless of what
    // navigator.onLine says (it is always true in the desktop shell).
    if (isQueueableMutation(path, method, isFormData)) {
      const item = enqueueMutation({ path, method, body, headers: { "Content-Type": "application/json" } });
      if (item) {
        window.dispatchEvent(new CustomEvent("fryday:offline-queued", { detail: { item } }));
        return { queued: true, offline: true, path, method };
      }
    }
    throw offlineErr;
  }
  return handleResponse(res);
}

/** Like apiFetch, but also returns response metadata (e.g. X-Total-Count). */
export async function apiFetchMeta(path, options = {}) {
  const token = getToken();
  const method = (options.method || "GET").toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  const isFormData = options.body instanceof FormData;
  if (!isFormData && options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const body =
    options.body && !isFormData && typeof options.body !== "string"
      ? JSON.stringify(options.body)
      : options.body;

  let res;
  try {
    res = await fetch(path, { ...options, credentials: "same-origin", headers, body });
  } catch (err) {
    const offlineErr = new Error(
      navigator.onLine
        ? "The server could not be reached. Check your connection and try again."
        : "You are offline. This view needs cached data or a connection."
    );
    offlineErr.cause = err;
    offlineErr.offline = true;
    throw offlineErr;
  }
  const data = await handleResponse(res);
  const total = Number(res.headers.get("X-Total-Count"));
  return { data, total: Number.isFinite(total) ? total : null, headers: res.headers };
}

export async function apiDownload(path, fallbackFilename) {
  const token = getToken();
  const res = await fetch(path, {
    credentials: "same-origin",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  await handleResponse(res);
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") || "";
  const match = cd.match(/filename="?([^"]+)"?/i);
  const filename = match ? match[1] : fallbackFilename;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
