"""Config Center service: validation, settings application, audit logging, test connections."""

from datetime import datetime, timezone
from typing import Any
import smtplib
import imaplib
import ssl

from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.secrets import SECRET_MASK, decrypt_secret, encrypt_secret
from app.models.system import SystemSetting
from app.models.user import User
from app.services.settings_service import (
    get_settings_map,
    validate_settings_update,
    get_category_from_key,
)

# Secret keys that must be encrypted
SECRET_KEYS = {
    "smtp_password",
    "drive_client_secret",
    "email_inbox_password",
    "slack_webhook_url",
    "smart_assist_api_key",
    "mcp_token",
}

# Risky settings that require confirm popup
RISKY_KEYS = {
    "hr_weight_pct",
    "pmo_weight_pct",
    "auto_approve_enabled",
    "smtp_password",
    "drive_client_secret",
    "email_inbox_password",
    "slack_webhook_url",
    "smart_assist_api_key",
    "mcp_token",
    "session_timeout_minutes",
    "password_min_length",
    "max_login_attempts",
    "lockout_duration_minutes",
    "require_2fa",
    "secret_key_rotation_days",
    "app_name",
    "primary_color",
    "secondary_color",
    "custom_css",
    "backup_retention_days",
    "backup_schedule_cron",
}

# Tab definitions with their settings keys
CONFIG_TABS: dict[str, dict[str, Any]] = {
    "organization": {
        "label": "Organization",
        "keys": [
            "app_name", "org_timezone", "org_address", "org_phone", "org_email", "holiday_calendar",
        ],
    },
    "users_scope": {
        "label": "Users and Scope",
        "keys": [
            "user_default_role", "pm_scoping_mode", "hr_default_scope",
        ],
    },
    "scoring": {
        "label": "Scoring",
        "keys": [
            "hr_weight_pct", "pmo_weight_pct",
            "hr_attendance_weight", "hr_punctuality_weight", "hr_compliance_weight",
            "pmo_scrum_weight", "pmo_eod_weight", "pmo_delivery_weight",
            "blocker_penalty_points",
        ],
    },
    "challenges": {
        "label": "Challenges",
        "keys": [
            "challenge_enabled", "challenge_target_pct", "challenge_daily_xp_cap",
            "challenge_eod_cutoff", "challenge_backdate_days", "challenge_leaderboard_enabled",
        ],
    },
    "attendance_rules": {
        "label": "Attendance Rules",
        "keys": [
            "standard_checkin_time", "late_grace_minutes", "working_days",
        ],
    },
    "auto_approval_rules": {
        "label": "Auto-Approval Rules",
        "keys": [
            "auto_approve_enabled", "auto_approve_threshold",
        ],
    },
    "data_sources": {
        "label": "Data Sources",
        "keys": [
            "drive_client_id", "drive_client_secret", "drive_folder_id",
            "email_inbox_host", "email_inbox_port", "email_inbox_user", "email_inbox_password",
        ],
        "testable": ["drive", "email_inbox"],
    },
    "schedules": {
        "label": "Schedules",
        "keys": [
            "backup_schedule_cron",
        ],
    },
    "notifications": {
        "label": "Notifications",
        "keys": [
            "notification_email_enabled", "notification_slack_enabled", "slack_webhook_url",
            "smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from",
            "email_template_daily_digest_subject", "email_template_daily_digest_body",
            "email_template_report_subject", "email_template_report_body",
            "email_template_challenge_weekly_subject", "email_template_challenge_weekly_body",
        ],
        "testable": ["smtp"],
    },
    "smart_assist": {
        "label": "Smart Assist",
        "keys": [
            "smart_assist_enabled", "smart_assist_provider", "smart_assist_api_key", "smart_assist_model",
        ],
        "testable": ["smart_assist"],
    },
    "mcp": {
        "label": "MCP",
        "keys": [
            "mcp_enabled", "mcp_endpoint", "mcp_token",
        ],
    },
    "data_backup": {
        "label": "Data and Backup",
        "keys": [
            "backup_retention_days",
        ],
    },
    "security": {
        "label": "Security",
        "keys": [
            "session_timeout_minutes", "password_min_length", "max_login_attempts",
            "lockout_duration_minutes", "require_2fa", "secret_key_rotation_days",
        ],
    },
    "branding": {
        "label": "Branding",
        "keys": [
            "app_name", "logo_url", "primary_color", "secondary_color", "custom_css",
        ],
    },
}


