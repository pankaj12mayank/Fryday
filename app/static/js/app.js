import { apiFetch, clearAuthSession, getStoredUser, getToken, setAuthSession } from "./api.js";
import { openCommandPalette } from "./command_palette.js";
import { flushQueue, getQueuedCount, initOfflineSync } from "./offline.js";
import {
  $,
  WORDMARK_HTML,
  bindOtpInputs,
  clearFieldError,
  closeDrawer,
  closeModal,
  confirmBox,
  countUp,
  destroyAllCharts,
  esc,
  loader,
  logoSvg,
  openModal,
  refreshChartsOnTheme,
  shakeField,
  tilt,
  toast,
} from "./core.js";
import { renderAuditLogsView, renderBackupsView, renderConfigCenterView, renderMcpView, renderSmartAssistView, renderUsersView } from "./views/admin.js";
import { challengeSidebarChip, resetChallengeSidebarChip } from "./views/challenge_ui.js";
import { renderDailyMonitorView } from "./views/daily_monitor.js";
import { renderEmployeeDashboard } from "./views/employee_dashboard.js";
import { renderEmployeesView } from "./views/employees.js";
import { renderHrDashboard } from "./views/hr_dashboard.js";
import { renderHrEvaluationsView } from "./views/hr_evaluations.js";
import { renderAdminHubView, renderEvaluateHubView } from "./views/hubs.js";
import { renderMonthlyEvalView } from "./views/monthly_eval.js";
import { renderMyEodView } from "./views/my_eod.js";
import { renderOverview } from "./views/overview.js";
import { renderPmoDashboard } from "./views/pmo_dashboard.js";
import { renderPmoEvaluationsView } from "./views/pmo_evaluations.js";
import { renderReportsView } from "./views/reports.js";
import { renderTasksView } from "./views/tasks.js";
import { renderTeamAnalyticsView } from "./views/team_analytics.js";
import { renderTodayView } from "./views/today.js";
import { renderUploadsView } from "./views/uploads.js";

/* Map backend roles onto Fryday UI taxonomy */
function uiRoleKey(backendRole) {
  if (backendRole === "super_admin") return "sa";
  if (backendRole === "project_manager") return "pm";
  if (backendRole === "hr") return "hr";
  if (backendRole === "employee") return "emp";
  return "unknown";
}

function uiRoleLabel(backendRole) {
  const k = uiRoleKey(backendRole);
  if (k === "sa") return "Super Admin";
  if (k === "pm") return "PMO / Project Manager";
  if (k === "hr") return "HR";
  if (k === "emp") return "Employee";
  return "Unknown Role";
}

const ROLE_NAV = {
  sa: [
    ["today", "Today", "☀️"],
    ["daily_monitor", "Cockpit", "🚨"],
    ["employees", "People", "👥"],
    ["uploads", "Uploads", "📄"],
    ["tasks", "Tasks", "📌"],
    ["evaluate", "Evaluate", "⭐"],
    ["reports", "Reports", "📊"],
    ["admin_hub", "Admin", "⚙️"],
  ],
  pm: [
    ["today", "Today", "☀️"],
    ["daily_monitor", "Cockpit", "🚨"],
    ["employees", "Team", "👥"],
    ["scrum_upload", "Uploads", "📄"],
    ["tasks", "Tasks", "📌"],
    ["evaluate", "Evaluate", "⭐"],
    ["reports", "Reports", "📊"],
    ["admin_hub", "Admin", "⚙️"],
  ],
  hr: [
    ["today", "Today", "☀️"],
    ["daily_monitor", "Cockpit", "🚨"],
    ["employees", "People", "👥"],
    ["hrms_upload", "HRMS Upload", "🗂️"],
    ["evaluate", "Evaluate", "⭐"],
    ["reports", "Reports", "📊"],
  ],
  emp: [
    ["today", "Today", "☀️"],
    ["tasks", "My Tasks", "📌"],
    ["my_eod", "My EOD", "📝"],
    ["reports", "My Reports", "📊"],
    ["employee_dashboard", "Profile", "👤"],
  ],
};

function renderForbiddenView(container, { user, navigate }) {
  container.innerHTML = `<div class="pv glass card-pad" style="max-width:560px;margin:40px auto;text-align:center;">
    <div class="kv mu" style="font-size:48px;">403</div>
    <h2>Access Restricted</h2>
    <p class="mu">Your role (<strong>${esc(uiRoleLabel(user.role))}</strong>) does not have permission to open this Fryday view.</p>
    <button type="button" class="btn pri" id="go-home-403">Back to Dashboard</button>
  </div>`;
  $("#go-home-403").onclick = () => navigate(defaultViewFor(user));
}

function renderNotFoundView(container, { user, navigate }) {
  container.innerHTML = `<div class="pv glass card-pad" style="max-width:560px;margin:40px auto;text-align:center;">
    <div class="kv mu" style="font-size:48px;">404</div>
    <h2>Page Not Found</h2>
    <p class="mu">The requested Fryday route does not exist.</p>
    <button type="button" class="btn pri" id="go-home-404">Return Home</button>
  </div>`;
  $("#go-home-404").onclick = () => navigate(defaultViewFor(user));
}

