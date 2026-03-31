"""
services/crawl_service.py  — v4

Fixes from v3 forensic analysis:

RC-4 FIX: Post-extraction validation — if a company's website/domain
  matches the SOURCE page's domain (the aggregator), it means the LLM
  couldn't find the company's actual website and filled with the aggregator URL.
  We null out those fields rather than store wrong data.
  Example: Enda Tamweel website=temenos.com → set to null.

RC-6 FIX: Playwright unavailability → skip JS-heavy domains from queue.
  If Playwright is not installed, we detect JS-heavy domains BEFORE crawling
  and remove them from the targets list. This frees crawl budget for
  httpx-compatible pages (Temenos partner pages, Odoo partner pages, etc.)
  instead of burning 6/10 slots on guaranteed 403s from sortlist.

ALSO: /press_release/ and /success-story/ URL paths now detected early
  and handled specially — these Temenos pages mention real Tunisian companies
  as CUSTOMERS. The extraction prompt explicitly says to extract the CUSTOMER
  company (the bank or fintech using Temenos) as a lead, not Temenos itself.
"""

from __future__ import annotations

import re
import json
import time
from typing import Optional

import httpx
from bs4 import BeautifulSoup

try:
    from playwright.sync_api import sync_playwright
    _PLAYWRIGHT_AVAILABLE = True
except ImportError:
    _PLAYWRIGHT_AVAILABLE = False


# ─────────────────────────────────────────────────────────────────────────────
# Config
# ─────────────────────────────────────────────────────────────────────────────

_HEADERS = {
    "User-Agent"     : (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept"         : "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,fr;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection"     : "keep-alive",
}

_TIMEOUT_HTTPX      = 20
_TIMEOUT_PLAYWRIGHT = 25
_CHUNK_SIZE         = 5500
_CHUNK_OVERLAP      = 400
_MAX_CHUNKS         = 6

# JS-SPA domains that REQUIRE Playwright
_JS_HEAVY_DOMAINS: set[str] = {
    "clutch.co", "sortlist.com", "g2.com", "capterra.com",
    "goodfirms.co", "designrush.com", "techbehemoths.com",
    "wellfound.com", "angellist.com",
    "startuplist.africa", "magnitt.com",
}


# ─────────────────────────────────────────────────────────────────────────────
# Playwright availability check at startup
# ─────────────────────────────────────────────────────────────────────────────

def _get_apex(url: str) -> str:
    url = re.sub(r"https?://", "", url or "").lower()
    host  = url.split("/")[0].split(":")[0].replace("www.", "")
    parts = host.split(".")
    second_level = {"co.uk", "co.tn", "com.tn", "org.tn", "co.za", "com.au"}
    if len(parts) >= 3 and ".".join(parts[-2:]) in second_level:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _needs_playwright(url: str) -> bool:
    return _get_apex(url) in _JS_HEAVY_DOMAINS


# ─────────────────────────────────────────────────────────────────────────────
# Fetchers
# ─────────────────────────────────────────────────────────────────────────────

def _clean_html(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "head",
                      "noscript", "iframe", "aside", "form", "button", "svg"]):
        tag.decompose()
    text = soup.get_text(separator="\n", strip=True)
    return re.sub(r"\n{3,}", "\n\n", text)


def _fetch_httpx(url: str) -> tuple[str, str]:
    try:
        r = httpx.get(url, headers=_HEADERS, timeout=_TIMEOUT_HTTPX, follow_redirects=True)
        r.raise_for_status()
        return _clean_html(r.text), "ok"
    except httpx.HTTPStatusError as e:
        return "", f"error: HTTP {e.response.status_code}"
    except Exception as e:
        return "", f"error: {e}"


def _fetch_playwright(url: str) -> tuple[str, str]:
    if not _PLAYWRIGHT_AVAILABLE:
        return "", "error: Playwright not installed"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            ctx     = browser.new_context(user_agent=_HEADERS["User-Agent"], locale="en-US")
            page    = ctx.new_page()
            page.goto(url, timeout=_TIMEOUT_PLAYWRIGHT * 1000, wait_until="domcontentloaded")
            time.sleep(2.5)
            html = page.content()
            browser.close()
            return _clean_html(html), "ok"
    except Exception as e:
        return "", f"error: Playwright — {e}"


def _fetch_page(url: str) -> tuple[str, str]:
    if _needs_playwright(url):
        return _fetch_playwright(url)
    return _fetch_httpx(url)


# ─────────────────────────────────────────────────────────────────────────────
# Chunking
# ─────────────────────────────────────────────────────────────────────────────

