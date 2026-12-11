# Fryday – Independent QA & Verification Test Report

**Environment Tested**:
- **Application**: Fryday – HR & PMO Performance Management System
- **Automated Test Runner**: `pytest -q` (97 tests; SQLite by default, or PostgreSQL when `TEST_DATABASE_URL` is set)
- **Live Integration Deployment**: Docker Compose (`postgres:16-alpine` + FastAPI/Uvicorn + `tesseract-ocr`) at `http://127.0.0.1:8080`

> **Current status (2026-12-11):** the suite runs **97 passed** and CI executes it against a real **PostgreSQL 16** service (`TEST_DATABASE_URL`), plus `ruff`, `mypy`, and a JavaScript syntax check. See `README.md` and `docs/FINAL_AUDIT_2026-12.md` for the authoritative, up-to-date picture. Earlier revisions of this report counted 18 and then 36 tests.

---

## 1. Automated Regression Suite (`pytest -q`)
**Result**: **97 passed, 0 failed** (8-12 min, SQLite locally; PostgreSQL 16 in CI)

| Test File | Scope Verified | Status |
|---|---|---|
| `tests/test_auth_and_users.py` | Bootstrap Admin, zero invented employees, user CRUD, password change | PASS |
| `tests/test_employees_and_matching.py` | Employee CRUD, Excel bulk import, matching logic | PASS |
| `tests/test_prompt2_models_and_resilience.py` | Departments, designations, projects, allocations, criteria, leaves, blockers, deliveries, notifications | PASS |
| `tests/test_prompt3_hr_module.py` | 6-parameter (1–5) HR evaluations, HRMS factual evidence preview, reviewer locks | PASS |
| `tests/test_prompt4_pmo_and_gsheet_scrum.py` | 8-parameter (1–5) PMO evaluations, Google Sheets Scrum PDF table extraction | PASS |
| `tests/test_prompt5_and_6_automation.py` | Strict no-guess matching, manual column mapping, overwrite confirmation guard, Bulk EOD text/TXT/CSV | PASS |
| `tests/test_prompt8_and_9_cockpit_reports.py` | Daily Cockpit 9 exception queues + 5 KPIs + filters; Employee Dossier & Management/HR/PMO PDF & Excel | PASS |
| `tests/test_tasks_and_evaluations.py` | Task lifecycle, PMO verification/rework, strict HR vs PMO separation | PASS |
| `tests/test_uploads_and_parsers.py` | Scrum PDF, HRMS Excel, Bulk EOD parsing & unmatched alias resolution | PASS |
| `tests/test_prompt10_security_and_rbac.py` | Password complexity, bcrypt hashing, revocable sessions, logout, double-submit CSRF, magic-byte upload validation, 5-role RBAC, DB ZIP backups | PASS |
| `tests/test_prompt11_qa_full_regression.py` | Historical record immutability across new/duplicate uploads, atomic DB backup restore round-trip, health/metrics & filters | PASS |
| `tests/test_security_hardening.py` | Login lockout + cooldown expiry, runtime password policy, configurable session timeout, TOTP 2FA enroll/login/disable, `require_2fa` policy, users/employees pagination headers | PASS |
| `tests/test_ai_providers.py` | AI provider pool CRUD, activation/rotation, secret masking | PASS |
| `tests/test_business_days.py` | Working-day resolution, holidays and leave-excused days | PASS |
| `tests/test_challenges.py` | XP events, missions, streaks, badges, kudos and leaderboard | PASS |
| `tests/test_config_center.py` | Per-tab settings, validation, secret masking and connection tests | PASS |
| `tests/test_daily_monthly_dashboards_reports.py` | Daily/monthly dashboards and report exports | PASS |
| `tests/test_hardening_activity_and_approvals.py` | Upload/backup delete locks, unified logs, approval gates, MCP token delete, batch status workflow and admin XP | PASS |
| `tests/test_mcp.py` | MCP token auth, tool execution, scope and rate limiting | PASS |
| `tests/test_scheduler_jobs.py` | Scheduled job CRUD and default jobs | PASS |

---

## 2. Live Clean-Environment End-to-End QA (Playwright + PostgreSQL 16)
Executed end-to-end against `http://127.0.0.1:8080` from a freshly wiped database (`users=1`, `employees=0`):
1. **Create Employees**: Created `EMP-E2E-1` & `EMP-E2E-2` via Employee Directory UI -> PASS
2. **Upload Scrum PDF**: Uploaded Google Sheets-style PDF, extracted rows, committed -> PASS
3. **Upload HRMS Excel**: Uploaded `.xlsx`, auto-mapped columns, previewed & committed -> PASS
4. **Paste Bulk EOD Text**: Separated employee updates, saved via Bulk EOD UI -> PASS
5. **Review Extracted Employee Data**: Inspected Scrum/HRMS/EOD tables & Employee Profile -> PASS
6. **Resolve Exceptions**: Computed Daily Cockpit (`2026-12-03`), verified Missing EOD / Late Check-in exceptions, saved HR & PMO daily reviews via Evidence Drawer -> PASS
7. **Generate Monthly HR & PMO Evaluations**: Created 6-parameter HR evaluation, 8-parameter PMO evaluation, and generated Monthly Evaluations -> PASS
8. **Approve Employee Reviews**: Completed HR sign-off, PMO sign-off, and Management sign-off (`status = finalized`) -> PASS
9. **Export Monthly Reports**: Downloaded valid Team Excel (`PK`), Individual Dossier PDF (`%PDF`), and Management Summary PDF (`%PDF`) -> PASS
10. **Responsive UI & Session Hygiene**: Verified Tablet (`768x1024`) & Mobile (`390x844`) sidebar drawer navigation, Admin Settings Database Backup creation, Sign-Out session revocation, **0 JS console errors, 0 page errors, 0 HTTP >= 400 errors** -> PASS

### QA Issues Discovered & Fixed
- **Report Export Async Race Condition & Default Filter (`app/static/js/views/reports.js`)**: Switching to `employee_dossier` triggered async preview loading while leaving old button closures active during the transition, and `init()` unnecessarily pre-selected `employees[0].id` for non-dossier team reports. Fixed by tracking `isLoading` state (disabling export buttons until preview finishes) and evaluating `reportType === "employee_dossier"` dynamically, plus restricting employee auto-selection to `employee_dossier` / `employee` role.
- **SQLAlchemy Relationship Binding (`app/models/evaluation.py`)**: Corrected `management_reviewer` placement so it binds solely to `MonthlyEvaluation.management_reviewer_id`.
