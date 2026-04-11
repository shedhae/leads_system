"""
services/scrape_service.py  — v2  (industry-agnostic)

Changes from v1:
  - Removed ALL hardcoded industry-specific lists (_KNOWN_CLIENTS,
    _TECH_PLATFORMS with banking bias, banking-specific certifications)
  - Everything is now pattern-based or ICP-driven
  - Client detection uses trust-signal phrase extraction (finds ANY client names)
  - Tech partner detection uses ecosystem patterns (finds ANY platform mentions)
  - Works for banking, robotics, ERP, HR tech, logistics, healthcare, etc.
  - _fetch_subpage now uses the same 3-tier strategy as homepage (was httpx-only)
"""

from __future__ import annotations

import re
import time
import httpx
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from tavily import TavilyClient
from langchain_core.tools import tool
from config.config import settings

_client  = TavilyClient(api_key=settings.TAVILY_API_KEY)
_TIMEOUT = 12
_UA      = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


# ═══════════════════════════════════════════════════════════════════════════════
# FETCH HELPERS — 3-tier strategy (same for all pages)
# ═══════════════════════════════════════════════════════════════════════════════

def _normalize_url(url: str) -> str:
    url = url.strip()
    if not url.startswith("http"):
        url = f"https://{url}"
    return url


def _fetch_html(url: str) -> tuple[str, str]:
    """
    Returns (html, method).
    method: "httpx" | "tavily_extract" | "failed"
    Tier 1: httpx direct (fastest)
    Tier 2: Tavily extract (handles JS-heavy / Cloudflare sites)
    """
    url = _normalize_url(url)

    # Tier 1: httpx
    try:
        with httpx.Client(timeout=_TIMEOUT, follow_redirects=True, verify=False) as c:
            r = c.get(url, headers={"User-Agent": _UA})
            if r.status_code == 200 and len(r.text) > 500:
                return r.text, "httpx"
    except Exception:
        pass

    # Tier 2: Tavily extract
    try:
        resp    = _client.extract(urls=[url])
        results = resp.get("results", [])
        if results and results[0].get("raw_content"):
            html = results[0]["raw_content"]
            if len(html) > 300:
                return html, "tavily_extract"
    except Exception:
        pass

    return "", "failed"


def _fetch_subpage(base_url: str, path: str) -> str:
    """
    Fetch a subpage using the same 3-tier strategy as homepage.
    v1 used httpx-only — this fixes the JS-heavy site problem.
    """
    url = urljoin(_normalize_url(base_url), path)
    html, _ = _fetch_html(url)
    return html


# ═══════════════════════════════════════════════════════════════════════════════
# CLEAN TEXT
# ═══════════════════════════════════════════════════════════════════════════════

def _clean_text(soup_or_html) -> str:
    if isinstance(soup_or_html, str):
        try:
            soup_or_html = BeautifulSoup(soup_or_html, "html.parser")
        except Exception:
            return ""
    for tag in soup_or_html(["script", "style", "nav", "footer",
                              "head", "noscript", "iframe", "aside"]):
        tag.decompose()
    text = soup_or_html.get_text(separator=" ", strip=True)
    return re.sub(r"\s{2,}", " ", text)


# ═══════════════════════════════════════════════════════════════════════════════
# CLIENT NAME EXTRACTION — pattern-based, not hardcoded list
# ═══════════════════════════════════════════════════════════════════════════════

# Phrases that introduce client names on any vendor website
_TRUST_INTRO_PATTERNS = [
    r"(?:trusted by|used by|chosen by|powering|serving|our clients include"
    r"|nos clients|parmi nos clients|ils nous font confiance"
    r"|unsere kunden|referenzkunden"
    r")\s*[:\-]?\s*(.{10,300})",
]

# Proper noun pattern: sequences of capitalized words (2-5 words)
_PROPER_NOUN = re.compile(
    r"\b([A-Z][a-zÀ-ÿ]+(?:\s+(?:&|and|de|du|le|la|les|of|the)\s+)?[A-Z][a-zÀ-ÿ]+(?:\s+[A-Z][a-zÀ-ÿ]+){0,3})\b"
)

