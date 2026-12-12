import { errorState, esc } from "../core.js";
import {
  renderAuditLogsView,
  renderBackupsView,
  renderConfigCenterView,
  renderMcpView,
  renderUsersView,
} from "./admin.js";
import { renderHrEvaluationsView } from "./hr_evaluations.js";
import { renderMonthlyEvalView } from "./monthly_eval.js";
import { renderPmoEvaluationsView } from "./pmo_evaluations.js";

/**
 * Group existing views behind one tabbed hub so the sidebar stays short.
 * Each tab reuses the original renderer untouched.
 */
async function drawHub(container, ctx, { title, subtitle, tabs }) {
  container.innerHTML = `
    <div class="glass card-pad mb">
      <h2 style="margin:0 0 2px;">${esc(title)}</h2>
      <div class="mu" style="margin-bottom:12px;">${esc(subtitle)}</div>
      <div class="row" id="hub-tabs">
        ${tabs
          .map(([id, label]) => `<button type="button" class="tab-btn" data-hub="${esc(id)}">${esc(label)}</button>`)
          .join("")}
      </div>
    </div>
    <div id="hub-body"></div>`;

  const body = container.querySelector("#hub-body");
  const buttons = [...container.querySelectorAll("[data-hub]")];

  let busy = false;

  async function activate(id) {
    // One render at a time: a slow earlier tab must not paint over a newer one.
    if (busy) return;
    busy = true;
    buttons.forEach((b) => {
      b.classList.toggle("on", b.dataset.hub === id);
      b.disabled = true;
    });
    body.innerHTML = "";
    const tab = tabs.find(([tid]) => tid === id) || tabs[0];
    try {
      await tab[2](body, ctx);
    } catch (err) {
      body.innerHTML = errorState(err.message);
    } finally {
      busy = false;
      buttons.forEach((b) => (b.disabled = false));
    }
  }

  buttons.forEach((btn) => {
    btn.onclick = () => {
      if (!btn.classList.contains("on")) activate(btn.dataset.hub);
    };
  });

  await activate(tabs[0][0]);
}

export async function renderEvaluateHubView(container, ctx) {
  const { user } = ctx;
  const tabs = [];
  if (user.role === "super_admin" || user.role === "hr") {
    tabs.push(["hr", "HR Evaluation (6)", renderHrEvaluationsView]);
  }
  if (user.role === "super_admin" || user.role === "project_manager") {
    tabs.push(["pmo", "PMO Evaluation (8)", renderPmoEvaluationsView]);
  }
  tabs.push(["monthly", "Monthly Sign-Off", renderMonthlyEvalView]);

  await drawHub(container, ctx, {
    title: "Evaluate",
    subtitle: "Human-scored HR & PMO parameters and the 3-gate monthly sign-off.",
    tabs,
  });
}

export async function renderAdminHubView(container, ctx) {
  const { user } = ctx;
  const tabs = [["config", "Config Center", renderConfigCenterView]];
  if (user.role === "super_admin" || user.role === "project_manager") {
    tabs.push(["users", "Users & Sessions", renderUsersView]);
  }
  tabs.push(["audit", "Activity & Logs", renderAuditLogsView]);
  if (user.role === "super_admin") {
    tabs.push(["backups", "Backup & Restore", renderBackupsView]);
  }
  if (user.role === "super_admin" || user.role === "project_manager") {
    tabs.push(["mcp", "MCP Config", renderMcpView]);
  }

  await drawHub(container, ctx, {
    title: "Admin",
    subtitle: "Workspace configuration, access control, audit trail and operations.",
    tabs,
  });
}