def get_tab_settings(db: Session, tab_id: str, user: User) -> dict[str, Any]:
    """Return settings for a specific tab, with secrets masked for non-admins or HR."""
    settings_map = get_settings_map(db)
    tab = CONFIG_TABS.get(tab_id)
    if not tab:
        return {}

    keys = tab.get("keys", [])
    result: dict[str, Any] = {}
    for k in keys:
        val = settings_map.get(k)
        # Secrets are NEVER returned to the browser in full (all roles)
        if k in SECRET_KEYS:
            result[k] = SECRET_MASK if val and not isinstance(val, dict) else ""
        else:
            result[k] = val if not isinstance(val, dict) else str(val)

    # Add metadata
    meta = {}
    for k in keys:
        row = db.query(SystemSetting).filter(SystemSetting.key == k).first()
        if row:
            meta[k] = {
                "value_type": row.value_type,
                "category": row.category,
                "description": row.description,
                "is_secret": row.is_secret,
                "is_risky": k in RISKY_KEYS,
            }
        else:
            meta[k] = {
                "value_type": "string",
                "category": get_category_from_key(k),
                "description": "",
                "is_secret": k in SECRET_KEYS,
                "is_risky": k in RISKY_KEYS,
            }
    return {"settings": result, "meta": meta, "tab": tab}


def get_all_tabs_meta(user: User) -> dict[str, Any]:
    """Return metadata for all tabs visible to the user's role."""
    tabs_meta = {}

    for tab_id, tab in CONFIG_TABS.items():
        # HR read-only on certain tabs; hide some entirely
        if user.role == "hr" and tab_id in ["users_scope", "mcp", "schedules", "data_backup", "security", "branding"]:
            tabs_meta[tab_id] = {
                "label": tab["label"],
                "visible": True,
                "read_only": True,
                "hidden_keys": [],  # HR sees all keys in visible tabs
            }
        elif user.role == "hr" and tab_id in ["data_sources", "notifications"]:
            tabs_meta[tab_id] = {
                "label": tab["label"],
                "visible": True,
                "read_only": True,
                "hidden_keys": [k for k in tab["keys"] if k in SECRET_KEYS],
            }
        else:
            tabs_meta[tab_id] = {
                "label": tab["label"],
                "visible": True,
                "read_only": user.role == "hr",  # HR read-only on all
                "hidden_keys": [],
            }
    return tabs_meta


# Workspace-wide security, mail, backup, scoring and automation settings that a
# Project Manager must never change (privilege escalation / score manipulation).
SUPER_ADMIN_ONLY_SETTINGS = {
    "require_2fa",
    "max_login_attempts",
    "lockout_duration_minutes",
    "session_timeout_minutes",
    "password_min_length",
    "secret_key_rotation_days",
    "auto_approve_threshold",
}
SUPER_ADMIN_ONLY_PREFIXES = (
    "smtp_",
    "drive_",
    "email_inbox_",
    "backup_",
    "smart_assist_",
    "mcp_",
    "slack_",
    "weight_",
)


def is_super_admin_only_setting(key: str) -> bool:
    return (
        key in SUPER_ADMIN_ONLY_SETTINGS
        or key.startswith(SUPER_ADMIN_ONLY_PREFIXES)
        or key.endswith("_weight_pct")
    )