# Words to exclude from proper noun extraction (common false positives)
_STOPWORDS = {
    "The", "Our", "Your", "Their", "We", "You", "They", "It",
    "This", "That", "These", "Those", "Some", "Any", "All",
    "New", "More", "Most", "Best", "Top", "First", "Last",
    "Free", "Full", "Real", "True", "Fast", "Easy", "Smart",
    "Open", "Cloud", "Digital", "Global", "Local", "Mobile",
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
    "January", "February", "March", "April", "June", "July",
    "August", "September", "October", "November", "December",
    "Learn", "Read", "Watch", "See", "Get", "Find", "Start",
    "Contact", "About", "Home", "Blog", "News", "Press",
}


def _extract_client_names(text: str) -> list[str]:
    """
    Extract client/customer names from page text using pattern matching.
    Works for ANY industry — no hardcoded list required.
    """
    clients = []

    # Strategy 1: Extract proper nouns after trust-signal phrases
    for pattern in _TRUST_INTRO_PATTERNS:
        for m in re.finditer(pattern, text, re.IGNORECASE):
            snippet = m.group(1)[:300]
            for noun in _PROPER_NOUN.findall(snippet):
                if noun not in _STOPWORDS and len(noun) > 3:
                    clients.append(noun)

    # Strategy 2: Extract names from testimonial/logo sections
    # Look for short proper-noun sequences in testimonial containers
    soup = BeautifulSoup(f"<div>{text[:5000]}</div>", "html.parser")
    for el in soup.find_all(attrs={"class": re.compile(
        r"client|customer|partner|logo|testimonial|reference|trusted|brand",
        re.I
    )}):
        el_text = el.get_text(strip=True)
        if 3 < len(el_text) < 100:  # short = likely a company name, not a paragraph
            for noun in _PROPER_NOUN.findall(el_text):
                if noun not in _STOPWORDS and len(noun) > 3:
                    clients.append(noun)

    # Deduplicate preserving order
    seen, unique = set(), []
    for c in clients:
        key = c.lower().strip()
        if key not in seen:
            seen.add(key)
            unique.append(c)

    return unique[:15]


# ═══════════════════════════════════════════════════════════════════════════════
# TECHNOLOGY PARTNER EXTRACTION — pattern-based
# ═══════════════════════════════════════════════════════════════════════════════

# Universal tech platforms that appear across industries
# This is intentionally broad — industry-specific ones come from ICP keywords
_UNIVERSAL_PLATFORMS = [
    # Cloud providers
    "aws", "amazon web services", "azure", "microsoft azure",
    "google cloud", "gcp", "oracle cloud",
    # DevOps / infra
    "kubernetes", "docker", "terraform", "jenkins", "gitlab", "github",
    "ansible", "puppet", "chef",
    # Data
    "snowflake", "databricks", "kafka", "confluent",
    "tableau", "power bi", "looker", "dbt",
    # CRM / ERP (generic)
    "salesforce", "hubspot", "microsoft dynamics", "sap", "oracle erp",
    "odoo", "netsuite", "workday",
    # Integration
    "mulesoft", "boomi", "apigee", "kong", "tyk", "tibco",
    "zapier", "make", "n8n",
    # AI / ML
    "openai", "anthropic", "hugging face", "databricks", "vertex ai",
]


def _extract_tech_partners(text: str, icp_keywords: list[str] | None = None) -> list[str]:
    """
    Extract technology partners from page text.
    Uses universal platform list + ICP-specific keywords.
    No industry hardcoding.
    """
    text_lower = text.lower()
    found = []

    # Universal platforms
    for platform in _UNIVERSAL_PLATFORMS:
        if platform in text_lower:
            found.append(platform.title())

    # ICP-specific keywords as additional platforms to look for
    # e.g. if ICP is robotics: ["ROS2", "KUKA", "Fanuc", "Siemens"]
    # e.g. if ICP is banking: ["Temenos", "Finastra", "Mambu"]
    if icp_keywords:
        for kw in icp_keywords:
            if kw.lower() in text_lower and kw.title() not in found:
                found.append(kw.title())

    return list(set(found))[:15]


# ═══════════════════════════════════════════════════════════════════════════════
# CERTIFICATION EXTRACTION — pattern-based
# ═══════════════════════════════════════════════════════════════════════════════

