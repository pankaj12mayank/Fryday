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
  ["challenges", "Challenges"],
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
  organization: ["app_name", "org_timezone", "org_address", "org_phone", "org_email", "holiday_calendar"],
  users_scope: ["user_default_role", "pm_scoping_mode", "hr_default_scope"],
  weights: ["hr_weight_pct", "pmo_weight_pct", "hr_attendance_weight", "hr_punctuality_weight", "hr_compliance_weight", "pmo_scrum_weight", "pmo_eod_weight", "pmo_delivery_weight", "blocker_penalty_points"],
  challenges: ["challenge_enabled", "challenge_target_pct", "challenge_daily_xp_cap", "challenge_eod_cutoff", "challenge_backdate_days", "challenge_leaderboard_enabled"],
  attendance: ["standard_checkin_time", "late_grace_minutes", "working_days"],
  auto_app: ["auto_approve_enabled", "auto_approve_threshold"],
  data_sources: ["drive_client_id", "drive_client_secret", "drive_folder_id", "email_inbox_host", "email_inbox_port", "email_inbox_user", "email_inbox_password"],
  schedules: ["backup_schedule_cron"],
  notifications: ["notification_email_enabled", "notification_slack_enabled", "slack_webhook_url", "smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from", "email_template_daily_digest_subject", "email_template_daily_digest_body", "email_template_report_subject", "email_template_report_body", "email_template_challenge_weekly_subject", "email_template_challenge_weekly_body"],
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

const TEST_LABEL = {
  smtp: "Email / SMTP",
  drive: "Google Drive",
  email_inbox: "Email inbox (IMAP)",
  smart_assist: "Smart Assist",
};

const TEST_HINT = {
  smtp: "Checks the SMTP host, port and credentials.",
  drive: "Validates the Drive OAuth client credentials.",
  email_inbox: "Connects to the IMAP inbox and opens it read-only.",
  smart_assist: "Validates the configured AI provider key.",
};

const MASKED_SECRET = "••••••••";

const TAB_NOTES = {
  organization: "Brand and organization details used across reports and exports. Holiday dates are ISO YYYY-MM-DD values.",
  users_scope: "Defaults for new accounts and role visibility. Project Managers only see their assigned projects.",
  weights: "HR Weight (%) + PMO Weight (%) must sum to exactly 100%. Daily HR sub-weights (attendance + punctuality + compliance) must sum to 100%. Daily PMO sub-weights (scrum + EOD + delivery) must sum to 100%.",
  challenges: "Engagement engine controls: XP caps, streak rules, leaderboard visibility and EOD cut-off.",
  attendance: "Shift start, grace window and the working-day pattern used by attendance, streaks and business-day calculations.",
  auto_app: "Auto-approval only applies to zero-exception records and never bypasses audit logging.",
  data_sources: "Google Drive and inbox credentials for automatic data ingestion. Secrets are encrypted at rest and never returned in plain text. Email/SMTP is configured under Notifications.",
  schedules: "Cron expressions use standard 5-field syntax in the organization timezone.",
  notifications: "Notification switches, Slack webhook, email templates and the single SMTP configuration used to send them.",
  smart_assist: "Manage up to five OpenAI-compatible AI providers. Active providers rotate automatically; keys stay encrypted.",
  mcp: "MCP connector configuration and access tokens. Tokens are shown once when created.",
  data_backup: "Retention applies to verified local backup archives. Download before deleting anything you may need to restore.",
  security: "Password policy, lockout, session timeout and two-factor requirements. Changes are audited.",
  branding: "Logo, theme colors and optional custom CSS. Validate contrast before publishing.",
};

// Keys rendered by dedicated cards instead of the generic settings table.
const CUSTOM_SETTING_KEYS = {
  smart_assist: ["smart_assist_provider", "smart_assist_api_key", "smart_assist_model"],
  notifications: ["smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from"],
  mcp: ["mcp_token"],
};

