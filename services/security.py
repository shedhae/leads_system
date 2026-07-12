"""
Security utilities

Two unrelated concerns combined here for convenience:

1. Prompt-Injection Defense
   - sanitize_for_prompt() : strip control chars, jailbreak markers, role tags,
                              and cap length. Use on every piece of user-controlled
                              text before it lands in an LLM prompt.

2. JWT Revocation List (Redis-backed)
   - revoke_token(jti, exp)  : add the JTI to a blacklist until it would have expired
   - is_token_revoked(jti)   : O(1) check used by get_current_user
   The TTL matches the JWT's `exp` so the blacklist never grows unbounded.

The Redis client is optional — if REDIS_URL is unreachable, token revocation
silently degrades to a no-op (with a warning) so login/logout still work for
the PFE demo. In production you'd want a hard failure.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Optional

import redis

from config.config import settings

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════════════════
# 1. PROMPT INJECTION DEFENSE
# ════════════════════════════════════════════════════════════════════════════

# Defaults — generous enough for legitimate ICP fields, tight enough to block abuse
DEFAULT_MAX_LEN = 500
LONG_FIELD_MAX_LEN = 2000  # descriptions, etc.

# Common jailbreak / prompt-injection phrases. Pattern is intentionally broad —
# false-positives only cause a single warning, not blocking.
_INJECTION_PATTERNS = [
    re.compile(r"\bignore\s+(all\s+)?(previous|prior|above)\s+(instructions?|prompts?|rules?)\b", re.I),
    re.compile(r"\bdisregard\s+(all\s+)?(previous|prior|above)\b", re.I),
    re.compile(r"\b(you\s+are|act\s+as|pretend\s+to\s+be)\s+(now\s+)?(a\s+)?\w+", re.I),
    re.compile(r"\bsystem\s*:\s*", re.I),
    re.compile(r"\bnew\s+(instructions?|prompts?|rules?)\s*:", re.I),
    re.compile(r"<\|.*?\|>"),                # ChatML role tags
    re.compile(r"\[INST\]|\[/INST\]", re.I), # Llama instruct tags
    re.compile(r"</?(system|user|assistant)>", re.I),
]

# Zero-width and bidi control characters used in advanced injections
_CONTROL_CHARS = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f"      # ASCII control
    r"​-\u200F\u202A-\u202E⁠-⁯﻿]"  # zero-width / bidi
)


def sanitize_for_prompt(
    text: Optional[str],
    *,
    max_len: int = DEFAULT_MAX_LEN,
    field_name: str = "input",
) -> str:
    """
    Make a user-controlled string safe to inject into an LLM prompt.

    Steps:
      1. None / empty → empty string
      2. Strip control characters (NUL, zero-width, bidi overrides…)
      3. Collapse whitespace
      4. Truncate to max_len
      5. Log a warning if known injection patterns are detected
         (we don't strip the words — that would mangle legitimate text;
          the warning gives us forensic visibility)

    Usage:
        safe_desc = sanitize_for_prompt(campaign.description,
                                        max_len=LONG_FIELD_MAX_LEN,
                                        field_name="description")
    """
    if not text:
        return ""

    # 1. Strip control chars
    cleaned = _CONTROL_CHARS.sub("", text)

    # 2. Collapse whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # 3. Length cap (prevents prompt-stuffing as well as injection)
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len]

    # 4. Detect — but don't strip — injection markers.
    # We promote every hit to the audit log so it appears in logs/audit.log
    # alongside rate-limit hits and webhook rejects → SIEM-correlatable.
    for pat in _INJECTION_PATTERNS:
        match = pat.search(cleaned)
        if match:
            logger.warning(
                "Possible prompt-injection in field=%r pattern=%r",
                field_name, pat.pattern,
            )
            try:
                # Lazy import to avoid a circular dependency: audit_log → security
                from services.audit_log import audit
                audit(
                    "prompt_injection_attempt",
                    field=field_name,
                    pattern=pat.pattern,
                    snippet=match.group(0)[:120],
                    length=len(cleaned),
                )
            except Exception:
                # Never let auditing crash the request path
                pass
            break  # one event per field is enough

    return cleaned


def sanitize_list(items: Optional[list[str]], *, max_items: int = 50, max_len: int = 100,
                  field_name: str = "list") -> list[str]:
    """Apply sanitize_for_prompt to each item, drop empties, cap count."""
    if not items:
        return []
    out = []
    for raw in items[:max_items]:
        clean = sanitize_for_prompt(raw, max_len=max_len, field_name=field_name)
        if clean:
            out.append(clean)
    return out


# ════════════════════════════════════════════════════════════════════════════
# 2. JWT REVOCATION (Redis blacklist)
# ════════════════════════════════════════════════════════════════════════════

_REVOKED_KEY = "auth:revoked:{jti}"
_redis_client: Optional[redis.Redis] = None


def _get_redis() -> Optional[redis.Redis]:
    """Lazy-initialise the Redis client. Returns None if Redis is unreachable."""
    global _redis_client
    if _redis_client is not None:
        return _redis_client
    try:
        client = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=2)
        client.ping()
        _redis_client = client
        return client
    except Exception as e:
        logger.warning("Redis unreachable, JWT revocation disabled: %s", e)
        return None


def revoke_token(jti: str, exp_unix: int) -> bool:
    """
    Add a JTI to the blacklist. TTL = remaining lifetime of the token,
    so the entry vanishes by itself once the JWT is naturally expired.

    Returns True on success, False if Redis is unreachable (caller can still
    succeed the logout — the token simply remains valid until its `exp`).
    """
    client = _get_redis()
    if client is None:
        return False
    ttl = exp_unix - int(datetime.now(timezone.utc).timestamp())
    if ttl <= 0:
        return True  # already expired anyway
    try:
        client.setex(_REVOKED_KEY.format(jti=jti), ttl, "1")
        return True
    except Exception as e:
        logger.warning("Failed to revoke token jti=%s: %s", jti, e)
        return False


def is_token_revoked(jti: Optional[str]) -> bool:
    """O(1) lookup. Missing jti or Redis-unreachable → treated as not-revoked."""
    if not jti:
        return False
    client = _get_redis()
    if client is None:
        return False
    try:
        return client.exists(_REVOKED_KEY.format(jti=jti)) == 1
    except Exception as e:
        logger.warning("Revocation check failed for jti=%s: %s", jti, e)
        return False
