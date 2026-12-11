# Fryday — Simplification & Challenge System Plan

> Status: **DRAFT FOR REVIEW** (koi code change nahi hua ab tak)
> Date: 2026-12-10
> Scope: PMO (project_manager), HR, Super Admin, Employee ke liye app ko simple + engaging banana
> Yeh document review ke liye hai. Approval ke baad hi implementation shuru hogi.

---

## 0. Ek line me

Fryday ko aisa banana hai ki har role subah app khole aur 2 minute me samajh jaye "aaj mujhe kya karna hai", aur jo kaam kare us par streak / XP / mission / badge mile — bina official HR/PMO score ko chhue.

---

## 1. Project abhi kya hai (current state)

**Fryday** = HR + PMO performance operations platform.
Messy inputs (Scrum PDF/Excel, HRMS attendance Excel, bulk EOD text, tasks/blockers) ko ingest karke exception-first review aur evidence-traceable monthly evaluation deta hai.

| Layer | Tech |
|---|---|
| Backend | FastAPI, SQLAlchemy 2.0, Pydantic v2, PostgreSQL 16, Alembic |
| Frontend | Vanilla JS SPA (no build step), Chart.js |
| Auth | bcrypt, JWT, DB-backed sessions, CSRF double-submit, TOTP 2FA, login lockout |
| Ops | Docker: `app`, `worker` (APScheduler), `db`, `proxy` (Caddy) |
| Quality | 97 tests, ruff, mypy, JS syntax gate |

**Roles (4):** `super_admin`, `project_manager` (PMO), `hr`, `employee`

**Core modules:** Daily Cockpit (9 exception queues) · Uploads (Scrum/HRMS/EOD + parsers) · Tasks/Blockers/Deliveries · HR Evaluation (6 parameters) · PMO Evaluation (8 parameters) · Monthly 3-gate sign-off · Reports (PDF/XLSX/CSV) · Config Center (13 tabs) · Users & Sessions · Audit Logs · Backups · MCP tools · Scheduled jobs · Smart Assist (abhi placeholder).

### Current UI per role

| Role | Nav items | Home |
|---|---|---|
| Super Admin | 17 | Overview dashboard |
| Project Manager | 14 | PMO dashboard |
| HR | 10 | HR dashboard |
| Employee | 1 | Employee profile |

### Frictions jo code review me mile

1. Bahut zyada nav items (SA 17, PM 14).
2. Config Center ke 13 tabs ek hi screen par.
3. Employee ka nav sirf 1 item, jabki code tasks/reports/monthly bhi allow karta hai.
4. **Bug:** Employee dashboard par "Submit EOD" button hai, par `POST /api/uploads/eod-single` sirf `super_admin`/`project_manager` ko allowed hai → employee ko 403 milega.
5. Smart Assist abhi preview/placeholder hai.
6. Har role ke 2-3 dashboards aapas me connected nahi.
7. Koi motivation loop nahi (streak/progress/recognition).
8. `admin.js` + `admin_legacy.js` ka split, table-heavy views, koi "next best action" guidance nahi.

---

## 2. Goal & success metrics

**Goal:** Simple + engaging + useful.

- **Simple:** kam clicks, kam screens, har role ke liye ek clear "Today" screen.
- **Challenge:** real kaam se auto-generate hone wale missions, streaks, XP, badges.
- **Safe:** official HR/PMO scoring, RBAC, audit, backups me koi change nahi.

**Success metrics:**
daily active users · actions per visit · time-to-first-action · EOD/Scrum submission rate · evaluation completion rate · pending exceptions ki age · weekly mission completion rate.

---

## 3. Simplification plan

### 3.1 Nav collapse (17 → max 8)

| Role | Naya nav |
|---|---|
| **Super Admin** | Today · Cockpit · People · Uploads · Tasks · Evaluate · Reports · Admin |
| **Project Manager** | Today · Cockpit · Team · Uploads · Tasks · Evaluate · Reports · Admin |
| **HR** | Today · Cockpit · People · HRMS Upload · Evaluate · Reports · Admin |
| **Employee** | Today · My Tasks · My EOD · My Reports · Profile |

- **Admin** = ek page with tabs: Config Center, Users & Sessions, Audit Logs, Backup & Restore, MCP (role ke hisaab se tabs).
- **Evaluate** = HR Evaluation / PMO Evaluation / Monthly Sign-Off ek jagah tabs me.
- Purane deep links redirect map se kaam karte rahenge (kuch break nahi hoga).

