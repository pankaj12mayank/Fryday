// Step 4: Fryday Global Component Core (js/core.js)
// Replaces all ad-hoc loaders, toasts, modals, drawers, confirmations, pagination, filters, and tilt cards.

const activeCharts = new Map();
const chartConfigs = new Map();
let logoUid = 0;
let loaderCount = 0;

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

export function el(tag, className = "", html = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (html !== null && html !== undefined) node.innerHTML = html;
  return node;
}

export function esc(val) {
  if (val === null || val === undefined) return "";
  return String(val)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function todayIso() {
  return new Date().toISOString().slice(0, 10);
}

export function currentMonthIso() {
  return new Date().toISOString().slice(0, 7);
}

/* Role Helpers (supports current backend RBAC + Fryday taxonomy seamlessly) */
export const isSuperAdmin = (u) => u?.role === "super_admin";
export const isPM = (u) => u?.role === "project_manager";
export const isHR = (u) => u?.role === "hr";

/* Exact Fryday Brand Logo + Wordmark */
export function logoSvg(size = 34) {
  const g = `fry_g_${logoUid++}`;
  return `<svg width="${size}" height="${size}" viewBox="0 0 40 40" role="img" aria-label="Fryday"><defs><linearGradient id="${g}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff6b35"/><stop offset="1" stop-color="#ffb020"/></linearGradient></defs><rect width="40" height="40" rx="11" fill="url(#${g})"/><path d="M13 10.5h15v5H18.5v4H26v5h-7.5v6H13z" fill="#1b1206"/><circle cx="29.5" cy="29.5" r="3.4" fill="#1b1206"/></svg>`;
}

export const WORDMARK_HTML = `<span class="wm">fryday<i>.</i></span>`;

/* 3D Rotating Cube Loader Overlay */
export const loader = {
  show() {
    loaderCount += 1;
    $("#ld")?.classList.add("on");
  },
  hide(force = false) {
    loaderCount = force ? 0 : Math.max(0, loaderCount - 1);
    if (loaderCount === 0) $("#ld")?.classList.remove("on");
  },
  pulse(ms = 320) {
    this.show();
    return new Promise((resolve) =>
      setTimeout(() => {
        this.hide();
        resolve();
      }, ms)
    );
  },
};

export async function withLoader(promiseOrFn) {
  loader.show();
  try {
    return typeof promiseOrFn === "function" ? await promiseOrFn() : await promiseOrFn;
  } finally {
    loader.hide();
  }
}

/* Toast Notifications (top-right stack, 3s auto-dismiss, 3D slide-in) */
export function toast(msg, type = "info") {
  const stack = $("#ts");
  if (!stack) return;
  const clsMap = {
    success: "ok",
    ok: "ok",
    warn: "wr",
    warning: "wr",
    wr: "wr",
    error: "er",
    danger: "er",
    er: "er",
    info: "in",
  };
  const cls = clsMap[type] || "in";
  const node = el("div", `to glass ${cls}`, esc(msg));
  node.setAttribute("role", "status");
  stack.append(node);
  setTimeout(() => {
    node.style.opacity = "0";
    node.style.transition = "0.4s";
    setTimeout(() => node.remove(), 400);
  }, 3000);
}

/* Glass Confirm Modal (supports danger variant) */
export function confirmBox(title, msg, onOk, danger = false) {
  const cf = $("#cf");
  if (!cf) return;
  $("#ct").textContent = title;
  $("#cm").textContent = msg;
  const yes = $("#cy");
  const no = $("#cn");
  yes.className = `btn ${danger ? "dg" : "pri"}`;
  yes.textContent = danger ? "Confirm" : "Proceed";
  cf.classList.add("on");
  const close = () => cf.classList.remove("on");
  no.onclick = close;
  yes.onclick = async () => {
    close();
    if (typeof onOk === "function") await onOk();
  };
}

/* Generic Modal & Slide-Over Evidence Drawer */
let lastFocusedElement = null;

export function openModal(title, htmlContent) {
  lastFocusedElement = document.activeElement;
  $("#modal-title").textContent = title;
  $("#modal-body").innerHTML = htmlContent;
  $("#modal-backdrop").classList.add("on");
  setTimeout(() => {
    const body = $("#modal-body");
    const target = body?.querySelector("input, select, textarea, button, a[href]") || $("#modal-close");
    target?.focus?.();
  }, 0);
}

export function closeModal() {
  $("#modal-backdrop")?.classList.remove("on");
  const body = $("#modal-body");
  if (body) body.innerHTML = "";
  if (lastFocusedElement && document.contains(lastFocusedElement)) {
    lastFocusedElement.focus();
  }
  lastFocusedElement = null;
}

// Keep keyboard focus inside an open modal.
document.addEventListener("keydown", (event) => {
  if (event.key !== "Tab") return;
  const modal = document.getElementById("modal-backdrop");
  if (!modal?.classList.contains("on")) return;
  const focusables = [...modal.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')].filter(
    (node) => !node.disabled && node.offsetParent !== null
  );
  if (!focusables.length) return;
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
});

export function openDrawer(title, htmlContent) {
  $("#drawer-title").textContent = title;
  $("#drawer-body").innerHTML = htmlContent;
  $("#drawer-backdrop").classList.add("on");
}

export function closeDrawer() {
  $("#drawer-backdrop")?.classList.remove("on");
  const body = $("#drawer-body");
  if (body) body.innerHTML = "";
}

/* Unified Pagination Bar ("x-y of N", 5/10/20 select, prev/next, ellipsis) */
export function pager(total, page, size, onPageChange) {
  const totalPages = Math.max(1, Math.ceil(total / size));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const wrap = el("div", "pg");
  const start = total ? (safePage - 1) * size + 1 : 0;
  const end = Math.min(total, safePage * size);
  wrap.append(el("span", "mu", `${start}–${end} of ${total}`));

  const sz = el(
    "select",
    "",
    [5, 10, 20].map((n) => `<option value="${n}" ${n === size ? "selected" : ""}>${n} / page</option>`).join("")
  );
  sz.setAttribute("aria-label", "Rows per page");
  sz.onchange = () => onPageChange(1, Number(sz.value));
  wrap.append(sz);

  const addBtn = (label, targetPage, active = false, disabled = false) => {
    const b = el("button", `btn${active ? " on" : ""}`, String(label));
    b.type = "button";
    b.disabled = disabled;
    if (!disabled) b.onclick = () => onPageChange(targetPage, size);
    wrap.append(b);
  };

  addBtn("‹", safePage - 1, false, safePage <= 1);
  let lastShown = 0;
  for (let i = 1; i <= totalPages; i++) {
    if (i === 1 || i === totalPages || Math.abs(i - safePage) < 2) {
      if (lastShown && i - lastShown > 1) {
        wrap.append(el("span", "mu", "…"));
      }
      addBtn(i, i, i === safePage, false);
      lastShown = i;
    }
  }
  addBtn("›", safePage + 1, false, safePage >= totalPages);
  return wrap;
}

/* 3D Hover Tilt & KPI Count-Up */
export function tilt(root = document) {
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  root.querySelectorAll(".tilt").forEach((card) => {
    card.onmousemove = (ev) => {
      const r = card.getBoundingClientRect();
      const x = (ev.clientX - r.left) / r.width - 0.5;
      const y = (ev.clientY - r.top) / r.height - 0.5;
      card.style.transform = `perspective(700px) rotateY(${(x * 14).toFixed(2)}deg) rotateX(${(-y * 14).toFixed(2)}deg) translateZ(8px)`;
    };
    card.onmouseleave = () => {
      card.style.transform = "";
    };
  });
}

export function countUp(root = document) {
  root.querySelectorAll(".kv[data-v]").forEach((node) => {
    const target = Number(node.dataset.v || 0);
    const suffix = node.dataset.suffix || "";
    const decimals = Number(node.dataset.dec || 0);
    if (!target || Number.isNaN(target)) {
      node.textContent = decimals ? target.toFixed(decimals) + suffix : String(target) + suffix;
      return;
    }
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      node.textContent = (decimals ? target.toFixed(decimals) : Math.round(target)) + suffix;
      return;
    }
    let step = 0;
    const steps = 20;
    const timer = setInterval(() => {
      step += 1;
      const val = (target * step) / steps;
      node.textContent = (decimals ? val.toFixed(decimals) : Math.round(val)) + suffix;
      if (step >= steps) {
        clearInterval(timer);
        node.textContent = (decimals ? target.toFixed(decimals) : target) + suffix;
      }
    }, 24);
  });
}