# Universal certification patterns (regex, not fixed strings)
_CERT_PATTERNS = [
    r"\bISO\s*\d{4,5}(?:[-:]\d+)?\b",          # ISO 27001, ISO 9001, ISO/TS 15066
    r"\bSOC\s*[12]\b",                           # SOC 1, SOC 2
    r"\bPCI[\s\-]DSS\b",                         # PCI-DSS
    r"\bGDPR\s*(?:compliant|certified)?\b",      # GDPR
    r"\bHIPAA\s*(?:compliant)?\b",               # HIPAA
    r"\bFDA\s*(?:cleared|approved|compliant)?\b", # FDA
    r"\bCE\s*(?:marking|marked|certified)?\b",   # CE marking
    r"\bFIPS\s*\d+\b",                           # FIPS 140
    r"\b(?:AWS|Microsoft|Google|Salesforce)\s+(?:Partner|Certified|Gold|Silver|Platinum)\b",
    r"\b(?:Gold|Silver|Platinum|Diamond)\s+Partner\b",
    r"\bCertified\s+(?:Partner|Integrator|Reseller|Consultant)\b",
]


def _extract_certifications(text: str) -> list[str]:
    """Extract certifications using regex — works for any industry."""
    found = []
    for pattern in _CERT_PATTERNS:
        for m in re.finditer(pattern, text, re.IGNORECASE):
            cert = m.group(0).strip()
            if cert not in found:
                found.append(cert)
    return found[:10]


# ═══════════════════════════════════════════════════════════════════════════════
# HOMEPAGE PARSING — industry-agnostic signals
# ═══════════════════════════════════════════════════════════════════════════════

