"""
agent3_enrichment.py — Agent 3: LinkedIn Enrichment & Contact Discovery

For each company classified as "lead" or "partner":
  1. Find company LinkedIn URL (if missing)
  2. Scrape latest LinkedIn posts (up to 10)
  3. Extract high-value personalization signals via LLM
  4. Find up to 3 decision-maker contacts
  5. Enrich contacts with emails (if possible)
  6. Return structured JSON output

All external service calls are wrapped in try/except to ensure
graceful degradation — a single failure never crashes the pipeline.
"""

from __future__ import annotations

import json
import os
import traceback
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from config.config import settings

# ---------------------------------------------------------------------------
# Import service tools (with safe fallback if modules aren't available)
# ---------------------------------------------------------------------------
try:
    from services.linkedin_service import find_company_linkedin, scrape_linkedin_posts
    _LINKEDIN_AVAILABLE = True
except ImportError:
    _LINKEDIN_AVAILABLE = False

try:
    from services.contact_service import (
        discover_contacts_tavily,
        extract_emails_from_linkedin,
        generate_email_patterns,
        score_contacts,
    )
    _CONTACTS_AVAILABLE = True
except ImportError:
    _CONTACTS_AVAILABLE = False


# ═══════════════════════════════════════════════════════════════════════════════
# LLM BUILDER
# ═══════════════════════════════════════════════════════════════════════════════

