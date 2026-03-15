#!/usr/bin/env python3
"""
scripts/seed.py — Creates admin user and loads default agent templates into the DB.
Task 1.15

Usage:
    cd apps/api && python ../../scripts/seed.py
"""

import asyncio
import os
import sys

# Add the API app to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps", "api"))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from core.config import settings
from core.security import hash_password
from models.user import User


async def seed() -> None:
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)

    async with SessionLocal() as session:
        # ── Admin user ────────────────────────────────────────────────────────
        result = await session.execute(
            select(User).where(User.email == settings.admin_email)
        )
        admin = result.scalar_one_or_none()

        if admin:
            print(f"[seed] Admin user already exists: {settings.admin_email}")
        else:
            admin = User(
                email=settings.admin_email,
                password_hash=hash_password(settings.admin_password),
                display_name="Admin",
                role="admin",
                status="active",
                permissions={},
                channel_ids={},
            )
            session.add(admin)
            await session.commit()
            print(f"[seed] Created admin user: {settings.admin_email}")

        # ── System settings defaults ──────────────────────────────────────────
        from models.plugin import SystemSetting

        defaults = {
            "guard_max_agents": settings.guard_max_agents,
            "guard_min_free_ram_mb": settings.guard_min_free_ram_mb,
            "guard_max_cpu_load_pct": settings.guard_max_cpu_load_pct,
            "guard_min_free_disk_gb": settings.guard_min_free_disk_gb,
            "guard_headroom_pct": settings.guard_headroom_pct,
        }

        for key, value in defaults.items():
            existing = await session.get(SystemSetting, key)
            if not existing:
                session.add(SystemSetting(key=key, value=value))
                print(f"[seed] Setting: {key} = {value}")

        await session.commit()
        print("[seed] Done.")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
