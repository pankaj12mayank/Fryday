# Product Requirements Document (PRD) & A–Z Workscope
## Fryday — HR & PMO Operations Intelligence Platform
**Tagline:** *HR and PMO operations, audited end to end.*  
**Version:** 2.0 (Evolution from TeamPulse v1.0 Baseline)  
**Product Classification:** Internal HR & PMO Operations, Automation & Performance Governance SaaS  

---

## 1. Executive Summary & Product Positioning

### 1.1 Problem Statement
Daily engineering and operations teams generate scattered updates across **Scrum sheets/PDFs, HRMS Excel exports, daily EOD messages, and task trackers**. HR and Project Managers spend **60–90+ minutes daily** chasing missing EODs, parsing messy PDFs, mapping Excel columns, matching nicknames to employees, manually cross-checking attendance against work logs, and drafting monthly review remarks.

### 1.2 Solution: Fryday
**Fryday** is a centralized HR & PMO operations platform designed to **cut daily management work by ~80%** so humans spend **10–15 minutes per day reviewing exceptions only**, while the system automates collection, matching, scoring calculations, clean approvals, digest alerts, and report generation.

### 1.3 Brand & Positioning Rules
- **Product Name:** `Fryday` (replaces internal codename `TeamPulse` across UI, codebase, Docker containers, volumes, emails, exported PDFs/Excels, and documentation).
- **No "AI" Brand Label:** Product branding avoids `"AI"` buzzwords; optional intelligent capabilities appear strictly under a neutral UI name: **Smart Assist**.
- **Pre-Launch Business Action:** Domain (`fryday.*`), trademark conflicts, and similar brand spellings must be verified externally prior to public rollout.

---

## 2. Target Users, Personas & 3-Role Security Model

Employees **do not log into Fryday**. Employees exist strictly as **directory entities** whose operational footprint is ingested from Scrum, HRMS, EOD, and task sources.

### 2.1 Role Consolidation (`5 Roles → 3 Roles`)
| Role Key | Display Name | Scope | Primary Responsibility |
|---|---|---|---|
| `super_admin` | **Super Admin** | Organization-wide | Full access, Config Center, DB Backup/Restore, User/Role governance, Final Monthly Sign-Off |
| `project_manager` | **Project Manager (PM)** | Assigned Projects (`pmo_owner` / `project_manager_assignments`) | Scrum/Bulk EOD ingestion, Tasks/Blockers, Delivery exceptions, 8-Param PMO Evaluation, PM Sign-Off, Config & User management |
| `hr` | **HR** | Organization-wide (HR Domain) | Employee Directory CRUD/Import, HRMS Excel uploads, Attendance/Leave exceptions, 6-Param HR Evaluation, HR Sign-Off |
| *(removed)* | *Employee* | Directory record only | No login credentials; appears in profiles, metrics, digests, and reports |

### 2.2 Complete Role Permission Matrix
| Module / Capability | Super Admin | Project Manager (PM) | HR |
|---|---|---|---|
| **Users, Roles & Sessions** | Full (All roles) | Full *(with Anti-Escalation Guard: cannot create/promote/edit Super Admin)* | View only |
| **Config Center (All 13 Tabs)** | Full | Full | View only |
| **Database Backup & Restore** | Full | Denied (`403`) | Denied (`403`) |
| **Audit Logs** | Full | Scoped to own projects & actions | View only |
| **Employee Directory** | Full CRUD + Import | View & link employees assigned to PM's projects | Full CRUD + Import (All) |
| **Scrum Upload & Bulk EOD** | Full (All projects) | Own projects only | Denied (`403`) |
| **HRMS Excel Upload** | Full | Denied (`403`) | Full |
| **Tasks, Blockers & Delivery** | Full (All projects) | Own projects only | View only |
| **PMO Evaluation (8 Parameters)** | View & Approve | Score & Approve (Own projects) | View only |
| **HR Evaluation (6 Parameters)** | View & Approve | View only | Score & Approve (All) |
| **Daily Monitoring Cockpit** | All Exceptions | Delivery Exceptions (Own projects) | Attendance & Leave Exceptions |
| **Monthly Sign-Off** | **Final Sign-Off** | **PM Sign-Off** (Own projects) | **HR Sign-Off** |
| **Reports & Exports** | All Org Reports | Own-project Reports & Dossiers | HR, Attendance & HR Monthly Reports |
| **Smart Assist & MCP Config** | Full | Full (Project-scoped MCP tokens) | Use permitted helpers only |

