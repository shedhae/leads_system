"""
Webhook Router — Postmark inbound reply handler
"""

import logging

from fastapi import APIRouter, Request, HTTPException

from services.sequence_sender_service import process_reply_and_respond

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/postmark/inbound",
    summary="Postmark inbound reply webhook",
    status_code=200,
)
async def postmark_inbound(request: Request):
    """
    Receives inbound reply notifications from Postmark.

    Configure in Postmark:  Inbound → Webhook URL → https://yourapi.com/webhook/postmark/inbound

    Pipeline triggered on each call:
      1. Match reply to our sent email via In-Reply-To header
      2. Save reply to email_replies table
      3. Interrupt the sequence + cancel remaining pending emails
      4. Call Agent 4 to generate a personalized response
      5. Save response as new email row
      6. Dispatch Celery task to send response immediately via Postmark
    """
    try:
        payload = await request.json()
    except Exception:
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
            # Duplicate or no match — return 200 so Postmark doesn't retry
            logger.info("Webhook skipped: %s", result.get("reason"))
            return {"status": "skipped", "reason": result.get("reason")}

        logger.warning("Webhook processing failed: %s", result.get("error"))
        # Still return 200 — avoid Postmark retry loops for non-transient issues
        return {"status": "error", "detail": result.get("error")}

    return {
        "status": "ok",
        "reply_id": result["reply_id"],
        "response_email_id": result["response_email_id"],
        "intent": result.get("intent"),
    }
