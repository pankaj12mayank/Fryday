import { apiFetch } from "../api.js";
import {
  closeDrawer,
  confirmBox,
  countUp,
  emptyState,
  errorState,
  esc,
  isHR,
  isPM,
  isSuperAdmin,
  openDrawer,
  pager,
  scoreBadge,
  skeletonHtml,
  statusBadge,
  tilt,
  todayIso,
  toast,
} from "../core.js";

const EXCEPTION_TABS = [
  ["missing_eod", "Missing EOD"],
  ["late_eod_submissions", "Late EOD"],
  ["tasks_delayed", "Tasks Delayed"],
  ["new_blockers", "New Blockers"],
  ["unassigned_tasks", "Unassigned / Unmatched"],
  ["resource_allocation_issues", "Resource Allocation"],
  ["hrms_attendance_discrepancies", "HRMS Discrepancies"],
  ["unresolved_escalations", "Unresolved Escalations"],
  ["scrum_vs_eod_mismatches", "Scrum vs EOD Mismatches"],
];

export async function renderDailyMonitorView(container, { user, params }) {
  let targetDate = todayIso();
  let projectName = "";
  let employeeId = "";
  let department = "";
  let statusFilter = "exceptions_only";
  let activeExcTab =
    params?.tab && EXCEPTION_TABS.some(([key]) => key === params.tab) ? params.tab : "missing_eod";
  let cockpit = null;
  let page = 1;
  let pageSize = 10;

  const canCompute = isSuperAdmin(user) || isHR(user) || isPM(user);
  const canApproveHr = isSuperAdmin(user) || isHR(user);
  const canApprovePmo = isSuperAdmin(user) || isPM(user);

  async function load() {
    container.innerHTML = skeletonHtml(5);
    try {
      const p = new URLSearchParams({ record_date: targetDate });
      if (projectName) p.set("project_name", projectName);
      if (employeeId) p.set("employee_id", employeeId);
      if (department) p.set("department", department);
      if (statusFilter && statusFilter !== "all") p.set("status_filter", statusFilter);
      cockpit = await apiFetch(`/api/daily/cockpit?${p.toString()}`);
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  async function openEvidenceDrawer(recordId) {
    try {
      const ev = await apiFetch(`/api/daily/${recordId}/evidence`);
      const r = ev.record;
      const bd = r.score_breakdown || {};
      openDrawer(
        `Evidence & Exception Review – ${r.employee_name} (${r.record_date})`,
        `
          <div class="grid" style="grid-template-columns:repeat(3,1fr);">
            <div class="glass card-pad"><div class="mu">HR Score</div><div class="kv">${r.hr_daily_score.toFixed(1)}</div></div>
            <div class="glass card-pad"><div class="mu">PMO Score</div><div class="kv">${r.pmo_daily_score.toFixed(1)}</div></div>
            <div class="glass card-pad"><div class="mu">Composite</div><div class="kv">${r.composite_daily_score.toFixed(1)}</div></div>
          </div>

          <div class="ev-box">
            <strong>Detected Discrepancies / Signals:</strong><br/>
            ${(r.discrepancies || []).length ? r.discrepancies.map((d) => `<span class="tag wr">${esc(d)}</span>`).join(" ") : `<span class="tag ok">No discrepancies</span>`}
          </div>

          <div class="ev-box hr-b">
            <strong>HR Evidence (HRMS Attendance #${ev.hrms?.id || "None"}):</strong><br/>
            ${
              ev.hrms
                ? `Status: ${statusBadge(ev.hrms.status)} · In: <strong>${esc(ev.hrms.check_in || "-")}</strong> · Out: <strong>${esc(ev.hrms.check_out || "-")}</strong> · Late: <strong>${ev.hrms.late_minutes}m</strong> · Hours: ${ev.hrms.work_hours ?? "-"}`
                : `<span class="mu">No HRMS attendance row matched for this date.</span>`
            }
            <div style="margin-top:6px;"><small class="mu">Sub-scores: Attendance ${bd.hr?.attendance_sub ?? "-"}, Punctuality ${bd.hr?.punctuality_sub ?? "-"}, Compliance ${bd.hr?.compliance_sub ?? "-"}</small></div>
          </div>

          <div class="ev-box pm-b">
            <strong>PMO Evidence (Scrum #${ev.scrum?.id || "None"} · EOD #${ev.eod?.id || "None"}):</strong>
            <div style="margin-top:6px;">
              <strong>Scrum:</strong> ${ev.scrum ? `Yesterday: ${esc(ev.scrum.yesterday_work || "-")} | Today: ${esc(ev.scrum.today_plan || "-")} | Blockers: ${esc(ev.scrum.blockers || "None")}` : `<span class="mu">Not submitted</span>`}
            </div>
            <div style="margin-top:6px;">
              <strong>EOD:</strong> ${ev.eod ? `Completed: ${esc(ev.eod.completed_tasks || "-")} | Hours: ${ev.eod.hours_logged ?? "-"} | Review: ${statusBadge(ev.eod.review_status)}` : `<span class="mu">Not submitted</span>`}
            </div>
            <div style="margin-top:6px;"><small class="mu">Sub-scores: Scrum ${bd.pmo?.scrum_sub ?? "-"}, EOD ${bd.pmo?.eod_sub ?? "-"}, Delivery ${bd.pmo?.delivery_sub ?? "-"}</small></div>
          </div>

          <div class="grid-2" style="margin-top:14px;">
            <div class="ev-box hr-b">
              <strong>HR Approval (${statusBadge(r.hr_approval_status)})</strong>
              ${
                canApproveHr
                  ? `<form id="dr-hr-form" class="form-stack" style="margin-top:8px;">
                      <select name="status">
                        <option value="approved" ${r.hr_approval_status === "approved" ? "selected" : ""}>Approve HR</option>
                        <option value="flagged" ${r.hr_approval_status === "flagged" ? "selected" : ""}>Flag HR</option>
                        <option value="pending" ${r.hr_approval_status === "pending" ? "selected" : ""}>Pending</option>
                      </select>
                      <input name="comment" placeholder="HR review note…" value="${esc(r.hr_comment || "")}" />
                      <button type="submit" class="btn pri btn-sm">Save HR Review</button>
                    </form>`
                  : `<p class="mu"><small>Only HR / Super Admin can review HR scores.</small></p>`
              }
            </div>

            <div class="ev-box pm-b">
              <strong>PMO Approval (${statusBadge(r.pmo_approval_status)})</strong>
              ${
                canApprovePmo
                  ? `<form id="dr-pmo-form" class="form-stack" style="margin-top:8px;">
                      <select name="status">
                        <option value="approved" ${r.pmo_approval_status === "approved" ? "selected" : ""}>Approve PMO</option>
                        <option value="flagged" ${r.pmo_approval_status === "flagged" ? "selected" : ""}>Flag PMO</option>
                        <option value="pending" ${r.pmo_approval_status === "pending" ? "selected" : ""}>Pending</option>
                      </select>
                      <input name="comment" placeholder="PMO review note…" value="${esc(r.pmo_comment || "")}" />
                      <button type="submit" class="btn pri btn-sm">Save PMO Review</button>
                    </form>`
                  : `<p class="mu"><small>Only PM / Super Admin can review PMO scores.</small></p>`
              }
            </div>
          </div>
        `
      );

      document.getElementById("dr-hr-form")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
          await apiFetch(`/api/daily/${recordId}/hr-review`, {
            method: "POST",
            body: { status: fd.get("status"), comment: fd.get("comment") || null },
          });
          toast("HR daily review saved.", "ok");
          closeDrawer();
          load();
        } catch (err) {
          toast(err.message, "er");
        }
      });

      document.getElementById("dr-pmo-form")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
          await apiFetch(`/api/daily/${recordId}/pmo-review`, {
            method: "POST",
            body: { status: fd.get("status"), comment: fd.get("comment") || null },
          });
          toast("PMO daily review saved.", "ok");
          closeDrawer();
          load();
        } catch (err) {
          toast(err.message, "er");
        }
      });
    } catch (err) {
      toast(err.message, "er");
    }
  }

  function renderExceptionTabBody(exc) {
    const items = exc[activeExcTab] || [];
    if (!items.length) {
      return emptyState(`No issues in this exception category for ${targetDate}.`);
    }
    return `<table>
      <thead><tr><th>Employee / Item</th><th>Category Details</th></tr></thead>
      <tbody>
        ${items
          .map((it) => {
            const title = it.employee_name || it.title || it.task_code || "-";
            const detail =
              it.detail ||
              it.description ||
              it.title ||
              (it.reasons ? it.reasons.join("; ") : "") ||
              (it.days_overdue !== undefined ? `${it.task_code}: ${it.title} (${it.days_overdue}d overdue)` : "") ||
              (it.total_allocation_pct !== undefined ? `${it.issue} (${it.total_allocation_pct}%)` : "") ||
              (it.attendance_status ? `HRMS status: ${it.attendance_status}` : JSON.stringify(it));
            return `<tr><td><strong>${esc(title)}</strong></td><td>${esc(detail)}</td></tr>`;
          })
          .join("")}
      </tbody>
    </table>`;
  }

  function render() {
    const s = cockpit.summary;
    const exc = cockpit.exceptions;
    const opts = cockpit.filter_options;
    const records = cockpit.records || [];
    const slice = records.slice((page - 1) * pageSize, page * pageSize);

    container.innerHTML = `
      <div class="grid">
        <div class="glass tilt">
          <div class="mu">Total Records Processed</div>
          <div class="kv" data-v="${s.total_records_processed}">${s.total_records_processed}</div>
          <div class="mu" style="font-size:12px;">HRMS + Scrum + EOD + Pulse</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Records Requiring Review</div>
          <div class="kv" data-v="${s.records_requiring_review}">${s.records_requiring_review}</div>
          <div class="mu" style="font-size:12px;">Exception-based triage</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Critical Delivery Issues</div>
          <div class="kv" data-v="${s.critical_delivery_issues}">${s.critical_delivery_issues}</div>
          <div class="mu" style="font-size:12px;">Delayed tasks &amp; blockers</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Pending Actions</div>
          <div class="kv" data-v="${s.pending_actions}">${s.pending_actions}</div>
          <div class="mu" style="font-size:12px;">Approvals, unmatched &amp; escalations</div>
        </div>
        <div class="glass tilt">
          <div class="mu">Data Import Errors</div>
          <div class="kv" data-v="${s.data_import_errors}">${s.data_import_errors}</div>
          <div class="mu" style="font-size:12px;">Row errors &amp; unmatched entries</div>
        </div>
      </div>

      <div class="glass fl mb">
        <input id="dm-date" type="date" value="${esc(targetDate)}" title="Date" aria-label="Date" />
        <select id="dm-proj" aria-label="Project">
          <option value="">All Projects</option>
          ${opts.projects.map((p) => `<option value="${esc(p)}" ${p === projectName ? "selected" : ""}>${esc(p)}</option>`).join("")}
        </select>
        <select id="dm-emp" aria-label="Employee">
          <option value="">All Employees</option>
          ${opts.employees.map((e) => `<option value="${e.id}" ${String(e.id) === String(employeeId) ? "selected" : ""}>${esc(e.employee_code)} - ${esc(e.full_name)}</option>`).join("")}
        </select>
        <select id="dm-dept" aria-label="Department">
          <option value="">All Departments</option>
          ${opts.departments.map((d) => `<option value="${esc(d)}" ${d === department ? "selected" : ""}>${esc(d)}</option>`).join("")}
        </select>
        <select id="dm-status" aria-label="Status">
          <option value="exceptions_only" ${statusFilter === "exceptions_only" ? "selected" : ""}>Exceptions Only</option>
          <option value="all" ${statusFilter === "all" ? "selected" : ""}>All Records</option>
          <option value="pending" ${statusFilter === "pending" ? "selected" : ""}>Pending Review</option>
          <option value="approved" ${statusFilter === "approved" ? "selected" : ""}>Approved</option>
          <option value="flagged" ${statusFilter === "flagged" ? "selected" : ""}>Flagged</option>
        </select>
        <button type="button" class="btn pri btn-sm" id="dm-filter">Apply</button>
        <button type="button" class="btn btn-sm" id="dm-reset">Reset</button>
        <div class="row" style="margin-left:auto;">
          ${canCompute ? `<button type="button" class="btn pri btn-sm" id="dm-compute">Compute Daily Pulse</button>` : ""}
          ${canApproveHr ? `<button type="button" class="btn btn-sm" id="dm-bulk-hr">Bulk Approve Clean HR</button>` : ""}
          ${canApprovePmo ? `<button type="button" class="btn btn-sm" id="dm-bulk-pmo">Bulk Approve Clean PMO</button>` : ""}
        </div>
      </div>

      <div class="glass card-pad">
        <h3>Daily Exceptions &amp; Discrepancy Signals</h3>
        <div class="tabs">
          ${EXCEPTION_TABS.map(([key, label]) => {
            const cnt = (exc[key] || []).length;
            return `<button type="button" class="tab-btn ${activeExcTab === key ? "on" : ""}" data-exc="${key}">
              ${label} <span class="tag ${cnt > 0 ? "er" : "ok"}">${cnt}</span>
            </button>`;
          }).join("")}
        </div>
        <div class="tw">${renderExceptionTabBody(exc)}</div>
      </div>

      <div class="glass card-pad">
        <div class="card-hd">
          <h3>Exception-Based Daily Review Queue (${records.length})</h3>
          <small class="mu">Clean records can be bulk-approved in one click</small>
        </div>
        <div class="tw">
          ${
            slice.length
              ? `<table>
                  <thead>
                    <tr>
                      <th>Employee</th>
                      <th>Attendance</th>
                      <th>Scrum</th>
                      <th>EOD</th>
                      <th>HR</th>
                      <th>PMO</th>
                      <th>Composite</th>
                      <th>Discrepancies</th>
                      <th>HR Status</th>
                      <th>PMO Status</th>
                      <th>Review</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${slice
                      .map(
                        (r) => `<tr>
                          <td><strong>${esc(r.employee_name)}</strong><br><small class="mu">${esc(r.employee_code)} · ${esc(r.department)}</small></td>
                          <td>${statusBadge(r.attendance_status)}</td>
                          <td>${r.scrum_submitted ? `<span class="tag ok">Yes</span>` : `<span class="tag er">No</span>`}</td>
                          <td>${r.eod_submitted ? `<span class="tag ok">Yes</span>` : `<span class="tag er">No</span>`}</td>
                          <td>${scoreBadge(r.hr_daily_score)}</td>
                          <td>${scoreBadge(r.pmo_daily_score)}</td>
                          <td><strong>${r.composite_daily_score.toFixed(1)}</strong></td>
                          <td>${(r.discrepancies || []).length ? r.discrepancies.map((d) => `<span class="tag wr">${esc(d)}</span>`).join(" ") : `<span class="tag ok">Clean</span>`}</td>
                          <td>${statusBadge(r.hr_approval_status)}</td>
                          <td>${statusBadge(r.pmo_approval_status)}</td>
                          <td><button type="button" class="btn btn-sm dm-inspect" data-id="${r.id}">Evidence</button></td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>`
              : emptyState("No records match the current filter. Try 'All Records' or click Compute Daily Pulse.")
          }
        </div>
        <div id="dm-pg"></div>
      </div>
    `;

    const pgWrap = document.getElementById("dm-pg");
    if (pgWrap && records.length) {
      pgWrap.append(
        pager(records.length, page, pageSize, (p, sz) => {
          page = p;
          pageSize = sz;
          render();
        })
      );
    }

    document.getElementById("dm-filter").onclick = () => {
      targetDate = document.getElementById("dm-date").value || todayIso();
      projectName = document.getElementById("dm-proj").value;
      employeeId = document.getElementById("dm-emp").value;
      department = document.getElementById("dm-dept").value;
      statusFilter = document.getElementById("dm-status").value;
      page = 1;
      load();
    };
    document.getElementById("dm-reset").onclick = () => {
      projectName = "";
      employeeId = "";
      department = "";
      statusFilter = "exceptions_only";
      page = 1;
      load();
    };

    container.querySelectorAll("[data-exc]").forEach((btn) => {
      btn.onclick = () => {
        activeExcTab = btn.dataset.exc;
        render();
      };
    });

    document.getElementById("dm-compute")?.addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/daily/compute", { method: "POST", body: { record_date: targetDate } });
        if (Number(res.computed_count) === 0) {
          toast("No daily records were computed for this date. Check attendance, Scrum and EOD data first.", "in");
        } else {
          toast(`Computed ${res.computed_count} daily records for ${res.record_date}.`, "ok");
        }
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });

    document.getElementById("dm-bulk-hr")?.addEventListener("click", () => {
      confirmBox("Bulk approve clean HR records?", `Approve all clean HR daily records for ${targetDate}?`, async () => {
        try {
          const res = await apiFetch(`/api/daily/bulk-approve?record_date=${encodeURIComponent(targetDate)}&domain=hr`, { method: "POST" });
          if (Number(res.approved_count) === 0) {
            toast("No clean HR records were eligible for bulk approval.", "in");
          } else {
            toast(`Bulk approved ${res.approved_count} clean HR records.`, "ok");
          }
          load();
        } catch (err) {
          toast(err.message, "er");
        }
      });
    });

    document.getElementById("dm-bulk-pmo")?.addEventListener("click", () => {
      confirmBox("Bulk approve clean PMO records?", `Approve all clean PMO daily records for ${targetDate}?`, async () => {
        try {
          const res = await apiFetch(`/api/daily/bulk-approve?record_date=${encodeURIComponent(targetDate)}&domain=pmo`, { method: "POST" });
          if (Number(res.approved_count) === 0) {
            toast("No clean PMO records were eligible for bulk approval.", "in");
          } else {
            toast(`Bulk approved ${res.approved_count} clean PMO records.`, "ok");
          }
          load();
        } catch (err) {
          toast(err.message, "er");
        }
      });
    });

    container.querySelectorAll(".dm-inspect").forEach((btn) => {
      btn.onclick = () => openEvidenceDrawer(Number(btn.dataset.id));
    });

    tilt(container);
    countUp(container);
  }

  await load();
}
