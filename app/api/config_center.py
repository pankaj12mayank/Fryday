"""Config Center API: per-tab settings, validation, secrets, test connections."""

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.system import SystemSetting
from app.models.user import User
from app.services.challenge_service import record_repeatable_event
from app.services.settings_service import (
    ensure_defaults,
    get_settings_map,
    mask_secret_values,
)
from app.services.config_center_service import (
    CONFIG_TABS,
    SECRET_KEYS,
    apply_settings,
    get_tab_settings,
    get_all_tabs_meta,
    test_connection,
    get_risky_keys_list,
    get_secret_keys_list,
)

router = APIRouter(tags=["Config Center"])


class ConfigSettingsRequest(BaseModel):
    settings: dict[str, str] = Field(min_length=1)


class ConfigSettingsResponse(BaseModel):
    settings: dict[str, str]


class TabMetaResponse(BaseModel):
    tabs: dict[str, Any]


class TestConnectionRequest(BaseModel):
    source: str = Field(min_length=1, max_length=32)


class TestConnectionResponse(BaseModel):
    source: str
    success: bool
    message: str


@router.get("/config-center/tabs", response_model=TabMetaResponse)
def list_config_tabs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return metadata for all Config Center tabs visible to the current user's role."""
    return {"tabs": get_all_tabs_meta(current_user)}


@router.get("/config-center/settings/{tab_id}")
def get_tab_config(
    tab_id: str,
    current_user: User = Depends(require_roles("super_admin", "project_manager", "hr")),
    db: Session = Depends(get_db),
):
    """Return settings for a specific Config Center tab (secrets masked)."""
    if tab_id not in CONFIG_TABS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown config tab: {tab_id}.")
    return get_tab_settings(db, tab_id, current_user)


@router.put("/config-center/settings")
def update_config_settings(
    payload: ConfigSettingsRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    """Validate and apply config settings changes; audit old and new values."""
    rows = {r.key: r for r in db.query(SystemSetting).all()}
    if not rows:
        ensure_defaults(db)
        rows = {r.key: r for r in db.query(SystemSetting).all()}

    result = apply_settings(db, payload.settings, current_user, request)
    if not result["success"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result["errors"])

    # Audit each key (service already logs); log touched entity summary
    touched = [c["key"] for c in result["changes"]]
    log_audit(
        db,
        action="APPLY_CONFIG_TAB",
        entity_type="config_center",
        user=current_user,
        details={"tab_settings": touched, "count": len(touched)},
        request=request,
    )
    db.commit()
    record_repeatable_event(db, current_user, "admin_action", "config_center")
    return {"success": True, "changes": result["changes"]}


@router.get("/config-center/settings/{tab_id}/export")
def export_tab_settings(
    tab_id: str,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    """Return decrypted settings for export (SA/PM only, still masked for secrets)."""
    if tab_id not in CONFIG_TABS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown config tab: {tab_id}.")
    tab_data = get_tab_settings(db, tab_id, current_user)
    tab_data["settings"] = mask_secret_values(tab_data.get("settings", {}))
    return tab_data


@router.post("/config-center/test-connection", response_model=TestConnectionResponse)
def test_connection_endpoint(
    payload: TestConnectionRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    """Test connectivity to an external data source (SMTP, Drive, Email Inbox, Smart Assist)."""
    result = test_connection(db, payload.source, current_user, request)
    log_audit(
        db,
        action=f"TEST_CONNECTION_{payload.source.upper()}",
        entity_type="data_source",
        user=current_user,
        details={"source": payload.source, "success": result["success"], "message": result["message"]},
        request=request,
    )
    db.commit()
    return TestConnectionResponse(
        source=payload.source,
        success=result["success"],
        message=result["message"],
    )


@router.get("/config-center/secrets/mask")
def list_masked_secrets(
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    """Return masked secret values (never the full plaintext)."""
    settings_map = get_settings_map(db)
    str_map = {k: (v if isinstance(v, str) else str(v)) for k, v in settings_map.items()}
    masked_raw = mask_secret_values(str_map)  # type: ignore[arg-type]
    masked: dict[str, Any] = masked_raw if isinstance(masked_raw, dict) else {}
    return {k: masked.get(k, "") for k in SECRET_KEYS if k in masked}


@router.get("/config-center/meta/risky")
def get_risky_meta(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return keys that trigger confirm popup + secret keys."""
    return {
        "risky_keys": get_risky_keys_list(),
        "secret_keys": get_secret_keys_list(),
    }
