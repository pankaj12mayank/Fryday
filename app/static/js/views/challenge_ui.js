import { apiFetch } from "../api.js";
import { esc, openDrawer, toast } from "../core.js";

const SEEN_KEY = "fryday_challenge_seen";

function levelProgress(summary) {
  const xp = Number(summary?.stats?.xp_total || 0);
  const floor = Number(summary?.level_floor_xp || 0);
  const next = summary?.next_level_xp;
  if (!next || next <= floor) return 100;
  return Math.max(0, Math.min(100, Math.round(((xp - floor) / (next - floor)) * 100)));
}

function missionIcon(title) {
  const t = String(title || "").toLowerCase();
  if (t.includes("backup")) return "🛡️";
  if (t.includes("eod") || t.includes("end of day")) return "📝";
  if (t.includes("scrum")) return "📄";
  if (t.includes("review") || t.includes("approve")) return "🔍";
  if (t.includes("admin") || t.includes("config")) return "⚙️";
  if (t.includes("task")) return "📌";
  if (t.includes("kudos")) return "🤝";
  return "🎯";
}

function missionRow(mission) {
  const target = Number(mission.target) || 0;
  const progress = Number(mission.progress) || 0;
  const pct =
    target > 0
      ? Math.min(100, Math.round((progress / target) * 100))
      : mission.status === "excused"
        ? 100
        : 0;
  let tag = `<span class="tag wr">${progress}/${target || "-"}</span>`;
  if (mission.status === "completed") tag = `<span class="tag ok">Done</span>`;
  else if (mission.status === "excused") tag = `<span class="tag ne">Excused</span>`;
  return `<div class="ch-mission">
    <span class="ch-mission-icon" aria-hidden="true">${missionIcon(mission.title)}</span>
    <div class="ch-mission-body">
      <div class="ch-mission-top">
        <strong>${esc(mission.title)}</strong>${tag}
      </div>
      <div class="ch-bar"><i style="width:${pct}%"></i></div>
      <div class="ch-mission-meta">
        <span>${esc(mission.cadence)}</span>
        <span class="ch-reward">+${esc(mission.xp_reward)} XP</span>
        ${mission.expected_days ? `<span>${esc(mission.expected_days)} expected days</span>` : ""}
      </div>
    </div>
  </div>`;
}

function challengeCardHtml(summary) {
  if (!summary) return "";
  if (summary.enabled === false) {
    return `<div class="glass card-pad"><div class="card-hd"><h3 style="margin:0;">🔥 Challenges</h3></div><p class="mu" style="font-size:13px;margin:0;">Challenges are turned off for this workspace.</p></div>`;
  }
  const stats = summary.stats || {};
  const daily = (summary.today_missions || []).slice(0, 2);
  const weekly = (summary.weekly_missions || []).slice(0, 3);
  const badges = (summary.badges || []).slice(0, 5);
  const xp = Number(stats.xp_total) || 0;
  return `<div class="glass card-pad ch-card">
    <div class="card-hd">
      <h3 style="margin:0;">🔥 Challenges</h3>
      <button type="button" class="btn btn-sm" data-ch-open>View all</button>
    </div>
    <div class="ch-hero">
      <div class="ch-streak">
        <span class="ch-streak-flame" aria-hidden="true">🔥</span>
        <b>${Number(stats.current_streak) || 0}</b>
        <span>day streak</span>
      </div>
      <div class="ch-level">
        <div class="ch-level-top">
          <strong>Level ${esc(stats.level)} · ${esc(summary.level_title)}</strong>
          <span class="tag ne">${xp} XP</span>
        </div>
        <div class="ch-bar"><i style="width:${levelProgress(summary)}%"></i></div>
        <div class="mu ch-level-next">${summary.next_level_xp ? `Next level at ${esc(summary.next_level_xp)} XP` : "Max level reached"}</div>
      </div>
    </div>
    <div class="ch-section-title">TODAY</div>
    ${daily.length ? daily.map(missionRow).join("") : `<div class="mu" style="font-size:12.5px;">No daily missions.</div>`}
    <div class="ch-section-title">THIS WEEK</div>
    ${weekly.length ? weekly.map(missionRow).join("") : `<div class="mu" style="font-size:12.5px;">No missions this week.</div>`}
    ${badges.length ? `<div class="ch-badges">${badges.map((b) => `<span class="ch-badge" title="${esc(b.title)}">${esc(b.icon)}</span>`).join("")}</div>` : ""}
  </div>`;
}

function missionList(missions) {
  return missions && missions.length ? missions.map(missionRow).join("") : `<div class="mu" style="font-size:12.5px;">No missions.</div>`;
}

