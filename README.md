# Fryday

### *Messy work, sorted by Friday.*

**Fryday** is an HR + PMO performance-operations platform. It pulls messy day-to-day inputs — Scrum stand-up PDFs, HRMS attendance Excel, bulk EOD text, project tasks and blockers — into one exception-first workspace, then turns them into evidence-traceable monthly performance reviews.

Built with **FastAPI**, **PostgreSQL 16**, a zero-build **vanilla-JS SPA**, and a hardened **Docker + Caddy** deployment.

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.141-009688?logo=fastapi&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white">
  <img alt="Docker" src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white">
  <img alt="Tests" src="https://img.shields.io/badge/tests-86%20passing-brightgreen">
</p>

---

## Table of contents

- [Screenshots](#screenshots)
- [What Fryday does](#what-fryday-does)
- [Roles & permissions](#roles--permissions)
- [Architecture](#architecture)
- [Quick start (Docker)](#quick-start-docker)
- [Local development (terminal + Docker DB)](#local-development-terminal--docker-db)
- [Demo / test accounts](#demo--test-accounts)
- [Configuration](#configuration)
- [API & interactive docs](#api--interactive-docs)
- [Testing & quality](#testing--quality)
- [Operations](#operations)
- [Project structure](#project-structure)
- [Audit & roadmap](#audit--roadmap)
- [Documentation](#documentation)

---

## Screenshots

**Login** — branded sign-in with dark/light glass UI.

![Login](docs/screenshots/01-login.png)

**Super Admin dashboard** — portfolio-level pulse across HR, PMO, delivery and compliance.

![Dashboard](docs/screenshots/02-dashboard-overview.png)

| Daily Cockpit | Employee Directory |
|---|---|
| ![Daily Cockpit](docs/screenshots/03-daily-cockpit.png) | ![Employees](docs/screenshots/04-employees.png) |

| HR Evaluation (6 parameters) | PMO Evaluation (8 parameters) |
|---|---|
| ![HR Evaluation](docs/screenshots/08-hr-evaluation.png) | ![PMO Evaluation](docs/screenshots/09-pmo-evaluation.png) |

| Reports & Dossiers | Team Analytics |
|---|---|
| ![Reports](docs/screenshots/11-reports.png) | ![Team Analytics](docs/screenshots/12-team-analytics.png) |

| Config Center | Users & Sessions | Audit Logs |
|---|---|---|
| ![Config Center](docs/screenshots/15-config-center.png) | ![Users](docs/screenshots/16-users-sessions.png) | ![Audit Logs](docs/screenshots/17-audit-logs.png) |

**Role-specific workspaces**

| HR Dashboard | PMO Dashboard | Employee Profile |
|---|---|---|
| ![HR](docs/screenshots/20-hr-dashboard.png) | ![PMO](docs/screenshots/21-pmo-dashboard.png) | ![Employee](docs/screenshots/22-employee-profile.png) |

> The full set lives in [`docs/screenshots/`](docs/screenshots/).

---

## What Fryday does

**Ingest the mess**
- Scrum / stand-up **PDF, Excel and CSV** ingestion (Google-Sheets table + text + **Tesseract OCR** fallback, manual column mapping, duplicate protection).
- **HRMS attendance Excel** import with column mapping and overwrite guard.
- **Bulk EOD** parsing (`.txt` / `.csv` / pasted text) for many employees at once.
- Strict **magic-byte + extension + size** validation on every upload.

**See only the exceptions**
- **Daily Cockpit** with exception queues (missing EOD, late check-ins, blockers, missing scrum, etc.) and an evidence drawer.
- **Attendance / Delivery** views tuned per role (HR vs PMO).

**Stay motivated**
- Role-aware **Challenges**: missions generated from real work, XP/levels, streaks that freeze on leave/holidays, badges, peer **kudos**, monthly **season history** and a team-level leaderboard.
- A weekly recap email and a nightly refresh job keep progress in sync; targets scale with the configured working week (5/6/7-day) and holiday calendar, and official HR/PMO scores are never affected.

**Evaluate with evidence**
- **HR evaluation** across **6 parameters** and **PMO evaluation** across **8 parameters**, each 1–5, tied to factual evidence (attendance, leaves, tasks, EOD, blockers).
- **Monthly sign-off** workflow with management approval, plus per-employee **PDF/Excel dossiers** and management summaries separating *Measured Data* from *Reviewer Observations*.

**Operate it safely**
- Revocable DB-backed sessions, CSRF protection, strict CSP/security headers, immutable audit log.
- **Brute-force lockout** with per-account cooldown, **real TOTP 2FA** (authenticator apps), and runtime-enforced password/session policy from Config Center.
- **Encrypted, checksum-verified** database backups with atomic restore and optional S3-compatible offsite storage.
- Scheduled jobs (nightly backup, daily pulse) via a dedicated **worker** service.
- **MCP** token tooling for scoped automation (rate-limited, audited).
- **Smart Assist** (LLM) is Super Admin-only; MCP tools remain the deterministic execution layer behind it.

---

## Roles & permissions

Fryday has **four roles**. Data visibility is enforced server-side through a single module (`app/core/scoping.py`).

| Capability | `super_admin` | `project_manager` (PMO) | `hr` | `employee` |
|---|:---:|:---:|:---:|:---:|
| Dashboard / cockpit | All | Own projects | All | — |
| Employees | Full | Own projects only | Full | Own record only |
| HR evaluations (6 params) | ✅ | — | ✅ | — |
| PMO evaluations (8 params) | ✅ | Own projects | — | — |
| Monthly sign-off | ✅ | Own projects | ✅ | — |
| Scrum & EOD upload | ✅ | ✅ | — | — |
| HRMS attendance upload | ✅ | — | ✅ | — |
| Tasks & blockers | Full | Own projects | — | Own tasks |
| Reports & analytics | Full | Project-scoped | Full | Own finalized reports |
| Config Center | Read + write | Read + write | Read | — |
| Users & sessions | Manage (only SA may create SA) | Create PM/HR/Employee | — | — |
| Audit logs | ✅ | ✅ | ✅ | — |
| Backups & restore | ✅ | — | — | — |
| MCP tokens | ✅ | ✅ | — | — |
| Challenges, XP & streaks | ✅ | ✅ | ✅ | ✅ |

**Guardrails baked into the API**
- Only **one** `super_admin` may exist; only a `super_admin` can create another.
- A `project_manager` can never escalate to `super_admin`.
- An `employee` is hard-scoped to their own employee profile and finalized data.
- Deleting/deactivating users revokes their sessions.

---

## Architecture

```
Browser  ──HTTPS──▶  Caddy (:80/:443, auto-TLS)  ──▶  FastAPI app (:8000)
                                                          │
                                          SQLAlchemy 2.0  │
                                                          ▼
                                              PostgreSQL 16 (Docker)
                                                          ▲
                                        worker (APScheduler, no port)
                                        nightly backup · scheduled jobs
```

| Layer | Technology |
|---|---|
| API | FastAPI, Pydantic v2, Uvicorn |
| Data | SQLAlchemy 2.0, Alembic, PostgreSQL 16 |
| Auth | bcrypt, PyJWT (HS256), DB-backed sessions, double-submit CSRF, TOTP 2FA, login lockout |
| Parsing / export | PyMuPDF, PyTesseract, Pandas, OpenPyXL, ReportLab |
| Frontend | HTML, CSS, vanilla ES modules, Chart.js (no build step) |
| Runtime | Docker Compose: `app`, `worker`, `db`, `proxy` (Caddy) |
| CI | GitHub Actions: test → build/push image → optional SSH deploy |

**Runtime roles share one image** (`entrypoint.sh`):

| Service | Role | Host port |
|---|---|---|
| `app` | Web server (runs migrations on start) | `127.0.0.1:8080 → 8000` |
| `worker` | APScheduler worker (scheduler + backups) | none |
| `db` | PostgreSQL 16 | `127.0.0.1:5434 → 5432` |
| `proxy` | Caddy reverse proxy + automatic TLS | `80`, `443` |

---

## Quick start (Docker)

**Prerequisites:** Docker Engine + Compose plugin.

```bash
git clone <your-repo-url> fryday
cd fryday
cp .env.example .env
```

Edit `.env` and **at minimum** set `SECRET_KEY`, `POSTGRES_PASSWORD`, `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD`. For public HTTPS also set `DOMAIN`, `ACME_EMAIL`, `ALLOWED_ORIGINS`, `SECURE_COOKIES=true`, `HTTPS_ENABLED=true`.

```bash
docker compose up -d --build
docker compose ps
curl -fsS http://127.0.0.1:8080/api/health
```

Open **http://localhost:8080** (or `https://<DOMAIN>` behind Caddy) and sign in with your `INITIAL_ADMIN_*` credentials.

> The `app` port is bound to `127.0.0.1` by default. Public traffic should go through Caddy on `80/443`. See [`docs/DEPLOY.md`](docs/DEPLOY.md) for a 2 GB VPS / Oracle Cloud walkthrough and S3 backup setup.

---

## Local development (terminal + Docker DB)

Run the web server **from your terminal** with `--reload`, while PostgreSQL keeps running in Docker. This is the fastest edit loop.

**1. Start only the database**

```bash
docker compose up -d db
```

**2. Create a virtualenv and install**

```bash
python -m venv .venv
# Windows
.\.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

**3. Point at the Docker DB and disable the worker-only concerns**

The compose DB is exposed on host port **5434**.

<details>
<summary>Windows (PowerShell)</summary>

```powershell
$env:DATABASE_URL = "postgresql+psycopg2://fryday:change-me-postgres@127.0.0.1:5434/fryday"
$env:SCHEDULER_ENABLED = "false"   # let the Docker worker own scheduled jobs
$env:RUN_MIGRATIONS = "false"      # run migrations explicitly instead
```
</details>

<details>
<summary>macOS / Linux (bash)</summary>

```bash
export DATABASE_URL="postgresql+psycopg2://fryday:change-me-postgres@127.0.0.1:5434/fryday"
export SCHEDULER_ENABLED=false
export RUN_MIGRATIONS=false
```
</details>

**4. Migrate and run**

```bash
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload
```

Open **http://127.0.0.1:8080**. If port 8080 is already used by the Docker app, use `--port 8090`.

> Use the same credentials as `.env` if you changed `POSTGRES_*`. With no `.env`, the compose defaults are `fryday` / `change-me-postgres` / `fryday`.

---

## Demo / test accounts

A safe seeding script creates one account per role. It is **idempotent** and refuses to create a second super admin.

```bash
# inside Docker
docker compose exec -T app python scripts/seed_users.py

# or from your terminal (with DATABASE_URL set)
python scripts/seed_users.py
```

| Role | Email | Password |
|---|---|---|
| Super Admin | `admin@teampulse.com` | `Admin@12345!` |
| HR | `hr@fryday.example.com` | `Hr@12345!` |
| Project Manager (PMO) | `pmo@fryday.example.com` | `Pmo@12345!` |
| Employee | `employee@fryday.example.com` | `Employee@12345!` |

Options: `--reset-passwords`, `--password 'NewStrong@123'`, `--dry-run`.

> ⚠️ These are **development credentials**. Rotate or delete them before production.

---

## Configuration

Configuration comes from environment variables / `.env` (see [`.env.example`](.env.example)).

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` | dev value | JWT signing key — **must** be changed in production |
| `DATABASE_URL` | local Postgres | SQLAlchemy connection string |
| `ENVIRONMENT` | `development` | `development` / `staging` / `production` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `480` | Access token lifetime |
| `INITIAL_ADMIN_EMAIL` / `_PASSWORD` / `_NAME` | `admin@teampulse.com` / `Admin@12345!` | Bootstrap admin (only when users table is empty) |
| `SECURE_COOKIES`, `HTTPS_ENABLED` | `false` | Cookie/HTTPS behaviour behind a proxy |
| `ALLOWED_ORIGINS` | empty | Comma-separated origins for CSRF/origin checks |
| `MAX_UPLOAD_SIZE_MB` | `20` | Upload size cap |
| `CONFIG_ENCRYPTION_KEY` | empty | Fernet key for secrets stored in Config Center |
| `BACKUP_ENCRYPTION_KEY` | empty | Fernet key for encrypted backups (falls back to config key) |
| `BACKUP_S3_*` | empty | S3-compatible offsite backup storage |
| `RUN_MIGRATIONS` / `SCHEDULER_ENABLED` | `true` | Runtime role behaviour |

Runtime-tunable values (weights, grace periods, retention, etc.) are also editable from the in-app **Config Center**.

---

## API & interactive docs

- Base path: **`/api`**
- **121 paths / 146 operations** across 16 modules.
- Interactive OpenAPI: **`/docs`** (Swagger UI) and **`/redoc`**; raw spec at **`/openapi.json`**.

**Auth model**

```http
POST /api/auth/login
Content-Type: application/json

{ "email": "admin@teampulse.com", "password": "Admin@12345!" }
```

Returns a JWT plus HttpOnly `Fryday_access` / `Fryday_refresh` cookies and a readable `Fryday_csrf` token. Mutating requests authenticated by cookie must send `X-CSRF-Token` equal to the CSRF cookie (double-submit). Bearer tokens are also accepted.

> Try it quickly:
> ```bash
> curl -c cookies.txt -X POST http://127.0.0.1:8080/api/auth/login \
>   -H "Content-Type: application/json" \
>   -d '{"email":"admin@teampulse.com","password":"Admin@12345!"}'
> curl -b cookies.txt http://127.0.0.1:8080/api/auth/me
> ```

API groups include: `auth`, `users`, `employees`, `departments`/`designations`, `projects`/`assignments`, `leaves`, `tasks`/`blockers`/`deliveries`, `uploads` (18 endpoints), `hr-evaluations`, `pmo-evaluations`, `monthly`, `dashboards`, `daily`, `reports`, `config-center`, `challenges`, `ai`, `mcp`, `audit-logs`, `backups`, `schedules`, `system`, `health`.

---

## MCP (Model Context Protocol) — AI tool access

Fryday exposes a **role-scoped MCP-style tool API** at `/api/mcp` (served by the same FastAPI app). It never bypasses services, RBAC, or project scoping — tools are computed through the existing business layer.

**Available tools (8):**

| Tool | Purpose |
|---|---|
| `get_missing_eods` | List employees missing EOD for a date (scope-bound). |
| `get_daily_pulse_summary` | Daily pulse summary + top exceptions. |
| `get_exceptions` | Exceptions/discrepancies (missing EOD, delays, blockers…). |
| `trace_employee_monthly_evidence` | Monthly evidence dossier trace for an employee. |
| `draft_report` | Draft a report payload (no side effects). |
| `run_daily_pulse` | Compute/apply daily pulse (requires `confirm=true` → human approval). |
| `get_config` | Sanitized settings/config snapshot. |
| `health_check` | Service health. |

**Token lifecycle (Super Admin / PM):**

```bash
# Create token (limits: expires_in_days, rate_limit_per_minute)
curl -X POST http://127.0.0.1:8080/api/mcp/tokens \
  -H "Authorization: Bearer <USER_JWT>" \
  -H "Content-Type: application/json" \
  -d '{"name":"my-agent","user_id":1,"description":"AI agent","expires_in_days":30,"rate_limit_per_minute":10}'

# List / revoke
curl http://127.0.0.1:8080/api/mcp/tokens -H "Authorization: Bearer <USER_JWT>"
curl -X POST http://127.0.0.1:8080/api/mcp/tokens/<id>/revoke -H "Authorization: Bearer <USER_JWT>"

# Tool discovery
curl http://127.0.0.1:8080/api/mcp/tools -H "Authorization: Bearer <MCP_TOKEN>"

# Tool call
curl -X POST http://127.0.0.1:8080/api/mcp/tools/call \
  -H "Authorization: Bearer <MCP_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"name":"get_missing_eods","arguments":{"target_date":"2026-12-04"}}'
```

> The raw token is returned **once** at creation — store it securely. Tokens are scoped by the owning user’s roles and audited (`MCP_TOOLS_LIST`, tool execution logs).

---

## Testing & quality

```bash
pytest -q                              # 36 passed (SQLite)
TEST_DATABASE_URL=postgresql+psycopg2://... pytest -q   # 36 passed (PostgreSQL)
ruff check app scripts tests           # All checks passed
mypy app --ignore-missing-imports      # no errors
```

- **86 tests** across 19 modules cover auth/RBAC, lockout & 2FA, pagination, employee matching, HR/PMO evaluations, uploads & parsers, cockpit/reports, scheduler, MCP, backups, business-day resolution, challenges/XP/kudos, AI provider rotation, and a full QA regression.
- Locally the suite can use temporary SQLite for fast loops; **CI always runs it against PostgreSQL 16** via `TEST_DATABASE_URL`, so production-only behaviour is exercised too.
- CI (`.github/workflows/ci-deploy.yml`) gates on `ruff`, `mypy`, JS syntax, and the PostgreSQL test suite on every push/PR, then builds and pushes the image on `main`.

---

## Operations

```bash
# status & logs
docker compose ps
docker compose logs -f app worker proxy db

# update
git pull && docker compose up -d --build

# manual backup (also runs nightly at 02:00 via worker)
docker compose exec -T worker python scripts/backup_db.py

# restore (DESTRUCTIVE — verify on staging first)
docker compose exec -T app python scripts/restore_db.py --file <backup.zip.enc> --yes

# list backups
docker compose exec -T app python -c "from app.services.backup_service import list_database_backups; import json; print(json.dumps(list_database_backups(), indent=2))"
```

- **Health:** `GET /api/health` · **Metrics:** `GET /api/system/metrics`
- Backups are **SHA-256 verified**, optionally **Fernet-encrypted**, prunable locally and on S3-compatible storage.
- See [`docs/DEPLOY.md`](docs/DEPLOY.md) for VPS/Oracle deployment, TLS, and the documented restore drill.

---

## Project structure

```
app/
  api/            # FastAPI routers (auth, employees, evaluations, uploads, ...)
  core/           # config, database, security, scoping, upload validation, logging
  models/         # SQLAlchemy models (user, employee, evaluation, task, ...)
  schemas/        # Pydantic request/response models
  services/       # parsers, scoring, reports, backups, scheduler, settings, MCP
  static/         # SPA: js/ (app, core, api, views/), css/, vendor/
  main.py         # app factory, middleware, security headers, lifespan
alembic/          # schema migrations (11 revisions)
scripts/          # seed_users, backup_db, restore_db, worker, SSL helpers
tests/            # pytest suite (19 modules)
docs/             # API, schema, deployment, PRD, workscope, audit, screenshots
docker-compose.yml · Dockerfile · entrypoint.sh · Caddyfile · .env.example
```

---

## Audit & roadmap

A full A-to-Z review — architecture, security, RBAC/scoping, tests, ops, docs, and a phased improvement plan — lives in **[`docs/AUDIT_REPORT.md`](docs/AUDIT_REPORT.md)**.

**Hardening shipped (F0–F8):** runtime-enforced security policy, per-account login lockout, real TOTP 2FA, paginated list endpoints, PostgreSQL-backed CI tests, `ruff`/`mypy`/JS gates, and corrected documentation.

**Next up (P2 roadmap):** SSO/OIDC (with 2FA recovery codes), escape-by-default templating refactor, configurable per-department evaluation templates, multi-step approval SLAs, expanded employee self-service, analytics/forecasting, Slack/Teams + HRIS integrations, hash-chained audit export, and a public API/webhooks.

---

## Documentation

- [Audit Report & Roadmap](docs/AUDIT_REPORT.md)
- [Deployment Guide (VPS / Oracle / S3 backups)](docs/DEPLOY.md)
- [Deployment & Operations](docs/DEPLOYMENT_AND_OPERATIONS.md)
- [REST API & Role Permissions](docs/API_DOCUMENTATION.md)
- [Database Schema Reference](docs/DATABASE_SCHEMA.md)
- [Product Requirements (PRD)](docs/FRYDAY_PRD.md)
- [Workscope](docs/FRYDAY_WORKSCOPE.md)
- [MCP Integration](docs/MCP.md)
- [Simplification & Challenge Plan](docs/FRYDAY_SIMPLIFICATION_AND_CHALLENGE_PLAN.md)
- [QA Test Report](docs/TEST_REPORT.md)

> Note: some older docs still reference legacy role names (`admin`/`pmo`/`manager`) and an Nginx/8443 proxy. The **source of truth** is this README plus the code: roles are `super_admin`, `project_manager`, `hr`, `employee`, and the proxy is **Caddy** on `80/443`. See finding **F7** in the audit report.

---

<p align="center"><em>Fryday — messy work, sorted by Friday.</em></p>
