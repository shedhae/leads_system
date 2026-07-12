"""
services/contact_service.py — v2

Contact discovery and enrichment service for Agent 3 (Refactored).

TOOLS:
  1. discover_contacts_tavily    — Tavily search fallback: find names + LinkedIn URLs
  2. discover_contacts_website   — Scrape team members from company website
  3. generate_email_patterns     — Generate likely email patterns from name + domain
  4. score_contacts              — Score and rank contacts by relevance


"""

from __future__ import annotations

import re
import os
import httpx
import time
from tavily import TavilyClient
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service
from langchain_core.tools import tool
from config.config import settings

try:
    from apify_client import ApifyClient
    _APIFY_AVAILABLE = True
except ImportError:
    _APIFY_AVAILABLE = False

_tavily = TavilyClient(api_key=settings.TAVILY_API_KEY)
_TIMEOUT = 12

_APOLLO_KEY = getattr(settings, "APOLLO_API_KEY", None) or os.getenv("APOLLO_API_KEY", "")
_APOLLO_BASE = "https://api.apollo.io/v1"

_HUNTER_KEY = getattr(settings, "HUNTER_API_KEY", None) or os.getenv("HUNTER_API_KEY", "")
_HUNTER_BASE = "https://api.hunter.io/v2/email-finder"

_ABSTRACT_EMAIL_KEY = getattr(settings, "ABSTRACT_EMAIL_API_KEY", None) or os.getenv("ABSTRACT_EMAIL_API_KEY", "")
_ABSTRACT_EMAIL_BASE = "https://emailreputation.abstractapi.com/v1/"

# Apify configuration
_APIFY_KEY = getattr(settings, "APIFY_API_TOKEN", None) or os.getenv("APIFY_API_TOKEN", "")
_APIFY_ACTOR_ID = "bfH8Ermocz8oYKQVO"  # LinkedIn email extractor actor
_apify_client = None

if _APIFY_AVAILABLE and _APIFY_KEY:
    try:
        _apify_client = ApifyClient(_APIFY_KEY)
    except Exception:
        _apify_client = None


# ═══════════════════════════════════════════════════════════════════════════════
# TITLE SCORING
# ═══════════════════════════════════════════════════════════════════════════════

_TITLE_SCORES: list[tuple[list[str], float]] = [
    # Tier 1 — Primary technical decision-makers
    (["cto", "chief technology officer", "chief technical officer",
      "vp of technology", "vice president technology"], 1.0),
    # Tier 2 — Engineering leadership
    (["vp engineering", "vice president engineering", "head of engineering",
      "svp engineering", "director of engineering", "vp of engineering"], 0.9),
    # Tier 3 — Senior engineering management
    (["engineering manager", "engineering director", "head of development",
      "director of software", "head of software", "principal engineer",
      "chief architect", "head of it", "it director", "dsi",
      "directeur des systèmes d'information"], 0.8),
    # Tier 4 — Product leadership
    (["head of product", "product director", "vp product",
      "chief product officer", "cpo"], 0.7),
    # Tier 5 — CEO / GM (fallback decision-maker)
    (["ceo", "chief executive", "managing director", "general manager",
      "fondateur", "founder", "co-founder", "directeur général", "pdg",
      "président", "president"], 0.6),
    # Tier 6 — Other C-suite
    (["coo", "chief operating", "cfo", "chief financial",
      "chief digital officer", "cdo", "chief information officer", "cio",
      "chief data officer"], 0.5),
    # Tier 7 — Other senior
    (["director", "directeur", "head of", "senior manager",
      "partner", "associate director"], 0.4),
]

# Titles we search for in Apollo
_SEARCH_TITLES: list[str] = [
    "CTO",
    "Chief Technology Officer",
    "Head of Engineering",
    "VP Engineering",
    "Engineering Manager",
    "Director of Engineering",
    "Head of Product",
    "CEO",
    "Chief Digital Officer",
    "Head of IT",
]


def _score_title(title: str) -> float:
    """Score a job title. Returns 0.0-1.0."""
    if not title:
        return 0.1
    t = title.lower().strip()
    for patterns, score in _TITLE_SCORES:
        for pattern in patterns:
            if pattern in t:
                return score
    # If contains "director", "head", "chief", "vp" → generic senior
    if any(kw in t for kw in ["director", "head", "chief", "vp", "vice president"]):
        return 0.4
    if any(kw in t for kw in ["manager", "lead", "senior"]):
        return 0.3
    return 0.1




# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 1: discover_contacts_tavily
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def discover_contacts_tavily(company_name: str, domain: str = "",
                              target_titles: list[str] | None = None) -> dict:
    """
    Fallback: discover contacts via Tavily web search (English & French).
    Finds names and LinkedIn profile URLs for decision-makers.

    Returns: {"contacts": [...], "source": "tavily_search"}
    """
    if not company_name:
        return {"contacts": [], "source": "tavily_search"}

    titles_to_search = target_titles or [
        "CEO", "CTO", "Founder",
        "Head of Engineering", "VP Of Engineering", "Chief Product Officer",
        "Product Manager", "Chief Technology Officer", "Chief Sales Officer", "Chief Executive Officer", "Chief Commercial Officer", "Directeur Technique", "Responsable Technique", "directeur générale",
        "Directeur Produit"
    ]
    contacts = []
    seen_names: set[str] = set()

    for title in titles_to_search[:8]:
        try:
            # Search without site: restriction to get broader results
            query = f'"{company_name}" "{title}" linkedin'
            resp = _tavily.search(query=query, max_results=5, search_depth="basic")

            for r in resp.get("results", []):
                url = r.get("url", "")
                text = r.get("title", "") + " " + r.get("content", "")

                # Extract LinkedIn profile URL
                li_match = re.search(r"linkedin\.com/in/([\w\-]+)", url)
                if not li_match:
                    continue

                li_url = f"https://www.linkedin.com/in/{li_match.group(1)}"

                # Try to extract name from title
                page_title = r.get("title", "")
                name = _extract_name_from_linkedin_title(page_title)
                if not name or name.lower() in seen_names:
                    continue
                seen_names.add(name.lower())

                # Verify this person works at the company
                combined = text.lower()
                company_lower = company_name.lower()
                if company_lower not in combined and domain.split(".")[0].lower() not in combined:
                    continue

                contacts.append({
                    "name": name,
                    "first_name": name.split()[0] if name.split() else "",
                    "last_name": " ".join(name.split()[1:]) if len(name.split()) > 1 else "",
                    "title": title,
                    "email": "",
                    "email_status": "none",
                    "linkedin_url": li_url,
                    "phone": "",
                    "city": "",
                    "country": "",
                    "source": "tavily_search",
                    "title_score": _score_title(title),
                })

        except Exception:
            continue

    # Broader fallback search without title specifics
    if len(contacts) < 3:
        try:
            query = f'"{company_name}" (CEO OR CTO OR Founder OR "Head of Engineering" OR "Directeur Technique") linkedin'
            resp = _tavily.search(query=query, max_results=5, search_depth="basic")
            for r in resp.get("results", []):
                text = r.get("content", "")
                url = r.get("url", "")
                li_match = re.search(r"linkedin\.com/in/([\w\-]+)", text + " " + url)
                if li_match:
                    li_url = f"https://www.linkedin.com/in/{li_match.group(1)}"
                    # Try name extraction from snippet
                    for pattern in [r"(\b[A-Z][a-z]+\s[A-Z][a-z]+)\b.*?(?:CTO|CEO|Head|VP|Director|Directeur)"]:
                        m = re.search(pattern, r.get("title", "") + " " + text)
                        if m:
                            name = m.group(1)
                            if name.lower() not in seen_names:
                                seen_names.add(name.lower())
                                contacts.append({
                                    "name": name,
                                    "first_name": name.split()[0],
                                    "last_name": " ".join(name.split()[1:]),
                                    "title": "Senior Leader",
                                    "email": "",
                                    "email_status": "none",
                                    "linkedin_url": li_url,
                                    "source": "tavily_search",
                                    "title_score": 0.4,
                                })
        except Exception:
            pass

    return {"contacts": contacts, "source": "tavily_search"}


@tool
def find_email_hunter(first_name: str, last_name: str, domain: str) -> dict:
    """Find a contact email via Hunter email finder."""
    if not first_name or not last_name or not domain:
        return {"email": None, "status": "invalid_input"}
    if not _HUNTER_KEY:
        return {"email": None, "status": "unavailable"}

    params = {
        "domain": domain,
        "first_name": first_name,
        "last_name": last_name,
        "api_key": _HUNTER_KEY,
    }

    try:
        resp = httpx.get(_HUNTER_BASE, params=params, timeout=_TIMEOUT)
        if resp.status_code == 429:
            return {"email": None, "status": "quota_exceeded"}
        if resp.status_code != 200:
            return {"email": None, "status": "error"}

        payload = resp.json() or {}
        data = payload.get("data", {}) or {}

        email = data.get("email")
        if not email:
            return {"email": None, "status": "not_found"}

        score = data.get("score") or 0
        verification = (data.get("verification") or {}).get("status") or ""
        accept_all = bool(data.get("accept_all"))

        if verification == "valid":
            email_status = "verified"
        elif accept_all or score >= 80:
            email_status = "likely"
        else:
            email_status = "none"

        return {
            "email": email,
            "email_status": email_status,
            "score": score,
            "verification": verification,
            "accept_all": accept_all,
            "status": "ok",
        }

    except Exception:
        return {"email": None, "status": "error"}


