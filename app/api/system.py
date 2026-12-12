"""System health, operational metrics, Audit Logs, Database Backup/Restore, and System Settings endpoints."""

from datetime import datetime, timezone
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_roles
from app.models.employee import Employee
from app.models.system import AuditLog, SystemSetting
from app.models.uploads import UploadBatch
from app.models.user import User, UserSession
from app.schemas.system import AuditLogOut, LogClearRequest, SettingItem, SettingsUpdateRequest
from app.services.backup_service import (
    create_database_backup,
    delete_database_backup,
    list_database_backups,
    resolve_backup_path,
    restore_database_backup,
)
from app.services.challenge_service import record_event, record_repeatable_event
from app.services.settings_service import ensure_defaults, mask_secret_values
from app.services.config_center_service import apply_settings

router = APIRouter(tags=["System, Audit, Backups & Settings"])
_APP_START_UTC = datetime.now(timezone.utc)


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    settings = get_settings()
    db.execute(text("SELECT 1"))
    upload_ok = Path(settings.UPLOAD_DIR).exists()
    backup_ok = Path(settings.BACKUP_DIR).exists()
    uptime_sec = int((datetime.now(timezone.utc) - _APP_START_UTC).total_seconds())
    return {
        "status": "healthy" if (upload_ok and backup_ok) else "degraded",
        "database": "connected",
        "environment": settings.ENVIRONMENT,
        "uptime_seconds": uptime_sec,
        "storage": {"uploads_ready": upload_ok, "backups_ready": backup_ok},
    }


@router.get("/system/metrics")
def system_metrics(
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    return {
        "environment": settings.ENVIRONMENT,
        "https_enabled": settings.HTTPS_ENABLED,
        "uptime_seconds": int((datetime.now(timezone.utc) - _APP_START_UTC).total_seconds()),
        "users_total": db.query(User).count(),
        "active_sessions": db.query(UserSession).filter(UserSession.is_revoked.is_(False)).count(),
        "employees_total": db.query(Employee).count(),
        "upload_batches_total": db.query(UploadBatch).count(),
        "audit_events_total": db.query(AuditLog).count(),
        "backups_count": len(list_database_backups()),
    }


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    action: str | None = None,
    entity_type: str | None = None,
    user_email: str | None = None,
    limit: int = 150,
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog)
    if current_user.role == "project_manager":
        q = q.filter(AuditLog.user_id == current_user.id)
    if action:
        q = q.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    if entity_type:
        q = q.filter(AuditLog.entity_type == entity_type.strip())
    if user_email:
        q = q.filter(AuditLog.user_email.ilike(f"%{user_email.strip()}%"))
    bounded = min(max(limit, 1), 500)
    return q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(bounded).all()


def _audit_log_item(row: AuditLog) -> dict:
    action = (row.action or "").upper()
    if "ERROR" in action or "FATAL" in action or "EXCEPTION" in action:
        category, severity = "error", "error"
    elif any(token in action for token in ("LOGIN", "LOGOUT", "SESSION", "PASSWORD", "2FA", "LOCKOUT")):
        category, severity = "security", "warning" if "FAIL" in action or "LOCK" in action else "info"
    else:
        category, severity = "audit", "info"
    return {
        "id": f"audit-{row.id}",
        "source_id": row.id,
        "category": category,
        "severity": severity,
        "timestamp": row.created_at.isoformat() if row.created_at else None,
        "actor": row.user_email or "system",
        "role": row.user_role or "system",
        "action": row.action,
        "entity": f"{row.entity_type or '-'}{f' #{row.entity_id}' if row.entity_id else ''}",
        "details": row.details or {},
        "ip_address": row.ip_address,
        "status": "logged",
    }