### 3.2 "Today" home har role ke liye

```
┌────────────────────────────��─────────────────┐
│  Namaste, Rahul 👋   Aaj: Thursday, 10 Dec    │
├──────────────────────┬───────────────────────┤
│ 1. AAJ TUMHARE PAAS   │ 2. CHALLENGE CARD     │
│ ✅ 3 pending reviews │ 🔥 12-day streak      │
│ ⚠ 5 missing EODs     │ ⭐ 240 XP · Level 3   │
│ 🚧 2 blockers        │ Weekly: 2/3 missions  │
│ → one-click jump     │ → View all            │
├──────────────────────┴───────────────────────┤
│ 3. QUICK ACTIONS: Upload Scrum | Review EOD | │
│    Approve daily | Evaluate | Generate report │
└──────────────────────────────────────────────┘
```

- Har number real API se (existing endpoints reuse honge).
- Empty state: "Sab clear hai 🎉" + next useful action.

### 3.3 Progressive disclosure

- Config Center: 5 simple groups by default (Organization · Scoring & Rules · Integrations · Security · Branding); advanced tabs accordion me.
- Evaluation forms: pehle factual evidence auto-fill, phir reviewer sirf score + remark bhare.

### 3.4 Flow simplification

| Flow | Abhi | Naya |
|---|---|---|
| Upload | File → map columns → preview → commit | File → auto-detect mapping → sirf exceptions review → commit |
| Daily review | 9 tabs, tables | Exception stack cards, ek ke baad ek resolve, evidence saath |
| Evaluation | Lambi forms | Parameter-by-parameter stepper + evidence drawer + draft text |
| Monthly sign-off | 3 alag screens | Ek timeline: HR ✅ → PM ✅ → SA final |
| Employee | Sirf profile | Today + tasks + EOD submit + apne reports |

### 3.5 Cleanup (bugs + consistency)

- Employee ke apne EOD submit ko allow karna (`employee_id` server-side enforce hoga — employee sirf apna EOD daal sake).
- Employee nav me allowed views expose karna.
- `admin_legacy.js` ko `admin/` module structure me merge karna.
- Smart Assist placeholder ko clearly label karna ya basic deterministic assistant banana.

---

## 4. Challenge system

### 4.1 Design principles

1. **Kaam se hi XP** — jo real work karte ho wahi challenge ban jaye.
2. **Official score alag** — XP/level HR/PMO evaluation score ko kabhi affect nahi karega (separate tables).
3. **Positive only** — negative XP nahi, shaming nahi, leaderboard opt-in.
4. **Fair** — leave/holiday/weekend par streak freeze; absent din ka penalty nahi.
5. **Simple UI** — sirf 3 cheezein dikhengi: streak, weekly missions, badges. Baaki "View all" me.
6. **Professional tone** — "Challenges"/"Missions", childish game language nahi.

### 4.2 Mechanics

| Element | Simple rule |
|---|---|
| **XP** | Har useful action par fixed points; daily cap 100 (configurable) |
| **Level** | L1 0 · L2 100 · L3 250 · L4 500 · L5 900 · L6 1500… (Config Center se tunable) |
| **Streak** | Daily mission complete = streak +1; excused day = freeze; miss = reset |
| **Weekly Missions** | Har role ke liye 3 missions, real data se auto-generated |
| **Badges** | Permanent achievements ("10-day EOD Streak") |
| **Leaderboard** | Weekly, team/department-level, opt-in, initials only |
| **Season** | Monthly reset (evaluation period ke saath aligned) |

---

## 5. Working-day / holiday logic (6-day week + holiday handling)

> Yeh section specifically aapke sawaal ke liye hai: "what if 6 working days ho and week me holiday ho?"

### 5.1 Business Day Resolver (single source of truth)

Ek pure function: `resolve_day(db, employee_id, date) -> DayInfo`

```python
DayInfo = {
  date,
  is_working_weekday,   # working_days setting se
  is_holiday,          # holiday calendar ya HRMS "holiday"
  is_leave,            # approved leave / HRMS on_leave
  is_absent,           # HRMS absent (excused for submission missions)
  is_excused,          # holiday OR leave OR absent OR non-working
  counts_for_streak,   # business day AND not excused
  counts_for_mission,  # business day AND not excused
}
```

### 5.2 Precedence rules (exact)