### 2.3 Critical Security Guardrail (Anti-Privilege Escalation)
Because PMs hold administrative privileges over project operations and team user accounts, a mandatory guard ensures **only `super_admin` can create, modify, promote to, deactivate, or delete `super_admin` accounts** and view/edit Super Admin backup/restore controls.

---

## 3. Core Functional Requirements

### 3.1 Employee Directory & Strict Identity Matching
- **Zero Synthetic Data:** Fresh installs create only the bootstrap `super_admin` account; zero dummy employees are seeded.
- **Matching Priority:** `Employee Code` (Primary) → `Work Email` → `Exact Full Name` → `Saved Aliases`.
- **No Guessing Rule:** Ambiguous matches (`>1` candidate) never auto-merge; UI presents ranked candidates for 1-click confirmation. Confirmed resolutions automatically append the alias to `employee.aliases` (**Alias Auto-Learning**).
- **Project Linking:** Super Admin or PM links employees to projects (`employee_project_assignments`) with allocation percentages (`>100%` or `0%` flagged in Daily Cockpit).

### 3.2 Automated & Manual Document Ingestion
1. **Scrum Ingestion (PDF / Excel / CSV + Drive/Sheets Watch)**
   - Extracts employee name/code, project, today plan, yesterday work, completed/pending tasks, blockers/adhocs, expected delivery date, and status.
   - Supports Google Sheets PDF tables (`PyMuPDF`), raw text fallback, scanned PDFs (`Tesseract OCR`), and `.xlsx/.xls/.csv` with reusable column mappings.
   - Auto-syncs from configured Google Drive folder or Google Sheet on schedule; low-confidence rows route to human review queue.
2. **HRMS Attendance Ingestion (Excel / CSV + Saved Templates + Auto-Import)**
   - Extracts attendance date, status (`present`, `absent`, `on_leave`, `wfh`, `half_day`, `holiday`, `weekend`), check-in/out, working hours, late minutes, leave type/status/balance.
   - Supports saved column-mapping templates and scheduled ingestion.
   - **Historical Immutability Guard:** Duplicate batches (`type + date + SHA-256`) are blocked; existing date records are never overwritten without explicit `overwrite_existing=true`.
3. **EOD Ingestion (Bulk Text / TXT / CSV + Google Form / Email Reply)**
   - Separates multi-employee digests into structured fields (`completed`, `pending`, `blockers`, `next_day_commitments`, `hours_logged`, `missing_information`).
   - Supports automated collection from Google Form sheet responses or IMAP email replies; PM reviews missing EODs and flagged items.
4. **Upload Security Validation (All Uploads)**
   - Filename sanitization (no path traversal), strict extension whitelist, max size cap, empty-file rejection, and binary magic-byte / encoding inspection (`%PDF-`, `PK`, OLE2, clean UTF-8/CSV without `<script>` or null bytes).

### 3.3 Daily Exception Monitoring & Auto-Approval
- **Scheduled Daily Pulse:** Computes daily HR & PMO scores automatically at configured time (also manually triggerable).
- **Deterministic Auto-Approval Engine:** Clean records matching Super Admin/PM rules (e.g., on-time attendance, Scrum + EOD present, 0 overdue tasks, 0 blockers) are auto-approved with `AUTO_APPROVED_BY_RULE` + exact rule reason written to `audit_logs`.
- **Morning Exception Digest:** Concise digest sent to HR (Attendance/Leave) & PMs (Delivery/Scrum/EOD for own projects) summarizing: `Total Clean`, `Auto-Approved Count`, and `Top Exceptions Requiring Review`.
- **9 Exception Queues + Evidence Drawer:**
  1. Missing EOD
  2. Late EOD Submissions
  3. Delayed Tasks
  4. New Blockers
  5. Unassigned Tasks / Unmatched Entries
  6. Resource Allocation Issues (`0%` or `>100%`)
  7. HRMS Attendance Discrepancies
  8. Unresolved Escalations
  9. Scrum vs EOD Mismatches
