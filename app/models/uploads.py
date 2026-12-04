"""Models for Scrum PDF uploads, HRMS Excel attendance records, and EOD submissions."""

from datetime import date, datetime, time, timezone
from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, Time
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

JSON_TYPE = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UploadBatch(Base):
    """Tracks every Scrum PDF, HRMS Excel, or Bulk EOD ingestion batch."""

    __tablename__ = "upload_batches"
    __table_args__ = (Index("ix_upload_batch_dedup", "batch_type", "report_date", "file_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    batch_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # scrum_pdf | hrms_excel | bulk_eod
    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stored_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="processed")  # processed | partial | failed
    total_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    matched_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unmatched_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_stats: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    error_details: Mapped[list] = mapped_column(JSON_TYPE, nullable=False, default=list)

    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    uploader = relationship("User", foreign_keys=[uploaded_by])


class ScrumEntry(Base):
    """Individual employee daily Scrum record parsed from a Scrum PDF."""

    __tablename__ = "scrum_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("upload_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    raw_employee_name: Mapped[str] = mapped_column(String(200), nullable=False)
    raw_employee_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    period_type: Mapped[str] = mapped_column(String(16), nullable=False, default="daily")  # daily | weekly
    project_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    assigned_tasks: Mapped[str | None] = mapped_column(Text, nullable=True)
    yesterday_work: Mapped[str | None] = mapped_column(Text, nullable=True)
    today_plan: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_tasks: Mapped[str | None] = mapped_column(Text, nullable=True)
    pending_tasks: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    task_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    blockers: Mapped[str | None] = mapped_column(Text, nullable=True)
    has_blocker: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attendance_flag: Mapped[str] = mapped_column(String(32), nullable=False, default="present")
    extraction_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    extraction_method: Mapped[str] = mapped_column(String(24), nullable=False, default="text")  # table | text | ocr | excel
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)

    match_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unmatched", index=True)  # matched | manual_matched | unmatched
    match_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    batch = relationship("UploadBatch")
    employee = relationship("Employee")


class HrmsAttendanceRecord(Base):
    """Attendance record parsed from an HRMS Excel export."""

    __tablename__ = "hrms_attendance_records"
    __table_args__ = (Index("ix_hrms_emp_date", "employee_id", "attendance_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("upload_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    raw_employee_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    raw_employee_name: Mapped[str] = mapped_column(String(200), nullable=False)
    raw_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="present", index=True)  # present | absent | half_day | on_leave | wfh | holiday | weekend
    check_in: Mapped[time | None] = mapped_column(Time, nullable=True)
    check_out: Mapped[time | None] = mapped_column(Time, nullable=True)
    work_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    late_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_late: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    leave_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    leave_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    leave_balance: Mapped[float | None] = mapped_column(Float, nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    match_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unmatched", index=True)
    match_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    batch = relationship("UploadBatch")
    employee = relationship("Employee")


class EodSubmission(Base):
    """End-of-Day submission parsed from bulk EOD text or submitted directly."""

    __tablename__ = "eod_submissions"
    __table_args__ = (Index("ix_eod_emp_date", "employee_id", "eod_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("upload_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    eod_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    raw_author: Mapped[str] = mapped_column(String(200), nullable=False)
    project_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    completed_tasks: Mapped[str | None] = mapped_column(Text, nullable=True)
    pending_tasks: Mapped[str | None] = mapped_column(Text, nullable=True)
    planned_next: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_day_commitments: Mapped[str | None] = mapped_column(Text, nullable=True)
    blockers: Mapped[str | None] = mapped_column(Text, nullable=True)
    hours_logged: Mapped[float | None] = mapped_column(Float, nullable=True)
    missing_information: Mapped[list] = mapped_column(JSON_TYPE, nullable=False, default=list)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)

    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)  # pending | verified | flagged
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    match_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unmatched", index=True)
    match_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    batch = relationship("UploadBatch")
    employee = relationship("Employee")
    reviewer = relationship("User", foreign_keys=[reviewed_by])
