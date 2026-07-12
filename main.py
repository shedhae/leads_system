"""
Lead Engagement System — FastAPI entry point

Start with:
    uvicorn main:app --reload --port 8000

Auth model:
    - /api/v1/auth/*   — public (register + login + me + setup-status)  rate-limited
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
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from api.dependencies import get_current_user
from api.middleware import SecurityHeadersMiddleware, install_exception_handlers
from api.routers import auth, campaigns, contacts, emails, metrics, notifications, replies, sequences
# webhooks router (Postmark) is not mounted — the project moved to IMAP polling
# in services/sequence_sender2.py and services/sequence_sender_service.py was
# deleted, leaving api/routers/webhooks.py with a stale import. The rate-limit
# decorator stays on the file so the route is safe if/when re-enabled.
from config.config import settings
from services.rate_limit import limiter, rate_limit_exceeded_handler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)

app = FastAPI(
    title="Lead Engagement System",
    version="1.0.0",
    description="AI-powered B2B outreach: campaign management, lead discovery, and automated email sequences.",
)

# ── Rate limiter (Redis-backed, audit-logged) ────────────────────────────────
# The global default limit (RATE_LIMIT_GLOBAL env) applies to ALL routes
# served through SlowAPIMiddleware. Stricter per-route limits are layered on
# top via @limiter.limit(...) decorators in each router. /health is exempted
# so liveness probes never trip the limiter.
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)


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

# ── Protected routers ────────────────────────────────────────────────────────

_auth = [Depends(get_current_user)]

app.include_router(campaigns.router, prefix="/api/v1/campaigns", tags=["Campaigns"], dependencies=_auth)
app.include_router(sequences.router, prefix="/api/v1/sequences", tags=["Sequences"], dependencies=_auth)
app.include_router(emails.router, prefix="/api/v1/emails", tags=["Emails"], dependencies=_auth)
app.include_router(metrics.router, prefix="/api/v1/metrics", tags=["Metrics"], dependencies=_auth)
app.include_router(contacts.router, prefix="/api/v1/contacts", tags=["Contacts"], dependencies=_auth)
app.include_router(notifications.router, prefix="/api/v1/notifications", tags=["Notifications"], dependencies=_auth)
app.include_router(replies.router, prefix="/api/v1/replies", tags=["Reply Approvals"], dependencies=_auth)


@app.get("/health", tags=["Health"])
@limiter.exempt
def health(request: Request):
    return {"status": "ok"}
