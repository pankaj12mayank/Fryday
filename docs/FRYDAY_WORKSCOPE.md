# Fryday – A-to-Z Product Evolution Workscope

> **Historical planning document (2025–2026).** This is the original scope/specification that drove the build. Several forward-looking items here (e.g. Nginx, 5 legacy roles, employee-login removal) were superseded during implementation. For the **current** architecture, roles, deployment and operations, use `README.md` and `docs/AUDIT_REPORT.md`.

**Product Name**: Fryday *(migrating from internal codename TeamPulse)*  
**Tagline**: *HR and PMO operations, audited end to end.*  
**Positioning**: Zero-fluff HR & PMO Performance Operations Platform that automates routine Scrum, HRMS, and EOD busywork so HR & Project Managers only spend time resolving true exceptions—with **no "AI" branding** in the product name (intelligent helpers appear under a neutral **Smart Assist** label).  
**Document Purpose**: Complete A-to-Z functional, technical, security, infrastructure, and rollout workscope built directly on top of the existing `TeamPulse` codebase (`m:\GUC\TeamPulse`), detailing exact delta changes, new modules, guardrails, risks, and phased execution plan. *(Scope & architecture specification only — no code changes included yet.)*

---

## 1. Strategic Decisions & Baseline Migration Scope

### 1.1 Rebranding & Identity (`TeamPulse` → `Fryday`)
- **Full Code & Asset Rename**:
  - UI copy, titles, `<title>`, brand marks (`TP` → `FR`), page headers, email subjects/footers, PDF/Excel report headers, and exported filenames (`teampulse_*` → `fryday_*`).
  - Docker container names (`teampulse_db` / `teampulse_web` → `fryday_db` / `fryday_web` / `fryday_worker` / `fryday_caddy`), Docker volumes, environment variable prefixes/defaults (`INITIAL_ADMIN_EMAIL=admin@fryday.app` or configurable domain), FastAPI `APP_NAME`, logger names, and all documentation (`README.md`, `docs/*`).
- **Pre-Launch Business Check (Non-Engineering)**:
  - Business owner to verify `fryday.*` domain availability, trademark conflicts, and similar brand spellings (`Friday`, `Fryday`, etc.) prior to public launch.

### 1.2 Employee Login Removal
- **Change**: Remove the `employee` user role entirely from authentication (`users` / `UserRole`).
- **New Behavior**: Employees exist solely as master directory records in `employees` (and related HR/PMO/task/upload/evaluation/report tables). They receive operational data via Scrum, HRMS, and EOD ingestion, and receive approved/scheduled reports via HR/PM/Email if configured—never logging into the web UI.
- **Migration Impact**: Any existing `users` rows with `role = 'employee'` will be deactivated/archived or removed during migration; `employee_dashboard` remains an internal 360° Employee Profile screen for HR, PM, and Super Admin.

---

## 2. Three-Role Security & Project-Scope Architecture

### 2.1 Role Consolidation Mapping (`5 Roles → 3 Roles`)
| Previous Role (`TeamPulse`) | New Role (`Fryday`) | Sign-Off Authority Retained |
|---|---|---|
| `admin` | **`super_admin`** (Super Admin) | Final Monthly Sign-Off + Full System Authority |
| `pmo` + `manager` | **`project_manager`** (Project Manager / PM) | PM Monthly Sign-Off + Project-Scoped Operations |
| `hr` | **`hr`** (HR) | HR Monthly Sign-Off + Organization-Wide HR Operations |
| `employee` | *Removed from login* | Stored strictly as `Employee` directory records |