const R_SA = ["super_admin"];
const R_PM = ["project_manager"];
const R_HR = ["hr"];
const R_STAFF = [...R_SA, ...R_PM, ...R_HR];
const R_EMP = ["employee"];
const R_ALL = [...R_STAFF, ...R_EMP];

const VIEW_META = {
  today: ["Today", "One screen: what needs you now", renderTodayView, R_ALL],
  evaluate: ["Evaluate", "HR, PMO & monthly sign-off", renderEvaluateHubView, R_STAFF],
  admin_hub: ["Admin", "Configuration, users, activity, backups & MCP", renderAdminHubView, [...R_SA, ...R_PM]],
  my_eod: ["My EOD", "Submit and review your end-of-day updates", renderMyEodView, R_EMP],
  overview: ["Dashboard", "Operational overview across attendance, delivery and sign-offs", renderOverview, R_STAFF],
  hr_dashboard: ["HR Dashboard", "Attendance, punctuality, leave compliance & HR exceptions", renderHrDashboard, [...R_SA, ...R_HR]],
  pmo_dashboard: ["PMO Dashboard", "Scrum, EOD discipline, blockers & delivery tracking", renderPmoDashboard, [...R_SA, ...R_PM]],
  team_analytics: ["Team Analytics", "Cross-team HR, PMO, compliance & delivery trends", renderTeamAnalyticsView, R_STAFF],
  daily_monitor: ["Daily Cockpit", "Exception-first daily HR & PMO review with Evidence Drawer", renderDailyMonitorView, R_STAFF],
  monthly_eval: ["Monthly Sign-Off", "3-gate monthly sign-off (HR, PM & Super Admin Final)", renderMonthlyEvalView, R_ALL],
  employee_dashboard: ["Employee Profile", "360° attendance, tasks, blockers & monthly history", renderEmployeeDashboard, R_ALL],
  scrum_upload: ["Scrum & EOD Upload", "Ingest Scrum PDF/Excel & Bulk EOD updates with safe matching", (c, ctx) => renderUploadsView(c, { ...ctx, params: { ...ctx.params, mode: "scrum" } }), [...R_SA, ...R_PM]],
  hrms_upload: ["HRMS Upload", "Upload HRMS attendance Excel workbooks with column mapping", (c, ctx) => renderUploadsView(c, { ...ctx, params: { ...ctx.params, mode: "hrms" } }), [...R_SA, ...R_HR]],
  bulk_eod: ["Bulk EOD Submission", "Parse & preview multi-employee EOD updates", (c, ctx) => renderUploadsView(c, { ...ctx, params: { ...ctx.params, mode: "eod" } }), [...R_SA, ...R_PM]],
  uploads: ["Scrum, HRMS & EOD Upload", "Document ingestion, column mapping & unmatched resolution", renderUploadsView, R_STAFF],
  tasks: ["Tasks & Blockers", "Sprint deliverables, due dates, rework verification & blockers", renderTasksView, R_ALL],
  employees: ["Employee Directory", "Master employee directory, aliases & project mapping", renderEmployeesView, R_STAFF],
  hr_evaluations: ["HR Evaluation (6 Parameters)", "Human-reviewed HR scores with verified HRMS/leave evidence", renderHrEvaluationsView, [...R_SA, ...R_HR]],
  pmo_evaluations: ["PMO Evaluation (8 Parameters)", "Human-reviewed PMO scores with Scrum/EOD/task evidence", renderPmoEvaluationsView, [...R_SA, ...R_PM]],
  reports: ["Reports & Exports", "Preview & export PDF, Excel and CSV dossiers", renderReportsView, R_ALL],
  config: ["Config Center", "14-tab workspace rules, scoring weights, schedules & security", renderConfigCenterView, [...R_SA, ...R_PM]],
  settings: ["Config Center", "14-tab workspace rules, scoring weights, schedules & security", renderConfigCenterView, [...R_SA, ...R_PM]],
  users: ["Users & Sessions", "Account RBAC management and active JWT session revocation", renderUsersView, [...R_SA, ...R_PM]],
  audit_logs: ["Activity & Logs", "Sessions, security events, approvals, uploads and fatal errors", renderAuditLogsView, [...R_SA, ...R_PM]],
  backups: ["Backup & Restore", "SHA-256 verified ZIP snapshots & atomic restore", renderBackupsView, R_SA],
  smart_assist: ["Smart Assist", "Ask Fryday, cited remark drafts & explainable early warnings", renderSmartAssistView, [...R_SA, ...R_PM]],
  mcp: ["MCP Config", "Role-scoped Fryday MCP tools & connector security status", renderMcpView, [...R_SA, ...R_PM]],
  403: ["Access Restricted", "Insufficient role permissions", renderForbiddenView, R_ALL],
  404: ["Not Found", "Unknown Fryday page", renderNotFoundView, R_ALL],
};

let currentUser = null;
let currentView = "overview";
let pending2faToken = null;
let pending2faUser = null;
let pending2faCsrf = null;

function defaultViewFor() {
  return "today";
}

