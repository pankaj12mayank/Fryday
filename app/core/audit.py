"""Audit logging helper for recording traceable system actions."""

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.system import AuditLog
from app.models.user import User


def log_audit(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: str | int | None = None,
    user: User | None = None,
    details: dict | None = None,
    request: Request | None = None,
) -> AuditLog:
    """Persist an immutable audit log entry inside the current session."""
    ip_address = None
    if request and request.client:
        ip_address = request.client.host

    entry = AuditLog(
        user_id=user.id if user else None,
        user_email=user.email if user else "system",
        user_role=user.role if user else "system",
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=details or {},
        ip_address=ip_address,
    )
    db.add(entry)
    return entry