1. **Weekend** = weekday `working_days` setting me nahi hai.
   - Default `mon,tue,wed,thu,fri` (5-day).
   - 6-day org: `mon,tue,wed,thu,fri,sat` → Saturday bhi business day.
   - 7-day bhi possible (`...sun`).
2. **Holiday** =
   - Config Center holiday calendar (JSON list of ISO dates), **OR**
   - HRMS attendance row ka status `holiday`.
   - HRMS ka `weekend` status business-day decision me **ignore** hoga (weekend already `working_days` se derive hota hai). Isse 6-day org me Saturday galti se "weekend" mark hone se din nahi katega.
3. **Leave** = `LeaveRecord.status == approved` (date range cover karta ho) **OR** HRMS status `on_leave`.
4. **Absent** = HRMS status `absent` (leave approved nahi).
5. Agar HRMS row hi nahi hai → din business day maana jayega (missing HRMS ek exception hai, excuse nahi).
6. **Half-day** = 1 din hi ginega (simple rakhte hue), EOD expected hai.
7. Timezone = `org_timezone` setting (default `Asia/Kolkata`) via `zoneinfo`. Din ka boundary org timezone me hoga, server UTC me nahi.

### 5.3 What counts as "excused"

| Day | Streak | Weekly EOD/Scrum target |
|---|---|---|
| Weekend (working_days me nahi) | Freeze | Denominator se out |
| Holiday | Freeze | Denominator se out |
| Approved leave | Freeze | Denominator se out |
| Absent | Freeze | Denominator se out (EOD/Scrum) |
| Present / WFH / Half-day / Missing HRMS | Counts | Denominator me |

> Absent ka matlab "tumne EOD nahi daala to streak toot gayi" nahi hoga. Attendance exception HR alag se dekh sakta hai. Challenge positive-only rehta hai.

### 5.4 Weekly targets auto-scale

Har week ke liye `expected_days` = business days minus excused days (employee ke hisaab se).

- 5-day week, koi holiday nahi → expected 5 → "90% EOD" target = `ceil(0.9 × 5)` = **5**
- 6-day week → expected 6 → target = `ceil(0.9 × 6)` = **6**
- 6-day week + 1 holiday → expected 5 → target = **5**
- 5-day week + 1 holiday → expected 4 → target = `ceil(0.9 × 4)` = **4**
- Poora week leave/holiday → expected 0 → mission **"Excused / Rest Week"**, XP nahi, streak freeze.

Formula: `target = ceil(compliance_pct × expected_days)` where `compliance_pct` default **0.9** (Config Center: `challenge_target_pct`).

Fixed missions (jaise "verify 5 tasks") scale nahi hote; wo as-is rehte hain.

### 5.5 Streak rule (day by day)

```
for each date from last_streak_date+1 to today (org timezone):
    day = resolve_day(date)
    if not day.counts_for_streak: continue        # freeze (no break, no increment)
    if daily_mission_complete(date): streak += 1
    else: streak = 0
last_streak_date = today
```

- 6-day week me 6 chances, holiday se 5.
- Ek din miss = streak reset (excused days nahi todte).
- `best_streak` permanent rehta hai.

### 5.6 On-time cutoff

- `challenge_eod_cutoff` default **19:00** org timezone.
- EOD `eod_date` ke hisaab se count hota hai, submission timestamp se on-time decide hota hai.
- 00:30 baje submit kiya par `eod_date` kal ka hai → kal ke din count hoga, lekin "on-time" nahi (late) — completion mission me count hoga, on-time mission me nahi.
- Backdate window: `challenge_backdate_days` default **1**. Isse purani backdated entries streak/mission me count nahi hongi (data to save rahega).

### 5.7 Leaderboard fairness across 5-day/6-day teams

Raw XP se comparison unfair hoga (6-day team ke paas zyada chances). Isliye:

- **Leaderboard score = missions completed / missions assigned (%)**, tie-break XP.
- Team/department level aggregate; individual employee board default **off** (opt-in).
- Holiday/leave se mission excused → denominator se out.

### 5.8 Edge cases (documented)

| Case | Rule |
|---|---|
| Employee ka HRMS row missing | Business day, expected (exception HR ke paas) |
| HRMS Saturday "weekend" par 6-day org | Ignore HRMS weekend; working_days wins |
| HRMS "holiday" par working Saturday | Holiday (explicit holiday wins) |
| Do leave records overlap | Ek din hi ginega |
| Half-day | 1 din |
| Month boundary | Week Monday–Sunday; season monthly; streak continuous |
| EOD midnight ke baad | `eod_date` decide karega |
| Poora week leave | Mission excused, no XP, streak freeze |
| Multiple HRMS rows same date | Latest id use hoga (jaise scoring me hota hai) |

