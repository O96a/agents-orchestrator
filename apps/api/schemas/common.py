"""
schemas/common.py — Shared Pydantic schemas used across multiple routers.
"""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    version: str = "1.0.0"
    services: dict[str, str]


class MessageResponse(BaseModel):
    message: str


class ErrorResponse(BaseModel):
    detail: str
