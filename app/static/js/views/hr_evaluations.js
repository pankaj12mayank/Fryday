import { apiFetch } from "../api.js";
import {
  closeDrawer,
  closeModal,
  countUp,
  currentMonthIso,
  emptyState,
  errorState,
  esc,
  isHR,
  isSuperAdmin,
  openDrawer,
  openModal,
  pager,
  scoreBadge,
  skeletonHtml,
  statusBadge,
  tilt,
  todayIso,
  toast,
  withLoader,
} from "../core.js";

const SCORE_OPTIONS = [
  { v: 5, label: "5 - Outstanding" },
  { v: 4, label: "4 - Exceeds Expectations" },
  { v: 3, label: "3 - Meets Expectations" },
  { v: 2, label: "2 - Needs Improvement" },
  { v: 1, label: "1 - Unsatisfactory" },
];

export async function renderHrEvaluationsView(container, { user }) {
  const canMutate = isSuperAdmin(user) || isHR(user);
  let periodMonth = currentMonthIso();
  let evaluations = [];
  let employees = [];
  let paramMeta = [];
  let page = 1;
  let pageSize = 10;

  async function load() {
    container.innerHTML = skeletonHtml(5);
    try {
      const [evList, empList, meta] = await Promise.all([
        apiFetch(`/api/hr-evaluations?period_month=${encodeURIComponent(periodMonth)}`),
        apiFetch("/api/employees"),
        apiFetch("/api/hr-evaluations/parameters-meta"),
      ]);
      evaluations = evList;
      employees = empList;
      paramMeta = meta;
      page = 1;
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  async function loadFactualEvidence(empId, monthStr, targetEl) {
    if (!empId || !monthStr || !targetEl) return;
    targetEl.innerHTML = `<span class="mu" style="font-size:12.5px">Loading verified HRMS &amp; Leave Records...</span>`;
    try {
      const data = await apiFetch(
        `/api/hr-evaluations/evidence-preview?employee_id=${encodeURIComponent(empId)}&period_month=${encodeURIComponent(monthStr)}`
      );
      targetEl.innerHTML = `
        <div><strong>Verified HRMS (Punctuality):</strong> ${esc(data.punctuality.summary)}</div>
        <div style="margin-top:4px;"><strong>Verified Leave Records (Leave Management):</strong> ${esc(data.leave_management.summary)}</div>
        <div class="row" style="margin-top:8px;">
          <button type="button" class="btn btn-sm" id="cite-pun-btn">Cite HRMS in Punctuality Evidence</button>
          <button type="button" class="btn btn-sm" id="cite-lv-btn">Cite Leaves in Leave Evidence</button>
          <button type="button" class="btn btn-sm" id="hre-draft-btn">✨ [DRAFT] Populate Evidence Summary</button>
        </div>
      `;
      document.getElementById("cite-pun-btn")?.addEventListener("click", () => {
        const inp = document.querySelector(`[name="ev_punctuality"]`);
        if (inp) inp.value = data.punctuality.summary;
      });
      document.getElementById("cite-lv-btn")?.addEventListener("click", () => {
        const inp = document.querySelector(`[name="ev_leave_management"]`);
        if (inp) inp.value = data.leave_management.summary;
      });
      document.getElementById("hre-draft-btn")?.addEventListener("click", () => {
        const pun = document.querySelector(`[name="ev_punctuality"]`);
        const lv = document.querySelector(`[name="ev_leave_management"]`);
        const sum = document.querySelector(`[name="hr_remarks"]`);
        if (pun && !pun.value.trim()) pun.value = `[DRAFT] ${data.punctuality.summary}`;
        if (lv && !lv.value.trim()) lv.value = `[DRAFT] ${data.leave_management.summary}`;
        if (sum && !sum.value.trim()) {
          sum.value = `[DRAFT] Factual HRMS check for ${monthStr}: ${data.punctuality.summary}. Review all 6 HR scores manually before approval.`;
        }
        toast("Inserted factual [DRAFT] references — verify before saving.", "info");
      });
    } catch (err) {
      targetEl.innerHTML = `<span class="mu" style="font-size:12.5px">${esc(err.message)}</span>`;
    }
  }

  function renderStarsHtml(key, val) {
    const num = Number(val || 0);
    return `<div class="st" data-star-key="${esc(key)}" role="group" aria-label="Star rating">
      ${[1, 2, 3, 4, 5]
        .map((n) => `<button type="button" class="${n <= num ? "on" : ""}" data-star-val="${n}" aria-label="${n} star">★</button>`)
        .join("")}
    </div>`;
  }

  function bindStarControls(form) {
    form.querySelectorAll(".st[data-star-key]").forEach((group) => {
      const key = group.dataset.starKey;
      const sel = form.querySelector(`select[name="score_${key}"]`);
      const paint = (v) => {
        group.querySelectorAll("button[data-star-val]").forEach((b) => {
          b.classList.toggle("on", Number(b.dataset.starVal) <= v);
        });
      };
      group.querySelectorAll("button[data-star-val]").forEach((b) => {
        b.addEventListener("click", () => {
          const v = Number(b.dataset.starVal);
          if (sel) sel.value = String(v);
          paint(v);
        });
      });
      sel?.addEventListener("change", () => paint(Number(sel.value || 0)));
    });
  }

  function openEvaluationDrawer(existing = null) {
    const isEdit = Boolean(existing);
    const existingParams = Object.fromEntries((existing?.parameters || []).map((p) => [p.parameter_key, p]));
    const defaultEmpId = existing?.employee_id || employees[0]?.id;
    const defaultMonth = existing?.period_month || periodMonth;

    openDrawer(
      isEdit ? `Edit HR Evaluation – ${existing.employee_name}` : "New Monthly HR Evaluation (6 Parameters, 1–5 Scale)",
      `
      <div class="alert mb">
        <strong>Reviewer Accountability:</strong> Subjective HR parameters are never auto-scored. Reviewers enter scores (1–5), verified evidence, remarks, and improvement requirements.
      </div>
      <form id="hr-eval-6form" class="form-stack">
        <div class="form-row">
          <div class="form-group">
            <label>Employee *</label>
            <select name="employee_id" id="hre-form-emp" required ${isEdit ? "disabled" : ""}>
              ${employees.map((e) => `<option value="${e.id}" ${e.id === defaultEmpId ? "selected" : ""}>${esc(e.employee_code)} - ${esc(e.full_name)}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label>Period Month *</label>
            <input name="period_month" id="hre-form-month" type="month" required value="${esc(defaultMonth)}" ${isEdit ? "disabled" : ""} />
          </div>
          <div class="form-group">
            <label>Evaluation Date *</label>
            <input name="evaluation_date" type="date" required value="${esc(existing?.evaluation_date || todayIso())}" ${isEdit ? "disabled" : ""} />
          </div>
        </div>

        <div class="ev-box hr-b" id="hre-factual-box"></div>

        ${paramMeta
          .map((meta) => {
            const prev = existingParams[meta.key];
            const prevScore = prev ? Number(prev.score) : "";
            return `
              <div class="ev-box hr-b">
                <div class="row" style="justify-content:space-between;margin-bottom:8px;">
                  <div>
                    <strong>${esc(meta.label)}</strong>
                    <div class="mu" style="font-size:12px;">${esc(meta.guideline)}</div>
                  </div>
                  <div class="row" style="gap:8px;">
                    ${renderStarsHtml(meta.key, prevScore)}
                    <select name="score_${meta.key}" required style="min-width:170px;">
                      <option value="">Select Score (1–5) *</option>
                      ${SCORE_OPTIONS.map((o) => `<option value="${o.v}" ${prevScore === o.v ? "selected" : ""}>${o.label}</option>`).join("")}
                    </select>
                  </div>
                </div>
                <div class="form-row">
                  <div class="form-group">
                    <label>Evidence *</label>
                    <input name="ev_${meta.key}" required placeholder="${esc(meta.evidence_source)}" value="${esc(prev?.evidence || "")}" />
                  </div>
                  <div class="form-group">
                    <label>Review Date *</label>
                    <input name="date_${meta.key}" type="date" required value="${esc(prev?.review_date || todayIso())}" />
                  </div>
                </div>
                <div class="form-row" style="margin-top:8px;">
                  <div class="form-group">
                    <label>Remarks</label>
                    <input name="rem_${meta.key}" placeholder="Reviewer observations..." value="${esc(prev?.remarks || "")}" />
                  </div>
                  <div class="form-group">
                    <label>Improvement Requirement</label>
                    <input name="imp_${meta.key}" placeholder="Specific action / target if needed..." value="${esc(prev?.improvement_requirement || "")}" />
                  </div>
                </div>
              </div>
            `;
          })
          .join("")}

        <div class="form-group">
          <label>Overall HR Summary Remarks</label>
          <textarea name="hr_remarks" rows="2" placeholder="Overall summary by ${esc(user.full_name)}...">${esc(existing?.hr_remarks || "")}</textarea>
        </div>

        ${
          !isEdit
            ? `<label class="row" style="font-size:13px;"><input type="checkbox" name="submit_for_approval" checked /> Submit immediately for HR approval</label>`
            : ""
        }
        <button type="submit" class="btn pri">${isEdit ? "Update HR Evaluation" : "Save HR Evaluation"}</button>
      </form>
      `
    );

    const form = document.getElementById("hr-eval-6form");
    bindStarControls(form);

    const factualBox = document.getElementById("hre-factual-box");
    const empSel = document.getElementById("hre-form-emp");
    const monthInp = document.getElementById("hre-form-month");
    loadFactualEvidence(empSel.value, monthInp.value, factualBox);
    if (!isEdit) {
      empSel.addEventListener("change", () => loadFactualEvidence(empSel.value, monthInp.value, factualBox));
      monthInp.addEventListener("change", () => loadFactualEvidence(empSel.value, monthInp.value, factualBox));
    }

    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const parameters = paramMeta.map((m) => ({
        parameter_key: m.key,
        score: Number(fd.get(`score_${m.key}`)),
        evidence: String(fd.get(`ev_${m.key}`) || "").trim(),
        remarks: String(fd.get(`rem_${m.key}`) || "").trim() || null,
        review_date: fd.get(`date_${m.key}`),
        improvement_requirement: String(fd.get(`imp_${m.key}`) || "").trim() || null,
      }));

      try {
        await withLoader(async () => {
          if (isEdit) {
            await apiFetch(`/api/hr-evaluations/${existing.id}`, {
              method: "PATCH",
              body: {
                parameters,
                hr_remarks: String(fd.get("hr_remarks") || "").trim() || null,
              },
            });
            toast("HR evaluation updated.", "ok");
          } else {
            await apiFetch("/api/hr-evaluations", {
              method: "POST",
              body: {
                employee_id: Number(fd.get("employee_id")),
                period_type: "monthly",
                evaluation_date: fd.get("evaluation_date"),
                period_month: fd.get("period_month"),
                parameters,
                hr_remarks: String(fd.get("hr_remarks") || "").trim() || null,
                submit_for_approval: Boolean(fd.get("submit_for_approval")),
              },
            });
            toast("HR evaluation created.", "ok");
          }
        });
        closeDrawer();
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  function openDetailDrawer(item) {
    openDrawer(
      `HR Evaluation Details – ${item.employee_name} (${item.period_month})`,
      `
      <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(140px,1fr));">
        <div class="glass tilt"><div class="mu" style="font-size:12px">Rating (1–5)</div><div class="kv">${item.overall_rating_5 ?? "-"} / 5</div></div>
        <div class="glass tilt"><div class="mu" style="font-size:12px">Normalized (0–100)</div><div class="kv">${item.overall_hr_score}</div></div>
        <div class="glass tilt"><div class="mu" style="font-size:12px">Status</div><div style="margin-top:8px;">${statusBadge(item.approval_status)}</div></div>
      </div>
      <div class="ev-box">
        <strong>Reviewer:</strong> ${esc(item.reviewer_name || "-")} &bull;
        <strong>Approver:</strong> ${esc(item.approver_name || "-")} &bull;
        <strong>Eval Date:</strong> ${esc(item.evaluation_date)}
        ${item.hr_remarks ? `<div style="margin-top:6px;"><strong>Summary Remarks:</strong> ${esc(item.hr_remarks)}</div>` : ""}
      </div>
      ${
        item.parameters?.length
          ? item.parameters
              .map(
                (p) => `
                <div class="ev-box hr-b">
                  <div class="row" style="justify-content:space-between;">
                    <strong>${esc(p.parameter_label)}</strong>
                    <span class="tag ok">${p.score} / 5 ★</span>
                  </div>
                  <div style="margin-top:6px;font-size:13px;"><strong>Evidence:</strong> ${esc(p.evidence)}</div>
                  <div style="font-size:13px;"><strong>Remarks:</strong> ${esc(p.remarks || "-")}</div>
                  <div style="font-size:13px;"><strong>Improvement Requirement:</strong> ${esc(p.improvement_requirement || "None")}</div>
                  <div class="mu" style="font-size:12px;margin-top:4px;">Reviewer: ${esc(p.reviewer_name || "-")} &bull; Review Date: ${esc(p.review_date)}</div>
                </div>`
              )
              .join("")
          : `<div class="alert">Legacy numeric evaluation (Attendance ${item.attendance_score}, Punctuality ${item.punctuality_score}, Leave ${item.leave_compliance_score}, Conduct ${item.conduct_engagement_score}).</div>`
      }
      `
    );
  }

  function render() {
    const totalPages = Math.max(1, Math.ceil(evaluations.length / pageSize));
    if (page > totalPages) page = totalPages;
    const slice = evaluations.slice((page - 1) * pageSize, page * pageSize);

    container.innerHTML = `
      <div class="glass fl mb" style="justify-content:space-between;">
        <div class="row">
          <label for="hre-month" class="mu" style="font-size:13px;font-weight:600">Month</label>
          <input id="hre-month" type="month" value="${esc(periodMonth)}" />
          <button type="button" class="btn btn-sm" id="hre-refresh">Refresh</button>
        </div>
        <div class="row">
          ${canMutate ? `<button type="button" class="btn pri btn-sm" id="hre-add">+ New 6-Parameter HR Evaluation</button>` : ""}
        </div>
      </div>

      <div class="glass card-pad">
        <div class="card-hd">
          <h3>HR Performance Evaluations (${evaluations.length})</h3>
          <span class="tag ok">6 Parameters (1–5 Scale) &bull; Reviewer Entered</span>
        </div>
        <div class="tw">
          ${
            slice.length
              ? `<table>
                  <thead>
                    <tr>
                      <th>Employee</th>
                      <th>Month</th>
                      <th>Authority</th>
                      <th>Punctuality</th>
                      <th>Responsiveness</th>
                      <th>Leave Mgmt</th>
                      <th>Conflict Mgmt</th>
                      <th>Behaviour</th>
                      <th>Rating (1–5)</th>
                      <th>Status</th>
                      <th>Reviewer / Approver</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${slice
                      .map((e) => {
                        const pMap = Object.fromEntries((e.parameters || []).map((p) => [p.parameter_key, p.score]));
                        const cell = (k) => (pMap[k] !== undefined ? `<strong>${pMap[k]}</strong>/5` : "-");
                        return `<tr>
                          <td><strong>${esc(e.employee_name)}</strong><br><span class="mu" style="font-size:12px">${esc(e.employee_code)}</span></td>
                          <td>${esc(e.period_month)}</td>
                          <td>${cell("respecting_authority")}</td>
                          <td>${cell("punctuality")}</td>
                          <td>${cell("responsiveness")}</td>
                          <td>${cell("leave_management")}</td>
                          <td>${cell("conflict_management")}</td>
                          <td>${cell("behaviour_with_colleagues")}</td>
                          <td>${scoreBadge(e.overall_hr_score)}<br><span class="mu" style="font-size:12px">${e.overall_rating_5 ?? "-"}/5 ★</span></td>
                          <td>${statusBadge(e.approval_status)}</td>
                          <td style="font-size:12px;">
                            <div>Rev: ${esc(e.reviewer_name || "-")}</div>
                            <div class="mu">App: ${esc(e.approver_name || "-")}</div>
                          </td>
                          <td style="white-space:nowrap;">
                            <button type="button" class="btn btn-sm hre-view" data-id="${e.id}">Details</button>
                            ${canMutate && e.approval_status !== "approved" && e.parameters?.length ? `<button type="button" class="btn btn-sm hre-edit" data-id="${e.id}">Edit</button>` : ""}
                            ${canMutate && !["approved", "rejected"].includes(e.approval_status) ? `<button type="button" class="btn pri btn-sm hre-decide" data-id="${e.id}">Approve</button>` : ""}
                          </td>
                        </tr>`;
                      })
                      .join("")}
                  </tbody>
                </table>`
              : emptyState(`No HR evaluations recorded for ${periodMonth}.`)
          }
        </div>
        <div id="hre-pager"></div>
      </div>
    `;

    if (evaluations.length) {
      document.getElementById("hre-pager")?.append(
        pager(evaluations.length, page, pageSize, (nextP, nextSz) => {
          page = nextP;
          pageSize = nextSz;
          render();
        })
      );
    }

    document.getElementById("hre-month").addEventListener("change", (e) => {
      periodMonth = e.target.value || currentMonthIso();
      load();
    });
    document.getElementById("hre-refresh").addEventListener("click", load);
    document.getElementById("hre-add")?.addEventListener("click", () => {
      if (!employees.length) {
        toast("Create an employee in Employee Directory first.", "er");
        return;
      }
      openEvaluationDrawer();
    });

    container.querySelectorAll(".hre-view").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = evaluations.find((x) => x.id === Number(btn.dataset.id));
        if (item) openDetailDrawer(item);
      });
    });

    container.querySelectorAll(".hre-edit").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = evaluations.find((x) => x.id === Number(btn.dataset.id));
        if (item) openEvaluationDrawer(item);
      });
    });

    container.querySelectorAll(".hre-decide").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = evaluations.find((x) => x.id === Number(btn.dataset.id));
        if (!item) return;
        openModal(
          `Approve / Reject HR Evaluation – ${item.employee_name}`,
          `<form id="hre-dec-form" class="form-stack">
            <div class="ev-box hr-b">
              Overall Rating: <strong>${item.overall_rating_5 ?? "-"} / 5</strong> (${item.overall_hr_score} / 100)
            </div>
            <div class="form-group">
              <label>Decision</label>
              <select name="decision">
                <option value="approved">Approve &amp; Lock</option>
                <option value="rejected">Reject (Return for Revision)</option>
              </select>
            </div>
            <div class="form-group">
              <label>Approval / Rejection Remarks</label>
              <textarea name="remarks" rows="2">${esc(item.hr_remarks || "")}</textarea>
            </div>
            <button type="submit" class="btn pri">Submit Decision</button>
          </form>`
        );
        document.getElementById("hre-dec-form").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const fd = new FormData(ev.target);
          if (fd.get("decision") === "rejected" && !String(fd.get("remarks") || "").trim()) {
            toast("Remarks are required when rejecting an HR evaluation.", "wr");
            return;
          }
          try {
            await withLoader(() =>
              apiFetch(`/api/hr-evaluations/${item.id}/decision`, {
                method: "POST",
                body: { decision: fd.get("decision"), remarks: fd.get("remarks") || null },
              })
            );
            toast("HR evaluation decision saved.", "ok");
            closeModal();
            load();
          } catch (err) {
            toast(err.message, "er");
          }
        });
      });
    });

    tilt(container);
    countUp(container);
  }

  await load();
}
