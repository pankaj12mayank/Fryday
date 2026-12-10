"""System health, operational metrics, Audit Logs, Database Backup/Restore, and System Settings endpoints."""

from datetime import datetime, timezone
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import or_, text
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.employee import Employee
from app.models.system import AuditLog, SystemSetting
from app.models.uploads import UploadBatch
from app.models.user import User, UserSession
from app.schemas.system import AuditLogOut, SettingItem, SettingsUpdateRequest
from app.services.backup_service import (
    create_database_backup,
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
        q = q.filter(or_(AuditLog.user_id == current_user.id, AuditLog.user_role == "project_manager"))
    if action:
        q = q.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    if entity_type:
        q = q.filter(AuditLog.entity_type == entity_type.strip())
    if user_email:
        q = q.filter(AuditLog.user_email.ilike(f"%{user_email.strip()}%"))
    return q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(min(limit, 500)).all()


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
    return result


@router.get("/settings", response_model=list[SettingItem])
def list_settings(
    current_user: User = Depends(get_current_user),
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
    return db.query(SystemSetting).order_by(SystemSetting.category, SystemSetting.key).all()
