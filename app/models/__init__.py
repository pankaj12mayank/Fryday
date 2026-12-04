"""Export all ORM models for SQLAlchemy and Alembic autodiscovery."""

from app.models.employee import Employee
from app.models.evaluation import (
    DailyPerformanceRecord,
    HrEvaluation,
    HrParameterEvaluation,
    MonthlyEvaluation,
    PmoEvaluation,
    PmoParameterEvaluation,
)
from app.models.operations import (
    Blocker,
    DeliveryRecord,
    EmployeeTaskHistory,
    HrPerformanceCriterion,
    LeaveRecord,
    Notification,
    PerformanceEvidence,
    PmoPerformanceCriterion,
)
from app.models.organization import (
    Department,
    Designation,
    EmployeeProjectAssignment,
    Project,
    ProjectManagerAssignment,
)
from app.models.system import AuditLog, JobRun, ScheduledJob, SystemSetting
from app.models.task import Task
from app.models.uploads import EodSubmission, HrmsAttendanceRecord, ScrumEntry, UploadBatch
from app.models.user import User, UserSession

__all__ = [
    "AuditLog",
    "Blocker",
    "DailyPerformanceRecord",
    "DeliveryRecord",
    "Department",
    "Designation",
    "Employee",
    "EmployeeProjectAssignment",
    "EmployeeTaskHistory",
    "EodSubmission",
    "HrEvaluation",
    "HrParameterEvaluation",
    "HrPerformanceCriterion",
    "HrmsAttendanceRecord",
    "JobRun",
    "LeaveRecord",
    "MonthlyEvaluation",
    "Notification",
    "PerformanceEvidence",
    "PmoEvaluation",
    "PmoParameterEvaluation",
    "PmoPerformanceCriterion",
    "Project",
    "ProjectManagerAssignment",
    "ScheduledJob",
    "ScrumEntry",
    "SystemSetting",
    "Task",
    "UploadBatch",
    "User",
    "UserSession",
]