def _build_llm() -> ChatOpenAI:
    """Build LLM instance using Qwen via OpenRouter."""
    return ChatOpenAI(
        model=os.getenv("QWEN_MODEL", "qwen-2.5-72b-instruct"),
        api_key=settings.Qwen_API_KEY,
        base_url=os.getenv("QWEN_BASE_URL", "https://openrouter.ai/api/v1"),
        temperature=0,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# SAFE TOOL INVOCATION HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def _safe_invoke(tool_fn, kwargs: dict, fallback: Any = None, label: str = "") -> Any:
    """Invoke a LangChain tool safely. Returns fallback on any error."""
    try:
        result = tool_fn.invoke(kwargs)
        return result
    except Exception as e:
        print(f"   ⚠ [{label}] failed: {str(e)[:120]}")
        return fallback


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 1: Find LinkedIn URL
# ═══════════════════════════════════════════════════════════════════════════════

def _find_linkedin_url(company: dict) -> str:
    """Find company LinkedIn URL if not already present."""
    existing = company.get("linkedin_url", "")
    if existing and "linkedin.com/company/" in existing:
        print(f"   ✓ LinkedIn URL already present: {existing}")
        return existing

    if not _LINKEDIN_AVAILABLE:
        print("   ⚠ LinkedIn service not available, skipping URL discovery")
        return ""

    result = _safe_invoke(
        find_company_linkedin,
        {
            "company_name": company.get("name", ""),
            "domain": company.get("domain", ""),
            "country": company.get("country", ""),
        },
        fallback={"linkedin_url": None, "confidence": 0},
        label="find_company_linkedin",
    )

    url = result.get("linkedin_url") or ""
    confidence = result.get("confidence", 0)
    if url:
        print(f"   ✓ Found LinkedIn URL (confidence={confidence}): {url}")
    else:
        print(f"   ⚠ Could not find LinkedIn URL for {company.get('name')}")
    return url


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 2: Scrape LinkedIn Posts
# ═══════════════════════════════════════════════════════════════════════════════

def _scrape_posts(linkedin_url: str, limit: int = 10) -> list[str]:
    """Scrape recent LinkedIn posts. Returns empty list on failure.
    
    Returns list of raw post text strings from Apify LinkedIn Company Scraper.
    """
    if not linkedin_url:
        return []

    if not _LINKEDIN_AVAILABLE:
        print("   ⚠ LinkedIn service not available, skipping post scraping")
        return []

    result = _safe_invoke(
        scrape_linkedin_posts,
        {"linkedin_url_or_username": linkedin_url, "limit": limit},
        fallback={"posts": [], "error": "invocation failed"},
        label="scrape_linkedin_posts",
    )

    posts = result.get("posts", [])
    if result.get("error"):
        print(f"   ⚠ Scraping note: {result['error'][:100]}")
    print(f"   ✓ Scraped {len(posts)} posts")
    return posts


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 3: Extract Personalization Signals via LLM
# ═══════════════════════════════════════════════════════════════════════════════

_SIGNAL_EXTRACTION_PROMPT = """\
You are an expert B2B sales intelligence analyst.

Given a company's recent LinkedIn posts (raw text), extract actionable personalization signals
that a sales rep could use to write a compelling, highly-personalized outreach email.

Target Company: {company_name}
Domain: {domain}
Country: {country}

=== RECENT LINKEDIN POSTS ===
{posts_text}
=== END POSTS ===

Analyze these posts to extract signals about the company's:
- Recent announcements, product launches, partnerships
- Strategic focus and business priorities
- Hiring activity and growth signals
- Potential pain points and challenges
- Technology adoption and vendor partnerships
- Relevant use cases for targeted outreach

Return ONLY valid JSON (no markdown, no backticks, no preamble) with this exact structure:
{{
  "recent_signals": ["<noteworthy recent events, launches, announcements>"],
  "strategic_focus": ["<strategic priorities and themes>"],
  "use_cases": ["<potential use cases for our product based on their activity>"],
  "partners_mentioned": ["<any partners, integrations, or vendors mentioned>"],
  "hiring_signals": ["<any hiring-related posts or growth indicators>"],
  "pain_points": ["<inferred pain points or challenges>"],
  "email_angles": ["<specific angles for outreach emails>"],
  "best_hook": "<single best opening line or hook for a cold email>"
}}

If posts are empty or uninformative, return empty arrays and a generic best_hook.
"""


def _extract_personalization(company: dict, posts: list[str]) -> dict:
    """Use LLM to extract personalization signals from LinkedIn post texts.
    
    Args:
        company: dict with company metadata (name, domain, country)
        posts: list of raw post text strings from LinkedIn Company Scraper
    
    Returns:
        dict with extracted signals for email personalization
    """
    empty_result = {
        "recent_signals": [],
        "strategic_focus": [],
        "use_cases": [],
        "partners_mentioned": [],
        "hiring_signals": [],
        "pain_points": [],
        "email_angles": [],
        "best_hook": "",
    }

    # Build posts text block from raw post strings
    if not posts:
        posts_text = "(No posts available)"
    else:
        lines = []
        for i, post_text in enumerate(posts[:10], 1):
            # post_text is already a raw string from the scraper
            text = post_text[:300] if isinstance(post_text, str) else str(post_text)[:300]
            lines.append(f"Post {i}:\n{text}")
        posts_text = "\n\n".join(lines)

    prompt = _SIGNAL_EXTRACTION_PROMPT.format(
        company_name=company.get("name", ""),
        domain=company.get("domain", ""),
        country=company.get("country", ""),
        posts_text=posts_text,
    )

    try:
        llm = _build_llm()
        response = llm.invoke([
            SystemMessage(content="You are a B2B sales intelligence analyst. Return ONLY valid JSON."),
            HumanMessage(content=prompt),
        ])

        raw = response.content.strip()
        # Strip markdown fences if present
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1]
        if raw.endswith("```"):
            raw = raw.rsplit("```", 1)[0]
        raw = raw.strip()

        signals = json.loads(raw)

        # Validate expected keys exist
        for key in empty_result:
            if key not in signals:
                signals[key] = empty_result[key]

        print(f"   ✓ Extracted personalization signals ({len(signals.get('email_angles', []))} angles)")
        return signals

    except json.JSONDecodeError as e:
        print(f"   ⚠ LLM returned invalid JSON: {str(e)[:80]}")
        return empty_result
    except Exception as e:
        print(f"   ⚠ Personalization extraction failed: {str(e)[:120]}")
        return empty_result


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 4 & 5: Find & Enrich Contacts
# ═══════════════════════════════════════════════════════════════════════════════

