"""
Rate limiter — one shared slowapi.Limiter instance for the whole app.

Key strategy:
  - For unauthenticated routes (login, register, webhook): client IP.
  - For authenticated routes: user_id from JWT (so distributed clients on the
    same NAT/IP aren't lumped together). Falls back to IP if not authenticated.

Storage:
  - slowapi defaults to in-memory storage. For multi-worker uvicorn or
    multiple replicas, switch storage_uri="redis://..." to share state.
"""

from __future__ import annotations

from typing import Optional

from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from config.config import settings


def _key_user_or_ip(request: Request) -> str:
    """
    Prefer user_id (stable across IP changes), fall back to client IP.
    The JWT payload is set on `request.state.user_id` by get_current_user
    when the route is authenticated.
    """
    user_id: Optional[str] = getattr(request.state, "user_id", None)
    if user_id:
        return f"user:{user_id}"
    return f"ip:{get_remote_address(request)}"


# Shared limiter (default key is IP-based; authenticated routes pass key_func explicitly)
limiter = Limiter(
    key_func=get_remote_address,
    # Uncomment to share state across workers/replicas:
    # storage_uri=settings.REDIS_URL,
    default_limits=[],  # opt-in per route, no global limit
    headers_enabled=False,  # requires `response: Response` param on each endpoint — disabled for simplicity
)


def authenticated_key(request: Request) -> str:
    """Use this as `key_func=authenticated_key` on JWT-protected limited routes."""
    return _key_user_or_ip(request)
