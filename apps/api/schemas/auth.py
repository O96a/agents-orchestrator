"""
schemas/auth.py — Pydantic request/response schemas for auth endpoints.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, field_validator


class LoginRequest(BaseModel):
    # Use str to accept local/non-public domains (e.g. .local, .internal)
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


class UserProfile(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    role: str
    status: str
    permissions: dict
    last_login_at: datetime | None

    model_config = {"from_attributes": True}


class APIKeyCreate(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("API key name cannot be empty")
        return v.strip()


class APIKeyResponse(BaseModel):
    id: uuid.UUID
    name: str
    key: str  # only returned once at creation
    created_at: datetime

    model_config = {"from_attributes": True}


class APIKeyListItem(BaseModel):
    id: uuid.UUID
    name: str
    is_active: bool
    created_at: datetime
    last_used_at: datetime | None

    model_config = {"from_attributes": True}
