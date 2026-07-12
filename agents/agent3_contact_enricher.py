"""
AGENT 3: LinkedIn Enrichment & Contact Discovery

For each company classified as "lead" or "partner" by Agent 2:
  1. Find company LinkedIn URL (if missing)
  2. Gather company news/posts from TWO sources:
       Primary  — Apify LinkedIn Company Scraper (recent posts)
       Fallback — Tavily web search (news, announcements, press releases)
  3. Extract personalization signals via LLM
  4. Discover up to 3 decision-maker contacts via Tavily
  5. Enrich contacts with emails (Apify → pattern generation)
  6. Merge results into CompanyState and write to GraphState

INPUT  (from state):
    state["classified_companies"]  list[CompanyState]
        required per company: name, domain, country, linkedin_url, classification

OUTPUT (partial GraphState update):
    enriched_companies             list[CompanyState]
        added fields: personalization (PersonalizationState), contacts (list[ContactState])
    next_agent                     "agent4"
"""

from __future__ import annotations

import json
import logging
import os
import traceback
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from config.config import settings
from db.Crud.company import (
    add_company_to_campaign,
    create_company,
    get_company_by_domain,
    update_company,
)
from db.Crud.contact import create_contact
from db.database import SessionLocal
from db.schemas.company import CompanyUpdate

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Optional service imports — agent never crashes if a service is unavailable
# ─────────────────────────────────────────────────────────────────────────────
try:
    from services.linkedin_service import find_company_linkedin, scrape_linkedin_posts
    _LINKEDIN_AVAILABLE = True
except ImportError:
    _LINKEDIN_AVAILABLE = False

try:
    from services.contact_service import (
        discover_contacts_tavily,
        find_email_hunter,
        extract_emails_from_linkedin,
        generate_email_patterns,
        validate_email_abstract,
        score_contacts,
    )
    _CONTACTS_AVAILABLE = True
except ImportError:
    _CONTACTS_AVAILABLE = False

try:
    from tavily import TavilyClient
    _tavily_client = TavilyClient(api_key=settings.TAVILY_API_KEY)
    _TAVILY_NEWS_AVAILABLE = True
except Exception:
    _tavily_client = None
    _TAVILY_NEWS_AVAILABLE = False


# ═══════════════════════════════════════════════════════════════════════════════
# LLM — module-level singleton
# ═══════════════════════════════════════════════════════════════════════════════

_llm: ChatOpenAI | None = None

def _get_llm() -> ChatOpenAI:
    global _llm
    if _llm is None:
        _llm = ChatOpenAI(
            model=os.getenv("QWEN_MODEL", "qwen-2.5-72b-instruct"),
            api_key=settings.Qwen_API_KEY,
            base_url=os.getenv("QWEN_BASE_URL", "https://openrouter.ai/api/v1"),
            temperature=0,
        )
    return _llm


# ═══════════════════════════════════════════════════════════════════════════════
# SAFE TOOL INVOCATION
# ═══════════════════════════════════════════════════════════════════════════════

def _safe_invoke(tool_fn, kwargs: dict, fallback: Any = None, label: str = "") -> Any:
    try:
        return tool_fn.invoke(kwargs)
    except Exception as e:
        print(f"   [{label}] failed: {str(e)[:120]}")
        return fallback


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 1: Find LinkedIn URL
# ═══════════════════════════════════════════════════════════════════════════════

def _find_linkedin_url(company: dict) -> str:
    """Return existing LinkedIn URL or discover it via linkedin_service."""
    existing = company.get("linkedin_url", "")
    if existing and "linkedin.com/company/" in existing:
        return existing

    if not _LINKEDIN_AVAILABLE:
        return ""

    result = _safe_invoke(
        find_company_linkedin,
        {
            "company_name": company.get("name", ""),
            "domain":       company.get("domain", ""),
            "country":      company.get("country", ""),
        },
        fallback={"linkedin_url": None, "confidence": 0},
        label="find_company_linkedin",
    )
    url = result.get("linkedin_url") or ""
    if url:
        print(f"   LinkedIn URL found: {url}")
    return url


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 2A: Apify — scrape LinkedIn posts (primary source)
# ═══════════════════════════════════════════════════════════════════════════════

