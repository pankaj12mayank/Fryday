import { apiFetch } from "../api.js";
import {
  closeModal,
  countUp,
  currentMonthIso,
  emptyState,
  errorState,
  esc,
  isHR,
  isPM,
  isSuperAdmin,
  openModal,
  pager,
  scoreBadge,
  skeletonHtml,
  statusBadge,
  tilt,
  toast,
  withLoader,
} from "../core.js";

export async function renderMonthlyEvalView(container, { user }) {
  let periodMonth = currentMonthIso();
  let department = "";
  let rows = [];
  let departments = [];
  let page = 1;
  let pageSize = 10;

  const canGenerate = isSuperAdmin(user) || isHR(user) || isPM(user);
  const canHrApprove = isSuperAdmin(user) || isHR(user);
  const canPmoApprove = isSuperAdmin(user) || isPM(user);
  const canMgmtApprove = isSuperAdmin(user);

  function signOffButtons(m) {
    const hrApproved = m.hr_approval_status === "approved";
    const hrRecorded = ["approved", "rejected"].includes(m.hr_approval_status);
    const pmoRecorded = ["approved", "rejected"].includes(m.pmo_approval_status);
    const mgmtRecorded = ["approved", "rejected"].includes(m.management_approval_status);
    const pmoReady = hrApproved && !pmoRecorded;
    const mgmtReady = hrApproved && m.pmo_approval_status === "approved" && !mgmtRecorded;
    const parts = [];
    if (canHrApprove && !hrRecorded) {
      parts.push(`<button type="button" class="btn btn-sm mo-hr-btn" data-id="${m.id}">HR</button>`);
    }
    if (canPmoApprove && !pmoRecorded) {
      parts.push(
        `<button type="button" class="btn btn-sm mo-pmo-btn" data-id="${m.id}" ${pmoReady ? "" : "disabled"} title="${pmoReady ? "Record the PMO gate decision" : "HR approval must be completed before PMO sign-off."}">PMO</button>`
      );
    }
    if (canMgmtApprove && !mgmtRecorded) {
      parts.push(
        `<button type="button" class="btn pri btn-sm mo-mgmt-btn" data-id="${m.id}" ${mgmtReady ? "" : "disabled"} title="${mgmtReady ? "Record the final management decision" : "HR and PMO approvals must both be complete before final sign-off."}">Final</button>`
      );
    }
    parts.push(`<button type="button" class="btn btn-sm mo-ev-btn" data-id="${m.id}">Trace</button>`);
    return parts.join(" ");
  }

  async function load() {
    container.innerHTML = skeletonHtml(5);
    try {
      const p = new URLSearchParams({ period_month: periodMonth });
      if (department) p.set("department", department);
      [rows, departments] = await Promise.all([
        apiFetch(`/api/monthly?${p.toString()}`),
        apiFetch("/api/employees/departments"),
      ]);
      page = 1;
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function openApprovalModal(item, domain) {
    const isHr = domain === "hr";
    const currentScore = isHr ? item.hr_final_score : item.pmo_final_score;
    openModal(
      `${isHr ? "HR" : "PMO"} Monthly Sign-Off – ${item.employee_name} (${item.period_month})`,
      `<form id="mo-app-form" class="form-stack">
        <div class="ev-box ${isHr ? "hr-b" : "pm-b"}">
          ${
            isHr
              ? `Working Days: ${item.working_days_count} &bull; Present: ${item.present_days_count} &bull; Late: ${item.late_days_count} &bull; Absent: ${item.absent_days_count} &bull; Computed HR: <strong>${item.hr_computed_score}</strong>`
              : `Scrum: ${item.scrum_compliance_pct}% &bull; EOD: ${item.eod_compliance_pct}% &bull; Tasks On-Time: ${item.tasks_on_time_pct}% (${item.tasks_completed_count}/${item.tasks_assigned_count}) &bull; Computed PMO: <strong>${item.pmo_computed_score}</strong>`
          }
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>Decision</label>
            <select name="decision">
              <option value="approved">Approve</option>
              <option value="rejected">Reject / Request Revision</option>
            </select>
          </div>
          <div class="form-group">
            <label>Final ${isHr ? "HR" : "PMO"} Score (0-100)</label>
            <input name="override_score" type="number" min="0" max="100" step="0.1" value="${currentScore}" required />
          </div>
        </div>
        <div class="form-group">
          <label>Reviewer Remarks</label>
          <textarea name="remarks" rows="2">${esc((isHr ? item.hr_remarks : item.pmo_remarks) || "")}</textarea>
        </div>
        <button type="submit" class="btn pri">Submit ${isHr ? "HR" : "PMO"} Sign-Off</button>
      </form>`
    );

    document.getElementById("mo-app-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      if (fd.get("decision") === "rejected" && !String(fd.get("remarks") || "").trim()) {
        toast("Reviewer remarks are required when a decision is rejected.", "wr");
        return;
      }
      try {
        const res = await withLoader(() =>
          apiFetch(`/api/monthly/${item.id}/${isHr ? "hr-approve" : "pmo-approve"}`, {
            method: "POST",
            body: {
              decision: fd.get("decision"),
              override_score: Number(fd.get("override_score")),
              remarks: fd.get("remarks") || null,
            },
          })
        );
        toast(`Monthly ${domain.toUpperCase()} decision saved (Status: ${res.status}).`, "ok");
        closeModal();
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  function openMgmtModal(item) {
    openModal(
      `Super Admin Monthly Sign-Off – ${item.employee_name} (${item.period_month})`,
      `<form id="mo-mgmt-form" class="form-stack">
        <div class="ev-box">
          HR Score: <strong>${item.hr_final_score}</strong> (${esc(item.hr_approval_status)}) &bull;
          PMO Score: <strong>${item.pmo_final_score}</strong> (${esc(item.pmo_approval_status)}) &bull;
          Composite: <strong>${item.overall_score.toFixed(1)}</strong>
        </div>
        <div class="form-group">
          <label>Final Decision</label>
          <select name="decision">
            <option value="approved">Approve Monthly Evaluation</option>
            <option value="rejected">Request Revision</option>
          </select>
        </div>
        <div class="form-group">
          <label>Sign-Off Remarks</label>
          <textarea name="remarks" rows="2">${esc(item.management_remarks || "")}</textarea>
        </div>
        <button type="submit" class="btn pri">Submit Final Decision</button>
      </form>`
    );
    document.getElementById("mo-mgmt-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      if (fd.get("decision") === "rejected" && !String(fd.get("remarks") || "").trim()) {
        toast("Management remarks are required when a decision is rejected.", "wr");
        return;
      }
      try {
        const res = await withLoader(() =>
          apiFetch(`/api/monthly/${item.id}/management-approve`, {
            method: "POST",
            body: { decision: fd.get("decision"), remarks: fd.get("remarks") || null },
          })
        );
        toast(`Final sign-off saved (${res.management_approval_status}).`, "ok");
        closeModal();
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  function render() {
    const totalPages = Math.max(1, Math.ceil(rows.length / pageSize));
    if (page > totalPages) page = totalPages;
    const slice = rows.slice((page - 1) * pageSize, page * pageSize);

    container.innerHTML = `
      <div class="glass fl mb" style="justify-content:space-between;">
        <div class="row">
          <label for="mo-month" class="mu" style="font-size:13px;font-weight:600">Month</label>
          <input id="mo-month" type="month" value="${esc(periodMonth)}" />
          <select id="mo-dept" aria-label="Filter by department">
            <option value="">All Departments</option>
            ${departments.map((d) => `<option value="${esc(d)}" ${d === department ? "selected" : ""}>${esc(d)}</option>`).join("")}
          </select>
          <button type="button" class="btn btn-sm" id="mo-filter">Filter</button>
        </div>
        <div class="row">
          ${canGenerate ? `<button type="button" class="btn pri btn-sm" id="mo-generate">Generate / Refresh Monthly Summary</button>` : ""}
        </div>
      </div>

      <div class="glass card-pad">
        <div class="card-hd">
          <h3>Monthly Evaluations – ${esc(periodMonth)} (${rows.length})</h3>
          <span class="tag ne">Independent HR, PM &amp; Super Admin Sign-Off</span>
        </div>
        <div class="tw">
          ${
            slice.length
              ? `<table>
                  <thead>
                    <tr>
                      <th>Employee</th>
                      <th>Attendance</th>
                      <th>Scrum / EOD</th>
                      <th>Tasks On-Time</th>
                      <th>HR Score</th>
                      <th>PMO Score</th>
                      <th>Overall</th>
                      <th>Band</th>
                      <th>Status</th>
                      <th>Sign-Off</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${slice
                      .map(
                        (m) => `<tr>
                          <td><strong>${esc(m.employee_name)}</strong><br><span class="mu" style="font-size:12px">${esc(m.employee_code)} &bull; ${esc(m.department)}</span></td>
                          <td>${m.present_days_count}/${m.working_days_count}d <span class="mu" style="font-size:12px">(Late: ${m.late_days_count})</span></td>
                          <td>${m.scrum_compliance_pct}% / ${m.eod_compliance_pct}%</td>
                          <td>${m.tasks_on_time_pct}% <span class="mu" style="font-size:12px">(${m.tasks_completed_count}/${m.tasks_assigned_count})</span></td>
                          <td>${scoreBadge(m.hr_final_score)}<br>${statusBadge(m.hr_approval_status)}</td>
                          <td>${scoreBadge(m.pmo_final_score)}<br>${statusBadge(m.pmo_approval_status)}</td>
                          <td><strong>${m.overall_score.toFixed(1)}</strong></td>
                          <td>${statusBadge(m.performance_band)}</td>
                          <td>
                            ${statusBadge(m.status)}
                            ${m.management_approval_status && m.management_approval_status !== "pending" ? `<br/><span class="mu" style="font-size:11.5px">Final: ${esc(m.management_approval_status)}</span>` : ""}
                          </td>
                          <td style="white-space:nowrap;">
                            ${signOffButtons(m)}
                          </td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>`
              : emptyState(`No monthly evaluations generated for ${periodMonth} yet.`)
          }
        </div>
        <div id="mo-pager"></div>
      </div>
    `;

    if (rows.length) {
      document.getElementById("mo-pager")?.append(
        pager(rows.length, page, pageSize, (nextP, nextSz) => {
          page = nextP;
          pageSize = nextSz;
          render();
        })
      );
    }

    document.getElementById("mo-filter").addEventListener("click", () => {
      periodMonth = document.getElementById("mo-month").value || currentMonthIso();
      department = document.getElementById("mo-dept").value;
      load();
    });

    document.getElementById("mo-generate")?.addEventListener("click", async () => {
      try {
        const res = await withLoader(() => apiFetch("/api/monthly/generate", { method: "POST", body: { period_month: periodMonth } }));
        if (Number(res.generated_count) === 0) {
          toast("No monthly evaluations were generated. Check that attendance and EOD data exist for this month.", "in");
        } else {
          toast(`Generated ${res.generated_count} monthly evaluations for ${res.period_month}.`, "ok");
        }
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });

    container.querySelectorAll(".mo-hr-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = rows.find((x) => x.id === Number(btn.dataset.id));
        if (item) openApprovalModal(item, "hr");
      });
    });
    container.querySelectorAll(".mo-pmo-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = rows.find((x) => x.id === Number(btn.dataset.id));
        if (item) openApprovalModal(item, "pmo");
      });
    });
    container.querySelectorAll(".mo-mgmt-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = rows.find((x) => x.id === Number(btn.dataset.id));
        if (item) openMgmtModal(item);
      });
    });
    container.querySelectorAll(".mo-ev-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const m = rows.find((x) => x.id === Number(btn.dataset.id));
        if (!m) return;
        const snap = m.evidence_snapshot || {};
        openModal(
          `Evidence Traceability – ${m.employee_name} (${m.period_month})`,
          `
            <div class="ev-box hr-b">
              <strong>HR Approval:</strong> ${statusBadge(m.hr_approval_status)} &bull; Reviewer: ${esc(m.hr_reviewer_name || "-")} &bull; Computed: ${m.hr_computed_score} &rarr; Final: ${m.hr_final_score}<br/>
              <span class="mu" style="font-size:12px">${esc(m.hr_remarks || "No HR remarks")}</span>
            </div>
            <div class="ev-box pm-b">
              <strong>PMO Approval:</strong> ${statusBadge(m.pmo_approval_status)} &bull; Reviewer: ${esc(m.pmo_reviewer_name || "-")} &bull; Computed: ${m.pmo_computed_score} &rarr; Final: ${m.pmo_final_score}<br/>
              <span class="mu" style="font-size:12px">${esc(m.pmo_remarks || "No PMO remarks")}</span>
            </div>
            <div class="ev-box">
              <strong>Linked Evidence Counts:</strong><br/>
              Daily Records: ${(snap.daily_record_ids || []).length} &bull;
              HRMS Records: ${(snap.hrms_record_ids || []).length} &bull;
              Scrum Entries: ${(snap.scrum_entry_ids || []).length} &bull;
              EOD Submissions: ${(snap.eod_submission_ids || []).length} &bull;
              Tasks: ${(snap.task_ids || []).length}
            </div>
          `
        );
      });
    });

    tilt(container);
    countUp(container);
  }

  await load();
}
