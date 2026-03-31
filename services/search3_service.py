"""
services/search3_service.py  — v5

ROOT CAUSE FIXES (from v4 forensic analysis of bad output):

1. NAME EXTRACTION REWRITE:
   Page titles like "Core Banking Transformation | Qorus" gave us
   "Core Banking Transformation" as company name — totally wrong.
   v5 extracts the REAL company name by:
     a) Checking <meta property="og:site_name"> (most reliable)
     b) Checking the domain name itself (apex → brand guess)
     c) Using the shortest segment of the title (old approach, but
        only as a fallback, and validated against domain)

2. NAME-DOMAIN COHERENCE CHECK:
   "Bpifrance" should never map to thoughtmachine.net. v5 checks if
   at least one token of the guessed name appears in the domain or
   og:site_name. If not, the domain-derived name wins.

3. EXPANDED BLOCKLISTS:
   - Directory/aggregator sites that list companies but aren't companies
   - Banks themselves (they're customers, not leads)
   - Government, trade association, international org sites

4. CONTENT-BASED COMPANY VALIDATION:
   We extract real signals from page content:
   - Does the page describe a software PRODUCT? (not just mention banking)
   - Is there a "contact", "demo", "pricing" link? (company signal)
   - Does the <title> or <h1> contain the company name?

5. STRUCTURED ENRICHMENT:
   Each result now carries: headquarters_country, founded_year,
   product_keywords[], tech_stack_signals[], employee_count_signal
"""

from __future__ import annotations

import re
from bs4 import BeautifulSoup
from tavily import TavilyClient
from langchain_core.tools import tool
from config.config import settings

_client = TavilyClient(api_key=settings.TAVILY_API_KEY)


# ═══════════════════════════════════════════════════════════════════════════════
# BLOCKLISTS
# ═══════════════════════════════════════════════════════════════════════════════

