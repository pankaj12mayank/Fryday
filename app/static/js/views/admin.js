import { apiFetch } from "../api.js";
import {
  confirmBox,
  countUp,
  errorState,
  esc,
  isHR,
  isPM,
  isSuperAdmin,
  skeletonHtml,
  tilt,
  todayIso,
  toast,
  withLoader,
} from "../core.js";

// Existing views preserved in admin_legacy.js (kept importable by app.js)
export { renderUsersView, renderAuditLogsView, renderBackupsView, renderMcpView } from "./admin_legacy.js";

/* ================= CONFIG CENTER (13 TABS) ================= */
const CONFIG_TABS = [
  ["organization", "Organization"],
  ["users_scope", "Users and Scope"],
  ["weights", "Scoring"],
  ["attendance", "Attendance Rules"],
  ["auto_app", "Auto-Approval Rules"],
  ["data_sources", "Data Sources"],
  ["schedules", "Schedules"],
  ["notifications", "Notifications"],
  ["smart_assist", "Smart Assist"],
  ["mcp", "MCP"],
  ["data_backup", "Data and Backup"],
  ["security", "Security"],
  ["branding", "Branding"],
];

// Map tab ids to the setting keys they display
const TAB_KEYS = {
  organization: ["app_name", "org_timezone", "org_address", "org_phone", "org_email"],
  users_scope: ["user_default_role", "pm_scoping_mode", "hr_default_scope"],
  weights: ["hr_weight_pct", "pmo_weight_pct", "hr_attendance_weight", "hr_punctuality_weight", "hr_compliance_weight", "pmo_scrum_weight", "pmo_eod_weight", "pmo_delivery_weight", "blocker_penalty_points"],
  attendance: ["standard_checkin_time", "late_grace_minutes", "working_days"],
  auto_app: ["auto_approve_enabled", "auto_approve_threshold"],
  data_sources: ["smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from", "drive_client_id", "drive_client_secret", "drive_folder_id", "email_inbox_host", "email_inbox_port", "email_inbox_user", "email_inbox_password"],
  schedules: ["backup_schedule_cron"],
  notifications: ["notification_email_enabled", "notification_slack_enabled", "slack_webhook_url", "smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from", "email_template_daily_digest_subject", "email_template_daily_digest_body", "email_template_report_subject", "email_template_report_body"],
  smart_assist: ["smart_assist_enabled", "smart_assist_provider", "smart_assist_api_key", "smart_assist_model"],
  mcp: ["mcp_enabled", "mcp_endpoint", "mcp_token"],
  data_backup: ["backup_retention_days"],
  security: ["session_timeout_minutes", "password_min_length", "max_login_attempts", "lockout_duration_minutes", "require_2fa", "secret_key_rotation_days"],
  branding: ["logo_url", "primary_color", "secondary_color", "custom_css"],
};

// Setting key -> test connection source
const TEST_CONNECTABLE = {
  smtp_host: "smtp",
  smtp_port: "smtp",
  smtp_user: "smtp",
  smtp_password: "smtp",
  drive_client_id: "drive",
  drive_client_secret: "drive",
  email_inbox_host: "email_inbox",
  email_inbox_port: "email_inbox",
  email_inbox_user: "email_inbox",
  email_inbox_password: "email_inbox",
  smart_assist_provider: "smart_assist",
  smart_assist_api_key: "smart_assist",
};

const MASKED_SECRET = "••••••••";

