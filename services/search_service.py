"""
services/search3_service.py  — v9  (target_type-aware filtering)

CRITICAL FIX from v8:
  v8 blocked banks, telecoms, and enterprises unconditionally.
  For end_client targeting, those ARE the leads we want.

  v9 splits the blocklist into 3 tiers:
    TIER 1 — ALWAYS_SKIP: social, news, job boards, research, events, SEO tools
             → Blocked regardless of target_type
    TIER 2 — VENDOR_TARGET_SKIP: banks, telecoms, brokers, enterprises, neobanks
             → Blocked ONLY when target_type="vendor"
             → ALLOWED when target_type="end_client" or "mixed"
    TIER 3 — DIRECTORIES: clutch.co, g2.com, etc.
             → Never returned as results, but flagged for Track B scraping

  The search_companies tool now accepts target_type parameter.
  Entity classification still runs — but its output is used differently
  by the agent depending on target_type.
"""

from __future__ import annotations

import re
import json
import httpx
from bs4 import BeautifulSoup
from tavily import TavilyClient
from langchain_core.tools import tool
from config.config import settings

_client = TavilyClient(api_key=settings.TAVILY_API_KEY)
_HTTP_TIMEOUT = 10


# ═══════════════════════════════════════════════════════════════════════════════
# TIER 1: ALWAYS SKIP — noise regardless of target_type
# ═══════════════════════════════════════════════════════════════════════════════

_ALWAYS_SKIP: set[str] = {
    # Social / search
    "linkedin.com", "facebook.com", "twitter.com", "x.com",
    "instagram.com", "youtube.com", "tiktok.com", "pinterest.com",
    "google.com", "bing.com", "yahoo.com", "duckduckgo.com",

    # News / media
    "forbes.com", "bloomberg.com", "techcrunch.com", "wired.com",
    "businessinsider.com", "reuters.com", "cnbc.com", "ft.com",
    "medium.com", "substack.com", "reddit.com", "bbc.com",
    "theguardian.com", "nytimes.com", "wsj.com", "economist.com",
    "lesechos.fr", "latribune.fr", "lefigaro.fr",

    # Fintech / banking news & awards
    "thefintechtimes.com", "fintechnews.africa", "fintechfutures.com",
    "fintechnews.eu", "fintechnews.sg", "fintechnews.ae",
    "ibsintelligence.com", "pymnts.com", "finextra.com",
    "frenchtechjournal.com", "wearetech.africa", "fintech.global",
    "globalbankingandfinance.com", "euromoney.com",
    "africafintechnetwork.com", "gfmag.com",
    "webmanagercenter.com", "tuniscope.com", "radiomonastir.tn",
    "fbf.fr", "thedigitalbanker.com", "regtechanalyst.com",
    "retailbankerinternational.com", "zonebourse.com",
    "thebanker.com", "bankingtech.com", "bobsguide.com",
    "fintechmagazine.com", "tearsheet.co", "bankless.com",
    "fintechweekly.com", "bankautomationnews.com", "americanbanker.com",
    "fintechforum.de", "fintech.ch", "finyear.com", "revue-banque.fr",
    "jeuneafrique.com", "letemps.ch", "agefi.com",

    # News wires
    "prnewswire.com", "businesswire.com", "globenewswire.com",
    "accesswire.com", "apnews.com",

    # MENA / Africa news
    "financialafrik.com", "agenceecofin.com", "africanmanager.com",
    "afriways.net", "dabafinance.com", "lapresse.tn",
    "managers.tn", "leconomistemaghrebin.com",

    # Market research / stats
    "statista.com", "grandviewresearch.com", "mordorintelligence.com",
    "marketsandmarkets.com", "precedenceresearch.com",
    "alliedmarketresearch.com", "researchandmarkets.com",
    "360marketupdates.com", "technavio.com",

    # Job boards
    "emploi.net", "bayt.com", "rekrute.com", "glassdoor.com",
    "indeed.com", "monster.com", "meetfrank.com", "startup.jobs",
    "emploi-tunisie-travail.com", "tunisieemploi.net",
    "keejob.com", "optioncarriere.tn", "welcometothejungle.com",
    "tanitjobs.com", "farojob.com",

    # Startup ranking
    "startupblink.com", "startupgenome.com", "f6s.com",
    "crunchbase.com", "tracxn.com", "dealroom.co",

    # Lead gen / enrichment tools
    "aeroleads.com", "bitscale.ai", "apollo.io", "zoominfo.com",
    "hunter.io", "lusha.com", "clearbit.com", "seamless.ai",
    "rocketreach.com", "snov.io",

    # SEO / domain stats
    "webstatsdomain.org", "similarweb.com", "semrush.com",
    "ahrefs.com", "moz.com", "alexa.com",

    # Events
    "orioninc.com", "eventbrite.com", "meetup.com",
    "finovate.com", "money2020.com", "sibos.com",
    "parisfintechforum.com", "websummit.com",

    # Review sites (not directories)
    "trustpilot.com", "yelp.com", "sitejabber.com",

    # Legal directories
    "chambers.com", "legal500.com", "lexology.com",

    # Industry associations
    "samenacouncil.org", "gsma.com", "swift.com",
    "swissbanking.ch", "swissfintechinnovations.ch",
    "europeanpaymentscouncil.eu", "eba.europa.eu",
    "openbankingproject.ch", "berlingroup.org",
    "afb.org", "febelfin.be", "bis.org",

    # International orgs
    "worldbank.org", "ebrd.com", "imf.org", "adb.org", "ifc.org",

    # Gov / trade
    "startup.gov.tn", "apii.tn", "tunisie.gov.tn", "gov.tn",
    "trade.gov", "chooseparisregion.org", "economie.gouv.fr", "bct.gov.tn",

    # Education / reference
    "cfte.education", "cairn.info", "wikipedia.org", "wikimedia.org",

    # Misc non-company
    "openbankingtracker.com", "openbankingproject.ch",
    "qorusglobal.com", "decisionsadvisors.com",
    "swissmadesoftware.org", "deindomizil.ch", "asso.fr",

    # Analytics tools (not targets)
    "sas.com", "tableau.com", "qlik.com",
}


