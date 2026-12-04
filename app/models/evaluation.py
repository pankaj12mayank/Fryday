"""HR evaluations, PMO evaluations, daily pulse monitoring, and monthly evaluations."""

from datetime import date, datetime, timezone
from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

JSON_TYPE = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class HrEvaluation(Base):
    """Dedicated HR evaluation separated strictly from PMO scoring."""

    __tablename__ = "hr_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    period_type: Mapped[str] = mapped_column(String(24), nullable=False, default="monthly")  # daily | monthly | ad_hoc
    evaluation_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    period_month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)  # YYYY-MM

    attendance_score: Mapped[float] = mapped_column(Float, nullable=False)
    punctuality_score: Mapped[float] = mapped_column(Float, nullable=False)
    leave_compliance_score: Mapped[float] = mapped_column(Float, nullable=False)
    conduct_engagement_score: Mapped[float] = mapped_column(Float, nullable=False)
    overall_hr_score: Mapped[float] = mapped_column(Float, nullable=False)

    evidence_refs: Mapped[list] = mapped_column(JSON_TYPE, nullable=False, default=list)
    score_breakdown: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    hr_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft", index=True)  # draft | submitted | approved | rejected
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    employee = relationship("Employee")
    reviewer = relationship("User", foreign_keys=[reviewer_id])
    approver = relationship("User", foreign_keys=[approved_by])
    parameters = relationship(
        "HrParameterEvaluation",
        back_populates="hr_evaluation",
        cascade="all, delete-orphan",
        order_by="HrParameterEvaluation.id",
    )


