"""
Webhook Router — Postmark inbound reply handler.

Security:
  Postmark Inbound webhooks support HTTP Basic-Auth credentials configured
  in their dashboard. The credentials travel in the standard
  Authorization: Basic <base64(user:pass)> header.

  We verify them with a constant-time compare. Configure in `.env`:
      POSTMARK_WEBHOOK_USER=...
      POSTMARK_WEBHOOK_PASS=...
  Then in Postmark: Server → Inbound stream → Settings → Basic Auth.

  If either env var is unset (e.g. local dev), verification is SKIPPED with
  a warning so the dev loop still works. Production should always set them.
"""

from __future__ import annotations

import base64
import hmac
import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from config.config import settings
from services.audit_log import audit
from services.rate_limit import WEBHOOK_LIMIT, ip_key, limiter
from services.sequence_sender_service import process_reply_and_respond

logger = logging.getLogger(__name__)
router = APIRouter()


def _verify_postmark_auth(request: Request) -> bool:
    """
    Constant-time comparison of the Authorization: Basic header against the
    expected credentials. Returns True if verification passes OR if no
    credentials are configured (dev mode).
    """
    expected_user = getattr(settings, "POSTMARK_WEBHOOK_USER", "") or ""
    expected_pass = getattr(settings, "POSTMARK_WEBHOOK_PASS", "") or ""

    if not expected_user or not expected_pass:
        logger.warning("Postmark webhook auth disabled (POSTMARK_WEBHOOK_USER/PASS unset)")
        return True

    header = request.headers.get("authorization", "")
    if not header.lower().startswith("basic "):
        return False
    try:
        decoded = base64.b64decode(header.split(" ", 1)[1]).decode("utf-8")
        user, _, password = decoded.partition(":")
    except Exception:
        return False

    # hmac.compare_digest = constant-time, immune to timing attacks
    return (hmac.compare_digest(user, expected_user)
            and hmac.compare_digest(password, expected_pass))


@router.post(
    "/postmark/inbound",
    summary="Postmark inbound reply webhook (Basic-Auth protected)",
    status_code=200,
)
@limiter.limit(WEBHOOK_LIMIT, key_func=ip_key)  # ingress cap — keyed strictly by IP
async def postmark_inbound(request: Request):
    """
    Receives inbound reply notifications from Postmark.
    Verifies HTTP Basic-Auth before processing.
    """
    if not _verify_postmark_auth(request):
        audit("webhook_rejected", source="postmark",
              ip=request.client.host if request.client else "?",
              reason="bad_credentials")
        # 401 makes Postmark stop retrying; we don't want to leak more detail
        raise HTTPException(status_code=401, detail="Unauthorized")

    try:
        payload = await request.json()
    except Exception:
        audit("webhook_rejected", source="postmark",
              ip=request.client.host if request.client else "?",
              reason="invalid_json")
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    logger.info(
        "Postmark inbound webhook — from=%s subject=%s",
        payload.get("From", "?"),
        payload.get("Subject", "?"),
    )

    result = process_reply_and_respond(payload)

    if not result.get("ok"):
        skipped = result.get("skipped", False)
        if skipped:
            logger.info("Webhook skipped: %s", result.get("reason"))
            return JSONResponse(
                status_code=200,
                content=jsonable_encoder({"status": "skipped", "reason": result.get("reason")}),
            )
        logger.warning("Webhook processing failed: %s", result.get("error"))
        return JSONResponse(
            status_code=200,
            content=jsonable_encoder({"status": "error", "detail": result.get("error")}),
        )

    audit("webhook_processed", source="postmark",
          reply_id=result.get("reply_id"))

    return JSONResponse(
        status_code=200,
        content=jsonable_encoder(
            {
                "status": "ok",
                "reply_id": result["reply_id"],
                "response_email_id": result["response_email_id"],
                "intent": result.get("intent"),
            }
        ),
    )