export async function renderConfigCenterView(container, { user }) {
  const canEditSettings = isSuperAdmin(user) || isPM(user);
  let activeTab = "weights";
  let items = [];

  async function load() {
    container.innerHTML = skeletonHtml(5);
    try {
      items = await apiFetch("/api/settings");
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function renderTabPanelContent() {
    const keys = TAB_KEYS[activeTab] || [];
    const relevant = keys.map((k) => items.find((s) => s.key === k)).filter(Boolean);
    // Smart Assist drives an LLM provider + paid API usage → Super Admin only.
    const editable = activeTab === "smart_assist" ? isSuperAdmin(user) : canEditSettings;

    const rows = relevant.map((s) => {
      const isBool = s.value === "true" || s.value === "false";
      const isSecret = s.is_secret === true;
      const isRisky = s.is_risky === true;
      const inputType = isSecret ? "password" : "text";
      const valueInput = isBool
        ? `<button type="button" class="sw ${s.value === "true" ? "on" : ""} cfg-sw" data-key="${esc(s.key)}" ${editable ? "" : "disabled"} aria-pressed="${s.value === "true"}"></button>
           <input type="hidden" name="setting_${esc(s.key)}" value="${esc(s.value)}" />`
        : `<input name="setting_${esc(s.key)}" type="${inputType}" value="${esc(isSecret && s.value ? MASKED_SECRET : s.value)}" ${editable ? "" : "disabled"} />`;

      const testBtn = editable && TEST_CONNECTABLE[s.key]
        ? `<button type="button" class="btn btn-sm cfg-test-connect" data-source="${esc(TEST_CONNECTABLE[s.key])}" style="margin-left:6px;">Test Connection</button>`
        : "";

      const riskFlag = isRisky ? `<span class="tag wr" style="font-size:11px;margin-left:4px;">⚠ Risky</span>` : "";

      return `<tr>
        <td><span class="tag ne">${esc(s.category)}</span></td>
        <td><strong>${esc(s.key)}</strong>${riskFlag}</td>
        <td>${valueInput}</td>
        <td><span class="mu" style="font-size:12px">${esc(s.description || "")}</span>${testBtn}</td>
      </tr>`;
    });

    const testSources = [...new Set(relevant.map((s) => TEST_CONNECTABLE[s.key]).filter(Boolean))];
    const testHeader = testSources.length
      ? `<div class="alert alert-in mb">Test Connections available: ${testSources.map((s) => esc(s)).join(", ")}. Use the buttons above after saving credentials.</div>`
      : "";

    return `
      <div class="alert mb">HR Weight (%) + PMO Weight (%) must sum to exactly <strong>100%</strong>. Daily HR sub-weights (attendance + punctuality + compliance) must sum to 100%. Daily PMO sub-weights (scrum + EOD + delivery) must sum to 100%.</div>
      ${testHeader}
      <form id="cfg-form" class="form-stack">
        <div class="tw">
          <table>
            <thead><tr><th>Category</th><th>Setting</th><th>Value</th><th>Description</th></tr></thead>
            <tbody>${rows.join("")}</tbody>
          </table>
        </div>
        ${editable ? `<div><button type="submit" class="btn pri">Save Settings</button></div>` : `<div class="alert">${activeTab === "smart_assist" ? "Only the Super Admin can modify Smart Assist settings (AI provider usage cost)." : `Read-only mode for ${esc(isHR(user) ? "HR" : user.role)}. Super Admin or Project Manager required to modify rules.`}</div>`}
      </form>
    `;
  }

  function renderTfaCardHtml() {
    if (activeTab !== "security") return "";
    return `
      <div class="glass card-pad mb" id="tfa-card">
           <div class="card-hd">
             <h3>My Two-Factor Authentication</h3>
             <span id="tfa-status" class="tag ne">Loading…</span>
           </div>
           <p class="mu" style="font-size:13px">Protect your own account with a TOTP authenticator app (Google Authenticator, Microsoft Authenticator, Authy, 1Password). This is independent of the workspace-wide <code>require_2fa</code> policy above.</p>
           <div id="tfa-body"><div class="mu">Loading…</div></div>
         </div>`;
  }

  function render() {
    container.innerHTML = `
      <div class="glass card-pad">
        <div class="card-hd">
          <h3>Fryday Config Center</h3>
          <span class="tag ${canEditSettings ? "ok" : "ne"}">${canEditSettings ? "Editable Rules" : "Read Only"}</span>
        </div>
        <div class="tabs" role="tablist">
          ${CONFIG_TABS.map(([id, label]) => `<button type="button" class="tab-btn ${activeTab === id ? "on" : ""}" data-tab="${id}">${esc(label)}</button>`).join("")}
        </div>
        <div id="cfg-panel">${renderTabPanelContent()}</div>
      </div>
      ${renderTfaCardHtml()}
    `;

    container.querySelectorAll(".tab-btn[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeTab = btn.dataset.tab;
        const panel = container.querySelector("#cfg-panel");
        if (panel) panel.innerHTML = renderTabPanelContent();
        bindPanelHandlers();
        tilt(container);
        countUp(container);
        const tfa = container.querySelector("#tfa-card");
        if (activeTab === "security") {
          const wrap = document.createElement("div");
          wrap.innerHTML = renderTfaCardHtml();
          if (tfa) {
            tfa.replaceWith(wrap.firstElementChild);
          } else {
            container.append(wrap.firstElementChild);
          }
          renderTwoFactorCard(container);
        } else if (tfa) {
          tfa.remove();
        }
      });
    });

    bindPanelHandlers();

    tilt(container);
    countUp(container);
    if (activeTab === "security") renderTwoFactorCard(container);
  }

  function bindPanelHandlers() {
    container.querySelectorAll(".cfg-sw").forEach((sw) => {
      sw.addEventListener("click", () => {
        const key = sw.dataset.key;
        const hidden = container.querySelector(`input[name="setting_${key}"]`);
        const next = sw.classList.toggle("on");
        sw.setAttribute("aria-pressed", String(next));
        if (hidden) hidden.value = String(next);
      });
    });

    container.querySelectorAll(".cfg-test-connect").forEach((btn) => {
      btn.addEventListener("click", () => {
        const source = btn.dataset.source;
        confirmBox(
          `Test ${source} connection?`,
          `A connection test will run against the configured ${source} endpoint using the stored credentials. Continue?`,
          async () => {
            try {
              const res = await withLoader(() =>
                apiFetch("/api/config-center/test-connection", { method: "POST", body: { source } })
              );
              toast(res.message, res.success ? "ok" : "er");
            } catch (err) {
              toast(err.message, "er");
            }
          },
          true
        );
      });
    });

    const form = container.querySelector("#cfg-form");
    if (form) {
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        if (!canEditSettings) return;
        const fd = new FormData(form);
        const payload = {};
        for (const s of items) {
          if (!fd.has(`setting_${s.key}`)) continue;
          const raw = String(fd.get(`setting_${s.key}`));
          // Never send masked placeholder values back — they would overwrite the encrypted secret
          if (s.is_secret && raw === MASKED_SECRET) continue;
          payload[s.key] = raw;
        }
        const riskyKeys = items.filter((s) => payload[s.key] !== undefined && s.is_risky).map((s) => s.key);
        const doSave = async () => {
          try {
            items = await withLoader(() => apiFetch("/api/settings", { method: "PUT", body: { settings: payload } }));
            toast("System settings saved.", "ok");
            render();
          } catch (err) {
            toast(err.message, "er");
          }
        };
        if (riskyKeys.length) {
          confirmBox(
            "Confirm risky setting changes",
            `You are changing ${riskyKeys.length} risky setting(s): ${riskyKeys.join(", ")}. These changes are audited with old and new values. Continue?`,
            doSave,
            true
          );
        } else {
          await doSave();
        }
      });
    }
  }

  await load();
}

