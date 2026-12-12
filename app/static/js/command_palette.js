// Global command palette (Ctrl+K): pages plus role-scoped API search.
import { apiFetch } from "./api.js";
import { closeModal, esc, openModal } from "./core.js";

const PAGES = [
  { label: "Today", sub: "What needs you now", view: "today", icon: "☀️" },
  { label: "Tasks & Blockers", sub: "Assigned work and deliveries", view: "tasks", icon: "📌" },
  { label: "People", sub: "Employee directory", view: "employees", icon: "👥", roles: ["super_admin", "project_manager", "hr"] },
  { label: "Reports", sub: "Exports and dossiers", view: "reports", icon: "📊" },
  { label: "Uploads", sub: "Scrum, HRMS and EOD ingestion", view: "uploads", icon: "📄", roles: ["super_admin", "project_manager", "hr"] },
  { label: "Admin", sub: "Users, config, activity and backups", view: "admin_hub", icon: "⚙️", roles: ["super_admin", "project_manager"] },
  { label: "My EOD", sub: "Submit and review your end-of-day update", view: "my_eod", icon: "📝", roles: ["employee"] },
  { label: "My Profile", sub: "Your attendance, tasks and history", view: "employee_dashboard", icon: "👤" },
];

export function openCommandPalette(navigate, user = null) {
  const visiblePages = PAGES.filter((page) => !page.roles || page.roles.includes(user?.role));
  const allowedViews = new Set(visiblePages.map((page) => page.view));
  openModal(
    "Search Fryday",
    `<div class="cmdk">
      <input id="cmdk-input" type="search" placeholder="Search people, tasks, projects, pages…" autocomplete="off" />
      <div id="cmdk-results" class="cmdk-results"></div>
      <div class="cmdk-hint">↑↓ to move · Enter to open · Esc to close</div>
    </div>`
  );

  const input = document.getElementById("cmdk-input");
  const results = document.getElementById("cmdk-results");
  let items = [];
  let active = 0;
  let timer = null;

  const render = () => {
    if (!items.length) {
      results.innerHTML = `<div class="empty-state">No matches.</div>`;
      return;
    }
    let lastGroup = "";
    results.innerHTML = items
      .map((item, index) => {
        const group = item.group && item.group !== lastGroup ? `<div class="cmdk-group">${esc(item.group)}</div>` : "";
        lastGroup = item.group || lastGroup;
        return `${group}<button type="button" class="cmdk-item${index === active ? " on" : ""}" data-index="${index}">
          <span class="cmdk-icon">${item.icon || "•"}</span>
          <span><strong>${esc(item.label)}</strong><small>${esc(item.sub || "")}</small></span>
        </button>`;
      })
      .join("");
    results.querySelectorAll(".cmdk-item").forEach((btn) => {
      btn.onclick = () => choose(Number(btn.dataset.index));
    });
  };

  const setItems = (next) => {
    items = next;
    active = 0;
    render();
  };

  const choose = (index) => {
    const item = items[index];
    if (!item) return;
    closeModal();
    navigate(item.view, item.params || {});
  };

  const pageItems = (term = "") => {
    const lower = term.toLowerCase();
    return visiblePages.filter((page) => !lower || page.label.toLowerCase().includes(lower)).map((page) => ({
      ...page,
      group: "Pages",
    }));
  };

  let searchSeq = 0;

  const search = async () => {
    const seq = ++searchSeq;
    const term = input.value.trim();
    if (term.length < 2) {
      setItems(pageItems());
      return;
    }
    const pages = pageItems(term);
    try {
      const res = await apiFetch(`/api/search?q=${encodeURIComponent(term)}&limit=5`);
      if (seq !== searchSeq) return; // a newer query already started
      const rows = (list, group, icon) =>
        (list || [])
          .filter((row) => allowedViews.has(row.view))
          .map((row) => ({ label: row.label, sub: row.sub, view: row.view, group, icon, params: { focusId: row.id } }));
      setItems([
        ...pages,
        ...rows(res.employees, "People", "👤"),
        ...rows(res.projects, "Projects", "📁"),
        ...rows(res.tasks, "Tasks", "📌"),
        ...rows(res.users, "Accounts", "🔑"),
      ]);
    } catch {
      if (seq === searchSeq) setItems(pages);
    }
  };

  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(search, 250);
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      active = Math.min(items.length - 1, active + 1);
      render();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      active = Math.max(0, active - 1);
      render();
    } else if (event.key === "Enter") {
      event.preventDefault();
      choose(active);
    }
  });

  setItems(pageItems());
  setTimeout(() => input.focus(), 30);
}
