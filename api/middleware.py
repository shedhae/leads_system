"""
Custom FastAPI middleware

1. SecurityHeadersMiddleware — adds standard browser-protection headers to
   every response (OWASP Secure Headers Project recommendations).

2. install_exception_handlers() — replaces FastAPI's default stack-trace
   output with a generic 500 response when APP_ENV != 'development'.
   Real exception detail is logged server-side via the audit log.
"""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from config.config import settings
from services.audit_log import audit

logger = logging.getLogger(__name__)


# ── Security headers ────────────────────────────────────────────────────────

# Loose CSP — the API never serves HTML, so we forbid everything by default.
# If you ever serve docs UI behind auth, relax this on /docs only.
_API_CSP = "default-src 'none'; frame-ancestors 'none'"

# HSTS only makes sense over HTTPS; harmless on http:// but tells proxies the policy.
_HSTS = "max-age=31536000; includeSubDomains"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Append OWASP-recommended headers to every response."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        h.setdefault("Content-Security-Policy", _API_CSP)
        # Send HSTS unconditionally so the policy is sticky once HTTPS is in front
        h.setdefault("Strict-Transport-Security", _HSTS)
        # Remove the FastAPI/uvicorn fingerprint
        try:
            del h["Server"]
        except KeyError:
            pass
        return response


# ── Production exception handler ────────────────────────────────────────────

def install_exception_handlers(app: FastAPI) -> None:
    """
    Install a catch-all that returns a generic 500 in non-dev environments.
    HTTPException (intentional 4xx/5xx) still passes through FastAPI's default
    handler so error details the developer chose to expose remain visible.
    """
    is_dev = settings.APP_ENV.lower() == "development"

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        # Tag each error with a UUID so the user can quote it and we can find it in logs
        error_id = uuid.uuid4().hex[:12]
        logger.exception("Unhandled error id=%s path=%s", error_id, request.url.path)
        audit(
            "internal_error",
            error_id=error_id,
            path=request.url.path,
            method=request.method,
            error_type=type(exc).__name__,
        )

        if is_dev:
            # Keep the helpful stack-trace behaviour locally
            return JSONResponse(
                status_code=500,
                content={
                    "detail": f"{type(exc).__name__}: {exc}",
                    "error_id": error_id,
                },
            )

        # Production: no traceback, no exception class name leaked
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Internal server error. Please contact support with this id.",
                "error_id": error_id,
            },
        )
