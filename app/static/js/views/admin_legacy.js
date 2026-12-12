import { apiDownload, apiFetch, apiFetchMeta } from "../api.js";
import {
  closeModal,
  confirmBox,
  countUp,
  emptyState,
  errorState,
  esc,
  isSuperAdmin,
  openModal,
  pager,
  skeletonHtml,
  statusBadge,
  tilt,
  withLoader,
  toast,
} from "../core.js";

/* ================= 1. USERS & SESSIONS ================= */
export async function renderUsersView(container, { user }) {
  let users = [];
  let employees = [];
  let sessions = [];
  let totalUsers = 0;
  let userPage = 1;
  let userSize = 10;
  let sessPage = 1;
  let sessSize = 10;

  const canManageUsers = isSuperAdmin(user) || user.role === "project_manager";

  async function load() {
    container.innerHTML = skeletonHtml(5);
    try {
      const userParams = new URLSearchParams({
        limit: String(userSize),
        offset: String((userPage - 1) * userSize),
      });
      const [userRes, empList, sessList] = await Promise.all([
        apiFetchMeta(`/api/users?${userParams.toString()}`),
        apiFetch("/api/employees?limit=1000"),
        apiFetch("/api/auth/sessions"),
      ]);
      users = userRes.data;
      totalUsers = userRes.total ?? users.length;
      employees = empList;
      sessions = sessList;
      if (!users.length && userPage > 1 && totalUsers > 0) {
        userPage = 1;
        return load();
      }
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function openUserModal(target = null) {
    const isEdit = Boolean(target);
    openModal(
      isEdit ? `Edit User – ${target.email}` : "Create System User",
      `<form id="usr-form" class="form-stack">
        ${
          !isEdit
            ? `<div class="form-group"><label>Email *</label><input name="email" type="email" required placeholder="user@company.com" /></div>`
            : ""
        }
        <div class="form-row">
          <div class="form-group"><label>Full Name *</label><input name="full_name" required value="${esc(target?.full_name || "")}" /></div>
          <div class="form-group">
            <label>Role *</label>
            <select name="role">
              ${[
                ["super_admin", "Super Admin"],
                ["project_manager", "PMO / Project Manager"],
                ["hr", "HR"],
                ["employee", "Employee"],
              ]
                .map(([val, lbl]) => `<option value="${val}" ${(target?.role || "hr") === val ? "selected" : ""}>${lbl}</option>`)
                .join("")}
            </select>
          </div>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>${isEdit ? "New Password (leave blank to keep)" : "Initial Password (min 8 chars, upper/lower/digit) *"}</label>
            <input name="password" type="password" ${isEdit ? "" : "required"} minlength="8" />
          </div>
          <div class="form-group">
            <label>Link to Employee Profile</label>
            <select name="employee_id">
              <option value="0">Unlinked</option>
              ${employees.map((e) => `<option value="${e.id}" ${target?.employee_id === e.id ? "selected" : ""}>${esc(e.employee_code)} - ${esc(e.full_name)}</option>`).join("")}
            </select>
          </div>
        </div>
        ${
          isEdit
            ? `<label class="row" style="font-size:13px;"><input type="checkbox" name="is_active" ${target.is_active ? "checked" : ""} /> Account Active</label>`
            : ""
        }
        <button type="submit" class="btn pri">${isEdit ? "Update User" : "Create User"}</button>
      </form>`
    );

    document.getElementById("usr-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const empId = Number(fd.get("employee_id"));
      try {
        await withLoader(async () => {
          if (isEdit) {
            const body = {
              full_name: fd.get("full_name").trim(),
              role: fd.get("role"),
              is_active: Boolean(fd.get("is_active")),
              employee_id: empId,
            };
            if (fd.get("password")) body.password = fd.get("password");
            await apiFetch(`/api/users/${target.id}`, { method: "PATCH", body });
            toast("User updated.", "ok");
          } else {
            await apiFetch("/api/users", {
              method: "POST",
              body: {
                email: fd.get("email").trim(),
                full_name: fd.get("full_name").trim(),
                role: fd.get("role"),
                password: fd.get("password"),
                employee_id: empId > 0 ? empId : null,
              },
            });
            toast("User created.", "ok");
          }
        });
        closeModal();
        userPage = 1;
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  function openInviteModal() {
    openModal(
      "Invite Team Member",
      `<form id="invite-form" class="form-stack">
        <p class="mu" style="margin:0;font-size:13px">
          A one-time temporary password is generated. Share it privately &mdash; the member sets
          their own password on first sign-in.
        </p>
        <div class="form-row">
          <div class="form-group"><label>Full Name *</label><input name="full_name" required minlength="2" placeholder="Team member name" /></div>
          <div class="form-group"><label>Work Email *</label><input name="email" type="email" required placeholder="member@company.com" /></div>
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>Role *</label>
            <select name="role">
              <option value="employee">Employee</option>
              <option value="hr">HR</option>
              <option value="project_manager">PMO / Project Manager</option>
              ${isSuperAdmin(user) ? '<option value="super_admin">Super Admin</option>' : ""}
            </select>
          </div>
          <div class="form-group">
            <label>Link to Employee Profile</label>
            <select name="employee_id">
              <option value="0">Unlinked</option>
              ${employees.map((e) => `<option value="${e.id}">${esc(e.employee_code)} - ${esc(e.full_name)}</option>`).join("")}
            </select>
          </div>
        </div>
        <button type="submit" class="btn pri">Create invitation</button>
      </form>`
    );

    document.getElementById("invite-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const empId = Number(fd.get("employee_id"));
      try {
        const res = await withLoader(() =>
          apiFetch("/api/users/invite", {
            method: "POST",
            body: {
              email: fd.get("email").trim(),
              full_name: fd.get("full_name").trim(),
              role: fd.get("role"),
              employee_id: empId > 0 ? empId : null,
            },
          })
        );
        closeModal();
        const joinLink = `${window.location.origin}${res.join_url}`;
        const isLocalAddress = ["localhost", "127.0.0.1"].includes(window.location.hostname);
        const expires = new Date(res.expires_at).toLocaleDateString();
        openModal(
          "Invitation created",
          `<div class="form-stack">
            <p class="mu" style="margin:0;font-size:13px">
              Account for <strong>${esc(res.user.email)}</strong> (${esc(res.user.role)}) is ready.
              Share this one-time link privately &mdash; the member sets their own password when they open it.
            </p>
            <div class="form-group">
              <label>Join link (expires ${esc(expires)})</label>
              <input id="invite-link" readonly value="${esc(joinLink)}" />
            </div>
            ${
              isLocalAddress
                ? `<p class="mu" style="margin:0;font-size:12px">This link uses <b>localhost</b>, which only works on this computer. Open Fryday with your team address (LAN IP or domain) before copying the link.</p>`
                : ""
            }
            <button type="button" class="btn pri" id="invite-copy">Copy link</button>
          </div>`
        );
        document.getElementById("invite-copy").onclick = async () => {
          try {
            await navigator.clipboard.writeText(joinLink);
            toast("Join link copied.", "ok");
          } catch {
            toast("Copy failed. Select the link and copy it manually.", "er");
          }
        };
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });
  }

  function render() {
    const userSlice = users;

    const sTotal = Math.max(1, Math.ceil(sessions.length / sessSize));
    if (sessPage > sTotal) sessPage = sTotal;
    const sessSlice = sessions.slice((sessPage - 1) * sessSize, sessPage * sessSize);

    container.innerHTML = `
      <div class="glass fl mb" style="justify-content:space-between;">
        <div>
          <strong>User &amp; RBAC Account Management</strong>
          <div class="mu" style="font-size:12px;">Roles: Super Admin (single), PMO/Project Manager, HR, Employee. PMs cannot manage Super Admin.</div>
        </div>
        <div class="row">
          ${canManageUsers ? `<button type="button" class="btn pri btn-sm" id="usr-add">+ Add User</button>
          <button type="button" class="btn btn-sm" id="usr-invite">Invite Member</button>` : ""}
        </div>
      </div>

      <div class="glass card-pad mb">
        <div class="card-hd">
          <h3>System Accounts (${totalUsers})</h3>
          <span class="tag ne">${canManageUsers ? "Full RBAC" : "View Only"}</span>
        </div>
        <div class="tw">
          <table>
            <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Linked Employee</th><th>Status</th><th>Last Login</th><th>Action</th></tr></thead>
            <tbody>
              ${userSlice
                .map(
                  (u) => `<tr>
                    <td><strong>${esc(u.full_name)}</strong></td>
                    <td>${esc(u.email)}</td>
                    <td><span class="tag">${esc(u.role)}</span></td>
                    <td>${u.employee_id ? `#${u.employee_id}` : "-"}</td>
                    <td>
                      <span class="tag ${u.is_active ? "ok" : "er"} usr-status" data-uid="${u.id}" style="cursor:pointer" title="${u.is_active ? "Click to deactivate this account" : "Click to activate this account"}">${esc(u.is_active ? "Active" : "Inactive")}</span>
                      ${u.must_change_password ? `<span class="tag" title="Signed in with a temporary password">Password pending</span>` : ""}
                    </td>
                    <td><span class="mu" style="font-size:12px">${u.last_login_at ? esc(u.last_login_at.slice(0, 19).replace("T", " ")) : "Never"}</span></td>
                    <td>
                      <div class="actions">
                        ${
                          canManageUsers
                            ? `<button type="button" class="btn btn-sm usr-edit" data-id="${u.id}">Edit</button>
                               <button type="button" class="btn dg btn-sm usr-del" data-id="${u.id}">Delete</button>`
                            : "-"
                        }
                      </div>
                    </td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
        <div id="usr-pager"></div>
      </div>

      <div class="glass card-pad">
        <div class="card-hd">
          <h3>Active &amp; Recent Login Sessions (${sessions.length})</h3>
          <span class="tag ok">Server-tracked JWT with instant revocation</span>
        </div>
        <div class="tw">
          ${
            sessSlice.length
              ? `<table>
                  <thead><tr><th>User</th><th>Role</th><th>IP Address</th><th>Status</th><th>Last Seen</th><th>Action</th></tr></thead>
                  <tbody>
                    ${sessSlice
                      .map(
                        (s) => `<tr>
                          <td><strong>${esc(s.user_email || `#${s.user_id}`)}</strong> ${s.is_current ? `<span class="tag ok">Current</span>` : ""}</td>
                          <td><span class="tag ne">${esc(s.user_role || "-")}</span></td>
                          <td><span style="font-size:12.5px">${esc(s.ip_address || "-")}</span></td>
                          <td>${statusBadge(s.is_revoked ? "inactive" : "active")}</td>
                          <td><span class="mu" style="font-size:12px">${esc(s.last_seen_at.slice(0, 19).replace("T", " "))}</span></td>
                          <td>
                            ${
                              !s.is_revoked && (canManageUsers || s.user_id === user.id)
                                ? `<button type="button" class="btn dg btn-sm sess-revoke" data-jti="${esc(s.jti)}" data-email="${esc(s.user_email || "")}">Revoke</button>`
                                : "-"
                            }
                          </td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>`
              : emptyState("No recorded sessions yet.")
          }
        </div>
        <div id="sess-pager"></div>
      </div>
    `;

    if (totalUsers) {
      document.getElementById("usr-pager")?.append(
        pager(totalUsers, userPage, userSize, (p, s) => {
          userPage = p;
          userSize = s;
          load();
        })
      );
    }
    if (sessions.length) {
      document.getElementById("sess-pager")?.append(
        pager(sessions.length, sessPage, sessSize, (p, s) => {
          sessPage = p;
          sessSize = s;
          render();
        })
      );
    }

    document.getElementById("usr-add")?.addEventListener("click", () => openUserModal());
    document.getElementById("usr-invite")?.addEventListener("click", openInviteModal);
    container.querySelectorAll(".usr-edit").forEach((btn) => {
      btn.addEventListener("click", () => {
        const u = users.find((x) => x.id === Number(btn.dataset.id));
        if (u) openUserModal(u);
      });
    });
    container.querySelectorAll(".usr-status").forEach((el) => {
      el.addEventListener("click", async () => {
        const id = Number(el.dataset.uid);
        const target = users.find((x) => x.id === id);
        if (!target) return;
        if (id === user.id) {
          toast("You cannot deactivate your own account.", "er");
          return;
        }
        if (target.role === "super_admin") {
          toast("The Super Admin account cannot be deactivated from the UI.", "er");
          return;
        }
        const next = !target.is_active;
        try {
          await withLoader(async () => {
            await apiFetch(`/api/users/${id}`, {
              method: "PATCH",
              body: { full_name: target.full_name, role: target.role, is_active: next, employee_id: target.employee_id ?? null },
            });
          });
          toast(next ? "Account activated." : "Account deactivated.", "ok");
          load();
        } catch (err) {
          toast(err.message, "er");
        }
      });
    });
    container.querySelectorAll(".usr-del").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = Number(btn.dataset.id);
        const u = users.find((x) => x.id === id);
        confirmBox(
          "Delete User?",
          `Permanently delete the account ${u ? u.email : id}? Related sessions/employee links will be cleaned up. This action cannot be undone.`,
          async () => {
            try {
              await withLoader(async () => {
                await apiFetch(`/api/users/${id}`, { method: "DELETE" });
              });
              toast("User deleted.", "ok");
              load();
            } catch (err) {
              toast(err.message, "er");
            }
          },
          true
        );
      });
    });
    container.querySelectorAll(".sess-revoke").forEach((btn) => {
      btn.addEventListener("click", () => {
        const jti = btn.dataset.jti;
        const email = btn.dataset.email || "this session";
        confirmBox(
          "Revoke Active Session?",
          `Immediately terminate JWT access for ${email}? The user will have to sign in again.`,
          async () => {
            try {
              await withLoader(() => apiFetch(`/api/auth/sessions/${encodeURIComponent(jti)}`, { method: "DELETE" }));
              toast("Session revoked.", "ok");
              load();
            } catch (err) {
              toast(err.message, "er");
            }
          },
          true
        );
      });
    });

    tilt(container);
    countUp(container);
  }

  await load();
}

/* ================= 2. ACTIVITY & LOGS (unified) ================= */
export async function renderAuditLogsView(container, { user } = {}) {
  const canClear = isSuperAdmin(user);
  let category = "all";
  let severity = "";
  let logs = [];
  let total = 0;
  let counts = { all: 0, audit: 0, security: 0, session: 0, error: 0 };
  let page = 1;
  let pageSize = 20;
  let selected = new Set();

  const categoryTabs = [
    ["all", "All activity"],
    ["audit", "Audit trail"],
    ["security", "Security"],
    ["session", "Sessions"],
    ["error", "Errors"],
  ];

  async function load() {
    container.innerHTML = skeletonHtml(5);
    try {
      const p = new URLSearchParams({
        category,
        limit: String(pageSize),
        offset: String((page - 1) * pageSize),
      });
      if (severity) p.set("severity", severity);
      const res = await apiFetch(`/api/system/logs?${p.toString()}`);
      logs = res.items || [];
      total = res.total || 0;
      counts = res.counts || counts;
      selected = new Set();
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function selectedIds() {
    return [...selected];
  }

  function render() {
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    if (page > totalPages) page = totalPages;
    const clearable = [...selected].length;
    container.innerHTML = `
      <div class="glass card-pad mb">
        <div class="card-hd">
          <div>
            <h3 style="margin:0;">Activity &amp; Logs</h3>
            <div class="mu" style="font-size:12.5px">Sessions, security events, approvals, uploads, configuration changes and fatal errors — one traceable timeline.</div>
          </div>
          <div class="btn-group">
            <button type="button" class="btn btn-sm" id="log-refresh">Refresh</button>
            ${
              canClear
                ? `<button type="button" class="btn dg btn-sm" id="log-clear" ${clearable ? "" : "disabled"}>Clear selected (${clearable})</button>`
                : ""
            }
          </div>
        </div>

        <div class="tabs mb" role="tablist">
          ${categoryTabs
            .map(
              ([id, label]) =>
                `<button type="button" class="tab-btn ${category === id ? "on" : ""}" role="tab" aria-selected="${category === id}" data-log-cat="${id}">${label} (${counts[id] ?? 0})</button>`
            )
            .join("")}
        </div>

        <div class="fl mb">
          <select id="log-severity" aria-label="Filter severity">
            <option value="">All severities</option>
            <option value="info" ${severity === "info" ? "selected" : ""}>Info</option>
            <option value="warning" ${severity === "warning" ? "selected" : ""}>Warning</option>
            <option value="error" ${severity === "error" ? "selected" : ""}>Error / fatal</option>
            <option value="muted" ${severity === "muted" ? "selected" : ""}>Archived</option>
          </select>
          <span class="tag ne">${total} matching event${total === 1 ? "" : "s"}</span>
          <span class="mu" style="font-size:12px">Fatal errors are captured automatically with a request ID.</span>
        </div>

        <div class="tw">
          ${
            logs.length
              ? `<table>
                  <thead>
                    <tr>
                      <th style="width:34px;"><input type="checkbox" id="log-select-page" aria-label="Select clearable rows on this page" /></th>
                      <th>Time</th>
                      <th>Source</th>
                      <th>Actor</th>
                      <th>Action</th>
                      <th>Entity</th>
                      <th>Details</th>
                      <th>IP</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${logs
                      .map((log) => {
                        const isSession = log.category === "session";
                        const activeSession = isSession && log.status === "active";
                        const canSelect = !activeSession;
                        const catClass = log.category === "error" ? "er" : log.category === "security" ? "wr" : log.category === "session" ? "ok" : "ne";
                        return `<tr>
                          <td><input type="checkbox" class="log-pick" value="${esc(log.id)}" ${selected.has(log.id) ? "checked" : ""} ${canSelect ? "" : "disabled title=\"Active sessions cannot be cleared — revoke first\""} /></td>
                          <td><span style="font-size:12px;white-space:nowrap">${esc((log.timestamp || "").slice(0, 19).replace("T", " "))}</span></td>
                          <td><span class="tag ${catClass}">${esc(log.category)}</span></td>
                          <td><strong>${esc(log.actor)}</strong><br><span class="mu" style="font-size:11.5px">${esc(log.role)}</span></td>
                          <td><strong>${esc(log.action)}</strong></td>
                          <td><span class="mu" style="font-size:12px">${esc(log.entity || "-")}</span></td>
                          <td><span class="mu" style="font-size:11.8px">${esc(JSON.stringify(log.details || {}))}</span></td>
                          <td><span style="font-size:12px">${esc(log.ip_address || "-")}</span></td>
                        </tr>`;
                      })
                      .join("")}
                  </tbody>
                </table>`
              : emptyState("No activity matched these filters.")
          }
        </div>
        <div id="log-pager"></div>
      </div>
    `;

    if (total) {
      document.getElementById("log-pager")?.append(
        pager(total, page, pageSize, (nextP, nextSz) => {
          page = nextP;
          pageSize = nextSz;
          load();
        })
      );
    }

    container.querySelectorAll(".tab-btn[data-log-cat]").forEach((btn) => {
      btn.addEventListener("click", () => {
        category = btn.dataset.logCat;
        page = 1;
        load();
      });
    });
    document.getElementById("log-severity")?.addEventListener("change", (ev) => {
      severity = ev.target.value;
      page = 1;
      load();
    });
    document.getElementById("log-refresh")?.addEventListener("click", load);

    const selectPage = document.getElementById("log-select-page");
    const picks = [...container.querySelectorAll(".log-pick:not(:disabled)")];
    if (selectPage) {
      selectPage.checked = picks.length > 0 && picks.every((box) => selected.has(box.value));
      selectPage.addEventListener("change", () => {
        selected.clear();
        if (selectPage.checked) picks.forEach((box) => selected.add(box.value));
        render();
      });
    }
    container.querySelectorAll(".log-pick:not(:disabled)").forEach((box) => {
      box.addEventListener("change", () => {
        if (box.checked) selected.add(box.value);
        else selected.delete(box.value);
        const clearBtn = document.getElementById("log-clear");
        if (clearBtn) {
          clearBtn.disabled = selected.size === 0;
          clearBtn.textContent = `Clear selected (${selected.size})`;
        }
        if (selectPage) selectPage.checked = picks.length > 0 && picks.every((pick) => selected.has(pick.value));
      });
    });

    document.getElementById("log-clear")?.addEventListener("click", () => {
      const ids = selectedIds();
      if (!ids.length) return;
      confirmBox(
        "Clear selected logs?",
        `Delete ${ids.length} selected log entr${ids.length === 1 ? "y" : "ies"}? Active sessions are protected and will not be removed. This cannot be undone.`,
        async () => {
          try {
            const res = await withLoader(() =>
              apiFetch("/api/system/logs/clear", { method: "POST", body: { ids, scope: "all" } })
            );
            toast(`${res.deleted} log entr${res.deleted === 1 ? "y" : "ies"} cleared.`, "ok");
            load();
          } catch (err) {
            toast(err.message, "er");
          }
        },
        true
      );
    });
  }

  await load();
}

/* ================= 3. BACKUP & RESTORE ================= */
export async function renderBackupsView(container, { user }) {
  if (!isSuperAdmin(user)) {
    container.innerHTML = `<div class="alert alert-er">Backup &amp; Restore is restricted to Super Admin accounts.</div>`;
    return;
  }

  let backups = [];
  let page = 1;
  let pageSize = 10;

  async function load() {
    container.innerHTML = skeletonHtml(4);
    try {
      backups = await apiFetch("/api/backups");
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function render() {
    const totalPages = Math.max(1, Math.ceil(backups.length / pageSize));
    if (page > totalPages) page = totalPages;
    const slice = backups.slice((page - 1) * pageSize, page * pageSize);

    container.innerHTML = `
      <div class="glass card-pad mb">
        <div class="card-hd">
          <div>
            <h3>Database Backups &amp; SHA-256 Verified Snapshots</h3>
            <div class="mu" style="font-size:12.5px">Atomic archive export across all tables, evaluations &amp; upload batches</div>
          </div>
          <button type="button" class="btn pri" id="bk-create">Create Database Backup</button>
        </div>
        <div class="tw">
          ${
            slice.length
              ? `<table>
                  <thead><tr><th>Archive</th><th>Tables</th><th>Rows</th><th>Size</th><th>Created</th><th>Action</th></tr></thead>
                  <tbody>
                    ${slice
                      .map(
                        (b) => `<tr>
                          <td><code>${esc(b.filename)}</code></td>
                          <td>${b.table_count ?? "-"}</td>
                          <td>${b.total_rows ?? "-"}</td>
                          <td>${Math.max(1, Math.round((b.size_bytes || 0) / 1024))} KB</td>
                          <td><span class="mu" style="font-size:12px">${esc((b.created_at || "").slice(0, 19).replace("T", " "))}</span></td>
                          <td>
                            <div class="actions">
                              <button type="button" class="btn btn-sm bk-dl" data-fn="${esc(b.filename)}">Download .zip</button>
                              <button type="button" class="btn dg btn-sm bk-restore" data-fn="${esc(b.filename)}">Restore</button>
                              <button type="button" class="btn dg btn-sm bk-delete" data-fn="${esc(b.filename)}">Delete</button>
                            </div>
                          </td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>`
              : emptyState(`No backups created yet. Click "Create Database Backup" to export a verified archive.`)
          }
        </div>
        <div id="bk-pager"></div>
      </div>
    `;

    if (backups.length) {
      document.getElementById("bk-pager")?.append(
        pager(backups.length, page, pageSize, (p, s) => {
          page = p;
          pageSize = s;
          render();
        })
      );
    }

    document.getElementById("bk-create")?.addEventListener("click", async () => {
      try {
        const res = await withLoader(() => apiFetch("/api/backups", { method: "POST" }));
        toast(`Backup created: ${res.filename} (${res.total_rows} rows)`, "ok");
        load();
      } catch (err) {
        toast(err.message, "er");
      }
    });

    container.querySelectorAll(".bk-dl").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await withLoader(() => apiDownload(`/api/backups/${encodeURIComponent(btn.dataset.fn)}/download`, btn.dataset.fn));
        } catch (err) {
          toast(err.message, "er");
        }
      });
    });

    container.querySelectorAll(".bk-restore").forEach((btn) => {
      btn.addEventListener("click", () => {
        const fn = btn.dataset.fn;
        confirmBox(
          "Restore Database Snapshot?",
          `Restore entire database from ${fn}? Current uncommitted changes after this snapshot will be replaced atomically.`,
          async () => {
            try {
              const res = await withLoader(() => apiFetch(`/api/backups/${encodeURIComponent(fn)}/restore`, { method: "POST" }));
              toast(`Restored ${res.restored_rows} rows across ${res.restored_tables} tables.`, "ok");
              load();
            } catch (err) {
              toast(err.message, "er");
            }
          },
          true
        );
      });
    });

    container.querySelectorAll(".bk-delete").forEach((btn) => {
      btn.addEventListener("click", () => {
        const fn = btn.dataset.fn;
        confirmBox(
          "Delete this backup?",
          `Permanently delete ${fn}? This removes the archive from local backup storage and cannot be undone.`,
          async () => {
            try {
              await withLoader(() => apiFetch(`/api/backups/${encodeURIComponent(fn)}`, { method: "DELETE" }));
              toast("Backup deleted.", "ok");
              load();
            } catch (err) {
              toast(err.message, "er");
            }
          },
          true
        );
      });
    });

    tilt(container);
    countUp(container);
  }

  await load();
}

/* ================= 6. MCP CONFIG ================= */
export async function renderMcpView(container, { user }) {
  let tokens = [];
  let tools = [];
  let users = [];

  async function load() {
    container.innerHTML = skeletonHtml(4);
    try {
      const calls = [apiFetch("/api/mcp/tools").catch(() => ({ tools: [] }))];
      if (isSuperAdmin(user) || user.role === "project_manager") {
        calls.push(apiFetch("/api/mcp/tokens").catch(() => []));
        calls.push(apiFetch("/api/users").catch(() => []));
      }
      const [toolsRes, tokRes, usersRes] = await Promise.all(calls);
      tools = toolsRes?.tools || toolsRes || [];
      tokens = Array.isArray(tokRes) ? tokRes : [];
      users = Array.isArray(usersRes) ? usersRes : [];
      render();
    } catch (err) {
      toast(err.message, "er");
      container.innerHTML = errorState(err.message);
    }
  }

  function render() {
    const canManage = isSuperAdmin(user) || user.role === "project_manager";
    const tokenRows = tokens.map((t) => `<tr>
      <td><strong>${esc(t.name)}</strong><div class="mu" style="font-size:12px">${esc(t.description || "")}</div></td>
      <td><code>${esc(t.token_prefix)}...</code></td>
      <td>#${esc(t.user_id)}</td>
      <td>${t.is_active ? '<span class="tag ok">Active</span>' : '<span class="tag er">Revoked</span>'}</td>
      <td>${esc(t.rate_limit_per_minute || 30)}/min</td>
      <td><span class="mu" style="font-size:12px">${esc((t.last_used_at || t.created_at || "").slice(0,19).replace("T"," "))}</span></td>
      <td>
        <div class="actions">
          ${t.is_active && canManage ? `<button type="button" class="btn btn-sm mcp-revoke" data-id="${t.id}">Revoke</button>` : ""}
          ${canManage ? `<button type="button" class="btn dg btn-sm mcp-delete" data-id="${t.id}" data-name="${esc(t.name)}">Delete</button>` : "-"}
        </div>
      </td>
    </tr>`).join("");

    container.innerHTML = `
      <div class="alert alert-ok mb">
        <strong>MCP Server Active:</strong> Role-scoped MCP endpoint is live at <code>/api/mcp</code>. Tokens inherit the linked user's role/project scope. All calls are audited.
      </div>
      <div class="glass card-pad mb">
        <div class="card-hd"><h3>How to connect</h3><span class="tag ne">Guide</span></div>
        <ol class="mcp-guide">
          <li><strong>Create a token</strong> below and copy it immediately - it is shown only once.</li>
          <li><strong>Send it as a bearer token</strong> to the MCP endpoint: <code>Authorization: Bearer fryday_mcp_...</code>.</li>
          <li><strong>List the tools</strong> your role can use with <code>GET /api/mcp/tools</code>.</li>
          <li><strong>Call a tool</strong> with <code>POST /api/mcp/tools/call</code> and a JSON body like <code>{"name":"get_missing_eods","arguments":{"target_date":"2026-12-11"}}</code>.</li>
          <li><strong>Write tools</strong> (marked below) also require <code>"confirm": true</code> in the arguments.</li>
        </ol>
        <pre class="mcp-snippet"><code>curl -H "Authorization: Bearer fryday_mcp_..." https://your-fryday-host/api/mcp/tools

curl -X POST -H "Authorization: Bearer fryday_mcp_..." -H "Content-Type: application/json" \\
  -d '{"name":"get_missing_eods","arguments":{"target_date":"2026-12-11"}}' \\
  https://your-fryday-host/api/mcp/tools/call</code></pre>
        <div class="mu" style="font-size:12.5px">Built-in tools stay available by default. Tokens only control access - revoke or delete them at any time without removing the tools.</div>
      </div>
      ${canManage ? `
      <div class="glass card-pad mb">
        <div class="card-hd"><h3>Create MCP Token</h3><span class="tag ne">SA / PM</span></div>
        <form id="mcp-token-form" class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;align-items:end;">
          <div class="form-group"><label>Token Name</label><input name="name" required maxlength="120" placeholder="claude-desktop" /></div>
          <div class="form-group"><label>User (token scope)</label>
            <select name="user_id" required>${users.map((u)=>`<option value="${u.id}">${esc(u.full_name)} (${esc(u.role)})</option>`).join("")}</select>
          </div>
          <div class="form-group"><label>Expires (days)</label><input name="expires_in_days" type="number" min="1" max="3650" value="90" /></div>
          <div class="form-group"><label>Rate/min</label><input name="rate_limit_per_minute" type="number" min="1" max="300" value="30" /></div>
          <div class="form-group" style="grid-column:1/-1"><label>Description</label><input name="description" maxlength="500" placeholder="Used by..." /></div>
          <div><button type="submit" class="btn pri">Create Token</button></div>
        </form>
        <div id="mcp-new-token" class="mu" style="margin-top:10px;font-size:12px"></div>
      </div>
      <div class="glass card-pad mb">
        <div class="card-hd"><h3>MCP Tokens</h3><span class="tag ne">${tokens.length}</span></div>
        <div class="tw">${tokens.length ? `<table><thead><tr><th>Name</th><th>Prefix</th><th>User</th><th>Status</th><th>Rate</th><th>Last Used</th><th>Action</th></tr></thead><tbody>${tokenRows}</tbody></table>` : emptyState("No MCP tokens created yet.")}</div>
      </div>` : ""}
      <div class="glass card-pad">
        <div class="card-hd"><h3>Available MCP Tools</h3><span class="tag ok">Built-in · always on</span></div>
        <div class="tw">
          <table>
            <thead><tr><th>Tool</th><th>Capability</th><th>Roles</th><th>Mode</th></tr></thead>
            <tbody>
              ${(tools||[]).map((t)=>`<tr>
                <td><code>${esc(t.name)}</code> <span class="tag ok" style="font-size:10px">default</span></td>
                <td>${esc(t.description||"")}</td>
                <td>${esc((t.roles||[]).join(", "))}</td>
                <td>${t.write ? '<span class="tag wr">Write (confirm)</span>' : '<span class="tag ok">Read</span>'}</td>
              </tr>`).join("") || `<tr><td colspan="4" class="mu">No tools visible. Provide MCP bearer token via /api/mcp/tools.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;

    document.getElementById("mcp-token-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        const res = await withLoader(() => apiFetch("/api/mcp/tokens", { method:"POST", body:{
          name: fd.get("name").trim(),
          user_id: Number(fd.get("user_id")),
          description: fd.get("description")?.trim() || null,
          expires_in_days: Number(fd.get("expires_in_days") || 90),
          rate_limit_per_minute: Number(fd.get("rate_limit_per_minute") || 30),
        }}));
        // Show the one-time secret in a modal: re-rendering the view would
        // destroy it before the admin can copy it.
        openModal(
          "MCP token created",
          `<div class="form-stack">
            <div class="alert alert-wr"><strong>Copy this token now - it is shown only once:</strong><br/><code style="word-break:break-all">${esc(res.token)}</code></div>
            <button type="button" class="btn pri" id="mcp-copy-token">Copy token</button>
          </div>`
        );
        document.getElementById("mcp-copy-token").onclick = async () => {
          try {
            await navigator.clipboard.writeText(res.token);
            toast("MCP token copied.", "ok");
          } catch {
            toast("Copy failed. Select the token and copy it manually.", "er");
          }
        };
        await load();
      } catch (err) { toast(err.message, "er"); }
    });

    container.querySelectorAll(".mcp-revoke").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.id;
        confirmBox("Revoke MCP token?", "This will immediately block the token.", async () => {
          try { await withLoader(() => apiFetch(`/api/mcp/tokens/${id}/revoke`, { method:"POST" })); toast("Token revoked.", "ok"); load(); }
          catch(err){ toast(err.message,"er"); }
        }, true);
      });
    });

    container.querySelectorAll(".mcp-delete").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.id;
        const name = btn.dataset.name || `#${id}`;
        confirmBox(
          "Delete MCP token?",
          `Permanently delete "${name}"? Any client using it stops working immediately. Built-in MCP tools are not affected. This cannot be undone.`,
          async () => {
            try {
              await withLoader(() => apiFetch(`/api/mcp/tokens/${id}`, { method: "DELETE" }));
              toast("MCP token deleted.", "ok");
              load();
            } catch (err) {
              toast(err.message, "er");
            }
          },
          true
        );
      });
    });
  }

  await load();
}
