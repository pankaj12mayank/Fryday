// Global command palette (Ctrl+K): pages plus role-scoped API search.
import { apiFetch } from "./api.js";
import { closeModal, esc, openModal } from "./core.js";

const PAGES = [
  { label: "Today", sub: "What needs you now", view: "today", icon: "☀️" },
  { label: "Tasks & Blockers", sub: "Assigned work and deliveries", view: "tasks", icon: "📌" },
  { label: "People", sub: "Employee directory", view: "employees", icon: "👥" },
  { label: "Reports", sub: "Exports and dossiers", view: "reports", icon: "📊" },
  { label: "Uploads", sub: "Scrum, HRMS and EOD ingestion", view: "uploads", icon: "📄" },
  { label: "Admin", sub: "Users, config, activity and backups", view: "admin_hub", icon: "⚙️" },
];

export function openCommandPalette(navigate) {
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
    return PAGES.filter((page) => !lower || page.label.toLowerCase().includes(lower)).map((page) => ({
      ...page,
      group: "Pages",
    }));
  };

  const search = async () => {
    const term = input.value.trim();
    if (term.length < 2) {
      setItems(pageItems());
      return;
    }
    const pages = pageItems(term);
    try {
      const res = await apiFetch(`/api/search?q=${encodeURIComponent(term)}&limit=5`);
      setItems([
        ...pages,
        ...(res.employees || []).map((row) => ({ label: row.label, sub: row.sub, view: row.view, group: "People", icon: "👤", params: { focusId: row.id } })),
        ...(res.projects || []).map((row) => ({ label: row.label, sub: row.sub, view: row.view, group: "Projects", icon: "📁", params: { focusId: row.id } })),
        ...(res.tasks || []).map((row) => ({ label: row.label, sub: row.sub, view: row.view, group: "Tasks", icon: "📌", params: { focusId: row.id } })),
        ...(res.users || []).map((row) => ({ label: row.label, sub: row.sub, view: row.view, group: "Accounts", icon: "🔑", params: { focusId: row.id } })),
      ]);
    } catch {
      setItems(pages);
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