# ═══════════════════════════════════════════════════════════════════════════════
# TIER 2: VENDOR-TARGET-ONLY SKIP — blocked when hunting vendors, allowed for end_client
# ═══════════════════════════════════════════════════════════════════════════════

_VENDOR_ONLY_SKIP: set[str] = {
    # ── Big vendor platforms (competitors in vendor search) ──────────────
    "odoo.com", "hubspot.com", "zoho.com", "salesforce.com",
    "microsoft.com", "sap.com", "oracle.com",
    "temenos.com", "finastra.com", "mambu.com", "backbase.com",
    "thoughtmachine.net", "stripe.com", "paypal.com", "adyen.com",
    "fiserv.com", "fis.com", "jackhenry.com", "ncr.com", "dieboldnixdorf.com",

    # ── Big 4 / advisory ─────────────────────────────────────────────────
    "ey.com", "pwc.com", "deloitte.com", "kpmg.com", "bdo.co.za",
    "accenture.com", "mckinsey.com", "bcg.com", "bain.com",
    "oliverwyman.com", "rolandberger.com",

    # ── Large SI / consulting (competitors when vendor-hunting) ──────────
    "cognizant.com", "infosys.com", "tcs.com", "wipro.com",
    "capgemini.com", "atos.com", "soprasteria.com", "cgi.com",
    "dxc.com", "nttdata.com", "hcl.com", "luxoft.com", "talan.com",

    # ── Banks (comprehensive) ────────────────────────────────────────────
    # Global / US / UK
    "jpmorgan.com", "goldmansachs.com", "morganstanley.com",
    "citigroup.com", "citibank.com", "hsbc.com", "barclays.com",
    "standardchartered.com", "wellsfargo.com", "bankofamerica.com",
    "lloydsbankinggroup.com", "natwest.com", "rbs.com",
    # French
    "bnpparibas.com", "invest.bnpparibas", "bpifrance.fr", "bpifrance.net",
    "societegenerale.com", "natixis.com", "labanquepostale.fr",
    "credit-agricole.com", "ca-cib.com", "groupebpce.com",
    "banquepopulaire.fr", "caisse-epargne.fr", "lcl.fr",
    "cic.fr", "banque-france.fr", "credit-mutuel.fr",
    "arkea.com", "bred.fr", "palatine.fr", "axa.fr", "axa.com",
    "boursorama.com", "fortuneo.fr", "monabanq.com", "hellobank.fr",
    # Swiss
    "ubs.com", "credit-suisse.com", "bbva.com", "bbva.ch",
    "swissquote.com", "sygnum.com", "postfinance.ch", "raiffeisen.ch",
    "juliusbaer.com", "lombardodier.com", "pictet.com", "vontobel.com",
    "efginternational.com", "zkb.ch", "bcge.ch",
    "swisslife.com", "helvetia.com",
    # Belgian
    "kbc.be", "kbcbrussels.be", "cbc.be", "belfius.be", "argenta.be",
    "axa.be", "ing.be", "bnpparibasfortis.be", "crelan.be",
    "triodos.be", "keytrade.com",
    # German / Dutch
    "deutschebank.com", "commerzbank.de", "ing.com",
    "rabobank.com", "abnamro.com", "dz-bank.de",
    "sparkasse.de", "volksbank.de",
    # Spanish / Italian
    "santander.com", "unicredit.it", "intesasanpaolo.com",
    "bbva.es", "caixabank.com", "sabadell.com",
    # North African
    "bank-abc.com", "attijaribank.com.tn",
    "bh.com.tn", "stb.com.tn", "bna.tn", "biat.com.tn",
    "amen-bank.com.tn", "ubcitunis.com", "uib.com.tn",
    "bt.com.tn", "bte.com.tn", "abc-bank.tn",
    "bft.com.tn", "tsb.com.tn", "zitouna.com",
    "attijariwafabank.com", "bmcebank.ma", "cdg.ma",
    "bmci.ma", "sgmaroc.com", "creditdumaroc.ma",
    "cih.co.ma", "albaridbank.ma", "qnb.com", "qnbalahli.com",
    "sobflous.tn",

    # ── Neobanks ─────────────────────────────────────────────────────────
    "neon-free.ch", "n26.com", "revolut.com", "monzo.com",
    "chime.com", "nubank.com.br", "bunq.com", "wise.com",
    "starlingbank.com", "cashapp.com", "qonto.com", "shine.fr", "lydia-app.com",

    # ── Online brokers ───────────────────────────────────────────────────
    "degiro.com", "etoro.com", "interactivebrokers.com",
    "saxobank.com", "ig.com", "plus500.com",
    "trade-republic.com", "scalable.capital",

    # ── Payment services (end-user) ──────────────────────────────────────
    "paykassma.com", "paytabs.com",

    # ── Telecoms ─────────────────────────────────────────────────────────
    "swisscom.ch", "orange.com", "orange.fr", "orange.tn",
    "sfr.fr", "bouyguestelecom.fr", "free.fr",
    "proximus.be", "telenet.be", "sunrise.ch", "salt.ch",
    "tunisietelecom.tn", "ooredoo.tn",
}

