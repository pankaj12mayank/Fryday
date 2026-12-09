import { apiDownload, apiFetch, apiFetchMeta } from "../api.js";
import {
  closeModal,
  confirmBox,
  emptyState,
  errorState,
  esc,
  isHR,
  isSuperAdmin,
  openModal,
  pager,
  skeletonHtml,
  statusBadge,
  toast,
} from "../core.js";

export async function renderEmployeesView(container, { user, navigate }) {
  let employees = [];
  let departments = [];
  let search = "";
  let department = "";
  let statusFilter = "";
  let page = 1;
  let pageSize = 10;
  let totalEmployees = 0;

  const canEdit = isSuperAdmin(user) || isHR(user);

  async function load() {
    container.innerHTML = skeletonHtml(5);
    try {
      const params = new URLSearchParams();
      if (search) params.set("search", search);
      if (department) params.set("department", department);
      if (statusFilter) params.set("status_filter", statusFilter);
      params.set("limit", String(pageSize));
      params.set("offset", String((page - 1) * pageSize));

      const [empRes, depts] = await Promise.all([
        apiFetchMeta(`/api/employees?${params.toString()}`),
        apiFetch("/api/employees/departments"),
      ]);
      employees = empRes.data;
      totalEmployees = empRes.total ?? employees.length;
      if (!employees.length && page > 1 && totalEmployees > 0) {
        page = 1;
        return load();
      }
      departments = depts;
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function openEmployeeModal(emp = null) {
    const isEdit = Boolean(emp);
    openModal(
      isEdit ? `Edit Employee – ${emp.employee_code}` : "Add New Employee",
      `<form id="emp-form" class="form-stack">
        <div class="form-row">
          <div class="form-group">
            <label>Employee Code *</label>
            <input name="employee_code" required value="${esc(emp?.employee_code || "")}" placeholder="FR-201" />
          </div>
          <div class="form-group">
            <label>Full Name *</label>
            <input name="full_name" required value="${esc(emp?.full_name || "")}" placeholder="Full Name" />
          </div>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>Work Email *</label>
            <input name="email" type="email" required value="${esc(emp?.email || "")}" placeholder="name@company.com" />
          </div>
          <div class="form-group">
            <label>Department *</label>
            <input name="department" required value="${esc(emp?.department || "")}" placeholder="Engineering" />
          </div>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>Designation *</label>
            <input name="designation" required value="${esc(emp?.designation || "")}" placeholder="Senior Developer" />
          </div>
          <div class="form-group">
            <label>Team Name</label>
            <input name="team_name" value="${esc(emp?.team_name || "")}" placeholder="Core Platform" />
          </div>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>Status</label>
            <select name="status">
              <option value="active" ${emp?.status === "active" ? "selected" : ""}>Active</option>
              <option value="on_leave" ${emp?.status === "on_leave" ? "selected" : ""}>On Leave</option>
              <option value="inactive" ${emp?.status === "inactive" ? "selected" : ""}>Inactive</option>
            </select>
          </div>
          <div class="form-group">
            <label>Joining Date</label>
            <input name="joining_date" type="date" value="${esc(emp?.joining_date || "")}" />
          </div>
        </div>
        <div class="form-group">
          <label>Name Matching Aliases (comma-separated, used for Scrum/EOD auto-matching)</label>
          <input name="aliases" value="${esc((emp?.aliases || []).join(", "))}" placeholder="e.g., Rahul, R. Sharma" />
        </div>
        <button type="submit" class="btn pri">${isEdit ? "Save Changes" : "Create Employee"}</button>
      </form>`
    );

    document.getElementById("emp-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const body = {
        employee_code: fd.get("employee_code").trim(),
        full_name: fd.get("full_name").trim(),
        email: fd.get("email").trim(),
        department: fd.get("department").trim(),
        designation: fd.get("designation").trim(),
        team_name: fd.get("team_name").trim() || null,
        status: fd.get("status"),
        joining_date: fd.get("joining_date") || null,
        aliases: fd
          .get("aliases")
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean),
      };
      try {
        if (isEdit) {
          await apiFetch(`/api/employees/${emp.id}`, { method: "PATCH", body });
          toast("Employee updated.", "ok");
        } else {
          await apiFetch("/api/employees", { method: "POST", body });
          toast("Employee added to directory.", "ok");
        }
        closeModal();
        page = 1;
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  function openImportModal() {
    openModal(
      "Bulk Import Employees (Excel)",
      `<div class="form-stack">
        <div class="alert">Upload an <code>.xlsx</code> workbook using the Fryday Employee template. Existing employee codes/emails update cleanly.</div>
        <div>
          <button type="button" class="btn btn-sm" id="imp-dl-tpl">Download Blank Template (.xlsx)</button>
        </div>
        <form id="emp-import-form" class="form-stack">
          <div class="form-group">
            <label>Select Excel File (.xlsx)</label>
            <input type="file" name="file" accept=".xlsx,.xls" required />
          </div>
          <button type="submit" class="btn pri">Import Employees</button>
        </form>
      </div>`
    );

    document.getElementById("imp-dl-tpl").onclick = () => {
      apiDownload("/api/employees/template/download", "fryday_employee_template.xlsx").catch((e) => toast(e.message, "er"));
    };

    document.getElementById("emp-import-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        const res = await apiFetch("/api/employees/import", { method: "POST", body: fd });
        toast(`Imported: ${res.created} created, ${res.updated} updated.`, "ok");
        closeModal();
        page = 1;
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  function render() {
    const slice = employees;

    container.innerHTML = `
      <div class="glass fl mb">
        <input id="emp-search" type="search" value="${esc(search)}" placeholder="Search code, name, email…" aria-label="Search employees" />
        <select id="emp-dept" aria-label="Filter department">
          <option value="">All Departments</option>
          ${departments.map((d) => `<option value="${esc(d)}" ${d === department ? "selected" : ""}>${esc(d)}</option>`).join("")}
        </select>
        <select id="emp-status" aria-label="Filter status">
          <option value="">All Statuses</option>
          <option value="active" ${statusFilter === "active" ? "selected" : ""}>Active</option>
          <option value="on_leave" ${statusFilter === "on_leave" ? "selected" : ""}>On Leave</option>
          <option value="inactive" ${statusFilter === "inactive" ? "selected" : ""}>Inactive</option>
        </select>
        <button type="button" class="btn pri btn-sm" id="emp-filter-btn">Filter</button>
        <button type="button" class="btn btn-sm" id="emp-reset-btn">Reset</button>
        <div class="row" style="margin-left:auto;">
          ${canEdit ? `<button type="button" class="btn btn-sm" id="emp-import-btn">Bulk Import Excel</button>` : ""}
          ${canEdit ? `<button type="button" class="btn pri btn-sm" id="emp-add-btn">+ Add Employee</button>` : ""}
        </div>
      </div>

      <div class="glass card-pad">
        <h3>Employee Directory (${totalEmployees})</h3>
        <div class="tw">
          ${
            slice.length
              ? `<table>
                  <thead>
                    <tr>
                      <th>Code</th>
                      <th>Full Name</th>
                      <th>Department</th>
                      <th>Designation</th>
                      <th>Team</th>
                      <th>Aliases</th>
                      <th>Status</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${slice
                      .map(
                        (e) => `<tr>
                          <td><strong>${esc(e.employee_code)}</strong></td>
                          <td><div><strong>${esc(e.full_name)}</strong></div><small class="mu">${esc(e.email)}</small></td>
                          <td>${esc(e.department)}</td>
                          <td>${esc(e.designation)}</td>
                          <td>${esc(e.team_name || "-")}</td>
                          <td><small class="mu">${esc((e.aliases || []).join(", ") || "-")}</small></td>
                          <td>${statusBadge(e.status)}</td>
                          <td style="white-space:nowrap;">
                            <button type="button" class="btn btn-sm emp-360" data-id="${e.id}">360°</button>
                            ${canEdit ? `<button type="button" class="btn btn-sm emp-edit" data-id="${e.id}">Edit</button>` : ""}
                            ${canEdit ? `<button type="button" class="btn dg btn-sm emp-del" data-id="${e.id}">Delete</button>` : ""}
                          </td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>`
              : emptyState("No employees found. Add employees manually or import from Excel.")
          }
        </div>
        <div id="emp-pg"></div>
      </div>
    `;

    const pgWrap = document.getElementById("emp-pg");
    if (pgWrap && totalEmployees) {
      pgWrap.append(
        pager(totalEmployees, page, pageSize, (p, sz) => {
          page = p;
          pageSize = sz;
          load();
        })
      );
    }

    document.getElementById("emp-filter-btn").onclick = () => {
      search = document.getElementById("emp-search").value;
      department = document.getElementById("emp-dept").value;
      statusFilter = document.getElementById("emp-status").value;
      page = 1;
      load();
    };
    document.getElementById("emp-reset-btn").onclick = () => {
      search = "";
      department = "";
      statusFilter = "";
      page = 1;
      load();
    };
    document.getElementById("emp-add-btn")?.addEventListener("click", () => openEmployeeModal());
    document.getElementById("emp-import-btn")?.addEventListener("click", openImportModal);

    container.querySelectorAll(".emp-360").forEach((btn) => {
      btn.onclick = () => navigate("employee_dashboard", { employeeId: Number(btn.dataset.id) });
    });
    container.querySelectorAll(".emp-edit").forEach((btn) => {
      btn.onclick = () => {
        const emp = employees.find((x) => x.id === Number(btn.dataset.id));
        if (emp) openEmployeeModal(emp);
      };
    });
    container.querySelectorAll(".emp-del").forEach((btn) => {
      btn.onclick = () => {
        const id = Number(btn.dataset.id);
        confirmBox(
          "Delete Employee?",
          "This permanently deletes the employee directory record and associated metrics.",
          async () => {
            try {
              await apiFetch(`/api/employees/${id}`, { method: "DELETE" });
              toast("Employee deleted.", "ok");
              load();
            } catch (err) {
              toast(err.message, "er");
            }
          },
          true
        );
      };
    });
  }

  await load();
}