def _parse_homepage(html: str, base_url: str,
                    icp_keywords: list[str] | None = None) -> dict:
    """
    Extract structured signals from homepage HTML.
    icp_keywords: passed from ICP to make partner detection relevant.
    """
    signals: dict = {
        "og_site_name": "", "title": "", "h1": "", "meta_description": "",
        "has_demo": False, "has_pricing": False, "has_product": False,
        "has_about": False, "has_contact": False, "has_partner": False,
        "has_careers": False, "has_blog": False, "has_login": False,
        "about_url": "", "partner_url": "", "careers_url": "",
        "homepage_text": "",
        "client_names": [], "testimonial_snippets": [], "case_study_count": 0,
        "tech_partners": [], "integrations": [], "certifications": [],
        "employee_signal": "", "office_locations": [], "founded_year": None,
        "languages": [], "linkedin_url": "", "social_links": {},
    }

    if not html:
        return signals

    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception:
        return signals

    # ── Identity ─────────────────────────────────────────────────────────
    og = soup.find("meta", property="og:site_name")
    if og and og.get("content"):
        signals["og_site_name"] = og["content"].strip()

    title_tag = soup.find("title")
    if title_tag:
        signals["title"] = title_tag.get_text(strip=True)[:200]

    h1 = soup.find("h1")
    if h1:
        signals["h1"] = h1.get_text(strip=True)[:300]

    desc = soup.find("meta", attrs={"name": "description"})
    if desc and desc.get("content"):
        signals["meta_description"] = desc["content"].strip()[:500]

    # ── Language detection ────────────────────────────────────────────────
    html_tag = soup.find("html")
    if html_tag and html_tag.get("lang"):
        signals["languages"].append(html_tag["lang"][:5])
    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        lang_m = re.search(r"/([a-z]{2})/", href.lower())
        if lang_m and lang_m.group(1) not in signals["languages"]:
            signals["languages"].append(lang_m.group(1))

    # ── Navigation analysis ──────────────────────────────────────────────
    all_link_texts, all_hrefs = [], []
    for a in soup.find_all("a", href=True):
        all_link_texts.append(a.get_text(strip=True).lower())
        all_hrefs.append(a["href"].lower())
    nav = " ".join(all_link_texts + all_hrefs)

    signals["has_demo"]    = any(k in nav for k in ["demo", "request demo", "book a demo",
        "free trial", "essai gratuit", "start free", "get started",
        "schedule demo", "try for free", "demander une démo"])
    signals["has_pricing"] = any(k in nav for k in ["pricing", "tarif", "plans", "/pricing", "price"])
    signals["has_product"] = any(k in nav for k in ["product", "produit", "features",
        "solutions", "platform", "/product", "/features", "/solutions"])
    signals["has_about"]   = any(k in nav for k in ["about", "about us", "à propos",
        "qui sommes", "/about", "/a-propos"])
    signals["has_contact"] = any(k in nav for k in ["contact", "get in touch",
        "nous contacter", "/contact"])
    signals["has_partner"] = any(k in nav for k in ["partner", "partenaire",
        "integrator", "alliances", "/partners", "/partner", "become a partner",
        "ecosystem", "intégrateur"])
    signals["has_careers"] = any(k in nav for k in ["careers", "jobs", "hiring",
        "join us", "recrutement", "nous rejoindre", "/careers", "/jobs"])
    signals["has_blog"]    = any(k in nav for k in ["blog", "/blog", "insights",
        "resources", "actualités", "ressources"])
    signals["has_login"]   = any(k in nav for k in ["login", "sign in", "log in",
        "connexion", "mon espace", "client portal", "/login", "/signin", "dashboard"])

    # Subpage URLs
    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = a.get_text(strip=True).lower()
        if not signals["about_url"] and ("about" in text or "/about" in href.lower()):
            signals["about_url"] = urljoin(base_url, href)
        if not signals["partner_url"] and ("partner" in text or "/partner" in href.lower()):
            signals["partner_url"] = urljoin(base_url, href)
        if not signals["careers_url"] and ("career" in text or "jobs" in text):
            signals["careers_url"] = urljoin(base_url, href)

    # ── Social links ─────────────────────────────────────────────────────
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "linkedin.com/company/" in href:
            m = re.search(r"linkedin\.com/company/([\w\-]+)", href)
            if m:
                signals["linkedin_url"] = f"https://www.linkedin.com/company/{m.group(1)}"
                signals["social_links"]["linkedin"] = signals["linkedin_url"]
        elif "twitter.com/" in href or "x.com/" in href:
            signals["social_links"]["twitter"] = href
        elif "github.com/" in href:
            signals["social_links"]["github"] = href

    # ── Full page text ────────────────────────────────────────────────────
    page_text = _clean_text(BeautifulSoup(html, "html.parser"))
    signals["homepage_text"] = page_text[:4000]

    # ── Client names — pattern-based extraction ──────────────────────────
    signals["client_names"] = _extract_client_names(page_text)

    # ── Testimonials ─────────────────────────────────────────────────────
    for el in soup.find_all(["blockquote", "q"]):
        t = el.get_text(strip=True)[:200]
        if len(t) > 20:
            signals["testimonial_snippets"].append(t)
    for el in soup.find_all(attrs={"class": re.compile(
        r"testimonial|review|quote|client-say|temoignage", re.I
    )}):
        t = el.get_text(strip=True)[:200]
        if len(t) > 20 and t not in signals["testimonial_snippets"]:
            signals["testimonial_snippets"].append(t)
    signals["testimonial_snippets"] = signals["testimonial_snippets"][:5]

    # Case study count
    signals["case_study_count"] = sum(1 for h in all_hrefs if any(
        x in h for x in ["/case-stud", "/success-stor", "/customer-stor", "/etude-de-cas"]
    ))

    # ── Tech partners — ICP-aware extraction ─────────────────────────────
    signals["tech_partners"] = _extract_tech_partners(page_text, icp_keywords)

    # ── Certifications — regex-based ──────────────────────────────────────
    signals["certifications"] = _extract_certifications(page_text)

    # ── Scale signals ─────────────────────────────────────────────────────
    # Employee count — universal patterns
    for p in [
        r"(\d[\d,]*\+?)\s*(?:employees|collaborat|staff|people|team members"
        r"|salariés|experts|consultants|ingénieurs|engineers)",
        r"(?:team of|équipe de|plus de|more than|über)\s*(\d[\d,]*\+?)\s*(?:people|experts|employees)?",
        r"(\d[\d,]*\+?)\s*(?:bureaux|offices|countries|pays|clients|customers)",
    ]:
        m = re.search(p, page_text, re.IGNORECASE)
        if m:
            signals["employee_signal"] = m.group(0).strip()[:80]
            break

    # Founded year
    for p in [
        r"(?:founded|established|since|créée?|fondée?|depuis|gegründet)\s+(?:in\s+)?(\d{4})",
        r"(\d{4})\s*[-–—]\s*(?:present|today|aujourd|maintenant|heute)",
    ]:
        m = re.search(p, page_text, re.IGNORECASE)
        if m:
            y = int(m.group(1))
            if 1950 <= y <= 2026:
                signals["founded_year"] = y
                break

    # Office locations — broad city list
    _CITIES = [
        # France
        "paris", "lyon", "marseille", "toulouse", "bordeaux", "nantes", "lille",
        "strasbourg", "rennes", "montpellier", "nice",
        # Belgium / Luxembourg
        "brussels", "bruxelles", "antwerp", "ghent", "liège", "luxembourg",
        # Switzerland
        "zurich", "geneva", "bern", "basel", "lausanne",
        # Germany / Austria
        "berlin", "munich", "frankfurt", "hamburg", "cologne", "düsseldorf",
        "vienna", "wien",
        # UK
        "london", "manchester", "edinburgh", "dublin",
        # MENA
        "tunis", "sfax", "casablanca", "rabat", "algiers", "cairo", "dubai",
        "riyadh", "beirut", "amman",
        # US
        "new york", "san francisco", "boston", "chicago", "austin", "seattle",
        # Asia
        "singapore", "hong kong", "tokyo", "sydney", "bangalore",
        # Other Europe
        "amsterdam", "madrid", "barcelona", "milan", "rome", "stockholm",
        "oslo", "helsinki", "warsaw", "prague", "bucharest",
    ]
    text_lower = page_text.lower()
    for city in _CITIES:
        if city in text_lower:
            signals["office_locations"].append(city.title())
    signals["office_locations"] = list(set(signals["office_locations"]))[:10]

    # ── Integrator vs Vendor score ────────────────────────────────────────
    # Integrators implement others' software. Vendors own their product.
    # Their homepages look similar — these scores help the LLM distinguish.
    _INTEGRATOR_PHRASES = [
        "system integrat", "implementation partner", "we implement",
        "we deploy", "we integrate", "certified partner",
        "digital transformation consultant", "managed services",
        "professional services", "technology consulting",
        "we help our clients implement", "nearshore", "offshore",
        "staff augmentation", "delivery partner", "service partner",
        "we specialize in implementing",
        "intégrateur", "intégration de systèmes", "nous intégrons",
        "cabinet de conseil", "ESN", "SSII", "prestataire informatique",
        "nous accompagnons nos clients", "nous aidons nos clients",
        "systemintegration", "implementierung", "beratung",
    ]
    _VENDOR_PHRASES = [
        "our platform", "our product", "our software", "our solution",
        "our technology", "we built", "proprietary",
        "request a demo", "book a demo", "start free trial",
        "see pricing", "view plans", "our api", "our sdk",
        "our roadmap", "our changelog", "release notes",
        "notre plateforme", "notre produit", "notre logiciel",
        "notre solution", "demander une démo", "essai gratuit",
        "voir les tarifs", "notre api",
    ]
    page_lower = page_text.lower()
    integrator_hits = sum(1 for p in _INTEGRATOR_PHRASES if p in page_lower)
    vendor_hits     = sum(1 for p in _VENDOR_PHRASES if p in page_lower)
    signals["integrator_score"] = integrator_hits
    signals["vendor_score"]     = vendor_hits
    signals["entity_hint"]      = (
        "likely_integrator" if integrator_hits > vendor_hits and integrator_hits >= 2
        else "likely_vendor" if vendor_hits > integrator_hits and vendor_hits >= 2
        else "unclear"
    )

    return signals