def _discover_and_enrich_contacts(company: dict, max_contacts: int = 3) -> list[dict]:
    """Discover decision-maker contacts and enrich with emails."""
    if not _CONTACTS_AVAILABLE:
        print("   ⚠ Contact service not available")
        return []

    company_name = company.get("name", "")
    domain = company.get("domain", "")

    # --- Discover contacts via Tavily ---
    tavily_result = _safe_invoke(
        discover_contacts_tavily,
        {"company_name": company_name, "domain": domain},
        fallback={"contacts": []},
        label="discover_contacts_tavily",
    )
    contacts = tavily_result.get("contacts", [])
    print(f"   ✓ Discovered {len(contacts)} contacts via Tavily")
    
    # Debug: Print detailed Tavily output
    if contacts:
        print(f"\n   📋 Tavily Contact Search Results for '{company_name}':")
        for i, contact in enumerate(contacts, 1):
            print(f"      [{i}] {contact.get('name', 'N/A')}")
            print(f"          Title: {contact.get('title', 'N/A')}")
            print(f"          LinkedIn: {contact.get('linkedin_url', 'N/A')}")
            print(f"          Email: {contact.get('email', 'N/A')} (status: {contact.get('email_status', 'none')})")
            print(f"          Source: {contact.get('source', 'N/A')}")
            print()

    if not contacts:
        print(f"   ⚠ No contacts found for {company_name}")
        return []

    # --- Try Apify email extraction ---
    linkedin_urls = [
        c.get("linkedin_url") for c in contacts
        if c.get("linkedin_url") and "linkedin.com/in/" in c.get("linkedin_url", "")
    ]

    if linkedin_urls:
        try:
            enriched_result = _safe_invoke(
                extract_emails_from_linkedin,
                {"linkedin_urls": linkedin_urls, "contacts": contacts},
                fallback={"contacts": contacts, "status": "fallback"},
                label="extract_emails_from_linkedin",
            )
            contacts = enriched_result.get("contacts", contacts)
            enriched_count = enriched_result.get("enriched_count", 0)
            print(f"   ✓ Apify email enrichment: {enriched_count} emails found")
        except Exception:
            print("   ⚠ Apify email extraction not available, using pattern generation")

    # --- Generate email patterns for contacts without verified emails ---
    if domain:
        for contact in contacts:
            if contact.get("email_status") not in ("verified", "likely"):
                first = contact.get("first_name", "")
                last = contact.get("last_name", "")
                if first and last:
                    pattern_result = _safe_invoke(
                        generate_email_patterns,
                        {"first_name": first, "last_name": last, "domain": domain},
                        fallback={"patterns": [], "email_status": "none"},
                        label="generate_email_patterns",
                    )
                    if pattern_result.get("best_guess"):
                        contact["email"] = pattern_result["best_guess"]
                        contact["email_status"] = "generated"

    # --- Score and rank ---
    scored_result = _safe_invoke(
        score_contacts,
        {"contacts": contacts, "max_return": max_contacts},
        fallback={"ranked_contacts": contacts[:max_contacts]},
        label="score_contacts",
    )

    ranked = scored_result.get("ranked_contacts", contacts[:max_contacts])
    print(f"   ✓ Returning top {len(ranked)} contacts")
    return ranked


# ═══════════════════════════════════════════════════════════════════════════════
# FORMAT CONTACT FOR OUTPUT
# ═══════════════════════════════════════════════════════════════════════════════