/* Inline Validation & Shake */
export function shakeField(fieldEl, msg) {
  if (!fieldEl) return;
  fieldEl.classList.add("bad");
  const em = fieldEl.querySelector(".em");
  if (em) em.textContent = msg;
  fieldEl.classList.remove("shk");
  void fieldEl.offsetWidth;
  fieldEl.classList.add("shk");
}

export function clearFieldError(fieldEl) {
  if (!fieldEl) return;
  fieldEl.classList.remove("bad");
  const em = fieldEl.querySelector(".em");
  if (em) em.textContent = "";
}

/* Reusable Empty, Error & Skeleton States */
export function skeletonHtml(rows = 4) {
  return `<div class="glass card-pad">${Array.from({ length: rows }, () => `<div class="skel"></div>`).join("")}</div>`;
}

export function emptyState(msg = "No records found.") {
  return `<div class="empty-state">${esc(msg)}</div>`;
}

export function errorState(msg = "Something went wrong.") {
  return `<div class="alert alert-er">${esc(msg)}</div>`;
}

/* 6-Box OTP Input Binder */
export function bindOtpInputs(container) {
  container.innerHTML = "";
  for (let i = 0; i < 6; i++) {
    const inp = el("input");
    inp.type = "text";
    inp.maxLength = 1;
    inp.inputMode = "numeric";
    inp.setAttribute("aria-label", `Verification digit ${i + 1}`);
    inp.oninput = () => {
      inp.value = inp.value.replace(/\D/g, "");
      if (inp.value && inp.nextSibling) inp.nextSibling.focus();
    };
    inp.onkeydown = (e) => {
      if (e.key === "Backspace" && !inp.value && inp.previousSibling) {
        inp.previousSibling.focus();
      }
    };
    inp.onpaste = (e) => {
      const txt = (e.clipboardData?.getData("text") || "").replace(/\D/g, "").slice(0, 6);
      if (txt.length === 6) {
        e.preventDefault();
        [...container.children].forEach((c, idx) => {
          c.value = txt[idx] || "";
        });
        container.lastChild?.focus();
      }
    };
    container.append(inp);
  }
}