def apply_settings(db: Session, updates: dict[str, str], user: User, request: Any) -> dict[str, Any]:
    """Validate, apply settings changes, and audit log with old/new values."""
    if user.role != "super_admin":
        blocked = sorted(key for key in updates if is_super_admin_only_setting(key))
        if blocked:
            return {
                "success": False,
                "errors": [f"Only the Super Admin can change these settings: {', '.join(blocked)}."],
            }

    # Validate
    current_map = get_settings_map(db)
    unknown = sorted(key for key in updates if key not in current_map)
    if unknown:
        return {"success": False, "errors": [f"Unknown setting key(s): {', '.join(unknown)}"]}
    str_updates: dict[str, str] = {k: (v if isinstance(v, str) else str(v)) for k, v in updates.items()}
    proposed = {**{k:(v if isinstance(v,str) else str(v)) for k,v in current_map.items()}, **str_updates}
    errors = validate_settings_update(proposed)
    if errors:
        return {"success": False, "errors": errors}

    changes = []
    for key, new_val in updates.items():
        row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if not row:
            continue
        # Never overwrite a secret with a masked placeholder sent back by the UI
        if key in SECRET_KEYS and new_val and set(new_val) <= {"•", "*"}:
            continue
        old_val = row.value
        if key in SECRET_KEYS:
            changed = decrypt_secret(old_val) != (new_val or "")
            old_display = "***REDACTED***"
            new_display = "***REDACTED***"
        else:
            changed = old_val != (new_val or "")
            old_display = old_val
            new_display = new_val
        if not changed:
            continue

        # Encrypt new secret if needed
        if key in SECRET_KEYS:
            row.value = encrypt_secret(new_val) if new_val else ""
            row.is_secret = True
        else:
            row.value = new_val or ""
            row.is_secret = False
        row.updated_by = user.id
        row.updated_at = datetime.now(timezone.utc)
        changes.append({
            "key": key,
            "old": old_display,
            "new": new_display,
        })

    if changes:
        log_audit(
            db,
            action="UPDATE_CONFIG_SETTINGS",
            entity_type="system_setting",
            user=user,
            details={"changes": changes},
            request=request,
        )
    db.commit()

    # Also update scheduled job if backup schedule changed
    if "backup_schedule_cron" in updates:
        from app.services.scheduler_service import get_job, update_job
        job = get_job(db, "nightly_backup")
        if job:
            update_job(db, job=job, schedule_cron=updates["backup_schedule_cron"], user=user)

    return {"success": True, "changes": changes}


def test_connection(db: Session, source: str, user: User, request: Any) -> dict[str, Any]:
    """Test connection to an external data source."""
    settings_map = get_settings_map(db)

    if source == "smtp":
        host = str(settings_map.get("smtp_host", "smtp.gmail.com"))
        port = int(str(settings_map.get("smtp_port", "587") or 587))
        username = str(settings_map.get("smtp_user", ""))
        password = str(settings_map.get("smtp_password", ""))

        if not username or not password:
            return {"success": False, "message": "SMTP credentials not configured."}

        try:
            with smtplib.SMTP(host, port, timeout=10) as server:
                server.starttls(context=ssl.create_default_context())
                server.login(username, password)
            return {"success": True, "message": f"SMTP connection to {host}:{port} successful."}
        except Exception as e:
            return {"success": False, "message": f"SMTP connection failed: {e}"}

    elif source == "drive":
        client_id = settings_map.get("drive_client_id", "")
        client_secret = settings_map.get("drive_client_secret", "")

        if not client_id or not client_secret:
            return {"success": False, "message": "Google Drive credentials not configured."}

        # For now, just validate format; full OAuth flow requires user consent
        # In production, this would initiate OAuth and test token refresh
        if len(client_id) < 10 or len(client_secret) < 10:
            return {"success": False, "message": "Google Drive credentials appear invalid (too short)."}
        return {"success": True, "message": "Google Drive credentials format valid. Full OAuth test requires user consent."}

    elif source == "email_inbox":
        host = str(settings_map.get("email_inbox_host", "imap.gmail.com"))
        port = int(str(settings_map.get("email_inbox_port", "993") or 993))
        username = str(settings_map.get("email_inbox_user", ""))
        password = str(settings_map.get("email_inbox_password", ""))

        if not username or not password:
            return {"success": False, "message": "Email inbox credentials not configured."}

        try:
            with imaplib.IMAP4_SSL(host, port, timeout=10) as imap:
                imap.login(username, password)
                imap.select("INBOX", readonly=True)
            return {"success": True, "message": f"IMAP connection to {host}:{port} successful."}
        except Exception as e:
            return {"success": False, "message": f"IMAP connection failed: {e}"}

    elif source == "smart_assist":
        provider = str(settings_map.get("smart_assist_provider", "openai"))
        api_key = str(settings_map.get("smart_assist_api_key", ""))

        if not api_key:
            return {"success": False, "message": f"{provider} API key not configured."}

        # Validate format based on provider
        if provider == "openai" and not api_key.startswith("sk-"):
            return {"success": False, "message": "OpenAI API key format invalid (should start with 'sk-')."}
        if provider == "anthropic" and not api_key.startswith("sk-ant-"):
            return {"success": False, "message": "Anthropic API key format invalid (should start with 'sk-ant-')."}

        # For production, would make a lightweight API call (e.g., /models list)
        return {"success": True, "message": f"{provider} API key format valid. Live call not executed in test."}

    else:
        return {"success": False, "message": f"Unknown test source: {source}"}


def get_risky_keys_list() -> list[str]:
    return list(RISKY_KEYS)


def get_secret_keys_list() -> list[str]:
    return list(SECRET_KEYS)