> Note: existing daily scoring ka `_is_working_day` sirf `working_days` dekhta hai. Challenge resolver alag service hai, official scores ko touch nahi karega. Agar baad me chahiye to scoring ko bhi holiday calendar se align kar sakte hain (separate decision, is MVP me nahi).

---

## 6. Per-role missions (examples)

### Employee
| Mission | Target | XP |
|---|---|---|
| EOD on time | ≥90% expected days | 50 |
| Scrum submit | ≥90% expected days | 40 |
| Overdue tasks zero | week end | 40 |
| Blocker resolve | 1 | 15 |
| Task complete on time | each | 25 |

### HR
| Mission | Target | XP |
|---|---|---|
| HRMS upload before 10:00 | 1 | 15 |
| HR exceptions review | 10 | 25 |
| HR Evaluation submit | all assigned | 40 |
| Zero pending HR approval day | 1 day | 20 |

### PMO (Project Manager)
| Mission | Target | XP |
|---|---|---|
| Task verify | 5 | 25 |
| Blocker resolve | 2 | 30 |
| Team Scrum+EOD ≥ 90% | week | 40 |
| PMO Evaluation submit | all assigned | 40 |
| On-time delivery ≥ 90% | week | 30 |

### Super Admin
| Mission | Target | XP |
|---|---|---|
| Monthly final sign-off | complete | 50 |
| Backup verified | 1 | 20 |
| Unmatched queue = 0 | 1 day | 30 |
| Every project has PM | check | 20 |
| Config warnings resolve | all | 20 |

> Saare XP values Config Center se tunable honge.

---

## 7. Anti-abuse & fairness

- `xp_events` par unique key `(user_id, event_key, source_type, source_id)` → same action se dobara XP nahi.
- Daily cap 100, weekly cap configurable.
- Score edit/approve karne par XP nahi (sirf genuine work actions).
- Delete → recreate loop se XP nahi (source_id unique).
- Leaderboard opt-in; employee board default off; initials only.
- Employee apne stats ke alawa kisi ka individual score na dekhe (existing scoping respect).
- Holiday/leave par streak freeze; absent par penalty nahi.
- Challenge opt-out toggle profile me.

---

## 8. UI kahan dikhega

- Har role ke **Today** home par challenge card.
- Sidebar footer: level chip + 🔥 streak.
- Mission complete par halka celebration (1 second, professional).
- Weekly digest email (existing email service) me wrap-up.
- "View all" drawer: missions, badge shelf, leaderboard.

**Frontend components (`core.js`):** `challengeCard()`, `streakRing()`, `xpBar()`, `badgeShelf()`, `celebrate()`.
Har role ke Today view me ek hi component use hoga → duplicate code nahi.

---

## 9. Backend design

### 9.1 Naya model file: `app/models/challenges.py`

| Table | Fields (key) | Purpose |
|---|---|---|
| `challenge_catalog` | `key` unique, `title`, `role_scope`, `cadence` (daily/weekly/monthly), `event_key`, `target_pct` nullable, `target_value`, `xp_reward`, `badge_key`, `is_active` | Mission definitions (seeded) |
| `challenge_instances` | `catalog_id`, `user_id`, `period_start`, `period_end`, `expected_days`, `target_value`, `progress_value`, `status` (pending/completed/excused/expired), `xp_awarded`, `detail` JSON | Per user per period progress |
| `xp_events` | `user_id`, `event_key`, `source_type`, `source_id`, `points`, `period_month` | Immutable XP ledger (idempotent) |
| `user_stats` | `user_id` PK, `xp_total`, `level`, `current_streak`, `best_streak`, `last_streak_date` | Fast read for UI |
| `badges` | `key` PK, `title`, `description`, `icon`, `role_scope` | Badge catalog |
| `user_badges` | `user_id`, `badge_key`, `awarded_at` | Earned badges |

Unique constraints:
- `challenge_instances (user_id, catalog_id, period_start)`
- `xp_events (user_id, event_key, source_type, source_id)`
- `user_badges (user_id, badge_key)`

Indexes: `xp_events(user_id, period_month)`, `challenge_instances(user_id, period_end)`, `user_stats(level)`.

### 9.2 Services

`app/services/business_day_service.py` (Phase 1, ✅ implemented):