# Sender identity used for the SMTP RCPT probe. Never actually sends mail —
# the conversation is aborted before DATA. Override via env if a domain you
# control gives better acceptance from strict receivers.
_SMTP_PROBE_SENDER = os.getenv("SMTP_PROBE_SENDER", "verify@example.com")
_SMTP_PROBE_TIMEOUT = 8

_EMAIL_FORMAT_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _confidence_from_result(status: str, is_smtp_valid: bool) -> int:
    """
    Map a verification outcome to a 0-100 reliability confidence.
    Bands (consumed by the frontend badge):
        90-100 highly reliable | 70-89 probably valid | 40-69 uncertain | <40 avoid sending
    """
    s = (status or "").lower()
    if s == "deliverable":
        return 95 if is_smtp_valid else 80          # mailbox confirmed vs. MX-only
    if s == "risky":
        return 55                                   # domain real, mailbox unconfirmed
    if s == "unknown":
        return 45
    if s in ("undeliverable", "invalid"):
        return 15
    return 40


def _finalize_verification(d: dict) -> dict:
    """Attach a 0-100 confidence to a verification result dict."""
    d["confidence"] = _confidence_from_result(d.get("status"), d.get("is_smtp_valid"))
    return d


def _verify_email_smtp(email: str) -> dict:
    """
    Local fallback verifier used when the Abstract API is unreachable, out of
    quota, or unkeyed. Resolves the domain's MX records and runs an SMTP
    RCPT-TO probe (no message is ever sent).

    Returns the SAME schema as the Abstract success path so downstream
    consumers (Agent 3) need no changes:
        status         : deliverable | undeliverable | risky | unknown
        is_format_valid / is_mx_valid / is_smtp_valid : bool
        source         : "smtp"
    """
    base = {
        "status": "unknown",
        "status_detail": None,
        "is_format_valid": False,
        "is_smtp_valid": False,
        "is_mx_valid": False,
        "source": "smtp",
    }

    if not email or not _EMAIL_FORMAT_RE.match(email):
        return _finalize_verification({**base, "status": "undeliverable", "status_detail": "bad_format"})
    base["is_format_valid"] = True

    domain = email.rsplit("@", 1)[-1].lower()

    # ── 1. MX lookup (fall back to the domain's A record per RFC 5321) ──
    try:
        import dns.resolver

        try:
            answers = dns.resolver.resolve(domain, "MX")
            mx_hosts = sorted(
                (str(r.exchange).rstrip("."), r.preference) for r in answers
            )
            mx_hosts = [h for h, _ in mx_hosts]
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            mx_hosts = []

        if not mx_hosts:
            # Implicit MX: try the domain itself if it resolves.
            try:
                dns.resolver.resolve(domain, "A")
                mx_hosts = [domain]
            except Exception:
                return _finalize_verification({**base, "status": "undeliverable", "status_detail": "no_mx"})

        base["is_mx_valid"] = True
    except Exception as exc:
        # DNS layer unavailable — can't conclude anything.
        return _finalize_verification({**base, "status": "unknown", "status_detail": f"dns_error:{str(exc)[:40]}"})

    # ── 2. SMTP RCPT probe against the first reachable MX ──
    import smtplib
    import socket

    last_detail = "no_mx_reachable"
    for host in mx_hosts[:3]:
        try:
            server = smtplib.SMTP(timeout=_SMTP_PROBE_TIMEOUT)
            server.connect(host, 25)
            server.helo(socket.getfqdn() or "localhost")
            server.mail(_SMTP_PROBE_SENDER)
            code, _ = server.rcpt(email)
            try:
                server.quit()
            except Exception:
                pass

            if code in (250, 251):
                return _finalize_verification({**base, "status": "deliverable",
                        "is_smtp_valid": True, "status_detail": "rcpt_accepted"})
            if code in (550, 551, 553, 554):
                return _finalize_verification({**base, "status": "undeliverable",
                        "status_detail": f"rcpt_rejected:{code}"})
            # 450/451/452/greylisting/etc. — server won't confirm. Inconclusive.
            last_detail = f"inconclusive:{code}"
        except (smtplib.SMTPException, OSError) as exc:
            last_detail = f"smtp_error:{str(exc)[:40]}"
            continue

    # MX exists but mailbox couldn't be confirmed (greylisting, blocked port 25,
    # catch-all). Treat as risky rather than invalid — the domain is real.
    return _finalize_verification({**base, "status": "risky", "status_detail": last_detail})