- Reviewers resolve items in the slide-over **Evidence Drawer** showing linked HRMS + Scrum + EOD proof.

### 3.4 Strictly Separated HR & PMO Evaluations (Human-Scored)
- **HR Evaluation (6 Parameters, Scale 1–5):**
  1. `Authority`
  2. `Punctuality` *(cites verified HRMS data)*
  3. `Responsiveness`
  4. `Leave Management` *(cites HRMS/Leave logs)*
  5. `People Conflict Management`
  6. `Workplace Behaviour`
- **PMO Evaluation (8 Parameters, Scale 1–5):**
  1. `Daily Scrum Management`
  2. `Scrum EOD Submission`
  3. `Adhoc Management`
  4. `Task Switching Management`
  5. `Resource Allocation`
  6. `Delivery Time Response`
  7. `Quality of Work`
  8. `Overall Work Performance`
  *(Each tracks 1–5 Score, Monthly Evidence, Expected Result, Actual Result, Reviewer Remarks, Improvement Areas.)*
- **Non-Negotiable Rule:** Subjective scores are **never** decided by AI; Smart Assist only drafts cited text tagged `DRAFT` that humans must verify/edit.

### 3.5 Monthly Rollup & 3-Gate Final Sign-Off
1. Scheduled or manual Monthly Rollup computes objective monthly facts (`working_days`, `present_days`, `late_days`, `absent_days`, `leave_days`, `scrum_compliance_pct`, `eod_compliance_pct`, `tasks_assigned/completed/on_time_pct`).
2. Composite score applies configured `HR Weight % + PMO Weight % = 100%`.
3. **3 Sign-Off Gates:**
   - **HR Sign-Off** (`hr` or `super_admin`)
   - **PM Sign-Off** (`project_manager` for own projects or `super_admin`)
   - **Final Sign-Off** (`super_admin`) → locks status as `finalized`.

### 3.6 Reports & Exports (Measured Data vs Reviewer Observations)
Every report explicitly separates **Section A: Measured Data (Objective Facts)** from **Section B: Reviewer Observations & Approved Rating**.
- **Individual Employee Monthly Report** (`PDF` & `Excel`)
- **Complete Monthly Team Report** (`Excel` & `CSV`)
- **HR Monthly Report** (`PDF` & `Excel`)
- **PMO Monthly Report** (`PDF` & `Excel`)
- **Management Summary PDF** (executive rollups + optional Smart Assist narrative built strictly from locked numbers)
- **Daily Exception / Attendance / Task Reports** (`PDF`, `Excel`, `CSV`)
- **Scheduled Report Delivery:** Automated email distribution on configured cadence after finalization.

---

## 4. Smart Assist Module (AI Helpers with Strict Guardrails)

| Capability | Function | Guardrail |
|---|---|---|
| **Smart Extraction** | Extracts Scrum/EOD/HRMS data from noisy PDFs, scans, and emails | Confidence score per row; below threshold routes to human review |
| **Name Match Suggestions** | Matches nicknames/short names against Employee Directory | Suggests candidates only; never auto-merges ambiguous identities |
| **Exception Triage** | Summarizes 9 exception queues into prioritized 3-line briefs | Every claim links directly to DB record IDs |
| **Remark Drafts** | Drafts parameter remarks, strengths, and improvement areas | Only cites stored evidence; marked `DRAFT`; requires human edit/confirm |
| **Ask Fryday** | Natural-language Q&A over live data | Translates to whitelisted read-only views strictly inside caller's role & PM project scope |
| **Early Warning Engine** | Flags delay risk, recurring tardiness, blocker buildup | Explainable rule thresholds configured in Config Center (no black box) |
| **Report Narrative** | Writes executive summary prose for Management PDF | Reads locked deterministic numbers only |

**Smart Assist Safety Controls:**
- Per-feature `ON/OFF` toggles in Config Center.
- Pluggable providers (OpenAI / Gemini / Anthropic / compatible endpoint); API keys encrypted at rest (`Fernet`).
- Monthly USD budget limit with automatic kill-switch upon reaching cap.
- PII minimization (internal employee IDs sent externally instead of email/personal identifiers where possible).
- Complete `ai_audit_logs` & `ai_usage_logs` (who, feature, cited records, tokens, cost, timestamp).

