// Offline mutation queue for Fryday.
// Operational writes (tasks, blockers, EOD, notifications, kudos) are stored in
// localStorage while the network is unavailable and replayed in order on reconnect.
// Admin/security/upload actions are intentionally never queued.

const QUEUE_KEY = "fryday_offline_queue_v1";
const MAX_QUEUE = 50;
const TOKEN_KEY = "fryday_token";
const CSRF_KEY = "fryday_csrf";

const QUEUEABLE_PREFIXES = [
  "/api/tasks",
  "/api/blockers",
  "/api/uploads/eod-single",
  "/api/notifications",
  "/api/challenges/kudos",
];

const NEVER_QUEUE = [
  "/api/auth/",
  "/api/users",
  "/api/system/",
  "/api/backups",
  "/api/config-center",
  "/api/settings",
  "/api/mcp",
  "/api/ai/",
  "/api/uploads/batches",
  "/api/uploads/scrum",
  "/api/uploads/hrms",
  "/api/uploads/eod-bulk",
  "/api/employees/import",
];

export function isQueueableMutation(path, method, isFormData = false) {
  if (isFormData) return false;
  if (!["POST", "PUT", "PATCH", "DELETE"].includes((method || "").toUpperCase())) return false;
  if (!path || !path.startsWith("/api/")) return false;
  if (NEVER_QUEUE.some((prefix) => path.startsWith(prefix))) return false;
  return QUEUEABLE_PREFIXES.some((prefix) => path.startsWith(prefix));
}

function readQueue() {
  try {
    const raw = localStorage.getItem(QUEUE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function currentUserIdentity() {
  try {
    const raw = localStorage.getItem("fryday_user") || localStorage.getItem("teampulse_user");
    const user = raw ? JSON.parse(raw) : null;
    return user && (user.id || user.email) ? String(user.id || user.email) : null;
  } catch {
    return null;
  }
}

// Queue entries are owner-scoped so one signed-in user can never replay another
// user's pending writes after switching accounts on the same device. Legacy
// entries without an owner are kept (never deleted) and simply skipped.

function writeQueue(items) {
  try {
    localStorage.setItem(QUEUE_KEY, JSON.stringify(items.slice(0, MAX_QUEUE)));
    return true;
  } catch {
    // Storage full / private mode: report failure so the UI does not claim success.
    return false;
  }
}

function removeFromQueue(id) {
  writeQueue(readQueue().filter((item) => item.id !== id));
}

export function getQueuedCount() {
  const owner = currentUserIdentity();
  if (!owner) return 0;
  return readQueue().filter((item) => item.owner_id === owner).length;
}

export function enqueueMutation({ path, method, body, headers }) {
  const owner = currentUserIdentity();
  if (!owner) return null;
  const queue = readQueue();
  const item = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    owner_id: owner,
    path,
    method: (method || "POST").toUpperCase(),
    body: typeof body === "string" ? body : body ? JSON.stringify(body) : null,
    headers: { "Content-Type": "application/json", ...(headers || {}) },
    created_at: new Date().toISOString(),
  };
  // Collapse exact duplicates queued by a double click (same owner only).
  if (queue.some((q) => q.owner_id === owner && q.path === item.path && q.method === item.method && q.body === item.body)) {
    return item;
  }
  if (queue.length >= MAX_QUEUE) {
    // Never pretend a change was saved when the queue is full.
    return null;
  }
  queue.push(item);
  return writeQueue(queue) ? item : null;
}

function currentToken() {
  return localStorage.getItem(TOKEN_KEY) || localStorage.getItem("teampulse_token");
}

function currentCsrf() {
  const match =
    document.cookie.match(/(?:^|; )Fryday_csrf=([^;]*)/) ||
    document.cookie.match(/(?:^|; )teampulse_csrf=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : localStorage.getItem(CSRF_KEY) || localStorage.getItem("teampulse_csrf");
}

let flushing = false;

/**
 * Replay queued mutations in order. Stops on the first network/server failure so
 * the remaining queue survives; drops permanent client errors (4xx) so a bad
 * payload cannot block the queue forever.
 */
export async function flushQueue() {
  if (flushing || !navigator.onLine) return { synced: 0, failed: 0, remaining: getQueuedCount() };
  if (!currentToken()) return { synced: 0, failed: 0, remaining: getQueuedCount() };
  const owner = currentUserIdentity();
  if (!owner) return { synced: 0, failed: 0, remaining: 0 };

  flushing = true;
  let synced = 0;
  let failed = 0;
  try {
    // Re-read the queue each round so a mutation enqueued during the network
    // await is never overwritten by a stale copy.
    for (;;) {
      const queue = readQueue();
      const item = queue.find((entry) => entry.owner_id === owner);
      if (!item) break;
      const headers = { ...(item.headers || {}) };
      headers.Authorization = `Bearer ${currentToken()}`;
      const csrf = currentCsrf();
      if (csrf) headers["X-CSRF-Token"] = csrf;
      try {
        const res = await fetch(item.path, {
          method: item.method,
          headers,
          body: item.body,
          credentials: "same-origin",
        });
        if (res.ok) {
          synced += 1;
          removeFromQueue(item.id);
          continue;
        }
        if (res.status === 401) {
          // Session expired: stop, keep the queue and ask the app to re-auth.
          window.dispatchEvent(new CustomEvent("fryday:unauthorized"));
          break;
        }
        const retryable = res.status === 408 || res.status === 425 || res.status === 429 || res.status >= 500;
        if (retryable) break;
        // Other 4xx: the server rejected this payload permanently.
        failed += 1;
        removeFromQueue(item.id);
      } catch {
        break;
      }
    }
  } finally {
    flushing = false;
  }

  const remaining = getQueuedCount();
  window.dispatchEvent(
    new CustomEvent("fryday:offline-synced", { detail: { synced, failed, remaining } })
  );
  return { synced, failed, remaining };
}

export function initOfflineSync() {
  const run = () => {
    flushQueue().catch(() => {});
  };
  window.addEventListener("online", run);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && navigator.onLine) run();
  });
  // Retry once after boot when a session is already present.
  if (navigator.onLine && currentToken()) setTimeout(run, 2500);
}