@tool
def validate_email_abstract(email: str) -> dict:
    """Validate an email address via Abstract Email Validation API.

    Falls back to a local MX + SMTP probe when the API is unkeyed,
    out of quota, or returns an error (so verification keeps working
    even if the API token has a problem).
    """
    if not email:
        return {"status": "invalid_input"}
    if not _ABSTRACT_EMAIL_KEY:
        return _verify_email_smtp(email)

    params = {
        "api_key": _ABSTRACT_EMAIL_KEY,
        "email": email,
    }

    try:
        resp = httpx.get(_ABSTRACT_EMAIL_BASE, params=params, timeout=_TIMEOUT)
        if resp.status_code in (429, 401, 403) or resp.status_code != 200:
            # Quota exhausted, bad/expired token, or server-side error —
            # fall back to the local SMTP verifier instead of giving up.
            return _verify_email_smtp(email)

        payload = resp.json() or {}
        deliverability = payload.get("email_deliverability", {}) or {}
        status = deliverability.get("status") or "unknown"

        return _finalize_verification({
            "status": status,
            "status_detail": deliverability.get("status_detail"),
            "is_format_valid": bool(deliverability.get("is_format_valid")),
            "is_smtp_valid": bool(deliverability.get("is_smtp_valid")),
            "is_mx_valid": bool(deliverability.get("is_mx_valid")),
            "source": "abstract",
        })
    except Exception:
        return _verify_email_smtp(email)


