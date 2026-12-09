import { apiFetch, clearAuthSession, getStoredUser, getToken, setAuthSession } from "./api.js";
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
import { renderDailyMonitorView } from "./views/daily_monitor.js";
import { renderEmployeeDashboard } from "./views/employee_dashboard.js";
import { renderEmployeesView } from "./views/employees.js";
import { renderHrDashboard } from "./views/hr_dashboard.js";
import { renderHrEvaluationsView } from "./views/hr_evaluations.js";
import { renderMonthlyEvalView } from "./views/monthly_eval.js";
import { renderOverview } from "./views/overview.js";
import { renderPmoDashboard } from "./views/pmo_dashboard.js";
import { renderPmoEvaluationsView } from "./views/pmo_evaluations.js";
import { renderReportsView } from "./views/reports.js";
import { renderTasksView } from "./views/tasks.js";
import { renderTeamAnalyticsView } from "./views/team_analytics.js";
import { renderUploadsView } from "./views/uploads.js";

/* Map backend roles onto Fryday UI taxonomy */
export function uiRoleKey(backendRole) {
  if (backendRole === "super_admin") return "sa";
  if (backendRole === "project_manager") return "pm";
  if (backendRole === "hr") return "hr";
  if (backendRole === "employee") return "emp";
  return "unknown";
}

export function uiRoleLabel(backendRole) {
  const k = uiRoleKey(backendRole);
  if (k === "sa") return "Super Admin";
  if (k === "pm") return "PMO / Project Manager";
  if (k === "hr") return "HR";
  if (k === "emp") return "Employee";
  return "Unknown Role";
}