function showAuth() {
  destroyAllCharts();
  loader.hide(true);
  resetChallengeSidebarChip();
  document.documentElement.classList.remove("booting");
  $("#app-shell")?.classList.add("hidden");
  $("#lgn")?.classList.add("on");
  const params = new URLSearchParams(window.location.search);
  const keepPanel = params.get("reset") || params.get("join");
  if ($("#s0")) $("#s0").style.display = "none";
  if ($("#s4")) $("#s4").style.display = "none";
  if (!keepPanel) {
    if ($("#s2")) $("#s2").style.display = "none";
    if ($("#s3")) $("#s3").style.display = "none";
    if ($("#s5")) $("#s5").style.display = "none";
    if ($("#s1")) $("#s1").style.display = "block";
  }
  updateOfflineBar();
}

function showSetupPanel() {
  $("#lgn")?.classList.add("on");
  $("#s0").style.display = "block";
  $("#s1").style.display = "none";
  $("#s2").style.display = "none";
  $("#s3").style.display = "none";
  $("#s4").style.display = "none";
  $("#su-name")?.focus();
}

function showForcedPasswordPanel() {
  $("#lgn")?.classList.add("on");
  $("#app-shell")?.classList.add("hidden");
  $("#s0").style.display = "none";
  $("#s1").style.display = "none";
  $("#s2").style.display = "none";
  $("#s3").style.display = "none";
  $("#s4").style.display = "block";
  $("#npw")?.focus();
}

async function enterWorkspace() {
  showApp();
  flushQueue().catch(() => {});
  await navigate(defaultViewFor(currentUser));
  toast(`Welcome to Fryday · ${uiRoleLabel(currentUser.role)}`, "ok");
  setTimeout(maybeShowOnboarding, 700);
}

function maybeShowOnboarding() {
  if (!currentUser) return;
  const key = `fryday_onboarding_v1_${currentUser.id}`;
  try {
    if (localStorage.getItem(key)) return;
  } catch {
    return;
  }
  const complete = () => {
    try {
      localStorage.setItem(key, "1");
    } catch {
      // storage unavailable: the tour may reappear next time
    }
    closeModal();
  };
  const isAdmin = ["super_admin", "project_manager"].includes(currentUser.role);
  const steps = [
    {
      icon: "👋",
      title: `Welcome, ${currentUser.full_name.split(" ")[0]}`,
      text: `You are signed in as ${uiRoleLabel(currentUser.role)}. Everything you see is scoped to your role.`,
    },
    {
      icon: "☀️",
      title: "Start with Today",
      text: "The Today screen shows only what needs your action: exceptions, pending reviews and your own tasks.",
    },
    isAdmin
      ? {
          icon: "👥",
          title: "Build your team",
          text: "Open Users & Sessions → Invite Member. Share the one-time link; the member sets their own password.",
        }
      : {
          icon: "🔔",
          title: "Stay in the loop",
          text: "Notifications and the daily digest keep you updated. Install the app for offline access and quick EOD.",
        },
    {
      icon: "🔎",
      title: "Find anything",
      text: "Press Ctrl+K (or tap Search on mobile) to jump to people, tasks, projects and pages.",
    },
  ];
  let index = 0;
  const render = () => {
    const step = steps[index];
    openModal(
      "Getting started",
      `<div class="onb-step">
        <div class="onb-icon">${step.icon}</div>
        <h4>${esc(step.title)}</h4>
        <p>${esc(step.text)}</p>
        <div class="onb-dots">${steps.map((_, i) => `<i class="${i === index ? "on" : ""}"></i>`).join("")}</div>
        <div class="row" style="justify-content:space-between;margin-top:6px">
          <button type="button" class="btn" id="onb-skip">Skip</button>
          <div class="row">
            ${index > 0 ? '<button type="button" class="btn" id="onb-back">Back</button>' : ""}
            <button type="button" class="btn pri" id="onb-next">${index === steps.length - 1 ? "Finish" : "Next"}</button>
          </div>
        </div>
      </div>`
    );
    document.getElementById("onb-skip").onclick = complete;
    document.getElementById("onb-back")?.addEventListener("click", () => {
      index -= 1;
      render();
    });
    document.getElementById("onb-next").onclick = () => {
      if (index === steps.length - 1) {
        complete();
        return;
      }
      index += 1;
      render();
    };
  };
  render();
}

function showApp() {
  document.documentElement.classList.remove("booting");
  $("#lgn")?.classList.remove("on");
  $("#app-shell")?.classList.remove("hidden");
  updateOfflineBar();
  startNotificationPolling();
}

function buildSidebar() {
  const sb = $("#sb");
  const mn = $("#mn");
  const items = ROLE_NAV[uiRoleKey(currentUser.role)] || [];

  sb.innerHTML = `<div class="logo"><div class="lg">${logoSvg(34)}</div>${WORDMARK_HTML}</div><div class="nav-scroll" id="nav-scroll"></div>`;
  const scroll = $("#nav-scroll");
  mn.innerHTML = "";

  items.forEach(([id, label, icon]) => {
    const active = currentView === id || (id === "config" && currentView === "settings");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `nv${active ? " on" : ""}`;
    btn.dataset.view = id;
    btn.innerHTML = `<span aria-hidden="true">${icon}</span><span>${esc(label)}</span>`;
    btn.onclick = () => navigate(id);
    scroll.append(btn);
    mn.append(new Option(`${icon} ${label}`, id, false, active));
  });

  const foot = document.createElement("div");
  foot.className = "sb-foot";
  foot.innerHTML = `<div style="font-size:12.5px;font-weight:700">${esc(currentUser.full_name)}</div>${challengeSidebarChip()}<div class="sb-credit">© ${new Date().getFullYear()} Fryday · Powered by SSP</div>`;
  sb.append(foot);
  renderQuickBar();
}