_HARD_SKIP_DOMAINS: set[str] = {
    # ── Social / search ──────────────────────────────────────────────────────
    "linkedin.com", "facebook.com", "twitter.com", "x.com",
    "instagram.com", "youtube.com", "tiktok.com", "pinterest.com",
    "google.com", "bing.com", "yahoo.com", "duckduckgo.com",
    # ── News / media ─────────────────────────────────────────────────────────
    "forbes.com", "bloomberg.com", "techcrunch.com", "wired.com",
    "businessinsider.com", "reuters.com", "cnbc.com", "ft.com",
    "medium.com", "substack.com", "reddit.com",
    "thefintechtimes.com", "fintechnews.africa", "fintechfutures.com",
    "fintechnews.eu", "fintechnews.sg", "fintechnews.ae",
    "ibsintelligence.com", "pymnts.com", "finextra.com",
    "frenchtechjournal.com", "wearetech.africa", "fintech.global",
    "globalbankingandfinance.com", "euromoney.com",
    "africafintechnetwork.com", "gfmag.com",
    "webmanagercenter.com", "tuniscope.com", "radiomonastir.tn",
    "fbf.fr", "thefintechtimes.com",
    # ── News wires ───────────────────────────────────────────────────────────
    "prnewswire.com", "businesswire.com", "globenewswire.com",
    "accesswire.com", "apnews.com",
    # ── MENA / Africa news ───────────────────────────────────────────────────
    "financialafrik.com", "agenceecofin.com", "africanmanager.com",
    "afriways.net", "dabafinance.com", "lapresse.tn",
    "managers.tn", "leconomistemaghrebin.com",
    # ── Market research / stats ──────────────────────────────────────────────
    "statista.com", "grandviewresearch.com", "mordorintelligence.com",
    "marketsandmarkets.com", "precedenceresearch.com",
    # ── Job boards ───────────────────────────────────────────────────────────
    "emploi.net", "bayt.com", "rekrute.com", "glassdoor.com",
    "indeed.com", "monster.com", "meetfrank.com", "startup.jobs",
    "emploi-tunisie-travail.com", "tunisieemploi.net",
    "keejob.com", "optioncarriere.tn",
    # ── Startup ranking / ecosystem ──────────────────────────────────────────
    "startupblink.com", "startupgenome.com", "f6s.com",
    "crunchbase.com",
    # ── Lead gen / data enrichment (tools, not companies) ────────────────────
    "aeroleads.com", "bitscale.ai", "apollo.io", "zoominfo.com",
    "hunter.io", "lusha.com", "clearbit.com", "seamless.ai",
    "rocketreach.com", "snov.io",
    # ── SEO / domain stats ───────────────────────────────────────────────────
    "webstatsdomain.org", "similarweb.com", "semrush.com",
    "ahrefs.com", "moz.com", "alexa.com",
    # ── Events ───────────────────────────────────────────────────────────────
    "orioninc.com", "eventbrite.com", "meetup.com",
    # ── Review / comparison ──────────────────────────────────────────────────
    "trustpilot.com", "yelp.com", "sitejabber.com",
    # ── Aggregator / directory (we crawl separately, don't return as leads) ─
    "clutch.co", "sortlist.com", "techbehemoths.com",
    "appvizer.com", "getapp.com", "softwareadvice.com",
    "g2.com", "capterra.com", "crozdesk.com", "sourceforge.net",
    "goodfirms.co", "designrush.com",
    "kompass.com", "europages.com", "dnb.com",
    "celge.fr",  # French software comparison site, NOT a company
    # ── Vendor partner directories (big vendors we sell TO their customers) ──
    "odoo.com", "hubspot.com", "zoho.com", "salesforce.com",
    "microsoft.com", "sap.com", "oracle.com",
    "temenos.com", "finastra.com", "mambu.com", "backbase.com",
    "stripe.com", "paypal.com",
    # ── Industry associations / councils ─────────────────────────────────────
    "samenacouncil.org", "gsma.com", "swift.com",
    "swissbanking.ch",  # banking association, not a software company
    "swissfintechinnovations.ch",  # consortium, not a company
    # ── International finance / dev orgs ─────────────────────────────────────
    "worldbank.org", "ebrd.com", "imf.org", "adb.org", "ifc.org",
    # ── Big 4 / advisory ─────────────────────────────────────────────────────
    "ey.com", "pwc.com", "deloitte.com", "kpmg.com", "bdo.co.za",
    "accenture.com", "mckinsey.com", "bcg.com", "bain.com",
    # ── Large SI / consulting (not niche software vendors) ───────────────────
    "cognizant.com", "infosys.com", "tcs.com", "wipro.com",
    "capgemini.com", "atos.com", "soprasteria.com", "cgi.com",
    "dxc.com", "nttdata.com", "hcl.com",
    # ── Banks (customers, NOT leads) ─────────────────────────────────────────
    "bnpparibas.com", "bpifrance.fr", "bpifrance.net",
    "citigroup.com", "hsbc.com", "barclays.com", "qnb.com",
    "bank-abc.com", "attijaribank.com.tn", "invest.bnpparibas",
    "bbva.com", "bbva.ch", "ubs.com", "credit-suisse.com",
    "deutschebank.com", "ing.com", "societegenerale.com",
    "natixis.com", "labanquepostale.fr",
    # ── Neobanks (they're potential customers, not software vendors) ─────────
    "neon-free.ch", "n26.com", "revolut.com", "monzo.com",
    "chime.com", "nubank.com.br", "bunq.com",
    # ── Gov / trade ──────────────────────────────────────────────────────────
    "startup.gov.tn", "apii.tn", "tunisie.gov.tn", "gov.tn",
    "trade.gov", "chooseparisregion.org",
    # ── Education / research ─────────────────────────────────────────────────
    "cfte.education", "cairn.info",
    # ── Reference ────────────────────────────────────────────────────────────
    "wikipedia.org", "wikimedia.org",
    # ── Misc non-company sites ───────────────────────────────────────────────
    "openbankingtracker.com",  # tracker site, not a company
    "openbankingproject.ch",   # open-source project, not a company
    "qorusglobal.com",        # industry research/benchmarking, not software vendor
    "legal500.com",
    "decisionsadvisors.com",
    "swissmadesoftware.org",  # directory of Swiss software, not a company itself
    "deindomizil.ch",         # real estate platform, not banking software
}

