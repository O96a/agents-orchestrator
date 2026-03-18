"""
models/template.py — Template ORM model.

Stores the two supported agent templates (openclaw, claude-code) in the DB.
Seeded via migration; also loaded from YAML files by template_registry.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class Template(Base):
    __tablename__ = "templates"

    name: Mapped[str] = mapped_column(String(50), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    image: Mapped[str] = mapped_column(String(200), nullable=False)
    default_resources: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    default_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="isolated")
    created_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