def _scrape_posts_apify(linkedin_url: str, limit: int = 10) -> list[str]:
    """Scrape recent posts via Apify LinkedIn Company Scraper. Returns raw text strings."""
    if not linkedin_url or not _LINKEDIN_AVAILABLE:
        return []

    result = _safe_invoke(
        scrape_linkedin_posts,
        {"linkedin_url_or_username": linkedin_url, "limit": limit},
        fallback={"posts": [], "error": "invocation failed"},
        label="scrape_linkedin_posts",
    )
    posts = result.get("posts", [])
    if result.get("error"):
        print(f"   Apify note: {result['error'][:80]}")
    return posts


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 2B: Tavily — search company news (fallback source)
# ═══════════════════════════════════════════════════════════════════════════════

def _search_company_news_tavily(company: dict) -> list[str]:
    """
    Fallback: use Tavily to search for company news, press releases, announcements.
    Returns a list of text snippets in the same format as Apify posts.
    """
    if not _TAVILY_NEWS_AVAILABLE or _tavily_client is None:
        return []

    name   = company.get("name", "")
    domain = company.get("domain", "")

    queries = [
        f"{name} announcement partnership funding 2024 2025",
        f"{name} {domain} news press release",
        f"{name} product launch expansion hiring",
    ]

    snippets: list[str] = []
    for q in queries:
        try:
            response = _tavily_client.search(
                query=q,
                search_depth="basic",
                max_results=3,
                include_answer=False,
            )
            for r in response.get("results", []):
                text = r.get("content") or r.get("snippet") or ""
                if text and len(text) > 50:
                    source_url = r.get("url", "")
                    snippets.append(f"[Source: {source_url}]\n{text[:400]}")
        except Exception as e:
            print(f"   Tavily search failed for '{q[:40]}': {str(e)[:60]}")
            continue

    print(f"   Tavily fallback: {len(snippets)} news snippets retrieved")
    return snippets


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 2: Gather company news (Apify primary → Tavily fallback)
# ═══════════════════════════════════════════════════════════════════════════════

def _gather_company_news(company: dict, linkedin_url: str) -> tuple[list[str], str]:
    """
    Try Apify first. If it returns nothing, fall back to Tavily.

    Returns:
        (posts, source) where source is "apify" | "tavily" | "none"
    """
    # Primary: Apify LinkedIn posts
    posts = _scrape_posts_apify(linkedin_url, limit=10)
    if posts:
        print(f"   Source: apify ({len(posts)} posts)")
        return posts, "apify"

    # Fallback: Tavily news search
    print(f"   Apify returned 0 posts — trying Tavily news fallback...")
    news = _search_company_news_tavily(company)
    if news:
        print(f"   Source: tavily ({len(news)} snippets)")
        return news, "tavily"

    print(f"   No content from either source")
    return [], "none"


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 3: Extract Personalization Signals via LLM
# ═══════════════════════════════════════════════════════════════════════════════

_SIGNAL_EXTRACTION_PROMPT = """\
You are an expert B2B sales intelligence analyst.

Given recent news and activity about a company (from LinkedIn posts or web news),
extract actionable personalization signals a sales rep can use for a cold email.

Target Company: {company_name}
Domain: {domain}
Country: {country}
Content source: {source}

=== RECENT COMPANY ACTIVITY ===
{content_text}
=== END ===

Extract signals about:
- Recent announcements, product launches, funding rounds, partnerships
- Strategic focus and business priorities
- Hiring activity and growth indicators
- Potential pain points and challenges
- Technology stack and vendor partnerships
- Use cases relevant to our outreach

Return ONLY valid JSON (no markdown, no backticks, no preamble):
{{
  "recent_signals":    ["<recent events, launches, announcements>"],
  "strategic_focus":   ["<strategic priorities and themes>"],
  "use_cases":         ["<potential use cases for our service based on their activity>"],
  "partners_mentioned": ["<tech partners, integrations, or vendors mentioned>"],
  "hiring_signals":    ["<hiring posts or growth indicators>"],
  "pain_points":       ["<inferred pain points or challenges>"],
  "email_angles":      ["<concrete outreach angles>"],
  "best_hook":         "<single best opening line for a cold email>"
}}

If content is empty or uninformative, return empty arrays and a generic best_hook.
"""

_EMPTY_PERSONALIZATION: dict = {
    "recent_signals":    [],
    "strategic_focus":   [],
    "use_cases":         [],
    "partners_mentioned": [],
    "hiring_signals":    [],
    "pain_points":       [],
    "email_angles":      [],
    "best_hook":         "",
    "signals_source":    "none",
}