def _chunk_text(text: str) -> list[str]:
    chunks, start = [], 0
    while start < len(text):
        end = start + _CHUNK_SIZE
        chunks.append(text[start:end])
        if end >= len(text) or len(chunks) >= _MAX_CHUNKS:
            break
        start = end - _CHUNK_OVERLAP
    return chunks


# ─────────────────────────────────────────────────────────────────────────────
# LLM extraction prompt — differentiate between directory pages and press releases
# ─────────────────────────────────────────────────────────────────────────────

_EXTRACT_PROMPT_DIRECTORY = """
You extract SOFTWARE / IT SERVICES companies from a company directory or aggregator page.

ICP CONTEXT (prioritise companies matching this):
{icp_hint}

SOURCE URL: {url}

EXTRACT: Software companies, SaaS vendors, IT services firms, fintech platforms,
  system integrators, digital agencies with a real product/service.

DO NOT EXTRACT:
- Investors, VC funds, accelerators, incubators
- Banks / financial institutions that are CUSTOMERS (not software vendors)
- The directory/aggregator site itself
- News publications, research firms, media companies
- Government agencies, international organisations
- Consulting firms without their own software product
- Companies with no website AND no description

RULES:
- Each company needs a name AND at least one of: website, domain, or description
- Extract the company's OWN website — NOT the aggregator/directory URL
- Do NOT hallucinate companies not visible in this text

PAGE TEXT:
{page_text}

Return ONLY a JSON array. Schema:
[{{
  "name"        : "Company Name",
  "website"     : "https://company.com or null",
  "domain"      : "company.com or null",
  "description" : "what they sell/do, max 120 chars or null",
  "country"     : "country or null",
  "industry"    : "industry or null",
  "company_size": "size signal or null",
  "linkedin_url": "https://linkedin.com/company/... or null",
  "source_url"  : "{url}"
}}]
Return [] if nothing qualifies. JSON only. No markdown.
"""

_EXTRACT_PROMPT_PRESS_RELEASE = """
You extract B2B leads from a vendor press release or success story page.

ICP CONTEXT: {icp_hint}
SOURCE URL: {url}

This page is from a major software vendor's website and describes how one of their
CLIENTS (a bank, fintech, or company) is using their platform.

YOUR TASK: Extract the CLIENT COMPANY (the one using the software) as a B2B lead.
The client company is a POTENTIAL CUSTOMER for our product.

ALSO EXTRACT: Any implementation partners, consulting firms, or IT services
companies mentioned as working on this deployment.

DO NOT EXTRACT: The vendor itself (e.g. Temenos, Finastra, Mambu, SAP, Oracle).

For each extracted company, include whatever details are visible:
- Their name, their own website (NOT the vendor's URL), country, industry, size
- Any recent news signal (the fact they're implementing new banking software IS a buying signal)

PAGE TEXT:
{page_text}

Return ONLY a JSON array:
[{{
  "name"        : "Client Company Name",
  "website"     : "https://company.com or null",
  "domain"      : "company.com or null",
  "description" : "what they do, max 120 chars or null",
  "country"     : "country or null",
  "industry"    : "industry or null",
  "company_size": "size signal or null",
  "linkedin_url": null,
  "recent_news" : "implementing [vendor] core banking system",
  "source_url"  : "{url}"
}}]
Return [] if no client company is clearly named. JSON only.
"""


def _is_press_release_url(url: str) -> bool:
    """True for vendor press release / success story pages."""
    patterns = ["/press_release/", "/success-story/", "/success_story/",
                "/case-study/", "/case_study/", "/customer-story/"]
    return any(p in url.lower() for p in patterns)


def _select_prompt(url: str) -> str:
    if _is_press_release_url(url):
        return _EXTRACT_PROMPT_PRESS_RELEASE
    return _EXTRACT_PROMPT_DIRECTORY


def _normalize_domain(s: str) -> str:
    return re.sub(r"https?://", "", (s or "").strip().lower()).replace("www.", "").split("/")[0]


def _normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _has_enough_data(company: dict) -> bool:
    return sum(1 for f in ["website", "domain", "description", "linkedin_url"]
               if company.get(f)) >= 1


def _fix_wrong_website(company: dict, source_url: str) -> dict:
    """
    RC-4 fix: If website or domain equals the aggregator/source domain,
    the LLM couldn't find the real website and hallucinated the source.
    Null those fields to avoid storing bad data.
    """
    source_apex = _get_apex(source_url)
    for field in ["website", "domain"]:
        val = company.get(field) or ""
        if val:
            val_apex = _get_apex(val)
            if val_apex == source_apex:
                company[field] = None
    return company


