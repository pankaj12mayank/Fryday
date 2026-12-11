import { apiDownload, apiFetch } from "../api.js";
import {
  closeModal,
  confirmBox,
  countUp,
  emptyState,
  errorState,
  esc,
  isHR,
  isPM,
  isSuperAdmin,
  openModal,
  pager,
  skeletonHtml,
  statusBadge,
  tilt,
  todayIso,
  toast,
  withLoader,
} from "../core.js";

const HRMS_FIELDS = [
  ["employee_code", "Employee ID"],
  ["employee_name", "Employee Name"],
  ["attendance_date", "Attendance Date"],
  ["status", "Status"],
  ["check_in", "Check-in Time"],
  ["check_out", "Check-out Time"],
  ["work_hours", "Working Hours"],
  ["late_minutes", "Late Arrival / Mins"],
  ["leave_type", "Leave Type"],
  ["leave_status", "Leave Status"],
  ["leave_balance", "Leave Balance"],
];

const SCRUM_FIELDS = [
  ["employee_code", "Employee ID"],
  ["employee_name", "Employee Name"],
  ["project_name", "Project"],
  ["assigned_tasks", "Assigned / Today"],
  ["completed_tasks", "Completed / Yesterday"],
  ["pending_tasks", "Pending"],
  ["blockers", "Blockers / Adhocs"],
  ["delivery_date", "Delivery Date"],
  ["task_status", "Task Status"],
];