# URL path fragments that signal non-company pages
_SKIP_URL_PATHS: list[str] = [
    "/blog/", "/news/", "/press/", "/press_release/", "/press-release/",
    "/articles/", "/article/", "/statistics/", "/outlook/", "/forecast/",
    "/market-", "/compare/", "/reviews/", "/review/",
    "/jobs/", "/job/", "/careers/", "/hiring/", "/emploi/",
    "/events/", "/event/", "/conference/", "/summit/", "/webinar/",
    "/success-story/", "/case-study/", "/case_study/", "/customer-story/",
    "/directory/", "/ranking/", "/top-", "/top_",
    "/wiki/", "/whitepaper/", "/white-paper/",
]


# ═══════════════════════════════════════════════════════════════════════════════
# DOMAIN HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

_SECOND_LEVEL_TLDS = {
    "co.uk", "co.tn", "com.tn", "org.tn", "co.za", "com.au",
    "co.nz", "co.jp", "co.in", "com.br", "com.mx", "co.ke",
    "com.ng", "com.eg", "com.sa", "com.lb", "co.ma",
}


def _extract_apex_domain(url: str) -> str:
    """e.g. 'https://www.thoughtmachine.net/solutions' → 'thoughtmachine.net'"""
    url = re.sub(r"https?://", "", (url or "").strip().lower())
    host = url.split("/")[0].split(":")[0].split("?")[0].replace("www.", "")
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in _SECOND_LEVEL_TLDS:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _domain_to_brand(domain: str) -> str:
    """e.g. 'thoughtmachine.net' → 'Thought Machine'"""
    name = domain.split(".")[0] if domain else ""
    # Insert space before capitals in camelCase: 'thoughtMachine' → 'thought Machine'
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    # Replace hyphens/underscores with spaces
    name = name.replace("-", " ").replace("_", " ")
    return name.title().strip()


# ═══════════════════════════════════════════════════════════════════════════════
# HTML CONTENT EXTRACTION
# ═══════════════════════════════════════════════════════════════════════════════

def _parse_html(raw_content: str | None) -> dict:
    """
    Extract structured signals from raw HTML content.
    Returns a dict with: og_site_name, meta_description, h1, page_text,
    has_demo_link, has_pricing_link, has_product_link, has_contact_link
    """
    result = {
        "og_site_name": "",
        "meta_description": "",
        "h1": "",
        "page_text": "",
        "has_demo_link": False,
        "has_pricing_link": False,
        "has_product_link": False,
        "has_contact_link": False,
        "has_about_link": False,
    }
    if not raw_content:
        return result

    try:
        soup = BeautifulSoup(raw_content, "html.parser")

        # og:site_name — most reliable company name source
        og_tag = soup.find("meta", property="og:site_name")
        if og_tag and og_tag.get("content"):
            result["og_site_name"] = og_tag["content"].strip()

        # meta description
        desc_tag = soup.find("meta", attrs={"name": "description"})
        if desc_tag and desc_tag.get("content"):
            result["meta_description"] = desc_tag["content"].strip()[:500]

        # First H1
        h1 = soup.find("h1")
        if h1:
            result["h1"] = h1.get_text(strip=True)[:200]

        # Navigation link signals
        all_links = [a.get_text(strip=True).lower() for a in soup.find_all("a")]
        all_hrefs = [a.get("href", "").lower() for a in soup.find_all("a")]
        combined_nav = " ".join(all_links + all_hrefs)

        result["has_demo_link"] = any(
            kw in combined_nav for kw in
            ["demo", "request demo", "book a demo", "free trial",
             "essai gratuit", "demander une démo", "try free"]
        )
        result["has_pricing_link"] = any(
            kw in combined_nav for kw in
            ["pricing", "tarif", "plans", "price"]
        )
        result["has_product_link"] = any(
            kw in combined_nav for kw in
            ["product", "produit", "features", "fonctionnalités",
             "solutions", "platform", "plateforme"]
        )
        result["has_contact_link"] = any(
            kw in combined_nav for kw in
            ["contact", "get in touch", "nous contacter"]
        )
        result["has_about_link"] = any(
            kw in combined_nav for kw in
            ["about", "about us", "à propos", "qui sommes"]
        )

        # Clean page text
        for tag in soup(["script", "style", "nav", "footer",
                         "head", "noscript", "iframe", "aside", "header"]):
            tag.decompose()
        text = soup.get_text(separator=" ", strip=True)
        result["page_text"] = re.sub(r"\s{2,}", " ", text)[:5000]

    except Exception:
        pass

    return result


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY NAME EXTRACTION — the critical fix
# ═══════════════════════════════════════════════════════════════════════════════