# ═══════════════════════════════════════════════════════════════════════════════
# TIER 3: DIRECTORIES — not results, but scrape targets for Track B
# ═══════════════════════════════════════════════════════════════════════════════

_CRAWLABLE_DIRECTORIES: set[str] = {
    "clutch.co", "sortlist.com", "techbehemoths.com",
    "appvizer.com", "getapp.com", "softwareadvice.com",
    "g2.com", "capterra.com", "crozdesk.com", "goodfirms.co",
    "designrush.com", "kompass.com", "europages.com",
    "sourceforge.net", "wellfound.com", "producthunt.com",
    "tunisian-startups.com", "magnitt.com", "wamda.com",
    "celge.fr",
}

_SKIP_URL_PATHS: list[str] = [
    "/blog/", "/news/", "/press/", "/press_release/", "/press-release/",
    "/articles/", "/article/", "/statistics/", "/outlook/", "/forecast/",
    "/market-", "/compare/", "/reviews/", "/review/",
    "/jobs/", "/job/", "/careers/", "/hiring/", "/emploi/",
    "/events/", "/event/", "/conference/", "/summit/", "/webinar/",
    "/success-story/", "/case-study/", "/case_study/", "/customer-story/",
    "/directory/", "/ranking/", "/top-", "/top_",
    "/wiki/", "/whitepaper/", "/white-paper/",
    "/awards/", "/award/", "/investors/", "/investor-relations/",
]


# ═══════════════════════════════════════════════════════════════════════════════
# DOMAIN HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

_SECOND_LEVEL_TLDS = {
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk",
    "co.tn", "com.tn", "org.tn", "gov.tn", "nat.tn",
    "co.za", "org.za", "ac.za", "com.au", "org.au", "net.au",
    "co.nz", "org.nz", "co.jp", "or.jp", "ne.jp",
    "co.in", "org.in", "net.in", "com.br", "org.br", "com.mx",
    "co.ke", "or.ke", "com.ng", "com.eg", "com.sa", "com.lb",
    "co.ma", "com.ma", "com.dz", "com.ly", "asso.fr", "gouv.fr", "co.il",
}
_BARE_TLDS = {
    "com", "net", "org", "io", "co", "ch", "fr", "be", "de", "tn",
    "ma", "dz", "uk", "us", "eu", "ai", "app", "dev",
} | _SECOND_LEVEL_TLDS