### 2.2 Complete Permission Matrix
| Functional Area | Super Admin | Project Manager (PM) | HR |
|---|---|---|---|
| **Users, Roles, Sessions** | Full (All roles including Super Admin) | Full (**with recommended Anti-Escalation Guard** — see 2.3) | Read-only |
| **Config Center (Settings, Weights, Rules)** | Full | Full | Read-only |
| **Database Backup & Restore** | Full | Blocked | Blocked |
| **Audit Logs** | Full (All events) | Scoped to own projects + own PM actions | Read-only (Org / HR scope) |
| **Employee Directory** | Full CRUD + Import | View & link **own projects' employees**; can link employees to PM's projects | Full CRUD + Import (All employees) |
| **Scrum Upload & Bulk EOD** | Full (All projects) | **Own projects only** | Blocked |
| **HRMS Upload** | Full | Blocked | Full |
| **Tasks, Blockers & Delivery** | Full | **Own projects only** | Read-only |
| **PMO Evaluation (8 Parameters, 1–5)** | View & Approve (Final/Override) | Score & Approve (**own projects' employees**) | Read-only |
| **HR Evaluation (6 Parameters, 1–5)** | View & Approve (Final/Override) | Read-only | Score & Approve (All employees) |
| **Daily Monitoring Cockpit** | All exceptions (Org-wide) | **Delivery exceptions** (own projects) | **Attendance & Leave exceptions** |
| **Monthly Sign-Off** | **Final Sign-Off** (after/with HR & PM) | **PM Sign-Off** (own projects' employees) | **HR Sign-Off** |
| **Reports & Exports** | All reports (Org-wide) | **Own projects** reports & dossiers | HR, Attendance & HR Monthly reports |
| **Smart Assist & MCP Config** | Full | Full (with PM project token scope) | Use allowed features only |

### 2.3 Critical Security Architecture & Guards
1. **Recommended Anti-Privilege-Escalation Guard (PM vs Super Admin)**:
   - *Identified Risk*: Giving PMs unrestricted access to Users & Roles would allow a PM to promote themselves or another account to `super_admin`, bypassing project-isolation and backup/restore boundaries.
   - *Recommended Guard*: While PMs retain full management over `project_manager` and `hr` users (and project assignments), **PMs cannot create, modify, promote to, deactivate, or delete `super_admin` accounts**, nor assign `super_admin` permissions in Config/MCP. Only `super_admin` can manage `super_admin` accounts. *(Final toggle/confirmation during implementation phase.)*
2. **Project-Level Data Isolation for PMs**:
   - Enforce a centralized `scope_for_user(db, user)` query filter across Employees, Scrum, EOD, Tasks, Blockers, Daily Cockpit, Evaluations, Reports, Ask Fryday, and MCP Tools:
   - Introduce explicit **PM–Project ownership** (`projects.pmo_owner_id` + support for multi-PM project assignment table `project_manager_assignments` so one PM can own multiple projects and one project can have co-PMs if needed).
   - Employees linked via `employee_project_assignments` (managed by Super Admin or PM) define which employees a PM can see, upload for, evaluate, and export.
3. **Carry Forward Hardened Security Baseline**:
   - Keep `bcrypt` password hashing + complexity rules, DB-backed revocable `user_sessions`, double-submit CSRF validation, strict magic-byte/extension upload checks, security HTTP headers (`CSP`, `X-Frame-Options`, `nosniff`, `HSTS`), and immutable `audit_logs`.
   - **New Security Additions from Config Center**: Configurable session timeout, optional **TOTP 2FA** (or email OTP), failed-login lockout/rate limits, optional IP allowlist middleware, and configurable audit log retention purge job.

---

## 3. Target Automation Workflow (80% Manual Work Reduction)

### 3.1 Manual vs Automated Baseline Comparison
| Workflow Step | Current State (`TeamPulse`) | Target State (`Fryday`) | Estimated Savings |
|---|---|---|---|
| **1. Scrum Collection** | Manual daily PDF/Excel upload + preview + confirm | Watch configured **Shared Google Drive folder / Google Sheet**, auto-pull & extract; only low-confidence rows route to human review | ~85% |
| **2. HRMS Attendance** | Daily manual Excel upload + column mapping | **Saved reusable column-mapping templates** + scheduled auto-import from Drive/Email/Watch folder | ~85% |
| **3. EOD Collection** | PM manually pastes team digest & fixes splits | Auto-ingest from **Google Form response sheet or Email replies**; PM only sees missing EODs & blockers | ~80% |
| **4. Name Matching** | Ambiguous/short names resolved repeatedly | **Alias auto-learning** (approved resolutions saved to `employee.aliases` + Smart Assist suggestions); only genuinely ambiguous names trigger confirmation | ~75% |
| **5. Daily Pulse** | Manual `Compute` button + inspecting 9 tabs | **Scheduled computation** (e.g., 19:00) + **Single Morning Digest** (UI + Slack/WhatsApp/Email) showing top exceptions | ~80% |
| **6. Clean Records** | Manual `Bulk Approve` clicks | Deterministic **Auto-Approval Rules** auto-approve clean records and log exact rule ID & reason in `audit_logs` | ~90% |
| **7. Monthly Evaluation** | Manual parameter scoring + manual remarks | Factual metrics auto-populated; **Smart Assist** drafts subjective remarks/improvements from cited evidence (`Draft` badge); human edits & approves | ~70% |
| **8. Reports & Delivery** | Manual UI preview & export clicks | **Scheduled PDF/Excel generation & email delivery** upon monthly finalization or weekly cadence | ~90% |

*Measurement Plan*: Track per-role action timestamps in `audit_logs` (`ingestion_reviewed_at`, `cockpit_session_minutes`, `monthly_signoff_duration`) post-rollout to measure actual minutes/role/day against these baseline estimates.

### 3.2 Target Daily Flow
1. **Morning / Pre-Standup Auto-Ingestion**: Background worker pulls latest HRMS attendance, Scrum sheet/PDF, and EOD form/email submissions from configured Data Sources, applies saved column mappings, matches employees via Code → Email → Exact Name → Learned Aliases, and queues low-confidence/ambiguous rows.
2. **Scheduled Daily Pulse & Auto-Approval**: At configured evening/morning schedule, Daily Pulse computes HR & PMO scores. Records meeting 100% of configured `Auto-Approval Rules` (e.g., present on time, Scrum + EOD submitted, zero blockers, zero overdue tasks) are **automatically approved** with an explicit `AUTO_APPROVED_BY_RULE` audit record containing rule conditions matched.
3. **Morning Digest Delivery**: HR receives **Attendance & Leave Digest**; PM receives **Delivery & Scrum/EOD Digest** (for own projects only) via Email / Slack / WhatsApp + in-app Morning Digest card (`Clean count`, `Auto-approved count`, `Top Priority Exceptions`).
4. **Exception-Only Triage (5–10 min)**: HR and PM open **only the exceptions**, inspect proof in the Evidence Drawer, review/edit Smart Assist triage notes, record remarks, and resolve.
5. **Super Admin Escalation**: Super Admin steps in only for unresolved critical blockers, cross-domain conflicts, or Config Center adjustments.

### 3.3 Target Month-End Flow
1. **Last Day of Month (Scheduled)**: System calculates factual metrics (working/present/late/absent/leave days, Scrum %, EOD %, on-time delivery %, rework count) and locks monthly evidence snapshots.
2. **Smart Assist Drafting**: If enabled, Smart Assist drafts parameter evidence citations, remark drafts, and improvement areas labeled clearly as **`DRAFT – Requires Human Review`**.
3. **Human Scoring & Sign-Off**:
   - HR reviews/enters 6 HR parameters (1–5), edits remarks, and triggers **HR Sign-Off**.
   - PM reviews/enters 8 PMO parameters (1–5) for project staff, edits remarks, and triggers **PM Sign-Off**.
   - Super Admin performs **Final Monthly Sign-Off** (all 3 sign-offs recorded on `monthly_evaluations`).
4. **Auto-Delivery**: Finalized Management Summary PDF, HR/PMO monthly packs, and individual employee dossiers are generated and emailed per schedule.

---

## 4. Smart Assist Module (Human-Safe Intelligent Helpers)

**Design Principle**: *"Smart Assist suggests, summarizes, and drafts; Humans decide, score, and approve."*

| Smart Assist Feature | Capability & Workflow | Hard Guardrail |
|---|---|---|
| **1. Smart Extraction** | Parses messy PDFs, scanned images, non-standard Excel layouts, and free-form EOD emails/texts into structured Scrum/HRMS/EOD DTOs | Every extracted row gets `extraction_confidence` (0.0–1.0) & `extraction_method`. Rows below threshold (`configurable`, e.g., `<0.85`) require mandatory human review before commit |
| **2. Name Match Suggestions** | Suggests candidate employees for nicknames, typos, and partial names using fuzzy matching + learned aliases + LLM disambiguation | **Never auto-merges ambiguous matches**; presents ranked candidates with confidence for one-click human confirmation |
| **3. Exception Triage** | Condenses the 9 Daily Cockpit exception queues into a single prioritized action list + concise 3-line summary | Every bullet links directly to exact source record IDs (`HRMS #id`, `Scrum #id`, `EOD #id`, `Task #id`) |
| **4. Remark Drafts** | Drafts HR/PMO parameter remarks, strengths, and improvement areas + Employee monthly narrative | Built **only from cited DB evidence**; tagged `DRAFT`; backend rejects saving unmodified draft unless reviewer explicitly confirms/edits (`human_reviewed=true`) |
| **5. Ask Fryday** | Natural-language Q&A (e.g., *"Which project had the most late EODs this month?"*) converted to **read-only parameterized queries** | Restricted to **whitelisted read-only views/aggregates** & enforced strictly within the caller's role/project scope (`PM` cannot query other PMs' projects) |
| **6. Early Warning Engine** | Flags employees/projects trending toward sprint slippage, recurring tardiness, or accumulating unresolved blockers | **Rule-based & explainable first** (thresholds in Config Center, e.g., `>=3 late days in 7d` or `>=2 open blockers >48h`)—never an opaque black-box score |
| **7. Report Narrative** | Writes executive summary paragraphs for the Management Summary PDF | Deterministic metrics computed by SQL/Python; Smart Assist only formats prose around locked verified numbers |

### Smart Assist Governance, Privacy & Cost Controls
- **Per-Feature Toggle**: Each of the 7 Smart Assist capabilities can be switched `ON/OFF` independently in Config Center.
- **Pluggable Providers & Encrypted Keys**: Support OpenAI, Anthropic, Google Gemini, or local/OpenAI-compatible endpoints; API keys stored **encrypted at rest** (`Fernet` / AES-GCM derived from `SECRET_KEY` / dedicated `ENCRYPTION_KEY`) and masked in UI/responses (`sk-...****`).
- **Monthly Cost Cap & Circuit Breaker**: Track token usage & estimated USD cost in `ai_usage_logs`. When monthly spend hits configured `monthly_budget_usd`, Smart Assist disables automatically until budget is raised or next month begins.
- **PII Minimization**: Strip emails, phone numbers, and full names before outbound AI requests whenever internal IDs (`EMP-104`) suffice; re-hydrate display names locally on response.
- **Complete AI Audit Log (`ai_audit_logs`)**: Every call logs `user_id`, `role`, `feature_name`, `provider`, `model`, anonymized prompt summary, cited entity IDs, tokens/cost, and timestamp.

---

## 5. Unified Config Center (13-Tab Administration Screen)

Replaces scattered `.env` edits and bare key-value settings with a structured **13-Tab Config Center** (`Super Admin` & `Project Manager` full edit [subject to 2.3 PM guard]; `HR` read-only). Every save captures `old_value` → `new_value` in `audit_logs`, and high-impact changes prompt a confirmation modal.

| # | Tab Name | Configurable Controls |
|---|---|---|
| 1 | **Organization** | Company name, timezone (e.g. `Asia/Kolkata`), working days (`Mon–Fri`/`Sat`), holiday calendar CRUD |
| 2 | **Users & Scope** | User CRUD (`super_admin`, `project_manager`, `hr`), PM ↔ Project assignments, Employee ↔ Project linking, session idle/max timeout, password policy rules, 2FA toggle |
| 3 | **Scoring** | HR vs PM composite weight % (sum = 100), editable labels/descriptions for 6 HR & 8 PMO parameters, rating scale (1–5), performance band thresholds (`outstanding`, `exceeds`, `meets`, `needs_improvement`) |
| 4 | **Attendance Rules** | Standard check-in time, grace minutes, late arrival severity tiers, half-day minimum working hours, WFH handling rules |
| 5 | **Auto-Approval Rules** | Condition builder defining when Daily Pulse HR or PMO records qualify as "Clean" and auto-approve (with audit reason) |
| 6 | **Data Sources** | Google Drive watch folder IDs, Google Sheet URLs/tabs, EOD/HRMS Gmail/IMAP inbox filters, saved column-mapping templates library, default overwrite guard policy |
| 7 | **Schedules** | Background worker cron timings: ingestion sync frequency, Daily Pulse compute time, Morning Digest send time, monthly generation day, scheduled report email cadence, nightly backup time |
| 8 | **Notifications** | SMTP host/port/TLS/credentials (encrypted), Slack Incoming Webhook URL, WhatsApp Business/webhook endpoint, role-based alert routing matrix |
| 9 | **Smart Assist** | Master & per-feature toggles (all 7 features), LLM provider & model selector, encrypted API key vault, confidence threshold, monthly USD budget cap + current spend meter |
| 10 | **MCP** | Fryday MCP Server ON/OFF, scoped token issuance/revocation per role/PM, enabled external connectors (Drive, Sheets, Gmail, Slack/WhatsApp, Calendar), per-tool toggle & rate limit |
| 11 | **Data & Backup** | Data retention policy (upload files, logs, sessions), local vs S3/R2/B2 encrypted backup destination, manual backup trigger, backup archive download & restore |
| 12 | **Security** | Audit log retention days, IP CIDR allowlist, max failed login attempts & lockout duration, CSRF/CORS allowed origins |
| 13 | **Branding** | Upload custom logo, favicon, primary/secondary theme colors, email header/footer signature (`Fryday` default) |

---

## 6. Deployment & Infrastructure Architecture (Low-Cost Production Ready)

### 6.1 Docker Stack (`docker-compose.yml` Target)
1. **`db` (`postgres:16-alpine`)**: Persistent volume `fryday_pgdata`, healthcheck, internal Docker network only (not exposed publicly in production).
2. **`app` (`FastAPI + Uvicorn + PyMuPDF + Tesseract OCR`)**: Web UI + REST API + internal MCP endpoint; persistent volumes `fryday_uploads`, `fryday_backups`.
3. **`worker` (Scheduled Automation & Ingestion Runner)**: Runs APScheduler / lightweight Python async worker executing Drive/Sheet/Email polling, scheduled Daily Pulse, Auto-Approval, Morning Digest dispatch, Monthly generation, scheduled report emails, and nightly encrypted backup upload.
4. **`proxy` (`caddy:2-alpine` replacing/upgrading Nginx)**: Automatic Let's Encrypt **zero-config free HTTPS/TLS**, HTTP→HTTPS redirect, security headers, reverse proxy to `app:8000` (eliminating manual OpenSSL cert renewal).

### 6.2 Hosting Guidance & Cost Estimates *(Approximate — verify live provider pricing before signup)*
- **Minimum Specs**: **2 GB RAM / 1–2 vCPU** (needed so Tesseract OCR + Pandas + Postgres run comfortably without OOM).
- **Recommended Choice**: **Hetzner / DigitalOcean / Hostinger VPS (~$5–$7/mo)** for persistent reliability with sensitive HR/employee data. *(Free tiers like Oracle Always Free VM work if capacity is available and card-verified; free PaaS tiers like Render/Fly/Railway often sleep or lack RAM for OCR and persistent Postgres limits).*
- **DNS & Edge**: Cloudflare Free DNS (plus optional Cloudflare Access/WAF).
- **Automated Offsite Backups**: Nightly **encrypted** backup pushed to **Cloudflare R2** or **Backblaze B2** free tier, paired with a **monthly automated/documented restore drill**.
- **CI/CD & Uptime**: GitHub Actions builds container image on push → server updates via `docker compose pull && docker compose up -d`; free **UptimeRobot** pings `/api/health` every 5 minutes.
- **Secrets Discipline**: `.env` stored strictly on server (`chmod 600`), never committed to Git.

---

## 7. Fryday MCP Server & External MCP Connectors

### 7.1 Fryday MCP Server Architecture
Allows Super Admin and Project Managers (and HR for HR-scoped queries) to query Fryday safely from an external AI chat client (Claude Desktop, Cursor, internal chat bot) using **role- and project-scoped MCP Bearer tokens** issued in Config Center.

| MCP Tool Name | Allowed Roles | Mode | Scope & Safety Guard |
|---|---|---|---|
| `get_missing_eods` | Super Admin, PM, HR | **Read-only** | Returns missing EOD employees for date (`PM` filtered to own projects) |
| `get_daily_pulse_digest` | Super Admin, PM, HR | **Read-only** | Returns Daily Pulse summary + top exceptions within caller's domain/project scope |
| `get_employee_monthly_evidence` | Super Admin, PM, HR | **Read-only** | Returns cited attendance, Scrum, EOD, tasks, and scores (`PM` own projects only) |
| `draft_and_email_report` | Super Admin, PM, HR | **Confirm-Write** | Generates report draft first (`dry_run` preview); requires explicit `confirm_token` before emailing |
| `run_daily_pulse` | Super Admin, PM, HR | **Confirm-Write** | Previews target employee count; requires `confirm_token` to compute & apply rules |
| `get_system_config_and_health` | **Super Admin only** | **Read-only** | Returns sanitized config (no API keys/passwords) & `/api/health` metrics |

### 7.2 External MCP Connectors (Outbound Automation)
- **Google Drive & Google Sheets MCP / API**: Watch Scrum folders/sheets, fetch new tabs/files automatically.
- **Gmail / IMAP MCP / Connector**: Ingest HRMS Excel email attachments & EOD reply threads.
- **Slack / WhatsApp Webhook / MCP**: Push Morning Exception Digests & Missing EOD nudges to HR/PM channels.
- **Google Calendar MCP**: Sync official company holidays directly into Config Center's holiday calendar.

### 7.3 Non-Negotiable MCP Safety Boundaries
- **Strictly Forbidden via MCP**: **Zero** delete tools, **zero** database restore tools, **zero** user/role/password creation or modification tools, **zero** raw SQL execution.
- **Mandatory Controls**: Token expiration & instant revocation, per-token rate limiting (e.g., 30 calls/min), two-step confirmation for all write tools, PII minimization, and 100% logging to `audit_logs`.

---

## 8. Technical Gap Analysis (`TeamPulse` Baseline → `Fryday` Target)

| Layer | Already Built & Reusable (`TeamPulse`) | Delta / New Development Required (`Fryday`) |
|---|---|---|
| **Database (`alembic`)** | 28 tables (employees, scrum, hrms, eod, tasks, hr_evals, pmo_evals, daily, monthly, audit_logs, user_sessions) | Rename branding refs; migrate `users.role` (`admin`→`super_admin`, `pmo`/`manager`→`project_manager`, disable `employee` login); add `project_manager_assignments`, `saved_column_mappings`, `auto_approval_rules`, `holidays`, `scheduled_jobs`, `job_runs`, `ai_provider_configs`, `ai_usage_logs`, `ai_audit_logs`, `mcp_tokens`, `encrypted_secrets` / `config_settings` |
| **Auth & Security** | Bcrypt, `user_sessions`, CSRF, upload magic-byte checks, headers, backup/restore ZIP | Anti-escalation guard for PMs, project-scope enforcement middleware/helpers, TOTP 2FA, login rate-limiter, IP allowlist, Fernet secret encryption helper |
| **Ingestion & Services** | PyMuPDF table/text + Tesseract OCR, Pandas/OpenPyXL HRMS parser, Bulk EOD parser, no-guess matcher | Auto-learn aliases hook on match confirmation, Drive/Sheets/Gmail/Form ingestion adapters, saved column-mapping persistence, confidence-gated triage queue |
| **Scoring & Automations** | 6-param HR, 8-param PMO, Daily Pulse, Monthly rollup, 3-role sign-off columns | Rule engine for Daily Auto-Approval + Early Warning alerts + Morning Digest generator + Smart Assist remark/narrative drafters + Ask Fryday read-only NL query engine |
| **MCP & Worker** | *(Not yet built)* | Dedicated `worker` scheduler service + `fryday_mcp` server (JSON-RPC / SSE / Streamable HTTP) with 6 scoped tools & confirm-write tokens |
| **Frontend (`app/static`)** | Clean Vanilla JS SPA + Chart.js + Evidence Drawer + Cockpit + Reports | Rebrand CSS/HTML/JS (`Fryday`); remove Employee self-login paths; replace old Settings with **13-Tab Config Center**; add Morning Digest card, Smart Assist Draft badges, Ask Fryday bar, PM project-scoped filtering |
| **Infra & Ops** | Dockerfile, Compose (Postgres + Web + Nginx TLS), `/api/health`, docs | Upgrade `nginx` → `caddy` auto-HTTPS (keep Nginx option if needed), add `worker` service, R2/B2 encrypted backup uploader, GitHub Actions CI/CD workflow |

---

## 9. Phased Execution Roadmap (A–Z Delivery Plan)

- **Phase 1 – Rebrand, 3-Role Migration & Project Isolation** *(Foundation)*:
  - Rename codebase, UI, Docker, docs (`TeamPulse` → `Fryday`).
  - Alembic migration for 3 roles (`super_admin`, `project_manager`, `hr`), removal of `employee` login, and `project_manager_assignments`.
  - Apply PM project-scoping across all APIs + implement PM Anti-Escalation Guard on Super Admin accounts.
  - Regression test full 3-role RBAC matrix (`pytest`).

- **Phase 2 – Unified 13-Tab Config Center & Security Hardening**:
  - Build encrypted secret store (`Fernet`), new config schemas/tables (Holidays, Auto-Approval Rules, Attendance Rules, Data Sources, Schedules, Notifications, Retention/Security/Branding).
  - Build the 13-Tab Config Center SPA screen with confirmation modals and old→new `audit_logs`.
  - Add login lockout/rate limiting, configurable session timeouts, IP allowlist, and optional 2FA.

- **Phase 3 – Automation Worker, Rule Engine & External Connectors**:
  - Add `worker` container / APScheduler service + `job_runs` observability table.
  - Persist reusable HRMS/Scrum column-mapping templates + alias auto-learning on manual match resolution.
  - Implement Google Drive/Sheets, Google Forms, and Email (IMAP/SMTP) adapters + Slack/WhatsApp digest webhooks.
  - Implement Rule-Based Clean Auto-Approval + Morning Exception Digest + Scheduled Report Emails.

- **Phase 4 – Smart Assist (Human-Safe AI Layer)**:
  - Build provider-agnostic LLM gateway with encrypted API key vault, PII anonymization, monthly spend cap + `ai_usage_logs` + `ai_audit_logs`.
  - Wire the 7 Smart Assist features (*Smart Extraction boost, Name Match Suggestions, Exception Triage summary, Cited Remark Drafts with Draft lock, Scoped Ask Fryday, Rule-First Early Warnings, Report Narrative*) with individual ON/OFF switches.

- **Phase 5 – Fryday MCP Server**:
  - Implement MCP Server exposing the 6 strictly scoped read / confirm-write tools, per-PM token management in Config Center, rate limiting, and audit trails (confirming zero delete/restore/role-mutation tools exist).

- **Phase 6 – Production Caddy HTTPS, R2/B2 Backups, CI/CD & Final QA**:
  - Switch/add Caddy auto-HTTPS reverse proxy + `worker` service in `docker-compose.yml`.
  - Wire nightly encrypted backup upload to Cloudflare R2 / Backblaze B2 + automated restore verification test.
  - Add GitHub Actions CI/CD build pipeline, full `pytest` + Playwright multi-role E2E QA (`Super Admin`, `Project Manager`, `HR`), update documentation, and deploy to 2 GB RAM VPS.

---

## 10. Open Decisions Needed Before Coding Phase 1
1. **PM Anti-Escalation Guard**: Confirm enabling the guard so PMs can manage `project_manager` and `hr` accounts/rules, **but cannot create/edit/promote `super_admin` accounts**.
2. **Primary Smart Assist & Cloud Choices**: Confirm preferred initial LLM provider (OpenAI / Gemini / Anthropic), backup destination (Cloudflare R2 vs Backblaze B2), and messaging channel (Slack vs WhatsApp vs Email only) for Phase 3–4 defaults.
3. **Domain & Branding Verification**: Confirm domain (`fryday.*`) and primary color/logo preferences once trademark/domain check is done.