function renderQuickBar() {
  const bar = $("#quick-bar");
  if (!bar || !currentUser) return;
  const actions =
    uiRoleKey(currentUser.role) === "emp"
      ? [
          ["today", "☀️", "Today"],
          ["my_eod", "📝", "EOD"],
          ["search", "🔍", "Search"],
          ["alerts", "🔔", "Alerts"],
        ]
      : [
          ["today", "☀️", "Today"],
          ["tasks", "📌", "Tasks"],
          ["search", "🔍", "Search"],
          ["alerts", "🔔", "Alerts"],
        ];
  bar.innerHTML = actions
    .map(
      ([id, icon, label]) =>
        `<button type="button" data-quick="${id}" class="${currentView === id ? "on" : ""}"><span>${icon}</span>${label}</button>`
    )
    .join("");
  bar.querySelectorAll("button").forEach((btn) => {
    btn.onclick = () => {
      const id = btn.dataset.quick;
      if (id === "search") openCommandPalette(navigate, currentUser);
      else if (id === "alerts") openNotifications();
      else navigate(id);
    };
  });
}

export async function navigate(viewId, params = {}) {
  let meta = VIEW_META[viewId];
  if (!meta) {
    meta = VIEW_META[404];
    viewId = 404;
  } else if (!meta[3].includes(currentUser.role)) {
    meta = VIEW_META[403];
    viewId = 403;
  }

  currentView = viewId;
  buildSidebar();
  window.scrollTo({ top: 0, left: 0 });
  document.querySelector(".main-area")?.scrollTo?.({ top: 0, left: 0 });

  const [title, subtitle, renderer] = meta;
  $("#pt").textContent = title;
  $("#ps").textContent = subtitle;

  destroyAllCharts();
  refreshNotificationsCount();
  const container = $("#view-container");
  container.innerHTML = "";
  const pageWrap = document.createElement("div");
  pageWrap.className = "pv";
  container.append(pageWrap);

  loader.show();
  try {
    await renderer(pageWrap, { user: currentUser, navigate, params });
    tilt(pageWrap);
    countUp(pageWrap);
  } finally {
    loader.hide();
  }
}

async function refreshNotificationsCount() {
  try {
    const items = await apiFetch("/api/notifications?unread_only=true");
    const el = $("#notif-count");
    if (el) el.textContent = String(items.length);
  } catch {
    // ignore
  }
}

async function openNotifications() {
  if ("Notification" in window && Notification.permission === "default") {
    Notification.requestPermission().catch(() => {});
  }
  try {
    const items = await apiFetch("/api/notifications");
    openModal(
      "Notifications",
      `<div class="form-stack">
        <div style="display:flex;justify-content:flex-end;">
          <button type="button" class="btn btn-sm" id="notif-mark-all">Mark All Read</button>
        </div>
        ${
          items.length
            ? items
                .map(
                  (n) => `<div class="ev-box" style="${n.is_read ? "opacity:0.65;" : "border-left:4px solid var(--ac);"}">
                    <strong>${esc(n.title)}</strong> <small class="mu">(${esc(n.category)})</small><br/>
                    <small>${esc(n.message)}</small>
                  </div>`
                )
                .join("")
            : `<div class="empty-state">No notifications yet.</div>`
        }
      </div>`
    );
    $("#notif-mark-all")?.addEventListener("click", async (event) => {
      const btn = event.currentTarget;
      btn.disabled = true;
      try {
        const res = await apiFetch("/api/notifications/read-all", { method: "POST" });
        refreshNotificationsCount();
        closeModal();
        toast(res?.queued ? "Notifications marked read offline and will sync later." : "Notifications marked read.", res?.queued ? "wr" : "ok");
      } catch (err) {
        toast(err.message, "er");
      } finally {
        btn.disabled = false;
      }
    });
  } catch (err) {
    toast(err.message, "er");
  }
}

let lastUnreadCount = null;
let notificationTimer = null;

async function pollNotifications() {
  if (!currentUser) return;
  try {
    const items = await apiFetch("/api/notifications?unread_only=true");
    const count = items.length;
    const badge = $("#notif-count");
    if (badge) badge.textContent = String(count);
    if (lastUnreadCount !== null && count > lastUnreadCount && items[0]) {
      const latest = items[0];
      if ("Notification" in window && Notification.permission === "granted") {
        try {
          const note = new Notification(latest.title, { body: latest.message, tag: `fryday-${latest.id}` });
          note.onclick = () => {
            window.focus();
            openNotifications();
          };
        } catch {
          // notification unavailable; the toast below still informs the user
        }
      }
      toast(`${latest.title}: ${latest.message}`, "in");
    }
    lastUnreadCount = count;
  } catch {
    // offline or server unreachable
  }
}

