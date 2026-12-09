# Fryday – Database Schema Reference

**Database Engine**: PostgreSQL 16 (`Fryday_db`, port `5432` internal / `${DB_PORT:-5434}` host)  
**ORM & Migrations**: SQLAlchemy 2.0 + Alembic (`alembic upgrade head`)

## Alembic Migration Chain

1. `90008f0e1528` (`initial_Fryday_schema`): Core users, employees, uploads, tasks, daily/monthly evaluations, audit logs, and settings.
2. `d32967a1211c` (`prompt2_full_domain_schema`): Departments, designations, projects, project assignments, HR/PMO criteria definitions, leave records, task history, blockers, delivery records, performance evidence, and notifications.
3. `976fb2e5db99` (`prompt3_hr_parameter_evaluations`): 6-parameter HR evaluation breakdown (`hr_parameter_evaluations`).
4. `87bbe1c45b6d` (`prompt4_pmo_parameter_evaluations`): 8-parameter PMO evaluation breakdown (`pmo_parameter_evaluations`).
5. `f20c5a567174` (`prompt5_6_ingestion_fields`): Scrum period/project/confidence/OCR fields, HRMS leave status/balance, Bulk EOD commitments/missing-info tracking.
6. `a1b2c3d4e5f6` (`prompt10_security_sessions_mgmt_approval`): `user_sessions` (JWT session ID `jti`, CSRF binding, revocation) and `monthly_evaluations` management approval sign-off columns.

---

## Core Tables (28 Tables)

### Identity, Sessions & Governance
| Table | Key Columns & Constraints | Purpose |
|---|---|---|
| `users` | `id` PK, `email` UNIQUE, `password_hash` (bcrypt), `role` (`super_admin\|project_manager\|hr\|employee`), `is_active`, `failed_login_attempts`, `locked_until`, `totp_secret`, `totp_enabled`, `last_login_at` | System authentication, RBAC identity, login lockout and TOTP 2FA |
| `user_sessions` | `id` PK, `jti` UNIQUE, `user_id` FK→`users`, `csrf_token`, `ip_address`, `is_revoked`, `expires_at`, `last_seen_at` | Revocable server-side sessions & double-submit CSRF |
| `audit_logs` | `id` PK, `user_id` FK→`users`, `user_email`, `user_role`, `action`, `entity_type`, `entity_id`, `details` JSONB, `ip_address`, `created_at` | Immutable security, import, evaluation, and backup audit trail |
| `system_settings` | `key` PK, `value`, `value_type`, `category`, `updated_by` FK→`users` | Configurable HR/PMO weights, standard check-in time, grace period |

### Organization & Employee Directory
| Table | Key Columns & Constraints | Purpose |
|---|---|---|
| `departments` | `id` PK, `code` UNIQUE, `name` UNIQUE, `head_user_id` FK→`users` | Organizational departments |
| `designations` | `id` PK, `title` UNIQUE, `department_id` FK→`departments`, `level` | Job titles & hierarchy |
| `projects` | `id` PK, `project_code` UNIQUE, `name` UNIQUE, `pmo_owner_id` FK→`users`, `status` | PMO-managed projects |
| `employees` | `id` PK, `employee_code` UNIQUE, `email` UNIQUE, `full_name`, `department`, `designation`, `aliases` JSONB, `user_id` FK→`users` | Master employee directory (zero fake records seeded) |
| `employee_project_assignments` | `id` PK, `employee_id` FK→`employees`, `project_id` FK→`projects`, `allocation_pct`, `is_active` | Resource allocation & over-allocation detection |

### Document Ingestion (Scrum, HRMS, Bulk EOD)
| Table | Key Columns & Constraints | Purpose |
|---|---|---|
| `upload_batches` | `id` PK, `batch_type` (`scrum_pdf\|hrms_excel\|bulk_eod`), `report_date`, `file_hash`, `status`, `error_details` JSONB | Deduplication (`batch_type + report_date + file_hash`), history & error tracking |
| `scrum_entries` | `id` PK, `batch_id` FK→`upload_batches`, `employee_id` FK→`employees`, `entry_date`, `period_type`, `project_name`, `today_plan`, `yesterday_work`, `blockers`, `extraction_confidence`, `extraction_method`, `match_status` | Extracted daily/weekly Scrum PDF/Excel rows |
| `hrms_attendance_records` | `id` PK, `batch_id` FK→`upload_batches`, `employee_id` FK→`employees`, `attendance_date`, `status`, `check_in`, `check_out`, `work_hours`, `late_minutes`, `leave_type`, `leave_status`, `leave_balance` | Verified HRMS attendance & leave snapshots |
| `eod_submissions` | `id` PK, `batch_id` FK→`upload_batches`, `employee_id` FK→`employees`, `eod_date`, `project_name`, `completed_tasks`, `pending_tasks`, `next_day_commitments`, `blockers`, `missing_information` JSONB, `review_status` | Bulk & individual EOD submissions |
| `leave_records` | `id` PK, `employee_id` FK→`employees`, `hrms_record_id` FK→`hrms_attendance_records`, `leave_type`, `start_date`, `end_date`, `days_count`, `status` | Approved/pending leave tracking |

