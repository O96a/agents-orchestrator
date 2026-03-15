"""
schemas/users.py — Pydantic request/response schemas for User management.
Phase 5, Task 5.13
"""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, field_validator


class UserCreate(BaseModel):
    """Payload for POST /users — admin creates a new user."""

    email: EmailStr
    password: str
    display_name: str
    role: str = "user"
    permissions: dict[str, Any] = {}

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if v not in ("admin", "operator", "user"):
            raise ValueError("role must be 'admin', 'operator', or 'user'")
        return v

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("password must be at least 8 characters")
        return v


class UserUpdate(BaseModel):
    """Payload for PATCH /users/{id} — update user fields."""

    display_name: str | None = None
    role: str | None = None
    status: str | None = None
    permissions: dict[str, Any] | None = None

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str | None) -> str | None:
        if v is not None and v not in ("admin", "operator", "user"):
            raise ValueError("role must be 'admin', 'operator', or 'user'")
        return v

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        if v is not None and v not in ("active", "suspended", "deactivated"):
            raise ValueError("status must be 'active', 'suspended', or 'deactivated'")
        return v


class UserResponse(BaseModel):
    """Full user representation returned to admins."""

    id: uuid.UUID
    email: str
    display_name: str
    role: str
    status: str
    permissions: dict[str, Any]
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class UserPasswordChange(BaseModel):
    """Payload for POST /users/{id}/change-password."""

    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("new_password must be at least 8 characters")
        return v
