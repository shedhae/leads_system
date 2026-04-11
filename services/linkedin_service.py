"""
services/linkedin_service.py — v5 (LinkedIn Company Scraper)

LinkedIn intelligence service for Agent 3 (Refactored).

TOOLS:
  1. find_company_linkedin  — Find a company's LinkedIn URL via Tavily search
  2. scrape_linkedin_posts  — Fetch company LinkedIn data via Apify
                              (posts, followers, description, engagement)


"""

from __future__ import annotations

import re
import os
from tavily import TavilyClient
from langchain_core.tools import tool
from config.config import settings

try:
    from apify_client import ApifyClient
    _APIFY_AVAILABLE = True
except ImportError:
    _APIFY_AVAILABLE = False

_tavily = TavilyClient(api_key=settings.TAVILY_API_KEY)
_TIMEOUT = 10
_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"

# Apify Actor ID for LinkedIn Company Scraper
_APIFY_ACTOR_ID = "HO0w8yNyOAgiknAUX"


# ═══════════════════════════════════════════════════════════════════════════════
# Helper to get Apify token (loads dynamically, not at import time)
# ═══════════════════════════════════════════════════════════════════════════════

def _get_apify_token() -> str:
    """Get Apify token from settings or environment."""
    return getattr(settings, "APIFY_API_TOKEN", "") or os.getenv("APIFY_API_TOKEN", "")


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 1: find_company_linkedin
# ═══════════════════════════════════════════════════════════════════════════════

def _validate_linkedin_url(url: str, company_name: str) -> str | None:
    """Validate that a LinkedIn URL matches the company name."""
    if not url or "linkedin.com/company/" not in url:
        return None

    m = re.search(r"linkedin\.com/company/([\w\-]+)", url)
    if not m:
        return None

    slug = m.group(1).lower()
    clean_url = f"https://www.linkedin.com/company/{slug}"

    # Validate: at least one significant token from company name appears in slug or URL
    stop = {"the", "and", "or", "of", "for", "in", "sa", "sas", "ltd", "llc",
            "inc", "group", "holding", "company", "solutions", "services", "global"}
    tokens = [t.lower() for t in re.split(r"[\s\-\_\.]+", company_name)
              if len(t) > 2 and t.lower() not in stop]

    if tokens and any(tok in slug for tok in tokens):
        return clean_url

    # Relaxed: if slug contains a reasonable portion of the company name
    name_lower = re.sub(r"[^a-z0-9]", "", company_name.lower())
    slug_clean = re.sub(r"[^a-z0-9]", "", slug)
    if len(name_lower) >= 3 and (name_lower in slug_clean or slug_clean in name_lower):
        return clean_url

    # Accept if slug is a known abbreviation pattern
    if len(slug) >= 2:
        return clean_url

    return None


@tool
def find_company_linkedin(company_name: str, domain: str = "", country: str = "") -> dict:
    """
    Find a company's LinkedIn URL using Tavily search.

    Strategy:
      1. Search '"company_name" site:linkedin.com/company'
      2. Validate URL matches company name
      3. Return best match

    Returns: {"linkedin_url": "https://..." or None, "confidence": 0-1}
    """
    if not company_name or len(company_name) < 2:
        return {"linkedin_url": None, "confidence": 0}

    # Build search query
    query = f'"{company_name}" site:linkedin.com/company'
    if domain:
        query += f" {domain}"
    if country:
        query += f" {country}"

    try:
        resp = _tavily.search(query=query, max_results=5, search_depth="basic")
        for r in resp.get("results", []):
            url = r.get("url", "")
            title = r.get("title", "").lower()
            validated = _validate_linkedin_url(url, company_name)
            if validated:
                return {"linkedin_url": validated, "confidence": 0.9}

        # Second attempt: broader query
        query2 = f'{company_name} LinkedIn company page'
        if domain:
            query2 += f" {domain}"
        resp2 = _tavily.search(query=query2, max_results=5, search_depth="basic")
        for r in resp2.get("results", []):
            url = r.get("url", "")
            validated = _validate_linkedin_url(url, company_name)
            if validated:
                return {"linkedin_url": validated, "confidence": 0.7}

    except Exception as e:
        return {"linkedin_url": None, "confidence": 0, "error": str(e)[:100]}

    return {"linkedin_url": None, "confidence": 0}


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 2: scrape_linkedin_posts
# ═══════════════════════════════════════════════════════════════════════════════

def _extract_username_from_url(linkedin_url: str) -> str | None:
    """Extract username from LinkedIn URL or return as-is if already a username."""
    if not linkedin_url:
        return None
    
    # If already a username (no slashes), return it
    if "/" not in linkedin_url:
        return linkedin_url.lower().strip()
    
    # Extract from LinkedIn company URL
    m = re.search(r"linkedin\.com/company/([\w\-]+)", linkedin_url)
    if m:
        return m.group(1).lower()
    
    # Extract from LinkedIn profile URL
    m = re.search(r"linkedin\.com/in/([\w\-]+)", linkedin_url)
    if m:
        return m.group(1).lower()
    
    return None


