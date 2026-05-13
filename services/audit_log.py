"""
Audit Logging — structured JSON logs for security-relevant events.

Each event is one JSON line written to logs/audit.log so they can be queried
by tooling (jq, ELK, etc.) and clearly separated from app/debug logs.

Events recorded:
  - login_success / login_failed
  - registration
  - logout
  - token_revoked
  - campaign_launched
  - rate_limit_hit
  - webhook_rejected

Usage:
    from services.audit_log import audit
    audit("login_success", user_id=42, email="x@y.com", ip="1.2.3.4")

PII handling:
- Email is logged (it is the primary identifier). For stricter compliance,
  wrap with `mask_email()` before passing.
- Plain-text passwords and JWTs are NEVER logged.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from typing import Any

# ── Logger setup ────────────────────────────────────────────────────────────
_LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
os.makedirs(_LOG_DIR, exist_ok=True)
_LOG_PATH = os.path.join(_LOG_DIR, "audit.log")

_audit_logger = logging.getLogger("audit")
_audit_logger.setLevel(logging.INFO)
_audit_logger.propagate = False  # don't double-log to the root handler

if not _audit_logger.handlers:
    # 10 MB per file, keep 5 backups → bounded disk usage
    handler = RotatingFileHandler(
        _LOG_PATH, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(message)s"))  # message IS the JSON line
    _audit_logger.addHandler(handler)


# ── PII helpers ─────────────────────────────────────────────────────────────

def mask_email(email: str | None) -> str | None:
    """`alice@example.com` → `a***@example.com`. None passes through."""
    if not email or "@" not in email:
        return email
    local, _, domain = email.partition("@")
    if not local:
        return email
    return f"{local[0]}***@{domain}"


# ── Public API ──────────────────────────────────────────────────────────────

def audit(event: str, **fields: Any) -> None:
    """
    Append one JSON line to the audit log.

    `event` is a stable string identifier (e.g. "login_success").
    Extra kwargs are merged into the JSON object.
    """
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        **fields,
    }
    try:
        _audit_logger.info(json.dumps(record, default=str, ensure_ascii=False))
    except Exception:
        # Never let logging crash the request
        pass
