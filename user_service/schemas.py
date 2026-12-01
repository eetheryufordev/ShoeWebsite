from datetime import datetime
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def validate_password_strength(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) < 8 or len(value) > 128:
        raise ValueError("Mật khẩu phải từ 8 đến 128 ký tự")
    if any(char.isspace() for char in value):
        raise ValueError("Mật khẩu không được chứa khoảng trắng")
    if not re.search(r"[A-Z]", value):
        raise ValueError("Mật khẩu phải có ít nhất 1 chữ cái in hoa")
    if not re.search(r"[a-z]", value):
        raise ValueError("Mật khẩu phải có ít nhất 1 chữ cái in thường")
    if not re.search(r"\d", value):
        raise ValueError("Mật khẩu phải có ít nhất 1 chữ số")
    return value


class UserCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)
    role: Literal["ADMIN", "CUSTOMER"] = "CUSTOMER"
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=500)

    @field_validator("password")
    @classmethod
    def check_password_strength(cls, value: str) -> str:
        validated = validate_password_strength(value)
        assert validated is not None
        return validated


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    username: str | None = Field(
        default=None,
        min_length=3,
        max_length=50,
        pattern=r"^[a-zA-Z0-9_.-]+$",
    )
    password: str | None = Field(default=None, min_length=8, max_length=128)
    role: Literal["ADMIN", "CUSTOMER"] | None = None
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=500)

    @field_validator("password")
    @classmethod
    def check_password_strength(cls, value: str | None) -> str | None:
        return validate_password_strength(value)


class UserRegister(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=500)

    @field_validator("password")
    @classmethod
    def check_password_strength(cls, value: str) -> str:
        validated = validate_password_strength(value)
        assert validated is not None
        return validated


class UserProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    username: str | None = Field(
        default=None,
        min_length=3,
        max_length=50,
        pattern=r"^[a-zA-Z0-9_.-]+$",
    )
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=500)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetVerify(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class PasswordResetConfirm(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def check_new_password_strength(cls, value: str) -> str:
        validated = validate_password_strength(value)
        assert validated is not None
        return validated


class EmailChangeRequest(BaseModel):
    email: EmailStr


class EmailChangeConfirm(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    public_code: str
    full_name: str
    username: str
    role: Literal["ADMIN", "CUSTOMER"]
    email: EmailStr
    phone: str | None
    address: str | None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
