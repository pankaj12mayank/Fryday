import { apiFetch } from "../api.js";
import {
  closeModal,
  countUp,
  currentMonthIso,
  emptyState,
  errorState,
  esc,
  getChartPalette,
  openModal,
  pager,
  renderChart,
  scoreBadge,
  skeletonHtml,
  statusBadge,
  tilt,
  todayIso,
  toast,
} from "../core.js";

export async function renderEmployeeDashboard(container, { params, user }) {
  // Self-service employees only ever have their own profile: no employee picker.
  const isSelfService = user?.role === "employee";
  let periodMonth = currentMonthIso();
  let employees = [];
  let selectedEmpId = params?.employeeId || null;
  let taskPage = 1;
  let taskPageSize = 5;

  async function init() {
    container.innerHTML = skeletonHtml(4);
    try {
      employees = await apiFetch("/api/employees");
      if (!selectedEmpId && employees.length) {
        selectedEmpId = employees[0].id;
      }
      if (!selectedEmpId) {
        container.innerHTML = `<div class="glass card-pad">${emptyState("No employees in directory yet. Add employees in Employee Directory first.")}</div>`;
        return;
      }
      await loadEmployeeData();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  async function loadEmployeeData() {
    const data = await apiFetch(`/api/dashboards/employee/${selectedEmpId}?period_month=${encodeURIComponent(periodMonth)}`);
    render(data);
  }

  function render(data) {
    const emp = data.employee;
    const s = data.summary;
    const attEntries = Object.entries(data.attendance_breakdown || {});
    const pal = getChartPalette();
    const tasksAll = data.tasks || [];
    const taskSlice = tasksAll.slice((taskPage - 1) * taskPageSize, taskPage * taskPageSize);

    container.innerHTML = `
      <div class="glass fl mb">
        ${
          isSelfService
            ? ""
            : `<label class="mu" for="ed-emp">Employee</label>
               <select id="ed-emp">
                 ${employees.map((e) => `<option value="${e.id}" ${e.id === emp.id ? "selected" : ""}>${esc(e.employee_code)} - ${esc(e.full_name)}</option>`).join("")}
               </select>`
        }
        <label class="mu" for="ed-month">Month</label>
        <input id="ed-month" type="month" value="${esc(periodMonth)}" />
        <button type="button" class="btn btn-sm" id="ed-refresh">Refresh</button>
        <button type="button" class="btn pri btn-sm" id="ed-submit-eod" style="margin-left:auto;">Submit EOD</button>
      </div>

      <div class="glass card-pad">
        <div class="row" style="justify-content:space-between;">
          <div>
            <h2 style="margin:0;">${esc(emp.full_name)} <small class="mu">(${esc(emp.employee_code)})</small></h2>
            <div class="mu">${esc(emp.designation)} · ${esc(emp.department)} ${emp.team_name ? `· ${esc(emp.team_name)}` : ""}</div>
          </div>
          <div class="row">${statusBadge(emp.status)} ${statusBadge(s.monthly_status)}</div>
        </div>
      </div>

      <div class="grid">
        <div class="glass tilt">
          <div class="mu">HR Score (${esc(periodMonth)})</div>
          <div class="kv" data-v="${s.hr_score}" data-dec="1">${s.hr_score.toFixed(1)}</div>
          <div class="mu" style="font-size:12px;">Present: ${s.attendance_days}d · Late: ${s.late_days}d</div>
        </div>
        <div class="glass tilt">
          <div class="mu">PMO Score (${esc(periodMonth)})</div>
          <div class="kv" data-v="${s.pmo_score}" data-dec="1">${s.pmo_score.toFixed(1)}</div>
          <div class="mu" style="font-size:12px;">Scrum: ${s.scrum_days}d · EOD: ${s.eod_days}d</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Overall Score</div>
          <div class="kv" data-v="${s.overall_score}" data-dec="1">${s.overall_score.toFixed(1)}</div>
          <div class="mu" style="font-size:12px;">Status: ${esc(s.monthly_status.replace(/_/g, " "))}</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Task Delivery</div>
          <div class="kv" data-v="${s.on_time_delivery_pct}" data-suffix="%">${s.on_time_delivery_pct}%</div>
          <div class="mu" style="font-size:12px;">${s.tasks_completed}/${s.tasks_total} tasks completed</div>
        </div>
      </div>

      <div class="grid-2">
        <div class="glass tilt">
          <h3>Daily Score Trend (${esc(periodMonth)})</h3>
          <div class="chart-box"><canvas id="ed-trend-chart"></canvas></div>
        </div>
        <div class="glass tilt">
          <h3>Attendance Mix (${esc(periodMonth)})</h3>
          <div class="chart-box"><canvas id="ed-att-chart"></canvas></div>
        </div>
      </div>

      <div class="grid-2">
        <div class="glass card-pad">
          <h3>Assigned Tasks (${tasksAll.length})</h3>
          <div class="tw">
            ${
              taskSlice.length
                ? `<table>
                    <thead><tr><th>Code</th><th>Title</th><th>Project</th><th>Due</th><th>Status</th></tr></thead>
                    <tbody>
                      ${taskSlice
                        .map(
                          (t) => `<tr>
                            <td><strong>${esc(t.task_code)}</strong></td>
                            <td>${esc(t.title)}</td>
                            <td>${esc(t.project_name)}</td>
                            <td>${esc(t.due_date || "-")}</td>
                            <td>${statusBadge(t.status)}</td>
                          </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table>`
                : emptyState("No tasks assigned.")
            }
          </div>
          <div id="ed-tk-pg"></div>
        </div>

        <div class="glass card-pad">
          <h3>Monthly Evaluation History</h3>
          <div class="tw">
            ${
              data.monthly_history.length
                ? `<table>
                    <thead><tr><th>Month</th><th>HR</th><th>PMO</th><th>Overall</th><th>Band</th><th>Status</th></tr></thead>
                    <tbody>
                      ${data.monthly_history
                        .map(
                          (m) => `<tr>
                            <td><strong>${esc(m.period_month)}</strong></td>
                            <td>${scoreBadge(m.hr_final_score)}</td>
                            <td>${scoreBadge(m.pmo_final_score)}</td>
                            <td>${scoreBadge(m.overall_score)}</td>
                            <td>${statusBadge(m.performance_band)}</td>
                            <td>${statusBadge(m.status)}</td>
                          </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table>`
                : emptyState("No monthly evaluations generated yet.")
            }
          </div>
        </div>
      </div>
    `;

    const pgEl = document.getElementById("ed-tk-pg");
    if (pgEl && tasksAll.length) {
      pgEl.append(
        pager(tasksAll.length, taskPage, taskPageSize, (p, sz) => {
          taskPage = p;
          taskPageSize = sz;
          render(data);
        })
      );
    }

    document.getElementById("ed-emp")?.addEventListener("change", (e) => {
      selectedEmpId = Number(e.target.value);
      taskPage = 1;
      loadEmployeeData();
    });
    document.getElementById("ed-month").onchange = (e) => {
      periodMonth = e.target.value || currentMonthIso();
      loadEmployeeData();
    };
    document.getElementById("ed-refresh").onclick = loadEmployeeData;

    document.getElementById("ed-submit-eod").onclick = () => {
      openModal(
        `Submit EOD – ${emp.full_name}`,
        `<form id="single-eod-form" class="form-stack">
          <div class="form-row">
            <div class="form-group">
              <label>EOD Date</label>
              <input name="eod_date" type="date" required value="${todayIso()}" />
            </div>
            <div class="form-group">
              <label>Hours Logged</label>
              <input name="hours_logged" type="number" step="0.5" min="0" max="24" placeholder="8.0" />
            </div>
          </div>
          <div class="form-group">
            <label>Completed Tasks *</label>
            <textarea name="completed_tasks" rows="3" required placeholder="List completed work today…"></textarea>
          </div>
          <div class="form-group">
            <label>Planned Next</label>
            <textarea name="planned_next" rows="2" placeholder="Next priorities…"></textarea>
          </div>
          <div class="form-group">
            <label>Blockers (if any)</label>
            <input name="blockers" type="text" placeholder="Leave blank if none" />
          </div>
          <button class="btn pri" type="submit">Submit EOD</button>
        </form>`
      );
      document.getElementById("single-eod-form").addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const fd = new FormData(ev.target);
        try {
          await apiFetch("/api/uploads/eod-single", {
            method: "POST",
            body: {
              employee_id: emp.id,
              eod_date: fd.get("eod_date"),
              hours_logged: fd.get("hours_logged") ? Number(fd.get("hours_logged")) : null,
              completed_tasks: fd.get("completed_tasks"),
              planned_next: fd.get("planned_next") || null,
              blockers: fd.get("blockers") || null,
            },
          });
          toast("EOD submitted cleanly.", "ok");
          closeModal();
          loadEmployeeData();
        } catch (err) {
          toast(err.message, "er");
        }
      });
    };

    renderChart("ed-trend-chart", {
      type: "line",
      data: {
        labels: data.daily_trend.map((d) => d.date.slice(5)),
        datasets: [
          { label: "HR Score", data: data.daily_trend.map((d) => d.hr_score), borderColor: pal.teal, tension: 0.3 },
          { label: "PMO Score", data: data.daily_trend.map((d) => d.pmo_score), borderColor: pal.orange, tension: 0.3 },
          { label: "Composite", data: data.daily_trend.map((d) => d.composite_score), borderColor: pal.amber, borderDash: [4, 4], tension: 0.3 },
        ],
      },
      options: { responsive: true, scales: { y: { min: 0, max: 100 } } },
    });

    renderChart("ed-att-chart", {
      type: "doughnut",
      data: {
        labels: attEntries.length ? attEntries.map(([k]) => k.replace(/_/g, " ")) : ["No HRMS Data"],
        datasets: [
          {
            data: attEntries.length ? attEntries.map(([, v]) => v) : [1],
            backgroundColor: attEntries.length ? [pal.teal, pal.orange, pal.amber, pal.danger, pal.muted] : [pal.border],
          },
        ],
      },
      options: { responsive: true },
    });

    tilt(container);
    countUp(container);
  }

  await init();
}
