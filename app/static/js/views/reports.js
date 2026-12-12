import { apiDownload, apiFetch } from "../api.js";
import {
  countUp,
  currentMonthIso,
  emptyState,
  esc,
  isHR,
  isPM,
  isSuperAdmin,
  pager,
  scoreBadge,
  skeletonHtml,
  statusBadge,
  tilt,
  todayIso,
  toast,
  withLoader,
} from "../core.js";

export async function renderReportsView(container, { user }) {
  let reportType = "monthly";
  let targetDate = todayIso();
  let periodMonth = currentMonthIso();
  let department = "";
  let employeeId = "";
  let departments = [];
  let employees = [];
  let preview = null;
  let dossier = null;
  let isLoading = false;
  let page = 1;
  let pageSize = 10;

  const allowSA = isSuperAdmin(user);
  const allowPM = allowSA || isPM(user);
  const allowHR = allowSA || isHR(user);
  const allowAny = allowSA || allowPM || allowHR;
  const allowEMP = user.role === "employee";

  function getAllowedReportOptions() {
    const all = [
      { value: "monthly", label: "Complete Monthly Team Report", allow: allowAny },
      { value: "hr_monthly", label: "HR Monthly Report", allow: allowHR },
      { value: "pmo_monthly", label: "PMO Monthly Report", allow: allowPM },
      { value: "management_summary", label: "Executive Summary PDF", allow: allowSA },
      { value: "employee_dossier", label: "Individual Employee Monthly Report", allow: allowAny || allowEMP },
      { value: "daily", label: "Daily Performance & Discrepancies", allow: allowAny },
      { value: "attendance", label: "HRMS Attendance Log", allow: allowHR },
      { value: "tasks", label: "Task & Delivery Report", allow: allowPM },
    ];
    return all.filter((o) => o.allow);
  }

  async function init() {
    const allowed = getAllowedReportOptions();
    if (!allowed.length) {
      // No permitted report type: render the page instead of firing a 403.
      render();
      return;
    }
    if (!allowed.some((o) => o.value === reportType)) {
      reportType = allowed[0].value;
    }
    const [deptRes, empRes] = await Promise.allSettled([
      apiFetch("/api/employees/departments"),
      apiFetch("/api/employees"),
    ]);
    departments = deptRes.status === "fulfilled" ? deptRes.value : [];
    employees = empRes.status === "fulfilled" ? empRes.value : [];
    // Self-service users only have their own profile; never show a picker.
    if (allowEMP && employees.length) employeeId = String(employees[0].id);
    await loadPreview();
  }

  function buildQuery(extra = {}) {
    const p = new URLSearchParams({ report_type: reportType, ...extra });
    if (reportType === "daily") p.set("target_date", targetDate);
    if (["monthly", "hr_monthly", "pmo_monthly", "management_summary", "attendance"].includes(reportType)) {
      p.set("period_month", periodMonth);
    }
    if (department) p.set("department", department);
    if (employeeId && reportType !== "employee_dossier") {
      p.set("employee_id", employeeId);
    }
    return p.toString();
  }

  async function loadPreview() {
    isLoading = true;
    page = 1;
    render();
    try {
      if (reportType === "employee_dossier") {
        preview = null;
        if (!employeeId && employees.length) {
          employeeId = String(employees[0].id);
        }
        if (employeeId) {
          dossier = await apiFetch(
            `/api/reports/dossier?employee_id=${encodeURIComponent(employeeId)}&period_month=${encodeURIComponent(periodMonth)}`
          );
        } else {
          dossier = null;
        }
      } else {
        dossier = null;
        preview = await apiFetch(`/api/reports/preview?${buildQuery()}`);
      }
    } catch (err) {
      toast(err.message, "er");
    } finally {
      isLoading = false;
      render();
    }
  }

  function renderDossierPreview() {
    if (!dossier) {
      return emptyState("Select an employee and reporting month to preview their Individual Monthly Performance Report.");
    }
    const emp = dossier.employee_details;
    const md = dossier.measured_data;
    const ro = dossier.reviewer_observations;
    const att = md.attendance_summary;
    const fin = ro.final_approved_performance_rating;

    return `
      <div class="ev-box mb">
        <div class="row" style="justify-content:space-between;gap:10px;">
          <div>
            <strong>${esc(emp.full_name)}</strong> <span class="mu">(${esc(emp.employee_code)})</span>
            <div class="mu" style="font-size:12.5px">${esc(emp.department)} · ${esc(emp.designation)}</div>
          </div>
          <span class="tag">${esc(dossier.reporting_month)}</span>
        </div>
      </div>

      <div class="grid-2">
        <div class="ev-box">
          <h4 style="margin:0 0 6px;">Measured Data</h4>
          <div class="rp-kv"><span>Attendance</span><b>${att.present_days}d present · ${att.late_days}d late (${att.total_late_minutes}m) · ${att.absent_days}d absent</b></div>
          <div class="rp-kv"><span>Leaves</span><b>${md.leave_summary.leave_days} day(s) · ${md.leave_summary.records.length} record(s)</b></div>
          <div class="rp-kv"><span>Scrum</span><b>${md.scrum_submission_record.total_entries} entries · ${md.scrum_submission_record.compliance_pct}%</b></div>
          <div class="rp-kv"><span>EOD</span><b>${md.eod_submission_record.total_submissions} submissions · ${md.eod_submission_record.compliance_pct}% · ${md.eod_submission_record.total_hours_logged}h</b></div>
          <div class="rp-kv"><span>Tasks</span><b>${md.task_completion_summary.completed_count}/${md.task_completion_summary.assigned_count} done · ${md.task_completion_summary.on_time_pct}% on time</b></div>
          <div class="rp-kv"><span>Quality</span><b>${md.quality_and_rework_observations.rework_count} rework · blockers ${md.blocker_management.resolved_blockers}/${md.blocker_management.total_blockers}</b></div>
        </div>

        <div class="ev-box pm-b">
          <h4 style="margin:0 0 6px;">Reviewer Observations</h4>
          <div class="rp-kv"><span>HR score</span><b>${scoreBadge(ro.hr_performance.final_score)} ${statusBadge(ro.hr_performance.approval_status)}</b></div>
          <div class="mu" style="font-size:12px;margin-bottom:4px;">${esc(ro.hr_performance.remarks || "No HR remarks.")}</div>
          <div class="rp-kv"><span>PMO score</span><b>${scoreBadge(ro.pmo_performance.final_score)} ${statusBadge(ro.pmo_performance.approval_status)}</b></div>
          <div class="mu" style="font-size:12px;margin-bottom:4px;">${esc(ro.pmo_performance.remarks || "No PMO remarks.")}</div>
          <div class="rp-kv"><span>Final rating</span><b>${fin.overall_score} · ${statusBadge(fin.performance_band)} ${statusBadge(fin.approval_status)}</b></div>
          <div class="rp-kv"><span>Strengths</span><b style="font-weight:500;text-align:right;">${esc(ro.strengths.join("; ") || "-")}</b></div>
          <div class="rp-kv"><span>Improve</span><b style="font-weight:500;text-align:right;">${esc(ro.improvement_areas.join("; ") || "-")}</b></div>
        </div>
      </div>
    `;
  }

  function render() {
    const isDossier = reportType === "employee_dossier";
    const isMgmtPdf = reportType === "management_summary";
    const isEmployee = user.role === "employee";
    const allowedOptions = getAllowedReportOptions();

    const allRows = preview?.rows || [];
    const totalPages = Math.max(1, Math.ceil(allRows.length / pageSize));
    if (page > totalPages) page = totalPages;
    const slice = allRows.slice((page - 1) * pageSize, page * pageSize);

    container.innerHTML = `
      <div class="glass card-pad mb">
        <div class="card-hd">
          <div>
            <h3 style="margin:0">${isEmployee ? "My Reports &amp; Exports" : "Performance Reports &amp; Multi-Format Export"}</h3>
            <div class="mu" style="font-size:12px">Preview on screen, then download the same data as PDF, Excel or CSV.</div>
          </div>
          <span class="tag ne">Fryday branded exports</span>
        </div>

        <div class="rp-filters">
          <div class="form-group">
            <label>Report</label>
            ${
              allowedOptions.length > 1
                ? `<select id="rp-type">
                    ${allowedOptions
                      .map((o) => `<option value="${esc(o.value)}" ${reportType === o.value ? "selected" : ""}>${esc(o.label)}</option>`)
                      .join("")}
                  </select>`
                : `<div class="rp-static" id="rp-type-static">${esc(allowedOptions[0]?.label || "No report available")}</div>`
            }
          </div>
          ${
            reportType === "daily"
              ? `<div class="form-group"><label>Date</label><input id="rp-date" type="date" value="${esc(targetDate)}" /></div>`
              : reportType !== "tasks"
              ? `<div class="form-group"><label>Month</label><input id="rp-month" type="month" value="${esc(periodMonth)}" /></div>`
              : ""
          }
          ${
            !isEmployee && !isDossier && departments.length
              ? `<div class="form-group">
                  <label>Department</label>
                  <select id="rp-dept">
                    <option value="">All Departments</option>
                    ${departments.map((d) => `<option value="${esc(d)}" ${d === department ? "selected" : ""}>${esc(d)}</option>`).join("")}
                  </select>
                </div>`
              : ""
          }
          ${
            !isEmployee && !isDossier
              ? `<div class="form-group">
                  <label>Employee</label>
                  <select id="rp-emp">
                    <option value="">All Employees</option>
                    ${employees.map((e) => `<option value="${e.id}" ${String(e.id) === String(employeeId) ? "selected" : ""}>${esc(e.employee_code)} - ${esc(e.full_name)}</option>`).join("")}
                  </select>
                </div>`
              : ""
          }
        </div>

        <div class="rp-actions">
          <button type="button" class="btn pri" id="rp-preview-btn" ${isLoading ? "disabled" : ""}>Preview</button>
          <span class="mu" style="font-size:12px">Download:</span>
          ${!isMgmtPdf ? `<button type="button" class="btn btn-sm" id="rp-xlsx-btn" ${isLoading ? "disabled" : ""}>Excel</button>` : ""}
          ${!isDossier && !isMgmtPdf ? `<button type="button" class="btn btn-sm" id="rp-csv-btn" ${isLoading ? "disabled" : ""}>CSV</button>` : ""}
          <button type="button" class="btn btn-sm" id="rp-pdf-btn" ${isLoading ? "disabled" : ""}>PDF</button>
        </div>
      </div>

      <div class="glass card-pad">
        <div class="card-hd">
          <h3>${esc(isDossier ? "Individual Employee Monthly Report (Measured vs Reviewer Observations)" : preview?.title || "Report Preview")}</h3>
          ${!isDossier ? `<span class="tag">${preview?.total_rows ?? 0} rows</span>` : ""}
        </div>
        <div class="tw">
          ${
            isLoading
              ? skeletonHtml(4)
              : isDossier
              ? renderDossierPreview()
              : preview && slice.length
              ? `<table>
                  <thead><tr>${preview.headers.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead>
                  <tbody>
                    ${slice.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}
                  </tbody>
                </table>`
              : emptyState("No rows match the selected filters.")
          }
        </div>
        <div id="rp-pager"></div>
      </div>
    `;

    if (!isLoading && !isDossier && allRows.length) {
      document.getElementById("rp-pager")?.append(
        pager(allRows.length, page, pageSize, (nextP, nextSz) => {
          page = nextP;
          pageSize = nextSz;
          render();
        })
      );
    }

    document.getElementById("rp-type")?.addEventListener("change", (e) => {
      reportType = e.target.value;
      if (reportType === "employee_dossier" && !employeeId && employees.length) {
        employeeId = String(employees[0].id);
      }
      loadPreview();
    });
    function syncFilters() {
      const dateEl = document.getElementById("rp-date");
      const monthEl = document.getElementById("rp-month");
      const deptEl = document.getElementById("rp-dept");
      const empEl = document.getElementById("rp-emp");
      if (dateEl) targetDate = dateEl.value;
      if (monthEl) periodMonth = monthEl.value;
      if (deptEl) department = deptEl.value;
      if (empEl) employeeId = empEl.value;
    }

    document.getElementById("rp-preview-btn").addEventListener("click", () => {
      syncFilters();
      loadPreview();
    });

    document.getElementById("rp-xlsx-btn")?.addEventListener("click", () => {
      syncFilters();
      withLoader(async () => {
        if (reportType === "employee_dossier") {
          if (!employeeId) throw new Error("Select an employee first.");
          await apiDownload(
            `/api/reports/dossier/export?employee_id=${encodeURIComponent(employeeId)}&period_month=${encodeURIComponent(periodMonth)}&format=xlsx`,
            `fryday_employee_${periodMonth}.xlsx`
          );
        } else {
          await apiDownload(`/api/reports/export?${buildQuery({ format: "xlsx" })}`, `fryday_${reportType}.xlsx`);
        }
      }).catch((e) => toast(e.message, "er"));
    });
    document.getElementById("rp-csv-btn")?.addEventListener("click", () => {
      syncFilters();
      withLoader(() => apiDownload(`/api/reports/export?${buildQuery({ format: "csv" })}`, `fryday_${reportType}.csv`)).catch((e) =>
        toast(e.message, "er")
      );
    });
    document.getElementById("rp-pdf-btn")?.addEventListener("click", () => {
      syncFilters();
      withLoader(async () => {
        if (reportType === "employee_dossier") {
          if (!employeeId) throw new Error("Select an employee first.");
          await apiDownload(
            `/api/reports/dossier/export?employee_id=${encodeURIComponent(employeeId)}&period_month=${encodeURIComponent(periodMonth)}&format=pdf`,
            `fryday_employee_${periodMonth}.pdf`
          );
        } else {
          await apiDownload(`/api/reports/export?${buildQuery({ format: "pdf" })}`, `fryday_${reportType}.pdf`);
        }
      }).catch((e) => toast(e.message, "er"));
    });

    tilt(container);
    countUp(container);
  }

  await init();
}
