"""
core/dependencies.py — FastAPI dependency injection: get_db, get_current_user, require_admin.
Task 1.10
Perf: user lookups are cached in Redis for 5 min to avoid a DB round-trip on
every authenticated request.
"""

import hashlib
import json
import logging
import uuid
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.security import decode_access_token, verify_api_key
from models.user import APIKey, User

logger = logging.getLogger(__name__)

bearer_scheme = HTTPBearer(auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

_USER_CACHE_TTL = 300  # 5 minutes
_APIKEY_CACHE_TTL = 60  # 1 minute


def _user_cache_key(user_id: str) -> str:
    return f"user_auth:{user_id}"


def _apikey_cache_key(api_key: str) -> str:
    # Use SHA-256 hash so we never store the raw key in Redis
    h = hashlib.sha256(api_key.encode()).hexdigest()
    return f"apikey:{h}"


def _user_to_dict(user: User) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "status": user.status,
        "permissions": user.permissions,
        "channel_ids": user.channel_ids,
    }


def _user_from_dict(data: dict) -> User:
    """Reconstruct a detached (non-session-bound) User from cached dict."""
    return User(
        id=uuid.UUID(data["id"]),
        email=data["email"],
        display_name=data["display_name"],
        role=data["role"],
        status=data["status"],
        permissions=data.get("permissions", {}),
        channel_ids=data.get("channel_ids", {}),
        password_hash="",  # never cached / never needed post-auth
    )


async def _get_user_cached(user_id: str, db: AsyncSession) -> User | None:
    """Return User from Redis cache; fall back to DB and populate cache."""
    from core.redis_client import get_redis
    try:
        redis = await get_redis()
        raw = await redis.get(_user_cache_key(user_id))
        if raw:
            return _user_from_dict(json.loads(raw))
    except Exception as exc:
        logger.debug("Redis user-cache GET failed: %s", exc)

    # Cache miss — query DB
    result = await db.execute(select(User).where(User.id == UUID(user_id)))
    user = result.scalar_one_or_none()
    if user:
        try:
            redis = await get_redis()
            await redis.set(
                _user_cache_key(user_id),
                json.dumps(_user_to_dict(user)),
                ex=_USER_CACHE_TTL,
            )
        except Exception as exc:
            logger.debug("Redis user-cache SET failed: %s", exc)
    return user


async def invalidate_user_cache(user_id: str) -> None:
    """Call this whenever a user record is mutated (update/delete)."""
    from core.redis_client import get_redis
    try:
        redis = await get_redis()
        await redis.delete(_user_cache_key(user_id))
    except Exception as exc:
        logger.debug("Redis user-cache DEL failed: %s", exc)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Extract and validate the Bearer JWT, return the authenticated User.

    User data is cached in Redis for _USER_CACHE_TTL seconds to avoid a
    database round-trip on every request.
    """
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not credentials:
        raise credentials_error
    try:
        payload = decode_access_token(credentials.credentials)
        user_id: str | None = payload.get("sub")
        if user_id is None:
            raise credentials_error
    except JWTError:
        raise credentials_error

    user = await _get_user_cached(user_id, db)
    if user is None or user.status != "active":
        # Evict stale cache entry if user was suspended/deleted
        await invalidate_user_cache(user_id)
        raise credentials_error
    return user


async def get_current_user_or_api_key(
    bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    api_key: Annotated[str | None, Security(api_key_header)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Allow authentication via Bearer JWT or X-API-Key header.

    API key resolution caches the key→user_id mapping in Redis to avoid
    loading and bcrypt-comparing every active key on each request.
    """
    if api_key:
        from core.redis_client import get_redis

        cache_key = _apikey_cache_key(api_key)
        # Check Redis cache for key→user_id mapping
        try:
            redis = await get_redis()
            cached_uid = await redis.get(cache_key)
            if cached_uid:
                user = await _get_user_cached(cached_uid, db)
                if user and user.status == "active":
                    return user
        except Exception as exc:
            logger.debug("Redis apikey-cache GET failed: %s", exc)

        # Cache miss — compare against DB keys (select only active ones)
        result = await db.execute(
            select(APIKey).where(APIKey.is_active == True)  # noqa: E712
        )
        api_keys = result.scalars().all()
        for key_record in api_keys:
            if verify_api_key(api_key, key_record.key_hash):
                user_result = await db.execute(
                    select(User).where(User.id == key_record.user_id)
                )
                user = user_result.scalar_one_or_none()
                if user and user.status == "active":
                    # Cache result so next request skips bcrypt loop
                    try:
                        redis = await get_redis()
                        await redis.set(cache_key, str(key_record.user_id), ex=_APIKEY_CACHE_TTL)
                    except Exception as exc:
                        logger.debug("Redis apikey-cache SET failed: %s", exc)
                    return user
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )
    # Fall back to Bearer JWT
    return await get_current_user(bearer, db)


def require_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Raise 403 unless the current user has the 'admin' role."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return current_user


def require_operator(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Raise 403 unless the current user is an admin or operator."""
    if current_user.role not in ("admin", "operator"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operator or admin access required",
        )
    return current_user