def _extract_personalization(company: dict, posts: list[str], source: str) -> dict:
    """
    Use LLM to extract personalization signals from posts/news.

    Args:
        company: dict with name, domain, country
        posts:   list of text strings (from Apify or Tavily)
        source:  "apify" | "tavily" | "none"
    """
    if not posts:
        content_text = "(No content available — signals will be generic)"
    else:
        lines = []
        for i, text in enumerate(posts[:10], 1):
            t = text[:400] if isinstance(text, str) else str(text)[:400]
            lines.append(f"[{i}] {t}")
        content_text = "\n\n".join(lines)

    prompt = _SIGNAL_EXTRACTION_PROMPT.format(
        company_name=company.get("name", ""),
        domain=company.get("domain", ""),
        country=company.get("country", ""),
        source=source,
        content_text=content_text,
    )

    try:
        llm = _get_llm()
        response = llm.invoke([
            SystemMessage(content="You are a B2B sales intelligence analyst. Return ONLY valid JSON."),
            HumanMessage(content=prompt),
        ])

        raw = response.content.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1]
        if raw.endswith("```"):
            raw = raw.rsplit("```", 1)[0]
        raw = raw.strip()

        signals = json.loads(raw)

        # Ensure all expected keys exist
        for key, default in _EMPTY_PERSONALIZATION.items():
            if key not in signals:
                signals[key] = default

        signals["signals_source"] = source
        print(f"   Signals extracted: {len(signals.get('email_angles', []))} angles (source={source})")
        return signals

    except (json.JSONDecodeError, Exception) as e:
        print(f"   Signal extraction failed: {str(e)[:100]}")
        return {**_EMPTY_PERSONALIZATION, "signals_source": source}


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 4 & 5: Discover & Enrich Contacts
# ═══════════════════════════════════════════════════════════════════════════════

def _discover_and_enrich_contacts(company: dict, max_contacts: int = 3) -> list[dict]:
    """Discover decision-maker contacts via Tavily then enrich with emails."""
    if not _CONTACTS_AVAILABLE:
        return []

    name   = company.get("name", "")
    domain = company.get("domain", "")

    # Discover via Tavily
    tavily_result = _safe_invoke(
        discover_contacts_tavily,
        {"company_name": name, "domain": domain},
        fallback={"contacts": []},
        label="discover_contacts_tavily",
    )
    contacts: list[dict] = tavily_result.get("contacts", [])
    print(f"   Tavily contacts: {len(contacts)} found")

    if not contacts:
        return []

    # Hunter email finder (first)
    for contact in contacts:
        if contact.get("email_status") in ("verified", "likely"):
            continue
        first = contact.get("first_name", "")
        last = contact.get("last_name", "")
        if not first or not last or not domain:
            continue
        hunter_result = _safe_invoke(
            find_email_hunter,
            {"first_name": first, "last_name": last, "domain": domain},
            fallback={"email": None, "status": "fallback"},
            label="find_email_hunter",
        )
        email = hunter_result.get("email")
        email_status = hunter_result.get("email_status")
        if email and email_status in ("verified", "likely"):
            contact["email"] = email
            contact["email_status"] = email_status
            contact["source"] = "hunter"

    # Apify email enrichment (second)
    linkedin_urls = [
        c.get("linkedin_url") for c in contacts
        if c.get("email_status") not in ("verified", "likely")
        and c.get("linkedin_url")
        and "linkedin.com/in/" in c.get("linkedin_url", "")
    ]
    if linkedin_urls:
        enriched_result = _safe_invoke(
            extract_emails_from_linkedin,
            {"linkedin_urls": linkedin_urls, "contacts": contacts},
            fallback={"contacts": contacts, "status": "fallback"},
            label="extract_emails_from_linkedin",
        )
        contacts = enriched_result.get("contacts", contacts)
        print(f"   Apify email enrichment: {enriched_result.get('enriched_count', 0)} emails found")

    # Pattern generation for contacts still missing an email
    if domain:
        for contact in contacts:
            if contact.get("email_status") not in ("verified", "likely"):
                first = contact.get("first_name", "")
                last  = contact.get("last_name", "")
                if first and last:
                    pattern_result = _safe_invoke(
                        generate_email_patterns,
                        {"first_name": first, "last_name": last, "domain": domain},
                        fallback={"best_guess": None},
                        label="generate_email_patterns",
                    )
                    if pattern_result.get("best_guess"):
                        contact["email"]        = pattern_result["best_guess"]
                        contact["email_status"] = "generated"

    # Abstract email validation (final gate)
    for contact in contacts:
        email = contact.get("email") or ""
        if not email:
            continue
        validation = _safe_invoke(
            validate_email_abstract,
            {"email": email},
            fallback={"status": "fallback"},
            label="validate_email_abstract",
        )

        status = validation.get("status")
        source = validation.get("source")          # "abstract" | "smtp" | None
        mx_ok  = bool(validation.get("is_mx_valid"))
        # 0-100 reliability from Abstract API or the SMTP fallback — surfaced
        # to the admin as a badge in the contact details.
        contact["email_confidence"] = validation.get("confidence")

        # Only DELETE an address when it is genuinely unusable. Crucially we do
        # NOT delete on an "undeliverable" verdict from the local SMTP probe when
        # the domain's MX is valid: that probe is unreliable (port 25 is commonly
        # blocked, and mail servers greylist / return temporary 4xx-5xx), so an
        # RCPT rejection there is not trustworthy enough to throw away a
        # pattern-generated guess. Such addresses are kept at low confidence so
        # Agent 4 can still draft — every sequence is human-approved before send.
        confirmed_unusable = (
            status == "invalid"                                    # bad format
            or (status == "undeliverable" and source == "abstract")  # real API verdict
            or (status == "undeliverable" and not mx_ok)             # domain has no MX at all (DNS-based, reliable)
        )
        if status == "deliverable":
            if validation.get("is_smtp_valid") and mx_ok:
                contact["email_status"] = "verified"
            elif contact.get("email_status") not in ("verified", "likely"):
                contact["email_status"] = "likely"
        elif confirmed_unusable:
            contact["email"] = ""
            contact["email_status"] = "none"
            contact["email_confidence"] = None
        else:
            # Inconclusive (risky / unknown / SMTP-undeliverable on a reachable
            # domain / tool error). Keep the address at low confidence rather than
            # discarding it.
            if contact.get("email_status") not in ("verified", "likely"):
                contact["email_status"] = "generated"
            if contact.get("email_confidence") is None:
                contact["email_confidence"] = 40

    # Score and rank
    scored_result = _safe_invoke(
        score_contacts,
        {"contacts": contacts, "max_return": max_contacts},
        fallback={"ranked_contacts": contacts[:max_contacts]},
        label="score_contacts",
    )
    ranked = scored_result.get("ranked_contacts", contacts[:max_contacts])
    print(f"   Top {len(ranked)} contacts selected")
    return ranked


