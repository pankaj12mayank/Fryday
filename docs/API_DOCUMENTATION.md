# Fryday – REST API & Role Permissions Documentation

> **Source of truth:** the live OpenAPI schema at `/openapi.json` (and Swagger UI at `/docs`). Fryday currently exposes **127 operations across 105 paths**. This document is a curated overview; if it disagrees with OpenAPI, OpenAPI wins.
>
> **Canonical roles:** `super_admin`, `project_manager`, `hr`, `employee`. Older revisions of this document used `admin` / `pmo` / `manager`; those names no longer exist.

Interactive OpenAPI/Swagger documentation is served automatically at `/docs` and `/openapi.json`.

All mutating API requests (`POST`, `PUT`, `PATCH`, `DELETE`, excluding `/api/auth/login`, `/api/auth/2fa/login` and `/api/health`) require either an `Authorization: Bearer <jwt>` token or matching HttpOnly `Fryday_access` cookie paired with `X-CSRF-Token` matching `Fryday_csrf`.

---

## Authentication, Sessions & Users (`/api`)
| Method | Endpoint | Allowed Roles | Description |
|---|---|---|---|
| `POST` | `/api/auth/login` | Public | Verify bcrypt password. Returns a JWT session, or a short-lived 2FA challenge when TOTP is enabled. Enforces per-account lockout. |
| `POST` | `/api/auth/2fa/login` | Public (challenge token) | Complete a 2FA login with a valid 6-digit TOTP code |
| `GET` | `/api/auth/2fa/status` | Authenticated | Whether own TOTP 2FA is enabled and whether the workspace requires it |
| `POST` | `/api/auth/2fa/setup` | Authenticated | Generate a TOTP secret + `otpauth://` provisioning URI |
| `POST` | `/api/auth/2fa/enable` | Authenticated | Verify a TOTP code and activate 2FA |
| `POST` | `/api/auth/2fa/disable` | Authenticated | Disable 2FA after confirming the account password |
| `POST` | `/api/auth/logout` | Authenticated | Revoke active server-side session (`is_revoked=true`), clear cookies |
| `GET` | `/api/auth/csrf` | Authenticated | Refresh double-submit CSRF cookie & token |
| `GET` | `/api/auth/sessions` | Authenticated | List own sessions (`super_admin` sees all active/recent sessions) |
| `DELETE` | `/api/auth/sessions/{jti}` | Own / `super_admin` | Immediately revoke session |
| `GET` | `/api/auth/me` | Authenticated | Current user profile & linked `employee_id` |
| `POST` | `/api/auth/change-password` | Authenticated | Update password (runtime length from Config Center, upper/lower/digit) & revoke other sessions |
| `GET` | `/api/users` | `super_admin`, `hr`, `project_manager` | List system accounts (supports `limit`/`offset`, returns `X-Total-Count`) |
| `POST` / `PATCH` / `DELETE` | `/api/users`, `/api/users/{id}` | `super_admin` | Create, update, deactivate, or delete system users |

## Employees, Organization & Operations (`/api`)
| Method | Endpoint | Allowed Roles | Description |
|---|---|---|---|
| `GET` | `/api/employees` / `/api/employees/{id}` | Authenticated | Directory search/filter (`employee` restricted strictly to own record) |
| `GET` | `/api/employees/template/download` | `super_admin`, `hr` | Download Employee Excel import template |
| `POST` | `/api/employees/import` | `super_admin`, `hr` | Validated `.xlsx`/`.xls` bulk employee import |
| `POST` / `PATCH` / `DELETE` | `/api/employees` | `super_admin`, `hr` | Create, edit, delete employee profiles |
| `GET` / `POST` | `/api/departments`, `/api/designations` | `super_admin`, `hr` (write) | Manage organizational departments & designations |
| `GET` / `POST` | `/api/projects`, `/api/assignments` | `super_admin`, `project_manager` (write) | Manage projects and employee allocation percentages |
| `GET` / `POST` / `PATCH` | `/api/leaves`, `/api/blockers`, `/api/deliveries`, `/api/evidence` | Domain-scoped | Leave tracking (`hr`/`super_admin`), blockers (`project_manager`/`employee` create) |