def _apex(url: str) -> str:
    url = re.sub(r"https?://", "", (url or "").strip().lower())
    host = url.split("/")[0].split(":")[0].split("?")[0].replace("www.", "")
    parts = host.split(".")
    if len(parts) < 2: return ""
    if len(parts) >= 3 and ".".join(parts[-2:]) in _SECOND_LEVEL_TLDS:
        apex = ".".join(parts[-3:])
    else:
        apex = ".".join(parts[-2:])
    if apex in _BARE_TLDS or apex in _SECOND_LEVEL_TLDS: return ""
    if len(apex.split(".")[0]) < 2: return ""
    return apex


def _domain_to_brand(domain: str) -> str:
    name = domain.split(".")[0] if domain else ""
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    return name.replace("-", " ").replace("_", " ").title().strip()


def _should_skip(domain: str, target_type: str) -> bool:
    """Target-type-aware domain filtering."""
    if domain in _ALWAYS_SKIP:
        return True
    if target_type == "vendor" and domain in _VENDOR_ONLY_SKIP:
        return True
    # For end_client and mixed: VENDOR_ONLY_SKIP domains are ALLOWED
    return False


def _is_directory(domain: str) -> bool:
    return domain in _CRAWLABLE_DIRECTORIES


# ═══════════════════════════════════════════════════════════════════════════════
# HTML PARSING
# ═══════════════════════════════════════════════════════════════════════════════

def _parse_page(html: str) -> dict:
    r = {
        "og_site_name": "", "meta_description": "", "h1": "",
        "page_text": "", "title_tag": "",
        "has_demo_link": False, "has_pricing_link": False,
        "has_product_link": False, "has_contact_link": False,
        "has_about_link": False, "has_partner_link": False,
        "external_links": [],
    }
    if not html: return r
    try:
        soup = BeautifulSoup(html, "html.parser")
        t = soup.find("title")
        if t: r["title_tag"] = t.get_text(strip=True)[:200]
        og = soup.find("meta", property="og:site_name")
        if og and og.get("content"): r["og_site_name"] = og["content"].strip()
        desc = soup.find("meta", attrs={"name": "description"})
        if desc and desc.get("content"): r["meta_description"] = desc["content"].strip()[:500]
        h1 = soup.find("h1")
        if h1: r["h1"] = h1.get_text(strip=True)[:200]

        links = [a.get_text(strip=True).lower() for a in soup.find_all("a")]
        hrefs = [a.get("href", "").lower() for a in soup.find_all("a")]
        nav = " ".join(links + hrefs)
        r["has_demo_link"] = any(k in nav for k in ["demo", "request demo", "book a demo", "free trial", "essai gratuit", "try free", "start free"])
        r["has_pricing_link"] = any(k in nav for k in ["pricing", "tarif", "plans", "/pricing"])
        r["has_product_link"] = any(k in nav for k in ["product", "produit", "features", "solutions", "platform", "/product", "/features", "/solutions"])
        r["has_contact_link"] = any(k in nav for k in ["contact", "get in touch", "nous contacter", "/contact"])
        r["has_about_link"] = any(k in nav for k in ["about", "about us", "à propos", "/about"])
        r["has_partner_link"] = any(k in nav for k in ["partner", "partenaire", "alliances", "/partners", "become a partner"])

        for a in soup.find_all("a", href=True):
            href = a["href"]
            if href.startswith("http"):
                d = _apex(href)
                if d and d not in _ALWAYS_SKIP and not _is_directory(d):
                    r["external_links"].append({"url": href, "domain": d, "text": a.get_text(strip=True)[:100]})

        for tag in soup(["script", "style", "nav", "footer", "head", "noscript", "iframe", "aside", "header"]):
            tag.decompose()
        text = soup.get_text(separator=" ", strip=True)
        r["page_text"] = re.sub(r"\s{2,}", " ", text)[:6000]
    except Exception: pass
    return r


# ═══════════════════════════════════════════════════════════════════════════════
# NAME EXTRACTION
# ═══════════════════════════════════════════════════════════════════════════════

