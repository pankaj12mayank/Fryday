import { apiFetch } from "../api.js";
import {
  countUp,
  emptyState,
  errorState,
  esc,
  getChartPalette,
  pager,
  renderChart,
  scoreBadge,
  skeletonHtml,
  statusBadge,
  tilt,
  todayIso,
  toast,
} from "../core.js";

export async function renderHrDashboard(container, { navigate }) {
  let targetDate = todayIso();
  let page = 1;
  let pageSize = 5;

  async function load() {
    container.innerHTML = skeletonHtml(4);
    try {
      const data = await apiFetch(`/api/dashboards/hr?target_date=${encodeURIComponent(targetDate)}`);
      render(data);
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function render(data) {
    const k = data.kpis;
    const pal = getChartPalette();
    const qAll = data.action_queue || [];
    const slice = qAll.slice((page - 1) * pageSize, page * pageSize);

    container.innerHTML = `
      <div class="glass fl mb">
        <label class="mu" for="hrd-date">Date</label>
        <input id="hrd-date" type="date" value="${esc(targetDate)}" />
        <button type="button" class="btn btn-sm" id="hrd-refresh">Refresh</button>
        <div class="row" style="margin-left:auto;">
          <button type="button" class="btn pri btn-sm" id="hrd-upload">Upload HRMS Excel</button>
          <button type="button" class="btn btn-sm" id="hrd-evals">HR Evaluations</button>
          <button type="button" class="btn btn-sm" id="hrd-daily">Daily HR Approvals</button>
        </div>
      </div>

      <div class="grid">
        <div class="glass tilt">
          <div class="mu">Attendance Rate</div>
          <div class="kv" data-v="${k.attendance_rate_pct}" data-suffix="%">${k.attendance_rate_pct}%</div>
          <div class="mu" style="font-size:12px;">${k.present_today} present of ${k.active_headcount} active</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Late Check-Ins</div>
          <div class="kv" data-v="${k.late_today}">${k.late_today}</div>
          <div class="mu" style="font-size:12px;">Half-day: ${k.half_day_today}</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Absent / On Leave</div>
          <div class="kv">${k.absent_today} / ${k.on_leave_today}</div>
          <div class="mu" style="font-size:12px;">Absent vs Approved Leave</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Pending HR Approvals</div>
          <div class="kv" data-v="${k.pending_hr_daily_reviews}">${k.pending_hr_daily_reviews}</div>
          <div class="mu" style="font-size:12px;">Monthly: ${k.pending_monthly_hr_approvals} · Evals: ${k.pending_hr_evaluations}</div>
        </div>
      </div>

      <div class="grid-2">
        <div class="glass tilt">
          <h3>14-Day Attendance Breakdown</h3>
          <div class="chart-box"><canvas id="hrd-att-chart"></canvas></div>
        </div>
        <div class="glass tilt">
          <h3>Department HR Score Comparison</h3>
          <div class="chart-box"><canvas id="hrd-dept-chart"></canvas></div>
        </div>
      </div>

      <div class="glass card-pad">
        <h3>HR Action &amp; Exception Queue (${qAll.length})</h3>
        <div class="tw">
          ${
            slice.length
              ? `<table>
                  <thead><tr><th>Employee</th><th>Dept</th><th>Attendance</th><th>HR Score</th><th>HR Approval</th><th>Flags</th></tr></thead>
                  <tbody>
                    ${slice
                      .map(
                        (q) => `<tr>
                          <td><strong>${esc(q.employee_name)}</strong> <small class="mu">(${esc(q.employee_code)})</small></td>
                          <td>${esc(q.department)}</td>
                          <td>${statusBadge(q.attendance_status)}</td>
                          <td>${scoreBadge(q.hr_daily_score)}</td>
                          <td>${statusBadge(q.hr_approval_status)}</td>
                          <td>${(q.discrepancies || []).map((d) => `<span class="tag wr">${esc(d)}</span>`).join(" ") || "-"}</td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>`
              : emptyState(`No HR daily exceptions or pending items for ${targetDate}.`)
          }
        </div>
        <div id="hrd-pg"></div>
      </div>
    `;

    const pgEl = document.getElementById("hrd-pg");
    if (pgEl && qAll.length) {
      pgEl.append(
        pager(qAll.length, page, pageSize, (p, sz) => {
          page = p;
          pageSize = sz;
          render(data);
        })
      );
    }

    document.getElementById("hrd-date").onchange = (e) => {
      targetDate = e.target.value || todayIso();
      page = 1;
      load();
    };
    document.getElementById("hrd-refresh").onclick = load;
    document.getElementById("hrd-upload").onclick = () => navigate("hrms_upload");
    document.getElementById("hrd-evals").onclick = () => navigate("hr_evaluations");
    document.getElementById("hrd-daily").onclick = () => navigate("daily_monitor");

    renderChart("hrd-att-chart", {
      type: "bar",
      data: {
        labels: data.attendance_trend.map((x) => x.date.slice(5)),
        datasets: [
          { label: "Present", data: data.attendance_trend.map((x) => x.present), backgroundColor: pal.teal, borderRadius: 4 },
          { label: "Late", data: data.attendance_trend.map((x) => x.late), backgroundColor: pal.amber, borderRadius: 4 },
          { label: "On Leave", data: data.attendance_trend.map((x) => x.on_leave), backgroundColor: pal.orange, borderRadius: 4 },
          { label: "Absent", data: data.attendance_trend.map((x) => x.absent), backgroundColor: pal.danger, borderRadius: 4 },
        ],
      },
      options: { responsive: true, scales: { y: { beginAtZero: true } } },
    });

    renderChart("hrd-dept-chart", {
      type: "bar",
      data: {
        labels: data.department_hr_scores.map((d) => d.department),
        datasets: [{ label: "HR Score", data: data.department_hr_scores.map((d) => d.avg_score), backgroundColor: pal.teal, borderRadius: 6 }],
      },
      options: { responsive: true, scales: { y: { min: 0, max: 100 } } },
    });

    tilt(container);
    countUp(container);
  }

  await load();
}