def _format_contact(contact: dict) -> dict:
    """Normalize a contact dict to the output schema."""
    return {
        "name": contact.get("name", ""),
        "title": contact.get("title", ""),
        "email": contact.get("email", ""),
        "email_status": contact.get("email_status", "none"),
        "linkedin_url": contact.get("linkedin_url", ""),
        "source": contact.get("source", "unknown"),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN ENRICHMENT PIPELINE
# ═══════════════════════════════════════════════════════════════════════════════

def enrich_company(company: dict) -> dict:
    """
    Run the full enrichment pipeline for a single company.

    Args:
        company: dict with keys: name, domain, country, linkedin_url, classification

    Returns:
        Structured dict matching the output schema.
    """
    name = company.get("name", "Unknown")
    classification = company.get("classification", "lead")
    print(f"\n{'='*60}")
    print(f"🔍 Enriching: {name} ({classification})")
    print(f"{'='*60}")

    # Step 1: Find LinkedIn URL
    linkedin_url = _find_linkedin_url(company)

    # Step 2: Scrape posts
    posts = _scrape_posts(linkedin_url, limit=10)

    # Step 3: Extract personalization signals
    personalization = _extract_personalization(company, posts)

    # Step 4 & 5: Discover and enrich contacts
    contacts_raw = _discover_and_enrich_contacts(company, max_contacts=3)
    contacts = [_format_contact(c) for c in contacts_raw]

    # Build output
    result = {
        "company": {
            "name": name,
            "domain": company.get("domain", ""),
            "country": company.get("country", ""),
            "linkedin_url": linkedin_url,
            "classification": classification,
        },
        "personalization": personalization,
        "contacts": contacts,
    }

    print(f"   ✅ Done: {name} — {len(contacts)} contacts, "
          f"{len(personalization.get('email_angles', []))} angles")
    return result


def enrich_companies(companies: list[dict]) -> list[dict]:
    """
    Enrich a list of companies. Only processes 'lead' or 'partner' classifications.

    Args:
        companies: list of company dicts from upstream agents

    Returns:
        List of enriched company dicts matching the output schema.
    """
    results = []
    eligible = [
        c for c in companies
        if c.get("classification", "").lower() in ("lead", "partner")
    ]

    print(f"\n🚀 Agent 3: Enriching {len(eligible)}/{len(companies)} companies "
          f"(leads + partners only)")

    for i, company in enumerate(eligible, 1):
        print(f"\n[{i}/{len(eligible)}]")
        try:
            enriched = enrich_company(company)
            results.append(enriched)
        except Exception as e:
            # Absolute last-resort catch — never crash the pipeline
            print(f"   ❌ CRITICAL ERROR enriching {company.get('name', '?')}: "
                  f"{str(e)[:150]}")
            traceback.print_exc()
            results.append({
                "company": {
                    "name": company.get("name", "Unknown"),
                    "domain": company.get("domain", ""),
                    "country": company.get("country", ""),
                    "linkedin_url": company.get("linkedin_url", ""),
                    "classification": company.get("classification", ""),
                },
                "personalization": {
                    "recent_signals": [],
                    "strategic_focus": [],
                    "use_cases": [],
                    "partners_mentioned": [],
                    "hiring_signals": [],
                    "pain_points": [],
                    "email_angles": [],
                    "best_hook": "",
                },
                "contacts": [],
            })

    print(f"\n{'='*60}")
    print(f"✅ Agent 3 complete: {len(results)} companies enriched")
    print(f"{'='*60}")
    return results


# ═══════════════════════════════════════════════════════════════════════════════
# LANGGRAPH-COMPATIBLE NODE (optional integration)
# ═══════════════════════════════════════════════════════════════════════════════

def agent3_node(state: dict) -> dict:
    """
    LangGraph node entry point.

    Expects state["companies"] — a list of company dicts from upstream.
    Writes back state["enriched_companies"].
    """
    companies = state.get("companies", [])
    enriched = enrich_companies(companies)
    return {**state, "enriched_companies": enriched}


# ═══════════════════════════════════════════════════════════════════════════════
# CLI / STANDALONE TEST
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    test_companies = [
        {
            "name": "Vermeg",
            "domain": "Vermeg.com",
            "country": "France",
            "linkedin_url": "https://www.linkedin.com/company/vermeg/",
            "classification": "lead",
        },
        
    ]

    results = enrich_companies(test_companies)
    print("\n" + json.dumps(results, indent=2, ensure_ascii=False))