const ROLE_NAV = {
  sa: [
    ["overview", "Dashboard", "🏠"],
    ["daily_monitor", "Daily Cockpit", "🚨"],
    ["employees", "Employees", "👥"],
    ["scrum_upload", "Scrum & EOD Upload", "📄"],
    ["hrms_upload", "HRMS Upload", "🗂️"],
    ["tasks", "Tasks & Blockers", "📌"],
    ["hr_evaluations", "HR Evaluation (6)", "⭐"],
    ["pmo_evaluations", "PMO Evaluation (8)", "🎯"],
    ["monthly_eval", "Monthly Sign-Off", "✅"],
    ["reports", "Reports", "📊"],
    ["team_analytics", "Team Analytics", "📈"],
    ["smart_assist", "Smart Assist", "✨"],
    ["mcp", "MCP Config", "🔌"],
    ["config", "Config Center", "⚙️"],
    ["users", "Users & Sessions", "🔐"],
    ["audit_logs", "Audit Logs", "🧾"],
    ["backups", "Backup & Restore", "💾"],
  ],
  pm: [
    ["pmo_dashboard", "Dashboard", "🏠"],
    ["daily_monitor", "Delivery Cockpit", "🚨"],
    ["employees", "Employees", "👥"],
    ["scrum_upload", "Scrum & EOD Upload", "📄"],
    ["tasks", "Tasks & Blockers", "📌"],
    ["pmo_evaluations", "PMO Evaluation", "⭐"],
    ["monthly_eval", "PM Sign-Off", "✅"],
    ["reports", "Project Reports", "📊"],
    ["team_analytics", "Team Analytics", "📈"],
    ["smart_assist", "Smart Assist", "✨"],
    ["mcp", "MCP Config", "🔌"],
    ["config", "Config Center", "⚙️"],
    ["users", "Users & Sessions", "🔐"],
    ["audit_logs", "Audit Logs", "🧾"],
  ],
  hr: [
    ["hr_dashboard", "Dashboard", "🏠"],
    ["daily_monitor", "Attendance Cockpit", "🚨"],
    ["employees", "Employee Directory", "👥"],
    ["hrms_upload", "HRMS Upload", "🗂️"],
    ["hr_evaluations", "HR Evaluation", "⭐"],
    ["monthly_eval", "HR Sign-Off", "✅"],
    ["reports", "HR Reports", "📊"],
    ["smart_assist", "Smart Assist", "✨"],
    ["config", "Config Center", "⚙️"],
    ["audit_logs", "Audit Logs", "🧾"],
  ],
  emp: [
    ["employee_dashboard", "My Profile", "👤"],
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
  overview: ["Dashboard", "Messy work, sorted by Friday.", renderOverview, R_STAFF],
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
  config: ["Config Center", "13-tab workspace rules, scoring weights, schedules & security", renderConfigCenterView, R_STAFF],
  settings: ["Config Center", "13-tab workspace rules, scoring weights, schedules & security", renderConfigCenterView, R_STAFF],
  users: ["Users & Sessions", "Account RBAC management and active JWT session revocation", renderUsersView, R_STAFF],
  audit_logs: ["Audit Logs", "Immutable trail of logins, uploads, scores, approvals & backups", renderAuditLogsView, R_STAFF],
  backups: ["Backup & Restore", "SHA-256 verified ZIP snapshots & atomic restore", renderBackupsView, R_SA],
  smart_assist: ["Smart Assist", "Ask Fryday, cited remark drafts & explainable early warnings", renderSmartAssistView, R_STAFF],
  mcp: ["MCP Config", "Role-scoped Fryday MCP tools & connector security status", renderMcpView, R_STAFF],
  403: ["Access Restricted", "Insufficient role permissions", renderForbiddenView, R_ALL],
  404: ["Not Found", "Unknown Fryday page", renderNotFoundView, R_ALL],
};

let currentUser = null;
let currentView = "overview";
let pending2faToken = null;
let pending2faUser = null;
let pending2faCsrf = null;

function defaultViewFor(user) {
  const k = uiRoleKey(user?.role);
  if (k === "hr") return "hr_dashboard";
  if (k === "pm") return "pmo_dashboard";
  if (k === "emp") return "employee_dashboard";
  return "overview";
}

function showAuth() {
  destroyAllCharts();
  loader.hide(true);
  $("#app-shell")?.classList.add("hidden");
  $("#lgn")?.classList.add("on");
}

function showApp() {
  $("#lgn")?.classList.remove("on");
  $("#app-shell")?.classList.remove("hidden");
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
  foot.innerHTML = `<div style="font-size:12.5px;font-weight:700">${esc(currentUser.full_name)}</div><div class="mu" style="font-size:11.5px">${esc(uiRoleLabel(currentUser.role))}</div>`;
  sb.append(foot);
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

async function checkSession() {
  const token = getToken();
  if (!token) {
    showAuth();
    return;
  }
  try {
    currentUser = await apiFetch("/api/auth/me");
    showApp();
    await navigate(defaultViewFor(currentUser));
  } catch {
    currentUser = getStoredUser();
    showAuth();
  }
}

function initLoginScreen() {
  $("#lgl").innerHTML = `<div class="lg">${logoSvg(40)}</div>${WORDMARK_HTML}`;
  bindOtpInputs($("#otp"));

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

  $("#fg").onclick = () => toast("Contact your Super Admin to reset your Fryday password.", "wr");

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
      $("#s2").style.display = "none";
      $("#s1").style.display = "block";
      showApp();
      await navigate(defaultViewFor(currentUser));
      toast(`Welcome to Fryday · ${uiRoleLabel(currentUser.role)}`, "ok");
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
      showApp();
      await navigate(defaultViewFor(currentUser));
      toast(`Welcome to Fryday · ${uiRoleLabel(currentUser.role)}`, "ok");
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
      shakeField($("#f2"), "");
      toast(err.message, "er");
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

  $("#btn-notifications").onclick = async () => {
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
      $("#notif-mark-all")?.addEventListener("click", async () => {
        await apiFetch("/api/notifications/read-all", { method: "POST" });
        refreshNotificationsCount();
        closeModal();
        toast("Notifications marked read.", "ok");
      });
    } catch (err) {
      toast(err.message, "er");
    }
  };

  window.addEventListener("fryday:unauthorized", () => {
    currentUser = null;
    showAuth();
  });
}

initLoginScreen();
bindGlobalEvents();
checkSession();