class HrParameterEvaluation(Base):
    """Per-parameter HR evaluation record (1-5 scale) with evidence, remarks, reviewer, date, and improvement plan."""

    __tablename__ = "hr_parameter_evaluations"
    __table_args__ = (
        UniqueConstraint("hr_evaluation_id", "parameter_key", name="uq_hr_eval_param_key"),
        Index("ix_hr_param_emp_month", "employee_id", "period_month"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    hr_evaluation_id: Mapped[int] = mapped_column(ForeignKey("hr_evaluations.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    period_month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)

    parameter_key: Mapped[str] = mapped_column(String(48), nullable=False)
    parameter_label: Mapped[str] = mapped_column(String(120), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)  # 1.0 to 5.0
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    improvement_requirement: Mapped[str | None] = mapped_column(Text, nullable=True)

    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_date: Mapped[date] = mapped_column(Date, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    hr_evaluation = relationship("HrEvaluation", back_populates="parameters")
    employee = relationship("Employee")
    reviewer = relationship("User", foreign_keys=[reviewer_id])


class PmoEvaluation(Base):
    """Dedicated PMO evaluation separated strictly from HR scoring."""

    __tablename__ = "pmo_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    period_type: Mapped[str] = mapped_column(String(24), nullable=False, default="monthly")  # daily | monthly | ad_hoc
    evaluation_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    period_month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)  # YYYY-MM

    delivery_timeliness_score: Mapped[float] = mapped_column(Float, nullable=False)
    quality_ownership_score: Mapped[float] = mapped_column(Float, nullable=False)
    scrum_eod_discipline_score: Mapped[float] = mapped_column(Float, nullable=False)
    blocker_management_score: Mapped[float] = mapped_column(Float, nullable=False)
    overall_pmo_score: Mapped[float] = mapped_column(Float, nullable=False)

    evidence_refs: Mapped[list] = mapped_column(JSON_TYPE, nullable=False, default=list)
    score_breakdown: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    pmo_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft", index=True)  # draft | submitted | approved | rejected
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    employee = relationship("Employee")
    reviewer = relationship("User", foreign_keys=[reviewer_id])
    approver = relationship("User", foreign_keys=[approved_by])
    parameters = relationship(
        "PmoParameterEvaluation",
        back_populates="pmo_evaluation",
        cascade="all, delete-orphan",
        order_by="PmoParameterEvaluation.id",
    )


class PmoParameterEvaluation(Base):
    """Per-parameter PMO evaluation record (1-5 scale) with evidence, expected/actual results, remarks & improvement areas."""

    __tablename__ = "pmo_parameter_evaluations"
    __table_args__ = (
        UniqueConstraint("pmo_evaluation_id", "parameter_key", name="uq_pmo_eval_param_key"),
        Index("ix_pmo_param_emp_month", "employee_id", "period_month"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    pmo_evaluation_id: Mapped[int] = mapped_column(ForeignKey("pmo_evaluations.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    period_month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)

    parameter_key: Mapped[str] = mapped_column(String(48), nullable=False)
    parameter_label: Mapped[str] = mapped_column(String(120), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)  # 1.0 to 5.0
    monthly_evidence: Mapped[str] = mapped_column(Text, nullable=False)
    expected_result: Mapped[str] = mapped_column(Text, nullable=False)
    actual_result: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    improvement_areas: Mapped[str | None] = mapped_column(Text, nullable=True)

    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_date: Mapped[date] = mapped_column(Date, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    pmo_evaluation = relationship("PmoEvaluation", back_populates="parameters")
    employee = relationship("Employee")
    reviewer = relationship("User", foreign_keys=[reviewer_id])


class DailyPerformanceRecord(Base):
    """Synthesized daily performance pulse per employee with evidence links & dual approvals."""

    __tablename__ = "daily_performance_records"
    __table_args__ = (UniqueConstraint("employee_id", "record_date", name="uq_daily_employee_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    record_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    hrms_record_id: Mapped[int | None] = mapped_column(ForeignKey("hrms_attendance_records.id", ondelete="SET NULL"), nullable=True)
    scrum_entry_id: Mapped[int | None] = mapped_column(ForeignKey("scrum_entries.id", ondelete="SET NULL"), nullable=True)
    eod_submission_id: Mapped[int | None] = mapped_column(ForeignKey("eod_submissions.id", ondelete="SET NULL"), nullable=True)

    attendance_status: Mapped[str] = mapped_column(String(32), nullable=False, default="missing")
    scrum_submitted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    eod_submitted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_blocker: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    hr_daily_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    pmo_daily_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    composite_daily_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    discrepancies: Mapped[list] = mapped_column(JSON_TYPE, nullable=False, default=list)
    score_breakdown: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    task_summary: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)

    hr_approval_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)  # pending | approved | flagged
    hr_reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    hr_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hr_comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    pmo_approval_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)  # pending | approved | flagged
    pmo_reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    pmo_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pmo_comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    employee = relationship("Employee")
    hrms_record = relationship("HrmsAttendanceRecord", foreign_keys=[hrms_record_id])
    scrum_entry = relationship("ScrumEntry", foreign_keys=[scrum_entry_id])
    eod_submission = relationship("EodSubmission", foreign_keys=[eod_submission_id])
    hr_reviewer = relationship("User", foreign_keys=[hr_reviewer_id])
    pmo_reviewer = relationship("User", foreign_keys=[pmo_reviewer_id])


class MonthlyEvaluation(Base):
    """Monthly performance rollup preserving strict HR and PMO separation and dual approval gates."""

    __tablename__ = "monthly_evaluations"
    __table_args__ = (UniqueConstraint("employee_id", "period_month", name="uq_monthly_employee_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    period_month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)  # YYYY-MM

    working_days_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    present_days_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    late_days_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    absent_days_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    leave_days_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scrum_compliance_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    eod_compliance_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    tasks_assigned_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tasks_completed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tasks_on_time_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    hr_computed_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    hr_final_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    hr_evaluation_id: Mapped[int | None] = mapped_column(ForeignKey("hr_evaluations.id", ondelete="SET NULL"), nullable=True)
    hr_approval_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")  # pending | approved | rejected
    hr_reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    hr_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hr_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    pmo_computed_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    pmo_final_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    pmo_evaluation_id: Mapped[int | None] = mapped_column(ForeignKey("pmo_evaluations.id", ondelete="SET NULL"), nullable=True)
    pmo_approval_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")  # pending | approved | rejected
    pmo_reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    pmo_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pmo_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    management_approval_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")  # pending | approved | rejected
    management_reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    management_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    management_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)

    overall_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    performance_band: Mapped[str] = mapped_column(String(32), nullable=False, default="needs_review")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft", index=True)  # draft | hr_approved | pmo_approved | finalized

    evidence_snapshot: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    employee = relationship("Employee")
    hr_evaluation = relationship("HrEvaluation", foreign_keys=[hr_evaluation_id])
    pmo_evaluation = relationship("PmoEvaluation", foreign_keys=[pmo_evaluation_id])
    hr_reviewer = relationship("User", foreign_keys=[hr_reviewer_id])
    pmo_reviewer = relationship("User", foreign_keys=[pmo_reviewer_id])
    management_reviewer = relationship("User", foreign_keys=[management_reviewer_id])
