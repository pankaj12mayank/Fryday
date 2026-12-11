"""Audit log and system settings schemas."""

from datetime import datetime
from pydantic import BaseModel, Field


class SettingItem(BaseModel):
    key: str
    value: str
    value_type: str
    category: str
    description: str | None = None
    updated_at: datetime | None = None
    is_secret: bool = False
    is_risky: bool = False

    model_config = {"from_attributes": True}


class ScheduledJobOut(BaseModel):
    id: int
    name: str
    job_type: str
    schedule_cron: str
    run_day_of_month: str | None = None
    enabled: bool = True
    last_run_at: datetime | None = None
    last_run_status: str | None = None
    last_error: str | None = None
    last_run_details: dict = {}
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class ScheduledJobCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    job_type: str = Field(min_length=1, max_length=80)
    schedule_cron: str = Field(min_length=1, max_length=64)
    run_day_of_month: str | None = Field(default=None, max_length=16)
    enabled: bool = Field(default=True)


class ScheduledJobUpdate(BaseModel):
    schedule_cron: str | None = Field(default=None, max_length=64)
    run_day_of_month: str | None = Field(default=None, max_length=16)
    enabled: bool | None = None


class SettingsUpdateRequest(BaseModel):
    settings: dict[str, str] = Field(min_length=1)


class LogClearRequest(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=500)
    scope: str = Field(default="audit", pattern="^(audit|session|all)$")


class AuditLogOut(BaseModel):
    id: int
    user_id: int | None = None
    user_email: str
    user_role: str
    action: str
    entity_type: str
    entity_id: str | None = None
    details: dict
    ip_address: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