### Tasks, Blockers & Delivery
| Table | Key Columns & Constraints | Purpose |
|---|---|---|
| `tasks` | `id` PK, `task_code` UNIQUE, `employee_id` FK→`employees`, `project_id` FK→`projects`, `priority`, `status`, `due_date`, `is_on_time`, `verification_status` | Task assignments, completion, and PMO QA verification |
| `employee_task_history` | `id` PK, `task_id` FK→`tasks`, `employee_id` FK→`employees`, `changed_by` FK→`users`, `previous_status`, `new_status` | Task state change log |
| `blockers` | `id` PK, `employee_id` FK→`employees`, `project_id` FK→`projects`, `task_id` FK→`tasks`, `severity`, `status`, `reported_date` | Tracked blockers & escalations |
| `delivery_records` | `id` PK, `task_id` FK→`tasks`, `employee_id` FK→`employees`, `delivery_date`, `planned_date`, `status` (`on_time\|delayed\|early\|rework`), `delay_days` | Timeliness & rework observations |
| `notifications` | `id` PK, `user_id` FK→`users`, `category`, `title`, `message`, `is_read` | Actionable role alerts |

### HR, PMO, Daily & Monthly Performance Evaluations
| Table | Key Columns & Constraints | Purpose |
|---|---|---|
| `hr_performance_criteria` | `id` PK, `code` UNIQUE, `name`, `weight_pct`, `max_score` | Configurable HR criteria catalog |
| `pmo_performance_criteria` | `id` PK, `code` UNIQUE, `name`, `weight_pct`, `max_score` | Configurable PMO criteria catalog |
| `hr_evaluations` | `id` PK, `employee_id` FK→`employees`, `period_month`, `overall_hr_score`, `approval_status`, `reviewer_id`, `approved_by` | Human-entered HR evaluation header |
| `hr_parameter_evaluations` | `id` PK, `hr_evaluation_id` FK→`hr_evaluations`, `parameter_key`, `score` (1–5), `evidence`, `remarks`, `improvement_requirement` | 6 HR parameters (`authority`, `punctuality`, `responsiveness`, `leave_management`, `people_conflict_management`, `workplace_behaviour`) |
| `pmo_evaluations` | `id` PK, `employee_id` FK→`employees`, `period_month`, `overall_pmo_score`, `approval_status`, `reviewer_id`, `approved_by` | Human-entered PMO evaluation header |
| `pmo_parameter_evaluations` | `id` PK, `pmo_evaluation_id` FK→`pmo_evaluations`, `parameter_key`, `score` (1–5), `monthly_evidence`, `expected_result`, `actual_result`, `reviewer_remarks`, `improvement_areas` | 8 PMO parameters (`daily_scrum_management`, `scrum_eod_submission`, `adhoc_management`, `task_switching_management`, `resource_allocation`, `delivery_time_response`, `quality_of_work`, `overall_work_performance`) |
| `daily_performance_records` | `id` PK, `UNIQUE(employee_id, record_date)`, `hr_daily_score`, `pmo_daily_score`, `discrepancies` JSONB, `hr_approval_status`, `pmo_approval_status` | Synthesized daily pulse & exception review record |
| `monthly_evaluations` | `id` PK, `UNIQUE(employee_id, period_month)`, `hr_final_score`, `pmo_final_score`, `hr_approval_status`, `pmo_approval_status`, `management_approval_status`, `overall_score`, `status` | Monthly rollup with independent HR, PMO & Management sign-off gates |
| `performance_evidence` | `id` PK, `employee_id` FK→`employees`, `domain`, `evidence_date`, `period_month`, `source_type`, `source_id` | Cross-domain traceable evidence links |