export const renderSettingsView = renderConfigCenterView;

async function renderTwoFactorCard(container) {
  const card = container.querySelector("#tfa-card");
  if (!card) return;
  const body = card.querySelector("#tfa-body");
  const badge = card.querySelector("#tfa-status");
  let status = { enabled: false, required: false };
  try {
    status = await apiFetch("/api/auth/2fa/status");
  } catch (err) {
    body.innerHTML = `<div class="alert alert-er">${esc(err.message)}</div>`;
    return;
  }
  badge.className = `tag ${status.enabled ? "ok" : status.required ? "wr" : "ne"}`;
  badge.textContent = status.enabled ? "Enabled" : status.required ? "Required — not enabled" : "Not enabled";

  if (status.enabled) {
    body.innerHTML = `
      <div class="alert alert-in mb">Your account is protected by TOTP two-factor authentication.</div>
      <form id="tfa-disable" class="form-stack" style="max-width:420px">
        <div class="form-group"><label>Confirm your password to disable 2FA</label><input name="password" type="password" autocomplete="current-password" required /></div>
        <button type="submit" class="btn dg">Disable 2FA</button>
      </form>`;
    body.querySelector("#tfa-disable").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const password = new FormData(ev.target).get("password");
      try {
        const res = await withLoader(() =>
          apiFetch("/api/auth/2fa/disable", { method: "POST", body: { password } })
        );
        toast(res.message, "ok");
        renderTwoFactorCard(container);
      } catch (err) {
        toast(err.message, "er");
      }
    });
    return;
  }

  body.innerHTML = `
    <div class="alert ${status.required ? "alert-wr" : "alert-in"} mb">
      ${
        status.required
          ? "Workspace policy requires 2FA for staff accounts. Enable it now to keep signing in."
          : "2FA is optional but strongly recommended for admin and HR accounts."
      }
    </div>
    <button type="button" class="btn pri" id="tfa-start">Enable 2FA</button>
    <div id="tfa-setup"></div>`;

  body.querySelector("#tfa-start").onclick = async () => {
    try {
      const setup = await withLoader(() => apiFetch("/api/auth/2fa/setup", { method: "POST" }));
      const box = body.querySelector("#tfa-setup");
      box.innerHTML = `
        <div class="alert alert-in mb">
          <strong>1.</strong> Add this secret to your authenticator app:<br />
          <code style="font-size:16px;letter-spacing:2px;">${esc(setup.secret)}</code><br />
          <span class="mu">Or use the provisioning link:</span>
          <a href="${esc(setup.otpauth_uri)}">otpauth:// link</a>
        </div>
        <form id="tfa-verify" class="form-stack" style="max-width:360px">
          <div class="form-group">
            <label>2. Enter the 6-digit code shown in the app</label>
            <input name="code" inputmode="numeric" autocomplete="one-time-code" minlength="6" maxlength="6" required />
          </div>
          <button type="submit" class="btn pri">Verify &amp; enable</button>
        </form>`;
      box.querySelector("#tfa-verify").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const code = String(new FormData(ev.target).get("code") || "").trim();
        try {
          const res = await withLoader(() =>
            apiFetch("/api/auth/2fa/enable", { method: "POST", body: { code } })
          );
          toast(res.message, "ok");
          renderTwoFactorCard(container);
        } catch (err) {
          toast(err.message, "er");
        }
      });
    } catch (err) {
      toast(err.message, "er");
    }
  };
}

