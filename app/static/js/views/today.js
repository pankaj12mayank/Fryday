import { apiFetch } from "../api.js";
import {
  countUp,
  currentMonthIso,
  emptyState,
  errorState,
  esc,
  skeletonHtml,
  tilt,
  todayIso,
  toast,
} from "../core.js";
import { hydrateChallengeCard } from "./challenge_ui.js";

const ROLE_LABEL = {
  super_admin: "Super Admin",
  project_manager: "PMO / Project Manager",
  hr: "HR",
  employee: "Employee",
};

function greeting() {
  const h = new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 17) return "Good afternoon";
  return "Good evening";
}

function dateLabel() {
  return new Date().toLocaleDateString("en-GB", {
    weekday: "short",
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function actionRow({ label, count, hint, go, tab }) {
  const hasCount = count !== null && count !== undefined;
  const num = Number(count) || 0;
  const tagClass = hasCount ? (num > 0 ? "wr" : "ok") : "ne";
  return `<button type="button" class="today-action" data-go="${esc(go)}"${tab ? ` data-tab="${esc(tab)}"` : ""}
    style="width:100%;display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px 12px;margin-bottom:8px;border-radius:12px;border:1px solid var(--bd);background:var(--gl);cursor:pointer;color:inherit;font:inherit;text-align:left;">
    <span>
      <strong style="display:block;">${esc(label)}</strong>
      ${hint ? `<span class="mu" style="font-size:12px;">${esc(hint)}</span>` : ""}
    </span>
    <span class="tag ${tagClass}">${hasCount ? num : "→"}</span>
  </button>`;
}

function quickActions(buttons) {
  return buttons
    .map(
      ([label, go, params]) =>
        `<button type="button" class="btn today-quick" data-go="${esc(go)}"${
          params ? ` data-params="${esc(JSON.stringify(params))}"` : ""
        } style="margin:0 8px 8px 0;">${esc(label)}</button>`
    )
    .join("");
}

function bindActions(container, navigate) {
  container.querySelectorAll(".today-action, .today-quick").forEach((btn) => {
    btn.onclick = () => {
      const params = btn.dataset.params ? JSON.parse(btn.dataset.params) : {};
      if (btn.dataset.tab) params.tab = btn.dataset.tab;
      navigate(btn.dataset.go, params);
    };
  });
}

export async function renderTodayView(container, { user, navigate }) {
  container.innerHTML = skeletonHtml(4);
  try {
    if (user.role === "employee") {
      await renderEmployeeToday(container, { user, navigate });
    } else {
      await renderStaffToday(container, { user, navigate });
    }
    await hydrateChallengeCard(container);
    tilt(container);
    countUp(container);
  } catch (err) {
    toast(err.message, "er");
    container.innerHTML = errorState(err.message);
  }
}

async function renderStaffToday(container, { user, navigate }) {
  const cockpit = await apiFetch(`/api/daily/cockpit?record_date=${encodeURIComponent(todayIso())}`);
  const s = cockpit?.summary || {};
  const exc = cockpit?.exceptions || {};

  const rows = [
    { label: "Records requiring review", count: s.records_requiring_review, hint: "Daily review queue", go: "daily_monitor" },
    { label: "Pending actions", count: s.pending_actions, hint: "Approvals & escalations", go: "daily_monitor" },
    { label: "Missing EOD", count: (exc.missing_eod || []).length, hint: "Follow up today", go: "daily_monitor", tab: "missing_eod" },
    { label: "New blockers", count: (exc.new_blockers || []).length, hint: "Adhocs / hurdles", go: "daily_monitor", tab: "new_blockers" },
    { label: "Delayed tasks", count: (exc.tasks_delayed || []).length, hint: "Overdue deliverables", go: "daily_monitor", tab: "tasks_delayed" },
    { label: "Data import errors", count: s.data_import_errors, hint: "Uploads needing fixes", go: "uploads" },
  ];

  const quickByRole = {
    super_admin: [
      ["Daily Cockpit", "daily_monitor"],
      ["Uploads", "uploads"],
      ["Evaluate", "evaluate"],
      ["Reports", "reports"],
      ["Team Analytics", "team_analytics"],
      ["Smart Assist", "smart_assist"],
      ["Admin", "admin_hub"],
    ],
    project_manager: [
      ["Cockpit", "daily_monitor"],
      ["Uploads", "scrum_upload"],
      ["Tasks", "tasks"],
      ["Evaluate", "evaluate"],
      ["Reports", "reports"],
      ["Team Analytics", "team_analytics"],
      ["Smart Assist", "smart_assist"],
    ],
    hr: [
      ["Cockpit", "daily_monitor"],
      ["HRMS Upload", "hrms_upload"],
      ["Evaluate", "evaluate"],
      ["Reports", "reports"],
      ["Team Analytics", "team_analytics"],
      ["Smart Assist", "smart_assist"],
      ["Admin", "admin_hub"],
    ],
  };

  const totalOpen = rows.reduce((sum, r) => sum + (Number(r.count) || 0), 0);

  container.innerHTML = `
    <div class="glass card-pad mb">
      <div class="row" style="justify-content:space-between;align-items:flex-start;">
        <div>
          <h2 style="margin:0 0 4px;">${greeting()}, ${esc(user.full_name)}</h2>
          <div class="mu">${esc(dateLabel())} · ${esc(ROLE_LABEL[user.role] || user.role)}</div>
        </div>
        <span class="tag ${totalOpen ? "wr" : "ok"}">${totalOpen ? `${totalOpen} open` : "All clear"}</span>
      </div>
    </div>

    <div class="grid-2">
      <div class="glass card-pad">
        <div class="card-hd">
          <h3 style="margin:0;">Aaj tumhare paas</h3>
          <button type="button" class="btn btn-sm" id="today-refresh">Refresh</button>
        </div>
        ${rows.map(actionRow).join("")}
        ${totalOpen === 0 ? `<p class="mu" style="font-size:13px;">Sab clear hai 🎉 Koi pending exception nahi.</p>` : ""}
      </div>

      <div id="challenge-slot"></div>
    </div>

    <div class="grid-2" style="margin-top:14px;">
      <div class="glass card-pad">
        <h3>Quick actions</h3>
        <div>${quickActions(quickByRole[user.role] || [])}</div>
        <div class="mu" style="font-size:12.5px;margin-top:10px;">Har action seedha usi screen par le jayega jahan kaam hai.</div>
      </div>

      <div class="glass card-pad">
        <h3>Team pulse (${esc(cockpit?.record_date || todayIso())})</h3>
        <div class="grid" style="margin-bottom:0;">
          <div><div class="mu">Records processed</div><div class="kv" data-v="${Number(s.total_records_processed) || 0}">0</div></div>
          <div><div class="mu">Critical delivery issues</div><div class="kv" data-v="${Number(s.critical_delivery_issues) || 0}">0</div></div>
          <div><div class="mu">Unassigned / unmatched</div><div class="kv" data-v="${(exc.unassigned_tasks || []).length}">0</div></div>
          <div><div class="mu">HRMS discrepancies</div><div class="kv" data-v="${(exc.hrms_attendance_discrepancies || []).length}">0</div></div>
        </div>
      </div>
    </div>`;

  bindActions(container, navigate);
  document.getElementById("today-refresh").onclick = () =>
    renderTodayView(container, { user, navigate });
}

async function renderEmployeeToday(container, { user, navigate }) {
  const employees = await apiFetch("/api/employees");
  const me = employees[0];
  if (!me) {
    container.innerHTML = `<div class="glass card-pad">${emptyState(
      "No employee profile is linked to your account yet. Contact HR."
    )}</div>`;
    return;
  }
  const [dash, tasks, eods] = await Promise.all([
    apiFetch(`/api/dashboards/employee/${me.id}?period_month=${encodeURIComponent(currentMonthIso())}`),
    apiFetch("/api/tasks"),
    apiFetch("/api/uploads/eod"),
  ]);
  const s = dash.summary || {};
  const openTasks = tasks.filter((t) => !["completed", "cancelled"].includes(t.status)).length;
  const eodToday = eods.some((e) => e.eod_date === todayIso());

  const rows = [
    {
      label: "EOD today",
      count: eodToday ? 1 : 0,
      hint: eodToday ? "Submitted — thanks!" : "Abhi submit karo",
      go: "my_eod",
    },
    { label: "Open tasks", count: openTasks, hint: "Assigned to you", go: "tasks" },
    { label: "Monthly status", count: null, hint: String(s.monthly_status || "draft").replace(/_/g, " "), go: "monthly_eval" },
  ];

  container.innerHTML = `
    <div class="glass card-pad mb">
      <div class="row" style="justify-content:space-between;align-items:flex-start;">
        <div>
          <h2 style="margin:0 0 4px;">${greeting()}, ${esc(user.full_name)}</h2>
          <div class="mu">${esc(dateLabel())} · ${esc(me.designation || "Employee")} · ${esc(me.department || "")}</div>
        </div>
        <span class="tag ne">${esc(eodToday ? "EOD done" : "EOD pending")}</span>
      </div>
    </div>

    <div class="grid">
      <div class="glass tilt"><div class="mu">HR score (${esc(currentMonthIso())})</div><div class="kv" data-v="${Number(s.hr_score) || 0}" data-dec="1">0</div></div>
      <div class="glass tilt"><div class="mu">PMO score</div><div class="kv" data-v="${Number(s.pmo_score) || 0}" data-dec="1">0</div></div>
      <div class="glass tilt"><div class="mu">Overall score</div><div class="kv" data-v="${Number(s.overall_score) || 0}" data-dec="1">0</div></div>
      <div class="glass tilt"><div class="mu">On-time delivery</div><div class="kv" data-v="${Number(s.on_time_delivery_pct) || 0}" data-suffix="%">0</div></div>
    </div>

    <div class="grid-2">
      <div class="glass card-pad">
        <h3>Aaj tumhare paas</h3>
        ${rows.map(actionRow).join("")}
      </div>
      <div id="challenge-slot"></div>
    </div>

    <div class="glass card-pad" style="margin-top:14px;">
      <h3>Quick actions</h3>
      <div>${quickActions([
        ["Submit EOD", "my_eod"],
        ["My Tasks", "tasks"],
        ["My Reports", "reports"],
        ["Profile", "employee_dashboard"],
      ])}</div>
      <div class="mu" style="font-size:12.5px;margin-top:10px;">EOD roz submit karo taaki tumhara score aur record saaf rahe.</div>
    </div>`;

  bindActions(container, navigate);
}
