"""
Lead Engagement System — FastAPI entry point

Start with:
    uvicorn main:app --reload --port 8000

Interactive docs:
    http://localhost:8000/docs
"""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routers import campaigns, sequences, emails, webhooks, metrics, contacts

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)

app = FastAPI(
    title="Lead Engagement System",
    version="1.0.0",
    description="AI-powered B2B outreach: campaign management, lead discovery, and automated email sequences.",
)

# ── CORS (allow frontend dev server) ─────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],      # tighten to your frontend URL in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(
    campaigns.router,
    prefix="/api/v1/campaigns",
    tags=["Campaigns"],
)
app.include_router(
    sequences.router,
    prefix="/api/v1/sequences",
    tags=["Sequences"],
)
app.include_router(
    emails.router,
    prefix="/api/v1/emails",
    tags=["Emails"],
)
app.include_router(
    webhooks.router,
    prefix="/webhook",
    tags=["Webhooks"],
)
app.include_router(
    metrics.router,
    prefix="/api/v1/metrics",
    tags=["Metrics"],
)
app.include_router(
    contacts.router,
    prefix="/api/v1/contacts",
    tags=["Contacts"],
)


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health", tags=["Health"])
def health():
    return {"status": "ok"}
