"""System settings management and initial admin bootstrap (zero fake employee seeding)."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.core.secrets import SECRET_MASK, encrypt_secret, decrypt_secret
from app.models.operations import HrPerformanceCriterion, PmoPerformanceCriterion
from app.models.system import SystemSetting
from app.models.user import User

DEFAULT_SETTINGS: list[dict] = [
    # ---- Organization ----
    {
        "key": "org_timezone",
        "value": "Asia/Kolkata",
        "value_type": "string",
        "category": "organization",
        "description": "IANA timezone name used across the workspace.",
    },
    {
        "key": "org_address",
        "value": "",
        "value_type": "string",
        "category": "organization",
        "description": "Organization address shown on reports and exports.",
    },
    {
        "key": "org_phone",
        "value": "",
        "value_type": "string",
        "category": "organization",
        "description": "Organization contact phone number.",
    },
    {
        "key": "org_email",
        "value": "",
        "value_type": "string",
        "category": "organization",
        "description": "Organization contact email address.",
    },
    {
        "key": "holiday_calendar",
        "value": "[]",
        "value_type": "json",
        "category": "organization",
        "description": 'Organization holiday dates as a JSON list of ISO dates, e.g. ["2026-01-26", "2026-03-04"].',
    },
    # ---- Users and Scope ----
    {
        "key": "user_default_role",
        "value": "hr",
        "value_type": "string",
        "category": "users_scope",
        "description": "Default role assigned to newly created user accounts.",
    },
    {
        "key": "pm_scoping_mode",
        "value": "project",
        "value_type": "string",
        "category": "users_scope",
        "description": "How Project Manager data scope is resolved (project or department).",
    },
    {
        "key": "hr_default_scope",
        "value": "all",
        "value_type": "string",
        "category": "users_scope",
        "description": "Default visibility scope for HR accounts (all or department).",
    },
    # ---- Scoring Weights ----
    {
        "key": "hr_weight_pct",
        "value": "40",
        "value_type": "float",
        "category": "scoring_weights",
        "description": "Weight (%) of HR Evaluation in the composite Fryday score.",
    },
    {
        "key": "pmo_weight_pct",
        "value": "60",
        "value_type": "float",
        "category": "scoring_weights",
        "description": "Weight (%) of PMO Evaluation in the composite Fryday score.",
    },
    # ---- Daily HR Score Sub-Weights (must sum to 100) ----
    {
        "key": "hr_attendance_weight",
        "value": "50",
        "value_type": "float",
        "category": "hr_rules",
        "description": "Weight (%) of attendance in daily HR score.",
    },
    {
        "key": "hr_punctuality_weight",
        "value": "30",
        "value_type": "float",
        "category": "hr_rules",
        "description": "Weight (%) of punctuality in daily HR score.",
    },
    {
        "key": "hr_compliance_weight",
        "value": "20",
        "value_type": "float",
        "category": "hr_rules",
        "description": "Weight (%) of leave & policy compliance in daily HR score.",
    },
    # ---- Daily PMO Score Sub-Weights (must sum to 100) ----
    {
        "key": "pmo_scrum_weight",
        "value": "25",
        "value_type": "float",
        "category": "pmo_rules",
        "description": "Weight (%) of Daily Scrum discipline in daily PMO score.",
    },
    {
        "key": "pmo_eod_weight",
        "value": "35",
        "value_type": "float",
        "category": "pmo_rules",
        "description": "Weight (%) of EOD submission discipline in daily PMO score.",
    },
    {
        "key": "pmo_delivery_weight",
        "value": "40",
        "value_type": "float",
        "category": "pmo_rules",
        "description": "Weight (%) of task delivery & timeliness in daily PMO score.",
    },
    # ---- Additional scoring settings ----
    {
        "key": "blocker_penalty_points",
        "value": "5",
        "value_type": "float",
        "category": "pmo_rules",
        "description": "Daily PMO deduction when an unresolved blocker is active.",
    },
    # ---- Challenge Engine ----
    {
        "key": "challenge_enabled",
        "value": "true",
        "value_type": "bool",
        "category": "challenges",
        "description": "Enable the XP / missions / streak engagement engine.",
    },
    {
        "key": "challenge_target_pct",
        "value": "0.9",
        "value_type": "float",
        "category": "challenges",
        "description": "Completion ratio used for auto-scaled missions (e.g. 0.9 = 90% of expected working days).",
    },
    {
        "key": "challenge_daily_xp_cap",
        "value": "100",
        "value_type": "int",
        "category": "challenges",
        "description": "Maximum XP a user can earn from events in one day.",
    },
    {
        "key": "challenge_eod_cutoff",
        "value": "19:00",
        "value_type": "string",
        "category": "challenges",
        "description": "EOD on-time cutoff (HH:MM, organization timezone) for the on-time EOD mission.",
    },
    {
        "key": "challenge_backdate_days",
        "value": "1",
        "value_type": "int",
        "category": "challenges",
        "description": "How many days back a late submission may still count towards missions.",
    },
    {
        "key": "challenge_leaderboard_enabled",
        "value": "true",
        "value_type": "bool",
        "category": "challenges",
        "description": "Show the team/department weekly leaderboard.",
    },
    # ---- Attendance Rules ----
    {
        "key": "standard_checkin_time",
        "value": "09:30",
        "value_type": "string",
        "category": "hr_rules",
        "description": "Standard shift start time (HH:MM, 24-hour) used to detect late arrivals.",
    },
    {
        "key": "late_grace_minutes",
        "value": "15",
        "value_type": "int",
        "category": "hr_rules",
        "description": "Grace window in minutes after standard check-in before marking late.",
    },
    {
        "key": "working_days",
        "value": "mon,tue,wed,thu,fri",
        "value_type": "string",
        "category": "schedule",
        "description": "Comma-separated working days (mon,tue,wed,thu,fri,sat,sun).",
    },
    # ---- Auto-Approval Rules ----
    {
        "key": "auto_approve_enabled",
        "value": "false",
        "value_type": "bool",
        "category": "auto_app_rules",
        "description": "Enable auto-approval of zero-exception daily records.",
    },
    {
        "key": "auto_approve_threshold",
        "value": "90",
        "value_type": "int",
        "category": "auto_app_rules",
        "description": "Composite daily score threshold (%) above which no auto-approval (only when enabled).",
    },
    # ---- Data Sources ----
    {
        "key": "smtp_host",
        "value": "smtp.gmail.com",
        "value_type": "string",
        "category": "data_sources",
        "description": "SMTP server hostname for email notifications.",
    },
    {
        "key": "smtp_port",
        "value": "587",
        "value_type": "int",
        "category": "data_sources",
        "description": "SMTP server port.",
    },
    {
        "key": "smtp_user",
        "value": "no-reply@company.com",
        "value_type": "string",
        "category": "data_sources",
        "description": "SMTP authentication username.",
    },
    {
        "key": "smtp_password",
        "value": "",
        "value_type": "string",
        "category": "data_sources",
        "description": "SMTP server password (encrypted when stored).",
    },
    {
        "key": "smtp_from",
        "value": "no-reply@company.com",
        "value_type": "string",
        "category": "data_sources",
        "description": "Default sender address for outgoing emails.",
    },
    {
        "key": "drive_client_id",
        "value": "",
        "value_type": "string",
        "category": "data_sources",
        "description": "Google Drive API client ID (encrypted at rest).",
    },
    {
        "key": "drive_client_secret",
        "value": "",
        "value_type": "string",
        "category": "data_sources",
        "description": "Google Drive API client secret (encrypted at rest).",
    },
    {
        "key": "drive_folder_id",
        "value": "",
        "value_type": "string",
        "category": "data_sources",
        "description": "Default Google Drive folder ID for uploads.",
    },
    {
        "key": "email_inbox_host",
        "value": "imap.gmail.com",
        "value_type": "string",
        "category": "data_sources",
        "description": "IMAP server hostname for email inbox polling.",
    },
    {
        "key": "email_inbox_port",
        "value": "993",
        "value_type": "int",
        "category": "data_sources",
        "description": "IMAP server port.",
    },
    {
        "key": "email_inbox_user",
        "value": "",
        "value_type": "string",
        "category": "data_sources",
        "description": "IMAP account username for email inbox polling.",
    },
    {
        "key": "email_inbox_password",
        "value": "",
        "value_type": "string",
        "category": "data_sources",
        "description": "IMAP account password (encrypted at rest).",
    },
    # ---- Schedules ----
    {
        "key": "backup_schedule_cron",
        "value": "0 2 * * *",
        "value_type": "string",
        "category": "schedule",
        "description": "Cron schedule for nightly database backup job.",
    },
    # ---- Notifications ----
    {
        "key": "notification_email_enabled",
        "value": "true",
        "value_type": "bool",
        "category": "notifications",
        "description": "Enable email notifications for exceptions and digests.",
    },
    {
        "key": "notification_slack_enabled",
        "value": "false",
        "value_type": "bool",
        "category": "notifications",
        "description": "Enable Slack notifications for exceptions and digests.",
    },
    {
        "key": "slack_webhook_url",
        "value": "",
        "value_type": "string",
        "category": "notifications",
        "description": "Slack incoming webhook URL (encrypted at rest).",
    },
    {
        "key": "email_template_daily_digest_subject",
        "value": "Fryday Daily Digest - {{date}}",
        "value_type": "string",
        "category": "notifications",
        "description": "Subject template for daily digest email.",
    },
    {
        "key": "email_template_daily_digest_body",
        "value": "<h2>Fryday Daily Digest ({{date}})</h2><p>Hello {{recipient_name}},</p><p>Missing EODs: <strong>{{missing_eods}}</strong><br/>Open blockers: <strong>{{open_blockers}}</strong><br/>Late/Absent: <strong>{{late_absent}}</strong></p><p>Please review the Daily Cockpit in Fryday.</p><p style='color:#666'>- Fryday</p>",
        "value_type": "string",
        "category": "notifications",
        "description": "HTML body template for daily digest email. Placeholders: {{date}}, {{recipient_name}}, {{missing_eods}}, {{open_blockers}}, {{late_absent}}.",
    },
    {
        "key": "email_template_report_subject",
        "value": "Fryday Report - {{report_type}} - {{period}}",
        "value_type": "string",
        "category": "notifications",
        "description": "Subject template for report email.",
    },
    {
        "key": "email_template_report_body",
        "value": "<h2>Fryday {{report_type}} Report</h2><p>Hello {{recipient_name}},</p><p>Your requested report for <strong>{{period}}</strong> is ready.</p><p>{{summary}}</p><p style='color:#666'>- Fryday</p>",
        "value_type": "string",
        "category": "notifications",
        "description": "HTML body template for report email. Placeholders: {{recipient_name}}, {{report_type}}, {{period}}, {{summary}}.",
    },
    {
        "key": "email_template_challenge_weekly_subject",
        "value": "Fryday Weekly Challenge Recap - {{period}}",
        "value_type": "string",
        "category": "notifications",
        "description": "Subject template for the weekly challenge recap email.",
    },
    {
        "key": "email_template_challenge_weekly_body",
        "value": "<h2>Your week in Fryday</h2><p>Hello {{recipient_name}},</p><p>You earned <strong>{{xp}} XP</strong> (Level {{level}} - {{level_title}}) with a <strong>{{streak}}-day streak</strong>.</p><p>Missions completed: <strong>{{missions_completed}} / {{missions_total}}</strong></p><p>Top team this week: <strong>{{top_team}}</strong></p><p style='color:#666'>- Fryday</p>",
        "value_type": "string",
        "category": "notifications",
        "description": "HTML body template for the weekly challenge recap. Placeholders: {{recipient_name}}, {{period}}, {{xp}}, {{level}}, {{level_title}}, {{streak}}, {{missions_completed}}, {{missions_total}}, {{top_team}}.",
    },
    # ---- Smart Assist ----
    {
        "key": "smart_assist_enabled",
        "value": "false",
        "value_type": "bool",
        "category": "smart_assist",
        "description": "Enable Smart Assist (LLM conversational AI) features.",
    },
    {
        "key": "smart_assist_provider",
        "value": "openai",
        "value_type": "string",
        "category": "smart_assist",
        "description": "LLM provider: openai, anthropic, or local.",
    },
    {
        "key": "smart_assist_api_key",
        "value": "",
        "value_type": "string",
        "category": "smart_assist",
        "description": "LLM API key (encrypted at rest).",
    },
    {
        "key": "smart_assist_model",
        "value": "gpt-4o-mini",
        "value_type": "string",
        "category": "smart_assist",
        "description": "LLM model name for generation.",
    },
    # ---- MCP ----
    {
        "key": "mcp_enabled",
        "value": "false",
        "value_type": "bool",
        "category": "mcp",
        "description": "Enable MCP (Managed Connector Protocol) endpoints.",
    },
    {
        "key": "mcp_endpoint",
        "value": "https://mcp.fryday.local",
        "value_type": "string",
        "category": "mcp",
        "description": "MCP connector endpoint URL.",
    },
    {
        "key": "mcp_token",
        "value": "",
        "value_type": "string",
        "category": "mcp",
        "description": "MCP bearer token (encrypted at rest).",
    },
    # ---- Data and Backup ----
    {
        "key": "backup_retention_days",
        "value": "30",
        "value_type": "int",
        "category": "backup",
        "description": "Number of recent backup archives to retain.",
    },
    # ---- Security ----
    {
        "key": "session_timeout_minutes",
        "value": "480",
        "value_type": "int",
        "category": "security",
        "description": "User session timeout in minutes.",
    },
    {
        "key": "password_min_length",
        "value": "8",
        "value_type": "int",
        "category": "security",
        "description": "Minimum password length for user accounts.",
    },
    {
        "key": "max_login_attempts",
        "value": "5",
        "value_type": "int",
        "category": "security",
        "description": "Maximum failed login attempts before account lockout.",
    },
    {
        "key": "lockout_duration_minutes",
        "value": "15",
        "value_type": "int",
        "category": "security",
        "description": "How long an account stays locked after too many failed logins.",
    },
    {
        "key": "require_2fa",
        "value": "false",
        "value_type": "bool",
        "category": "security",
        "description": "Require two-factor authentication for login.",
    },
    {
        "key": "secret_key_rotation_days",
        "value": "90",
        "value_type": "int",
        "category": "security",
        "description": "Days before SECRET_KEY rotation is recommended.",
    },
    # ---- Branding ----
    {
        "key": "app_name",
        "value": "Fryday – HR & PMO Performance Management System",
        "value_type": "string",
        "category": "branding",
        "description": "Application name displayed in UI.",
    },
    {
        "key": "logo_url",
        "value": "",
        "value_type": "string",
        "category": "branding",
        "description": "URL of the application logo image.",
    },
    {
        "key": "primary_color",
        "value": "#0f1115",
        "value_type": "string",
        "category": "branding",
        "description": "Primary brand color (hex).",
    },
    {
        "key": "secondary_color",
        "value": "#1e293b",
        "value_type": "string",
        "category": "branding",
        "description": "Secondary brand color (hex).",
    },
    {
        "key": "custom_css",
        "value": "",
        "value_type": "string",
        "category": "branding",
        "description": "Custom CSS overrides for the UI.",
    },
]

DEFAULT_HR_CRITERIA: list[dict] = [
    {
        "code": "HR_AUTHORITY",
        "name": "Authority",
        "weight_pct": 16.67,
        "max_score": 5.0,
        "description": "Evaluate policy implementation, decision ownership and fair handling of responsibilities.",
    },
    {
        "code": "HR_PUNCTUALITY",
        "name": "Punctuality",
        "weight_pct": 16.67,
        "max_score": 5.0,
        "description": "Use verified attendance records and HRMS data.",
    },
    {
        "code": "HR_RESPONSIVENESS",
        "name": "Responsiveness",
        "weight_pct": 16.67,
        "max_score": 5.0,
        "description": "Measure documented response time to employee and management requests.",
    },
    {
        "code": "HR_LEAVE_MGMT",
        "name": "Leave Management",
        "weight_pct": 16.67,
        "max_score": 5.0,
        "description": "Measure leave record accuracy, timely approvals and coordination.",
    },
    {
        "code": "HR_CONFLICT_MGMT",
        "name": "People Conflict Management",
        "weight_pct": 16.66,
        "max_score": 5.0,
        "description": "Measure documented complaint handling, follow-up and resolution.",
    },
    {
        "code": "HR_BEHAVIOUR",
        "name": "Workplace Behaviour",
        "weight_pct": 16.66,
        "max_score": 5.0,
        "description": "Use documented professional conduct, communication and fairness observations.",
    },
]

DEFAULT_PMO_CRITERIA: list[dict] = [
    {
        "code": "PMO_DAILY_SCRUM",
        "name": "Daily Scrum Management",
        "weight_pct": 12.5,
        "max_score": 5.0,
        "description": "Check whether daily scrum activities and follow-ups are managed.",
    },
    {
        "code": "PMO_SCRUM_EOD",
        "name": "Scrum EOD Submission",
        "weight_pct": 12.5,
        "max_score": 5.0,
        "description": "Measure submission completeness and punctuality.",
    },
    {
        "code": "PMO_ADHOC",
        "name": "Adhoc Management",
        "weight_pct": 12.5,
        "max_score": 5.0,
        "description": "Measure handling of unexpected work and urgent requirements.",
    },
    {
        "code": "PMO_TASK_SWITCHING",
        "name": "Task Switching Management",
        "weight_pct": 12.5,
        "max_score": 5.0,
        "description": "Measure priority changes, reassignment and communication.",
    },
    {
        "code": "PMO_RESOURCE_ALLOC",
        "name": "Resource Allocation",
        "weight_pct": 12.5,
        "max_score": 5.0,
        "description": "Measure workload distribution and resource utilization.",
    },
    {
        "code": "PMO_DELIVERY_RESPONSE",
        "name": "Delivery Time Response",
        "weight_pct": 12.5,
        "max_score": 5.0,
        "description": "Measure commitment tracking, delay communication and escalation.",
    },
    {
        "code": "PMO_QUALITY",
        "name": "Quality of Work",
        "weight_pct": 12.5,
        "max_score": 5.0,
        "description": "Measure defects, rework and accepted deliverables.",
    },
    {
        "code": "PMO_WORK_PERF",
        "name": "Overall Work Performance",
        "weight_pct": 12.5,
        "max_score": 5.0,
        "description": "Measure ownership, task completion and execution.",
    },
]


def ensure_defaults(db: Session) -> None:
    """Ensure default system settings and bootstrap admin exist without creating fake employees."""
    existing_keys = {row.key for row in db.query(SystemSetting.key).all()}
    for item in DEFAULT_SETTINGS:
        if item["key"] not in existing_keys:
            # Encrypt secret fields before storing
            value = item["value"]
            if item["key"] in {
                "smtp_password",
                "drive_client_secret",
                "email_inbox_password",
                "slack_webhook_url",
                "smart_assist_api_key",
                "mcp_token",
            }:
                value = encrypt_secret(value)
            db.add(SystemSetting(
                key=item["key"],
                value=value,
                value_type=item["value_type"],
                category=item["category"],
                description=item["description"],
                is_secret=item["key"] in {
                    "smtp_password",
                    "drive_client_secret",
                    "email_inbox_password",
                    "slack_webhook_url",
                    "smart_assist_api_key",
                    "mcp_token",
                },
            ))
        else:
            # Ensure existing rows have is_secret set properly for new keys
            row = db.query(SystemSetting).filter(SystemSetting.key == item["key"]).first()
            if row and row.is_secret is None:
                row.is_secret = False
                db.flush()

    existing_hr = {row.code for row in db.query(HrPerformanceCriterion.code).all()}
    for item in DEFAULT_HR_CRITERIA:
        if item["code"] not in existing_hr:
            db.add(HrPerformanceCriterion(**item))

    existing_pmo = {row.code for row in db.query(PmoPerformanceCriterion.code).all()}
    for item in DEFAULT_PMO_CRITERIA:
        if item["code"] not in existing_pmo:
            db.add(PmoPerformanceCriterion(**item))

    user_count = db.query(User).count()
    cfg = get_settings()
    # An empty workspace normally starts through the in-app setup wizard
    # ("Create your admin account"). A bootstrap admin is only created when the
    # operator explicitly configured INITIAL_ADMIN_* (e.g. automated deploys or
    # tests) so a default password never ships silently.
    initial_admin_configured = bool(
        getattr(cfg, "model_fields_set", set()) & {"INITIAL_ADMIN_EMAIL", "INITIAL_ADMIN_PASSWORD"}
    )
    if user_count == 0 and initial_admin_configured:
        admin = User(
            email=cfg.INITIAL_ADMIN_EMAIL.lower(),
            full_name=cfg.INITIAL_ADMIN_NAME,
            password_hash=hash_password(cfg.INITIAL_ADMIN_PASSWORD),
            role="super_admin",
            is_active=True,
            # A bootstrap password came from configuration or a default; always
            # force the operator to choose their own on first sign-in.
            must_change_password=True,
        )
        db.add(admin)

    db.commit()


def get_settings_map(db: Session) -> dict[str, str | dict]:
    """Return all system settings as a key -> (decrypted) value dictionary."""
    rows = db.query(SystemSetting).all()
    if not rows:
        ensure_defaults(db)
        rows = db.query(SystemSetting).all()
    result: dict[str, str | dict] = {}
    for r in rows:
        if r.is_secret and r.value:
            result[r.key] = decrypt_secret(r.value)
        else:
            result[r.key] = r.value
    return result


def get_float_setting(settings_map: dict[str, str | dict], key: str, default: float) -> float:
    try:
        v = settings_map.get(key, default)
        return float(v if isinstance(v, (int, float, str)) else default)
    except (TypeError, ValueError):
        return default


def get_int_setting(settings_map: dict[str, str | dict], key: str, default: int) -> int:
    try:
        v = settings_map.get(key, default)
        return int(float(v if isinstance(v, (int, float, str)) else default))
    except (TypeError, ValueError):
        return default


def get_bool_setting(settings_map: dict[str, str | dict], key: str, default: bool = False) -> bool:
    val = settings_map.get(key, str(default))
    sval = val.strip().lower() if isinstance(val, str) else str(default).lower()
    return sval in ("true", "1", "yes", "y")


@dataclass(frozen=True)
class SecurityPolicy:
    """Runtime-enforced security policy derived from the Config Center."""

    password_min_length: int = 8
    max_login_attempts: int = 5
    lockout_duration_minutes: int = 15
    session_timeout_minutes: int = 480
    require_2fa: bool = False


def get_security_policy(db: Session) -> SecurityPolicy:
    """Read and validate security settings from the database.

    Values are clamped to safe bounds so a bad Config Center value cannot
    disable brute-force protection or create an unusable policy.
    """
    smap = get_settings_map(db)
    return SecurityPolicy(
        password_min_length=min(max(get_int_setting(smap, "password_min_length", 8), 8), 64),
        max_login_attempts=min(max(get_int_setting(smap, "max_login_attempts", 5), 1), 100),
        lockout_duration_minutes=min(max(get_int_setting(smap, "lockout_duration_minutes", 15), 1), 1440),
        session_timeout_minutes=min(max(get_int_setting(smap, "session_timeout_minutes", 480), 5), 43200),
        require_2fa=get_bool_setting(smap, "require_2fa", False),
    )


def mask_secret_values(settings_map: dict[str, str | dict] | list) -> dict[str, str | dict] | list:
    """Return masked settings for safe display. Accepts a dict or a list of ORM rows / dicts."""
    secret_keys = {
        "smtp_password",
        "drive_client_secret",
        "email_inbox_password",
        "slack_webhook_url",
        "smart_assist_api_key",
        "mcp_token",
    }
    if isinstance(settings_map, list):
        result = []
        for r in settings_map:
            if isinstance(r, dict):
                item = dict(r)
                key = item.get("key")
                if key in secret_keys and item.get("value"):
                    item["value"] = SECRET_MASK
                result.append(item)
            else:
                key = getattr(r, "key", None)
                value = getattr(r, "value", "")
                result.append({
                    "key": key,
                    "value": SECRET_MASK if (key in secret_keys and value) else value,
                    "value_type": getattr(r, "value_type", "string"),
                    "category": getattr(r, "category", "general"),
                    "description": getattr(r, "description", None),
                    "updated_at": getattr(r, "updated_at", None),
                    "is_secret": bool(getattr(r, "is_secret", False)) or key in secret_keys,
                    "is_risky": key in {"hr_weight_pct", "pmo_weight_pct", "auto_approve_enabled",
                                        "smtp_password", "drive_client_secret", "email_inbox_password",
                                        "slack_webhook_url", "smart_assist_api_key", "mcp_token",
                                        "session_timeout_minutes", "password_min_length", "max_login_attempts",
                                        "require_2fa", "secret_key_rotation_days", "app_name",
                                        "primary_color", "secondary_color", "custom_css",
                                        "backup_retention_days", "backup_schedule_cron"},
                })
        return result
    # dict
    result_dict: dict[str, str | dict] = {}
    for k, v in settings_map.items():
        if k in secret_keys and isinstance(v, str):
            result_dict[k] = SECRET_MASK
        else:
            result_dict[k] = v
    return result_dict


def set_setting(db: Session, key: str, value: str, user_id: int | None = None) -> SystemSetting:
    """Set a single setting value, encrypting secrets as needed."""
    rows = {r.key: r for r in db.query(SystemSetting).all()}
    if key not in rows:
        # New setting — determine if it's a secret
        is_secret = key in {
            "smtp_password",
            "drive_client_secret",
            "email_inbox_password",
            "slack_webhook_url",
            "smart_assist_api_key",
            "mcp_token",
        }
        encrypted = encrypt_secret(value) if is_secret else value
        new_row = SystemSetting(
            key=key,
            value=encrypted,
            value_type="string",
            category=get_category_from_key(key),
            description="",
            is_secret=is_secret,
            updated_by=user_id,
        )
        db.add(new_row)
        db.commit()
        db.refresh(new_row)
        return new_row
    row = rows[key]
    # Check if we need to change secret status
    needs_encryption = key in {
        "smtp_password",
        "drive_client_secret",
        "email_inbox_password",
        "slack_webhook_url",
        "smart_assist_api_key",
        "mcp_token",
    }
    old_value = row.value
    if needs_encryption and not row.is_secret:
        # Transition from plain to encrypted — encrypt existing value
        new_encrypted = encrypt_secret(old_value) if old_value else ""
        row.value = new_encrypted
        row.is_secret = True
    elif not needs_encryption and row.is_secret:
        # Transition from encrypted to plain — decrypt existing value
        new_decrypted = decrypt_secret(old_value) if old_value else ""
        row.value = new_decrypted
        row.is_secret = False
    # Now update the value
    if needs_encryption:
        row.value = encrypt_secret(value) if value else ""
    else:
        row.value = value or ""
    row.updated_by = user_id
    from datetime import datetime, timezone
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def get_category_from_key(key: str) -> str:
    """Determine category from a settings key."""
    # Map keys to categories similar to DEFAULT_SETTINGS
    secret_keys = {
        "smtp_password", "drive_client_secret", "email_inbox_password",
        "slack_webhook_url", "smart_assist_api_key", "mcp_token",
    }
    scoring = {"hr_weight_pct", "pmo_weight_pct", "blocker_penalty_points"}
    hr_rules = {"standard_checkin_time", "late_grace_minutes", "hr_attendance_weight",
                "hr_punctuality_weight", "hr_compliance_weight", "working_days"}
    auto_app = {"auto_approve_enabled", "auto_approve_threshold"}
    data_src = {"smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from",
                "drive_client_id", "drive_client_secret", "drive_folder_id",
                "email_inbox_host", "email_inbox_port", "email_inbox_user", "email_inbox_password",
                "backup_schedule_cron"}
    schedules = {"backup_retention_days"}
    notifications = {"notification_email_enabled", "notification_slack_enabled", "slack_webhook_url"}
    smart_assist = {"smart_assist_enabled", "smart_assist_provider", "smart_assist_api_key", "smart_assist_model"}
    mcp = {"mcp_enabled", "mcp_endpoint", "mcp_token"}
    data_backup = {"backup_retention_days"}
    security = {"session_timeout_minutes", "password_min_length", "max_login_attempts", "lockout_duration_minutes", "require_2fa", "secret_key_rotation_days"}
    branding = {"app_name", "logo_url", "primary_color", "secondary_color", "custom_css"}

    if key in secret_keys:
        return "data_sources"
    if key in {"org_timezone", "org_address", "org_phone", "org_email", "holiday_calendar"}:
        return "organization"
    if key in scoring:
        return "scoring_weights"
    if key in hr_rules:
        return "hr_rules"
    if key in auto_app:
        return "auto_app_rules"
    if key in data_src:
        return "data_sources"
    if key in schedules:
        return "schedule"
    if key in notifications:
        return "notifications"
    if key in smart_assist:
        return "smart_assist"
    if key in mcp:
        return "mcp"
    if key in data_backup:
        return "backup"
    if key in security:
        return "security"
    if key in branding:
        return "branding"
    return "general"


_NUMERIC_SETTING_KEYS = (
    "hr_weight_pct",
    "pmo_weight_pct",
    "hr_attendance_weight",
    "hr_punctuality_weight",
    "hr_compliance_weight",
    "pmo_scrum_weight",
    "pmo_eod_weight",
    "pmo_delivery_weight",
    "auto_approve_threshold",
    "session_timeout_minutes",
    "password_min_length",
    "max_login_attempts",
    "lockout_duration_minutes",
    "backup_retention_days",
    "challenge_target_pct",
    "challenge_daily_xp_cap",
    "challenge_backdate_days",
)


def validate_settings_update(settings_map: dict[str, str]) -> list[str]:
    """Return list of validation error messages. Empty list = valid."""
    errors: list[str] = []

    # 0. Every numeric setting must actually be a number (never a 500).
    for key in _NUMERIC_SETTING_KEYS:
        if key in settings_map:
            try:
                float(settings_map[key])
            except (TypeError, ValueError):
                errors.append(f"{key} must be a number.")
    if errors:
        return errors

    # 1. HR and PMO weights must sum to 100
    hr_w = float(settings_map.get("hr_weight_pct", "40"))
    pmo_w = float(settings_map.get("pmo_weight_pct", "60"))
    if round(hr_w + pmo_w, 2) != 100.0:
        errors.append("HR Weight (%) and PMO Weight (%) must sum to exactly 100.")

    # 2. Daily HR sub-weights must sum to 100
    hr_att = float(settings_map.get("hr_attendance_weight", "50"))
    hr_pun = float(settings_map.get("hr_punctuality_weight", "30"))
    hr_cmp = float(settings_map.get("hr_compliance_weight", "20"))
    if round(hr_att + hr_pun + hr_cmp, 2) != 100.0:
        errors.append("HR Attendance, Punctuality, and Compliance weights must sum to exactly 100.")

    # 3. Daily PMO sub-weights must sum to 100
    pmo_scrum = float(settings_map.get("pmo_scrum_weight", "25"))
    pmo_eod = float(settings_map.get("pmo_eod_weight", "35"))
    pmo_del = float(settings_map.get("pmo_delivery_weight", "40"))
    if round(pmo_scrum + pmo_eod + pmo_del, 2) != 100.0:
        errors.append("PMO Scrum, EOD, and Delivery weights must sum to exactly 100.")

    def int_setting(key: str, default: int) -> int:
        """Integer setting that never raises on a decimal like '90.5'."""
        number = float(settings_map.get(key, str(default)))
        if number != int(number):
            errors.append(f"{key} must be a whole number.")
        return int(number)

    # 4. Auto-approval threshold bounds
    aa_threshold = int_setting("auto_approve_threshold", 90)
    if aa_threshold < 0 or aa_threshold > 100:
        errors.append("Auto-approval threshold must be between 0 and 100.")

    # 5. Session timeout must be positive
    session_timeout = int_setting("session_timeout_minutes", 480)
    if session_timeout <= 0:
        errors.append("Session timeout must be a positive number of minutes.")

    # 6. Password minimum length
    pwd_min = int_setting("password_min_length", 8)
    if pwd_min < 1 or pwd_min > 64:
        errors.append("Password minimum length must be between 1 and 64.")

    # 7. Max login attempts must be positive
    max_attempts = int_setting("max_login_attempts", 5)
    if max_attempts < 1:
        errors.append("Max login attempts must be at least 1.")

    # 7b. Lockout duration bounds
    lockout = int_setting("lockout_duration_minutes", 15)
    if lockout < 1 or lockout > 1440:
        errors.append("Lockout duration must be between 1 and 1440 minutes.")

    # 8. Backup retention days must be positive
    retention = int_setting("backup_retention_days", 30)
    if retention < 1:
        errors.append("Backup retention days must be at least 1.")

    return errors
