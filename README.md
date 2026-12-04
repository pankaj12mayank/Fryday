# Fryday – HR & PMO Performance Management System

**Tagline**: *HR + PMO Performance Intelligence*

Fryday centralizes HR performance oversight, PMO project/delivery tracking, daily Scrum PDF/Excel ingestion, HRMS Excel attendance imports, Bulk EOD parsing, exception-based daily monitoring, and evidence-traceable monthly reporting into a single operational workspace.

## Key Capabilities
- **Strict Role Separation & RBAC**: Independent HR (`admin`/`hr`) and PMO (`admin`/`pmo`) evaluation and approval domains, executive Management sign-off (`manager`), and Employee self-service limited strictly to own profile, own tasks, and own finalized/approved performance reports.
- **Enterprise Security**: Bcrypt password hashing + password complexity policy, revocable DB-backed sessions (`user_sessions`), double-submit CSRF cookie protection, magic-byte & extension upload validation, immutable Audit Logs, security headers (`CSP`, `X-Frame-Options`, `X-Content-Type-Options`, conditional `HSTS`), and SHA-256 verified ZIP database backup & atomic restore.
- **Intelligent Document Processing**: Google Sheets Scrum PDF/Excel + Tesseract OCR fallback, HRMS Excel column mapping & duplicate/overwrite protection, strict no-guess employee matching, and multi-employee Bulk EOD parsing (`.txt`/`.csv`/text).
- **Daily Exception Cockpit & Monthly Dossiers**: 10–15 minute exception-first daily review across 9 exception queues plus Individual Employee PDF/Excel dossiers and Management Summary PDFs distinguishing **Measured Data** from **Reviewer Observations**.

## Technology Stack
- **Backend**: Python 3.11, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL 16
- **Processing & Exports**: PyMuPDF (`fitz`), PyTesseract (`tesseract-ocr`), Pandas, OpenPyXL, ReportLab
- **Frontend**: HTML5, CSS3, Vanilla JS (ES Modules), Chart.js
- **Deployment & TLS**: Docker, Docker Compose, Nginx TLS 1.2/1.3 HTTPS Reverse Proxy

## Quick Start (Docker Compose)
1. Copy `.env.example` to `.env` and set production `SECRET_KEY`, `POSTGRES_PASSWORD`, and `INITIAL_ADMIN_PASSWORD`:
   ```bash
   cp .env.example .env
   ```
2. Start PostgreSQL and Fryday:
   ```bash
   docker compose up --build -d
   ```
   For production HTTPS (`https://localhost:8443`), generate/mount TLS certificates (`scripts/generate_ssl_cert.sh` or `scripts/generate_ssl_cert.ps1`) and start with the `https` profile:
   ```bash
   docker compose --profile https up --build -d
   ```
3. Open `http://localhost:8080` (or `https://localhost:8443`) and sign in with `INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD` (default bootstrap: `admin@Fryday.com`).
4. Add real employees manually or via Excel import (zero synthetic employee records are seeded).

## Documentation Suite
- [Database Schema Reference](docs/DATABASE_SCHEMA.md)
- [REST API & Role Permissions](docs/API_DOCUMENTATION.md)
- [Deployment, Windows/Linux Setup, Backup & Operations Guide](docs/DEPLOYMENT_AND_OPERATIONS.md)
- [QA Test Report](docs/TEST_REPORT.md)

## Local Development & Verification
```bash
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload
pytest -v
```
