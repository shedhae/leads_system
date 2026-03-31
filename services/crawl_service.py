"""
services/crawler_service.py

CrawlerService — turns aggregator / directory pages into real company leads.

Flow:
    aggregator URL  →  fetch HTML  →  clean text  →  LLM extracts companies
    →  deduplicated list of company dicts

Used by CollectorAgent after search_companies() returns crawl_targets.
"""

import re
import json
import httpx
from bs4 import BeautifulSoup


# ─────────────────────────────────────────────────────────────────────────────
# HTTP config
# ─────────────────────────────────────────────────────────────────────────────

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,fr;q=0.8",
}

_TIMEOUT    = 15   # seconds
_MAX_CHARS  = 14000  # max page text sent to LLM


# ─────────────────────────────────────────────────────────────────────────────
# HTML fetcher + cleaner
# ─────────────────────────────────────────────────────────────────────────────

def _fetch_page_text(url: str) -> str:
    """
    Fetch a URL and return cleaned visible text, truncated to _MAX_CHARS.
    Returns "ERROR: <reason>" string on failure.
    """
    try:
        r = httpx.get(url, headers=_HEADERS, timeout=_TIMEOUT, follow_redirects=True)
        r.raise_for_status()

        soup = BeautifulSoup(r.text, "html.parser")

        # Remove invisible / navigation noise
        for tag in soup(["script", "style", "nav", "footer",
                          "head", "meta", "noscript", "iframe",
                          "aside", "form", "button"]):
            tag.decompose()

        text = soup.get_text(separator="\n", strip=True)

        # Collapse excessive blank lines
        text = re.sub(r"\n{3,}", "\n\n", text)

        return text[:_MAX_CHARS]

    except httpx.HTTPStatusError as e:
        return f"ERROR: HTTP {e.response.status_code} — {url}"
    except Exception as e:
        return f"ERROR: {e}"


# ─────────────────────────────────────────────────────────────────────────────
# LLM extraction prompt
# ─────────────────────────────────────────────────────────────────────────────

_EXTRACT_PROMPT = """
You are a B2B lead extractor.

Below is the raw text content scraped from a company directory or aggregator page.
Your job: extract every REAL company that is listed or mentioned on this page.

STRICT RULES:
- Only extract companies explicitly named on the page
- Each company MUST have at least a name
- Extract the company's OWN website URL if visible (not the aggregator URL)
- Do NOT invent or hallucinate companies not on the page
- Do NOT include the aggregator/directory itself as a company
- Ignore navigation links, footer links, ads, cookie notices
- If a company appears multiple times, include it only once

SOURCE PAGE URL: {url}

PAGE CONTENT:
{page_text}

Return ONLY a JSON array. Each item must follow this schema exactly:
{{
    "name"        : "Company Name",
    "website"     : "https://company.com",
    "domain"      : "company.com",
    "description" : "what they do, max 150 chars or null",
    "country"     : "country name or null",
    "industry"    : "industry or null",
    "company_size": "size signal or null",
    "linkedin_url": "https://linkedin.com/company/... or null",
    "source_url"  : "{url}"
}}

If no real companies are found on the page → return [].
JSON only. No explanation. No markdown fences.
"""


# ─────────────────────────────────────────────────────────────────────────────
# Core crawl-and-extract function
# ─────────────────────────────────────────────────────────────────────────────

def crawl_and_extract(url: str, llm) -> list[dict]:
    """
    Crawl a single aggregator URL and use the LLM to extract
    all real companies mentioned on that page.

    Args:
        url : The aggregator/directory page URL to crawl.
        llm : Any LangChain-compatible LLM instance.

    Returns:
        List of company dicts. Empty list on failure.
    """
    print(f"  🕷  Crawling: {url}")

    page_text = _fetch_page_text(url)

    if page_text.startswith("ERROR"):
        print(f"  ⚠  Fetch failed: {page_text}")
        return []

    prompt = _EXTRACT_PROMPT.format(url=url, page_text=page_text)

    try:
        response = llm.invoke(prompt)
        content  = (response.content or "").strip()

        # Strip accidental markdown fences
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()

        companies = json.loads(content)

        if isinstance(companies, list):
            # Normalize: fill domain from website if missing
            for c in companies:
                if not c.get("domain") and c.get("website"):
                    c["domain"] = (
                        c["website"]
                        .replace("https://", "")
                        .replace("http://", "")
                        .replace("www.", "")
                        .split("/")[0]
                        .strip()
                    )
            print(f"  ✅ Extracted {len(companies)} companies from {url}")
            return companies

    except json.JSONDecodeError as e:
        print(f"  ⚠  JSON parse error for {url}: {e}")
    except Exception as e:
        print(f"  ⚠  LLM extraction failed for {url}: {e}")

    return []


# ─────────────────────────────────────────────────────────────────────────────
# CrawlerService
# ─────────────────────────────────────────────────────────────────────────────

class CrawlerService:
    """
    Given a list of crawl_targets (from search_companies tool),
    fetches each page and uses the LLM to extract real companies.

    Usage:
        from services.crawler_service import crawler_service

        crawled = crawler_service.extract_from_aggregators(crawl_targets, llm)
    """

    def extract_from_aggregators(
        self,
        crawl_targets: list[dict],
        llm,
        max_pages: int = 10,
    ) -> list[dict]:
        """
        Crawl each aggregator URL and extract real companies.

        Args:
            crawl_targets : list of dicts with at least {"url": "..."}
                            (as returned by search_companies crawl_targets)
            llm           : LangChain-compatible LLM instance
            max_pages     : safety cap — crawl at most this many pages

        Returns:
            Flat deduplicated list of company dicts.
        """
        all_companies : list[dict] = []
        seen_names    : set[str]   = set()
        seen_domains  : set[str]   = set()

        targets = crawl_targets[:max_pages]
        print(f"\n🕷  CrawlerService: crawling {len(targets)} aggregator pages...")

        for target in targets:
            url = target.get("url") or target.get("source_url", "")
            if not url:
                continue

            companies = crawl_and_extract(url, llm)

            for c in companies:
                name   = (c.get("name") or "").strip()
                domain = (c.get("domain") or "").strip().lower()

                # Deduplicate by domain first, then by name
                if domain and domain in seen_domains:
                    continue
                if not domain and name.lower() in seen_names:
                    continue

                if domain:
                    seen_domains.add(domain)
                if name:
                    seen_names.add(name.lower())

                all_companies.append(c)

        print(f"✅ CrawlerService: {len(all_companies)} unique companies extracted\n")
        return all_companies


crawler_service = CrawlerService()


# ─────────────────────────────────────────────────────────────────────────────
# Smoke test
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    from langchain_google_genai import ChatGoogleGenerativeAI
    import os

    llm = ChatGoogleGenerativeAI(
        model="gemini-2.0-flash",
        google_api_key=os.getenv("GOOGLE_API_KEY"),
        temperature=0,
    )

    test_targets = [
        {"url": "https://www.sortlist.com/s/crm/tunisia-tn"},
        {"url": "https://www.odoo.com/partners/grade/ready-3/country/tunisia-212"},
    ]

    companies = crawler_service.extract_from_aggregators(test_targets, llm)

    print(f"\nTotal extracted: {len(companies)}\n")
    for i, c in enumerate(companies, 1):
        print(f"[{i}] {c.get('name', 'Unknown')}")
        print(f"     website : {c.get('website')}")
        print(f"     domain  : {c.get('domain')}")
        print(f"     industry: {c.get('industry')}")
        print(f"     country : {c.get('country')}")
        print(f"     desc    : {(c.get('description') or '')[:80]}...")
        print()