function startNotificationPolling() {
  if (notificationTimer) return;
  notificationTimer = setInterval(pollNotifications, 60000);
  pollNotifications();
}

async function checkSession() {
  const entryParams = new URLSearchParams(window.location.search);
  if (entryParams.get("reset") || entryParams.get("join")) {
    // Reset and invite links must open their panels, even if a session is stored.
    showAuth();
    return;
  }
  // A brand-new workspace has no accounts yet: open the admin registration.
  try {
    const setup = await apiFetch("/api/setup/status");
    if (setup.needs_setup) {
      showAuth();
      showSetupPanel();
      return;
    }
  } catch {
    // Offline or older server: continue with the normal session flow.
  }
  const token = getToken();
  if (!token) {
    showAuth();
    return;
  }
  // Validate the stored session before painting the sign-in form so a refresh
  // never flashes the login screen for an already authenticated user.
  $("#lgn")?.classList.remove("on");
  loader.show();
  try {
    currentUser = await apiFetch("/api/auth/me");
    if (currentUser.must_change_password) {
      showForcedPasswordPanel();
      return;
    }
    showApp();
    await navigate(defaultViewFor(currentUser));
  } catch (err) {
    currentUser = getStoredUser();
    // Network failures and 5xx responses mean the server is unreachable, not
    // that the session is invalid (401 clears it in the API client). Keep the
    // installed workspace usable with the last cached session.
    const serverUnavailable = Boolean(err?.offline) || Number(err?.status) >= 500;
    if (currentUser && (serverUnavailable || !navigator.onLine)) {
      showApp();
      await navigate(defaultViewFor(currentUser));
      toast("Server unreachable. Showing your last cached workspace.", "wr");
      return;
    }
    showAuth();
  } finally {
    loader.hide();
  }
}

let deferredInstallPrompt = null;

function updateOfflineBar() {
  const bar = $("#offline-bar");
  if (!bar) return;
  const pending = getQueuedCount();
  const offline = !navigator.onLine;
  if (!currentUser || (!offline && pending === 0)) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");
  bar.classList.toggle("online", !offline);
  const text = $("#offline-text");
  if (text) {
    if (offline) {
      text.textContent = pending
        ? `Offline mode · ${pending} change${pending === 1 ? "" : "s"} queued for sync`
        : "Offline mode · showing the installed workspace";
    } else {
      text.textContent = `${pending} change${pending === 1 ? "" : "s"} waiting to sync`;
    }
  }
  const syncBtn = $("#offline-sync");
  if (syncBtn) syncBtn.hidden = offline || pending === 0;
}

function initConnectivityUi() {
  updateOfflineBar();
  window.addEventListener("online", () => {
    updateOfflineBar();
    flushQueue().catch(() => {});
  });
  window.addEventListener("offline", updateOfflineBar);
  window.addEventListener("fryday:offline-queued", () => {
    updateOfflineBar();
    toast("Saved offline. This change will sync when the connection returns.", "wr");
  });
  window.addEventListener("fryday:offline-synced", (event) => {
    updateOfflineBar();
    const { synced, failed } = event.detail || {};
    if (synced) toast(`${synced} offline change${synced === 1 ? "" : "s"} synced.`, "ok");
    if (failed) toast(`${failed} queued change${failed === 1 ? "" : "s"} could not be applied.`, "er");
  });
  window.addEventListener("fryday:offline-sync-failed", updateOfflineBar);
  $("#offline-sync")?.addEventListener("click", async () => {
    const res = await flushQueue().catch(() => null);
    if (!res) toast("Sync could not start. Check your connection.", "er");
    updateOfflineBar();
  });
  initOfflineSync();
}

function initServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  navigator.serviceWorker
    .register("/sw.js", { scope: "/" })
    .catch(() => {
      // Offline support is progressive; never block sign-in if registration fails.
    });
}

function initAppDownload() {
  const dialog = $("#app-download");
  const openBtn = $("#app-download-open");
  const closeBtn = $("#app-download-close");
  if (!dialog || !openBtn) return;

  const close = () => {
    dialog.hidden = true;
  };
  const open = async () => {
    dialog.hidden = false;
    const status = $("#app-download-status");
    if (status) status.textContent = "Checking available packages…";
    try {
      const res = await apiFetch("/api/app/downloads");
      const map = {
        windows: ["#dl-win", "#dl-win-label"],
      };
      let availableCount = 0;
      for (const [key, [linkSel, labelSel]] of Object.entries(map)) {
        const info = res.platforms?.[key];
        const link = document.querySelector(linkSel);
        const label = document.querySelector(labelSel);
        if (info?.available) {
          availableCount += 1;
          if (link) {
            link.href = info.url;
            link.setAttribute("aria-disabled", "false");
            link.setAttribute("download", "");
          }
          if (label) {
            const version = info.version ? ` · v${info.version}` : "";
            label.textContent = `${info.label || "Windows"}${version} · ${(info.size_bytes / (1024 * 1024)).toFixed(1)} MB`;
          }
        } else if (label) {
          label.textContent = "Not published on this server yet";
        }
      }
      if (status) {
        status.textContent =
          availableCount > 0
            ? `${availableCount} native package${availableCount === 1 ? "" : "s"} available. The web install works on every supported platform.`
            : "No native packages are published on this server yet. Use Install now for the same offline-capable app on any supported platform.";
      }
    } catch {
      if (status) status.textContent = "Package availability could not be checked. Use Install now to add Fryday from the browser.";
    }
  };

  openBtn.addEventListener("click", open);
  closeBtn?.addEventListener("click", close);
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) close();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !dialog.hidden) close();
  });

  $("#pwa-install")?.addEventListener("click", async () => {
    if (window.matchMedia("(display-mode: standalone)").matches) {
      toast("Fryday is already installed on this device.", "in");
      return;
    }
    if (!deferredInstallPrompt) {
      toast("Open your browser menu and choose Install app or Add to Home screen.", "in");
      return;
    }
    deferredInstallPrompt.prompt();
    try {
      await deferredInstallPrompt.userChoice;
    } finally {
      deferredInstallPrompt = null;
    }
  });
}