function drawerHtml(summary) {
  const stats = summary.stats || {};
  return `
    <div class="ch-hero">
      <div class="ch-streak"><span class="ch-streak-flame" aria-hidden="true">🔥</span><b>${Number(stats.current_streak) || 0}</b><span>streak</span></div>
      <div class="ch-level">
        <div class="ch-level-top">
          <strong>Level ${esc(stats.level)} · ${esc(summary.level_title)}</strong>
          <span class="tag ne">${esc(stats.xp_total)} XP</span>
        </div>
        <div class="ch-bar"><i style="width:${levelProgress(summary)}%"></i></div>
        <div class="mu" style="font-size:11.5px;margin-top:4px;">Best streak ${esc(stats.best_streak)} days</div>
      </div>
    </div>
    <h3 style="margin-top:18px;">How levels &amp; resets work</h3>
    <div class="ch-howto">
      <ul>
        <li><strong>8 levels:</strong> Rookie (0 XP) → Contributor (100) → Performer (250) → Achiever (500) → Champion (900) → Legend (1,500) → Master (2,400) → Fryday Icon (3,600). XP never resets; levels only go up.</li>
        <li><strong>Role-specific missions:</strong> you only see missions for your role. Daily missions reset at midnight, weekly missions run Monday–Sunday, monthly missions follow the calendar month (organization timezone).</li>
        <li><strong>Streaks:</strong> a working day without activity resets the streak. Weekends, holidays and approved leave are excused.</li>
        <li><strong>When a mission is done:</strong> its XP bonus is added, your level and badges update automatically, and the team leaderboard moves with you. XP and badges never reset.</li>
      </ul>
    </div>
    <h3 style="margin-top:18px;">Today</h3>${missionList(summary.today_missions)}
    <h3>This week</h3>${missionList(summary.weekly_missions)}
    <h3>This month</h3>${missionList(summary.monthly_missions)}
    <h3>Badges</h3>
    <div class="row" style="flex-wrap:wrap;gap:8px;">
      ${
        (summary.badges || []).length
          ? summary.badges.map((b) => `<span class="ch-badge" title="${esc(b.title)}">${esc(b.icon)} ${esc(b.title)}</span>`).join("")
          : `<span class="mu">No badges yet.</span>`
      }
    </div>
    <h3 style="margin-top:18px;">Give kudos</h3>
    <form id="ch-kudos-form" class="form-stack">
      <select name="to_user_id" id="ch-kudos-to" required><option value="">Loading…</option></select>
      <input name="message" minlength="2" maxlength="280" placeholder="What did they do? (max 280 chars)" required />
      <button class="btn pri btn-sm" type="submit">Send kudos</button>
    </form>
    <h3>Kudos received</h3>
    <div id="ch-kudos-list" class="mu">Loading…</div>
    <h3>Season history</h3>
    <div id="ch-seasons" class="mu">Loading…</div>
    <h3 style="margin-top:18px;">Team leaderboard</h3>
    <div id="ch-lb"><div class="mu">Loading…</div></div>
  `;
}

async function loadKudosRecipients() {
  const select = document.getElementById("ch-kudos-to");
  if (!select) return;
  try {
    const people = await apiFetch("/api/challenges/kudos/recipients");
    select.innerHTML = people.length
      ? people.map((p) => `<option value="${p.user_id}">${esc(p.full_name)} · ${esc(p.department || p.role)}</option>`).join("")
      : `<option value="">No one in your scope</option>`;
  } catch (err) {
    select.innerHTML = `<option value="">${esc(err.message)}</option>`;
  }
}

async function loadKudosList() {
  const el = document.getElementById("ch-kudos-list");
  if (!el) return;
  try {
    const rows = await apiFetch("/api/challenges/kudos?box=received&limit=10");
    el.innerHTML = rows.length
      ? rows
          .map(
            (k) => `<div class="ev-box" style="margin-bottom:6px;">
              <strong>${esc(k.from_name)}</strong> <span class="mu">· ${esc((k.category || "").replace(/_/g, " "))}</span>
              <div>${esc(k.message)}</div>
            </div>`
          )
          .join("")
      : "No kudos yet.";
  } catch (err) {
    el.textContent = err.message;
  }
}

async function loadSeasons() {
  const el = document.getElementById("ch-seasons");
  if (!el) return;
  try {
    const data = await apiFetch("/api/challenges/seasons");
    el.innerHTML = data.months.length
      ? `<div class="tw"><table>
          <thead><tr><th>Month</th><th>XP</th><th>Missions</th><th>Badges</th></tr></thead>
          <tbody>${data.months.map((m) => `<tr><td>${esc(m.month)}</td><td>${esc(m.xp)}</td><td>${esc(m.missions_completed)}</td><td>${esc(m.badges)}</td></tr>`).join("")}</tbody>
        </table></div>`
      : "No history yet.";
  } catch (err) {
    el.textContent = err.message;
  }
}

