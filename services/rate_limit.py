"""
Rate limiter — Redis-backed, modular, production-grade.

Why this module exists
----------------------
Centralises ALL rate-limit configuration so routers never duplicate strings:
  - Single `limiter` instance with Redis storage (shared across uvicorn workers
    / Gunicorn replicas / Celery container replicas).
  - Named limit constants (LOGIN_LIMIT, LAUNCH_LIMIT, ...) sourced from env so
    ops can tighten thresholds without a code deploy.
  - `rate_limit_exceeded_handler` writes every 429 to the audit log AND adds
    the OWASP-recommended `Retry-After` header.

Key strategy
------------
  - Authenticated routes → user_id from the JWT (`request.state.user_id`)
    so that distributed clients on the same NAT/IP aren't lumped together,
    and so a single malicious account can't burn its NAT-mates.
  - Unauthenticated routes (login, register, webhook) → client IP.

Storage
-------
  - Production: redis://... (env `REDIS_URL`)
  - Falls back to in-memory IF Redis is unreachable at startup, with a loud
    warning, so dev/CI don't break. In-memory state is NOT shared between
    workers — never rely on it in production.

OWASP API Security mapping
--------------------------
  - API4:2023 Unrestricted Resource Consumption → per-route caps + global cap
  - API8:2023 Security Misconfiguration         → Retry-After on every 429
  - API10:2023 Unsafe Consumption of APIs       → webhook ingress is capped
  - All violations are emitted to `logs/audit.log` for SIEM correlation.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from config.config import settings
from services.audit_log import audit

logger = logging.getLogger(__name__)


# ── Limit profiles (env-overridable) ─────────────────────────────────────────
# Format follows slowapi/limits: "<count>/<period>" e.g. "5/minute", "100/hour".

GLOBAL_LIMIT     = os.getenv("RATE_LIMIT_GLOBAL",     "600/minute")
LOGIN_LIMIT      = os.getenv("RATE_LIMIT_LOGIN",      "5/minute")
REGISTER_LIMIT   = os.getenv("RATE_LIMIT_REGISTER",   "3/minute")
LAUNCH_LIMIT     = os.getenv("RATE_LIMIT_LAUNCH",     "5/minute")
SEQ_START_LIMIT  = os.getenv("RATE_LIMIT_SEQ_START",  "10/minute")
WEBHOOK_LIMIT    = os.getenv("RATE_LIMIT_WEBHOOK",    "60/minute")


# ── Key functions ────────────────────────────────────────────────────────────

def _key_user_or_ip(request: Request) -> str:
    """Prefer the JWT user_id (stable across IP changes), fall back to IP."""
    user_id: Optional[str] = getattr(request.state, "user_id", None)
    if user_id:
        return f"user:{user_id}"
    return f"ip:{get_remote_address(request)}"


def authenticated_key(request: Request) -> str:
    """Public alias — use as `key_func=authenticated_key` on JWT-protected routes."""
    return _key_user_or_ip(request)


def ip_key(request: Request) -> str:
    """Force IP keying — required on public/webhook routes where no JWT exists."""
    return f"ip:{get_remote_address(request)}"


# ── Storage backend ──────────────────────────────────────────────────────────

def _build_storage_uri() -> Optional[str]:
    """
    Probe Redis at import time. Returns the URI if reachable, otherwise None
    (slowapi will default to in-memory).
    """
    redis_url = getattr(settings, "REDIS_URL", None) or os.getenv("REDIS_URL")
    if not redis_url:
        logger.warning(
            "REDIS_URL not configured — rate limiter using in-memory storage. "
            "Multi-worker deployments WILL NOT share rate-limit state."
        )
        return None

    try:
        import redis  # type: ignore

        client = redis.from_url(redis_url, socket_connect_timeout=2)
        client.ping()
        # Mask credentials in log
        safe = redis_url.split("@")[-1] if "@" in redis_url else redis_url
        logger.info("Rate limiter: Redis backend OK (%s)", safe)
        return redis_url
    except Exception as exc:  # pragma: no cover — depends on infra
        logger.warning(
            "Rate limiter: Redis unreachable (%s) — falling back to in-memory storage. "
            "Fix REDIS_URL before going to production.",
            exc,
        )
        return None


_storage_uri = _build_storage_uri()


# ── Limiter instance ─────────────────────────────────────────────────────────

limiter = Limiter(
    key_func=_key_user_or_ip,
    storage_uri=_storage_uri,                # None → in-memory fallback
    default_limits=[GLOBAL_LIMIT],           # applies to every non-exempt route
    headers_enabled=True,                    # X-RateLimit-* + Retry-After
    strategy="fixed-window",
)


# ── 429 handler (audit + Retry-After) ────────────────────────────────────────

def _retry_after_seconds(exc: RateLimitExceeded) -> int:
    """Best-effort extraction of the window length from the limit string."""
    try:
        period = str(exc.detail).split("/")[-1].strip().lower()
        return {
            "second": 1, "seconds": 1,
            "minute": 60, "minutes": 60,
            "hour": 3600, "hours": 3600,
            "day": 86400, "days": 86400,
        }.get(period, 60)
    except Exception:
        return 60


async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """
    Custom 429 handler:
      - Writes the violation to the audit log (SIEM-grade structured event)
      - Returns RFC-7231 compliant 429 with Retry-After
      - Echoes the request Origin in Access-Control-Allow-Origin so the
        browser's CORS layer accepts the response. Without this, the
        outer CORSMiddleware does NOT run on responses returned directly
        from exception handlers, and the dashboard reports a CORS error
        instead of "rate limited".
    """
    retry_after = _retry_after_seconds(exc)
    ip = request.client.host if request.client else "?"
    user_id = getattr(request.state, "user_id", None)

    audit(
        "rate_limit_hit",
        path=request.url.path,
        method=request.method,
        ip=ip,
        user_id=user_id,
        limit=str(exc.detail),
        user_agent=request.headers.get("user-agent", "?"),
    )

    headers = {"Retry-After": str(retry_after)}

    # Re-attach CORS headers — see docstring above for why.
    origin = request.headers.get("origin")
    if origin:
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
        headers["Vary"] = "Origin"

    return JSONResponse(
        status_code=429,
        headers=headers,
        content={
            "detail": "Too many requests. Please slow down.",
            "limit": str(exc.detail),
            "retry_after_seconds": retry_after,
        },
    )