function initLoginVisualMotion() {
  const visual = $("#login-visual");
  const stage = visual?.querySelector(".lv-stage");
  const section = $("#lgn");
  if (!visual || !stage || !section) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  section.addEventListener("pointermove", (event) => {
    const rect = visual.getBoundingClientRect();
    const x = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
    const y = Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height));
    stage.style.setProperty("--rx", `${((0.5 - y) * 7).toFixed(2)}deg`);
    stage.style.setProperty("--ry", `${((x - 0.5) * 10).toFixed(2)}deg`);
  });
  section.addEventListener("pointerleave", () => {
    stage.style.setProperty("--rx", "0deg");
    stage.style.setProperty("--ry", "0deg");
  });
}

function initLoginScreen() {
  $("#lgl").innerHTML = `<div class="lg">${logoSvg(40)}</div>${WORDMARK_HTML}`;
  bindOtpInputs($("#otp"));
  initLoginVisualMotion();

  const rememberedEmail = localStorage.getItem("fryday_remember_email");
  if (rememberedEmail) {
    $("#em").value = rememberedEmail;
    $("#rem-me").checked = true;
  } else if ($("#rem-me")) {
    $("#rem-me").checked = false;
  }

  const persistRememberedEmail = () => {
    if ($("#rem-me")?.checked) localStorage.setItem("fryday_remember_email", $("#em").value.trim());
    else localStorage.removeItem("fryday_remember_email");
  };

  // Show demo role quick-fill chips ONLY when ?demo=1 query param is passed (never in normal production URL)
  const qp = new URLSearchParams(window.location.search);
  const isDemo = qp.get("demo") === "1";
  if (isDemo) {
    $("#ch")?.classList.remove("hidden");
    $("#login-sub").textContent = "Sign in below or select a demo role.";
    const demoEmails = { sa: "admin@teampulse.com", pm: "pmo@fryday.example.com", hr: "hr@fryday.example.com" };
    $("#ch")?.querySelectorAll("button").forEach((b) => {
      b.onclick = () => {
        $("#ch").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
        $("#em").value = demoEmails[b.dataset.r] || "";
      };
    });
  }

  const pwEl = $("#pw");
  const toggleEye = () => {
    if (!pwEl) return;
    pwEl.type = pwEl.type === "password" ? "text" : "password";
  };
  $("#eye")?.addEventListener("click", toggleEye);

  $("#fg").onclick = () => {
    openModal(
      "Reset your password",
      `<form id="forgot-form" class="form-stack">
        <p class="mu" style="margin:0;font-size:13px">Enter your work email. If an active account exists, we will send a single-use reset link (valid for 30 minutes).</p>
        <div class="form-group"><label for="fg-em">Work email</label><input id="fg-em" type="email" required placeholder="name@company.com" autocomplete="username" /></div>
        <button type="submit" class="btn pri">Send reset link</button>
      </form>`
    );
    document.getElementById("forgot-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const email = document.getElementById("fg-em").value.trim();
      if (!/^\S+@\S+\.\S+$/.test(email)) {
        toast("Enter a valid work email address.", "wr");
        return;
      }
      try {
        const res = await apiFetch("/api/auth/forgot-password", { method: "POST", body: { email } });
        closeModal();
        toast(res.message, "in");
      } catch (err) {
        toast(err.message, "er");
      }
    });
  };

  // Password reset link (?reset=...): show the reset panel instead of sign-in.
  const resetToken = new URLSearchParams(window.location.search).get("reset");
  if (resetToken) {
    $("#s1").style.display = "none";
    $("#s2").style.display = "none";
    $("#s3").style.display = "block";
    $("#reset-token").value = resetToken;
  }

  const leaveReset = () => {
    window.history.replaceState({}, "", window.location.pathname);
    $("#s3").style.display = "none";
    $("#s1").style.display = "block";
    $("#reset-error")?.classList.add("hidden");
  };
  $("#reset-cancel")?.addEventListener("click", leaveReset);

  $("#reset-form")?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const errBox = $("#reset-error");
    errBox.classList.add("hidden");
    const pw = $("#rpw").value;
    const pw2 = $("#rpw2").value;
    if (pw.length < 8) {
      errBox.textContent = "Password must be at least 8 characters long.";
      errBox.classList.remove("hidden");
      return;
    }
    if (pw !== pw2) {
      errBox.textContent = "The two passwords do not match.";
      errBox.classList.remove("hidden");
      return;
    }
    try {
      const res = await apiFetch("/api/auth/reset-password", {
        method: "POST",
        body: { token: $("#reset-token").value, new_password: pw },
      });
      leaveReset();
      toast(res.message, "ok");
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
    }
  });

  // Team invite link (?join=...): show the join panel with the invited details.
  const joinToken = new URLSearchParams(window.location.search).get("join");
  if (joinToken) {
    $("#s1").style.display = "none";
    $("#s2").style.display = "none";
    $("#s3").style.display = "none";
    $("#s5").style.display = "block";
    apiFetch(`/api/join/${encodeURIComponent(joinToken)}`)
      .then((info) => {
        $("#join-name").value = info.full_name || "";
        $("#join-email").value = info.email || "";
        $("#join-sub").textContent = `You are joining as ${String(info.role || "").replace("_", " ")}. Set your password to continue.`;
      })
      .catch((err) => {
        const errBox = $("#join-error");
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
        const submit = $("#join-form")?.querySelector('button[type="submit"]');
        if (submit) submit.disabled = true;
      });

    $("#join-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const errBox = $("#join-error");
      errBox.classList.add("hidden");
      const fullName = $("#join-name").value.trim();
      const password = $("#join-pw").value;
      const confirm = $("#join-pw2").value;
      if (fullName.length < 2) {
        shakeField($("#f5a"), "Enter your full name.");
        return;
      }
      if (password.length < 8) {
        shakeField($("#f5b"), "Password must be at least 8 characters.");
        return;
      }
      if (password !== confirm) {
        shakeField($("#f5c"), "The two passwords do not match.");
        return;
      }
      loader.show();
      try {
        const res = await apiFetch(`/api/join/${encodeURIComponent(joinToken)}`, {
          method: "POST",
          body: { password, full_name: fullName },
        });
        setAuthSession(res.access_token, res.user, res.csrf_token || null);
        currentUser = res.user;
        window.history.replaceState({}, "", window.location.pathname);
        $("#s5").style.display = "none";
        await enterWorkspace();
      } catch (err) {
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      } finally {
        loader.hide();
      }
    });
  }

  $("#bk2").onclick = () => {
    pending2faToken = null;
    pending2faUser = null;
    pending2faCsrf = null;
    $("#s2").style.display = "none";
    $("#s1").style.display = "block";
  };

  $("#vf").onclick = async () => {
    const code = [...$("#otp").children].map((x) => x.value).join("");
    if (code.length < 6) {
      $("#oe").textContent = "Enter all 6 verification digits.";
      $("#otp").classList.remove("shk");
      void $("#otp").offsetWidth;
      $("#otp").classList.add("shk");
      return;
    }
    if (!pending2faToken) return;
    $("#vf").disabled = true;
    try {
      const res = await apiFetch("/api/auth/2fa/login", {
        method: "POST",
        body: { challenge_token: pending2faToken, code },
      });
      setAuthSession(res.access_token, res.user, res.csrf_token || null);
      currentUser = res.user;
      pending2faToken = null;
      pending2faUser = null;
      pending2faCsrf = null;
      persistRememberedEmail();
      $("#s2").style.display = "none";
      if (currentUser.must_change_password) {
        showForcedPasswordPanel();
        return;
      }
      $("#s1").style.display = "block";
      await enterWorkspace();
    } catch (err) {
      $("#oe").textContent = err.message;
      $("#otp").classList.remove("shk");
      void $("#otp").offsetWidth;
      $("#otp").classList.add("shk");
    } finally {
      $("#vf").disabled = false;
    }
  };

  $("#login-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    clearFieldError($("#f1"));
    clearFieldError($("#f2"));
    const errBox = $("#login-error");
    errBox.classList.add("hidden");

    const email = $("#em").value.trim();
    const password = $("#pw").value;
    let valid = true;
    if (!/^\S+@\S+\.\S+$/.test(email)) {
      shakeField($("#f1"), "Enter a valid work email address.");
      valid = false;
    }
    if (password.length < 4) {
      shakeField($("#f2"), "Password must be at least 4 characters.");
      valid = false;
    }
    if (!valid) return;

    loader.show();
    try {
      const res = await apiFetch("/api/auth/login", { method: "POST", body: { email, password } });
      if (res.requires_2fa && res.challenge_token) {
        pending2faToken = res.challenge_token;
        pending2faUser = res.user;
        pending2faCsrf = null;
        $("#oe").textContent = "";
        $("#otp").querySelectorAll("input").forEach((x) => (x.value = ""));
        $("#s1").style.display = "none";
        $("#s2").style.display = "block";
        $("#otp input")?.focus();
        return;
      }
      setAuthSession(res.access_token, res.user, res.csrf_token || null);
      currentUser = res.user;
      persistRememberedEmail();
      if (currentUser.must_change_password) {
        showForcedPasswordPanel();
        return;
      }
      await enterWorkspace();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
      shakeField($("#f2"), "");
      toast(err.message, "er");
    } finally {
      loader.hide();
    }
  });

  $("#setup-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const errBox = $("#setup-error");
    errBox.classList.add("hidden");
    const fullName = $("#su-name").value.trim();
    const email = $("#su-em").value.trim();
    const password = $("#su-pw").value;
    const confirm = $("#su-pw2").value;
    if (fullName.length < 2) {
      shakeField($("#f0a"), "Enter your full name.");
      return;
    }
    if (!/^\S+@\S+\.\S+$/.test(email)) {
      shakeField($("#f0b"), "Enter a valid work email address.");
      return;
    }
    if (password.length < 8) {
      shakeField($("#f0c"), "Password must be at least 8 characters.");
      return;
    }
    if (password !== confirm) {
      shakeField($("#f0d"), "The two passwords do not match.");
      return;
    }
    loader.show();
    try {
      const res = await apiFetch("/api/setup/admin", {
        method: "POST",
        body: { full_name: fullName, email, password },
      });
      setAuthSession(res.access_token, res.user, res.csrf_token || null);
      currentUser = res.user;
      $("#s0").style.display = "none";
      $("#s1").style.display = "block";
      await enterWorkspace();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
    } finally {
      loader.hide();
    }
  });

  $("#force-pw-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const errBox = $("#force-pw-error");
    errBox.classList.add("hidden");
    const password = $("#npw").value;
    const confirm = $("#npw2").value;
    if (password.length < 8) {
      shakeField($("#f4a"), "Password must be at least 8 characters.");
      return;
    }
    if (password !== confirm) {
      shakeField($("#f4b"), "The two passwords do not match.");
      return;
    }
    loader.show();
    try {
      await apiFetch("/api/auth/set-password", { method: "POST", body: { new_password: password } });
      currentUser.must_change_password = false;
      $("#s4").style.display = "none";
      $("#s1").style.display = "block";
      await enterWorkspace();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
    } finally {
      loader.hide();
    }
  });
}