# ═══════════════════════════════════════════════════════════════════════════════
# SUBPAGE PARSERS
# ═══════════════════════════════════════════════════════════════════════════════

def _parse_about_page(html: str, icp_keywords: list[str] | None = None) -> dict:
    """Extract additional signals from /about page."""
    if not html:
        return {}

    text = _clean_text(html)[:4000]
    text_lower = text.lower()
    result: dict = {"about_text": text[:2000]}

    # Employee signal
    for p in [
        r"(\d[\d,]*\+?)\s*(?:employees|collaborat|staff|people|salariés|experts)",
        r"(?:team of|équipe de|plus de)\s*(\d[\d,]*\+?)",
    ]:
        m = re.search(p, text_lower)
        if m:
            result["employee_signal_about"] = m.group(0).strip()[:80]
            break

    # Founded year
    for p in [r"(?:founded|established|since|créée?|fondée?)\s+(?:in\s+)?(\d{4})"]:
        m = re.search(p, text_lower)
        if m:
            y = int(m.group(1))
            if 1950 <= y <= 2026:
                result["founded_year_about"] = y
                break

    # Additional client names from about page
    result["client_names_about"] = _extract_client_names(text)

    # Team member titles (useful for contact finding later)
    title_patterns = [
        r"\b(CEO|CTO|CFO|COO|CPO|CMO|VP\s+\w+|Head of \w+|Director of \w+|"
        r"Partner|Managing Director|Founder|Co-Founder)\b",
    ]
    titles_found = []
    for p in title_patterns:
        for m in re.finditer(p, text, re.IGNORECASE):
            title = m.group(0).strip()
            if title not in titles_found:
                titles_found.append(title)
    result["leadership_titles"] = titles_found[:10]

    return result