async function openChallengeDrawer(summary) {
  openDrawer("Challenges & Recognition", drawerHtml(summary));

  document.getElementById("ch-kudos-form")?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const form = new FormData(ev.target);
    try {
      await apiFetch("/api/challenges/kudos", {
        method: "POST",
        body: { to_user_id: Number(form.get("to_user_id")), message: form.get("message") },
      });
      toast("Kudos sent 🎉", "ok");
      ev.target.reset();
      loadKudosRecipients();
      loadKudosList();
    } catch (err) {
      toast(err.message, "er");
    }
  });

  void loadKudosRecipients();
  void loadKudosList();
  void loadSeasons();

  const lb = document.getElementById("ch-lb");
  if (!lb) return;
  try {
    const board = await apiFetch("/api/challenges/leaderboard");
    if (!board.enabled) {
      lb.innerHTML = `<div class="mu">Leaderboard is turned off.</div>`;
      return;
    }
    lb.innerHTML = board.teams.length
      ? `${
          board.my_team
            ? `<div class="mu" style="margin-bottom:6px;">Your team: <strong>${esc(board.my_team)}</strong>${board.my_rank ? ` · rank #${esc(board.my_rank)}` : ""}</div>`
            : ""
        }
        <div class="tw"><table>
          <thead><tr><th>#</th><th>Team</th><th>XP</th><th>Progress</th></tr></thead>
          <tbody>${board.teams
            .map(
              (t) => `<tr>
                <td>${esc(t.rank)}</td>
                <td>${esc(t.team)}<div class="mu" style="font-size:11px;">${esc(t.members)} members</div></td>
                <td><strong>${esc(t.xp)}</strong> / ${esc(t.target)}</td>
                <td style="min-width:90px;"><div class="ch-bar"><i style="width:${Number(t.pct) || 0}%"></i></div></td>
              </tr>`
            )
            .join("")}</tbody>
        </table></div>`
      : `<div class="mu">No XP earned this week yet.</div>`;
  } catch (err) {
    lb.innerHTML = `<div class="mu">${esc(err.message)}</div>`;
  }
}

function celebrate() {
  const colors = ["#ff6b35", "#ffb020", "#2dd4bf", "#fbbf24", "#f87171"];
  const wrap = document.createElement("div");
  wrap.className = "ch-confetti";
  for (let i = 0; i < 24; i += 1) {
    const dot = document.createElement("i");
    dot.style.left = `${Math.random() * 100}%`;
    dot.style.background = colors[i % colors.length];
    dot.style.animationDelay = `${Math.random() * 0.25}s`;
    wrap.append(dot);
  }
  document.body.append(wrap);
  setTimeout(() => wrap.remove(), 1600);
}

function checkNewlyCompleted(summary) {
  const missions = [...(summary.today_missions || []), ...(summary.weekly_missions || [])];
  let raw = null;
  let seen = {};
  try {
    raw = localStorage.getItem(SEEN_KEY);
    seen = raw ? JSON.parse(raw) : {};
  } catch {
    seen = {};
  }
  const newly = missions.filter((m) => m.status === "completed" && seen[m.id] !== "completed");
  const next = { ...seen };
  missions.forEach((m) => {
    next[m.id] = m.status;
  });
  try {
    localStorage.setItem(SEEN_KEY, JSON.stringify(next));
  } catch {
    // Storage may be unavailable (private mode); celebration is optional.
  }
  // Do not celebrate on the very first visit when nothing was "newly" seen yet.
  return raw !== null && newly.length > 0;
}

function paintSidebarChip(summary) {
  sidebarChipStats = summary?.stats || null;
  const foot = document.querySelector("#sb .sb-foot");
  if (!foot || foot.querySelector(".ch-side")) return;
  const chip = challengeSidebarChip();
  if (!chip) return;
  const credit = foot.querySelector(".sb-credit");
  if (credit) credit.insertAdjacentHTML("beforebegin", chip);
  else foot.insertAdjacentHTML("beforeend", chip);
}

let sidebarChipStats = null;

export function resetChallengeSidebarChip() {
  sidebarChipStats = null;
}

/** Streak/level chip reused by every sidebar rebuild, not just the Today view. */
export function challengeSidebarChip() {
  if (!sidebarChipStats) return "";
  return `<div class="ch-side"><span class="tag wr">🔥 ${Number(sidebarChipStats.current_streak) || 0}</span><span class="tag ne">⭐ L${Number(sidebarChipStats.level) || 1}</span></div>`;
}

/** Load the challenge summary and fill the Today slot (plus sidebar chip + celebration). */
export async function hydrateChallengeCard(container) {
  const slot = container.querySelector("#challenge-slot");
  if (!slot) return;
  try {
    const summary = await apiFetch("/api/challenges/me");
    slot.innerHTML = challengeCardHtml(summary);
    paintSidebarChip(summary);
    slot.querySelector("[data-ch-open]")?.addEventListener("click", () => openChallengeDrawer(summary));
    if (checkNewlyCompleted(summary)) celebrate();
  } catch (err) {
    slot.innerHTML = `<div class="glass card-pad"><div class="mu" style="font-size:13px;">Challenges unavailable: ${esc(err.message)}</div></div>`;
  }
}