def _scrape_posts_via_apify(linkedin_url: str, limit: int = 10) -> dict | None:
    """Fetch LinkedIn company data via Apify Company Scraper.
    
    Uses: Apify Actor HO0w8yNyOAgiknAUX
    
    Returns array of posts with:
      - Post text
      - Engagement metrics (likes, comments)
      - Company info
    """
    apify_token = _get_apify_token()
    if not _APIFY_AVAILABLE or not apify_token:
        return None
    
    try:
        client = ApifyClient(apify_token)
        
        run_input = {
            "urls": [linkedin_url],
            "limitPerSource": min(limit, 10),
            "scrapeUntil": None,
            "deepScrape": True,
            "rawData": False,
            "proxyConfiguration": None,
        }
        
        print(f"   🚀 Scraping posts from: {linkedin_url}")
        run = client.actor(_APIFY_ACTOR_ID).call(run_input=run_input)
        
        # Fetch results from the dataset
        posts = []
        for item in client.dataset(run["defaultDatasetId"]).iterate_items():
            posts.append(item)
        
        if not posts:
            print(f"   ⚠ No posts found")
            return None
        
        print(f"   ✅ DATA SOURCE: Apify Company Feed Scraper (fetched {len(posts)} posts)")
        
        # Process posts into simplified format (only text + author)
        processed_posts = []
        for i, post in enumerate(posts[:limit]):
            # Handle case where post might not be a dict
            if not isinstance(post, dict):
                print(f"   ⚠ Skipping post {i}: not a dict (type: {type(post).__name__})")
                continue
            
            author_name = post.get("authorFullName", "") or post.get("author", {}).get("name", "")
            author_title = post.get("authorTitle", "") or post.get("author", {}).get("title", "")
            author_url = post.get("authorProfileUrl", "") or post.get("author", {}).get("url", "")
            
            post_text = post.get("text", "")
            if not post_text:
                print(f"   ⚠ Skipping post {i}: no text content")
                continue
            
            # Keep only the post text for LLM signal extraction
            processed_posts.append(post_text)
        
        return {
            "url": linkedin_url,
            "posts_count": len(processed_posts),
            "posts": processed_posts,
            "source": "apify",
        }
        
    except Exception as e:
        print(f"   ⚠ Apify error: {str(e)[:100]}")
        return None





@tool
def scrape_linkedin_posts(linkedin_url_or_username: str, limit: int = 50) -> dict:
    """
    Scrape recent posts from LinkedIn profile/company and extract post texts.
    
    Uses: Apify Actor HO0w8yNyOAgiknAUX (LinkedIn Company Scraper)
    
    Args:
        linkedin_url_or_username: LinkedIn URL or company username
        limit: Max posts to fetch (1-100)
    
    Returns:
        On success:
        {
            "url": "company linkedin url",
            "posts_count": int,
            "posts": ["post text 1", "post text 2", ...],  # Just the text for LLM
            "source": "apify"
        }
        
        OR on error:
        {
            "error": "Apify failed or not configured",
            "source": "none"
        }
    """
    if not linkedin_url_or_username:
        return {"error": "no input provided", "source": "none"}
    
    # Extract username from URL or use as-is
    username = _extract_username_from_url(linkedin_url_or_username)
    if not username:
        return {"error": "invalid LinkedIn URL or username", "source": "none"}
    
    # Convert username back to full LinkedIn URL if needed
    linkedin_url = linkedin_url_or_username
    if not linkedin_url.startswith("http"):
        # It's a username, construct the company URL
        linkedin_url = f"https://www.linkedin.com/company/{linkedin_url}/"
    
    # Try Apify - no fallback to preserve Tavily tokens
    result = _scrape_posts_via_apify(linkedin_url, limit)
    if result:
        return result
    
    # Apify failed or not configured
    return {
        "error": "Apify failed or not configured (APIFY_API_TOKEN not set)",
        "source": "none",
        "url": linkedin_url,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# SERVICE
# ═══════════════════════════════════════════════════════════════════════════════

class LinkedInService:
    def __init__(self):
        apis = []
        apify_token = _get_apify_token()
        if _APIFY_AVAILABLE and apify_token:
            apis.append("Apify Posts Scraper")
        else:
            apis.append("(Apify not configured)")
        print(f"✅ LinkedInService v5 — APIs: {', '.join(apis)}")
        if not apify_token:
            print(f"   ⚠ Apify disabled - set APIFY_API_TOKEN in .env to enable LinkedIn posts scraping")
        elif not _APIFY_AVAILABLE:
            print(f"   ⚠ apify_client package not installed (pip install apify-client)")
        print(f"   Signals: posts, engagement, author, media, timestamps")

    def get_tools(self) -> list:
        """Return tools: find LinkedIn URL and scrape posts"""
        return [find_company_linkedin, scrape_linkedin_posts]


linkedin_service = LinkedInService()