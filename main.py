"""
Lead Engagement System — FastAPI entry point

Start with:
    uvicorn main:app --reload --port 8000

Auth model:
    - /api/v1/auth/*   — public (register + login + me + setup-status)  rate-limited
    - /webhook/*       — public (Basic-Auth from Postmark)
    - Everything else  — requires a valid Bearer JWT (get_current_user dependency)

Hardening applied here (see api/middleware.py and services/*):
    - CORS allowlist from env (no wildcard)
    - Security response headers (CSP, HSTS, X-Frame-Options, …)
    - Generic 500 in production (no stack traces leaked)
    - slowapi rate limiter (login 5/min, register 3/min)
    - Structured audit log → logs/audit.log
"""

import logging

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from api.dependencies import get_current_user
from api.middleware import SecurityHeadersMiddleware, install_exception_handlers
from api.routers import auth, campaigns, contacts, emails, metrics, notifications, sequences, webhooks
from config.config import settings
from services.audit_log import audit
from services.rate_limit import limiter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)

app = FastAPI(
    title="Lead Engagement System",
    version="1.0.0",
    description="AI-powered B2B outreach: campaign management, lead discovery, and automated email sequences.",
)

# ── Rate limiter ─────────────────────────────────────────────────────────────
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)


@app.exception_handler(RateLimitExceeded)
async def _rate_limited(request: Request, exc: RateLimitExceeded):
    audit(
        "rate_limit_hit",
        path=request.url.path,
        method=request.method,
        ip=request.client.host if request.client else "?",
        limit=str(exc.detail),
    )
    return JSONResponse(
        status_code=429,
        content={"detail": f"Too many requests — {exc.detail}. Please slow down."},
    )


# ── Generic 500 handler (no stack traces in prod) ────────────────────────────
install_exception_handlers(app)

# ── Security headers ─────────────────────────────────────────────────────────
app.add_middleware(SecurityHeadersMiddleware)

# ── CORS ─────────────────────────────────────────────────────────────────────
_origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Public routers ───────────────────────────────────────────────────────────

app.include_router(auth.router, prefix="/api/v1/auth", tags=["Auth"])
app.include_router(webhooks.router, prefix="/webhook", tags=["Webhooks"])

# ── Protected routers ────────────────────────────────────────────────────────

_auth = [Depends(get_current_user)]

app.include_router(campaigns.router, prefix="/api/v1/campaigns", tags=["Campaigns"], dependencies=_auth)
app.include_router(sequences.router, prefix="/api/v1/sequences", tags=["Sequences"], dependencies=_auth)
app.include_router(emails.router, prefix="/api/v1/emails", tags=["Emails"], dependencies=_auth)
app.include_router(metrics.router, prefix="/api/v1/metrics", tags=["Metrics"], dependencies=_auth)
app.include_router(contacts.router, prefix="/api/v1/contacts", tags=["Contacts"], dependencies=_auth)
app.include_router(notifications.router, prefix="/api/v1/notifications", tags=["Notifications"], dependencies=_auth)


@app.get("/health", tags=["Health"])
def health():
    return {"status": "ok"}