def _parse_partner_page(html: str, icp_keywords: list[str] | None = None) -> dict:
    """Extract partner/ecosystem signals. ICP-aware."""
    if not html:
        return {}

    text = _clean_text(html)[:4000]
    result: dict = {"partner_page_text": text[:2000]}

    # Partner companies — use same tech partner extraction with ICP context
    result["partner_page_companies"] = _extract_tech_partners(text, icp_keywords)

    # Partner program types — universal patterns
    partner_type_patterns = [
        r"\b(?:technology|integration|implementation|reseller|referral|"
        r"consulting|certified|gold|silver|platinum|diamond|strategic)\s+partner\b",
        r"\b(?:partenaire\s+(?:technologique|intégrateur|certifié|stratégique))\b",
        r"\b(?:system integrator|ISV|VAR|OEM partner|channel partner)\b",
    ]
    partner_types = []
    for p in partner_type_patterns:
        for m in re.finditer(p, text, re.IGNORECASE):
            pt = m.group(0).strip().title()
            if pt not in partner_types:
                partner_types.append(pt)
    result["partner_types"] = partner_types[:8]

    # Client names from partner page (often lists customer logos)
    result["client_names_partner"] = _extract_client_names(text)

    return result


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY NAME EXTRACTION
# ═══════════════════════════════════════════════════════════════════════════════