## File Uploads & Bulk EOD (`/api/uploads`)
All file uploads pass extension whitelist, path sanitization, size check (`MAX_UPLOAD_SIZE_MB`), and binary magic-byte / encoding validation (`415` on tampered/malicious payloads).
| Method | Endpoint | Allowed Roles | Description |
|---|---|---|---|
| `POST` | `/api/uploads/scrum/preview` & `/commit` | `super_admin`, `project_manager` | Preview & commit Scrum PDF/Excel/CSV (Google Sheets table, text, OCR fallback, manual column mapping, duplicate check) |
| `POST` | `/api/uploads/scrum-pdf` | `super_admin`, `project_manager` | Direct Scrum `.pdf` upload & extraction |
| `GET` | `/api/uploads/hrms-template` | `super_admin`, `hr` | Download HRMS Attendance Excel template |
| `POST` | `/api/uploads/hrms/preview` & `/commit` | `super_admin`, `hr` | Preview & commit HRMS Excel/CSV with column mapping & overwrite guard |
| `POST` | `/api/uploads/hrms-excel` | `super_admin`, `hr` | Direct HRMS `.xlsx`/`.xls` ingestion |
| `POST` | `/api/uploads/eod-bulk/preview` & `/commit` | `super_admin`, `project_manager` | Parse multi-employee EOD text, `.txt`, or `.csv`, allow manual edits, commit safely |
| `GET` | `/api/uploads/unmatched` & `POST /resolve-unmatched` | `super_admin`, `hr`, `project_manager` | Resolve unmatched/ambiguous names & optionally save employee aliases |

## Tasks, HR/PMO Evaluations, Daily Cockpit & Monthly (`/api`)
| Method | Endpoint | Allowed Roles | Description |
|---|---|---|---|
| `GET` / `POST` / `PATCH` / `DELETE` | `/api/tasks`, `/api/tasks/{id}/verify` | `super_admin`, `project_manager` (`employee` own status/hours) | Task lifecycle, PMO QA verification & rework recording |
| `GET` / `POST` / `PATCH` / `POST /decision` | `/api/hr-evaluations` | `super_admin`, `hr` (`project_manager` read; `employee` own approved) | 6-parameter (1–5) HR evaluations + HRMS/leave evidence preview |
| `GET` / `POST` / `PATCH` / `POST /decision` | `/api/pmo-evaluations` | `super_admin`, `project_manager` (`project_manager` read; `employee` own approved) | 8-parameter (1–5) PMO evaluations + Scrum/EOD/task evidence preview |
| `POST` / `GET` | `/api/daily/compute`, `/api/daily/cockpit` | `super_admin`, `hr`, `project_manager` | Exception-first Daily Management Cockpit with 9 exception buckets & 5 KPIs |
| `POST` | `/api/daily/{id}/hr-review` / `/pmo-review` / `/bulk-approve` | Domain-locked (`hr` vs `project_manager`) | Domain-separated daily reviews & bulk clean approval |
| `POST` / `GET` | `/api/monthly/generate`, `/api/monthly` | Staff (`employee`: finalized only) | Monthly rollups (`employee` sees approved/finalized only) |
| `POST` | `/api/monthly/{id}/hr-approve` | `super_admin`, `hr` | Independent HR monthly approval/override |
| `POST` | `/api/monthly/{id}/pmo-approve` | `super_admin`, `project_manager` | Independent PMO monthly approval/override |
| `POST` | `/api/monthly/{id}/management-approve` | `super_admin`, `project_manager` | Executive management review & monthly sign-off |

## Reports, Health, Backups & Settings (`/api`)
| Method | Endpoint | Allowed Roles | Description |
|---|---|---|---|
| `GET` | `/api/reports/dossier` & `/dossier/export?format=pdf\|xlsx` | Role-scoped (`employee`: own finalized only) | Individual monthly report separating Measured Data vs Reviewer Observations |
| `GET` | `/api/reports/preview` & `/export?format=xlsx\|csv\|pdf` | Matrix enforced (`hr_monthly`, `pmo_monthly`, `management_summary`, `monthly`, `daily`, `attendance`, `tasks`) | Multi-format Excel, CSV, and PDF exports |
| `GET` | `/api/health` | Public | DB connectivity, uptime, and upload/backup storage readiness |
| `GET` | `/api/system/metrics` | `super_admin`, `project_manager` | Runtime counts (users, active sessions, employees, batches, audit logs, backups) |
| `GET` | `/api/audit-logs` | `super_admin`, `hr`, `project_manager` | Filterable security & operational audit log |
| `GET` / `POST` | `/api/backups`, `/api/backups/{file}/download`, `/restore` | `super_admin` | Create, download, and atomically restore SHA-256 verified ZIP DB backups |
| `GET` / `PUT` | `/api/settings` | `super_admin` (write) | Configurable HR/PMO scoring weights (must sum to 100%) and late rules |