---

## 5. Unified Config Center (13 Tabs)

Single administration screen (`Super Admin` & `PM` editable [with PM Super-Admin guard]; `HR` read-only). All edits log `old → new` diffs in `audit_logs` and require confirmation for critical rules.

1. **Organization:** Company name, timezone, working days, holiday calendar CRUD.
2. **Users & Scope:** User management (`super_admin`, `project_manager`, `hr`), PM ↔ Project ownership, Employee ↔ Project linking, session timeouts, password rules, 2FA toggle.
3. **Scoring:** HR/PM weight split (must sum to 100%), parameter labels, 1–5 scale labels, performance band cutoffs.
4. **Attendance Rules:** Standard check-in time, grace period, late severity thresholds, half-day/WFH rules.
5. **Auto-Approval Rules:** Clean-record conditions authorizing automatic daily approval with audit reason.
6. **Data Sources:** Google Drive folder IDs, Google Sheet URLs, IMAP/Gmail inbox filters, saved column-mapping templates, overwrite guard policy.
7. **Schedules:** Cron schedules for Drive/Sheet/Email ingestion, Daily Pulse compute, Morning Digest, Monthly generation, scheduled report emails, nightly backup.
8. **Notifications:** Encrypted SMTP config, Slack webhook, WhatsApp webhook, alert routing rules.
9. **Smart Assist:** Feature toggles, LLM provider/model, encrypted key vault, confidence threshold, monthly cost budget meter.
10. **MCP:** Fryday MCP Server toggle, scoped token issue/revoke, external MCP connectors, per-tool toggles & rate limits.
11. **Data & Backup:** Retention days, backup storage target (Local + R2/B2), manual backup, download & atomic restore.
12. **Security:** Audit log retention, IP allowlist, login lockout policy, CSRF/CORS origins.
13. **Branding:** Custom logo, favicon, theme colors, email templates/header (`Fryday` default).

---

## 6. Fryday MCP Server & External Connectors

### 6.1 Fryday MCP Server (Role & Project-Scoped Tools)
| MCP Tool | Authorized Roles | Access Type | Controls |
|---|---|---|---|
| `get_missing_eods` | Super Admin, PM, HR | Read-only | PM filtered to own projects |
| `get_daily_pulse_digest` | Super Admin, PM, HR | Read-only | Domain & project scoped |
| `get_employee_monthly_evidence` | Super Admin, PM, HR | Read-only | Cited facts only |
| `draft_and_email_report` | Super Admin, PM, HR | Confirm-Write | Two-step dry-run + explicit confirmation token |
| `run_daily_pulse` | Super Admin, PM, HR | Confirm-Write | Preview scope + explicit confirmation token |
| `get_system_config_and_health` | Super Admin only | Read-only | Secrets masked |

### 6.2 External Connectors
Google Drive & Sheets (Scrum auto-fetch), Gmail/IMAP (HRMS & EOD attachments), Slack/WhatsApp (Digests & reminders), Google Calendar (Holidays sync).

### 6.3 MCP Security Prohibitions
- **Zero** delete tools, **zero** restore tools, **zero** user/role modification tools, **zero** raw SQL execution.
- Per-token expiration/revocation, rate limiting, and 100% `audit_logs` capture.

---

## 7. Non-Functional Requirements & Deployment Architecture

### 7.1 Security & Compliance
- **Auth:** `bcrypt` hashing (12 rounds), configurable password complexity, optional TOTP 2FA, login attempt lockout.
- **Sessions & CSRF:** DB-backed revocable `user_sessions` (`jti`), `HttpOnly` + `SameSite=Lax` + `Secure` cookies, double-submit `X-CSRF-Token`, strict Origin/CORS allowlist.
- **Headers & Logging:** `CSP`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `HSTS`, `X-Request-ID`, structured rotating logs, safe JSON `500` error handler.
- **Backups:** SHA-256 verified ZIP snapshots + nightly encrypted offsite upload (**Cloudflare R2** / **Backblaze B2** free tiers) + atomic transactional restore + monthly restore test SOP.

