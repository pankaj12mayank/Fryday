"""MCP token management, role/scope enforcement, rate limiting, and audited tool execution."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import threading
from typing import Any

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.scoping import ensure_employee_access, scoped_employee_ids
from app.models.employee import Employee
from app.models.mcp import McpToken
from app.models.user import User
from app.services.dashboard_service import get_overview_dashboard
from app.services.report_service import build_employee_monthly_dossier, build_report_dataset
from app.services.scoring_service import compute_daily_performance
from app.services.settings_service import get_settings_map, mask_secret_values


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _parse_date(value: Any):
    from datetime import date

    if value is None or value == "":
        return date.today()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _parse_month(value: Any) -> str:
    from datetime import date

    if value is None or value == "":
        return date.today().strftime("%Y-%m")
    s = str(value)
    date.fromisoformat(s + "-01")
    return s


@dataclass
class McpToolDef:
    name: str
    description: str
    roles: set[str]
    write: bool


TOOL_DEFS: dict[str, McpToolDef] = {
    "get_missing_eods": McpToolDef("get_missing_eods", "List employees missing EOD for a date within caller scope.", {"super_admin", "project_manager", "hr"}, False),
    "get_daily_pulse_summary": McpToolDef("get_daily_pulse_summary", "Get daily pulse summary and top exceptions within caller scope.", {"super_admin", "project_manager", "hr"}, False),
    "get_exceptions": McpToolDef("get_exceptions", "Get daily exceptions/discrepancies within caller scope.", {"super_admin", "project_manager", "hr"}, False),
    "trace_employee_monthly_evidence": McpToolDef("trace_employee_monthly_evidence", "Get employee monthly dossier/evidence trace.", {"super_admin", "project_manager", "hr"}, False),
    "draft_report": McpToolDef("draft_report", "Draft a report payload (no send/export side effects).", {"super_admin", "project_manager", "hr"}, False),
    "run_daily_pulse": McpToolDef("run_daily_pulse", "Compute/apply daily pulse. Requires confirm=true.", {"super_admin", "project_manager", "hr"}, True),
    "get_config": McpToolDef("get_config", "Get sanitized config/settings snapshot.", {"super_admin", "project_manager"}, False),
    "health_check": McpToolDef("health_check", "MCP/service health check.", {"super_admin", "project_manager", "hr"}, False),
}

_RATE_BUCKETS: dict[int, deque[float]] = defaultdict(deque)
_RATE_LOCK = threading.Lock()


def _enforce_rate_limit(token_row: McpToken) -> None:
    limit = max(1, int(token_row.rate_limit_per_minute or 30))
    now_ts = datetime.now(timezone.utc).timestamp()
    window = 60.0
    with _RATE_LOCK:
        bucket = _RATE_BUCKETS[token_row.id]
        cutoff = now_ts - window
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="MCP rate limit exceeded.")
        bucket.append(now_ts)


def create_mcp_token(
    db: Session,
    *,
    name: str,
    user: User,
    creator: User,
    description: str | None = None,
    expires_in_days: int | None = 90,
    rate_limit_per_minute: int = 30,
) -> tuple[McpToken, str]:
    if creator.role not in {"super_admin", "project_manager"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to create MCP tokens.")
    if user.role not in {"super_admin", "project_manager", "hr"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="MCP tokens can only be created for SA/PM/HR users.")
    raw = "fryday_mcp_" + secrets.token_urlsafe(32)
    row = McpToken(
        name=name.strip()[:120],
        token_hash=_hash_token(raw),
        token_prefix=raw[:12],
        user_id=user.id,
        created_by=creator.id,
        is_active=True,
        expires_at=utcnow() + timedelta(days=expires_in_days) if expires_in_days else None,
        rate_limit_per_minute=max(1, min(int(rate_limit_per_minute or 30), 300)),
        description=(description or "").strip()[:500] or None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, raw


def list_mcp_tokens(db: Session, current_user: User) -> list[McpToken]:
    q = db.query(McpToken).order_by(McpToken.created_at.desc())
    if current_user.role == "project_manager":
        q = q.filter(McpToken.created_by == current_user.id)
    elif current_user.role != "super_admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized.")
    return q.all()


def revoke_mcp_token(db: Session, token_id: int, current_user: User) -> McpToken:
    row = db.get(McpToken, token_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="MCP token not found.")
    if current_user.role == "project_manager" and row.created_by != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot revoke another PM's token.")
    if current_user.role not in {"super_admin", "project_manager"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized.")
    row.is_active = False
    row.revoked_at = utcnow()
    db.commit()
    db.refresh(row)
    return row


def delete_mcp_token(db: Session, token_id: int, current_user: User) -> dict[str, Any]:
    """Permanently remove a token row. Built-in MCP tools are unaffected."""
    row = db.get(McpToken, token_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="MCP token not found.")
    if current_user.role == "project_manager" and row.created_by != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot delete another PM's token.")
    if current_user.role not in {"super_admin", "project_manager"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized.")
    snapshot = {
        "id": row.id,
        "name": row.name,
        "token_prefix": row.token_prefix,
        "user_id": row.user_id,
        "is_active": row.is_active,
    }
    db.delete(row)
    db.commit()
    return snapshot


def authenticate_mcp_token(db: Session, request: Request) -> tuple[McpToken, User]:
    auth = request.headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing MCP bearer token.")
    raw = auth.split(" ", 1)[1].strip()
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing MCP bearer token.")
    row = db.query(McpToken).filter(McpToken.token_hash == _hash_token(raw)).first()
    if not row or not row.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked MCP token.")
    if row.expires_at and row.expires_at.replace(tzinfo=timezone.utc) < utcnow():
        row.is_active = False
        row.revoked_at = utcnow()
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="MCP token expired.")
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token user inactive or missing.")
    if user.role not in {"super_admin", "project_manager", "hr"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token role not permitted for MCP.")
    _enforce_rate_limit(row)
    row.last_used_at = utcnow()
    db.commit()
    return row, user


def _tool_list() -> list[dict[str, Any]]:
    return [
        {
            "name": d.name,
            "description": d.description,
            "roles": sorted(d.roles),
            "write": d.write,
            "requires_confirm": d.write,
        }
        for d in TOOL_DEFS.values()
    ]


def _get_missing_eods(db: Session, user: User, args: dict[str, Any]) -> dict[str, Any]:
    target_date = _parse_date(args.get("target_date"))
    allowed = scoped_employee_ids(db, user)
    summary = get_overview_dashboard(db, target_date, allowed)
    q = db.query(Employee).filter(Employee.status != "inactive")
    if allowed is not None:
        q = q.filter(Employee.id.in_(allowed) if allowed else Employee.id == -1)
    emps = q.all()
    from app.models.uploads import EodSubmission

    submitted = {
        e.employee_id
        for e in db.query(EodSubmission.employee_id).filter(EodSubmission.eod_date == target_date).all()
        if e.employee_id
    }
    missing = [
        {
            "employee_id": e.id,
            "employee_code": e.employee_code,
            "full_name": e.full_name,
            "department": e.department,
            "team_name": e.team_name,
        }
        for e in emps
        if e.id not in submitted
    ]
    return {
        "target_date": target_date.isoformat(),
        "missing_eod_count": len(missing),
        "missing_eods": missing,
        "kpi_missing_eod_today": summary["kpis"]["missing_eod_today"],
    }


def _get_daily_pulse_summary(db: Session, user: User, args: dict[str, Any]) -> dict[str, Any]:
    target_date = _parse_date(args.get("target_date"))
    allowed = scoped_employee_ids(db, user)
    overview = get_overview_dashboard(db, target_date, allowed)
    return {"target_date": target_date.isoformat(), "kpis": overview["kpis"], "top_exceptions": overview["employees_requiring_attention"][:10]}


def _get_exceptions(db: Session, user: User, args: dict[str, Any]) -> dict[str, Any]:
    target_date = _parse_date(args.get("target_date"))
    allowed = scoped_employee_ids(db, user)
    overview = get_overview_dashboard(db, target_date, allowed)
    return {"target_date": target_date.isoformat(), "exceptions_today": overview["kpis"]["exceptions_today"], "items": overview["employees_requiring_attention"]}


def _trace_employee_monthly_evidence(db: Session, user: User, args: dict[str, Any]) -> dict[str, Any]:
    employee_id = args.get("employee_id")
    if employee_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="employee_id is required.")
    employee_id = int(employee_id)
    ensure_employee_access(db, user, employee_id)
    period_month = _parse_month(args.get("period_month"))
    dossier = build_employee_monthly_dossier(db, employee_id, period_month)
    if not dossier:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    return {"period_month": period_month, "dossier": dossier}


def _draft_report(db: Session, user: User, args: dict[str, Any]) -> dict[str, Any]:
    report_type = str(args.get("report_type") or "daily").strip().lower()
    allowed_types = {
        "super_admin": {"daily", "monthly", "hr_monthly", "pmo_monthly", "management_summary", "attendance", "tasks"},
        "project_manager": {"daily", "monthly", "pmo_monthly", "tasks"},
        "hr": {"daily", "monthly", "hr_monthly", "attendance"},
    }.get(user.role, set())
    if report_type not in allowed_types:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Report type not allowed for role.")
    target_date = _parse_date(args.get("target_date")) if args.get("target_date") else None
    period_month = _parse_month(args.get("period_month")) if args.get("period_month") else None
    employee_id = int(args["employee_id"]) if args.get("employee_id") is not None else None
    if employee_id is not None:
        ensure_employee_access(db, user, employee_id)

    title, headers, rows = build_report_dataset(
        db,
        report_type=report_type,  # type: ignore[arg-type]
        target_date=target_date,
        period_month=period_month,
        department=str(args.get("department")) if args.get("department") else None,
        employee_id=employee_id,
        employee_ids=scoped_employee_ids(db, user),
    )
    preview_rows = rows[: min(25, len(rows))]
    return {
        "draft": True,
        "report_type": report_type,
        "title": title,
        "headers": headers,
        "row_count": len(rows),
        "preview_rows": preview_rows,
        "note": "Draft only. No export/email side effects performed.",
    }


def _run_daily_pulse(db: Session, user: User, args: dict[str, Any]) -> dict[str, Any]:
    if args.get("confirm") is not True:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="run_daily_pulse requires explicit confirm=true.")
    target_date = _parse_date(args.get("target_date"))
    allowed = scoped_employee_ids(db, user)
    q = db.query(Employee.id).filter(Employee.status != "inactive")
    if allowed is not None:
        q = q.filter(Employee.id.in_(allowed) if allowed else Employee.id == -1)
    ids = [eid for (eid,) in q.all()]
    if not ids:
        return {"target_date": target_date.isoformat(), "computed": 0, "message": "No employees in scope."}
    records = compute_daily_performance(db, target_date, employee_ids=ids)
    return {"target_date": target_date.isoformat(), "computed": len(records), "employee_ids": ids}


def _get_config(db: Session, user: User, args: dict[str, Any]) -> dict[str, Any]:
    if user.role not in {"super_admin", "project_manager"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="get_config is restricted to SA/PM.")
    settings_map = get_settings_map(db)
    sanitized = mask_secret_values({k: (v if isinstance(v,str) else str(v)) for k,v in settings_map.items()})
    if isinstance(sanitized, dict):
      for k in list(sanitized.keys()):
        lk = k.lower()
        if any(s in lk for s in ["secret", "password", "token", "api_key", "webhook"]):
            sanitized[k] = "***"
    cfg = sanitized if isinstance(sanitized, dict) else {}
    return {"config": cfg, "count": len(cfg)}


def _health_check(db: Session, user: User, args: dict[str, Any]) -> dict[str, Any]:
    from sqlalchemy import text

    db.execute(text("SELECT 1"))
    return {"status": "ok", "db": "ok", "user_role": user.role, "utc": utcnow().isoformat()}


TOOL_HANDLERS = {
    "get_missing_eods": _get_missing_eods,
    "get_daily_pulse_summary": _get_daily_pulse_summary,
    "get_exceptions": _get_exceptions,
    "trace_employee_monthly_evidence": _trace_employee_monthly_evidence,
    "draft_report": _draft_report,
    "run_daily_pulse": _run_daily_pulse,
    "get_config": _get_config,
    "health_check": _health_check,
}


def execute_mcp_tool(
    db: Session,
    *,
    token_row: McpToken,
    user: User,
    tool_name: str,
    arguments: dict[str, Any],
    request: Request | None = None,
) -> dict[str, Any]:
    tool = TOOL_DEFS.get(tool_name)
    if not tool:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown MCP tool: {tool_name}")
    if user.role not in tool.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tool not allowed for role.")

    if tool.write and arguments.get("confirm") is not True:
        log_audit(
            db,
            action="MCP_TOOL_DENIED_CONFIRM",
            entity_type="mcp_tool",
            entity_id=tool_name,
            user=user,
            details={"token_id": token_row.id, "arguments_keys": sorted((arguments or {}).keys())},
            request=request,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{tool_name} requires explicit confirm=true.")

    log_audit(
        db,
        action="MCP_TOOL_CALL",
        entity_type="mcp_tool",
        entity_id=tool_name,
        user=user,
        details={
            "token_id": token_row.id,
            "token_name": token_row.name,
            "write": tool.write,
            "arg_keys": sorted((arguments or {}).keys()),
            "confirm": bool((arguments or {}).get("confirm") is True),
        },
        request=request,
    )
    try:
        result = TOOL_HANDLERS[tool_name](db, user, arguments or {})
        log_audit(
            db,
            action="MCP_TOOL_RESULT",
            entity_type="mcp_tool",
            entity_id=tool_name,
            user=user,
            details={"token_id": token_row.id, "status": "ok"},
            request=request,
        )
        db.commit()
        return result
    except HTTPException as exc:
        log_audit(
            db,
            action="MCP_TOOL_ERROR",
            entity_type="mcp_tool",
            entity_id=tool_name,
            user=user,
            details={"token_id": token_row.id, "status_code": exc.status_code, "detail": str(exc.detail)[:300]},
            request=request,
        )
        db.commit()
        raise
    except Exception as exc:  # noqa: BLE001
        log_audit(
            db,
            action="MCP_TOOL_ERROR",
            entity_type="mcp_tool",
            entity_id=tool_name,
            user=user,
            details={"token_id": token_row.id, "error": f"{type(exc).__name__}: {exc}"[:300]},
            request=request,
        )
        db.commit()
        raise


def list_mcp_tools_for_user(user: User) -> list[dict[str, Any]]:
    return [t for t in _tool_list() if user.role in set(t["roles"])]
