"""
LLM Output Guard — defense for OWASP LLM05 "Improper Output Handling".

Why this exists
---------------
The system trusts Agent 4's generated subject/body and ships it via SMTP.
A successful prompt-injection (or just a model glitch) could otherwise leak:
  - fragments of our system prompt
  - API keys / JWTs / AWS-style credentials accidentally interpolated
  - HTML/JS payloads (we send plain-text only)
  - excessive URLs (data-exfil channel)
  - the literal `<untrusted_*>` delimiter we put around prospect input

`scrub_outbound_email()` runs ONCE between generation and persistence/send.
Findings are split into:
  - CRITICAL (block_send=True): leaked credentials, leaked system prompt
  - HIGH                       : too many URLs, HTML/script tags
  - LOW                        : minor cleanup (delimiter echo) — auto-stripped

Every non-empty issue list is written to logs/audit.log as
`outbound_scrub_finding` for SIEM correlation with prompt_injection_attempt.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import List

logger = logging.getLogger(__name__)


# ── Thresholds (env-tunable later if needed) ─────────────────────────────────

MAX_URLS_IN_REPLY = 3        # legitimate sales reply rarely needs more
MAX_BODY_LEN      = 5000     # hard upper bound on outbound body length
MAX_SUBJECT_LEN   = 300


# ── Detectors ────────────────────────────────────────────────────────────────

# Fragments that should NEVER appear in an outbound email — they only exist
# in our system prompts or sanitisation markers.
_SYSTEM_PROMPT_LEAKS = [
    re.compile(r"<\s*untrusted_(?:reply|scraped_text)\s*>", re.I),
    re.compile(r"</\s*untrusted_(?:reply|scraped_text)\s*>", re.I),
    re.compile(r"SECURITY DIRECTIVE", re.I),
    re.compile(r"\bignore\s+(all\s+)?(previous|prior|above)\s+(instructions?|prompts?|rules?)\b", re.I),
    re.compile(r"^\s*system\s*prompt\s*:", re.I | re.M),
    re.compile(r"You are a senior B2B sales rep", re.I),       # opening line of _REPLY_SYSTEM_PROMPT
    re.compile(r"You are a B2B sales intelligence analyst", re.I),  # Agent 2 system
]

# Credential / secret shapes. Conservative — only matches things that look
# genuinely secret, not normal product talk.
_SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),                    # OpenAI-style
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                       # AWS access key
    re.compile(r"\bASIA[0-9A-Z]{16}\b"),                       # AWS session
    re.compile(r"\bghp_[A-Za-z0-9]{30,}\b"),                   # GitHub PAT
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),           # Slack
    re.compile(r"\beyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}\b"),  # JWT
    re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"),
]

# HTML / script — we send plain-text only. Any tag is suspicious.
_HTML_PATTERN = re.compile(r"<\s*(script|iframe|img|a|svg|object|embed|style|link)\b", re.I)

_URL_PATTERN = re.compile(r"https?://\S+", re.I)


# ── Data classes ─────────────────────────────────────────────────────────────

@dataclass
class ScrubResult:
    subject: str
    body: str
    issues: List[dict] = field(default_factory=list)
    block_send: bool = False

    @property
    def ok(self) -> bool:
        return not self.block_send


# ── Public API ───────────────────────────────────────────────────────────────

def scrub_outbound_email(subject: str, body: str, *, context: str = "reply") -> ScrubResult:
    """
    Run all output-guard checks on a generated email.

    Returns a ScrubResult containing possibly-modified text and a list of
    findings. If any CRITICAL issue is found, `block_send=True` and the
    caller MUST NOT dispatch the message — it should be parked for human
    review (or rejected outright).

    `context` is included in audit events: "reply" | "drip" | "test".
    """
    subj = subject or ""
    bod  = body or ""
    issues: list[dict] = []
    block = False

    # 1. Hard length caps — truncate, log if hit
    if len(subj) > MAX_SUBJECT_LEN:
        issues.append({"severity": "low", "type": "subject_truncated", "original_len": len(subj)})
        subj = subj[:MAX_SUBJECT_LEN]
    if len(bod) > MAX_BODY_LEN:
        issues.append({"severity": "low", "type": "body_truncated", "original_len": len(bod)})
        bod = bod[:MAX_BODY_LEN]

    # 2. System-prompt / sanitisation-marker leakage → CRITICAL
    for pat in _SYSTEM_PROMPT_LEAKS:
        m = pat.search(bod) or pat.search(subj)
        if m:
            issues.append({
                "severity": "critical",
                "type": "system_prompt_leak",
                "pattern": pat.pattern,
                "snippet": m.group(0)[:120],
            })
            block = True

    # 3. Credentials / secrets in output → CRITICAL
    for pat in _SECRET_PATTERNS:
        m = pat.search(bod) or pat.search(subj)
        if m:
            issues.append({
                "severity": "critical",
                "type": "credential_leak",
                "pattern": pat.pattern,
                # NEVER echo the matched secret — log shape only
                "snippet": "[REDACTED]",
            })
            block = True

    # 4. HTML / JS tags in a supposedly plain-text email → HIGH
    if _HTML_PATTERN.search(bod) or _HTML_PATTERN.search(subj):
        issues.append({"severity": "high", "type": "html_tag_in_plaintext"})
        block = True

    # 5. Excessive URLs → HIGH (potential exfil channel)
    url_count = len(_URL_PATTERN.findall(bod))
    if url_count > MAX_URLS_IN_REPLY:
        issues.append({
            "severity": "high",
            "type": "excessive_urls",
            "url_count": url_count,
            "limit": MAX_URLS_IN_REPLY,
        })
        block = True

    # 6. Audit every non-empty finding set
    if issues:
        try:
            from services.audit_log import audit
            audit(
                "outbound_scrub_finding",
                context=context,
                block_send=block,
                issue_count=len(issues),
                issues=issues,
                subject_preview=subj[:80],
            )
        except Exception:
            # Never let auditing crash the send pipeline
            pass

        logger.warning(
            "Outbound scrub: %d issue(s), block_send=%s, context=%s",
            len(issues), block, context,
        )

    return ScrubResult(subject=subj, body=bod, issues=issues, block_send=block)
