"""
core/security.py — Password hashing (bcrypt), JWT encode/decode, API key validation.
Task 1.8
"""

import secrets
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ── Password utilities ────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# ── JWT utilities ─────────────────────────────────────────────────────────────

def create_access_token(
    subject: str,
    extra_claims: dict | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token."""
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.jwt_expire_minutes)
    )
    payload: dict = {"sub": str(subject), "exp": expire, "iat": datetime.now(timezone.utc)}
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Decode and verify a JWT token. Raises JWTError on failure."""
    return jwt.decode(
        token,
        settings.secret_key,
        algorithms=[settings.jwt_algorithm],
    )


def extract_subject(token: str) -> str | None:
    """Return the 'sub' claim from a JWT, or None if invalid."""
    try:
        payload = decode_access_token(token)
        return payload.get("sub")
    except JWTError:
        return None


# ── API Key utilities ─────────────────────────────────────────────────────────

def generate_api_key() -> tuple[str, str]:
    """Generate a plain-text API key and its hash.

    Returns:
        (plain_key, hashed_key) — store the hash, return the plain key once.
    """
    plain = f"alb_{secrets.token_urlsafe(32)}"
    hashed = hash_password(plain)
    return plain, hashed


def verify_api_key(plain: str, hashed: str) -> bool:
    return verify_password(plain, hashed)
