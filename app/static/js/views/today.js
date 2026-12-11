import { apiFetch } from "../api.js";
import {
  countUp,
  currentMonthIso,
  emptyState,
  errorState,
  esc,
  getChartPalette,
  renderChart,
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

function pct(value, max) {
  const n = Number(value) || 0;
  if (!max) return 0;
  return Math.max(4, Math.min(100, Math.round((n / max) * 100)));
}

function statCard({ label, value, suffix = "", dec = 0, hint, tone = "ne", icon = "•", width = 0 }) {
  return `<div class="glass tilt today-stat" data-tone="${esc(tone)}">
    <div class="today-stat-top">
      <span class="today-stat-icon" aria-hidden="true">${esc(icon)}</span>
      <span class="mu">${esc(label)}</span>
    </div>
    <div class="kv" data-v="${Number(value) || 0}"${dec ? ` data-dec="${dec}"` : ""}${suffix ? ` data-suffix="${esc(suffix)}"` : ""}>0</div>
    <div class="today-stat-hint">${esc(hint || "")}</div>
    <div class="today-stat-bar" aria-hidden="true"><i style="width:${width}%"></i></div>
  </div>`;
}

function heroBlock({ user, chips, note, tone = "ne" }) {
  return `<div class="glass today-hero tilt">
    <div class="today-hero-copy">
      <span class="tag ${tone}">${esc(ROLE_LABEL[user.role] || user.role)}</span>
      <h2>${greeting()}, ${esc(user.full_name)}</h2>
      <div class="mu">${esc(dateLabel())}</div>
      ${note ? `<p class="today-hero-note">${esc(note)}</p>` : ""}
      <div class="today-hero-chips">
        ${chips.map(([label, value]) => `<span class="today-chip"><span class="mu">${esc(label)}</span><b>${esc(value)}</b></span>`).join("")}
      </div>
    </div>
    <div class="today-hero-visual" aria-hidden="true">
      <div class="today-orb"></div>
      <div class="today-float today-float-a"><span class="mu">Focus</span><b>Exceptions first</b></div>
      <div class="today-float today-float-b"><span class="mu">Audit</span><b>Every decision logged</b></div>
      <div class="today-float today-float-c"><span class="mu">Sign-off</span><b>Locked sequence</b></div>
    </div>
  </div>`;
}

function actionRow({ label, count, hint, go, tab }) {
  const hasCount = count !== null && count !== undefined;
  const num = Number(count) || 0;
  const tagClass = hasCount ? (num > 0 ? "wr" : "ok") : "ne";
  return `<button type="button" class="today-action" data-go="${esc(go)}"${tab ? ` data-tab="${esc(tab)}"` : ""}>
    <span class="today-action-copy">
      <strong>${esc(label)}</strong>
      ${hint ? `<span class="mu">${esc(hint)}</span>` : ""}
    </span>
    <span class="tag ${tagClass}">${hasCount ? num : "→"}</span>
  </button>`;
}

function quickActions(buttons) {
  return buttons
    .map(([label, go, params]) => `<button type="button" class="btn today-quick" data-go="${esc(go)}"${params ? ` data-params="${esc(JSON.stringify(params))}"` : ""}>${esc(label)}</button>`)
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

function chartCard(id, title, tag, height = 210) {
  return `<div class="glass card-pad today-chart-card tilt">
    <div class="card-hd"><h3>${esc(title)}</h3>${tag ? `<span class="tag ne">${esc(tag)}</span>` : ""}</div>
    <div class="today-chart" style="height:${height}px"><canvas id="${esc(id)}"></canvas></div>
  </div>`;
}

function eodStrip(eodDates) {
  const days = [];
  for (let i = 6; i >= 0; i -= 1) {
    const d = new Date();
    d.setHours(12, 0, 0, 0);
    d.setDate(d.getDate() - i);
    const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    days.push({ iso, label: d.toLocaleDateString("en-GB", { weekday: "narrow" }), done: eodDates.has(iso) });
  }
  return `<div class="today-strip" aria-label="EOD activity for the last 7 days">
    ${days.map((d) => `<span class="today-dot ${d.done ? "on" : ""}" title="${esc(d.iso)}${d.done ? " · EOD submitted" : " · no EOD"}">${esc(d.label)}</span>`).join("")}
  </div>`;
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
  const pal = getChartPalette();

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
  const maxRow = Math.max(1, ...rows.map((r) => Number(r.count) || 0));
  const processed = Number(s.total_records_processed) || 0;
  const critical = Number(s.critical_delivery_issues) || 0;

  container.innerHTML = `
    ${heroBlock({
      user,
      tone: totalOpen ? "wr" : "ok",
      note: totalOpen ? "Your queue is exception-first: clear the items below and everything else stays on track." : "Everything is clear for today. Review the pulse and keep your records current.",
      chips: [
        ["Open items", String(totalOpen), totalOpen ? "wr" : "ok"],
        ["Processed", String(processed), "ne"],
        ["Critical", String(critical), critical ? "er" : "ok"],
      ],
    })}

    <div class="today-stats">
      ${statCard({ label: "Records processed", value: processed, hint: "Daily performance records", tone: "ok", icon: "◔", width: 100 })}
      ${statCard({ label: "Review queue", value: s.records_requiring_review, hint: "Awaiting HR / PMO review", tone: "wr", icon: "◑", width: pct(s.records_requiring_review, maxRow) })}
      ${statCard({ label: "Pending actions", value: s.pending_actions, hint: "Approvals & escalations", tone: "ac", icon: "◆", width: pct(s.pending_actions, maxRow) })}
      ${statCard({ label: "Missing EOD", value: (exc.missing_eod || []).length, hint: "Employees to follow up", tone: "er", icon: "◕", width: pct((exc.missing_eod || []).length, maxRow) })}
    </div>

    <div class="grid-2">
      <div class="glass card-pad today-chart-card tilt">
        <div class="card-hd"><h3>Exception mix</h3><span class="tag ne">Today</span></div>
        <div class="today-chart" style="height:220px"><canvas id="today-exception-chart"></canvas></div>
      </div>
      ${chartCard("today-pulse-chart", "Team pulse", "Live", 220)}
    </div>

    <div class="grid-2">
      <div class="glass card-pad today-actions-card">
        <div class="card-hd">
          <h3 style="margin:0;">Your actions today</h3>
          <button type="button" class="btn btn-sm" id="today-refresh">Refresh</button>
        </div>
        ${rows.map(actionRow).join("")}
        ${totalOpen === 0 ? `<p class="mu" style="font-size:13px;">All clear. No pending exceptions.</p>` : ""}
      </div>

      <div id="challenge-slot"></div>
    </div>

    <div class="glass card-pad today-quick-card">
      <div class="card-hd"><h3>Quick actions</h3><span class="tag ne">${esc(ROLE_LABEL[user.role] || user.role)}</span></div>
      <div class="today-quick-wrap">${quickActions(quickByRole[user.role] || [])}</div>
      <div class="mu" style="font-size:12.5px;margin-top:10px;">Every action opens the exact screen where you complete the work.</div>
    </div>`;

  bindActions(container, navigate);
  document.getElementById("today-refresh").onclick = () => renderTodayView(container, { user, navigate });

  const mixRows = rows.filter((r) => Number(r.count) > 0);
  renderChart("today-exception-chart", {
    type: "doughnut",
    data: {
      labels: mixRows.length ? mixRows.map((r) => r.label) : ["All clear"],
      datasets: [
        {
          data: mixRows.length ? mixRows.map((r) => Number(r.count) || 0) : [1],
          backgroundColor: mixRows.length
            ? [pal.danger, pal.amber, pal.orange, pal.teal, pal.muted, pal.border]
            : [pal.teal],
          borderWidth: 0,
          hoverOffset: 6,
        },
      ],
    },
    options: {
      cutout: "68%",
      plugins: { legend: { position: "bottom" } },
    },
  });

  renderChart("today-pulse-chart", {
    type: "bar",
    data: {
      labels: ["Processed", "Review", "Pending", "Critical"],
      datasets: [
        {
          label: "Today",
          data: [processed, Number(s.records_requiring_review) || 0, Number(s.pending_actions) || 0, critical],
          backgroundColor: [pal.teal, pal.amber, pal.orange, pal.danger],
          borderRadius: 8,
          maxBarThickness: 44,
        },
      ],
    },
    options: {
      plugins: { legend: { display: false } },
      scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
    },
  });
}

async function renderEmployeeToday(container, { user, navigate }) {
  const employees = await apiFetch("/api/employees");
  const me = employees[0];
  if (!me) {
    container.innerHTML = `<div class="glass card-pad">${emptyState("No employee profile is linked to your account yet. Contact HR.")}</div>`;
    return;
  }
  const [dash, tasks, eods] = await Promise.all([
    apiFetch(`/api/dashboards/employee/${me.id}?period_month=${encodeURIComponent(currentMonthIso())}`),
    apiFetch("/api/tasks"),
    apiFetch("/api/uploads/eod"),
  ]);
  const s = dash.summary || {};
  const pal = getChartPalette();
  const openTasks = tasks.filter((t) => !["completed", "cancelled"].includes(t.status)).length;
  const eodToday = eods.some((e) => e.eod_date === todayIso());
  const eodDates = new Set(eods.map((e) => e.eod_date));
  const trend = (dash.daily_trend || []).slice(-14);
  const overall = Number(s.overall_score) || 0;

  const rows = [
    { label: "EOD today", count: eodToday ? 1 : 0, hint: eodToday ? "Submitted — thanks!" : "Submit now", go: "my_eod" },
    { label: "Open tasks", count: openTasks, hint: "Assigned to you", go: "tasks" },
    { label: "Monthly status", count: null, hint: String(s.monthly_status || "draft").replace(/_/g, " "), go: "monthly_eval" },
  ];

  container.innerHTML = `
    ${heroBlock({
      user,
      tone: eodToday ? "ok" : "wr",
      note: eodToday ? "Your EOD is in for today. Keep the streak going." : "Submit your EOD before the cut-off to keep your record and score current.",
      chips: [
        ["EOD days", String(s.eod_days ?? 0), "ne"],
        ["Scrum days", String(s.scrum_days ?? 0), "ne"],
        ["Late days", String(s.late_days ?? 0), Number(s.late_days) ? "wr" : "ok"],
      ],
    })}

    <div class="today-stats">
      ${statCard({ label: `HR score (${currentMonthIso()})`, value: s.hr_score, dec: 1, hint: "Evidence-linked", tone: "ok", icon: "◔", width: pct(s.hr_score, 100) })}
      ${statCard({ label: "PMO score", value: s.pmo_score, dec: 1, hint: "Delivery & Scrum", tone: "ac", icon: "◑", width: pct(s.pmo_score, 100) })}
      ${statCard({ label: "Overall score", value: overall, dec: 1, hint: "Weighted composite", tone: "wr", icon: "◆", width: pct(overall, 100) })}
      ${statCard({ label: "On-time delivery", value: s.on_time_delivery_pct, suffix: "%", dec: 1, hint: "Completed tasks on time", tone: "ok", icon: "▲", width: pct(s.on_time_delivery_pct, 100) })}
    </div>

    <div class="grid-2">
      <div class="glass card-pad today-chart-card tilt">
        <div class="card-hd"><h3>Overall score</h3><span class="tag ne">${esc(currentMonthIso())}</span></div>
        <div class="today-gauge-wrap" style="height:200px">
          <canvas id="today-score-gauge"></canvas>
          <div class="today-gauge-center"><div class="kv" data-v="${overall}" data-dec="1">0</div><span class="mu">of 100</span></div>
        </div>
        <div class="today-strip-wrap"><span class="mu">Last 7 days of EOD</span>${eodStrip(eodDates)}</div>
      </div>
      ${chartCard("today-trend-chart", "Score trend", "Last 14 days", 240)}
    </div>

    <div class="grid-2">
      <div class="glass card-pad today-actions-card">
        <h3>Your actions today</h3>
        ${rows.map(actionRow).join("")}
      </div>
      <div id="challenge-slot"></div>
    </div>

    <div class="glass card-pad today-quick-card" style="margin-top:14px;">
      <h3>Quick actions</h3>
      <div class="today-quick-wrap">${quickActions([
        ["Submit EOD", "my_eod"],
        ["My Tasks", "tasks"],
        ["My Reports", "reports"],
        ["Profile", "employee_dashboard"],
      ])}</div>
      <div class="mu" style="font-size:12.5px;margin-top:10px;">Submit your EOD daily to keep your record and score current.</div>
    </div>`;

  bindActions(container, navigate);

  renderChart("today-score-gauge", {
    type: "doughnut",
    data: {
      labels: ["Score", "Remaining"],
      datasets: [{ data: [overall, Math.max(100 - overall, 0)], backgroundColor: [pal.orange, pal.border], borderWidth: 0 }],
    },
    options: { cutout: "78%", plugins: { legend: { display: false }, tooltip: { enabled: false } } },
  });

  renderChart("today-trend-chart", {
    type: "line",
    data: {
      labels: trend.map((d) => d.date.slice(5)),
      datasets: [
        { label: "HR", data: trend.map((d) => d.hr_score), borderColor: pal.teal, backgroundColor: "transparent", tension: 0.35, pointRadius: 2 },
        { label: "PMO", data: trend.map((d) => d.pmo_score), borderColor: pal.amber, backgroundColor: "transparent", tension: 0.35, pointRadius: 2 },
        { label: "Composite", data: trend.map((d) => d.composite_score), borderColor: pal.orange, backgroundColor: "transparent", tension: 0.35, pointRadius: 2, borderWidth: 2.5 },
      ],
    },
    options: {
      plugins: { legend: { position: "bottom" } },
      scales: { y: { beginAtZero: true, suggestedMax: 100 }, x: { grid: { display: false } } },
    },
  });
}
