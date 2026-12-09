# Fryday – Installation, Deployment, Backup & Operations Guide

## 1. Environment Configuration & Secrets
All sensitive secrets and runtime flags are configured strictly via environment variables (never hardcoded in client assets). Copy `.env.example` to `.env` before deployment:
- `SECRET_KEY`: **Required in production** — set a strong random 64+ character hex/URL-safe secret (`openssl rand -hex 32`).
- `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` / `DATABASE_URL`: PostgreSQL 16 credentials.
- `INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_NAME` / `INITIAL_ADMIN_PASSWORD`: First-boot Admin account (created only when `users` table is empty; zero fake employees created). Change or rotate password immediately after initial login.
- `HTTPS_ENABLED=true` & `SECURE_COOKIES=true`: Enables HSTS and `Secure` cookie attributes over TLS.
- `ALLOWED_ORIGINS`: Comma-separated list of allowed origin URLs for CSRF origin validation.
- `UPLOAD_DIR` (`/app/uploads`) & `BACKUP_DIR` (`/app/backups`): Persistent storage volumes.

---

## 2. Windows Local Setup Instructions (Development / QA)
1. **Prerequisites**: Python 3.11+, Git, Docker Desktop (optional for containerized Postgres), and Tesseract OCR if testing scanned PDFs locally (`tesseract.exe` on `PATH`).
2. **Create virtual environment & install packages**:
   ```powershell
   cd m:\GUC\Fryday
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. **Configure environment**:
   ```powershell
   Copy-Item .env.example .env
   # Edit DATABASE_URL for local PostgreSQL (or SQLite for quick dev) and set SECRET_KEY
   ```
4. **Run database migrations & start server**:
   ```powershell
   alembic upgrade head
   uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload
   ```
5. **Run automated test suite**:
   ```powershell
   pytest -v
   ```
6. **Optional Windows Docker stack** (binds host `WEB_PORT=8080` and `DB_PORT=5434` by default):
   ```powershell
   docker compose up --build -d
   ```

---

## 3. Linux Server Production Deployment Instructions (Docker + HTTPS Caddy)
1. **Install Docker & Compose plugin** on Ubuntu/Debian:
   ```bash
   sudo apt-get update && sudo apt-get install -y ca-certificates curl git
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker "$USER" && newgrp docker
   ```
2. **Configure environment secrets**:
   ```bash
   cp .env.example .env
   # Set SECRET_KEY, POSTGRES_PASSWORD, DOMAIN, ACME_EMAIL,
   # INITIAL_ADMIN_EMAIL, INITIAL_ADMIN_PASSWORD, HTTPS_ENABLED=true, SECURE_COOKIES=true
   ```
3. **Point DNS at the server** (`A` record `fryday.example.com -> <VPS_PUBLIC_IP>`) and open ports **80/443** (and 22 for SSH).
4. **Launch PostgreSQL + FastAPI + Caddy reverse proxy**:
   ```bash
   docker compose up -d --build
   ```
5. **Verify deployment health & migrations**:
   ```bash
   docker compose ps
   docker compose exec -T app alembic current
   curl -fsS http://127.0.0.1:8080/api/health
   curl -fsS https://<DOMAIN>/api/health
   ```
   **Caddy** obtains and renews Let's Encrypt certificates automatically, redirects HTTP → HTTPS, attaches security headers, and forwards `X-Forwarded-Proto: https` to Uvicorn. No manual certificate files or Nginx config are required.

---

## 4. Admin User Guide (5-Step Daily & Monthly Workflow)
1. **User & Employee Setup**: Create role accounts (`super_admin`, `project_manager`, `hr`, `employee`) under *Users & Sessions* and link employees to their directory profile (`Employee Directory`). Never create synthetic employees in production.
2. **HRMS Attendance Upload (HR / Super Admin)**: In *HRMS Upload*, upload the daily/monthly `.xlsx`/`.xls`/`.csv`, verify column mapping and preview rows, resolve any unmatched names manually, and commit without overwriting historical dates unintentionally.
3. **Scrum PDF/Excel & Bulk EOD (PMO / HR / Super Admin)**: Upload Google Sheets Scrum PDFs or spreadsheets under *Scrum Upload* and paste/upload team EOD updates under *Bulk EOD Submission*. Review extraction confidence and missing fields before saving.
4. **Daily Exception Review (10–15 Min Cockpit)**: Open *Daily Monitoring*, filter by date/department/project, review the exception tabs (Missing EOD, Delayed Tasks, New Blockers, Allocation Issues, Attendance Discrepancies, Scrum/EOD Mismatches), approve clean records in bulk, and resolve flagged items via the Evidence Drawer.
5. **Monthly Evaluation & Reports**: Enter human-reviewed 6-parameter HR (1–5) & 8-parameter PMO (1–5) scores, generate Monthly Evaluations, complete independent HR, PMO, and Super Admin sign-offs, and export Individual Employee PDF/Excel dossiers or Management Summary PDFs from *Reports & Exports*.

---

## 5. Backup and Recovery Guide
### Option A: Application Integrity Backups (UI & API – Recommended)
- **Create**: Admin navigates to *Settings → Database Backups* and clicks **Create Database Backup** (or calls `POST /api/backups`). Generates a SHA-256 verified archive `Fryday_backup_YYYYMMDD_HHMMSS.zip` in `Fryday_backups` (`/app/backups`).
- **Download**: Click **Download .zip** (`GET /api/backups/{filename}/download`) to store offsite.
- **Restore**: Click **Restore** (`POST /api/backups/{filename}/restore`). Fryday verifies every SHA-256 file checksum in `manifest.json`, replaces all tables atomically in topological foreign-key order inside a transaction, and synchronizes PostgreSQL primary key sequences.

### Option B: Native PostgreSQL `pg_dump` / `psql` (Infrastructure Backups)
```bash
# Create compressed SQL dump from Docker PostgreSQL
docker exec Fryday_db pg_dump -U Fryday -d Fryday -F c > Fryday_$(date +%F).dump

# Restore to PostgreSQL
cat Fryday_2026-12-03.dump | docker exec -i Fryday_db pg_restore -U Fryday -d Fryday --clean --if-exists
```

---

## 6. Production Deployment Checklist
- [ ] `.env` copied from `.env.example` with unique 64-char `SECRET_KEY` and rotated `POSTGRES_PASSWORD` & `INITIAL_ADMIN_PASSWORD`
- [ ] Valid TLS certificates mounted at `nginx/certs/Fryday.crt` and `Fryday.key`
- [ ] `HTTPS_ENABLED=true`, `SECURE_COOKIES=true`, `ALLOWED_ORIGINS` set to production domain(s)
- [ ] Persistent Docker volumes (`Fryday_pgdata`, `Fryday_uploads`, `Fryday_backups`) backed up on schedule
- [ ] `alembic current` reports `a1b2c3d4e5f6 (head)`
- [ ] `/api/health` returns `{"status": "healthy", "database": "connected"}`
- [ ] Automated QA regression suite (`pytest -v`) passes 100% prior to release