def _format_contact(raw: dict, company_id: str = "") -> dict:
    """Normalise a raw contact dict into ContactState schema."""
    return {
        "company_id":   company_id,          # domain of parent company — used by Agent 4 to link contact → company
        "name":         raw.get("name", ""),
        "title":        raw.get("title", ""),
        "email":        raw.get("email", ""),
        "email_status": raw.get("email_status", "none"),
        "email_confidence": raw.get("email_confidence"),
        "linkedin_url": raw.get("linkedin_url", ""),
        "source":       raw.get("source", "unknown"),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# PER-COMPANY ENRICHMENT PIPELINE
# ═══════════════════════════════════════════════════════════════════════════════

def enrich_company(company: dict) -> dict:
    """
    Run the full enrichment pipeline for a single company.

    Args:
        company: dict — CompanyState fields, must include name, domain, country,
                 linkedin_url, classification

    Returns:
        {
            "linkedin_url":    str            (discovered or original)
            "personalization": PersonalizationState
            "contacts":        list[ContactState]
        }
    """
    name           = company.get("name", "Unknown")
    domain         = company.get("domain", "") or ""
    classification = company.get("classification", "lead")
    print(f"\n{'='*60}")
    print(f"Enriching: {name} ({classification})")
    print(f"{'='*60}")

    # Step 1: LinkedIn URL
    linkedin_url = _find_linkedin_url(company)

    # Step 2: News gathering — Apify primary, Tavily fallback
    posts, source = _gather_company_news(company, linkedin_url)

    # Step 3: Signal extraction
    personalization = _extract_personalization(company, posts, source)

    # Step 4+5: Contacts
    contacts_raw = _discover_and_enrich_contacts(company, max_contacts=3)
    contacts     = [_format_contact(c, company_id=domain) for c in contacts_raw]

    print(f"   Done: {name} — {len(contacts)} contacts, "
          f"{len(personalization.get('email_angles', []))} angles (source={source})")

    return {
        "linkedin_url":    linkedin_url,
        "personalization": personalization,
        "contacts":        contacts,
    }


def enrich_companies(companies: list[dict]) -> list[dict]:
    """
    Run enrichment for all lead/partner companies.
    Returns the same list with personalization and contacts merged in.
    Companies that are not lead/partner are returned unchanged.
    """
    eligible_cls = {"lead", "partner"}
    results: list[dict] = []

    eligible = [c for c in companies if c.get("classification", "").lower() in eligible_cls]
    print(f"\nAgent 3: {len(eligible)}/{len(companies)} companies eligible (lead + partner)")

    for i, company in enumerate(eligible, 1):
        print(f"\n[{i}/{len(eligible)}] {company.get('name', '?')}")
        try:
            enriched = enrich_company(company)
            # Merge enrichment fields back into the CompanyState dict
            merged = {
                **company,
                "linkedin_url":    enriched["linkedin_url"] or company.get("linkedin_url", ""),
                "personalization": enriched["personalization"],
                "contacts":        enriched["contacts"],
            }
            results.append(merged)
        except Exception as e:
            print(f"   CRITICAL ERROR enriching {company.get('name', '?')}: {str(e)[:150]}")
            traceback.print_exc()
            # Return company with empty enrichment so pipeline never crashes
            results.append({
                **company,
                "personalization": {**_EMPTY_PERSONALIZATION},
                "contacts": [],
            })

    print(f"\n{'='*60}")
    print(f"Agent 3 complete: {len(results)} companies enriched")
    print(f"{'='*60}")
    return results


def _persist_enriched_companies(companies: list[dict]) -> None:
    """
    Persist enriched company data to the database and link to campaigns.
    Uses one DB session for the whole batch.
    """
    if not companies:
        return

    db = SessionLocal()
    try:
        for company in companies:
            domain = (company.get("domain") or "").strip().lower()
            if not domain:
                continue

            # Create only if required fields are present.
            if not company.get("name"):
                continue

            try:
                created = create_company(
                    name=company.get("name", ""),
                    domain=domain,
                    country=company.get("country", ""),
                    industry=company.get("industry", ""),
                    linkedin_url=company.get("linkedin_url") or None,
                    classification=company.get("classification"),
                    icp_score=company.get("icp_score"),
                    db=db,
                )
                company_id = created.id_company
            except ValueError:
                # Likely unique constraint (domain or linkedin_url). Skip create.
                existing = get_company_by_domain(domain, db=db)
                if not existing:
                    continue
                company_id = existing.id_company

            campaign_id = company.get("campaign_id")
            if campaign_id:
                add_company_to_campaign(company_id=company_id, campaign_id=campaign_id, db=db)

            contacts = company.get("contacts", []) or []
            for contact in contacts:
                email = contact.get("email") or None
                try:
                    create_contact(
                        id_company=company_id,
                        name=contact.get("name", ""),
                        title=contact.get("title", ""),
                        mail_address=email,
                        company_name=company.get("name", ""),
                        linkedin_url=contact.get("linkedin_url") or None,
                        email_confidence=contact.get("email_confidence"),
                        status="pending",
                        db=db,
                    )
                except ValueError:
                    continue

    finally:
        db.close()


# ═══════════════════════════════════════════════════════════════════════════════
# LANGGRAPH NODE
# ═══════════════════════════════════════════════════════════════════════════════

def agent3_node(state: dict) -> dict:
    """
    LangGraph-compatible node for Agent 3.

    Reads from state:
        state["classified_companies"]   list[CompanyState]  — from Agent 2
            required per company: name, domain, country, linkedin_url, classification

    Writes to state (partial update — LangGraph merges):
        enriched_companies              list[CompanyState]
            all fields from classified_companies PLUS:
              personalization  PersonalizationState
              contacts         list[ContactState]
        next_agent                      "agent4"
    """
    classified_companies: list[dict] = state.get("classified_companies", [])

    if not classified_companies:
        print("Agent 3: no classified companies in state — skipping.")
        return {"enriched_companies": [], "next_agent": "agent4"}

    enriched_companies = enrich_companies(classified_companies)

    _persist_enriched_companies(enriched_companies)

    return {
        "enriched_companies": enriched_companies,
        "next_agent": "agent4",
    }


# ═══════════════════════════════════════════════════════════════════════════════
# STANDALONE TEST
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    test_companies = [
        {
            "name":           "Vermeg",
            "domain":         "vermeg.com",
            "country":        "France",
            "linkedin_url":   "https://www.linkedin.com/company/vermeg/",
            "classification": "lead",
            "service":        "System integration services for core banking vendors",
            "campaign_id":    "camp_test001",
        },
    ]

    # Simulate reading from state["classified_companies"]
    result = agent3_node({"classified_companies": test_companies})
    print("\n" + json.dumps(
        result["enriched_companies"],
        indent=2,
        ensure_ascii=False,
        default=str,
    ))
