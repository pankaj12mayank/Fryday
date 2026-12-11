"""Schemas for Scrum PDF/Excel, HRMS Excel, Bulk EOD submissions, previews, and unmatched resolution."""

from datetime import date, datetime, time
from typing import Literal
from pydantic import BaseModel, Field


class UploadBatchOut(BaseModel):
    id: int
    batch_type: str
    report_date: date
    original_filename: str | None = None
    status: str
    total_records: int
    matched_records: int
    unmatched_records: int
    summary_stats: dict = Field(default_factory=dict)
    error_details: list = Field(default_factory=list)
    uploaded_by: int | None = None
    created_at: datetime
    is_locked: bool = False
    lock_reason: str | None = None
    deletable: bool = True

    model_config = {"from_attributes": True}


class ScrumEntryOut(BaseModel):
    id: int
    batch_id: int
    employee_id: int | None = None
    employee_name: str | None = None
    employee_code: str | None = None
    entry_date: date
    period_type: str = "daily"
    raw_employee_name: str
    raw_employee_code: str | None = None
    project_name: str | None = None
    assigned_tasks: str | None = None
    yesterday_work: str | None = None
    today_plan: str | None = None
    completed_tasks: str | None = None
    pending_tasks: str | None = None
    delivery_date: date | None = None
    task_status: str | None = None
    blockers: str | None = None
    has_blocker: bool
    attendance_flag: str
    extraction_confidence: float = 1.0
    extraction_method: str = "text"
    needs_review: bool = False
    raw_text: str
    match_status: str
    match_confidence: float
    created_at: datetime


class HrmsAttendanceOut(BaseModel):
    id: int
    batch_id: int
    employee_id: int | None = None
    employee_name: str | None = None
    employee_code: str | None = None
    attendance_date: date
    raw_employee_code: str | None = None
    raw_employee_name: str
    raw_email: str | None = None
    status: str
    check_in: time | None = None
    check_out: time | None = None
    work_hours: float | None = None
    late_minutes: int
    is_late: bool
    leave_type: str | None = None
    leave_status: str | None = None
    leave_balance: float | None = None
    remarks: str | None = None
    match_status: str
    match_confidence: float
    created_at: datetime


class BulkEodSubmitRequest(BaseModel):
    eod_date: date
    raw_text: str = Field(min_length=5)


class SingleEodSubmitRequest(BaseModel):
    eod_date: date
    employee_id: int | None = None
    project_name: str | None = None
    completed_tasks: str = Field(min_length=2)
    pending_tasks: str | None = None
    planned_next: str | None = None
    next_day_commitments: str | None = None
    blockers: str | None = None
    hours_logged: float | None = Field(default=None, ge=0, le=24)


class EodReviewRequest(BaseModel):
    review_status: Literal["pending", "verified", "flagged"]
    reviewer_notes: str | None = None


class EodSubmissionOut(BaseModel):
    id: int
    batch_id: int | None = None
    employee_id: int | None = None
    employee_name: str | None = None
    employee_code: str | None = None
    eod_date: date
    raw_author: str
    project_name: str | None = None
    completed_tasks: str | None = None
    pending_tasks: str | None = None
    planned_next: str | None = None
    next_day_commitments: str | None = None
    blockers: str | None = None
    hours_logged: float | None = None
    missing_information: list[str] = Field(default_factory=list)
    raw_text: str
    review_status: str
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None
    reviewer_notes: str | None = None
    match_status: str
    match_confidence: float
    created_at: datetime


class ResolveUnmatchedRequest(BaseModel):
    record_type: Literal["scrum", "hrms", "eod"]
    record_id: int
    employee_id: int
    save_alias: bool = True


class ScrumCommitRow(BaseModel):
    include: bool = True
    employee_id: int | None = None
    raw_employee_name: str
    raw_employee_code: str | None = None
    project_name: str | None = None
    assigned_tasks: str | None = None
    completed_tasks: str | None = None
    pending_tasks: str | None = None
    delivery_date: date | None = None
    task_status: str | None = None
    blockers: str | None = None
    has_blocker: bool = False
    attendance_flag: str = "present"
    extraction_confidence: float = 1.0
    extraction_method: str = "table"
    needs_review: bool = False
    raw_text: str = ""
    match_status: str = "unmatched"
    match_confidence: float = 0.0
    save_alias: bool = False


class ScrumCommitRequest(BaseModel):
    report_date: date
    period_type: Literal["daily", "weekly"] = "daily"
    original_filename: str
    file_hash: str
    overwrite_existing: bool = False
    rows: list[ScrumCommitRow]


class HrmsCommitRow(BaseModel):
    include: bool = True
    employee_id: int | None = None
    attendance_date: date
    raw_employee_code: str | None = None
    raw_employee_name: str
    raw_email: str | None = None
    status: str = "present"
    check_in: str | None = None
    check_out: str | None = None
    work_hours: float | None = None
    late_minutes: int = 0
    is_late: bool = False
    leave_type: str | None = None
    leave_status: str | None = None
    leave_balance: float | None = None
    remarks: str | None = None
    match_status: str = "unmatched"
    match_confidence: float = 0.0
    save_alias: bool = False


class HrmsCommitRequest(BaseModel):
    report_date: date
    original_filename: str
    file_hash: str
    overwrite_existing: bool = False
    rows: list[HrmsCommitRow]


class EodCommitRow(BaseModel):
    include: bool = True
    employee_id: int | None = None
    raw_author: str
    project_name: str | None = None
    completed_tasks: str | None = None
    pending_tasks: str | None = None
    next_day_commitments: str | None = None
    blockers: str | None = None
    hours_logged: float | None = None
    missing_information: list[str] = Field(default_factory=list)
    raw_text: str = ""
    match_status: str = "unmatched"
    match_confidence: float = 0.0
    save_alias: bool = False


class EodCommitRequest(BaseModel):
    eod_date: date
    original_filename: str = "bulk_eod.txt"
    file_hash: str
    overwrite_existing: bool = False
    rows: list[EodCommitRow]