def _extract_name(title: str, domain: str, page: dict) -> tuple[str, float]:
    og = page.get("og_site_name", "").strip()
    brand = _domain_to_brand(domain)
    if og and 2 <= len(og) <= 60 and og.lower() not in {"home", "welcome", "solutions", "services", "platform", "accueil"}:
        return og, 0.9
    if title:
        for sep in [" | ", " - ", " – ", " — ", ": "]:
            if sep in title:
                segs = [s.strip() for s in title.split(sep) if 2 <= len(s.strip()) <= 55]
                if segs:
                    dt = set(re.split(r"[\.\-\_]", domain.split(".")[0].lower()))
                    scored = [(len(dt & set(re.split(r"[\s\-\_]+", s.lower()))), len(s), s) for s in segs]
                    scored.sort(key=lambda x: (-x[0], x[1]))
                    if scored[0][0] > 0: return scored[0][2], 0.75
                    b = scored[0][2]
                    if not any(re.search(p, b, re.IGNORECASE) for p in [r"^(the |a |le |la )", r"(software|solution|platform)s?\s+(for|de|en)"]):
                        return b, 0.5
                break
    if brand and len(brand) >= 2: return brand, 0.4
    return domain.split(".")[0].title(), 0.3


# ═══════════════════════════════════════════════════════════════════════════════
# ENTITY CLASSIFICATION
# ═══════════════════════════════════════════════════════════════════════════════

_VENDOR_SIGNALS = [
    "our platform", "our solution", "our product", "our software", "our api",
    "notre plateforme", "notre solution", "notre produit",
    "our clients", "our customers", "nos clients",
    "trusted by", "used by", "chosen by", "powering",
    "request a demo", "book a demo", "get started", "pricing", "tarifs",
    "free trial", "essai gratuit",
    "partner with us", "become a partner", "partner program",
    "system integrator", "integration partner", "channel partner",
    "new release", "changelog", "roadmap", "product update",
]
_ENDUSER_SIGNALS = [
    "open an account", "ouvrir un compte", "savings account", "compte épargne",
    "mortgage", "personal loan", "credit card application", "carte bancaire",
    "internet banking", "e-banking login", "mobile banking app",
    "atm locator", "branch locator", "find a branch", "nos agences",
    "deposit", "withdrawal", "virement", "interest rate", "iban", "rib",
    "trade stocks", "buy shares", "trade forex", "invest now", "start trading",
    "courtage", "bourse en ligne", "cfd trading",
    "mobile plan", "forfait mobile", "fibre optique", "5g coverage", "roaming",
    "insurance policy", "assurance auto", "file a claim",
    "send money", "transfert d'argent", "mobile money", "recharge", "airtime",
]
_ASSOCIATION_SIGNALS = [
    "association", "consortium", "council", "federation", "foundation",
    "working group", "our members", "membership", "industry body",
    "standard", "specification", "fédération", "groupement",
]


def _classify_entity(text: str, domain: str) -> dict:
    t = text.lower()
    vh = sum(1 for s in _VENDOR_SIGNALS if s in t)
    eh = sum(1 for s in _ENDUSER_SIGNALS if s in t)
    ah = sum(1 for s in _ASSOCIATION_SIGNALS if s in t)

    type_scores = {
        "bank": sum(1 for k in ["account", "compte", "mortgage", "loan", "deposit", "branch", "agence", "iban", "rib", "banking app", "internet banking"] if k in t),
        "broker": sum(1 for k in ["trade", "trading", "broker", "courtage", "invest now", "forex", "bourse en ligne", "cfd"] if k in t),
        "telecom": sum(1 for k in ["mobile plan", "forfait", "fibre", "5g", "roaming", "data plan"] if k in t),
        "insurance": sum(1 for k in ["insurance", "assurance", "claim", "sinistre"] if k in t),
        "money_transfer": sum(1 for k in ["send money", "transfert", "mobile money", "recharge", "airtime"] if k in t),
    }
    best = max(type_scores, key=type_scores.get)
    eut = best if type_scores[best] >= 2 else None
    is_assoc = ah >= 2 or (ah >= 1 and domain.endswith((".org", ".ch")) and vh == 0)

    if eh >= 3 and vh <= 1: vc = 0.05
    elif eh >= 1 and vh == 0: vc = 0.15
    elif vh >= 4: vc = 0.95
    elif vh >= 2: vc = 0.75
    elif vh >= 1: vc = 0.5
    else: vc = 0.3
    if is_assoc: vc = min(vc, 0.1)

    return {"vendor_confidence": round(vc, 2), "end_user_type": eut, "is_association": is_assoc}


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY SCORING
# ═══════════════════════════════════════════════════════════════════════════════