```python
resolve_day(db, employee_id, date) -> DayInfo
resolve_day_for_user(db, user_id, date) -> DayInfo
business_days(db, employee_id, start, end) -> list[date]   # 2 bulk queries, not per-day
expected_days(db, employee_id, start, end) -> int
week_bounds(date) -> (monday, sunday)
today_in_org_timezone(settings_map) -> date
parse_working_days(raw) / parse_holiday_calendar(raw)
```

`app/services/challenge_service.py` (Phase 3):

```python
award_xp(db, user, event_key, source_type, source_id)
progress_missions(db, user, period)
update_streak(db, user, today)
compute_leaderboard(db, scope, period) -> list
finalize_week(db) / finalize_month(db)
```

Pure functions (date math) separate rahenge taaki unit test aasaan ho.

### 9.3 Naye API endpoints: `app/api/challenges.py`

```
GET   /api/challenges/me            → stats + today/weekly missions + badges
GET   /api/challenges/leaderboard   → team/department (opt-in)
PATCH /api/challenges/preferences   → opt-in/out
GET   /api/challenges/calendar?month=YYYY-MM → business days / holidays (debug view)
```

Admin ke liye Config Center tab "Challenges" (Phase 3): XP values, caps, cutoff, target %, badge catalog on/off.

### 9.4 Integration hooks (~8 jagah)

| Hook | event_key | XP |
|---|---|---|
| EOD submit (`eod-single`, bulk EOD commit) | `eod_submitted` / `eod_on_time` | 10 |
| Scrum commit | `scrum_submitted` | 10 |
| Task completed on time | `task_completed_on_time` | 25 |
| Task verified | `task_verified` | 5 |
| Blocker resolved | `blocker_resolved` | 15 |
| HR evaluation decision | `hr_evaluation_submitted` | 20 |
| PMO evaluation decision | `pmo_evaluation_submitted` | 20 |
| Monthly gate approve | `monthly_gate_approved` | 25 |
| HRMS upload commit | `hrms_uploaded` | 15 |

Sab hooks `award_xp()` call karenge with source ids → idempotent.

### 9.3 Scheduler (existing worker)

- `challenge_daily`: streak update + daily missions (har raat, org timezone ke hisaab se).
- `challenge_weekly`: Monday 00:10 → last week finalize + new instances generate + digest email.
- `challenge_monthly`: 1st of month → season close, badges, leaderboard snapshot.

### 9.4 Migration

- 1 alembic revision (6 tables + indexes + unique constraints).
- Config Center me naye settings: `challenge_enabled`, `challenge_target_pct`, `challenge_daily_xp_cap`, `challenge_eod_cutoff`, `challenge_backdate_days`, `challenge_streak_freeze_on_leave`, `challenge_leaderboard_enabled`, `holiday_calendar`.

---

## 10. Test matrix (challenge + working days)

| # | Test | Expected |
|---|---|---|
| 1 | 6-day week (mon–sat), no holiday | expected_days=6, target=6 |
| 2 | 6-day week + 1 holiday | expected_days=5, target=5 |
| 3 | 5-day week + 1 holiday | expected_days=4, target=4 |
| 4 | Holiday mid-week | streak freeze, na toota na badha |
| 5 | Approved leave | excused, mission denominator se out |
| 6 | Absent day | EOD mission me excused, streak freeze |
| 7 | Weekend (mon–fri org) | no streak change |
| 8 | HRMS "weekend" on working Saturday (6-day org) | business day (working_days wins) |
| 9 | HRMS "holiday" on working Saturday | holiday |
| 10 | Full week leave | mission excused, no XP |
| 11 | Half-day | 1 din count |
| 12 | Timezone: 23:59 IST EOD | org timezone date |
| 13 | Backdated EOD beyond window | mission me count nahi |
| 14 | Duplicate commit | XP double nahi |
| 15 | Daily XP cap | cap ke baad XP nahi |
| 16 | Employee scoping | sirf apna stats |
| 17 | Leaderboard opt-out | board par nahi |
| 18 | Leaderboard 5-day vs 6-day teams | completion % se fair |
| 19 | Mission period boundary | unique constraint, no duplicate instance |
| 20 | Holiday calendar + HRMS holiday same day | ek hi din count |

---

## 11. Phases & effort (1 dev)