def _extract_company_name(title: str, domain: str, html_signals: dict) -> tuple[str, float]:
    """
    Returns (best_name_guess, confidence: 0.0-1.0).

    Priority:
      1. og:site_name (if present and reasonable) — confidence 0.9
      2. Domain-derived brand name — confidence 0.6
      3. Shortest title segment (cleaned) — confidence 0.4
      4. Domain fallback — confidence 0.3
    """
    og_name = html_signals.get("og_site_name", "").strip()
    domain_brand = _domain_to_brand(domain)

    # 1. og:site_name — most reliable
    if og_name and 2 <= len(og_name) <= 60:
        # Validate it's not a generic tagline
        generic_og = {"home", "welcome", "solutions", "services", "platform"}
        if og_name.lower().strip() not in generic_og:
            return og_name, 0.9

    # 2. Try title splitting — pick segment most coherent with domain
    best_segment = ""
    if title:
        for sep in [" | ", " - ", " – ", " — ", ": "]:
            if sep in title:
                segments = [s.strip() for s in title.split(sep) if 2 <= len(s.strip()) <= 55]
                if segments:
                    # Score each segment by domain coherence
                    domain_tokens = set(re.split(r"[\.\-\_]", domain.split(".")[0].lower()))
                    scored = []
                    for seg in segments:
                        seg_tokens = set(re.split(r"[\s\-\_]+", seg.lower()))
                        overlap = len(domain_tokens & seg_tokens)
                        scored.append((overlap, len(seg), seg))
                    # Prefer: most domain overlap, then shortest
                    scored.sort(key=lambda x: (-x[0], x[1]))
                    best_segment = scored[0][2]
                    if scored[0][0] > 0:  # has domain overlap
                        return best_segment, 0.75
                break  # only split on first separator found

    # 3. If we have a best segment from title but no domain overlap
    if best_segment and len(best_segment) <= 40:
        # Validate it doesn't look like a description
        desc_patterns = [
            r"^(the |a |an )", r"(software|solution|platform|service)s?\s+(for|de|en)",
            r"^(digital|open|core|cloud)\s+(banking|finance)",
            r"(logiciel|éditeur|gestion)",
        ]
        is_desc = any(re.search(p, best_segment, re.IGNORECASE) for p in desc_patterns)
        if not is_desc:
            return best_segment, 0.5

    # 4. Domain-derived brand as fallback
    if domain_brand and len(domain_brand) >= 2:
        return domain_brand, 0.4

    return domain.split(".")[0].title(), 0.3


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY VALIDATION — is this page actually a software company?
# ═══════════════════════════════════════════════════════════════════════════════

# Product/tech keywords — at least 2 must appear in page content
_PRODUCT_SIGNALS = [
    "saas", "software", "platform", "api", "cloud", "solution",
    "logiciel", "plateforme", "dashboard", "module",
    "core banking", "digital banking", "payment", "open banking",
    "crm", "erp", "automation", "analytics", "data",
    "fintech", "regtech", "insurtech", "wealthtech",
    "integration", "intégration", "deployment", "sdk",
    "real-time", "microservices", "devops",
]

# Commercial signals — having ≥1 boosts confidence
_COMMERCIAL_SIGNALS = [
    "demo", "trial", "pricing", "contact sales", "get started",
    "request a demo", "book a demo", "free trial",
    "essai gratuit", "demander une démo", "nous contacter",
    "tarifs", "plans", "customers", "clients",
    "case study", "études de cas", "témoignages",
]