_PRODUCT_KW = [
    "saas", "software", "platform", "api", "cloud", "solution",
    "logiciel", "plateforme", "dashboard", "module",
    "core banking", "digital banking", "payment", "open banking",
    "crm", "erp", "automation", "analytics", "fintech", "regtech",
    "integration", "deployment", "sdk", "microservices", "middleware",
]
_COMMERCIAL_KW = [
    "demo", "trial", "pricing", "contact sales", "get started",
    "request a demo", "free trial", "tarifs", "customers", "case study",
]


def _score_company(page: dict, snippet: str, entity: dict) -> dict:
    text = f"{page.get('page_text', '')} {snippet} {page.get('meta_description', '')}".lower()
    score = 0.0
    pkw = [k for k in _PRODUCT_KW if k in text]
    if len(pkw) >= 3: score += 0.25
    elif len(pkw) >= 1: score += 0.1
    if any(k in text for k in _COMMERCIAL_KW): score += 0.15
    nav = 0
    if page.get("has_demo_link"): nav += 0.15
    if page.get("has_pricing_link"): nav += 0.1
    if page.get("has_product_link"): nav += 0.1
    if page.get("has_partner_link"): nav += 0.1
    if page.get("has_about_link"): nav += 0.05
    if page.get("has_contact_link"): nav += 0.05
    score += min(nav, 0.25)
    vc = entity.get("vendor_confidence", 0.3)
    if vc >= 0.7: score += 0.25
    elif vc >= 0.4: score += 0.1
    elif vc <= 0.15: score -= 0.3
    if entity.get("is_association"): score -= 0.3
    if len(page.get("page_text", "")) < 100: score -= 0.1
    c = round(max(0, min(1, score)), 2)
    return {"company_score": c, "is_likely_company": c >= 0.2, "product_keywords": pkw[:10]}


# ═══════════════════════════════════════════════════════════════════════════════
# ENRICHMENT
# ═══════════════════════════════════════════════════════════════════════════════

def _enrich(text: str, domain: str) -> dict:
    tld_map = {".fr": "France", ".ch": "Switzerland", ".de": "Germany", ".be": "Belgium",
               ".lu": "Luxembourg", ".nl": "Netherlands", ".tn": "Tunisia", ".ma": "Morocco",
               ".dz": "Algeria", ".uk": "United Kingdom", ".it": "Italy", ".es": "Spain",
               ".ee": "Estonia", ".se": "Sweden", ".ie": "Ireland"}
    hq = None
    for tld, c in tld_map.items():
        if domain.endswith(tld): hq = c; break
    if not hq:
        geo = {"France": [r"\bparis\b", r"\bfrance\b"], "Switzerland": [r"\bzurich\b", r"\bgeneva\b", r"\bsuisse\b"],
               "Tunisia": [r"\btunis\b", r"\btunisi"], "Morocco": [r"\bcasablanca\b", r"\bmaroc\b"],
               "Belgium": [r"\bbrussels\b", r"\bbruxelles\b"], "Luxembourg": [r"\bluxembourg\b"],
               "Germany": [r"\bberlin\b", r"\bfrankfurt\b", r"\bgermany\b"], "Estonia": [r"\btallinn\b"]}
        tl = text[:3000].lower()
        for country, pats in geo.items():
            if any(re.search(p, tl) for p in pats): hq = country; break
    founded = None
    for p in [r"(?:founded|established|since|créée?|fondée?)\s+(?:in\s+)?(\d{4})", r"(\d{4})\s*[-–—]\s*(?:present|today)"]:
        m = re.search(p, text[:3000], re.IGNORECASE)
        if m:
            y = int(m.group(1))
            if 1970 <= y <= 2026: founded = y; break
    emp = None
    for p in [r"(\d[\d,]*\+?)\s*(?:employees|collaborat|staff|people|salariés)", r"(?:team of|équipe de)\s*(\d[\d,]*\+?)"]:
        m = re.search(p, text[:3000], re.IGNORECASE)
        if m: emp = m.group(0).strip()[:80]; break
    li = None
    m = re.search(r"linkedin\.com/company/([\w\-]+)", text or "")
    if m: li = f"https://www.linkedin.com/company/{m.group(1)}"
    ind_map = {
        "Core Banking": ["core banking", "banking platform", "banking system"],
        "Digital Banking": ["digital banking", "banking-as-a-service", "baas"],
        "Open Banking / API": ["open banking", "api banking", "psd2"],
        "Payments": ["payment orchestration", "payment processing", "payment gateway", "card issuing"],
        "RegTech": ["regtech", "compliance software", "kyc", "aml", "fraud detection"],
        "WealthTech": ["wealthtech", "asset management platform"],
        "InsurTech": ["insurtech", "insurance software"],
        "Lending": ["lending platform", "credit scoring", "loan origination"],
        "Treasury": ["treasury management", "cash management"],
        "ERP": ["erp", "enterprise resource"], "CRM": ["crm", "marketing automation"],
        "IT Services": ["system integrator", "it services", "intégrateur", "consulting"],
        "Data / AI": ["data analytics", "business intelligence", "ai platform", "machine learning"],
        "Cloud / Infra": ["cloud platform", "cloud migration", "devops", "infrastructure"],
        "Retail Banking": ["retail banking", "banque de détail"],
        "Corporate Banking": ["corporate banking", "banque d'entreprise"],
        "Telecom": ["telecommunications", "telecom operator", "opérateur"],
        "E-commerce": ["e-commerce", "marketplace", "online retail"],
        "Fintech": ["fintech"],
    }
    tl = text[:4000].lower()
    best_ind, best_len = None, 0
    for ind, kws in ind_map.items():
        for kw in kws:
            if kw in tl and len(kw) > best_len: best_ind, best_len = ind, len(kw)
    return {"headquarters_country": hq, "founded_year": founded, "employee_signal": emp, "linkedin_url": li, "industry": best_ind}


