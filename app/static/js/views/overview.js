import { apiFetch } from "../api.js";
import {
  countUp,
  emptyState,
  errorState,
  esc,
  getChartPalette,
  isHR,
  isPM,
  isSuperAdmin,
  pager,
  renderChart,
  scoreBadge,
  skeletonHtml,
  statusBadge,
  tilt,
  todayIso,
  toast,
} from "../core.js";

export async function renderOverview(container, { user, navigate }) {
  let targetDate = todayIso();
  let page = 1;
  let pageSize = 5;
  let search = "";

  async function load() {
    container.innerHTML = skeletonHtml(5);
    try {
      const data = await apiFetch(`/api/dashboards/overview?target_date=${encodeURIComponent(targetDate)}`);
      render(data);
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function render(data) {
    const k = data.kpis;
    const hrMo = data.hr_monthly_overview || {};
    const pmoMo = data.pmo_monthly_overview || {};
    const attentionAll = data.employees_requiring_attention || [];
    const filtered = search
      ? attentionAll.filter((x) => `${x.employee_name} ${x.employee_code} ${x.department} ${x.reasons.join(" ")}`.toLowerCase().includes(search.toLowerCase()))
      : attentionAll;
    const slice = filtered.slice((page - 1) * pageSize, page * pageSize);

    const kpis = [
      ["Employees (Total / Active)", `${k.total_employees} / ${k.total_active_employees}`, `Present today: ${k.present_today}`, null],
      ["EOD Submissions Today", k.eod_submitted_today, `Scrum entries: ${k.scrum_submitted_today}`, k.eod_submitted_today],
      ["Missing EOD", k.missing_eod_today, `Unmatched queue: ${k.unmatched_queue_count}`, k.missing_eod_today],
      ["Late Submissions", k.late_submissions_today, `Exceptions: ${k.exceptions_today}`, k.late_submissions_today],
      ["Open Blockers", k.open_blockers, "Scrum, EOD & blocked tasks", k.open_blockers],
      ["Delayed Tasks", k.delayed_tasks, "Past due & incomplete", k.delayed_tasks],
    ];

    const pal = getChartPalette();

    container.innerHTML = `
      <div class="glass fl mb">
        <label class="mu" for="ov-date">Snapshot Date</label>
        <input id="ov-date" type="date" value="${esc(targetDate)}" />
        <button type="button" class="btn btn-sm" id="ov-refresh">Refresh</button>
        <div class="row" style="margin-left:auto;">
          ${isSuperAdmin(user) || isHR(user) || isPM(user) ? `<button type="button" class="btn pri btn-sm" id="ov-go-daily">Daily Cockpit</button>` : ""}
          ${isSuperAdmin(user) || isPM(user) ? `<button type="button" class="btn btn-sm" id="ov-go-eod">Scrum &amp; EOD</button>` : ""}
          ${isSuperAdmin(user) || isHR(user) ? `<button type="button" class="btn btn-sm" id="ov-go-hrms">HRMS Upload</button>` : ""}
        </div>
      </div>

      <div class="grid">
        ${kpis
          .map(
            ([label, displayVal, sub, countVal]) => `<div class="glass tilt">
              <div class="mu">${esc(label)}</div>
              <div class="kv"${countVal !== null ? ` data-v="${Number(countVal)}"` : ""}>${esc(displayVal)}</div>
              <div class="mu" style="font-size:12px;">${esc(sub)}</div>
            </div>`
          )
          .join("")}
      </div>

      <div class="grid-2">
        <div class="glass tilt">
          <div class="card-hd">
            <h3>HR Monthly Overview (${esc(hrMo.period_month || data.period_month)})</h3>
            <button type="button" class="btn btn-sm" id="ov-hr-dash">HR Dashboard</button>
          </div>
          <div class="grid" style="margin-bottom:0;">
            <div><div class="mu">Monthly HR Avg</div><div class="kv" data-v="${Number(hrMo.avg_score || 0)}" data-dec="1">${Number(hrMo.avg_score || 0).toFixed(1)}</div><div class="mu" style="font-size:12px;">Daily avg: ${k.avg_hr_score.toFixed(1)}</div></div>
            <div><div class="mu">HR Approvals</div><div class="kv">${hrMo.approved_count || 0} / ${hrMo.evaluated_count || 0}</div><div class="mu" style="font-size:12px;">Pending daily: ${k.pending_hr_daily_approvals}</div></div>
          </div>
        </div>

        <div class="glass tilt">
          <div class="card-hd">
            <h3>PMO Monthly Overview (${esc(pmoMo.period_month || data.period_month)})</h3>
            <button type="button" class="btn btn-sm" id="ov-pmo-dash">PMO Dashboard</button>
          </div>
          <div class="grid" style="margin-bottom:0;">
            <div><div class="mu">Monthly PMO Avg</div><div class="kv" data-v="${Number(pmoMo.avg_score || 0)}" data-dec="1">${Number(pmoMo.avg_score || 0).toFixed(1)}</div><div class="mu" style="font-size:12px;">Daily avg: ${k.avg_pmo_score.toFixed(1)}</div></div>
            <div><div class="mu">PMO Approvals</div><div class="kv">${pmoMo.approved_count || 0} / ${pmoMo.evaluated_count || 0}</div><div class="mu" style="font-size:12px;">Pending daily: ${k.pending_pmo_daily_approvals}</div></div>
          </div>
        </div>
      </div>

      <div class="glass mb">
        <div class="fl" style="justify-content:space-between;">
          <div class="row">
            <h3 style="margin:0;">Employees Requiring Attention (${filtered.length})</h3>
            <input id="ov-att-search" type="search" value="${esc(search)}" placeholder="Search employee, dept, reason…" aria-label="Filter attention list" />
            <button type="button" class="btn btn-sm" id="ov-att-reset">Reset</button>
          </div>
          <button type="button" class="btn pri btn-sm" id="ov-open-daily-exc">Review Exceptions</button>
        </div>
        <div class="tw">
          ${
            slice.length
              ? `<table>
                  <thead>
                    <tr>
                      <th>Employee</th>
                      <th>Dept / Team</th>
                      <th>HR</th>
                      <th>PMO</th>
                      <th>Composite</th>
                      <th>Attention Reasons</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${slice
                      .map(
                        (item) => `<tr>
                          <td><strong>${esc(item.employee_name)}</strong><br><small class="mu">${esc(item.employee_code)}</small></td>
                          <td>${esc(item.department)}${item.team_name ? ` / ${esc(item.team_name)}` : ""}</td>
                          <td>${item.hr_score !== null ? scoreBadge(item.hr_score) : "-"}</td>
                          <td>${item.pmo_score !== null ? scoreBadge(item.pmo_score) : "-"}</td>
                          <td>${item.composite_score !== null ? `<strong>${item.composite_score.toFixed(1)}</strong>` : "-"}</td>
                          <td>${item.reasons.map((r) => `<span class="tag wr">${esc(r.replace(/_/g, " "))}</span>`).join(" ")}</td>
                          <td><button type="button" class="btn btn-sm ov-emp-profile" data-id="${item.employee_id}">Profile</button></td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>`
              : emptyState(`No employees currently flagged for attention on ${data.target_date}.`)
          }
        </div>
        <div id="ov-att-pg"></div>
      </div>

      <div class="grid-2">
        <div class="glass tilt">
          <h3>14-Day HR vs PMO Performance Trend</h3>
          <div class="chart-box"><canvas id="ov-trend-chart"></canvas></div>
        </div>
        <div class="glass tilt">
          <h3>Department HR vs PMO Comparison (${esc(data.target_date)})</h3>
          <div class="chart-box"><canvas id="ov-dept-chart"></canvas></div>
        </div>
      </div>

      <div class="grid-2">
        <div class="glass card-pad">
          <h3>Recent Ingestion Batches</h3>
          <div class="tw">
            ${
              data.recent_batches.length
                ? `<table>
                    <thead><tr><th>Type</th><th>Date</th><th>File</th><th>Matched</th><th>Status</th></tr></thead>
                    <tbody>
                      ${data.recent_batches
                        .map(
                          (b) => `<tr>
                            <td>${esc(b.batch_type)}</td>
                            <td>${esc(b.report_date)}</td>
                            <td>${esc(b.original_filename || "-")}</td>
                            <td>${b.matched_records}/${b.matched_records + b.unmatched_records}</td>
                            <td>${statusBadge(b.status)}</td>
                          </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table>`
                : emptyState("No Scrum, HRMS, or EOD batches uploaded yet.")
            }
          </div>
        </div>

        <div class="glass card-pad">
          <h3>Recent Audit Activity</h3>
          <div class="tw">
            ${
              data.recent_activity.length
                ? `<table>
                    <thead><tr><th>Actor</th><th>Role</th><th>Action</th><th>Entity</th></tr></thead>
                    <tbody>
                      ${data.recent_activity
                        .map(
                          (a) => `<tr>
                            <td>${esc(a.user_email)}</td>
                            <td><span class="tag ne">${esc(a.user_role)}</span></td>
                            <td>${esc(a.action)}</td>
                            <td>${esc(a.entity_type)}</td>
                          </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table>`
                : emptyState("No audit activity recorded yet.")
            }
          </div>
        </div>
      </div>
    `;

    const pgWrap = document.getElementById("ov-att-pg");
    if (pgWrap && filtered.length) {
      pgWrap.append(
        pager(filtered.length, page, pageSize, (p, sz) => {
          page = p;
          pageSize = sz;
          render(data);
        })
      );
    }

    document.getElementById("ov-date").onchange = (e) => {
      targetDate = e.target.value || todayIso();
      page = 1;
      load();
    };
    document.getElementById("ov-refresh").onclick = load;
    document.getElementById("ov-att-search").oninput = (e) => {
      search = e.target.value;
      page = 1;
      render(data);
    };
    document.getElementById("ov-att-reset").onclick = () => {
      search = "";
      page = 1;
      render(data);
    };
    document.getElementById("ov-go-daily")?.addEventListener("click", () => navigate("daily_monitor"));
    document.getElementById("ov-go-eod")?.addEventListener("click", () => navigate("scrum_upload"));
    document.getElementById("ov-go-hrms")?.addEventListener("click", () => navigate("hrms_upload"));
    document.getElementById("ov-hr-dash")?.addEventListener("click", () => navigate("hr_dashboard"));
    document.getElementById("ov-pmo-dash")?.addEventListener("click", () => navigate("pmo_dashboard"));
    document.getElementById("ov-open-daily-exc")?.addEventListener("click", () => navigate("daily_monitor"));

    container.querySelectorAll(".ov-emp-profile").forEach((btn) => {
      btn.onclick = () => navigate("employee_dashboard", { employeeId: Number(btn.dataset.id) });
    });

    renderChart("ov-trend-chart", {
      type: "line",
      data: {
        labels: data.trend_14d.map((x) => x.date.slice(5)),
        datasets: [
          { label: "HR Score", data: data.trend_14d.map((x) => x.hr_avg), borderColor: pal.teal, tension: 0.3, spanGaps: true },
          { label: "PMO Score", data: data.trend_14d.map((x) => x.pmo_avg), borderColor: pal.orange, tension: 0.3, spanGaps: true },
          { label: "Composite", data: data.trend_14d.map((x) => x.composite_avg), borderColor: pal.amber, borderDash: [5, 4], tension: 0.3, spanGaps: true },
        ],
      },
      options: { responsive: true, scales: { y: { min: 0, max: 100 } } },
    });

    renderChart("ov-dept-chart", {
      type: "bar",
      data: {
        labels: data.department_scores.map((d) => d.department),
        datasets: [
          { label: "HR Avg", data: data.department_scores.map((d) => d.hr_avg), backgroundColor: pal.teal, borderRadius: 6 },
          { label: "PMO Avg", data: data.department_scores.map((d) => d.pmo_avg), backgroundColor: pal.orange, borderRadius: 6 },
        ],
      },
      options: { responsive: true, scales: { y: { min: 0, max: 100 } } },
    });

    tilt(container);
    countUp(container);
  }

  await load();
}