def _session_log_item(row: UserSession, users: dict[int, User], current_jti: str | None) -> dict:
    target = users.get(row.user_id)
    status = "revoked" if row.is_revoked else "active"
    severity = "info" if not row.is_revoked else "muted"
    return {
        "id": f"session-{row.id}",
        "source_id": row.id,
        "category": "session",
        "severity": severity,
        "timestamp": row.created_at.isoformat() if row.created_at else None,
        "actor": target.email if target else f"user #{row.user_id}",
        "role": target.role if target else "-",
        "action": "SESSION_ACTIVE" if not row.is_revoked else "SESSION_REVOKED",
        "entity": "user_session",
        "details": {
            "jti": row.jti,
            "ip_address": row.ip_address,
            "user_agent": row.user_agent,
            "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            "is_current": row.jti == current_jti,
            "status": status,
        },
        "ip_address": row.ip_address,
        "status": status,
    }


@router.get("/system/logs")
def list_system_logs(
    request: Request,
    category: str = "all",
    severity: str | None = None,
    limit: int = 50,
    offset: int = 0,
    current_user: User = Depends(require_roles("super_admin", "hr", "project_manager")),
    db: Session = Depends(get_db),
):
    """Unified, read-only activity log: audit trail, security events, sessions and fatal errors."""
    if category not in ("all", "audit", "security", "session", "error"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid log category.")
    if severity not in (None, "info", "warning", "error", "muted"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid log severity.")
    limit = min(max(limit, 1), 200)
    offset = max(offset, 0)

    audit_q = db.query(AuditLog)
    if current_user.role == "project_manager":
        audit_q = audit_q.filter(AuditLog.user_id == current_user.id)
    audit_rows = audit_q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(1000).all()
    items = [_audit_log_item(row) for row in audit_rows]

    if current_user.role == "super_admin":
        session_rows = db.query(UserSession).order_by(UserSession.created_at.desc()).limit(300).all()
        users = {u.id: u for u in db.query(User).all()}
        current_jti = getattr(request.state, "session_jti", None)
        items.extend(_session_log_item(row, users, current_jti) for row in session_rows)
    elif current_user.role == "project_manager":
        session_rows = (
            db.query(UserSession)
            .filter(UserSession.user_id == current_user.id)
            .order_by(UserSession.created_at.desc())
            .limit(100)
            .all()
        )
        users = {current_user.id: current_user}
        current_jti = getattr(request.state, "session_jti", None)
        items.extend(_session_log_item(row, users, current_jti) for row in session_rows)

    if severity:
        items = [item for item in items if item["severity"] == severity]
    counts = {
        "all": len(items),
        "audit": sum(1 for item in items if item["category"] == "audit"),
        "security": sum(1 for item in items if item["category"] == "security"),
        "session": sum(1 for item in items if item["category"] == "session"),
        "error": sum(1 for item in items if item["category"] == "error"),
    }
    if category != "all":
        items = [item for item in items if item["category"] == category]
    items.sort(key=lambda item: item["timestamp"] or "", reverse=True)

    return {
        "items": items[offset : offset + limit],
        "total": len(items),
        "limit": limit,
        "offset": offset,
        "counts": counts,
    }


@router.post("/system/logs/clear")
def clear_system_logs(
    payload: LogClearRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    """Clear explicitly selected log rows (current page). Active sessions are protected."""
    if not payload.ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Select at least one log entry to clear.")
    audit_ids = {int(item.split("-", 1)[1]) for item in payload.ids[:500] if item.startswith("audit-") and item.split("-", 1)[1].isdigit()}
    session_ids = {int(item.split("-", 1)[1]) for item in payload.ids[:500] if item.startswith("session-") and item.split("-", 1)[1].isdigit()}
    if payload.scope == "audit":
        session_ids = set()
    elif payload.scope == "session":
        audit_ids = set()

    if audit_ids:
        audit_rows = db.query(AuditLog).filter(AuditLog.id.in_(audit_ids)).all()
        for audit_row in audit_rows:
            db.delete(audit_row)
        deleted = len(audit_rows)
    else:
        deleted = 0

    if session_ids:
        sessions = db.query(UserSession).filter(UserSession.id.in_(session_ids)).all()
        blocked = [s.id for s in sessions if not s.is_revoked]
        if blocked:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Active sessions cannot be cleared. Revoke them first.",
            )
        for session_row in sessions:
            db.delete(session_row)
        deleted += len(sessions)

    if deleted == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The selected log entries no longer exist. Refresh and try again.",
        )

    log_audit(
        db,
        action="LOGS_CLEARED",
        entity_type="system_logs",
        entity_id=None,
        user=current_user,
        details={"scope": payload.scope, "count": deleted},
        request=request,
    )
    db.commit()
    record_repeatable_event(db, current_user, "admin_action", "activity_logs")
    return {"deleted": deleted, "scope": payload.scope}


@router.get("/backups")
def get_backups(current_user: User = Depends(require_roles("super_admin"))):
    return list_database_backups()


@router.post("/backups", status_code=status.HTTP_201_CREATED)
def trigger_backup(
    request: Request,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    info = create_database_backup(db)
    log_audit(
        db,
        action="DB_BACKUP_CREATED",
        entity_type="database_backup",
        entity_id=info["filename"],
        user=current_user,
        details={"size_bytes": info["size_bytes"], "total_rows": info["total_rows"], "sha256": info["sha256"]},
        request=request,
    )
    db.commit()
    record_event(db, current_user, "backup_verified", "database_backup", 0)
    return info


@router.get("/backups/{filename}/download")
def download_backup(
    filename: str,
    request: Request,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    path = resolve_backup_path(filename)
    log_audit(
        db,
        action="DB_BACKUP_DOWNLOADED",
        entity_type="database_backup",
        entity_id=path.name,
        user=current_user,
        request=request,
    )
    db.commit()
    media = "application/octet-stream" if path.name.endswith(".enc") else "application/zip"
    return FileResponse(path=str(path), media_type=media, filename=path.name)


@router.delete("/backups/{filename}")
def delete_backup(
    filename: str,
    request: Request,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    result = delete_database_backup(filename)
    log_audit(
        db,
        action="DB_BACKUP_DELETED",
        entity_type="database_backup",
        entity_id=result["filename"],
        user=current_user,
        details={"size_bytes": result["size_bytes"]},
        request=request,
    )
    db.commit()
    record_repeatable_event(db, current_user, "admin_action", "database_backup")
    return result


@router.post("/backups/{filename}/restore")
def restore_backup(
    filename: str,
    request: Request,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    result = restore_database_backup(db, filename)
    log_audit(
        db,
        action="DB_BACKUP_RESTORED",
        entity_type="database_backup",
        entity_id=result["restored_from"],
        user=current_user,
        details=result,
        request=request,
    )
    db.commit()
    record_repeatable_event(db, current_user, "admin_action", "database_backup")
    return result


@router.get("/settings", response_model=list[SettingItem])
def list_settings(
    current_user: User = Depends(require_roles("super_admin", "project_manager", "hr")),
    db: Session = Depends(get_db),
):
    rows = db.query(SystemSetting).order_by(SystemSetting.category, SystemSetting.key).all()
    if not rows:
        ensure_defaults(db)
        rows = db.query(SystemSetting).order_by(SystemSetting.category, SystemSetting.key).all()
    # Mask secret values for all users
    masked_rows = mask_secret_values(rows)
    return masked_rows


@router.put("/settings", response_model=list[SettingItem])
def update_settings(
    payload: SettingsUpdateRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    rows = {r.key: r for r in db.query(SystemSetting).all()}
    if not rows:
        ensure_defaults(db)
        rows = {r.key: r for r in db.query(SystemSetting).all()}

    result = apply_settings(db, payload.settings, current_user, request)
    if not result["success"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result["errors"])

    db.commit()
    record_repeatable_event(db, current_user, "admin_action", "system_settings")
    # Never echo real secret values back: the UI treats every response as masked.
    refreshed = db.query(SystemSetting).order_by(SystemSetting.category, SystemSetting.key).all()
    return mask_secret_values(refreshed)