def _is_noise_page(title: str, url: str) -> bool:
    BAD = ["top 10", "top 20", "top 5", "list of", "best ", "rankings", "compare", "comparison",
           " vs ", "market report", "market size", "revenue forecast", "industry report", "statistics",
           "overview of", "jobs in ", "offres d'emploi", "how to", "what is", "guide to",
           "award", "winners announced", "top companies", "top startups"]
    t, u = title.lower(), url.lower()
    return any(b in t for b in BAD) or any(f in u for f in _SKIP_URL_PATHS)


def _is_pdf(url: str) -> bool:
    u = url.lower()
    return u.endswith(".pdf") or ".blob.core.windows.net" in u or "/getmedia/" in u


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 1: search_companies — target_type-aware
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def search_companies(query: str, max_results: int = 10, target_type: str = "vendor") -> dict:
    """
    Track A: Direct Tavily search. target_type controls which domains are blocked:
    - "vendor": blocks banks, telecoms, enterprises (they're customers, not leads)
    - "end_client": allows banks, telecoms, enterprises (they ARE the leads)
    - "mixed": allows everything except always-skip
    """
    try:
        resp = _client.search(query=query, search_depth="advanced",
                              max_results=min(max_results, 15),
                              include_answer=True, include_raw_content=True)
    except Exception as e:
        error_msg = f"Tavily API Error: {str(e)}"
        print(f"   ⚠ {error_msg}")
        return {"query": query, "error": error_msg, "direct_results": [], "directory_hits": []}

    seen: set[str] = set()
    direct_results: list[dict] = []
    directory_hits: list[dict] = []

    for r in resp.get("results", []):
        url, title = r.get("url", ""), r.get("title", "")
        snippet = r.get("content", "")
        raw = r.get("raw_content") or ""
        if _is_pdf(url): continue
        domain = _apex(url)
        if not domain: continue
        if _is_directory(domain):
            directory_hits.append({"url": url, "domain": domain, "title": title})
            continue
        if _should_skip(domain, target_type) or domain in seen: continue
        if _is_noise_page(title, url): continue
        seen.add(domain)

        page = _parse_page(raw)
        full = f"{title} {page.get('page_text', '')} {snippet} {page.get('meta_description', '')}"
        name, nc = _extract_name(title, domain, page)
        entity = _classify_entity(full, domain)
        scoring = _score_company(page, snippet, entity)
        enrichment = _enrich(full, domain)

        direct_results.append({
            "name": name, "name_confidence": nc,
            "website": f"https://{domain}", "domain": domain, "source_url": url,
            "company_score": scoring["company_score"],
            "is_likely_company": scoring["is_likely_company"],
            "product_keywords": scoring["product_keywords"],
            "vendor_confidence": entity["vendor_confidence"],
            "end_user_type": entity["end_user_type"],
            "is_association": entity["is_association"],
            "description": (page.get("meta_description") or snippet)[:400],
            **enrichment,
        })

    return {"query": query, "answer": resp.get("answer", ""),
            "direct_results": direct_results, "directory_hits": directory_hits}


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 2: extract_companies_from_page
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def extract_companies_from_page(url: str) -> dict:
    """Track B: Scrape a directory page, extract company names + URLs."""
    candidates: list[dict] = []
    seen: set[str] = set()
    try:
        resp = _client.extract(urls=[url])
        results = resp.get("results", [])
        if results:
            page = _parse_page(results[0].get("raw_content", ""))
            for link in page.get("external_links", []):
                d = link["domain"]
                if d in seen or d in _ALWAYS_SKIP or _is_directory(d): continue
                seen.add(d)
                candidates.append({"name": link["text"] or _domain_to_brand(d),
                                   "website": f"https://{d}", "domain": d,
                                   "source": url, "source_type": "directory_scrape"})
    except Exception: pass
    if not candidates:
        try:
            with httpx.Client(timeout=_HTTP_TIMEOUT, follow_redirects=True) as client:
                r = client.get(url, headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code == 200:
                    page = _parse_page(r.text)
                    for link in page.get("external_links", []):
                        d = link["domain"]
                        if d in seen or d in _ALWAYS_SKIP or _is_directory(d): continue
                        seen.add(d)
                        candidates.append({"name": link["text"] or _domain_to_brand(d),
                                           "website": f"https://{d}", "domain": d,
                                           "source": url, "source_type": "directory_scrape"})
        except Exception: pass
    return {"url": url, "companies_found": len(candidates), "candidates": candidates}


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 3: scrape_homepage
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def scrape_homepage(url: str) -> dict:
    """Deep homepage scrape for a single company. Returns structured profile."""
    domain = _apex(url)
    if not domain: return {"error": "invalid URL", "url": url}
    html = ""
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT, follow_redirects=True) as client:
            r = client.get(url if url.startswith("http") else f"https://{url}",
                           headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200: html = r.text
    except Exception: pass
    if not html or len(html) < 500:
        try:
            resp = _client.extract(urls=[url if url.startswith("http") else f"https://{url}"])
            results = resp.get("results", [])
            if results: html = results[0].get("raw_content", "")
        except Exception: pass
    if not html: return {"error": "fetch_failed", "url": url, "domain": domain}
    page = _parse_page(html)
    full = f"{page.get('title_tag', '')} {page.get('page_text', '')} {page.get('meta_description', '')}"
    name, nc = _extract_name(page.get("title_tag", ""), domain, page)
    entity = _classify_entity(full, domain)
    scoring = _score_company(page, "", entity)
    enrichment = _enrich(full, domain)
    return {"domain": domain, "name": name, "name_confidence": nc,
            "website": f"https://{domain}", "company_score": scoring["company_score"],
            "is_likely_company": scoring["is_likely_company"],
            "product_keywords": scoring["product_keywords"],
            "vendor_confidence": entity["vendor_confidence"],
            "end_user_type": entity["end_user_type"],
            "is_association": entity["is_association"],
            "description": page.get("meta_description", "")[:400],
            "h1": page.get("h1", ""),
            "page_text_preview": page.get("page_text", "")[:1500],
            **enrichment}


# ═══════════════════════════════════════════════════════════════════════════════
# TOOL 4: search_linkedin_url
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def search_linkedin_url(company_name: str, country: str = "") -> dict:
    """Find LinkedIn /company/ page, verified by name matching."""
    if not company_name or len(company_name) < 2: return {"linkedin_url": None}
    STOP = {"the", "and", "or", "of", "for", "in", "tn", "sa", "ltd", "llc", "inc", "group", "holding", "company", "solutions"}
    tokens = [t.lower() for t in re.split(r"[\s\-\_]+", company_name) if len(t) > 2 and t.lower() not in STOP]
    query = f'site:linkedin.com/company "{company_name}"'
    if country: query += f" {country}"
    try:
        resp = _client.search(query=query, max_results=5, search_depth="basic")
        for r in resp.get("results", []):
            m = re.search(r"linkedin\.com/company/([\w\-]+)", r.get("url", ""))
            if m:
                slug = m.group(1).lower()
                if any(tok in slug or tok in r.get("title", "").lower() for tok in tokens):
                    return {"linkedin_url": f"https://www.linkedin.com/company/{slug}"}
    except Exception: pass
    return {"linkedin_url": None}


# ═══════════════════════════════════════════════════════════════════════════════
# SERVICE
# ═══════════════════════════════════════════════════════════════════════════════

class SearchService:
    def __init__(self):
        self.client = _client
        print("✅ SearchService v9 — target_type-aware filtering (3-tier blocklist)")
    def get_tools(self) -> list:
        return [search_companies, extract_companies_from_page, scrape_homepage, search_linkedin_url]

search_service = SearchService()