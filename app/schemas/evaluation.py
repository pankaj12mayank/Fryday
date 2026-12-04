"""HR, PMO, Daily Pulse, and Monthly Evaluation schemas."""

from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, Field


HrParamKey = Literal[
    "authority",
    "punctuality",
    "responsiveness",
    "leave_management",
    "people_conflict_management",
    "workplace_behaviour",
]


class HrParameterInput(BaseModel):
    parameter_key: HrParamKey
    score: float = Field(ge=1, le=5)
    evidence: str = Field(min_length=2)
    remarks: str | None = None
    review_date: date | None = None
    improvement_requirement: str | None = None


class HrParameterOut(BaseModel):
    id: int
    parameter_key: str
    parameter_label: str
    score: float
    evidence: str
    remarks: str | None = None
    improvement_requirement: str | None = None
    reviewer_id: int | None = None
    reviewer_name: str | None = None
    review_date: date
    created_at: datetime
    updated_at: datetime


class HrEvaluationCreate(BaseModel):
    employee_id: int
    period_type: Literal["daily", "monthly", "ad_hoc"] = "monthly"
    evaluation_date: date
    period_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    attendance_score: float | None = Field(default=None, ge=0, le=100)
    punctuality_score: float | None = Field(default=None, ge=0, le=100)
    leave_compliance_score: float | None = Field(default=None, ge=0, le=100)
    conduct_engagement_score: float | None = Field(default=None, ge=0, le=100)
    parameters: list[HrParameterInput] | None = None
    evidence_refs: list[dict] = Field(default_factory=list)
    hr_remarks: str | None = None
    submit_for_approval: bool = False


class HrEvaluationUpdate(BaseModel):
    attendance_score: float | None = Field(default=None, ge=0, le=100)
    punctuality_score: float | None = Field(default=None, ge=0, le=100)
    leave_compliance_score: float | None = Field(default=None, ge=0, le=100)
    conduct_engagement_score: float | None = Field(default=None, ge=0, le=100)
    parameters: list[HrParameterInput] | None = None
    evidence_refs: list[dict] | None = None
    hr_remarks: str | None = None


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected", "flagged"]
    remarks: str | None = None
    override_score: float | None = Field(default=None, ge=0, le=100)


class HrEvaluationOut(BaseModel):
    id: int
    employee_id: int
    employee_name: str | None = None
    employee_code: str | None = None
    department: str | None = None
    period_type: str
    evaluation_date: date
    period_month: str
    attendance_score: float
    punctuality_score: float
    leave_compliance_score: float
    conduct_engagement_score: float
    overall_hr_score: float
    overall_rating_5: float | None = None
    parameters: list[HrParameterOut] = Field(default_factory=list)
    evidence_refs: list
    score_breakdown: dict
    hr_remarks: str | None = None
    reviewer_id: int | None = None
    reviewer_name: str | None = None
    approval_status: str
    approved_by: int | None = None
    approver_name: str | None = None
    approved_at: datetime | None = None
    rejection_reason: str | None = None
    created_at: datetime
    updated_at: datetime


PmoParamKey = Literal[
    "daily_scrum_management",
    "scrum_eod_submission",
    "adhoc_management",
    "task_switching_management",
    "resource_allocation",
    "delivery_time_response",
    "quality_of_work",
    "overall_work_performance",
]


class PmoParameterInput(BaseModel):
    parameter_key: PmoParamKey
    score: float = Field(ge=1, le=5)
    monthly_evidence: str = Field(min_length=2)
    expected_result: str = Field(min_length=2)
    actual_result: str = Field(min_length=2)
    reviewer_remarks: str | None = None
    improvement_areas: str | None = None
    review_date: date | None = None


class PmoParameterOut(BaseModel):
    id: int
    parameter_key: str
    parameter_label: str
    score: float
    monthly_evidence: str
    expected_result: str
    actual_result: str
    reviewer_remarks: str | None = None
    improvement_areas: str | None = None
    reviewer_id: int | None = None
    reviewer_name: str | None = None
    review_date: date
    created_at: datetime
    updated_at: datetime


class PmoEvaluationCreate(BaseModel):
    employee_id: int
    period_type: Literal["daily", "monthly", "ad_hoc"] = "monthly"
    evaluation_date: date
    period_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    delivery_timeliness_score: float | None = Field(default=None, ge=0, le=100)
    quality_ownership_score: float | None = Field(default=None, ge=0, le=100)
    scrum_eod_discipline_score: float | None = Field(default=None, ge=0, le=100)
    blocker_management_score: float | None = Field(default=None, ge=0, le=100)
    parameters: list[PmoParameterInput] | None = None
    evidence_refs: list[dict] = Field(default_factory=list)
    pmo_remarks: str | None = None
    submit_for_approval: bool = False


class PmoEvaluationUpdate(BaseModel):
    delivery_timeliness_score: float | None = Field(default=None, ge=0, le=100)
    quality_ownership_score: float | None = Field(default=None, ge=0, le=100)
    scrum_eod_discipline_score: float | None = Field(default=None, ge=0, le=100)
    blocker_management_score: float | None = Field(default=None, ge=0, le=100)
    parameters: list[PmoParameterInput] | None = None
    evidence_refs: list[dict] | None = None
    pmo_remarks: str | None = None


class PmoEvaluationOut(BaseModel):
    id: int
    employee_id: int
    employee_name: str | None = None
    employee_code: str | None = None
    department: str | None = None
    period_type: str
    evaluation_date: date
    period_month: str
    delivery_timeliness_score: float
    quality_ownership_score: float
    scrum_eod_discipline_score: float
    blocker_management_score: float
    overall_pmo_score: float
    overall_rating_5: float | None = None
    parameters: list[PmoParameterOut] = Field(default_factory=list)
    evidence_refs: list
    score_breakdown: dict
    pmo_remarks: str | None = None
    reviewer_id: int | None = None
    reviewer_name: str | None = None
    approval_status: str
    approved_by: int | None = None
    approver_name: str | None = None
    approved_at: datetime | None = None
    rejection_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class DailyComputeRequest(BaseModel):
    record_date: date
    employee_ids: list[int] | None = None


class DailyReviewRequest(BaseModel):
    status: Literal["approved", "flagged", "pending"]
    comment: str | None = None


class MonthlyGenerateRequest(BaseModel):
    period_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    employee_ids: list[int] | None = None
