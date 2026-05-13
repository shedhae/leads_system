"""
Auth Service — JWT + bcrypt utilities

Security decisions:
- bcrypt directly (no passlib): auto-salted, cost-factor 12, compatible with all bcrypt versions.
- HS256 JWT: symmetric — one shared secret. Fine for single-server PFE.
  For multi-server, switch to RS256 (asymmetric key pair).
- Tokens carry {sub, email, role} — no sensitive data (hashed_password, etc.)
- Expiry is checked by PyJWT automatically on decode.

NEVER log token values or plain-text passwords — this file contains no logging
of those fields intentionally.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt

from config.config import settings


# ── Password Hashing ──────────────────────────────────────────────────────────

def hash_password(plain: str) -> str:
    """Return a bcrypt hash of the plain-text password (cost factor 12)."""
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """Constant-time comparison — safe against timing attacks."""
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


# ── JWT ───────────────────────────────────────────────────────────────────────

def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Create a signed JWT.

    `data` should contain at minimum {"sub": str(user_id)}.
    Do NOT include the hashed password or any secret in `data`.
    """
    payload = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    # jti = unique token id → enables per-token revocation (logout)
    # iat = issued-at, useful for auditing and "log out everywhere"
    payload["exp"] = expire
    payload["iat"] = now
    payload["jti"] = uuid.uuid4().hex
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    """
    Decode and validate a JWT.

    Returns the payload dict on success, None if the token is invalid or expired.
    Failures are intentionally swallowed here — callers raise HTTP 401 themselves.
    """
    try:
        return jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.PyJWTError:
        return None
