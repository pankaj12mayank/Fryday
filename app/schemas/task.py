"""Task and delivery tracking schemas."""

from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, Field

TaskStatus = Literal["backlog", "in_progress", "in_review", "blocked", "completed", "cancelled"]
TaskPriority = Literal["low", "medium", "high", "critical"]
VerificationStatus = Literal["pending", "approved", "needs_rework"]


class TaskCreate(BaseModel):
    task_code: str | None = Field(default=None, max_length=40)
    title: str = Field(min_length=2, max_length=255)
    description: str | None = None
    employee_id: int
    project_name: str = Field(min_length=1, max_length=120)
    sprint_name: str | None = Field(default=None, max_length=120)
    priority: TaskPriority = "medium"
    status: TaskStatus = "backlog"
    due_date: date | None = None
    estimated_hours: float | None = Field(default=None, ge=0, le=1000)
    actual_hours: float | None = Field(default=None, ge=0, le=1000)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = None
    employee_id: int | None = None
    project_name: str | None = Field(default=None, min_length=1, max_length=120)
    sprint_name: str | None = Field(default=None, max_length=120)
    priority: TaskPriority | None = None
    status: TaskStatus | None = None
    due_date: date | None = None
    estimated_hours: float | None = Field(default=None, ge=0, le=1000)
    actual_hours: float | None = Field(default=None, ge=0, le=1000)


class TaskVerifyRequest(BaseModel):
    verification_status: VerificationStatus
    verification_notes: str | None = None


class TaskOut(BaseModel):
    id: int
    task_code: str
    title: str
    description: str | None = None
    employee_id: int
    employee_name: str | None = None
    employee_code: str | None = None
    department: str | None = None
    project_name: str
    sprint_name: str | None = None
    priority: str
    status: str
    due_date: date | None = None
    completed_at: datetime | None = None
    estimated_hours: float | None = None
    actual_hours: float | None = None
    is_on_time: bool | None = None
    verification_status: str
    verification_notes: str | None = None
    assigned_by: int | None = None
    verified_by: int | None = None
    verified_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