function employeeNameKey(name) {
  return String(name || "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

/** Options carry code, department and a duplicate-name marker so same-name people stay distinguishable. */
function employeeOptionsHtml(list, allEmployees) {
  const counts = allEmployees.reduce((acc, e) => {
    const key = employeeNameKey(e.full_name);
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  return list
    .map((e) => {
      const dup = counts[employeeNameKey(e.full_name)] > 1;
      return `<option value="${e.id}">${esc(e.employee_code)} · ${esc(e.full_name)} · ${esc(e.department || "No department")}${dup ? " · same name" : ""}</option>`;
    })
    .join("");
}

export async function renderUploadsView(container, { user, params }) {
  const mode = params?.mode || "all";
  let activeTab = mode === "scrum" ? "scrum" : mode === "hrms" ? "hrms" : mode === "eod" ? "eod" : "unmatched";
  let filterDate = todayIso();
  let employees = [];
  let unmatched = [];
  let scrumList = [];
  let hrmsList = [];
  let eodList = [];
  let batches = [];
  let page = 1;
  let pageSize = 10;

  let scrumPreview = null;
  let scrumFileCache = null;
  let hrmsPreview = null;
  let hrmsFileCache = null;
  let eodPreview = null;

  const canScrum = isSuperAdmin(user) || isPM(user);
  const canHrms = isSuperAdmin(user) || isHR(user);
  const canBulkEod = isSuperAdmin(user) || isPM(user);

  async function loadAll() {
    container.innerHTML = skeletonHtml(5);
    try {
      const [emps, unm, scr, hrm, eod, bts] = await Promise.all([
        apiFetch("/api/employees"),
        apiFetch("/api/uploads/unmatched"),
        apiFetch(`/api/uploads/scrum?entry_date=${encodeURIComponent(filterDate)}`),
        apiFetch(`/api/uploads/hrms?attendance_date=${encodeURIComponent(filterDate)}`),
        apiFetch(`/api/uploads/eod?eod_date=${encodeURIComponent(filterDate)}`),
        apiFetch("/api/uploads/batches"),
      ]);
      employees = emps;
      unmatched = unm;
      scrumList = scr;
      hrmsList = hrm;
      eodList = eod;
      batches = bts;
      page = 1;
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function employeeSelectHtml(cls, idx, selectedId, candidates = []) {
    const candIds = new Set((candidates || []).map((c) => c.id));
    return `
      <select class="${cls}" data-idx="${idx}">
        <option value="">-- Unmatched (Confirm Manually) --</option>
        ${
          candidates?.length
            ? `<optgroup label="Suggested Candidates">
                ${candidates.map((c) => `<option value="${c.id}" ${c.id === selectedId ? "selected" : ""}>${esc(c.employee_code)} - ${esc(c.full_name)} (${Math.round(c.score * 100)}%)</option>`).join("")}
               </optgroup>`
            : ""
        }
        <optgroup label="All Employees">
          ${employees
            .filter((e) => !candIds.has(e.id))
            .map((e) => `<option value="${e.id}" ${e.id === selectedId ? "selected" : ""}>${esc(e.employee_code)} - ${esc(e.full_name)}</option>`)
            .join("")}
        </optgroup>
      </select>
    `;
  }

  function dropzoneHtml(idPrefix, name, accept, hint, required = false) {
    return `
      <div class="glass drop" data-drop="${esc(idPrefix)}" style="border-radius:14px;">
        <div style="font-size:20px;margin-bottom:4px;" aria-hidden="true">⬆️</div>
        <div style="font-weight:700;font-size:13.5px;">Drop file here or click to browse</div>
        <div class="mu" style="font-size:12px;margin-top:2px;" data-drop-name="${esc(idPrefix)}">${esc(hint)}</div>
        <input type="file" name="${esc(name)}" accept="${esc(accept)}" ${required ? "required" : ""} data-drop-input="${esc(idPrefix)}" style="margin-top:10px;max-width:100%;" />
        <div class="pb"><i data-pb="${esc(idPrefix)}"></i></div>
      </div>
    `;
  }

  function scrumCardHtml() {
    return `
      <div class="glass card-pad">
        <div class="card-hd">
          <h3>Scrum PDF / Excel Upload</h3>
          <span class="tag">PyMuPDF Tables + OCR + Preview</span>
        </div>
        ${
          canScrum
            ? `<form id="scrum-preview-form" class="form-stack">
                <div class="form-row">
                  <div class="form-group">
                    <label>Report Date</label>
                    <input type="date" name="report_date" required value="${esc(filterDate)}" />
                  </div>
                  <div class="form-group">
                    <label>Cadence</label>
                    <select name="period_type">
                      <option value="daily">Daily Scrum</option>
                      <option value="weekly">Weekly Scrum</option>
                    </select>
                  </div>
                </div>
                <div class="form-group">
                  <label>Scrum File (.pdf, .xlsx, .xls, .csv)</label>
                  ${dropzoneHtml("scr", "file", ".pdf,.xlsx,.xls,.csv", "Supports PDF, Excel, or CSV", true)}
                </div>
                <button type="submit" class="btn pri">Preview &amp; Extract Scrum</button>
              </form>`
            : `<div class="alert">Scrum upload requires Project Manager or Super Admin role.</div>`
        }
      </div>`;
  }

  function hrmsCardHtml() {
    return `
      <div class="glass card-pad">
        <div class="card-hd">
          <h3>HRMS Attendance Upload</h3>
          <span class="tag ok">Column Mapping + Validation</span>
        </div>
        ${
          canHrms
            ? `<form id="hrms-preview-form" class="form-stack">
                <div class="form-group">
                  <label>Default Attendance Date</label>
                  <input type="date" name="report_date" required value="${esc(filterDate)}" />
                </div>
                <div class="form-group">
                  <label>HRMS Workbook (.xlsx, .xls, .csv)</label>
                  ${dropzoneHtml("hrm", "file", ".xlsx,.xls,.csv", "Attendance & leave export workbook", true)}
                </div>
                <div class="row">
                  <button type="submit" class="btn pri">Preview &amp; Map Columns</button>
                  <button type="button" class="btn btn-sm" id="dl-hrms-tpl">Blank Template</button>
                </div>
              </form>`
            : `<div class="alert">HRMS upload requires HR or Super Admin role.</div>`
        }
      </div>`;
  }

  function eodCardHtml() {
    return `
      <div class="glass card-pad">
        <div class="card-hd">
          <h3>Bulk EOD Automation</h3>
          <span class="tag ne">Text / TXT / CSV + Preview</span>
        </div>
        ${
          canBulkEod
            ? `<form id="eod-preview-form" class="form-stack">
                <div class="form-group">
                  <label>EOD Date</label>
                  <input type="date" name="eod_date" required value="${esc(filterDate)}" />
                </div>
                <div class="form-group">
                  <label>Paste Team EOD Updates</label>
                  <textarea name="raw_text" rows="4" placeholder="Employee: Rahul&#10;Project: Project A&#10;Completed: Login API&#10;Pending: Dashboard API&#10;Blocked: Third-party API access"></textarea>
                </div>
                <div class="form-group">
                  <label>Or Upload .txt / .csv File</label>
                  ${dropzoneHtml("eod", "file", ".txt,.csv", "Optional .txt or .csv batch", false)}
                </div>
                <button type="submit" class="btn pri">Preview &amp; Separate Updates</button>
              </form>`
            : `<div class="alert">Bulk EOD submission requires Project Manager or Super Admin role.</div>`
        }
      </div>`;
  }

  function renderScrumPreviewPanel() {
    if (!scrumPreview) return "";
    const p = scrumPreview;
    return `
      <div class="glass card-pad mb" style="border:2px solid var(--ac);">
        <div class="card-hd">
          <h3>Scrum Preview – ${esc(p.original_filename)} (${p.rows.length} entries)</h3>
          <div class="row">
            <span class="tag">Method: ${esc(p.extraction_method)} (${Math.round(p.min_confidence * 100)}% conf)</span>
            <button type="button" class="btn btn-sm" id="scr-prev-cancel">Close Preview</button>
          </div>
        </div>
        ${p.is_duplicate_batch ? `<div class="alert alert-wr mb">Duplicate Warning: This exact file hash was already processed in Batch #${p.existing_batch_id}. Check overwrite below if you intend to update historical rows.</div>` : ""}
        ${p.needs_review ? `<div class="alert alert-wr mb">Review Required: Some rows have low extraction confidence (OCR) or ambiguous/unmatched employee names.</div>` : ""}
        ${
          p.available_headers?.length
            ? `<div class="ev-box mb">
                <strong>Column Mapping (Optional Override):</strong>
                <div class="form-row" style="margin-top:8px;">
                  ${SCRUM_FIELDS.map(
                    ([key, label]) => `
                    <div class="form-group">
                      <label>${label}</label>
                      <select class="scr-col-map" data-field="${key}">
                        <option value="">(Auto / Unmapped)</option>
                        ${p.available_headers.map((h) => `<option value="${esc(h)}" ${p.column_mapping[key] === h ? "selected" : ""}>${esc(h)}</option>`).join("")}
                      </select>
                    </div>`
                  ).join("")}
                </div>
                <button type="button" class="btn btn-sm" id="scr-remap-btn" style="margin-top:8px;">Re-Parse with Mapping</button>
              </div>`
            : ""
        }
        <div class="tw">
          <table>
            <thead>
              <tr>
                <th>Save</th>
                <th>Extracted Member</th>
                <th>Confirm Employee</th>
                <th>Project</th>
                <th>Completed</th>
                <th>Pending / Assigned</th>
                <th>Blockers</th>
                <th>Delivery</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              ${p.rows
                .map(
                  (r, idx) => `<tr>
                    <td><input type="checkbox" class="scr-inc" data-idx="${idx}" ${r.include ? "checked" : ""} /></td>
                    <td>
                      <strong>${esc(r.raw_employee_name)}</strong>
                      ${r.raw_employee_code ? `<br><span class="mu" style="font-size:12px">${esc(r.raw_employee_code)}</span>` : ""}
                      <div>${statusBadge(r.match_status)} ${r.is_duplicate_record ? `<span class="tag wr">Duplicate Date</span>` : ""}</div>
                    </td>
                    <td>
                      ${employeeSelectHtml("scr-emp", idx, r.employee_id, r.candidates)}
                      <label style="font-size:11px;display:block;margin-top:4px;"><input type="checkbox" class="scr-alias" data-idx="${idx}" ${r.match_status !== "matched" ? "checked" : ""} /> Save alias</label>
                    </td>
                    <td><input type="text" class="scr-proj" data-idx="${idx}" value="${esc(r.project_name || "")}" placeholder="Project" /></td>
                    <td><textarea class="scr-comp" data-idx="${idx}" rows="2">${esc(r.completed_tasks || "")}</textarea></td>
                    <td><textarea class="scr-pend" data-idx="${idx}" rows="2">${esc(r.pending_tasks || "")}</textarea></td>
                    <td><input type="text" class="scr-blk" data-idx="${idx}" value="${esc(r.blockers || "")}" placeholder="None" /></td>
                    <td><input type="date" class="scr-del" data-idx="${idx}" value="${esc(r.delivery_date || "")}" /></td>
                    <td><input type="text" class="scr-st" data-idx="${idx}" value="${esc(r.task_status || "")}" /></td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
        <div class="row" style="justify-content:space-between;margin-top:14px;">
          <label style="font-size:13px;"><input type="checkbox" id="scr-overwrite" /> Confirm overwrite of existing historical Scrum records for same employee &amp; date</label>
          <button type="button" class="btn pri" id="scr-commit-btn">Confirm &amp; Save Approved Scrum Records</button>
        </div>
      </div>`;
  }

  function renderHrmsPreviewPanel() {
    if (!hrmsPreview) return "";
    const p = hrmsPreview;
    return `
      <div class="glass card-pad mb" style="border:2px solid var(--ok);">
        <div class="card-hd">
          <h3>HRMS Preview &amp; Column Mapping – ${esc(p.original_filename)} (${p.rows.length} valid rows)</h3>
          <button type="button" class="btn btn-sm" id="hrm-prev-cancel">Close Preview</button>
        </div>
        ${p.is_duplicate_batch ? `<div class="alert alert-wr mb">Duplicate Warning: This exact file was already imported in Batch #${p.existing_batch_id}. Historical records are preserved unless overwrite is explicitly confirmed.</div>` : ""}
        ${p.errors?.length ? `<div class="alert alert-er mb"><strong>Validation Errors (${p.errors.length}):</strong> ${p.errors.map((e) => `Row ${e.row}: ${esc(e.error)}`).join(" | ")}</div>` : ""}
        <div class="ev-box hr-b mb">
          <strong>Manual Column Mapping:</strong>
          <div class="form-row" style="margin-top:8px;">
            ${HRMS_FIELDS.map(
              ([key, label]) => `
              <div class="form-group">
                <label>${label}</label>
                <select class="hrm-col-map" data-field="${key}">
                  <option value="">(Unmapped)</option>
                  ${p.available_headers.map((h) => `<option value="${esc(h)}" ${p.column_mapping[key] === h ? "selected" : ""}>${esc(h)}</option>`).join("")}
                </select>
              </div>`
            ).join("")}
          </div>
          <button type="button" class="btn btn-sm" id="hrm-remap-btn" style="margin-top:8px;">Apply Mapping &amp; Re-Parse</button>
        </div>
        <div class="tw">
          <table>
            <thead>
              <tr>
                <th>Save</th>
                <th>Raw Row</th>
                <th>Confirm Employee</th>
                <th>Date</th>
                <th>Status</th>
                <th>In / Out</th>
                <th>Hours / Late</th>
                <th>Leave Type / Status / Bal</th>
              </tr>
            </thead>
            <tbody>
              ${p.rows
                .map(
                  (r, idx) => `<tr>
                    <td><input type="checkbox" class="hrm-inc" data-idx="${idx}" ${r.include ? "checked" : ""} /></td>
                    <td>
                      <strong>${esc(r.raw_employee_name)}</strong>
                      ${r.raw_employee_code ? `<br><span class="mu" style="font-size:12px">${esc(r.raw_employee_code)}</span>` : ""}
                      <div>${statusBadge(r.match_status)} ${r.is_duplicate_record ? `<span class="tag wr">Existing Date</span>` : ""}</div>
                    </td>
                    <td>
                      ${employeeSelectHtml("hrm-emp", idx, r.employee_id, r.candidates)}
                      <label style="font-size:11px;display:block;margin-top:4px;"><input type="checkbox" class="hrm-alias" data-idx="${idx}" ${r.match_status !== "matched" ? "checked" : ""} /> Save alias</label>
                    </td>
                    <td>${esc(r.attendance_date)}</td>
                    <td>${statusBadge(r.status)}</td>
                    <td>${esc(r.check_in || "-")} / ${esc(r.check_out || "-")}</td>
                    <td>${r.work_hours ?? "-"}h / ${r.is_late ? `<span class="tag wr">${r.late_minutes}m</span>` : "0m"}</td>
                    <td>${esc(r.leave_type || "-")} ${r.leave_status ? `(${esc(r.leave_status)})` : ""} ${r.leave_balance !== null && r.leave_balance !== undefined ? `[Bal: ${r.leave_balance}]` : ""}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
        <div class="row" style="justify-content:space-between;margin-top:14px;">
          <label style="font-size:13px;"><input type="checkbox" id="hrm-overwrite" /> Confirm overwrite of existing historical attendance records</label>
          <button type="button" class="btn pri" id="hrm-commit-btn">Confirm &amp; Import Attendance</button>
        </div>
      </div>`;
  }

  function renderEodPreviewPanel() {
    if (!eodPreview) return "";
    const p = eodPreview;
    return `
      <div class="glass card-pad mb" style="border:2px solid var(--ac2);">
        <div class="card-hd">
          <h3>Bulk EOD Preview &amp; Manual Correction – ${esc(p.eod_date)} (${p.rows.length} employees)</h3>
          <button type="button" class="btn btn-sm" id="eod-prev-cancel">Close Preview</button>
        </div>
        ${p.is_duplicate_batch ? `<div class="alert alert-wr mb">Duplicate Warning: This exact EOD batch was already submitted (#${p.existing_batch_id}).</div>` : ""}
        <div class="tw">
          <table>
            <thead>
              <tr>
                <th>Save</th>
                <th>Extracted Author</th>
                <th>Assign Employee</th>
                <th>Project</th>
                <th>Completed Tasks</th>
                <th>Pending Tasks</th>
                <th>Next-Day Commitments</th>
                <th>Blockers</th>
                <th>Missing Info</th>
              </tr>
            </thead>
            <tbody>
              ${p.rows
                .map(
                  (r, idx) => `<tr>
                    <td><input type="checkbox" class="eod-inc" data-idx="${idx}" ${r.include ? "checked" : ""} /></td>
                    <td>
                      <strong>${esc(r.raw_author)}</strong>
                      <div>${statusBadge(r.match_status)} ${r.is_duplicate_record ? `<span class="tag wr">Existing Date</span>` : ""}</div>
                    </td>
                    <td>
                      ${employeeSelectHtml("eod-emp", idx, r.employee_id, r.candidates)}
                      <label style="font-size:11px;display:block;margin-top:4px;"><input type="checkbox" class="eod-alias" data-idx="${idx}" ${r.match_status !== "matched" ? "checked" : ""} /> Save alias</label>
                    </td>
                    <td><input type="text" class="eod-proj" data-idx="${idx}" value="${esc(r.project_name || "")}" placeholder="Project" /></td>
                    <td><textarea class="eod-comp" data-idx="${idx}" rows="2">${esc(r.completed_tasks || "")}</textarea></td>
                    <td><textarea class="eod-pend" data-idx="${idx}" rows="2">${esc(r.pending_tasks || "")}</textarea></td>
                    <td><textarea class="eod-next" data-idx="${idx}" rows="2">${esc(r.next_day_commitments || "")}</textarea></td>
                    <td><input type="text" class="eod-blk" data-idx="${idx}" value="${esc(r.blockers || "")}" placeholder="None" /></td>
                    <td>${(r.missing_information || []).length ? r.missing_information.map((m) => `<span class="tag wr">${esc(m)}</span>`).join(" ") : `<span class="tag ok">Complete</span>`}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
        <div class="row" style="justify-content:space-between;margin-top:14px;">
          <label style="font-size:13px;"><input type="checkbox" id="eod-overwrite" /> Confirm overwrite of existing EOD records for same employee &amp; date</label>
          <button type="button" class="btn pri" id="eod-commit-btn">Save Approved EOD Records</button>
        </div>
      </div>`;
  }

  function getActiveRows() {
    if (activeTab === "unmatched") return unmatched;
    if (activeTab === "scrum") return scrumList;
    if (activeTab === "hrms") return hrmsList;
    if (activeTab === "eod") return eodList;
    return batches;
  }

  function renderTabBody(slice) {
    if (activeTab === "unmatched") {
      if (!slice.length) return emptyState("All uploaded Scrum, HRMS, and EOD records are matched!");
      return `<div class="alert alert-in" style="margin:0 0 10px;font-size:12.5px;">
          Search your whole employee directory by name, code, email or department - the extracted name does not have to match exactly.
          If someone is missing, ask HR to add them in People → Employee Directory.
        </div>
        <table>
        <thead><tr><th>Source</th><th>Date</th><th>Extracted Name / Code</th><th>Snippet</th><th>Map To Employee</th><th>Action</th></tr></thead>
        <tbody>
          ${slice
            .map(
              (u) => `<tr>
                <td>${statusBadge(u.record_type)} ${u.match_status === "ambiguous" ? `<span class="tag wr">Ambiguous</span>` : ""}</td>
                <td>${esc(u.date)}</td>
                <td><strong>${esc(u.raw_identifier)}</strong> ${u.raw_code ? `<span class="mu" style="font-size:12px">(${esc(u.raw_code)})</span>` : ""}</td>
                <td><span style="font-size:12.5px">${esc(u.snippet)}</span></td>
                <td>
                  <input type="search" class="unm-emp-search" data-key="${u.record_type}-${u.record_id}" placeholder="Search name, code, email, department" aria-label="Search employee" />
                  <select class="unm-emp-select" data-key="${u.record_type}-${u.record_id}">
                    <option value="">Select employee...</option>
                    ${employeeOptionsHtml(employees, employees)}
                  </select>
                  <div class="unm-hint mu" data-key="${u.record_type}-${u.record_id}" style="font-size:11.5px;margin-top:4px;"></div>
                  <label style="font-size:11.5px;display:block;margin-top:4px;">
                    <input type="checkbox" class="unm-alias" data-key="${u.record_type}-${u.record_id}" checked /> Save alias
                  </label>
                </td>
                <td>
                  <button type="button" class="btn pri btn-sm unm-resolve-btn" data-type="${u.record_type}" data-id="${u.record_id}">Match</button>
                </td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
    }

    if (activeTab === "scrum") {
      if (!slice.length) return emptyState(`No Scrum entries for ${filterDate}.`);
      return `<table>
        <thead><tr><th>Employee</th><th>Project</th><th>Completed / Yesterday</th><th>Pending / Today</th><th>Blockers</th><th>Confidence</th><th>Match</th></tr></thead>
        <tbody>
          ${slice
            .map(
              (s) => `<tr>
                <td><strong>${esc(s.employee_name || s.raw_employee_name)}</strong><br><span class="mu" style="font-size:12px">${esc(s.employee_code || s.raw_employee_code || "Unmatched")}</span></td>
                <td>${esc(s.project_name || "-")}</td>
                <td><span style="font-size:12.5px">${esc(s.completed_tasks || s.yesterday_work || "-")}</span></td>
                <td><span style="font-size:12.5px">${esc(s.pending_tasks || s.today_plan || "-")}</span></td>
                <td>${s.has_blocker ? `<span class="tag er">${esc(s.blockers)}</span>` : `<span class="tag ok">None</span>`}</td>
                <td><span class="tag ${s.needs_review ? "wr" : ""}">${esc(s.extraction_method)} (${Math.round((s.extraction_confidence || 1) * 100)}%)</span></td>
                <td>${statusBadge(s.match_status)}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
    }

    if (activeTab === "hrms") {
      if (!slice.length) return emptyState(`No HRMS attendance records for ${filterDate}.`);
      return `<table>
        <thead><tr><th>Employee</th><th>Status</th><th>In / Out</th><th>Hours</th><th>Late Mins</th><th>Leave Info</th><th>Match</th></tr></thead>
        <tbody>
          ${slice
            .map(
              (h) => `<tr>
                <td><strong>${esc(h.employee_name || h.raw_employee_name)}</strong><br><span class="mu" style="font-size:12px">${esc(h.employee_code || h.raw_employee_code || "-")}</span></td>
                <td>${statusBadge(h.status)}</td>
                <td>${esc(h.check_in || "-")} / ${esc(h.check_out || "-")}</td>
                <td>${h.work_hours !== null ? h.work_hours : "-"}</td>
                <td>${h.is_late ? `<span class="tag wr">${h.late_minutes}m</span>` : "0"}</td>
                <td><span style="font-size:12.5px">${esc(h.leave_type || "-")} ${h.leave_status ? `(${esc(h.leave_status)})` : ""} ${h.leave_balance !== null && h.leave_balance !== undefined ? `[Bal: ${h.leave_balance}]` : ""}</span></td>
                <td>${statusBadge(h.match_status)}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
    }

    if (activeTab === "eod") {
      if (!slice.length) return emptyState(`No EOD submissions for ${filterDate}.`);
      return `<table>
        <thead><tr><th>Employee</th><th>Project</th><th>Completed</th><th>Pending</th><th>Blockers</th><th>Missing</th><th>Match</th><th>Review</th><th>Action</th></tr></thead>
        <tbody>
          ${slice
            .map(
              (e) => `<tr>
                <td><strong>${esc(e.employee_name || e.raw_author)}</strong></td>
                <td>${esc(e.project_name || "-")}</td>
                <td><span style="font-size:12.5px">${esc(e.completed_tasks || "-")}</span></td>
                <td><span style="font-size:12.5px">${esc(e.pending_tasks || "-")}</span></td>
                <td>${e.blockers ? `<span class="tag er">${esc(e.blockers)}</span>` : "None"}</td>
                <td>${(e.missing_information || []).length ? e.missing_information.map((m) => `<span class="tag wr">${esc(m)}</span>`).join(" ") : "-"}</td>
                <td>${statusBadge(e.match_status)}</td>
                <td>${statusBadge(e.review_status)}</td>
                <td>${canBulkEod ? `<button type="button" class="btn btn-sm eod-review-btn" data-id="${e.id}">Review</button>` : "-"}</td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
    }

    if (!slice.length) return emptyState("No upload batches recorded yet.");
    return `<table>
      <thead><tr><th>ID</th><th>Type</th><th>Date</th><th>File</th><th>Total</th><th>Matched</th><th>Unmatched</th><th>Status</th><th>Sign-off</th><th>Action</th></tr></thead>
      <tbody>
        ${slice
          .map(
            (b) => `<tr>
              <td>#${b.id}</td>
              <td>${esc(b.batch_type)}</td>
              <td>${esc(b.report_date)}</td>
              <td>${esc(b.original_filename || "-")}</td>
              <td>${b.total_records}</td>
              <td>${b.matched_records}</td>
              <td>${b.unmatched_records}</td>
              <td>${statusBadge(b.status)}</td>
              <td>${
                b.is_locked
                  ? `<span class="tag wr" title="${esc(b.lock_reason || "Signed off")}">Locked</span>`
                  : `<span class="tag ok">Editable</span>`
              }</td>
              <td>
                <div class="actions">
                  <button type="button" class="btn dg btn-sm batch-del" data-id="${b.id}" data-type="${esc(b.batch_type)}" data-date="${esc(b.report_date)}" ${b.deletable === false || b.is_locked ? "disabled" : ""} title="${b.is_locked ? esc(b.lock_reason || "Signed off") : "Delete this upload and its imported records"}">Delete</button>
                </div>
              </td>
            </tr>`
          )
          .join("")}
      </tbody>
    </table>`;
  }

  function render() {
    const uploadSection =
      mode === "scrum"
        ? scrumCardHtml()
        : mode === "hrms"
        ? hrmsCardHtml()
        : mode === "eod"
        ? eodCardHtml()
        : `<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(280px,1fr));">${scrumCardHtml()}${hrmsCardHtml()}${eodCardHtml()}</div>`;

    const activeRows = getActiveRows();
    const totalPages = Math.max(1, Math.ceil(activeRows.length / pageSize));
    if (page > totalPages) page = totalPages;
    const slice = activeRows.slice((page - 1) * pageSize, page * pageSize);

    container.innerHTML = `
      ${uploadSection}
      ${renderScrumPreviewPanel()}
      ${renderHrmsPreviewPanel()}
      ${renderEodPreviewPanel()}

      <div class="glass fl mb" style="justify-content:space-between;">
        <div class="row">
          <label for="up-date" class="mu" style="font-size:13px;font-weight:600">Records Date</label>
          <input id="up-date" type="date" value="${esc(filterDate)}" />
          <button type="button" class="btn btn-sm" id="up-refresh">Refresh</button>
        </div>
        <div class="row">
          <span class="tag ${unmatched.length ? "er" : "ok"}">Unmatched / Ambiguous Queue: ${unmatched.length}</span>
        </div>
      </div>

      <div class="glass card-pad">
        <div class="tabs">
          <button type="button" class="tab-btn ${activeTab === "unmatched" ? "on" : ""}" data-tab="unmatched">Unmatched &amp; Ambiguous (${unmatched.length})</button>
          <button type="button" class="tab-btn ${activeTab === "scrum" ? "on" : ""}" data-tab="scrum">Scrum Entries (${scrumList.length})</button>
          <button type="button" class="tab-btn ${activeTab === "hrms" ? "on" : ""}" data-tab="hrms">HRMS Attendance (${hrmsList.length})</button>
          <button type="button" class="tab-btn ${activeTab === "eod" ? "on" : ""}" data-tab="eod">EOD Submissions (${eodList.length})</button>
          <button type="button" class="tab-btn ${activeTab === "batches" ? "on" : ""}" data-tab="batches">Upload History (${batches.length})</button>
        </div>
        <div id="up-tab-content" class="tw">${renderTabBody(slice)}</div>
        ${
          activeTab === "batches"
            ? `<div class="mu" style="font-size:12px;margin-top:8px;">Processed = every imported row matched · Partial = some rows unmatched, resolve them in Unmatched &amp; Ambiguous · Skipped = nothing new saved, existing records were kept.</div>`
            : ""
        }
        <div id="up-pager"></div>
      </div>
    `;

    if (activeRows.length) {
      document.getElementById("up-pager")?.append(
        pager(activeRows.length, page, pageSize, (nextP, nextSz) => {
          page = nextP;
          pageSize = nextSz;
          render();
        })
      );
    }

    bindEvents();
    tilt(container);
    countUp(container);
  }

  function bindDropzones() {
    container.querySelectorAll(".drop[data-drop]").forEach((zone) => {
      const prefix = zone.dataset.drop;
      const inp = zone.querySelector(`input[data-drop-input="${prefix}"]`);
      const labelEl = zone.querySelector(`[data-drop-name="${prefix}"]`);
      const pb = zone.querySelector(`[data-pb="${prefix}"]`);
      if (!inp) return;

      inp.addEventListener("change", () => {
        if (inp.files?.length) {
          if (labelEl) labelEl.textContent = `Selected: ${inp.files[0].name}`;
          if (pb) pb.style.width = "100%";
        }
      });

      zone.addEventListener("dragover", (ev) => {
        ev.preventDefault();
        zone.classList.add("drag");
      });
      zone.addEventListener("dragleave", () => zone.classList.remove("drag"));
      zone.addEventListener("drop", (ev) => {
        ev.preventDefault();
        zone.classList.remove("drag");
        const f = ev.dataTransfer?.files?.[0];
        if (!f) return;
        try {
          const dt = new DataTransfer();
          dt.items.add(f);
          inp.files = dt.files;
        } catch {
          // ignore readonly fallback
        }
        if (labelEl) labelEl.textContent = `Selected: ${f.name}`;
        if (pb) pb.style.width = "100%";
      });
    });
  }

  function bindEvents() {
    bindDropzones();

    document.getElementById("up-date").addEventListener("change", (e) => {
      filterDate = e.target.value || todayIso();
      loadAll();
    });
    document.getElementById("up-refresh").addEventListener("click", loadAll);
    container.querySelectorAll(".batch-del").forEach((btn) => {
      btn.addEventListener("click", () => {
        const batchId = btn.dataset.id;
        const batchType = btn.dataset.type || "upload";
        const reportDate = btn.dataset.date || "";
        confirmBox(
          "Delete this upload batch?",
          `Delete ${batchType} batch #${batchId} (${reportDate}) and every record imported by it? This is only allowed before any sign-off and cannot be undone.`,
          async () => {
            try {
              await withLoader(() => apiFetch(`/api/uploads/batches/${batchId}`, { method: "DELETE" }));
              toast("Upload batch deleted.", "ok");
              loadAll();
            } catch (err) {
              toast(err.message, "er");
            }
          },
          true
        );
      });
    });
    document.getElementById("dl-hrms-tpl")?.addEventListener("click", () => {
      withLoader(() => apiDownload("/api/uploads/hrms-template", "fryday_hrms_attendance_template.xlsx")).catch((e) =>
        toast(e.message, "er")
      );
    });

    document.getElementById("scrum-preview-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      scrumFileCache = { file: fd.get("file"), report_date: fd.get("report_date"), period_type: fd.get("period_type") };
      try {
        scrumPreview = await withLoader(() => apiFetch("/api/uploads/scrum/preview", { method: "POST", body: fd }));
        render();
      } catch (err) {
        toast(err.message, "er");
      }
    });
    document.getElementById("scr-prev-cancel")?.addEventListener("click", () => {
      scrumPreview = null;
      render();
    });
    document.getElementById("scr-remap-btn")?.addEventListener("click", async () => {
      if (!scrumFileCache) return;
      const mapping = {};
      container.querySelectorAll(".scr-col-map").forEach((sel) => {
        if (sel.value) mapping[sel.dataset.field] = sel.value;
      });
      const fd = new FormData();
      fd.append("report_date", scrumFileCache.report_date);
      fd.append("period_type", scrumFileCache.period_type);
      fd.append("column_mapping", JSON.stringify(mapping));
      fd.append("file", scrumFileCache.file);
      try {
        scrumPreview = await withLoader(() => apiFetch("/api/uploads/scrum/preview", { method: "POST", body: fd }));
        render();
      } catch (err) {
        toast(err.message, "er");
      }
    });
    document.getElementById("scr-commit-btn")?.addEventListener("click", async () => {
      const overwrite = document.getElementById("scr-overwrite")?.checked || false;
      const rows = scrumPreview.rows.map((r, idx) => {
        const empVal = container.querySelector(`.scr-emp[data-idx="${idx}"]`)?.value;
        const blk = container.querySelector(`.scr-blk[data-idx="${idx}"]`)?.value.trim() || null;
        return {
          include: container.querySelector(`.scr-inc[data-idx="${idx}"]`)?.checked ?? true,
          employee_id: empVal ? Number(empVal) : null,
          raw_employee_name: r.raw_employee_name,
          raw_employee_code: r.raw_employee_code,
          project_name: container.querySelector(`.scr-proj[data-idx="${idx}"]`)?.value.trim() || null,
          assigned_tasks: r.assigned_tasks,
          completed_tasks: container.querySelector(`.scr-comp[data-idx="${idx}"]`)?.value.trim() || null,
          pending_tasks: container.querySelector(`.scr-pend[data-idx="${idx}"]`)?.value.trim() || null,
          delivery_date: container.querySelector(`.scr-del[data-idx="${idx}"]`)?.value || null,
          task_status: container.querySelector(`.scr-st[data-idx="${idx}"]`)?.value.trim() || null,
          blockers: blk,
          has_blocker: Boolean(blk),
          attendance_flag: r.attendance_flag,
          extraction_confidence: r.extraction_confidence,
          extraction_method: r.extraction_method,
          needs_review: r.needs_review,
          raw_text: r.raw_text,
          match_status: r.match_status,
          match_confidence: r.match_confidence,
          save_alias: container.querySelector(`.scr-alias[data-idx="${idx}"]`)?.checked ?? false,
        };
      });
      try {
        const res = await withLoader(() =>
          apiFetch("/api/uploads/scrum/commit", {
            method: "POST",
            body: {
              report_date: scrumPreview.report_date,
              period_type: scrumPreview.period_type,
              original_filename: scrumPreview.original_filename,
              file_hash: scrumPreview.file_hash,
              overwrite_existing: overwrite,
              rows,
            },
          })
        );
        if (Number(res.total_records) === 0) {
          toast("No Scrum records were committed. Check the selected rows and overwrite settings.", "in");
        } else {
          toast(`Scrum committed: ${res.matched_records}/${res.total_records} matched.`, "ok");
        }
        filterDate = scrumPreview.report_date;
        scrumPreview = null;
        activeTab = "scrum";
        loadAll();
      } catch (err) {
        toast(err.message, "er");
      }
    });

    document.getElementById("hrms-preview-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      hrmsFileCache = { file: fd.get("file"), report_date: fd.get("report_date") };
      try {
        hrmsPreview = await withLoader(() => apiFetch("/api/uploads/hrms/preview", { method: "POST", body: fd }));
        render();
      } catch (err) {
        toast(err.message, "er");
      }
    });
    document.getElementById("hrm-prev-cancel")?.addEventListener("click", () => {
      hrmsPreview = null;
      render();
    });
    document.getElementById("hrm-remap-btn")?.addEventListener("click", async () => {
      if (!hrmsFileCache) return;
      const mapping = {};
      container.querySelectorAll(".hrm-col-map").forEach((sel) => {
        if (sel.value) mapping[sel.dataset.field] = sel.value;
      });
      const fd = new FormData();
      fd.append("report_date", hrmsFileCache.report_date);
      fd.append("column_mapping", JSON.stringify(mapping));
      fd.append("file", hrmsFileCache.file);
      try {
        hrmsPreview = await withLoader(() => apiFetch("/api/uploads/hrms/preview", { method: "POST", body: fd }));
        render();
      } catch (err) {
        toast(err.message, "er");
      }
    });
    document.getElementById("hrm-commit-btn")?.addEventListener("click", async () => {
      const overwrite = document.getElementById("hrm-overwrite")?.checked || false;
      const rows = hrmsPreview.rows.map((r, idx) => {
        const empVal = container.querySelector(`.hrm-emp[data-idx="${idx}"]`)?.value;
        return {
          include: container.querySelector(`.hrm-inc[data-idx="${idx}"]`)?.checked ?? true,
          employee_id: empVal ? Number(empVal) : null,
          attendance_date: r.attendance_date,
          raw_employee_code: r.raw_employee_code,
          raw_employee_name: r.raw_employee_name,
          raw_email: r.raw_email,
          status: r.status,
          check_in: r.check_in,
          check_out: r.check_out,
          work_hours: r.work_hours,
          late_minutes: r.late_minutes,
          is_late: r.is_late,
          leave_type: r.leave_type,
          leave_status: r.leave_status,
          leave_balance: r.leave_balance,
          remarks: r.remarks,
          match_status: r.match_status,
          match_confidence: r.match_confidence,
          save_alias: container.querySelector(`.hrm-alias[data-idx="${idx}"]`)?.checked ?? false,
        };
      });
      try {
        const res = await withLoader(() =>
          apiFetch("/api/uploads/hrms/commit", {
            method: "POST",
            body: {
              report_date: hrmsPreview.report_date,
              original_filename: hrmsPreview.original_filename,
              file_hash: hrmsPreview.file_hash,
              overwrite_existing: overwrite,
              rows,
            },
          })
        );
        if (Number(res.total_records) === 0) {
          toast("No HRMS rows were imported. Check the selected rows and overwrite settings.", "in");
        } else {
          toast(`HRMS imported: ${res.matched_records}/${res.total_records} matched.`, "ok");
        }
        filterDate = hrmsPreview.report_date;
        hrmsPreview = null;
        activeTab = "hrms";
        loadAll();
      } catch (err) {
        toast(err.message, "er");
      }
    });

    document.getElementById("eod-preview-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        eodPreview = await withLoader(() => apiFetch("/api/uploads/eod-bulk/preview", { method: "POST", body: fd }));
        render();
      } catch (err) {
        toast(err.message, "er");
      }
    });
    document.getElementById("eod-prev-cancel")?.addEventListener("click", () => {
      eodPreview = null;
      render();
    });
    document.getElementById("eod-commit-btn")?.addEventListener("click", async () => {
      const overwrite = document.getElementById("eod-overwrite")?.checked || false;
      const rows = eodPreview.rows.map((r, idx) => {
        const empVal = container.querySelector(`.eod-emp[data-idx="${idx}"]`)?.value;
        return {
          include: container.querySelector(`.eod-inc[data-idx="${idx}"]`)?.checked ?? true,
          employee_id: empVal ? Number(empVal) : null,
          raw_author: r.raw_author,
          project_name: container.querySelector(`.eod-proj[data-idx="${idx}"]`)?.value.trim() || null,
          completed_tasks: container.querySelector(`.eod-comp[data-idx="${idx}"]`)?.value.trim() || null,
          pending_tasks: container.querySelector(`.eod-pend[data-idx="${idx}"]`)?.value.trim() || null,
          next_day_commitments: container.querySelector(`.eod-next[data-idx="${idx}"]`)?.value.trim() || null,
          blockers: container.querySelector(`.eod-blk[data-idx="${idx}"]`)?.value.trim() || null,
          hours_logged: r.hours_logged,
          missing_information: r.missing_information,
          raw_text: r.raw_text,
          match_status: r.match_status,
          match_confidence: r.match_confidence,
          save_alias: container.querySelector(`.eod-alias[data-idx="${idx}"]`)?.checked ?? false,
        };
      });
      try {
        const res = await withLoader(() =>
          apiFetch("/api/uploads/eod-bulk/commit", {
            method: "POST",
            body: {
              eod_date: eodPreview.eod_date,
              original_filename: eodPreview.original_filename,
              file_hash: eodPreview.file_hash,
              overwrite_existing: overwrite,
              rows,
            },
          })
        );
        if (Number(res.total_records) === 0) {
          toast("No EOD rows were saved. Check the selected rows and overwrite settings.", "in");
        } else {
          toast(`Bulk EOD saved: ${res.matched_records}/${res.total_records} matched.`, "ok");
        }
        filterDate = eodPreview.eod_date;
        eodPreview = null;
        activeTab = "eod";
        loadAll();
      } catch (err) {
        toast(err.message, "er");
      }
    });

    container.querySelectorAll(".tab-btn").forEach((b) => {
      b.addEventListener("click", () => {
        activeTab = b.dataset.tab;
        page = 1;
        render();
      });
    });

    bindTabActions();
  }

  function bindTabActions() {
    container.querySelectorAll(".unm-emp-search").forEach((input) => {
      const key = input.dataset.key;
      const select = container.querySelector(`.unm-emp-select[data-key="${key}"]`);
      const hint = container.querySelector(`.unm-hint[data-key="${key}"]`);
      if (!select) return;
      const item = unmatched.find((u) => `${u.record_type}-${u.record_id}` === key);
      const rawName = employeeNameKey(item?.raw_identifier);
      const rawCode = String(item?.raw_code || "").trim().toLowerCase();
      const byName = employees.filter((e) => employeeNameKey(e.full_name) === rawName);
      const byCode = rawCode ? employees.filter((e) => String(e.employee_code || "").trim().toLowerCase() === rawCode) : [];
      if (byCode.length === 1) {
        select.value = String(byCode[0].id);
        if (hint) hint.textContent = `Suggested by employee code ${byCode[0].employee_code}.`;
      } else if (byName.length === 1) {
        select.value = String(byName[0].id);
        if (hint) hint.textContent = `Suggested by exact name match (${byName[0].employee_code}).`;
      } else if (byName.length > 1) {
        if (hint) hint.textContent = `${byName.length} employees share this name - compare code, department or email before matching.`;
      } else if (hint) {
        hint.textContent = "No exact match - search and choose the right person.";
      }

      input.addEventListener("input", () => {
        const q = input.value.trim().toLowerCase();
        const keep = select.value;
        const list = q
          ? employees.filter((e) =>
              `${e.employee_code} ${e.full_name} ${e.email || ""} ${e.department || ""} ${e.designation || ""}`.toLowerCase().includes(q)
            )
          : employees;
        select.innerHTML = `<option value="">Select employee...</option>${employeeOptionsHtml(list, employees)}`;
        if ([...select.options].some((o) => o.value === keep)) select.value = keep;
      });
    });

    container.querySelectorAll(".unm-resolve-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const type = btn.dataset.type;
        const id = Number(btn.dataset.id);
        const key = `${type}-${id}`;
        const empId = container.querySelector(`.unm-emp-select[data-key="${key}"]`)?.value;
        const saveAlias = container.querySelector(`.unm-alias[data-key="${key}"]`)?.checked ?? true;
        if (!empId) {
          toast("Please select an employee first.", "er");
          return;
        }
        try {
          await withLoader(() =>
            apiFetch("/api/uploads/resolve-unmatched", {
              method: "POST",
              body: { record_type: type, record_id: id, employee_id: Number(empId), save_alias: saveAlias },
            })
          );
          toast(saveAlias ? "Record matched and alias saved." : "Record matched.", "ok");
          loadAll();
        } catch (err) {
          toast(err.message, "er");
        }
      });
    });

    container.querySelectorAll(".eod-review-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = eodList.find((x) => x.id === Number(btn.dataset.id));
        if (!item) return;
        openModal(
          `Review EOD – ${item.employee_name || item.raw_author}`,
          `<form id="eod-rev-form" class="form-stack">
            <div class="ev-box"><strong>Completed:</strong><br>${esc(item.completed_tasks)}</div>
            <div class="form-group">
              <label>Review Status</label>
              <select name="review_status">
                <option value="verified" ${item.review_status === "verified" ? "selected" : ""}>Verified</option>
                <option value="flagged" ${item.review_status === "flagged" ? "selected" : ""}>Flagged</option>
                <option value="pending" ${item.review_status === "pending" ? "selected" : ""}>Pending</option>
              </select>
            </div>
            <div class="form-group">
              <label>Reviewer Notes</label>
              <textarea name="reviewer_notes" rows="2">${esc(item.reviewer_notes || "")}</textarea>
            </div>
            <button type="submit" class="btn pri">Save Review</button>
          </form>`
        );
        document.getElementById("eod-rev-form").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const fd = new FormData(ev.target);
          try {
            await withLoader(() =>
              apiFetch(`/api/uploads/eod/${item.id}/review`, {
                method: "PATCH",
                body: { review_status: fd.get("review_status"), reviewer_notes: fd.get("reviewer_notes") || null },
              })
            );
            toast("EOD review saved.", "ok");
            closeModal();
            loadAll();
          } catch (err) {
            toast(err.message, "er");
          }
        });
      });
    });
  }

  await loadAll();
}
