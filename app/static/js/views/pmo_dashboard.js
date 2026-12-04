import { apiFetch } from "../api.js";
import {
  countUp,
  emptyState,
  errorState,
  esc,
  getChartPalette,
  renderChart,
  skeletonHtml,
  statusBadge,
  tilt,
  todayIso,
  toast,
} from "../core.js";

export async function renderPmoDashboard(container, { navigate }) {
  let targetDate = todayIso();

  async function load() {
    container.innerHTML = skeletonHtml(4);
    try {
      const data = await apiFetch(`/api/dashboards/pmo?target_date=${encodeURIComponent(targetDate)}`);
      render(data);
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function render(data) {
    const k = data.kpis;
    const statusEntries = Object.entries(data.task_status_distribution || {});
    const pal = getChartPalette();

    container.innerHTML = `
      <div class="glass fl mb">
        <label class="mu" for="pmod-date">Date</label>
        <input id="pmod-date" type="date" value="${esc(targetDate)}" />
        <button type="button" class="btn btn-sm" id="pmod-refresh">Refresh</button>
        <div class="row" style="margin-left:auto;">
          <button type="button" class="btn pri btn-sm" id="pmod-upload">Upload Scrum / Bulk EOD</button>
          <button type="button" class="btn btn-sm" id="pmod-tasks">Manage Tasks</button>
          <button type="button" class="btn btn-sm" id="pmod-evals">PMO Evaluations</button>
        </div>
      </div>

      <div class="grid">
        <div class="glass tilt">
          <div class="mu">Scrum / EOD Today</div>
          <div class="kv">${k.scrum_entries_today} / ${k.eod_submissions_today}</div>
          <div class="mu" style="font-size:12px;">Active headcount: ${k.active_headcount}</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Open Blockers</div>
          <div class="kv" data-v="${k.open_blockers}">${k.open_blockers}</div>
          <div class="mu" style="font-size:12px;">Overdue tasks: ${k.overdue_tasks}</div>
        </div>
        <div class="glass tilt">
          <div class="mu">On-Time Delivery</div>
          <div class="kv" data-v="${k.on_time_delivery_pct}" data-suffix="%">${k.on_time_delivery_pct}%</div>
          <div class="mu" style="font-size:12px;">Total tracked tasks: ${k.total_tasks}</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Pending PMO Approvals</div>
          <div class="kv" data-v="${k.pending_pmo_daily_reviews}">${k.pending_pmo_daily_reviews}</div>
          <div class="mu" style="font-size:12px;">Monthly: ${k.pending_monthly_pmo_approvals} · Evals: ${k.pending_pmo_evaluations}</div>
        </div>
      </div>

      <div class="grid-2">
        <div class="glass tilt">
          <h3>14-Day Scrum, EOD &amp; PMO Score Trend</h3>
          <div class="chart-box"><canvas id="pmod-trend-chart"></canvas></div>
        </div>
        <div class="glass tilt">
          <h3>Task Portfolio Status Distribution</h3>
          <div class="chart-box"><canvas id="pmod-task-chart"></canvas></div>
        </div>
      </div>

      <div class="grid-2">
        <div class="glass card-pad">
          <h3>Active Blockers (${esc(data.target_date)})</h3>
          <div class="tw">
            ${
              data.active_blockers.length
                ? `<table>
                    <thead><tr><th>Source</th><th>Employee</th><th>Blocker Details</th></tr></thead>
                    <tbody>
                      ${data.active_blockers
                        .map(
                          (b) => `<tr>
                            <td>${statusBadge(b.source)}</td>
                            <td><strong>${esc(b.employee_name)}</strong></td>
                            <td>${esc(b.blocker_text)}</td>
                          </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table>`
                : emptyState(`No active Scrum or EOD blockers reported on ${targetDate}.`)
            }
          </div>
        </div>

        <div class="glass card-pad">
          <h3>Overdue Tasks</h3>
          <div class="tw">
            ${
              data.overdue_task_list.length
                ? `<table>
                    <thead><tr><th>Code</th><th>Task</th><th>Assignee</th><th>Due Date</th><th>Status</th></tr></thead>
                    <tbody>
                      ${data.overdue_task_list
                        .map(
                          (t) => `<tr>
                            <td><strong>${esc(t.task_code)}</strong></td>
                            <td>${esc(t.title)}</td>
                            <td>${esc(t.employee_name)}</td>
                            <td><span class="tag er">${esc(t.due_date || "-")}</span></td>
                            <td>${statusBadge(t.status)}</td>
                          </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table>`
                : emptyState("Zero overdue tasks.")
            }
          </div>
        </div>
      </div>
    `;

    document.getElementById("pmod-date").onchange = (e) => {
      targetDate = e.target.value || todayIso();
      load();
    };
    document.getElementById("pmod-refresh").onclick = load;
    document.getElementById("pmod-upload").onclick = () => navigate("scrum_upload");
    document.getElementById("pmod-tasks").onclick = () => navigate("tasks");
    document.getElementById("pmod-evals").onclick = () => navigate("pmo_evaluations");

    renderChart("pmod-trend-chart", {
      type: "line",
      data: {
        labels: data.delivery_trend.map((x) => x.date.slice(5)),
        datasets: [
          { label: "PMO Avg Score", data: data.delivery_trend.map((x) => x.pmo_avg), borderColor: pal.orange, tension: 0.3 },
          { label: "Scrum Count", data: data.delivery_trend.map((x) => x.scrum_count), borderColor: pal.amber, tension: 0.3 },
          { label: "EOD Count", data: data.delivery_trend.map((x) => x.eod_count), borderColor: pal.teal, tension: 0.3 },
        ],
      },
      options: { responsive: true },
    });

    renderChart("pmod-task-chart", {
      type: "doughnut",
      data: {
        labels: statusEntries.length ? statusEntries.map(([s]) => s.replace(/_/g, " ")) : ["No Tasks"],
        datasets: [
          {
            data: statusEntries.length ? statusEntries.map(([, c]) => c) : [1],
            backgroundColor: statusEntries.length
              ? [pal.muted, pal.amber, pal.orange, pal.danger, pal.teal, pal.border]
              : [pal.border],
          },
        ],
      },
      options: { responsive: true },
    });

    tilt(container);
    countUp(container);
  }

  await load();
}
