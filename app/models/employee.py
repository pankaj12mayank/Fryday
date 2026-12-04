"""Employee master directory model."""

from datetime import date, datetime, timezone
from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

JSON_TYPE = JSON().with_variant(JSONB(), "postgresql")
VALID_EMPLOYEE_STATUSES = ("active", "inactive", "on_leave")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Employee(Base):
    """Employee profile linked across HR, PMO, Scrum, HRMS, and EOD records."""

    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    designation: Mapped[str] = mapped_column(String(120), nullable=False)
    team_name: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    employment_type: Mapped[str] = mapped_column(String(64), nullable=False, default="full_time")
    joining_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active", index=True)

    aliases: Mapped[list] = mapped_column(JSON_TYPE, nullable=False, default=list)

    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), unique=True, nullable=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True)
    designation_id: Mapped[int | None] = mapped_column(ForeignKey("designations.id", ondelete="SET NULL"), nullable=True, index=True)
    reporting_manager_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)
    hr_owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    pmo_owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="employee_profile", foreign_keys=[user_id])
    reporting_manager = relationship("Employee", remote_side=[id], foreign_keys=[reporting_manager_id])
    hr_owner = relationship("User", foreign_keys=[hr_owner_id])
    pmo_owner = relationship("User", foreign_keys=[pmo_owner_id])
