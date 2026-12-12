"""Authentication, password policy, session, and user management schemas."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, Field, field_validator

RoleType = Literal["super_admin", "project_manager", "hr", "employee"]


def _check_password_policy(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if not any(ch.isupper() for ch in value):
        raise ValueError("Password must include at least one uppercase letter.")
    if not any(ch.islower() for ch in value):
        raise ValueError("Password must include at least one lowercase letter.")
    if not any(ch.isdigit() for ch in value):
        raise ValueError("Password must include at least one number.")
    return value


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=4, max_length=128)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        v = (value or "").strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("A valid email address is required.")
        return v


class UserBrief(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    role: RoleType
    is_active: bool
    must_change_password: bool = False
    employee_id: int | None = None
    last_login_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SetupAdminRequest(BaseModel):
    """First-run registration: the first account of an empty workspace."""

    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _check_password_policy(v)


class NewPasswordRequest(BaseModel):
    """Forced password change after signing in with a temporary password."""

    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return _check_password_policy(v)


class InviteUserRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: RoleType = "employee"
    employee_id: int | None = None


class InviteUserResponse(BaseModel):
    user: UserBrief
    join_url: str
    expires_at: datetime
    message: str


class JoinInfo(BaseModel):
    email: EmailStr
    full_name: str
    role: RoleType


class JoinCompleteRequest(BaseModel):
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, min_length=2, max_length=200)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _check_password_policy(v)


class TokenResponse(BaseModel):
    access_token: str = ""
    token_type: str = "bearer"
    session_id: str | None = None
    csrf_token: str | None = None
    user: UserBrief
    requires_2fa: bool = False
    challenge_token: str | None = None


class TwoFactorLoginRequest(BaseModel):
    challenge_token: str = Field(min_length=10, max_length=4096)
    code: str = Field(min_length=6, max_length=10)


class TwoFactorCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=10)


class TwoFactorDisableRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class TwoFactorSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str
    issuer: str = "Fryday"


class TwoFactorStatus(BaseModel):
    enabled: bool
    required: bool = False


class SessionOut(BaseModel):
    id: int
    jti: str
    user_id: int
    user_email: str | None = None
    user_role: str | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    is_revoked: bool
    is_current: bool = False
    expires_at: datetime
    last_seen_at: datetime
    created_at: datetime


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    role: RoleType = "hr"
    is_active: bool = True
    employee_id: int | None = None

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _check_password_policy(v)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    role: RoleType | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)
    employee_id: int | None = None

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _check_password_policy(v)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return _check_password_policy(v)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return (value or "").strip().lower()


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=4096)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return _check_password_policy(v)