/* Status & Score Tags */
export function statusBadge(status) {
  const s = String(status || "").toLowerCase();
  const okSet = new Set(["approved", "finalized", "verified", "completed", "present", "matched", "processed", "active", "outstanding", "ready"]);
  const wrSet = new Set(["pending", "partial", "half_day", "on_leave", "wfh", "in_progress", "in_review", "hr_approved", "pmo_approved", "submitted", "exceeds_expectations", "manual_matched", "med"]);
  const erSet = new Set(["unmatched", "flagged", "rejected", "absent", "blocked", "needs_rework", "needs_improvement", "needs_revision", "missing", "open", "high", "inactive", "ambiguous", "failed"]);
  const cls = okSet.has(s) ? "ok" : wrSet.has(s) ? "wr" : erSet.has(s) ? "er" : "ne";
  return `<span class="tag ${cls}">${esc(s.replace(/_/g, " ") || "-")}</span>`;
}

export function scoreBadge(score) {
  const n = Number(score || 0);
  const cls = n >= 85 ? "ok" : n >= 65 ? "wr" : "er";
  return `<span class="tag ${cls}">${n.toFixed(1)}</span>`;
}

/* Theme-Aware Chart.js Registry (Step 6) */
export function getChartPalette() {
  const cs = getComputedStyle(document.documentElement);
  return {
    text: cs.getPropertyValue("--tx").trim() || "#f4f1ec",
    muted: cs.getPropertyValue("--mu").trim() || "#a39e95",
    border: cs.getPropertyValue("--bd").trim() || "rgba(255,255,255,0.12)",
    orange: cs.getPropertyValue("--ac").trim() || "#ff6b35",
    amber: cs.getPropertyValue("--ac2").trim() || "#ffb020",
    teal: cs.getPropertyValue("--ok").trim() || "#2dd4bf",
    danger: cs.getPropertyValue("--er").trim() || "#f87171",
  };
}

function applyThemeToChartConfig(config) {
  const pal = getChartPalette();
  const cloned = { ...config };
  const opts = { ...(cloned.options || {}) };
  opts.maintainAspectRatio = false;
  opts.plugins = {
    ...(opts.plugins || {}),
    legend: {
      ...(opts.plugins?.legend || {}),
      labels: {
        color: pal.text,
        font: { family: "Plus Jakarta Sans, sans-serif", size: 12 },
        ...(opts.plugins?.legend?.labels || {}),
      },
    },
  };
  if (cloned.type !== "doughnut" && cloned.type !== "pie") {
    opts.scales = {
      ...(opts.scales || {}),
      x: {
        ...(opts.scales?.x || {}),
        ticks: { color: pal.muted, ...(opts.scales?.x?.ticks || {}) },
        grid: { color: pal.border, ...(opts.scales?.x?.grid || {}) },
      },
      y: {
        ...(opts.scales?.y || {}),
        ticks: { color: pal.muted, ...(opts.scales?.y?.ticks || {}) },
        grid: { color: pal.border, ...(opts.scales?.y?.grid || {}) },
      },
    };
  }
  cloned.options = opts;
  return cloned;
}

export function destroyAllCharts() {
  for (const chart of activeCharts.values()) {
    chart.destroy();
  }
  activeCharts.clear();
  chartConfigs.clear();
}

export function renderChart(canvasId, config) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof window.Chart === "undefined") return null;
  if (activeCharts.has(canvasId)) {
    activeCharts.get(canvasId).destroy();
    activeCharts.delete(canvasId);
  }
  chartConfigs.set(canvasId, config);
  const themedConfig = applyThemeToChartConfig(config);
  const chart = new window.Chart(canvas.getContext("2d"), themedConfig);
  activeCharts.set(canvasId, chart);
  return chart;
}

export function refreshChartsOnTheme() {
  for (const [id, cfg] of chartConfigs.entries()) {
    const canvas = document.getElementById(id);
    if (!canvas) continue;
    if (activeCharts.has(id)) {
      activeCharts.get(id).destroy();
    }
    const chart = new window.Chart(canvas.getContext("2d"), applyThemeToChartConfig(cfg));
    activeCharts.set(id, chart);
  }
}
