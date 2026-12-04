# Fryday – REST API & Role Permissions Documentation

Interactive OpenAPI/Swagger documentation is served automatically at `/docs` and `/openapi.json`.

All mutating API requests (`POST`, `PUT`, `PATCH`, `DELETE`, excluding `/api/auth/login` and `/api/health`) require either an `Authorization: Bearer <jwt>` token or matching HttpOnly `Fryday_access` cookie paired with `X-CSRF-Token` matching `Fryday_csrf`.

---

## Authentication, Sessions & Users (`/api`)
| Method | Endpoint | Allowed Roles | Description |
|---|---|---|---|
| `POST` | `/api/auth/login` | Public | Verify bcrypt password, create `user_sessions` record, issue JWT + CSRF cookies & token |
| `POST` | `/api/auth/logout` | Authenticated | Revoke active server-side session (`is_revoked=true`), clear cookies |
| `GET` | `/api/auth/csrf` | Authenticated | Refresh double-submit CSRF cookie & token |
| `GET` | `/api/auth/sessions` | Authenticated | List own sessions (`admin` sees all active/recent sessions) |
| `DELETE` | `/api/auth/sessions/{jti}` | Own / `admin` | Immediately revoke session |
| `GET` | `/api/auth/me` | Authenticated | Current user profile & linked `employee_id` |
| `POST` | `/api/auth/change-password` | Authenticated | Update password (min 8 chars, upper/lower/digit) & revoke other sessions |
| `GET` | `/api/users` | `admin`, `hr`, `pmo` | List system accounts |
| `POST` / `PATCH` / `DELETE` | `/api/users`, `/api/users/{id}` | `admin` | Create, update, deactivate, or delete system users |

## Employees, Organization & Operations (`/api`)
| Method | Endpoint | Allowed Roles | Description |
|---|---|---|---|
| `GET` | `/api/employees` / `/api/employees/{id}` | Authenticated | Directory search/filter (`employee` restricted strictly to own record) |
| `GET` | `/api/employees/template/download` | `admin`, `hr` | Download Employee Excel import template |
| `POST` | `/api/employees/import` | `admin`, `hr` | Validated `.xlsx`/`.xls` bulk employee import |
| `POST` / `PATCH` / `DELETE` | `/api/employees` | `admin`, `hr` | Create, edit, delete employee profiles |
| `GET` / `POST` | `/api/departments`, `/api/designations` | `admin`, `hr` (write) | Manage organizational departments & designations |
| `GET` / `POST` | `/api/projects`, `/api/assignments` | `admin`, `pmo`, `manager` (write) | Manage projects and employee allocation percentages |
| `GET` / `POST` / `PATCH` | `/api/leaves`, `/api/blockers`, `/api/deliveries`, `/api/evidence` | Domain-scoped | Leave tracking (`hr`/`admin`), blockers (`pmo`/`manager`/`employee` create) |

## File Uploads & Bulk EOD (`/api/uploads`)
All file uploads pass extension whitelist, path sanitization, size check (`MAX_UPLOAD_SIZE_MB`), and binary magic-byte / encoding validation (`415` on tampered/malicious payloads).
| Method | Endpoint | Allowed Roles | Description |
|---|---|---|---|
| `POST` | `/api/uploads/scrum/preview` & `/commit` | `admin`, `pmo`, `manager` | Preview & commit Scrum PDF/Excel/CSV (Google Sheets table, text, OCR fallback, manual column mapping, duplicate check) |
| `POST` | `/api/uploads/scrum-pdf` | `admin`, `pmo`, `manager` | Direct Scrum `.pdf` upload & extraction |
| `GET` | `/api/uploads/hrms-template` | `admin`, `hr` | Download HRMS Attendance Excel template |
| `POST` | `/api/uploads/hrms/preview` & `/commit` | `admin`, `hr` | Preview & commit HRMS Excel/CSV with column mapping & overwrite guard |
| `POST` | `/api/uploads/hrms-excel` | `admin`, `hr` | Direct HRMS `.xlsx`/`.xls` ingestion |
| `POST` | `/api/uploads/eod-bulk/preview` & `/commit` | `admin`, `pmo`, `manager` | Parse multi-employee EOD text, `.txt`, or `.csv`, allow manual edits, commit safely |
| `GET` | `/api/uploads/unmatched` & `POST /resolve-unmatched` | `admin`, `hr`, `pmo`, `manager` | Resolve unmatched/ambiguous names & optionally save employee aliases |

## Tasks, HR/PMO Evaluations, Daily Cockpit & Monthly (`/api`)
| Method | Endpoint | Allowed Roles | Description |
|---|---|---|---|
| `GET` / `POST` / `PATCH` / `DELETE` | `/api/tasks`, `/api/tasks/{id}/verify` | `admin`, `pmo`, `manager` (`employee` own status/hours) | Task lifecycle, PMO QA verification & rework recording |
| `GET` / `POST` / `PATCH` / `POST /decision` | `/api/hr-evaluations` | `admin`, `hr` (`manager` read; `employee` own approved) | 6-parameter (1–5) HR evaluations + HRMS/leave evidence preview |
| `GET` / `POST` / `PATCH` / `POST /decision` | `/api/pmo-evaluations` | `admin`, `pmo` (`manager` read; `employee` own approved) | 8-parameter (1–5) PMO evaluations + Scrum/EOD/task evidence preview |
| `POST` / `GET` | `/api/daily/compute`, `/api/daily/cockpit` | `admin`, `hr`, `pmo`, `manager` | Exception-first Daily Management Cockpit with 9 exception buckets & 5 KPIs |
| `POST` | `/api/daily/{id}/hr-review` / `/pmo-review` / `/bulk-approve` | Domain-locked (`hr` vs `pmo`) | Domain-separated daily reviews & bulk clean approval |
| `POST` / `GET` | `/api/monthly/generate`, `/api/monthly` | Staff (`employee`: finalized only) | Monthly rollups (`employee` sees approved/finalized only) |
| `POST` | `/api/monthly/{id}/hr-approve` | `admin`, `hr` | Independent HR monthly approval/override |
| `POST` | `/api/monthly/{id}/pmo-approve` | `admin`, `pmo` | Independent PMO monthly approval/override |
| `POST` | `/api/monthly/{id}/management-approve` | `admin`, `manager` | Executive management review & monthly sign-off |

## Reports, Health, Backups & Settings (`/api`)
| Method | Endpoint | Allowed Roles | Description |
|---|---|---|---|
| `GET` | `/api/reports/dossier` & `/dossier/export?format=pdf\|xlsx` | Role-scoped (`employee`: own finalized only) | Individual monthly report separating Measured Data vs Reviewer Observations |
| `GET` | `/api/reports/preview` & `/export?format=xlsx\|csv\|pdf` | Matrix enforced (`hr_monthly`, `pmo_monthly`, `management_summary`, `monthly`, `daily`, `attendance`, `tasks`) | Multi-format Excel, CSV, and PDF exports |
| `GET` | `/api/health` | Public | DB connectivity, uptime, and upload/backup storage readiness |
| `GET` | `/api/system/metrics` | `admin`, `manager` | Runtime counts (users, active sessions, employees, batches, audit logs, backups) |
| `GET` | `/api/audit-logs` | `admin`, `hr`, `pmo`, `manager` | Filterable security & operational audit log |
| `GET` / `POST` | `/api/backups`, `/api/backups/{file}/download`, `/restore` | `admin` | Create, download, and atomically restore SHA-256 verified ZIP DB backups |
| `GET` / `PUT` | `/api/settings` | `admin` (write) | Configurable HR/PMO scoring weights (must sum to 100%) and late rules |