export async function renderConfigCenterView(container, { user }) {
  const canEditSettings = isSuperAdmin(user) || isPM(user);
  let activeTab = "weights";
  let items = [];
  let aiProviders = [];
  let aiLoaded = false;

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
    const hidden = CUSTOM_SETTING_KEYS[activeTab] || [];
    const relevant = keys.filter((k) => !hidden.includes(k)).map((k) => items.find((s) => s.key === k)).filter(Boolean);
    // Smart Assist drives an LLM provider + paid API usage → Super Admin only.
    const editable = activeTab === "smart_assist" ? isSuperAdmin(user) : canEditSettings;
    const tabLabel = (CONFIG_TABS.find(([id]) => id === activeTab) || [activeTab, activeTab])[1];

    const rows = relevant.map((s) => {
      const isBool = s.value === "true" || s.value === "false";
      const isSecret = s.is_secret === true;
      const isRisky = s.is_risky === true;
      const inputType = isSecret ? "password" : "text";
      const fieldId = `cfg-${esc(s.key)}`;
      const valueInput = isBool
        ? `<button type="button" class="sw ${s.value === "true" ? "on" : ""} cfg-sw" data-key="${esc(s.key)}" ${editable ? "" : "disabled"} aria-pressed="${s.value === "true"}"></button>
           <input type="hidden" name="setting_${esc(s.key)}" value="${esc(s.value)}" />`
        : isSecret
          ? `<div class="pw">
               <input id="${fieldId}" name="setting_${esc(s.key)}" type="${inputType}" value="${esc(s.value ? MASKED_SECRET : "")}" ${editable ? "" : "disabled"} />
               <button type="button" class="cfg-eye" data-target="${fieldId}" aria-label="Show or hide value">👁</button>
             </div>`
          : `<input name="setting_${esc(s.key)}" type="${inputType}" value="${esc(s.value)}" ${editable ? "" : "disabled"} />`;

      const testBtn = "";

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
      ? `<div class="glass card-pad mb" id="cfg-test-card">
           <div class="card-hd"><h3>Connection tests</h3><span class="tag ne">Run after saving</span></div>
           <p class="mu" style="font-size:12.5px;margin-top:0">Save your credentials first, then run one test per source. Results come from the live endpoint - nothing is reported as successful unless it connects.</p>
           ${testSources
             .map(
               (src) => `<div class="cfg-test-row">
                 <div><strong>${esc(TEST_LABEL[src] || src)}</strong><div class="mu" style="font-size:12px">${esc(TEST_HINT[src] || "")}</div></div>
                 <div class="actions">
                   <button type="button" class="btn btn-sm cfg-test-connect" data-source="${esc(src)}" ${editable ? "" : "disabled"}>Test connection</button>
                   <span class="cfg-test-result mu" role="status" style="font-size:12px"></span>
                 </div>
               </div>`
             )
             .join("")}
         </div>`
      : "";

    const customHtml =
      activeTab === "smart_assist"
        ? aiPanelHtml()
        : activeTab === "notifications"
          ? smtpCardHtml()
          : "";

    return `
      <div class="cfg-tab-intro">
        <div>
          <h3>${esc(tabLabel)}</h3>
          <p>${esc(TAB_NOTES[activeTab] || "Workspace configuration for this section.")}</p>
        </div>
        <span class="tag ne">${relevant.length} setting${relevant.length === 1 ? "" : "s"}</span>
      </div>
      ${customHtml}
      ${testHeader}
      <form id="cfg-form" class="form-stack">
        ${
          relevant.length
            ? `<div class="tw">
                 <table>
                   <thead><tr><th>Category</th><th>Setting</th><th>Value</th><th>Description</th></tr></thead>
                   <tbody>${rows.join("")}</tbody>
                 </table>
               </div>`
            : `<div class="empty-state">No editable settings in this section yet. Use the dedicated cards above where available.</div>`
        }
        ${editable ? `<div class="save-bar"><button type="submit" class="btn pri">Save Settings</button><span class="mu">Only changed values are submitted.</span></div>` : `<div class="alert">${activeTab === "smart_assist" ? "Only the Super Admin can modify Smart Assist settings (AI provider usage cost)." : `Read-only mode for ${esc(isHR(user) ? "HR" : user.role)}. Super Admin or Project Manager required to modify rules.`}</div>`}
      </form>
    `;
  }

  async function reloadAiProviders() {
    const res = await apiFetch("/api/ai/providers");
    aiProviders = res.providers || [];
    aiLoaded = true;
  }

  function refreshPanel() {
    const panel = container.querySelector("#cfg-panel");
    if (panel) panel.innerHTML = renderTabPanelContent();
    bindPanelHandlers();
  }

  /* ---------- SMTP card ---------- */
  function smtpCardHtml() {
    const map = Object.fromEntries(items.map((s) => [s.key, s]));
    const val = (key) => map[key]?.value ?? "";
    const hasStoredPassword = val("smtp_password") === MASKED_SECRET;
    const configured = Boolean(val("smtp_host") && val("smtp_user") && hasStoredPassword);
    const editable = canEditSettings;
    return `
      <div class="glass card-pad mb" id="smtp-card">
        <div class="card-hd">
          <h3 style="margin:0;">Email / SMTP</h3>
          <span class="tag ${configured ? "ok" : "wr"}">${configured ? "Configured" : "Not configured"}</span>
        </div>
        <p class="mu" style="font-size:12.5px;margin-top:0;">Used for digests, reports and the weekly challenge recap.</p>
        <form id="smtp-form" class="form-stack">
          <div class="form-row">
            <div class="form-group"><label>SMTP host</label><input name="smtp_host" required value="${esc(val("smtp_host"))}" placeholder="smtp.gmail.com" ${editable ? "" : "disabled"} /></div>
            <div class="form-group"><label>Port</label><input name="smtp_port" required value="${esc(val("smtp_port"))}" placeholder="587" ${editable ? "" : "disabled"} /></div>
          </div>
          <div class="form-row">
            <div class="form-group"><label>Username</label><input name="smtp_user" required value="${esc(val("smtp_user"))}" placeholder="no-reply@company.com" ${editable ? "" : "disabled"} /></div>
            <div class="form-group"><label>From address</label><input name="smtp_from" required value="${esc(val("smtp_from"))}" placeholder="no-reply@company.com" ${editable ? "" : "disabled"} /></div>
          </div>
          <div class="form-group">
            <label>Password</label>
            <div class="pw">
              <input name="smtp_password" type="password" autocomplete="off" value="${hasStoredPassword ? MASKED_SECRET : ""}" placeholder="${hasStoredPassword ? "Stored - leave blank to keep" : "Enter SMTP password"}" ${editable ? "" : "disabled"} />
              <button type="button" id="smtp-eye" aria-label="Show or hide password">👁</button>
            </div>
          </div>
          ${
            editable
              ? `<div class="btn-group">
                   <button type="submit" class="btn pri">Save SMTP</button>
                   <button type="button" class="btn" id="smtp-test">Test connection</button>
                 </div>`
              : `<div class="alert">Read-only for ${esc(isHR(user) ? "HR" : user.role)}.</div>`
          }
          <div id="smtp-status" class="mu" style="font-size:12.5px;"></div>
        </form>
      </div>`;
  }

  async function saveSmtp() {
    const form = container.querySelector("#smtp-form");
    if (!form) return false;
    const fd = new FormData(form);
    const current = Object.fromEntries(items.map((s) => [s.key, s.value]));
    const payload = {};
    for (const key of ["smtp_host", "smtp_port", "smtp_user", "smtp_from"]) {
      const value = String(fd.get(key) || "").trim();
      if (!value) {
        toast(`${key.replace("smtp_", "SMTP ")} is required.`, "er");
        return false;
      }
      if (value !== String(current[key] ?? "")) payload[key] = value;
    }
    const password = String(fd.get("smtp_password") || "");
    if (password && password !== MASKED_SECRET && password !== current.smtp_password) {
      payload.smtp_password = password;
    }
    if (current.smtp_password !== MASKED_SECRET && !payload.smtp_password) {
      toast("SMTP password is required.", "er");
      return false;
    }
    if (!Object.keys(payload).length) {
      toast("No SMTP changes to save.", "in");
      return true;
    }
    try {
      items = await withLoader(() => apiFetch("/api/settings", { method: "PUT", body: { settings: payload } }));
      toast(`${Object.keys(payload).length} SMTP setting(s) saved.`, "ok");
      refreshPanel();
      return true;
    } catch (err) {
      toast(err.message, "er");
      return false;
    }
  }

  function bindSmtpHandlers() {
    const form = container.querySelector("#smtp-form");
    if (!form) return;
    const password = form.querySelector('input[name="smtp_password"]');
    form.querySelector("#smtp-eye")?.addEventListener("click", () => {
      if (password) password.type = password.type === "password" ? "text" : "password";
    });
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      await saveSmtp();
    });
    form.querySelector("#smtp-test")?.addEventListener("click", async () => {
      const saved = await saveSmtp();
      if (!saved) return;
      try {
        const res = await apiFetch("/api/config-center/test-connection", { method: "POST", body: { source: "smtp" } });
        toast(res.message, res.success ? "ok" : "er");
        const statusEl = container.querySelector("#smtp-status");
        if (statusEl) {
          statusEl.textContent = res.message;
          statusEl.style.color = res.success ? "var(--ok)" : "var(--er)";
        }
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  /* ---------- AI provider manager ---------- */
  function aiCardHtml(provider) {
    const canManage = isSuperAdmin(user);
    return `<div class="glass card-pad mb" style="box-shadow:none;">
      <div class="row" style="justify-content:space-between;align-items:flex-start;">
        <div style="min-width:0;">
          <strong>${esc(provider.name)}</strong>
          <span class="tag ${provider.is_active ? "ok" : "ne"}">${provider.is_active ? "Active" : "Inactive"}</span>
          ${provider.last_used_at ? `<span class="mu" style="font-size:11.5px;">last used ${esc(String(provider.last_used_at).slice(0, 16).replace("T", " "))}</span>` : ""}
          <div class="mu" style="font-size:12px;margin-top:2px;">${esc(provider.base_url)} · model: <strong>${esc(provider.model)}</strong> · key: ${esc(provider.api_key_masked || "not set")}</div>
        </div>
        ${
          canManage
            ? `<div class="btn-group">
                 <button type="button" class="btn btn-sm ai-edit" data-id="${provider.id}">Edit</button>
                 <button type="button" class="btn btn-sm ai-toggle" data-id="${provider.id}" data-active="${provider.is_active}">${provider.is_active ? "Deactivate" : "Activate"}</button>
                 <button type="button" class="btn btn-sm dg ai-delete" data-id="${provider.id}">Delete</button>
               </div>`
            : ""
        }
      </div>
    </div>`;
  }

  function aiPanelHtml() {
    const canManage = isSuperAdmin(user);
    return `
      <div class="glass card-pad mb" id="ai-panel">
        <div class="card-hd">
          <h3 style="margin:0;">AI Providers <span class="mu" style="font-size:13px;">(${aiProviders.length}/5)</span></h3>
          <div class="btn-group">
            <button type="button" class="btn btn-sm" id="ai-refresh">Refresh</button>
            ${canManage ? `<button type="button" class="btn pri btn-sm" id="ai-add" ${aiProviders.length >= 5 ? "disabled" : ""}>+ Add provider</button>` : ""}
          </div>
        </div>
        <div class="alert alert-in mb" style="font-size:12.5px;">
          Active providers rotate in round-robin order. Keys are encrypted at rest and never sent back to the browser.
        </div>
        <div id="ai-provider-list">
          ${aiProviders.length ? aiProviders.map(aiCardHtml).join("") : `<div class="mu">No AI provider configured yet.</div>`}
        </div>
        <div id="ai-form-slot"></div>
      </div>`;
  }

  function aiFormHtml(provider) {
    const editing = Boolean(provider);
    return `
      <form id="ai-form" class="form-stack glass card-pad" data-id="${provider?.id ?? ""}" style="margin-top:10px;">
        <h3 style="margin-top:0;">${editing ? `Edit ${esc(provider.name)}` : "Add AI provider"}</h3>
        <div class="form-row">
          <div class="form-group">
            <label>Provider name *</label>
            <input name="name" required maxlength="120" value="${esc(provider?.name || "")}" placeholder="OpenAI, Groq, Local…" />
          </div>
          <div class="form-group">
            <label>Base URL *</label>
            <input name="base_url" required value="${esc(provider?.base_url || "")}" placeholder="https://api.openai.com/v1" />
          </div>
        </div>
        <div class="form-group">
          <label>API key ${editing ? "" : "*"}</label>
          <div class="pw">
            <input name="api_key" type="password" autocomplete="off" placeholder="${editing ? "Leave blank to keep the stored key" : "sk-…"}" />
            <button type="button" id="ai-eye" aria-label="Show or hide key">👁</button>
          </div>
        </div>
        <div class="form-group">
          <label>Model *</label>
          <div class="row" style="align-items:center;">
            <input name="model" required list="ai-model-list" value="${esc(provider?.model || "")}" placeholder="gpt-4o-mini" style="flex:1;min-width:180px;" />
            <button type="button" class="btn" id="ai-fetch-models">Fetch models</button>
          </div>
          <datalist id="ai-model-list"></datalist>
          <div id="ai-form-status" class="mu" style="font-size:12px;margin-top:4px;"></div>
        </div>
        <div class="btn-group">
          <button type="submit" class="btn pri">Save &amp; activate</button>
          <button type="button" class="btn" id="ai-test">Test connection</button>
          <button type="button" class="btn" id="ai-cancel">Cancel</button>
        </div>
      </form>`;
  }

  function showAiForm(provider) {
    const slot = container.querySelector("#ai-form-slot");
    if (!slot) return;
    slot.innerHTML = aiFormHtml(provider);
    bindAiForm();
    slot.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function bindAiForm() {
    const form = container.querySelector("#ai-form");
    if (!form) return;
    const providerId = form.dataset.id ? Number(form.dataset.id) : null;
    const statusEl = form.querySelector("#ai-form-status");
    const keyInput = form.querySelector('input[name="api_key"]');
    const setStatus = (message, ok) => {
      if (!statusEl) return;
      statusEl.textContent = message;
      statusEl.style.color = ok ? "var(--ok)" : "var(--er)";
    };
    const probePayload = () => {
      const fd = new FormData(form);
      return {
        base_url: String(fd.get("base_url") || "").trim(),
        api_key: String(fd.get("api_key") || "").trim() || null,
        provider_id: providerId,
        model: String(fd.get("model") || "").trim() || null,
      };
    };

    form.querySelector("#ai-eye")?.addEventListener("click", () => {
      if (keyInput) keyInput.type = keyInput.type === "password" ? "text" : "password";
    });

    form.querySelector("#ai-fetch-models")?.addEventListener("click", async () => {
      const payload = probePayload();
      if (!payload.base_url) {
        setStatus("Base URL is required.", false);
        return;
      }
      setStatus("Fetching models…", true);
      try {
        const res = await apiFetch("/api/ai/providers/fetch-models", { method: "POST", body: payload });
        const list = form.querySelector("#ai-model-list");
        list.innerHTML = res.models.map((m) => `<option value="${esc(m)}"></option>`).join("");
        setStatus(res.models.length ? `${res.models.length} model(s) fetched. Pick one from the list.` : "Provider returned no models.", true);
      } catch (err) {
        setStatus(err.message, false);
        toast(err.message, "er");
      }
    });

    form.querySelector("#ai-test")?.addEventListener("click", async () => {
      const payload = probePayload();
      if (!payload.base_url) {
        setStatus("Base URL is required.", false);
        return;
      }
      setStatus("Testing provider…", true);
      try {
        const res = await apiFetch("/api/ai/providers/test", { method: "POST", body: payload });
        setStatus(res.message, res.success);
        toast(res.message, res.success ? "ok" : "er");
      } catch (err) {
        setStatus(err.message, false);
        toast(err.message, "er");
      }
    });

    form.querySelector("#ai-cancel")?.addEventListener("click", () => form.remove());

    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(form);
      const name = String(fd.get("name") || "").trim();
      const baseUrl = String(fd.get("base_url") || "").trim();
      const model = String(fd.get("model") || "").trim();
      const apiKey = String(fd.get("api_key") || "").trim();
      if (!name || !baseUrl || !model) {
        setStatus("Provider name, Base URL and Model are required.", false);
        return;
      }
      if (!providerId && !apiKey) {
        setStatus("API key is required for a new provider.", false);
        return;
      }
      try {
        if (providerId) {
          await apiFetch(`/api/ai/providers/${providerId}`, {
            method: "PATCH",
            body: { name, base_url: baseUrl, model, api_key: apiKey || null, is_active: true },
          });
        } else {
          await apiFetch("/api/ai/providers", {
            method: "POST",
            body: { name, base_url: baseUrl, model, api_key: apiKey, is_active: true },
          });
        }
        await reloadAiProviders();
        toast(providerId ? "Provider saved and activated." : "Provider added and activated.", "ok");
        refreshPanel();
      } catch (err) {
        setStatus(err.message, false);
        toast(err.message, "er");
      }
    });
  }

  function bindAiHandlers() {
    const panel = container.querySelector("#ai-panel");
    if (!panel) return;
    panel.querySelector("#ai-refresh")?.addEventListener("click", async () => {
      try {
        await reloadAiProviders();
        refreshPanel();
      } catch (err) {
        toast(err.message, "er");
      }
    });
    panel.querySelector("#ai-add")?.addEventListener("click", () => showAiForm(null));
    panel.querySelectorAll(".ai-edit").forEach((btn) => {
      btn.onclick = () => showAiForm(aiProviders.find((p) => p.id === Number(btn.dataset.id)) || null);
    });
    panel.querySelectorAll(".ai-toggle").forEach((btn) => {
      btn.onclick = async () => {
        try {
          await apiFetch(`/api/ai/providers/${btn.dataset.id}`, {
            method: "PATCH",
            body: { is_active: btn.dataset.active !== "true" },
          });
          await reloadAiProviders();
          refreshPanel();
          toast("Provider updated.", "ok");
        } catch (err) {
          toast(err.message, "er");
        }
      };
    });
    panel.querySelectorAll(".ai-delete").forEach((btn) => {
      btn.onclick = () => {
        const provider = aiProviders.find((p) => p.id === Number(btn.dataset.id));
        confirmBox(
          "Delete AI provider?",
          `"${provider?.name || "Provider"}" will be removed from the rotation.`,
          async () => {
            try {
              await apiFetch(`/api/ai/providers/${btn.dataset.id}`, { method: "DELETE" });
              await reloadAiProviders();
              refreshPanel();
              toast("Provider deleted.", "ok");
            } catch (err) {
              toast(err.message, "er");
            }
          },
          true
        );
      };
    });
    bindAiForm();
  }

  function renderTfaCardHtml() {    if (activeTab !== "security") return "";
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
          ${CONFIG_TABS.map(([id, label]) => `<button type="button" class="tab-btn ${activeTab === id ? "on" : ""}" role="tab" aria-selected="${activeTab === id}" data-tab="${id}">${esc(label)}</button>`).join("")}
        </div>
        <div id="cfg-panel" class="cfg-panel" role="tabpanel">${renderTabPanelContent()}</div>
      </div>
      ${renderTfaCardHtml()}
    `;

    container.querySelectorAll(".tab-btn[data-tab]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        activeTab = btn.dataset.tab;
        container.querySelectorAll(".tab-btn[data-tab]").forEach((tabBtn) => {
          const selected = tabBtn === btn;
          tabBtn.classList.toggle("on", selected);
          tabBtn.setAttribute("aria-selected", String(selected));
        });
        if (activeTab === "smart_assist" && !aiLoaded) {
          try {
            await reloadAiProviders();
          } catch (err) {
            toast(err.message, "er");
          }
        }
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
        const resultEl = btn.closest(".cfg-test-row")?.querySelector(".cfg-test-result");
        confirmBox(
          `Test ${source} connection?`,
          `A connection test will run against the configured ${source} endpoint using the stored credentials. Continue?`,
          async () => {
            if (resultEl) {
              resultEl.textContent = "Testing…";
              resultEl.style.color = "var(--mu)";
            }
            try {
              const res = await withLoader(() =>
                apiFetch("/api/config-center/test-connection", { method: "POST", body: { source } })
              );
              toast(res.message, res.success ? "ok" : "er");
              if (resultEl) {
                resultEl.textContent = `${res.success ? "Connected" : "Failed"} · ${res.message}`;
                resultEl.style.color = res.success ? "var(--ok)" : "var(--er)";
              }
            } catch (err) {
              toast(err.message, "er");
              if (resultEl) {
                resultEl.textContent = `Failed · ${err.message}`;
                resultEl.style.color = "var(--er)";
              }
            }
          },
          true
        );
      });
    });

    container.querySelectorAll(".cfg-eye").forEach((btn) => {
      btn.onclick = () => {
        const input = document.getElementById(btn.dataset.target);
        if (input) input.type = input.type === "password" ? "text" : "password";
      };
    });

    bindSmtpHandlers();
    bindAiHandlers();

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
          if (s.is_secret) {
            // Never send masked placeholders or blanks back for stored secrets.
            if (raw === MASKED_SECRET || raw === "") continue;
            payload[s.key] = raw;
          } else if (raw !== String(s.value ?? "")) {
            payload[s.key] = raw;
          }
        }
        const changeCount = Object.keys(payload).length;
        if (!changeCount) {
          toast("No changes to save.", "in");
          return;
        }
        const riskyKeys = items.filter((s) => payload[s.key] !== undefined && s.is_risky).map((s) => s.key);
        const doSave = async () => {
          try {
            items = await withLoader(() => apiFetch("/api/settings", { method: "PUT", body: { settings: payload } }));
            toast(`${changeCount} setting(s) saved.`, "ok");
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

  const exceptions = cockpit?.exceptions || {};
  const missingEods = exceptions.missing_eod || [];
  const openBlockers = exceptions.new_blockers || [];
  const lateList = exceptions.hrms_attendance_discrepancies || [];
  const delayedTasks = exceptions.tasks_delayed || [];
  const escalations = exceptions.unresolved_escalations || [];

  container.innerHTML = `
    <div class="alert alert-wr mb">
      <strong>Smart Assist:</strong> configure one or more AI providers in Config Center → Smart Assist (up to 5, round-robin). Without an active provider, Ask Fryday below will explain what is missing. The deterministic Morning Briefing stays available from live database evidence.
    </div>
    ${loadErr ? errorState(loadErr) : ""}
    <div class="grid">
      <div class="glass tilt"><div class="mu" style="font-size:12px">Active Exceptions</div><div class="kv" data-v="${missingEods.length + openBlockers.length + lateList.length + delayedTasks.length + escalations.length}">0</div></div>
      <div class="glass tilt"><div class="mu" style="font-size:12px">Missing EODs</div><div class="kv" data-v="${missingEods.length}">0</div></div>
      <div class="glass tilt"><div class="mu" style="font-size:12px">Open Blockers</div><div class="kv" data-v="${openBlockers.length}">0</div></div>
      <div class="glass tilt"><div class="mu" style="font-size:12px">Late / Absent</div><div class="kv" data-v="${lateList.length}">0</div></div>
    </div>
    <div class="grid-2">
      <div class="glass card-pad">
        <div class="card-hd">
          <h3>✨ Morning Exception Digest (${esc(todayIso())})</h3>
          <span class="tag ok">Live DB Triage</span>
        </div>
        <div class="ev-box">
          <strong>Missing EOD Follow-ups (${missingEods.length}):</strong>
          <div class="mu" style="font-size:12.5px">${missingEods.length ? missingEods.slice(0, 5).map((x) => esc(x.employee_name || x.full_name || x.message || "Record")).join(", ") : "All present members submitted EOD."}</div>
        </div>
        <div class="ev-box pm-b">
          <strong>Open Blockers (${openBlockers.length}):</strong>
          <div class="mu" style="font-size:12.5px">${openBlockers.length ? openBlockers.slice(0, 5).map((x) => `${esc(x.employee_name || x.raw_author || "Member")}: ${esc(x.title || x.description || "Blocker")}`).join(" | ") : "No open sprint blockers."}</div>
        </div>
        <div class="ev-box hr-b">
          <strong>Attendance Punctuality Flags (${lateList.length}):</strong>
          <div class="mu" style="font-size:12.5px">${lateList.length ? lateList.slice(0, 5).map((x) => `${esc(x.employee_name || x.raw_author || "Member")} (${esc(x.status || x.reason || "flag")})`).join(", ") : "Zero late or absent exceptions."}</div>
        </div>
        <button type="button" class="btn pri btn-sm" id="sa-open-cockpit">Resolve in Daily Cockpit →</button>
      </div>
      <div class="glass card-pad">
        <div class="card-hd">
          <h3>Ask Fryday</h3>
          <span class="tag ok">Round-robin AI</span>
        </div>
        <p class="mu" style="font-size:13px">Uses aggregate, read-only context. Fryday never changes data from here.</p>
        <form id="sa-ask-form" class="form-stack">
          <input name="question" type="text" minlength="3" maxlength="1000" placeholder="e.g. What should I focus on today?" required />
          <div class="btn-group">
            <button type="submit" class="btn pri btn-sm">Ask</button>
            <button type="button" class="btn btn-sm" id="sa-go-hr">Try Factual [DRAFT] in HR Eval</button>
            <button type="button" class="btn btn-sm" id="sa-go-pmo">Try Factual [DRAFT] in PMO Eval</button>
          </div>
        </form>
        <div id="sa-answer" class="mu" style="font-size:13px;margin-top:8px;"></div>
      </div>
    </div>
  `;

  document.getElementById("sa-open-cockpit")?.addEventListener("click", () => navigate("daily_monitor"));
  document.getElementById("sa-go-hr")?.addEventListener("click", () => navigate("hr_evaluations"));
  document.getElementById("sa-go-pmo")?.addEventListener("click", () => navigate("pmo_evaluations"));
  document.getElementById("sa-ask-form")?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const question = String(new FormData(ev.target).get("question") || "").trim();
    const box = document.getElementById("sa-answer");
    if (!question || !box) return;
    box.textContent = "Thinking…";
    try {
      const res = await apiFetch("/api/ai/ask", { method: "POST", body: { question } });
      box.innerHTML = `<div class="ev-box"><strong>${esc(res.provider)}</strong> <span class="mu">(${esc(res.model)})</span><div>${esc(res.answer)}</div></div>`;
    } catch (err) {
      box.innerHTML = `<span class="tag wr">${esc(err.message)}</span>`;
    }
  });
  tilt(container);
  countUp(container);
}
