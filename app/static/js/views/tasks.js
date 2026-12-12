import { apiFetch } from "../api.js";
import {
  closeModal,
  emptyState,
  errorState,
  esc,
  isPM,
  isSuperAdmin,
  openModal,
  pager,
  skeletonHtml,
  statusBadge,
  toast,
  todayIso,
} from "../core.js";

export async function renderTasksView(container, { user }) {
  const canManage = isSuperAdmin(user) || isPM(user);
  const canEditStatus = canManage;
  let statusFilter = "";
  let search = "";
  let activeTab = "tasks";
  let tasks = [];
  let blockers = [];
  let employees = [];
  let page = 1;
  let pageSize = 10;

  async function load() {
    container.innerHTML = skeletonHtml(5);
    try {
      const p = new URLSearchParams();
      if (statusFilter) p.set("status_filter", statusFilter);
      if (search) p.set("search", search);
      const [tList, bList, eList] = await Promise.all([
        apiFetch(`/api/tasks?${p.toString()}`),
        apiFetch("/api/blockers"),
        apiFetch("/api/employees"),
      ]);
      tasks = tList;
      blockers = bList;
      employees = eList;
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function openTaskModal(task = null) {
    const isEdit = Boolean(task);
    openModal(
      isEdit ? `Edit Task – ${task.task_code}` : "Create New Task",
      `<form id="task-form" class="form-stack">
        <div class="form-group">
          <label>Task Title *</label>
          <input name="title" required value="${esc(task?.title || "")}" placeholder="Implement sprint deliverable" />
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>Assignee *</label>
            <select name="employee_id" required>
              ${employees.map((e) => `<option value="${e.id}" ${e.id === task?.employee_id ? "selected" : ""}>${esc(e.employee_code)} - ${esc(e.full_name)}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label>Project *</label>
            <input name="project_name" required value="${esc(task?.project_name || "")}" placeholder="Core Platform" />
          </div>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>Sprint</label>
            <input name="sprint_name" value="${esc(task?.sprint_name || "")}" placeholder="Sprint 14" />
          </div>
          <div class="form-group">
            <label>Due Date</label>
            <input name="due_date" type="date" value="${esc(task?.due_date || "")}" />
          </div>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>Priority</label>
            <select name="priority">
              ${["low", "medium", "high", "critical"].map((p) => `<option value="${p}" ${(task?.priority || "medium") === p ? "selected" : ""}>${p}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label>Status</label>
            <select name="status">
              ${["backlog", "in_progress", "in_review", "blocked", "completed", "cancelled"].map((s) => `<option value="${s}" ${(task?.status || "backlog") === s ? "selected" : ""}>${s.replace(/_/g, " ")}</option>`).join("")}
            </select>
          </div>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>Estimated Hours</label>
            <input name="estimated_hours" type="number" step="0.5" min="0" value="${task?.estimated_hours ?? ""}" />
          </div>
          <div class="form-group">
            <label>Actual Hours</label>
            <input name="actual_hours" type="number" step="0.5" min="0" value="${task?.actual_hours ?? ""}" />
          </div>
        </div>
        <div class="form-group">
          <label>Description</label>
          <textarea name="description" rows="2">${esc(task?.description || "")}</textarea>
        </div>
        <button type="submit" class="btn pri">${isEdit ? "Update Task" : "Create Task"}</button>
      </form>`
    );

    document.getElementById("task-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const body = {
        title: fd.get("title").trim(),
        employee_id: Number(fd.get("employee_id")),
        project_name: fd.get("project_name").trim(),
        sprint_name: fd.get("sprint_name").trim() || null,
        due_date: fd.get("due_date") || null,
        priority: fd.get("priority"),
        status: fd.get("status"),
        estimated_hours: fd.get("estimated_hours") ? Number(fd.get("estimated_hours")) : null,
        actual_hours: fd.get("actual_hours") ? Number(fd.get("actual_hours")) : null,
        description: fd.get("description").trim() || null,
      };
      try {
        let res;
        if (isEdit) {
          res = await apiFetch(`/api/tasks/${task.id}`, { method: "PATCH", body });
          toast(res?.queued ? "Task update saved offline and will sync later." : "Task updated.", res?.queued ? "wr" : "ok");
        } else {
          res = await apiFetch("/api/tasks", { method: "POST", body });
          toast(res?.queued ? "Task saved offline and will sync later." : "Task created.", res?.queued ? "wr" : "ok");
        }
        closeModal();
        // Reloading offline would replace the list with an error page.
        if (!res?.queued) load();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  function openBlockerModal() {
    openModal(
      "Log New Blocker",
      `<form id="blk-form" class="form-stack">
        <div class="form-group">
          <label>Blocker Title *</label>
          <input name="title" required placeholder="Third-party sandbox timeout" />
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>Employee</label>
            <select name="employee_id">
              <option value="">Unassigned / Team</option>
              ${employees.map((e) => `<option value="${e.id}">${esc(e.employee_code)} - ${esc(e.full_name)}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label>Severity</label>
            <select name="severity">
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
              <option value="low">Low</option>
            </select>
          </div>
        </div>
        <div class="form-group">
          <label>Description</label>
          <textarea name="description" rows="2" placeholder="Describe root cause & dependency…"></textarea>
        </div>
        <button type="submit" class="btn pri">Create Blocker</button>
      </form>`
    );
    document.getElementById("blk-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        const res = await apiFetch("/api/blockers", {
          method: "POST",
          body: {
            employee_id: fd.get("employee_id") ? Number(fd.get("employee_id")) : null,
            reported_date: todayIso(),
            title: fd.get("title").trim(),
            severity: fd.get("severity"),
            description: fd.get("description").trim() || null,
          },
        });
        toast(res?.queued ? "Blocker saved offline and will sync later." : "Blocker logged.", res?.queued ? "wr" : "ok");
        closeModal();
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  function render() {
    const list = activeTab === "tasks" ? tasks : blockers;
    const slice = list.slice((page - 1) * pageSize, page * pageSize);

    container.innerHTML = `
      <div class="glass fl mb">
        <button type="button" class="tab-btn ${activeTab === "tasks" ? "on" : ""}" id="tab-tasks">Tasks (${tasks.length})</button>
        <button type="button" class="tab-btn ${activeTab === "blockers" ? "on" : ""}" id="tab-blockers">Blockers (${blockers.length})</button>
        <input id="tk-search" type="search" value="${esc(search)}" placeholder="Search code, title, project…" aria-label="Search tasks" />
        <select id="tk-status" aria-label="Status filter">
          <option value="">All Statuses</option>
          ${["backlog", "in_progress", "in_review", "blocked", "completed", "cancelled"].map((s) => `<option value="${s}" ${statusFilter === s ? "selected" : ""}>${s.replace(/_/g, " ")}</option>`).join("")}
        </select>
        <button type="button" class="btn pri btn-sm" id="tk-filter">Filter</button>
        <button type="button" class="btn btn-sm" id="tk-reset">Reset</button>
        <div class="row" style="margin-left:auto;">
          ${canManage ? `<button type="button" class="btn pri btn-sm" id="tk-add">+ New Task</button>` : ""}
          <button type="button" class="btn btn-sm" id="blk-add">+ Log Blocker</button>
        </div>
      </div>

      <div class="glass card-pad">
        <div class="tw">
          ${
            activeTab === "tasks"
              ? slice.length
                ? `<table>
                    <thead>
                      <tr>
                        <th>Code</th>
                        <th>Title &amp; Project</th>
                        <th>Assignee</th>
                        <th>Priority</th>
                        <th>Due Date</th>
                        <th>Status</th>
                        <th>PMO Verify</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      ${slice
                        .map(
                          (t) => `<tr>
                            <td><strong>${esc(t.task_code)}</strong></td>
                            <td><div><strong>${esc(t.title)}</strong></div><small class="mu">${esc(t.project_name)} ${t.sprint_name ? `· ${esc(t.sprint_name)}` : ""}</small></td>
                            <td>${esc(t.employee_name || "-")}</td>
                            <td>${statusBadge(t.priority)}</td>
                            <td>${esc(t.due_date || "-")}</td>
                            <td>${statusBadge(t.status)}</td>
                            <td>${statusBadge(t.verification_status)}</td>
                            <td style="white-space:nowrap;">
                              ${canManage ? `<button type="button" class="btn btn-sm tk-edit" data-id="${t.id}">Edit</button>` : ""}
                              ${!canManage && canEditStatus ? `<button type="button" class="btn btn-sm tk-status" data-id="${t.id}">Update</button>` : ""}
                              ${canManage ? `<button type="button" class="btn pri btn-sm tk-verify" data-id="${t.id}">Verify</button>` : ""}
                            </td>
                          </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table>`
                : emptyState("No tasks match your filters.")
              : slice.length
              ? `<table>
                  <thead><tr><th>Date</th><th>Blocker</th><th>Severity</th><th>Status</th><th>Notes</th><th>Action</th></tr></thead>
                  <tbody>
                    ${slice
                      .map(
                        (b) => `<tr>
                          <td>${esc(b.reported_date)}</td>
                          <td><strong>${esc(b.title)}</strong><br><small class="mu">${esc(b.description || "")}</small></td>
                          <td>${statusBadge(b.severity)}</td>
                          <td>${statusBadge(b.status)}</td>
                          <td><small class="mu">${esc(b.resolution_notes || "-")}</small></td>
                          <td>${canManage && b.status !== "resolved" ? `<button type="button" class="btn pri btn-sm blk-res" data-id="${b.id}">Resolve</button>` : "-"}</td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>`
              : emptyState("No blockers recorded.")
          }
        </div>
        <div id="tk-pg"></div>
      </div>
    `;

    const pgWrap = document.getElementById("tk-pg");
    if (pgWrap && list.length) {
      pgWrap.append(
        pager(list.length, page, pageSize, (p, sz) => {
          page = p;
          pageSize = sz;
          render();
        })
      );
    }

    document.getElementById("tab-tasks").onclick = () => {
      activeTab = "tasks";
      page = 1;
      render();
    };
    document.getElementById("tab-blockers").onclick = () => {
      activeTab = "blockers";
      page = 1;
      render();
    };
    document.getElementById("tk-filter").onclick = () => {
      search = document.getElementById("tk-search").value;
      statusFilter = document.getElementById("tk-status").value;
      page = 1;
      load();
    };
    document.getElementById("tk-reset").onclick = () => {
      search = "";
      statusFilter = "";
      page = 1;
      load();
    };
    document.getElementById("tk-add")?.addEventListener("click", () => {
      if (!employees.length) return toast("Create an employee before assigning tasks.", "er");
      openTaskModal();
    });
    document.getElementById("blk-add").onclick = openBlockerModal;

    container.querySelectorAll(".tk-edit").forEach((btn) => {
      btn.onclick = () => {
        const t = tasks.find((x) => x.id === Number(btn.dataset.id));
        if (t) openTaskModal(t);
      };
    });

    container.querySelectorAll(".tk-status").forEach((btn) => {
      btn.onclick = () => {
        const t = tasks.find((x) => x.id === Number(btn.dataset.id));
        if (!t) return;
        openModal(
          `Update Progress – ${t.task_code}`,
          `<form id="tk-emp-form" class="form-stack">
            <div class="form-group">
              <label>Status</label>
              <select name="status">
                ${["in_progress", "in_review", "blocked", "completed"].map((s) => `<option value="${s}" ${t.status === s ? "selected" : ""}>${s.replace(/_/g, " ")}</option>`).join("")}
              </select>
            </div>
            <div class="form-group">
              <label>Actual Hours</label>
              <input name="actual_hours" type="number" step="0.5" min="0" value="${t.actual_hours ?? ""}" />
            </div>
            <button type="submit" class="btn pri">Save Progress</button>
          </form>`
        );
        document.getElementById("tk-emp-form").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const fd = new FormData(ev.target);
          try {
            const res = await apiFetch(`/api/tasks/${t.id}`, {
              method: "PATCH",
              body: {
                status: fd.get("status"),
                actual_hours: fd.get("actual_hours") ? Number(fd.get("actual_hours")) : null,
              },
            });
            toast(res?.queued ? "Progress saved offline and will sync later." : "Task updated.", res?.queued ? "wr" : "ok");
            closeModal();
            if (!res?.queued) load();
          } catch (err) {
            toast(err.message, "er");
          }
        });
      };
    });

    container.querySelectorAll(".tk-verify").forEach((btn) => {
      btn.onclick = () => {
        const t = tasks.find((x) => x.id === Number(btn.dataset.id));
        if (!t) return;
        openModal(
          `PMO Deliverable Verification – ${t.task_code}`,
          `<form id="tk-ver-form" class="form-stack">
            <div class="ev-box pm-b"><strong>${esc(t.title)}</strong><br><small class="mu">Assignee: ${esc(t.employee_name)} · Status: ${esc(t.status)}</small></div>
            <div class="form-group">
              <label>Verification Decision</label>
              <select name="verification_status">
                <option value="approved" ${t.verification_status === "approved" ? "selected" : ""}>Approved</option>
                <option value="needs_rework" ${t.verification_status === "needs_rework" ? "selected" : ""}>Needs Rework</option>
                <option value="pending" ${t.verification_status === "pending" ? "selected" : ""}>Pending</option>
              </select>
            </div>
            <div class="form-group">
              <label>PMO Notes</label>
              <textarea name="verification_notes" rows="3">${esc(t.verification_notes || "")}</textarea>
            </div>
            <button type="submit" class="btn pri">Submit Verification</button>
          </form>`
        );
        document.getElementById("tk-ver-form").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const fd = new FormData(ev.target);
          try {
            const res = await apiFetch(`/api/tasks/${t.id}/verify`, {
              method: "POST",
              body: {
                verification_status: fd.get("verification_status"),
                verification_notes: fd.get("verification_notes").trim() || null,
              },
            });
            toast(res?.queued ? "Verification saved offline and will sync later." : "Verification recorded.", res?.queued ? "wr" : "ok");
            closeModal();
            if (!res?.queued) load();
          } catch (err) {
            toast(err.message, "er");
          }
        });
      };
    });

    container.querySelectorAll(".blk-res").forEach((btn) => {
      btn.onclick = async () => {
        const id = Number(btn.dataset.id);
        try {
          const res = await apiFetch(`/api/blockers/${id}`, {
            method: "PATCH",
            body: { status: "resolved", resolution_notes: "Resolved via Tasks & Blockers tracker" },
          });
          toast(res?.queued ? "Resolution saved offline and will sync later." : "Blocker resolved.", res?.queued ? "wr" : "ok");
          if (!res?.queued) load();
        } catch (err) {
          toast(err.message, "er");
        }
      };
    });
  }

  await load();
}
