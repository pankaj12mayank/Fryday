"""Employee management schemas."""

from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, Field

EmployeeStatus = Literal["active", "inactive", "on_leave"]


class EmployeeBase(BaseModel):
    employee_code: str = Field(min_length=2, max_length=64)
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    department: str = Field(min_length=1, max_length=120)
    designation: str = Field(min_length=1, max_length=120)
    team_name: str | None = Field(default=None, max_length=120)
    employment_type: str = Field(default="full_time", max_length=64)
    joining_date: date | None = None
    status: EmployeeStatus = "active"
    aliases: list[str] = Field(default_factory=list)
    user_id: int | None = None
    reporting_manager_id: int | None = None
    hr_owner_id: int | None = None
    pmo_owner_id: int | None = None


class EmployeeCreate(EmployeeBase):
    pass


class EmployeeUpdate(BaseModel):
    employee_code: str | None = Field(default=None, min_length=2, max_length=64)
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    email: EmailStr | None = None
    department: str | None = Field(default=None, min_length=1, max_length=120)
    designation: str | None = Field(default=None, min_length=1, max_length=120)
    team_name: str | None = Field(default=None, max_length=120)
    employment_type: str | None = Field(default=None, max_length=64)
    joining_date: date | None = None
    status: EmployeeStatus | None = None
    aliases: list[str] | None = None
    user_id: int | None = None
    reporting_manager_id: int | None = None
    hr_owner_id: int | None = None
    pmo_owner_id: int | None = None


class EmployeeOut(EmployeeBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
