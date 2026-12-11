import { apiFetch } from "../api.js";
import {
  closeDrawer,
  closeModal,
  countUp,
  currentMonthIso,
  emptyState,
  errorState,
  esc,
  isPM,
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

export async function renderPmoEvaluationsView(container, { user }) {
  const canMutate = isSuperAdmin(user) || isPM(user);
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
        apiFetch(`/api/pmo-evaluations?period_month=${encodeURIComponent(periodMonth)}`),
        apiFetch("/api/employees"),
        apiFetch("/api/pmo-evaluations/parameters-meta"),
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
    targetEl.innerHTML = `<span class="mu" style="font-size:12.5px">Loading verified Scrum, EOD, Blocker, Allocation &amp; Delivery records...</span>`;
    try {
      const data = await apiFetch(
        `/api/pmo-evaluations/evidence-preview?employee_id=${encodeURIComponent(empId)}&period_month=${encodeURIComponent(monthStr)}`
      );
      targetEl.innerHTML = `
        <div><strong>Scrum:</strong> ${esc(data.daily_scrum_management.summary)}</div>
        <div><strong>EOD:</strong> ${esc(data.scrum_eod_submission.summary)}</div>
        <div><strong>Adhocs / Blockers:</strong> ${esc(data.adhoc_and_blockers.summary)}</div>
        <div><strong>Resource Allocation:</strong> ${esc(data.resource_allocation.summary)}</div>
        <div><strong>Delivery &amp; Quality:</strong> ${esc(data.delivery_and_quality.summary)}</div>
        <div class="row" style="margin-top:8px;">
          <button type="button" class="btn btn-sm" id="pmo-cite-all">✨ Auto-Fill Verified [DRAFT] Evidence</button>
        </div>
      `;
      document.getElementById("pmo-cite-all")?.addEventListener("click", () => {
        const map = {
          daily_scrum_management: data.daily_scrum_management.summary,
          scrum_eod_submission: data.scrum_eod_submission.summary,
          adhoc_management: data.adhoc_and_blockers.summary,
          task_switching_management: data.adhoc_and_blockers.summary,
          resource_allocation: data.resource_allocation.summary,
          delivery_time_response: data.delivery_and_quality.summary,
          quality_of_work: data.delivery_and_quality.summary,
          overall_work_performance: data.delivery_and_quality.summary,
        };
        for (const [key, summary] of Object.entries(map)) {
          const evInp = document.querySelector(`[name="ev_${key}"]`);
          const actInp = document.querySelector(`[name="act_${key}"]`);
          if (evInp && !evInp.value.trim()) evInp.value = summary;
          if (actInp && !actInp.value.trim()) actInp.value = summary;
        }
        toast("Populated verified factual evidence — review before saving.", "info");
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
      isEdit ? `Edit PMO Evaluation – ${existing.employee_name}` : "New Monthly PMO Evaluation (8 Parameters, 1–5 Scale)",
      `
      <div class="alert mb">
        <strong>Strict HR/PMO Separation:</strong> PMO evaluation measures delivery, Scrum/EOD discipline, adhocs, allocation, and quality independently from HR scoring.
      </div>
      <form id="pmo-eval-8form" class="form-stack">
        <div class="form-row">
          <div class="form-group">
            <label>Employee *</label>
            <select name="employee_id" id="pmoe-form-emp" required ${isEdit ? "disabled" : ""}>
              ${employees.map((e) => `<option value="${e.id}" ${e.id === defaultEmpId ? "selected" : ""}>${esc(e.employee_code)} - ${esc(e.full_name)}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label>Period Month *</label>
            <input name="period_month" id="pmoe-form-month" type="month" required value="${esc(defaultMonth)}" ${isEdit ? "disabled" : ""} />
          </div>
          <div class="form-group">
            <label>Evaluation Date *</label>
            <input name="evaluation_date" type="date" required value="${esc(existing?.evaluation_date || todayIso())}" ${isEdit ? "disabled" : ""} />
          </div>
        </div>

        <div class="ev-box pm-b" id="pmoe-factual-box"></div>

        ${paramMeta
          .map((meta) => {
            const prev = existingParams[meta.key];
            const prevScore = prev ? Number(prev.score) : "";
            return `
              <div class="ev-box pm-b">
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
                <div class="form-group">
                  <label>Monthly Evidence *</label>
                  <input name="ev_${meta.key}" required placeholder="Verified Scrum, EOD, task, or project evidence..." value="${esc(prev?.monthly_evidence || "")}" />
                </div>
                <div class="form-row" style="margin-top:8px;">
                  <div class="form-group">
                    <label>Expected Result *</label>
                    <input name="exp_${meta.key}" required value="${esc(prev?.expected_result || meta.default_expected)}" />
                  </div>
                  <div class="form-group">
                    <label>Actual Result *</label>
                    <input name="act_${meta.key}" required placeholder="Observed monthly outcome..." value="${esc(prev?.actual_result || "")}" />
                  </div>
                </div>
                <div class="form-row" style="margin-top:8px;">
                  <div class="form-group">
                    <label>Reviewer Remarks</label>
                    <input name="rem_${meta.key}" placeholder="PMO observations..." value="${esc(prev?.reviewer_remarks || "")}" />
                  </div>
                  <div class="form-group">
                    <label>Improvement Areas</label>
                    <input name="imp_${meta.key}" placeholder="Actionable focus areas..." value="${esc(prev?.improvement_areas || "")}" />
                  </div>
                </div>
              </div>
            `;
          })
          .join("")}

        <div class="form-group">
          <label>Overall PMO Summary Remarks</label>
          <textarea name="pmo_remarks" rows="2" placeholder="Overall summary by ${esc(user.full_name)}...">${esc(existing?.pmo_remarks || "")}</textarea>
        </div>

        ${
          !isEdit
            ? `<label class="row" style="font-size:13px;"><input type="checkbox" name="submit_for_approval" checked /> Submit immediately for PMO approval</label>`
            : ""
        }
        <button type="submit" class="btn pri">${isEdit ? "Update PMO Evaluation" : "Save PMO Evaluation"}</button>
      </form>
      `
    );

    const form = document.getElementById("pmo-eval-8form");
    bindStarControls(form);

    const factualBox = document.getElementById("pmoe-factual-box");
    const empSel = document.getElementById("pmoe-form-emp");
    const monthInp = document.getElementById("pmoe-form-month");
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
        monthly_evidence: String(fd.get(`ev_${m.key}`) || "").trim(),
        expected_result: String(fd.get(`exp_${m.key}`) || "").trim(),
        actual_result: String(fd.get(`act_${m.key}`) || "").trim(),
        reviewer_remarks: String(fd.get(`rem_${m.key}`) || "").trim() || null,
        improvement_areas: String(fd.get(`imp_${m.key}`) || "").trim() || null,
        review_date: fd.get("evaluation_date") || todayIso(),
      }));

      try {
        await withLoader(async () => {
          if (isEdit) {
            await apiFetch(`/api/pmo-evaluations/${existing.id}`, {
              method: "PATCH",
              body: {
                parameters,
                pmo_remarks: String(fd.get("pmo_remarks") || "").trim() || null,
              },
            });
            toast("PMO evaluation updated.", "ok");
          } else {
            await apiFetch("/api/pmo-evaluations", {
              method: "POST",
              body: {
                employee_id: Number(fd.get("employee_id")),
                period_type: "monthly",
                evaluation_date: fd.get("evaluation_date"),
                period_month: fd.get("period_month"),
                parameters,
                pmo_remarks: String(fd.get("pmo_remarks") || "").trim() || null,
                submit_for_approval: Boolean(fd.get("submit_for_approval")),
              },
            });
            toast("PMO evaluation created.", "ok");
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
      `PMO Evaluation Details – ${item.employee_name} (${item.period_month})`,
      `
      <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(140px,1fr));">
        <div class="glass tilt"><div class="mu" style="font-size:12px">Rating (1–5)</div><div class="kv">${item.overall_rating_5 ?? "-"} / 5</div></div>
        <div class="glass tilt"><div class="mu" style="font-size:12px">Normalized (0–100)</div><div class="kv">${item.overall_pmo_score}</div></div>
        <div class="glass tilt"><div class="mu" style="font-size:12px">Status</div><div style="margin-top:8px;">${statusBadge(item.approval_status)}</div></div>
      </div>
      <div class="ev-box">
        <strong>Reviewer:</strong> ${esc(item.reviewer_name || "-")} &bull;
        <strong>Approver:</strong> ${esc(item.approver_name || "-")} &bull;
        <strong>Eval Date:</strong> ${esc(item.evaluation_date)}
        ${item.pmo_remarks ? `<div style="margin-top:6px;"><strong>Summary Remarks:</strong> ${esc(item.pmo_remarks)}</div>` : ""}
      </div>
      ${
        item.parameters?.length
          ? item.parameters
              .map(
                (p) => `
                <div class="ev-box pm-b">
                  <div class="row" style="justify-content:space-between;">
                    <strong>${esc(p.parameter_label)}</strong>
                    <span class="tag">${p.score} / 5 ★</span>
                  </div>
                  <div style="margin-top:6px;font-size:13px;"><strong>Monthly Evidence:</strong> ${esc(p.monthly_evidence)}</div>
                  <div style="font-size:13px;"><strong>Expected Result:</strong> ${esc(p.expected_result)}</div>
                  <div style="font-size:13px;"><strong>Actual Result:</strong> ${esc(p.actual_result)}</div>
                  <div style="font-size:13px;"><strong>Reviewer Remarks:</strong> ${esc(p.reviewer_remarks || "-")}</div>
                  <div style="font-size:13px;"><strong>Improvement Areas:</strong> ${esc(p.improvement_areas || "None")}</div>
                </div>`
              )
              .join("")
          : `<div class="alert">Legacy numeric evaluation (Delivery ${item.delivery_timeliness_score}, Quality ${item.quality_ownership_score}, Scrum/EOD ${item.scrum_eod_discipline_score}, Blockers ${item.blocker_management_score}).</div>`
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
          <label for="pmoe-month" class="mu" style="font-size:13px;font-weight:600">Month</label>
          <input id="pmoe-month" type="month" value="${esc(periodMonth)}" />
          <button type="button" class="btn btn-sm" id="pmoe-refresh">Refresh</button>
        </div>
        <div class="row">
          ${canMutate ? `<button type="button" class="btn pri btn-sm" id="pmoe-add">+ New 8-Parameter PMO Evaluation</button>` : ""}
        </div>
      </div>

      <div class="glass card-pad">
        <div class="card-hd">
          <h3>PMO Performance Evaluations (${evaluations.length})</h3>
          <span class="tag">8 Parameters (1–5 Scale) &bull; PMO Domain Only</span>
        </div>
        <div class="tw">
          ${
            slice.length
              ? `<table>
                  <thead>
                    <tr>
                      <th>Employee</th>
                      <th>Month</th>
                      <th>Scrum</th>
                      <th>EOD</th>
                      <th>Adhoc</th>
                      <th>Switch</th>
                      <th>Alloc</th>
                      <th>Delivery</th>
                      <th>Quality</th>
                      <th>Work Perf</th>
                      <th>Rating</th>
                      <th>Status</th>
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
                          <td>${cell("daily_scrum_management")}</td>
                          <td>${cell("scrum_eod_submission")}</td>
                          <td>${cell("adhoc_management")}</td>
                          <td>${cell("task_switching_management")}</td>
                          <td>${cell("resource_allocation")}</td>
                          <td>${cell("delivery_time_response")}</td>
                          <td>${cell("quality_of_work")}</td>
                          <td>${cell("overall_work_performance")}</td>
                          <td>${scoreBadge(e.overall_pmo_score)}<br><span class="mu" style="font-size:12px">${e.overall_rating_5 ?? "-"}/5 ★</span></td>
                          <td>${statusBadge(e.approval_status)}</td>
                          <td style="white-space:nowrap;">
                            <button type="button" class="btn btn-sm pmoe-view" data-id="${e.id}">Details</button>
                            ${canMutate && e.approval_status !== "approved" && e.parameters?.length ? `<button type="button" class="btn btn-sm pmoe-edit" data-id="${e.id}">Edit</button>` : ""}
                            ${canMutate && !["approved", "rejected"].includes(e.approval_status) ? `<button type="button" class="btn pri btn-sm pmoe-decide" data-id="${e.id}">Approve</button>` : ""}
                          </td>
                        </tr>`;
                      })
                      .join("")}
                  </tbody>
                </table>`
              : emptyState(`No PMO evaluations recorded for ${periodMonth}.`)
          }
        </div>
        <div id="pmoe-pager"></div>
      </div>
    `;

    if (evaluations.length) {
      document.getElementById("pmoe-pager")?.append(
        pager(evaluations.length, page, pageSize, (nextP, nextSz) => {
          page = nextP;
          pageSize = nextSz;
          render();
        })
      );
    }

    document.getElementById("pmoe-month").addEventListener("change", (e) => {
      periodMonth = e.target.value || currentMonthIso();
      load();
    });
    document.getElementById("pmoe-refresh").addEventListener("click", load);
    document.getElementById("pmoe-add")?.addEventListener("click", () => {
      if (!employees.length) {
        toast("Create an employee in Employee Directory first.", "er");
        return;
      }
      openEvaluationDrawer();
    });

    container.querySelectorAll(".pmoe-view").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = evaluations.find((x) => x.id === Number(btn.dataset.id));
        if (item) openDetailDrawer(item);
      });
    });

    container.querySelectorAll(".pmoe-edit").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = evaluations.find((x) => x.id === Number(btn.dataset.id));
        if (item) openEvaluationDrawer(item);
      });
    });

    container.querySelectorAll(".pmoe-decide").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = evaluations.find((x) => x.id === Number(btn.dataset.id));
        if (!item) return;
        openModal(
          `Approve / Reject PMO Evaluation – ${item.employee_name}`,
          `<form id="pmoe-dec-form" class="form-stack">
            <div class="ev-box pm-b">
              Overall Rating: <strong>${item.overall_rating_5 ?? "-"} / 5</strong> (${item.overall_pmo_score} / 100)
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
              <textarea name="remarks" rows="2">${esc(item.pmo_remarks || "")}</textarea>
            </div>
            <button type="submit" class="btn pri">Submit Decision</button>
          </form>`
        );
        document.getElementById("pmoe-dec-form").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const fd = new FormData(ev.target);
          if (fd.get("decision") === "rejected" && !String(fd.get("remarks") || "").trim()) {
            toast("Remarks are required when rejecting a PMO evaluation.", "wr");
            return;
          }
          try {
            await withLoader(() =>
              apiFetch(`/api/pmo-evaluations/${item.id}/decision`, {
                method: "POST",
                body: { decision: fd.get("decision"), remarks: fd.get("remarks") || null },
              })
            );
            toast("PMO evaluation decision saved.", "ok");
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
