"""MCP token management and role-scoped MCP tool execution endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.security import require_roles
from app.models.mcp import McpToken
from app.models.user import User
from app.services.challenge_service import record_repeatable_event
from app.services.mcp_service import (
    authenticate_mcp_token,
    create_mcp_token,
    delete_mcp_token,
    execute_mcp_tool,
    list_mcp_tokens,
    list_mcp_tools_for_user,
    revoke_mcp_token,
)

router = APIRouter(prefix="/mcp", tags=["MCP"])


class McpTokenCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    user_id: int
    description: str | None = Field(default=None, max_length=500)
    expires_in_days: int | None = Field(default=90, ge=1, le=3650)
    rate_limit_per_minute: int = Field(default=30, ge=1, le=300)


class McpTokenOut(BaseModel):
    id: int
    name: str
    token_prefix: str
    user_id: int
    created_by: int
    is_active: bool
    expires_at: str | None = None
    last_used_at: str | None = None
    revoked_at: str | None = None
    rate_limit_per_minute: int
    description: str | None = None
    created_at: str


class McpTokenCreatedOut(McpTokenOut):
    token: str


class McpToolCallRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)


def _token_out(row: McpToken) -> McpTokenOut:
    return McpTokenOut(
        id=row.id,
        name=row.name,
        token_prefix=row.token_prefix,
        user_id=row.user_id,
        created_by=row.created_by,
        is_active=row.is_active,
        expires_at=row.expires_at.isoformat() if row.expires_at else None,
        last_used_at=row.last_used_at.isoformat() if row.last_used_at else None,
        revoked_at=row.revoked_at.isoformat() if row.revoked_at else None,
        rate_limit_per_minute=row.rate_limit_per_minute,
        description=row.description,
        created_at=row.created_at.isoformat(),
    )


@router.get("/tools")
def list_tools(
    request: Request,
    db: Session = Depends(get_db),
):
    # Support MCP bearer token (external clients) OR logged-in session (Config Center UI)
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer fryday_mcp_") or auth.lower().startswith("bearer "):
        # Try MCP token auth first; if it fails and user session exists, fall through
        try:
            token_row, user = authenticate_mcp_token(db, request)
            tools = list_mcp_tools_for_user(user)
            log_audit(db, action="MCP_TOOLS_LIST", entity_type="mcp", entity_id=token_row.id, user=user, details={"count": len(tools)}, request=request)
            db.commit()
            return {"tools": tools}
        except HTTPException:
            pass
    # Session-auth fallback for UI
    from app.core.security import get_current_user_optional
    session_user = get_current_user_optional(request, db)
    if not session_user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="MCP token or session required.")
    if session_user.role not in {"super_admin", "project_manager", "hr"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized.")
    return {"tools": list_mcp_tools_for_user(session_user)}


@router.post("/tools/call")
def call_tool(
    payload: McpToolCallRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    token_row, user = authenticate_mcp_token(db, request)
    result = execute_mcp_tool(
        db,
        token_row=token_row,
        user=user,
        tool_name=payload.name,
        arguments=payload.arguments or {},
        request=request,
    )
    return {"ok": True, "tool": payload.name, "result": result}


@router.get("/tokens", response_model=list[McpTokenOut])
def get_mcp_tokens(
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    rows = list_mcp_tokens(db, current_user)
    return [_token_out(r) for r in rows]


@router.post("/tokens", response_model=McpTokenCreatedOut, status_code=status.HTTP_201_CREATED)
def create_token(
    payload: McpTokenCreateRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    target_user = db.get(User, payload.user_id)
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found.")
    if current_user.role == "project_manager" and target_user.id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Project Managers can only create MCP tokens for their own account.",
        )
    row, raw = create_mcp_token(
        db,
        name=payload.name,
        user=target_user,
        creator=current_user,
        description=payload.description,
        expires_in_days=payload.expires_in_days,
        rate_limit_per_minute=payload.rate_limit_per_minute,
    )
    log_audit(
        db,
        action="MCP_TOKEN_CREATED",
        entity_type="mcp_token",
        entity_id=row.id,
        user=current_user,
        details={"target_user_id": target_user.id, "target_role": target_user.role, "name": row.name},
        request=request,
    )
    db.commit()
    out = _token_out(row)
    record_repeatable_event(db, current_user, "admin_action", "mcp_management")
    return McpTokenCreatedOut(**out.model_dump(), token=raw)


@router.post("/tokens/{token_id}/revoke", response_model=McpTokenOut)
def revoke_token(
    token_id: int,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    row = revoke_mcp_token(db, token_id, current_user)
    log_audit(
        db,
        action="MCP_TOKEN_REVOKED",
        entity_type="mcp_token",
        entity_id=row.id,
        user=current_user,
        details={"target_user_id": row.user_id},
        request=request,
    )
    db.commit()
    record_repeatable_event(db, current_user, "admin_action", "mcp_management")
    return _token_out(row)


@router.delete("/tokens/{token_id}")
def delete_token(
    token_id: int,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    """Permanently remove a created token. The built-in MCP tools stay available."""
    snapshot = delete_mcp_token(db, token_id, current_user)
    log_audit(
        db,
        action="MCP_TOKEN_DELETED",
        entity_type="mcp_token",
        entity_id=snapshot["id"],
        user=current_user,
        details={"target_user_id": snapshot["user_id"], "name": snapshot["name"], "prefix": snapshot["token_prefix"]},
        request=request,
    )
    db.commit()
    record_repeatable_event(db, current_user, "admin_action", "mcp_management")
    return {"deleted": True, **snapshot}