def _extract_from_chunk(chunk: str, url: str, llm, icp_hint: str) -> list[dict]:
    prompt_template = _select_prompt(url)
    prompt = prompt_template.format(url=url, page_text=chunk, icp_hint=icp_hint)
    try:
        response = llm.invoke(prompt)
        content  = (response.content or "").strip()
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()
        parsed = json.loads(content)
        if isinstance(parsed, list):
            for c in parsed:
                if not c.get("domain") and c.get("website"):
                    c["domain"] = _normalize_domain(c["website"])
            return parsed
        return []
    except json.JSONDecodeError:
        return []
    except Exception as e:
        print(f"  ⚠  LLM error: {e}")
        return []


def crawl_and_extract(url: str, llm, icp_hint: str = "") -> list[dict]:
    print(f"  🕷  Crawling: {url}")

    page_text, status = _fetch_page(url)
    if not page_text:
        print(f"  ⚠  Fetch failed [{status}]: {url}")
        return []

    page_type = "press-release" if _is_press_release_url(url) else "directory"
    print(f"  📄 {len(page_text):,} chars | type: {page_type}")
    chunks = _chunk_text(page_text)
    print(f"  🔪 {len(chunks)} chunk(s)")

    page_companies : list[dict] = []
    seen_names     : set[str]   = set()
    seen_domains   : set[str]   = set()

    for i, chunk in enumerate(chunks, 1):
        raw = _extract_from_chunk(chunk, url, llm, icp_hint)
        added = 0
        for c in raw:
            if not c.get("name") or not _has_enough_data(c):
                continue
            # Fix wrong website field (RC-4)
            c = _fix_wrong_website(c, url)

            norm_name   = _normalize_name(c.get("name", ""))
            norm_domain = _normalize_domain(c.get("domain") or c.get("website") or "")

            if norm_domain and norm_domain in seen_domains:
                continue
            if not norm_domain and norm_name in seen_names:
                continue
            if norm_domain:
                seen_domains.add(norm_domain)
            if norm_name:
                seen_names.add(norm_name)

            page_companies.append(c)
            added += 1

        print(f"    Chunk {i}/{len(chunks)}: +{added} (total: {len(page_companies)})")

    print(f"  ✅ {len(page_companies)} qualifying companies from {url}")
    return page_companies


# ─────────────────────────────────────────────────────────────────────────────
# CrawlerService
# ─────────────────────────────────────────────────────────────────────────────

class CrawlerService:

    def _filter_targets_by_playwright_availability(
        self, targets: list[dict]
    ) -> list[dict]:
        """
        RC-6 fix: If Playwright is not installed, remove JS-heavy domains
        from the crawl queue rather than burning slots on guaranteed 403s.
        httpx-compatible pages (Temenos, Odoo, Finastra partner pages) are kept.
        """
        if _PLAYWRIGHT_AVAILABLE:
            return targets  # Playwright available → keep all

        filtered = []
        skipped  = 0
        for t in targets:
            url = t.get("url", "")
            if _needs_playwright(url):
                skipped += 1
            else:
                filtered.append(t)

        if skipped:
            print(f"  ⚠  Playwright not installed → skipped {skipped} JS-heavy pages")
            print(f"     Install with: pip install playwright && playwright install chromium")
        return filtered

    def extract_from_aggregators(
        self,
        crawl_targets : list[dict],
        llm,
        max_pages     : int = 10,
        icp_hint      : str = "",
    ) -> list[dict]:
        all_companies : list[dict] = []
        seen_names    : set[str]   = set()
        seen_domains  : set[str]   = set()

        # RC-6: Remove JS-heavy targets if Playwright unavailable
        eligible = self._filter_targets_by_playwright_availability(crawl_targets)
        targets  = eligible[:max_pages]

        print(f"\n🕷  CrawlerService: {len(targets)} page(s) | ICP: {icp_hint or '(none)'}")

        for target in targets:
            url = target.get("url") or target.get("source_url", "")
            if not url:
                continue

            companies = crawl_and_extract(url, llm, icp_hint=icp_hint)

            for c in companies:
                norm_name   = _normalize_name(c.get("name", ""))
                norm_domain = _normalize_domain(c.get("domain") or c.get("website") or "")

                if norm_domain and norm_domain in seen_domains:
                    continue
                if not norm_domain and norm_name in seen_names:
                    continue
                if norm_domain:
                    seen_domains.add(norm_domain)
                if norm_name:
                    seen_names.add(norm_name)

                all_companies.append(c)

        print(f"\n✅ CrawlerService done: {len(all_companies)} unique qualifying companies\n")
        return all_companies


crawler_service = CrawlerService()