/* ================= SMART ASSIST ================= */
export async function renderSmartAssistView(container, { navigate }) {
  container.innerHTML = skeletonHtml(4);
  let cockpit = null;
  let loadErr = "";
  try {
    cockpit = await apiFetch(`/api/daily/cockpit?target_date=${encodeURIComponent(todayIso())}`);
  } catch (err) {
    loadErr = err.message;
  }

  const s = cockpit?.summary || {};
  const missingEods = cockpit?.missing_eod || [];
  const openBlockers = cockpit?.open_blockers || [];
  const lateList = cockpit?.late_or_absent || [];

  container.innerHTML = `
    <div class="alert alert-wr mb">
      <strong>Smart Assist Status:</strong> Live LLM chat requires an API key configured in Config Center → Smart Assist. Below is Fryday's deterministic Morning Briefing built from live database evidence.
    </div>
    ${loadErr ? errorState(loadErr) : ""}
    <div class="grid">
      <div class="glass tilt"><div class="mu" style="font-size:12px">Active Exceptions</div><div class="kv" data-v="${(s.missing_eod_count || 0) + (s.open_blockers_count || 0) + (s.late_or_absent_count || 0)}">0</div></div>
      <div class="glass tilt"><div class="mu" style="font-size:12px">Missing EODs</div><div class="kv" data-v="${s.missing_eod_count || 0}">0</div></div>
      <div class="glass tilt"><div class="mu" style="font-size:12px">Open Blockers</div><div class="kv" data-v="${s.open_blockers_count || 0}">0</div></div>
      <div class="glass tilt"><div class="mu" style="font-size:12px">Late / Absent</div><div class="kv" data-v="${s.late_or_absent_count || 0}">0</div></div>
    </div>
    <div class="grid-2">
      <div class="glass card-pad">
        <div class="card-hd">
          <h3>✨ Morning Exception Digest (${esc(todayIso())})</h3>
          <span class="tag ok">Live DB Triage</span>
        </div>
        <div class="ev-box">
          <strong>Missing EOD Follow-ups (${missingEods.length}):</strong>
          <div class="mu" style="font-size:12.5px">${missingEods.length ? missingEods.slice(0, 5).map((x) => esc(x.employee_name)).join(", ") : "All present members submitted EOD."}</div>
        </div>
        <div class="ev-box pm-b">
          <strong>Open Blockers (${openBlockers.length}):</strong>
          <div class="mu" style="font-size:12.5px">${openBlockers.length ? openBlockers.slice(0, 5).map((x) => `${esc(x.employee_name)}: ${esc(x.title)}`).join(" | ") : "No open sprint blockers."}</div>
        </div>
        <div class="ev-box hr-b">
          <strong>Attendance Punctuality Flags (${lateList.length}):</strong>
          <div class="mu" style="font-size:12.5px">${lateList.length ? lateList.slice(0, 5).map((x) => `${esc(x.employee_name)} (${esc(x.status)})`).join(", ") : "Zero late or absent exceptions."}</div>
        </div>
        <button type="button" class="btn pri btn-sm" id="sa-open-cockpit">Resolve in Daily Cockpit →</button>
      </div>
      <div class="glass card-pad">
        <div class="card-hd">
          <h3>Ask Fryday (Preview)</h3>
          <span class="tag wr">Awaiting LLM Backend</span>
        </div>
        <p class="mu" style="font-size:13px">Conversational NLQ requires an API key in Config Center → Smart Assist. Deterministic <code>[DRAFT]</code> evidence auto-fill is active inside HR &amp; PMO evaluation drawers.</p>
        <div class="form-stack">
          <input type="text" disabled value="Ask Fryday natural language queries coming soon..." />
          <div class="row">
            <button type="button" class="btn btn-sm" id="sa-go-hr">Try Factual [DRAFT] in HR Eval</button>
            <button type="button" class="btn btn-sm" id="sa-go-pmo">Try Factual [DRAFT] in PMO Eval</button>
          </div>
        </div>
      </div>
    </div>
  `;

  document.getElementById("sa-open-cockpit")?.addEventListener("click", () => navigate("daily_monitor"));
  document.getElementById("sa-go-hr")?.addEventListener("click", () => navigate("hr_evaluations"));
  document.getElementById("sa-go-pmo")?.addEventListener("click", () => navigate("pmo_evaluations"));
  tilt(container);
  countUp(container);
}