### 7.2 Production Docker Stack (Target: >= 2 GB RAM VPS)
- `db`: `postgres:16-alpine` (internal network, persistent volume `fryday_pgdata`).
- `app`: Python 3.11 + FastAPI + Uvicorn + PyMuPDF + Tesseract OCR + Pandas + ReportLab (`fryday_uploads`, `fryday_backups`).
- `worker`: Dedicated background scheduler for polling connectors, Daily Pulse, digests, scheduled emails, and nightly backups.
- `proxy`: **Caddy 2** (`caddy:2-alpine`) providing zero-config automatic free Let's Encrypt HTTPS + HTTP→HTTPS redirect + security headers.
- **Ops & CI/CD:** Cloudflare Free DNS, GitHub Actions image build (`docker compose pull && docker compose up -d`), UptimeRobot monitoring `GET /api/health`, secrets stored solely in server `.env`.

---

## 8. A–Z Workscope & Phased Implementation Roadmap

### Baseline Already Verified in Repo (`TeamPulse` → Reusable Core)
- Core 28-table PostgreSQL schema + Alembic chain (`90008f0e1528` → `a1b2c3d4e5f6`).
- FastAPI REST APIs, bcrypt + DB session revocation + CSRF + magic-byte upload security + ZIP backup/restore.
- PyMuPDF Google Sheets Scrum PDF/Excel + OCR parser, Pandas HRMS parser + column mapping, Bulk EOD parser, no-guess matcher.
- 6-param HR & 8-param PMO human evaluations, 9-exception Daily Cockpit, Monthly dual/3-gate rollups, Measured-vs-Observations PDF/XLSX/CSV reports, Vanilla JS + Chart.js responsive SPA.

### Execution Phases
1. **Phase 1 — Rebrand, 3 Roles & Project Scoping:** Rename `TeamPulse` → `Fryday`; migrate 5 roles → 3 (`super_admin`, `project_manager`, `hr`); drop employee login; add `project_manager_assignments` + PM project-scoping across all queries + PM Anti-Super-Admin Escalation Guard; update RBAC tests.
2. **Phase 2 — 13-Tab Config Center & Advanced Security:** Build `Fernet` encrypted secrets vault, new config tables (holidays, auto-approval rules, data sources, schedules, notifications, security, branding), full 13-tab Config Center UI with audit diffs, login lockout, IP allowlist, optional 2FA.
3. **Phase 3 — Background Worker, Auto-Ingestion & Morning Digest:** Build `worker` container + `job_runs` observability; persist column-mapping templates + alias auto-learning; wire Drive/Sheets, Google Forms & Gmail ingestion + Slack/WhatsApp/SMTP digest & scheduled report emails; build deterministic Auto-Approval rule engine.
4. **Phase 4 — Smart Assist (7 Capabilities):** Build provider-agnostic LLM gateway with PII minimization, monthly budget circuit breaker, `ai_usage_logs`/`ai_audit_logs`; implement Smart Extraction boost, Name Match Suggestions, Exception Triage, Cited `DRAFT` Remark Drafts, Scoped Ask Fryday, Rule-First Early Warnings, Report Narrative.
5. **Phase 5 — Fryday MCP Server:** Expose 6 strictly scoped read / confirm-write tools with per-PM scoped tokens, rate limiting, and audit logging.
6. **Phase 6 — Caddy Auto-HTTPS, Offsite R2/B2 Backups & Final QA:** Configure Caddy TLS proxy, nightly encrypted offsite backups, GitHub Actions CI/CD, and execute complete `pytest` + multi-role Playwright E2E verification on clean VPS/Docker environment.

---

## 9. Success Metrics & Acceptance Criteria
- **Operational Efficiency (Measure Post-Rollout):** Track minutes/role/day via `audit_logs` timestamps; target **~75–90% reduction** in manual ingestion, matching, clean-record approvals, and report generation time.
- **Security & Data Integrity:** `100%` project isolation verified for PMs; `0` privilege escalation paths; `0` AI-assigned scores/approvals; `100%` checksum verification on backup & restore tests.
- **Release Gate:** Zero critical/high QA failures across `pytest` API/service regression, clean Docker migration/deploy, and multi-viewport (`1440px`, `768px`, `390px`) Playwright E2E checks.
