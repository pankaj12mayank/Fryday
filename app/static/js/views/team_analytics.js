import { apiFetch } from "../api.js";
import {
  countUp,
  currentMonthIso,
  emptyState,
  errorState,
  esc,
  getChartPalette,
  pager,
  renderChart,
  scoreBadge,
  skeletonHtml,
  tilt,
  toast,
} from "../core.js";

export async function renderTeamAnalyticsView(container) {
  let periodMonth = currentMonthIso();
  let department = "";
  let search = "";
  let departments = [];
  let analytics = null;
  let page = 1;
  let pageSize = 10;

  async function load() {
    container.innerHTML = skeletonHtml(4);
    try {
      const p = new URLSearchParams({ period_month: periodMonth });
      if (department) p.set("department", department);
      [analytics, departments] = await Promise.all([
        apiFetch(`/api/dashboards/team-analytics?${p.toString()}`),
        apiFetch("/api/employees/departments"),
      ]);
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function render() {
    const teamsAll = analytics?.teams || [];
    const teams = search
      ? teamsAll.filter((t) => t.team_label.toLowerCase().includes(search.toLowerCase()))
      : teamsAll;
    const slice = teams.slice((page - 1) * pageSize, page * pageSize);
    const sum = analytics?.summary || {};
    const pal = getChartPalette();

    container.innerHTML = `
      <div class="glass fl mb">
        <label class="mu" for="ta-month">Month</label>
        <input id="ta-month" type="month" value="${esc(periodMonth)}" />
        <select id="ta-dept" aria-label="Filter department">
          <option value="">All Departments</option>
          ${departments.map((d) => `<option value="${esc(d)}" ${d === department ? "selected" : ""}>${esc(d)}</option>`).join("")}
        </select>
        <input id="ta-search" type="search" value="${esc(search)}" placeholder="Search team…" />
        <button type="button" class="btn pri btn-sm" id="ta-apply">Apply</button>
        <button type="button" class="btn btn-sm" id="ta-reset">Reset</button>
      </div>

      <div class="grid">
        <div class="glass tilt">
          <div class="mu">Active Teams</div>
          <div class="kv" data-v="${sum.total_teams || 0}">${sum.total_teams || 0}</div>
          <div class="mu" style="font-size:12px;">Headcount: ${sum.total_headcount || 0}</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Cross-Team HR Avg</div>
          <div class="kv" data-v="${Number(sum.avg_hr || 0)}" data-dec="1">${Number(sum.avg_hr || 0).toFixed(1)}</div>
          <div class="mu" style="font-size:12px;">Attendance &amp; policy discipline</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Cross-Team PMO Avg</div>
          <div class="kv" data-v="${Number(sum.avg_pmo || 0)}" data-dec="1">${Number(sum.avg_pmo || 0).toFixed(1)}</div>
          <div class="mu" style="font-size:12px;">Scrum, EOD &amp; delivery</div>
        </div>
      </div>

      <div class="grid-2">
        <div class="glass tilt">
          <h3>Team HR vs PMO Score Comparison</h3>
          <div class="chart-box"><canvas id="ta-score-chart"></canvas></div>
        </div>
        <div class="glass tilt">
          <h3>Team Scrum &amp; EOD Compliance (%)</h3>
          <div class="chart-box"><canvas id="ta-comp-chart"></canvas></div>
        </div>
      </div>

      <div class="glass card-pad">
        <h3>Team Performance Breakdown (${teams.length})</h3>
        <div class="tw">
          ${
            slice.length
              ? `<table>
                  <thead>
                    <tr>
                      <th>Department / Team</th>
                      <th>Headcount</th>
                      <th>HR Avg</th>
                      <th>PMO Avg</th>
                      <th>Composite</th>
                      <th>Scrum %</th>
                      <th>EOD %</th>
                      <th>Delayed Tasks</th>
                      <th>Blocked Tasks</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${slice
                      .map(
                        (t) => `<tr>
                          <td><strong>${esc(t.team_label)}</strong></td>
                          <td>${t.headcount}</td>
                          <td>${scoreBadge(t.hr_avg)}</td>
                          <td>${scoreBadge(t.pmo_avg)}</td>
                          <td><strong>${t.composite_avg.toFixed(1)}</strong></td>
                          <td>${t.scrum_compliance_pct}%</td>
                          <td>${t.eod_compliance_pct}%</td>
                          <td>${t.delayed_tasks ? `<span class="tag wr">${t.delayed_tasks}</span>` : "0"}</td>
                          <td>${t.blocked_tasks ? `<span class="tag er">${t.blocked_tasks}</span>` : "0"}</td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>`
              : emptyState("No teams match the current filter.")
          }
        </div>
        <div id="ta-pg"></div>
      </div>
    `;

    const pgWrap = document.getElementById("ta-pg");
    if (pgWrap && teams.length) {
      pgWrap.append(
        pager(teams.length, page, pageSize, (p, sz) => {
          page = p;
          pageSize = sz;
          render();
        })
      );
    }

    document.getElementById("ta-apply").onclick = () => {
      const nextMonth = document.getElementById("ta-month").value || currentMonthIso();
      const nextDept = document.getElementById("ta-dept").value;
      search = document.getElementById("ta-search").value;
      page = 1;
      if (nextMonth !== periodMonth || nextDept !== department) {
        periodMonth = nextMonth;
        department = nextDept;
        load();
      } else {
        render();
      }
    };
    document.getElementById("ta-reset").onclick = () => {
      periodMonth = currentMonthIso();
      department = "";
      search = "";
      page = 1;
      load();
    };

    renderChart("ta-score-chart", {
      type: "bar",
      data: {
        labels: teams.map((t) => t.team_label),
        datasets: [
          { label: "HR Avg", data: teams.map((t) => t.hr_avg), backgroundColor: pal.teal, borderRadius: 6 },
          { label: "PMO Avg", data: teams.map((t) => t.pmo_avg), backgroundColor: pal.orange, borderRadius: 6 },
        ],
      },
      options: { responsive: true, scales: { y: { min: 0, max: 100 } } },
    });

    renderChart("ta-comp-chart", {
      type: "bar",
      data: {
        labels: teams.map((t) => t.team_label),
        datasets: [
          { label: "Scrum %", data: teams.map((t) => t.scrum_compliance_pct), backgroundColor: pal.amber, borderRadius: 6 },
          { label: "EOD %", data: teams.map((t) => t.eod_compliance_pct), backgroundColor: pal.orange, borderRadius: 6 },
        ],
      },
      options: { responsive: true, scales: { y: { min: 0, max: 100 } } },
    });

    tilt(container);
    countUp(container);
  }

  await load();
}