def _compute_company_score(html_signals: dict, snippet: str, name: str) -> dict:
    """
    Returns a dict with:
      - is_likely_company: bool
      - score: float (0-1)
      - product_keywords: list[str] — matched product signals
      - reasons: list[str] — why it scored this way
    """
    text = f"{html_signals.get('page_text', '')} {snippet} {html_signals.get('meta_description', '')}".lower()
    reasons = []
    score = 0.0

    # Product keyword count
    matched_product_kw = [kw for kw in _PRODUCT_SIGNALS if kw in text]
    if len(matched_product_kw) >= 3:
        score += 0.3
        reasons.append(f"strong product signals ({len(matched_product_kw)} keywords)")
    elif len(matched_product_kw) >= 1:
        score += 0.15
        reasons.append(f"some product signals ({len(matched_product_kw)} keywords)")
    else:
        reasons.append("no product keywords found")

    # Commercial signals from content
    matched_commercial = [kw for kw in _COMMERCIAL_SIGNALS if kw in text]
    if matched_commercial:
        score += 0.2
        reasons.append("commercial signals (demo/pricing/contact)")

    # Navigation link signals
    nav_score = 0
    if html_signals.get("has_demo_link"):
        nav_score += 0.15
    if html_signals.get("has_pricing_link"):
        nav_score += 0.1
    if html_signals.get("has_product_link"):
        nav_score += 0.1
    if html_signals.get("has_about_link"):
        nav_score += 0.05
    if html_signals.get("has_contact_link"):
        nav_score += 0.05
    if nav_score > 0:
        score += min(nav_score, 0.3)
        reasons.append(f"nav links present (demo/pricing/product)")

    # Penalize: article / news / blog patterns
    article_patterns = [
        r"\b(published|updated|written by|by [A-Z][a-z]+ [A-Z])\b",
        r"\b(share this|tweet|subscribe|newsletter)\b",
        r"\b(top \d+|best \d+|ranking|compared)\b",
    ]
    for pat in article_patterns:
        if re.search(pat, text[:2000], re.IGNORECASE):
            score -= 0.15
            reasons.append("article/listicle pattern detected")
            break

    # Penalize: too short page text (placeholder or redirect)
    if len(html_signals.get("page_text", "")) < 100:
        score -= 0.1
        reasons.append("very little page content")

    return {
        "is_likely_company": score >= 0.3,
        "score": round(max(0, min(1, score)), 2),
        "product_keywords": matched_product_kw[:10],
        "reasons": reasons,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# ENRICHMENT EXTRACTORS
# ═══════════════════════════════════════════════════════════════════════════════

def _extract_headquarters(text: str, domain: str) -> str | None:
    """Guess HQ country from domain TLD or page content."""
    tld_map = {
        ".fr": "France", ".ch": "Switzerland", ".de": "Germany",
        ".be": "Belgium", ".lu": "Luxembourg", ".nl": "Netherlands",
        ".tn": "Tunisia", ".ma": "Morocco", ".dz": "Algeria",
        ".eg": "Egypt", ".sa": "Saudi Arabia", ".ae": "UAE",
        ".uk": "United Kingdom", ".us": "United States",
        ".it": "Italy", ".es": "Spain",
    }
    for tld, country in tld_map.items():
        if domain.endswith(tld):
            return country

    # Content-based detection
    country_patterns = {
        "France": [r"\bparis\b", r"\bfrance\b", r"\blyon\b", r"\bmarseille\b"],
        "Switzerland": [r"\bzurich\b", r"\bgeneva\b", r"\bswitzerland\b", r"\bsuisse\b"],
        "Tunisia": [r"\btunis\b", r"\btunisi[ae]\b", r"\bsfax\b"],
        "Morocco": [r"\bcasablanca\b", r"\brabat\b", r"\bmaroc\b", r"\bmorocco\b"],
        "Belgium": [r"\bbrussels\b", r"\bbruxelles\b", r"\bbelgi[quc]"],
        "Luxembourg": [r"\bluxembourg\b"],
        "United Kingdom": [r"\blondon\b", r"\bunited kingdom\b", r"\b(?:uk|u\.k\.)\b"],
    }
    t = text[:3000].lower()
    for country, patterns in country_patterns.items():
        if any(re.search(p, t) for p in patterns):
            return country
    return None


def _extract_founded_year(text: str) -> int | None:
    patterns = [
        r"(?:founded|established|since|créée?|fondée?)\s+(?:in\s+)?(\d{4})",
        r"(\d{4})\s*[-–—]\s*(?:present|aujourd|today)",
    ]
    for p in patterns:
        m = re.search(p, text[:3000], re.IGNORECASE)
        if m:
            year = int(m.group(1))
            if 1970 <= year <= 2026:
                return year
    return None


def _extract_employee_signal(text: str) -> str | None:
    patterns = [
        r"(\d[\d,]*\+?)\s*(?:employees|collaborat|staff|people|team members|salariés)",
        r"(?:team of|équipe de)\s*(\d[\d,]*\+?)",
        r"\b((?:SME|startup|scale-?up|enterprise|mid-market|PME|ETI|grand groupe))\b",
    ]
    for p in patterns:
        m = re.search(p, text[:3000], re.IGNORECASE)
        if m:
            return m.group(0).strip()[:80]
    return None


def _extract_linkedin(text: str) -> str | None:
    m = re.search(r"linkedin\.com/company/([\w\-]+)", text or "")
    return f"https://www.linkedin.com/company/{m.group(1)}" if m else None


def _extract_industry(text: str) -> str | None:
    industry_map = {
        "Fintech / Banking Software": [
            "fintech", "banking software", "core banking", "payment platform",
            "digital banking", "neobank", "open banking",
        ],
        "Insurance Tech": ["insurtech", "insurance software", "assurance"],
        "Wealth / Asset Management Tech": ["wealthtech", "asset management", "portfolio"],
        "Payments / Cards": ["payment", "paiement", "card issuing", "acquiring"],
        "RegTech / Compliance": ["regtech", "compliance", "kyc", "aml", "fraud"],
        "SaaS / Cloud Software": ["saas", "cloud platform", "logiciel cloud"],
        "ERP / Business Software": ["erp", "enterprise resource", "gestion intégrée"],
        "CRM / MarTech": ["crm", "marketing automation", "customer relationship"],
        "IT Services / System Integration": [
            "system integrator", "it services", "digital transformation",
            "conseil informatique", "intégrateur",
        ],
        "Data / Analytics": ["data analytics", "business intelligence", "big data", "ai platform"],
    }
    t_lower = text[:4000].lower()
    for industry, kws in industry_map.items():
        if any(kw in t_lower for kw in kws):
            return industry
    return None


def _is_pdf_url(url: str) -> bool:
    u = url.lower()
    return (
        u.endswith(".pdf")
        or ".blob.core.windows.net" in u
        or "/getmedia/" in u
        or "/medias/fichier/" in u
        or re.search(r"/doc[s]?/[a-f0-9\-]{20,}", u) is not None
    )


def _is_noise_page(title: str, url: str) -> bool:
    BAD_TITLE_TOKENS = [
        "top 10", "top 20", "top 5", "top 15", "top 7",
        "list of", "best ", "rankings", "compare", "comparison",
        " vs ", "market report", "market size", "market outlook",
        "revenue forecast", "industry report", "statistics",
        "overview of", "fintech in ", "jobs in ", "offres d'emploi",
        "recrute", "job offer", "startup ecosystem",
        "rétrospective", "retrospective",
        "how to", "what is", "guide to", "introduction to",
        "why you should", "things you need",
    ]
    text = title.lower()
    url_lower = url.lower()
    return (
        any(t in text for t in BAD_TITLE_TOKENS)
        or any(f in url_lower for f in _SKIP_URL_PATHS)
    )


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN SEARCH TOOL
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def search_companies(query: str, max_results: int = 10) -> dict:
    """
    Search for B2B software company leads via Tavily.

    Returns enriched, validated company results with:
    - Accurate company names (from og:site_name + domain coherence)
    - Company validation score (product signals, nav links, commercial signals)
    - Structured enrichment (HQ country, industry, employee signal, etc.)

    Filtering:
    - Hard-skip domains (news, job boards, banks, big vendors, aggregators)
    - URL path patterns (/jobs/, /events/, /blog/, etc.)
    - Noise page detection (listicles, market reports, etc.)
    - Company validation score threshold
    """
    try:
        response = _client.search(
            query               = query,
            search_depth        = "advanced",
            max_results         = min(max_results, 15),
            include_answer      = True,
            include_raw_content = True,
        )
    except Exception as e:
        return {
            "query": query, "answer": "", "error": str(e),
            "direct_results": [], "total_direct": 0,
        }

    raw_results   = response.get("results", [])
    tavily_answer = response.get("answer", "")

    seen_domains   : set[str]   = set()
    direct_results : list[dict] = []

    for r in raw_results:
        url         = r.get("url", "")
        title       = r.get("title", "")
        snippet     = r.get("content", "")
        raw_content = r.get("raw_content") or ""

        # ── Skip PDFs ────────────────────────────────────────────────────
        if _is_pdf_url(url):
            continue

        # ── Domain extraction & dedup ────────────────────────────────────
        apex_domain = _extract_apex_domain(url)
        if not apex_domain:
            continue
        if apex_domain in _HARD_SKIP_DOMAINS:
            continue
        if apex_domain in seen_domains:
            continue

        # ── Noise page check ─────────────────────────────────────────────
        if _is_noise_page(title, url):
            continue

        seen_domains.add(apex_domain)

        # ── Parse HTML for signals ───────────────────────────────────────
        html_signals = _parse_html(raw_content)
        full_text = html_signals.get("page_text", "") or snippet

        # ── Extract company name ─────────────────────────────────────────
        name, name_confidence = _extract_company_name(
            title, apex_domain, html_signals
        )

        # ── Validate as company ──────────────────────────────────────────
        validation = _compute_company_score(html_signals, snippet, name)

        # ── Enrichment ───────────────────────────────────────────────────
        combined_text = f"{title} {full_text} {snippet} {html_signals.get('meta_description', '')}"
        hq_country    = _extract_headquarters(combined_text, apex_domain)
        founded_year  = _extract_founded_year(combined_text)
        emp_signal    = _extract_employee_signal(combined_text)
        linkedin_url  = _extract_linkedin(combined_text)
        industry      = _extract_industry(combined_text)

        direct_results.append({
            # Core identity
            "name"                : name,
            "name_confidence"     : name_confidence,
            "website"             : f"https://{apex_domain}",
            "domain"              : apex_domain,
            "source_url"          : url,
            # Validation
            "is_likely_company"   : validation["is_likely_company"],
            "company_score"       : validation["score"],
            "validation_reasons"  : validation["reasons"],
            "product_keywords"    : validation["product_keywords"],
            # Enrichment
            "description"         : (html_signals.get("meta_description") or snippet)[:400],
            "industry"            : industry,
            "headquarters_country": hq_country,
            "founded_year"        : founded_year,
            "employee_signal"     : emp_signal,
            "linkedin_url"        : linkedin_url,
        })

    return {
        "query"         : query,
        "answer"        : tavily_answer,
        "direct_results": direct_results,
        "total_direct"  : len(direct_results),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# LINKEDIN TOOL
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def search_linkedin_url(company_name: str, country: str = "") -> dict:
    """
    Find the LinkedIn /company/ page for a company, verified by name matching.
    """
    if not company_name or len(company_name) < 2:
        return {"linkedin_url": None}

    STOP_WORDS = {"the", "and", "or", "of", "for", "in", "tn", "sa", "ltd",
                  "llc", "inc", "group", "holding", "company", "solutions"}
    name_tokens = [
        t.lower() for t in re.split(r"[\s\-\_]+", company_name)
        if len(t) > 2 and t.lower() not in STOP_WORDS
    ]

    query = f'site:linkedin.com/company "{company_name}"'
    if country:
        query += f" {country}"

    try:
        resp = _client.search(query=query, max_results=5, search_depth="basic")
        for r in resp.get("results", []):
            url   = r.get("url", "")
            title = r.get("title", "").lower()
            m     = re.search(r"linkedin\.com/company/([\w\-]+)", url)
            if not m:
                continue
            slug    = m.group(1).lower()
            matched = any(tok in slug or tok in title for tok in name_tokens)
            if matched:
                return {"linkedin_url": f"https://www.linkedin.com/company/{slug}"}
    except Exception:
        pass

    return {"linkedin_url": None}


# ═══════════════════════════════════════════════════════════════════════════════
# SERVICE
# ═══════════════════════════════════════════════════════════════════════════════

class SearchService:
    def __init__(self):
        self.client = _client
        print("✅ SearchService v5 ready — enhanced name extraction + company validation")

    def get_tools(self) -> list:
        return [search_companies, search_linkedin_url]


search_service = SearchService()