def _extract_name(signals: dict, domain: str) -> tuple[str, float]:
    og = signals.get("og_site_name", "").strip()
    generic = {"home", "welcome", "solutions", "services", "platform",
               "accueil", "bienvenue", "index", "website"}
    if og and 2 <= len(og) <= 60 and og.lower() not in generic:
        return og, 0.95

    title = signals.get("title", "")
    if title:
        for sep in [" | ", " - ", " – ", " — ", ": "]:
            if sep in title:
                segs = [s.strip() for s in title.split(sep) if 2 <= len(s.strip()) <= 55]
                if segs:
                    dt = set(re.split(r"[\.\-\_]", domain.split(".")[0].lower()))
                    scored = [
                        (len(dt & set(re.split(r"[\s\-\_]+", s.lower()))), len(s), s)
                        for s in segs
                    ]
                    scored.sort(key=lambda x: (-x[0], x[1]))
                    if scored[0][0] > 0:
                        return scored[0][2], 0.80
                    return scored[0][2], 0.50
                break

    n = domain.split(".")[0] if domain else ""
    n = re.sub(r"([a-z])([A-Z])", r"\1 \2", n).replace("-", " ").replace("_", " ").title()
    if n and len(n) >= 2:
        return n, 0.40
    return domain.split(".")[0].title(), 0.30


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 1: scrape_full_profile
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def scrape_full_profile(
    website     : str,
    name        : str = "",
    country     : str = "",
    icp_keywords: list[str] | None = None,
) -> dict:
    """
    Deep scrape: homepage + /about + /partners pages.
    Returns 20+ structured signals for LLM classification.
    Industry-agnostic — pass icp_keywords to make partner detection relevant.

    Args:
        website:      company website URL (e.g., "skaleet.com")
        name:         known company name (used as fallback)
        country:      known country (preserved in output)
        icp_keywords: keywords from ICP (e.g., ["ROS2", "core banking", "ERP"])
                      These are searched as additional tech partners/platforms.
    """
    base_url = _normalize_url(website)
    domain   = re.sub(r"https?://", "", base_url).split("/")[0].replace("www.", "")

    html, method = _fetch_html(base_url)
    if not html:
        return {
            "domain": domain, "name": name or domain, "website": base_url,
            "fetch_status": "failed", "fetch_method": method,
            "error": "Could not fetch homepage",
        }

    signals      = _parse_homepage(html, base_url, icp_keywords)
    about_data   = {}
    partner_data = {}

    # /about page
    about_url = signals.get("about_url", "")
    if about_url:
        about_html = _fetch_subpage(base_url, about_url)
        about_data = _parse_about_page(about_html, icp_keywords)
    else:
        for path in ["/about", "/about-us", "/a-propos", "/qui-sommes-nous",
                     "/company", "/uber-uns"]:
            about_html = _fetch_subpage(base_url, path)
            if about_html:
                about_data = _parse_about_page(about_html, icp_keywords)
                break

    # /partners page
    partner_url = signals.get("partner_url", "")
    if partner_url:
        partner_html = _fetch_subpage(base_url, partner_url)
        partner_data = _parse_partner_page(partner_html, icp_keywords)
    else:
        for path in ["/partners", "/partner", "/ecosystem", "/integrations",
                     "/partenaires", "/partenaire", "/partner-program"]:
            partner_html = _fetch_subpage(base_url, path)
            if partner_html:
                partner_data = _parse_partner_page(partner_html, icp_keywords)
                break

    # Best name
    best_name, name_conf = _extract_name(signals, domain)
    if name and name_conf < 0.70:
        best_name  = name
        name_conf  = 0.60

    # Merge signals
    emp     = signals.get("employee_signal") or about_data.get("employee_signal_about", "")
    founded = signals.get("founded_year")    or about_data.get("founded_year_about")

    all_clients = list({
        c for c in (
            signals.get("client_names", [])
            + about_data.get("client_names_about", [])
            + partner_data.get("client_names_partner", [])
        )
    })[:15]

    all_partners = list({
        p for p in (
            signals.get("tech_partners", [])
            + partner_data.get("partner_page_companies", [])
        )
    })[:15]

    # Compact profile text for LLM (structured, not raw HTML dump)
    entity_hint = signals.get("entity_hint", "unclear")
    integrator_score = signals.get("integrator_score", 0)
    vendor_score = signals.get("vendor_score", 0)

    profile_text = "\n".join(filter(None, [
        f"VALUE PROP: {signals.get('h1', '')} | {signals.get('meta_description', '')[:200]}",
        f"ENTITY HINT: {entity_hint} (integrator_signals={integrator_score}, vendor_signals={vendor_score})",
        f"CLIENTS: {', '.join(all_clients[:8])}"        if all_clients  else "",
        f"TECH PARTNERS: {', '.join(all_partners[:8])}" if all_partners else "",
        f"EMPLOYEES: {emp}"                             if emp          else "",
        f"FOUNDED: {founded}"                           if founded      else "",
        f"OFFICES: {', '.join(signals.get('office_locations', [])[:5])}",
        f"CERTIFICATIONS: {', '.join(signals.get('certifications', [])[:5])}",
        f"ABOUT: {about_data.get('about_text', '')[:500]}"              if about_data   else "",
        f"PARTNERS PAGE: {partner_data.get('partner_page_text', '')[:300]}" if partner_data else "",
    ]))

    return {
        # Identity
        "domain"           : domain,
        "name"             : best_name,
        "name_confidence"  : name_conf,
        "website"          : base_url,
        "country"          : country or None,
        "fetch_status"     : "ok",
        "fetch_method"     : method,
        "data_quality"     : (
            "rich"   if (len(profile_text) > 300 and all_clients) else
            "medium" if len(profile_text) > 150 else
            "poor"
        ),
        # Core signals
        "meta_description" : signals.get("meta_description", ""),
        "h1"               : signals.get("h1", ""),
        # Navigation
        "has_demo"         : signals.get("has_demo",    False),
        "has_pricing"      : signals.get("has_pricing", False),
        "has_product"      : signals.get("has_product", False),
        "has_partner"      : signals.get("has_partner", False),
        "has_careers"      : signals.get("has_careers", False),
        "has_login"        : signals.get("has_login",   False),
        # Social proof
        "client_names"         : all_clients,
        "testimonial_count"    : len(signals.get("testimonial_snippets", [])),
        "case_study_count"     : signals.get("case_study_count", 0),
        # Ecosystem
        "tech_partners"    : all_partners,
        "certifications"   : signals.get("certifications", []),
        "partner_types"    : partner_data.get("partner_types", []),
        # Scale
        "employee_signal"  : emp,
        "founded_year"     : founded,
        "office_locations" : signals.get("office_locations", []),
        # Leadership (for contact finding)
        "leadership_titles": about_data.get("leadership_titles", []),
        # Links
        "linkedin_url"     : signals.get("linkedin_url", ""),
        "social_links"     : signals.get("social_links", {}),
        # Languages
        "languages"        : signals.get("languages", []),
        # Entity classification hint (integrator vs vendor)
        "entity_hint"      : entity_hint,
        "integrator_score" : integrator_score,
        "vendor_score"     : vendor_score,
        # Compact profile text for LLM
        "profile_text"     : profile_text,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 2: scrape_light — fast fallback
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def scrape_light(
    website     : str,
    name        : str = "",
    icp_keywords: list[str] | None = None,
) -> dict:
    """Fast single-page scrape. Fallback when full scrape fails."""
    base_url = _normalize_url(website)
    domain   = re.sub(r"https?://", "", base_url).split("/")[0].replace("www.", "")

    html, method = _fetch_html(base_url)
    if not html:
        return {"domain": domain, "name": name or domain, "website": base_url,
                "fetch_status": "failed", "error": "Could not fetch"}

    signals   = _parse_homepage(html, base_url, icp_keywords)
    best_name, nc = _extract_name(signals, domain)
    if name and nc < 0.70:
        best_name = name

    profile_text = "\n".join(filter(None, [
        f"VALUE PROP: {signals.get('h1', '')} | {signals.get('meta_description', '')[:200]}",
        f"CLIENTS: {', '.join(signals.get('client_names', [])[:6])}",
        f"PARTNERS: {', '.join(signals.get('tech_partners', [])[:6])}",
        f"EMPLOYEES: {signals.get('employee_signal', '')}",
    ]))

    return {
        "domain"          : domain,
        "name"            : best_name,
        "name_confidence" : nc,
        "website"         : base_url,
        "fetch_status"    : "ok",
        "fetch_method"    : method,
        "data_quality"    : "light",
        "meta_description": signals.get("meta_description", ""),
        "h1"              : signals.get("h1", ""),
        "has_demo"        : signals.get("has_demo"),
        "has_pricing"     : signals.get("has_pricing"),
        "has_partner"     : signals.get("has_partner"),
        "has_careers"     : signals.get("has_careers"),
        "has_login"       : signals.get("has_login"),
        "client_names"    : signals.get("client_names", []),
        "tech_partners"   : signals.get("tech_partners", []),
        "certifications"  : signals.get("certifications", []),
        "employee_signal" : signals.get("employee_signal", ""),
        "founded_year"    : signals.get("founded_year"),
        "office_locations": signals.get("office_locations", []),
        "linkedin_url"    : signals.get("linkedin_url", ""),
        "profile_text"    : profile_text,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# SERVICE
# ═══════════════════════════════════════════════════════════════════════════════

class ScrapeService:
    def __init__(self):
        print("✅ ScrapeService v2 — industry-agnostic deep extraction")

    def get_tools(self) -> list:
        return [scrape_full_profile, scrape_light]


scrape_service = ScrapeService()