def _extract_name_from_linkedin_title(title: str) -> str:
    """Extract person name from LinkedIn page title like 'John Doe - CTO - Company | LinkedIn'."""
    if not title:
        return ""
    # Remove " | LinkedIn" and similar
    title = re.sub(r"\s*[\|–—-]\s*LinkedIn.*$", "", title, flags=re.IGNORECASE)
    # Take first segment (usually the name)
    parts = re.split(r"\s*[\|–—-]\s*", title)
    if parts:
        candidate = parts[0].strip()
        # Validate: should be 2-4 words, each capitalized
        words = candidate.split()
        if 2 <= len(words) <= 4 and all(w[0].isupper() for w in words if w):
            return candidate
    return ""


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 2: extract_emails_from_linkedin (Apify-based)
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def extract_emails_from_linkedin(linkedin_urls: list[str],
                                 contacts: list[dict] | None = None) -> dict:
    """
    Extract emails from LinkedIn profile URLs using Apify.
    
    Input: Either
      - linkedin_urls: list of LinkedIn profile URLs
      - contacts: list of contact dicts with linkedin_url field
      
    Output: enriched contacts with verified emails or original contacts if API fails
    """
    if not _apify_client:
        return {
            "contacts": contacts or [],
            "source": "apify_email_extraction",
            "status": "unavailable",
            "reason": "Apify client not configured"
        }
    
    # Validate inputs
    if not linkedin_urls and not contacts:
        return {"contacts": [], "source": "apify_email_extraction", "status": "no_input"}
    
    # If contacts passed, extract URLs
    if contacts and not linkedin_urls:
        linkedin_urls = [
            c.get("linkedin_url") for c in contacts
            if c.get("linkedin_url") and "linkedin.com/in/" in c.get("linkedin_url", "")
        ]
    
    if not linkedin_urls:
        return {
            "contacts": contacts or [],
            "source": "apify_email_extraction",
            "status": "no_valid_urls"
        }
    
    try:
        # Run Apify actor
        run_input = {"urls": linkedin_urls[:20]}  # Limit to 20 per run
        run = _apify_client.actor(_APIFY_ACTOR_ID).call(run_input=run_input)
        
        # Fetch results
        email_results = []
        dataset_id = run.get("defaultDatasetId")
        
        if dataset_id:
            for item in _apify_client.dataset(dataset_id).iterate_items():
                email_results.append(item)
        
        # If contacts provided, enrich them; otherwise return email results
        if contacts:
            email_map = {
                r.get("linkedin_url"): r.get("email")
                for r in email_results
                if r.get("found") and r.get("email")
            }
            
            enriched = []
            for contact in contacts:
                li_url = contact.get("linkedin_url", "")
                if li_url in email_map:
                    contact["email"] = email_map[li_url]
                    contact["email_status"] = "verified"
                    contact["email_source"] = "apify"
                enriched.append(contact)
            
            return {
                "contacts": enriched,
                "source": "apify_email_extraction",
                "status": "success",
                "enriched_count": sum(1 for c in enriched if c.get("email_status") == "verified")
            }
        else:
            # Return raw email results
            return {
                "emails": email_results,
                "source": "apify_email_extraction",
                "status": "success",
                "found_count": sum(1 for r in email_results if r.get("found"))
            }
            
    except Exception as e:
        # Graceful fallback
        error_msg = str(e)[:100]
        return {
            "contacts": contacts or [],
            "source": "apify_email_extraction",
            "status": "error",
            "error": error_msg
        }


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 3: generate_email_patterns
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def generate_email_patterns(first_name: str, last_name: str, domain: str) -> dict:
    """
    Generate likely email patterns when no verified email is found.
    Returns top 5 most common patterns, marked as "generated".
    """
    if not first_name or not last_name or not domain:
        return {"patterns": [], "email_status": "none"}

    f = first_name.lower().strip()
    l = last_name.lower().strip()
    # Handle accented characters
    import unicodedata
    f = unicodedata.normalize("NFKD", f).encode("ascii", "ignore").decode()
    l = unicodedata.normalize("NFKD", l).encode("ascii", "ignore").decode()
    f = re.sub(r"[^a-z]", "", f)
    l = re.sub(r"[^a-z]", "", l)

    if not f or not l:
        return {"patterns": [], "email_status": "none"}

    patterns = [
        f"{f}.{l}@{domain}",           # john.doe@company.com (most common)
        f"{f[0]}.{l}@{domain}",         # j.doe@company.com
        f"{f}{l}@{domain}",             # johndoe@company.com
        f"{f[0]}{l}@{domain}",          # jdoe@company.com
        f"{f}@{domain}",                # john@company.com
        f"{l}.{f}@{domain}",            # doe.john@company.com
        f"{f}_{l}@{domain}",            # john_doe@company.com
        f"{f[0]}_{l}@{domain}",         # j_doe@company.com
    ]

    return {
        "patterns": patterns[:5],
        "best_guess": patterns[0],
        "email_status": "generated",
    }


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 4: score_contacts
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def score_contacts(contacts: list[dict], max_return: int = 3) -> dict:
    """
    Score and rank contacts. Returns top N.

    Scoring:
      - Title relevance: 0.0-1.0 (weighted 50%)
      - Email availability: verified=1.0, likely=0.7, generated=0.4, none=0.1 (weighted 35%)
      - Has LinkedIn: 0.0 or 1.0 (weighted 15%)
    """
    email_scores = {
        "verified": 1.0,
        "likely": 0.7,
        "unverified": 0.5,
        "personal": 0.4,
        "generated": 0.3,
        "none": 0.1,
    }

    scored = []
    for c in contacts:
        title_s = c.get("title_score", _score_title(c.get("title", "")))
        email_s = email_scores.get(c.get("email_status", "none"), 0.1)
        li_s = 1.0 if c.get("linkedin_url") else 0.0

        final = round(title_s * 0.50 + email_s * 0.35 + li_s * 0.15, 3)
        c["score"] = final
        scored.append(c)

    scored.sort(key=lambda x: x["score"], reverse=True)

    # Deduplicate by email or name
    seen_emails: set[str] = set()
    seen_names: set[str] = set()
    unique = []
    for c in scored:
        email = (c.get("email") or "").lower()
        name = (c.get("name") or "").lower()
        if email and email in seen_emails:
            continue
        if name and name in seen_names:
            continue
        if email: seen_emails.add(email)
        if name: seen_names.add(name)
        unique.append(c)

    return {"ranked_contacts": unique[:max_return], "total_scored": len(scored)}


# ═══════════════════════════════════════════════════════════════════════════════
# SERVICE
# ═══════════════════════════════════════════════════════════════════════════════

class ContactService:
    def __init__(self):
        apis = []
        if _APOLLO_KEY: apis.append("Apollo")
        apis.append("Tavily fallback")
        if _apify_client: apis.append("Apify email extraction")
        apis.append("Website scraping")
        apis.append("Email patterns")
        print(f"✅ ContactService v3 — APIs: {', '.join(apis)}")
        if not _apify_client:
            print(f"   ⚠ Apify not configured. Set APIFY_API_KEY to enable email extraction.")
        print(f"   Note: Proxycurl/RapidAPI email extraction has been replaced with Apify.")

    def get_tools(self) -> list:
        tools = [discover_contacts_tavily, generate_email_patterns, score_contacts]
        if _apify_client:
            tools.insert(1, extract_emails_from_linkedin)  # Insert after Tavily
        return tools


contact_service = ContactService()