function bindGlobalEvents() {
  $("#modal-close").onclick = closeModal;
  $("#modal-backdrop").onclick = (e) => {
    if (e.target.id === "modal-backdrop") closeModal();
  };
  $("#drawer-close").onclick = closeDrawer;
  $("#drawer-backdrop").onclick = (e) => {
    if (e.target.id === "drawer-backdrop") closeDrawer();
  };
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeModal();
      closeDrawer();
      $("#cf")?.classList.remove("on");
    }
  });

  $("#mn").onchange = (e) => navigate(e.target.value);

  $("#th").onclick = () => {
    const html = document.documentElement;
    const next = html.dataset.theme === "light" ? "dark" : "light";
    html.dataset.theme = next;
    try {
      localStorage.setItem("fryday_theme", next);
    } catch {
      // ignore storage errors
    }
    refreshChartsOnTheme();
    toast(`Switched to ${next} theme`, "in");
  };

  $("#lo").onclick = () => {
    confirmBox(
      "Sign out of Fryday?",
      "Your active session will be revoked immediately.",
      async () => {
        loader.show();
        try {
          if (getToken()) await apiFetch("/api/auth/logout", { method: "POST" });
        } catch {
          // ignore
        } finally {
          clearAuthSession();
          currentUser = null;
          lastUnreadCount = null;
          loader.hide();
          showAuth();
        }
      },
      true
    );
  };

  $("#btn-profile-pw").onclick = () => {
    openModal(
      `Account Security – ${currentUser?.full_name || ""}`,
      `<form id="chg-pw-form" class="form-stack">
        <div class="ev-box">
          <strong>Email:</strong> ${esc(currentUser?.email)}<br/>
          <strong>Role:</strong> ${esc(uiRoleLabel(currentUser?.role))}
        </div>
        <div class="form-group"><label>Current Password</label><input name="current_password" type="password" required /></div>
        <div class="form-group"><label>New Password (min 8 chars, upper/lower/digit)</label><input name="new_password" type="password" minlength="8" required /></div>
        <button type="submit" class="btn pri">Update Password</button>
      </form>`
    );
    $("#chg-pw-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await apiFetch("/api/auth/change-password", {
          method: "POST",
          body: { current_password: fd.get("current_password"), new_password: fd.get("new_password") },
        });
        toast("Password updated cleanly.", "ok");
        closeModal();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  };

  $("#btn-notifications").onclick = openNotifications;
  $("#btn-search")?.addEventListener("click", () => openCommandPalette(navigate, currentUser));
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      // Never replace an open form/modal with the palette.
      if (document.getElementById("modal-backdrop")?.classList.contains("on")) return;
      event.preventDefault();
      openCommandPalette(navigate, currentUser);
    }
  });

  window.addEventListener("fryday:unauthorized", () => {
    currentUser = null;
    showAuth();
  });

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredInstallPrompt = event;
  });
}

initLoginScreen();
initAppDownload();
initConnectivityUi();
initServiceWorker();
bindGlobalEvents();
checkSession();