| Phase | Kaam | Effort | Status |
|---|---|---|---|
| **0. Review & rules lock** | Yeh doc review, decisions final | 1 din | ✅ Done (2026-12-10) |
| **1. Business-day resolver** | `resolve_day()` + pure date functions + unit tests (UI ke bina) | 1–2 din | ✅ Done (16 tests, 52 total passing) |
| **2. Simplification shell** | Nav collapse + Today view (4 roles) + employee EOD fix + redirect map | 3–4 din | ✅ Done (nav 17→8, Today for all roles, employee EOD allowed; 53 tests passing) |
| **3. Challenge backend** | Models + migration + service + 8 hooks + API + seed catalog + scheduler | 4–5 din | ✅ Done (6 tables, migration head `f3a4b5c6d7e8`, XP engine, 13 hooks, 3 APIs, nightly job) |
| **4. Challenge UI** | Challenge card, streak, badges, leaderboard drawer, celebration, CSS | 3–4 din | ✅ Done (Today card, streak/XP ring, badge shelf, drawer + team leaderboard, celebration, sidebar chip) |
| **5. Hardening** | pytest matrix, permissions, mobile polish, docs | 2–3 din | ✅ Done (74 tests, ruff/mypy clean, README corrected, mobile CSS) |
| **6. Optional** | Weekly email digest, kudos, team challenges, season history | 2–3 din | ✅ Done (kudos + XP, team targets, season history, weekly digest job) |

**Total MVP (0–5): ~14–19 working days.** Phase 1+2 pehle deliver honge (jaldi value), gamification baad me.

---

## 12. Kya nahi badlega

- HR/PMO scoring formulas aur evaluation records.
- RBAC/scoping rules (`app/core/scoping.py`).
- Audit logs, backups, sessions, 2FA, CSRF.
- MCP tools.
- Existing tests ka behaviour (naye tests add honge).

---

## 13. Risks & guardrails

- **Gamification forced lage** → professional vocabulary, opt-out, sirf 3 UI elements.
- **XP farming** → idempotency + caps + genuine actions only.
- **Employee privacy** → leaderboard opt-in/team-level, scoping preserved.
- **Extra complexity** → Today view existing APIs reuse; challenge engine separate service.
- **Scheduler duplicates** → unique constraints + idempotent jobs.
- **Adoption na ho** → pehle simplification, phir gamification; metrics se measure.
- **6-day vs 5-day unfairness** → percentage-based targets + completion-% leaderboard.

---

## 14. Locked decisions (2026-12-10)

| # | Decision | Value | Status |
|---|---|---|---|
| 1 | "Challenge" ka matlab | Missions + XP + Streak + Badges (+ opt-in leaderboard) | ✅ Locked |
| 2 | Working week | Configurable (5/6/7-day) via `working_days` setting | ✅ Locked |
| 3 | Holiday source | Config Center holiday calendar + HRMS `holiday` status | ✅ Locked |
| 4 | Employee login | Keep (self-service EOD, tasks, reports, challenges) | ✅ Locked |
| 5 | Leaderboard | Team/department-only; individual board default off | ✅ Locked |
| 6 | Priority | Simplification pehle, phir challenge engine | ✅ Locked |
| 7 | UI language | English (Hinglish hints / i18n baad me) | ✅ Locked |

> Phase 0–6 complete: **86 backend tests passing**, JS modules parse + render smoke checked, ruff/mypy clean. All planned phases shipped.

---

## 15. Addendum (2026-12-10): Config UX, AI provider pool & SMTP

| Item | Delivered |
|---|---|
| Toast position | Bottom-center across the whole app (was top-right). |
| False success toasts | Saves only report actually changed values; a no-op shows an info toast; unknown keys and non-numeric values are rejected with a clear message (400, never a 500). |
| AI configuration | Up to **5 providers** (`ai_providers` table, migration `h5c6d7e8f9a0`): encrypted keys, masked display, eye toggle for newly typed keys (stored key is never returned), fetch models, model picker, test connection, save & activate, edit, deactivate, delete. |
| Round-robin | `get_next_provider()` picks the least-recently-used **active** provider; used by `POST /api/ai/ask`. |
| SMTP UX | Dedicated card in Data Sources & Notifications: grouped fields, masked password + eye, Save/Test buttons with spacing, configured status chip, inline test result. |
| Smart Assist | "Ask Fryday" now calls the provider pool with **aggregate, read-only** context (no employee names/emails). |
| Button spacing | Shared `.btn-group` (8px gap) in all new configuration UIs. |
| Tests | **86 passing** (6 new AI-provider tests: CRUD/limit/masking, permissions, model fetch/test, rotation, ask round-robin, settings validation). |
