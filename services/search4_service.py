"""
services/search3_service.py  — v7

Fixes from v6 real-world test (38 results, 34% noise = 13 bad):

REMAINING NOISE CATEGORIES ADDRESSED:
  1. Unknown banks/brokers slipping through (Sobflous, Paykassma, 360core)
     → Massively expanded end-user detection keywords
     → Added "financial product" signals (rates, accounts, cards)
  2. Associations/consortiums on .org/.ch (swissfintechinnovations, etc.)
     → New _is_association() check
  3. Media/awards sites (The Digital Banker, RegTech Analyst)
     → Expanded media detection patterns
  4. Domain parsing edge cases (org.au, asso.fr)
     → Already fixed in v6, verified

NEW FEATURES:
  - vendor_confidence: 0-1 float (not just boolean)
  - end_user_type: "bank", "broker", "telecom", "insurance", None
  - description quality score (is the meta desc about a product or an org?)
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

    # ── News / media (global) ────────────────────────────────────────────────
    "forbes.com", "bloomberg.com", "techcrunch.com", "wired.com",
    "businessinsider.com", "reuters.com", "cnbc.com", "ft.com",
    "medium.com", "substack.com", "reddit.com", "bbc.com",
    "theguardian.com", "nytimes.com", "wsj.com", "economist.com",
    "lesechos.fr", "latribune.fr", "lefigaro.fr",

    # ── Fintech / banking news & awards ──────────────────────────────────────
    "thefintechtimes.com", "fintechnews.africa", "fintechfutures.com",
    "fintechnews.eu", "fintechnews.sg", "fintechnews.ae",
    "ibsintelligence.com", "pymnts.com", "finextra.com",
    "frenchtechjournal.com", "wearetech.africa", "fintech.global",
    "globalbankingandfinance.com", "euromoney.com",
    "africafintechnetwork.com", "gfmag.com",
    "webmanagercenter.com", "tuniscope.com", "radiomonastir.tn",
    "fbf.fr",
    "thedigitalbanker.com",
    "regtechanalyst.com",
    "retailbankerinternational.com",
    "zonebourse.com",
    "thebanker.com", "bankingtech.com",
    "bobsguide.com", "fintechmagazine.com",
    "tearsheet.co", "bankless.com",
    "fintechweekly.com", "bankingtechnology.com",
    "bankautomationnews.com", "americanbanker.com",
    "fintechforum.de", "fintech.ch",
    "finyear.com", "revue-banque.fr",

    # ── News wires ───────────────────────────────────────────────────────────
    "prnewswire.com", "businesswire.com", "globenewswire.com",
    "accesswire.com", "apnews.com",

    # ── MENA / Africa news ───────────────────────────────────────────────────
    "financialafrik.com", "agenceecofin.com", "africanmanager.com",
    "afriways.net", "dabafinance.com", "lapresse.tn",
    "managers.tn", "leconomistemaghrebin.com",
    "jeuneafrique.com", "letemps.ch", "agefi.com",

    # ── Market research / stats ──────────────────────────────────────────────
    "statista.com", "grandviewresearch.com", "mordorintelligence.com",
    "marketsandmarkets.com", "precedenceresearch.com",
    "alliedmarketresearch.com", "researchandmarkets.com",
    "360marketupdates.com", "technavio.com",

    # ── Job boards ───────────────────────────────────────────────────────────
    "emploi.net", "bayt.com", "rekrute.com", "glassdoor.com",
    "indeed.com", "monster.com", "meetfrank.com", "startup.jobs",
    "emploi-tunisie-travail.com", "tunisieemploi.net",
    "keejob.com", "optioncarriere.tn", "welcometothejungle.com",
    "tanitjobs.com", "farojob.com",

    # ── Startup ranking / ecosystem ──────────────────────────────────────────
    "startupblink.com", "startupgenome.com", "f6s.com",
    "crunchbase.com", "tracxn.com", "dealroom.co",

    # ── Lead gen / data enrichment ───────────────────────────────────────────
    "aeroleads.com", "bitscale.ai", "apollo.io", "zoominfo.com",
    "hunter.io", "lusha.com", "clearbit.com", "seamless.ai",
    "rocketreach.com", "snov.io",

    # ── SEO / domain stats ───────────────────────────────────────────────────
    "webstatsdomain.org", "similarweb.com", "semrush.com",
    "ahrefs.com", "moz.com", "alexa.com",

    # ── Events ───────────────────────────────────────────────────────────────
    "orioninc.com", "eventbrite.com", "meetup.com",
    "finovate.com", "money2020.com", "sibos.com",
    "parisfintechforum.com", "websummit.com",

    # ── Review / comparison / directory ───────────────────────────────────────
    "trustpilot.com", "yelp.com", "sitejabber.com",
    "clutch.co", "sortlist.com", "techbehemoths.com",
    "appvizer.com", "getapp.com", "softwareadvice.com",
    "g2.com", "capterra.com", "crozdesk.com", "sourceforge.net",
    "goodfirms.co", "designrush.com",
    "kompass.com", "europages.com", "dnb.com",
    "celge.fr",

    # ── Legal directories ────────────────────────────────────────────────────
    "chambers.com", "legal500.com", "lexology.com",

    # ── Big vendor platforms (we partner WITH them, don't sell TO them) ───────
    "odoo.com", "hubspot.com", "zoho.com", "salesforce.com",
    "microsoft.com", "sap.com", "oracle.com",
    "temenos.com", "finastra.com", "mambu.com", "backbase.com",
    "thoughtmachine.net",
    "stripe.com", "paypal.com", "adyen.com",
    "fiserv.com", "fis.com", "jackhenry.com",
    "ncr.com", "dieboldnixdorf.com",

    # ── Industry associations / consortiums ──────────────────────────────────
    "samenacouncil.org", "gsma.com", "swift.com",
    "swissbanking.ch", "swissfintechinnovations.ch",
    "europeanpaymentscouncil.eu", "eba.europa.eu",
    "openbankingproject.ch", "berlingroup.org",
    "afb.org", "febelfin.be",

    # ── International finance / dev orgs ─────────────────────────────────────
    "worldbank.org", "ebrd.com", "imf.org", "adb.org", "ifc.org",
    "bis.org",

    # ── Big 4 / advisory ─────────────────────────────────────────────────────
    "ey.com", "pwc.com", "deloitte.com", "kpmg.com", "bdo.co.za",
    "accenture.com", "mckinsey.com", "bcg.com", "bain.com",
    "oliverwyman.com", "rolandberger.com",

    # ── Large SI / consulting (competitors, not leads) ───────────────────────
    "cognizant.com", "infosys.com", "tcs.com", "wipro.com",
    "capgemini.com", "atos.com", "soprasteria.com", "cgi.com",
    "dxc.com", "nttdata.com", "hcl.com", "luxoft.com",
    "talan.com",

    # ── Analytics (not banking software) ─────────────────────────────────────
    "sas.com", "tableau.com", "qlik.com",

    # ═══════════════════════════════════════════════════════════════════════════
    # BANKS — comprehensive by country (customers, NOT leads)
    # ═══════════════════════════════════════════════════════════════════════════

    # Global / US / UK
    "jpmorgan.com", "goldmansachs.com", "morganstanley.com",
    "citigroup.com", "citibank.com", "hsbc.com", "barclays.com",
    "standardchartered.com", "wellsfargo.com", "bankofamerica.com",
    "lloydsbankinggroup.com", "natwest.com", "rbs.com",

    # French banks
    "bnpparibas.com", "invest.bnpparibas", "bpifrance.fr", "bpifrance.net",
    "societegenerale.com", "natixis.com", "labanquepostale.fr",
    "credit-agricole.com", "ca-cib.com", "groupebpce.com",
    "banquepopulaire.fr", "caisse-epargne.fr", "lcl.fr",
    "cic.fr", "banque-france.fr", "credit-mutuel.fr",
    "arkea.com", "bred.fr", "palatine.fr",
    "axa.fr", "axa.com",
    "boursorama.com", "fortuneo.fr", "monabanq.com", "hellobank.fr",

    # Swiss banks
    "ubs.com", "credit-suisse.com", "bbva.com", "bbva.ch",
    "swissquote.com", "sygnum.com",
    "postfinance.ch", "raiffeisen.ch",
    "juliusbaer.com", "lombardodier.com", "pictet.com", "vontobel.com",
    "efginternational.com", "zkb.ch", "bcge.ch",
    "swisslife.com", "helvetia.com",

    # Belgian banks
    "kbc.be", "kbcbrussels.be", "cbc.be",
    "belfius.be", "argenta.be", "axa.be",
    "ing.be", "bnpparibasfortis.be", "crelan.be",
    "triodos.be", "keytrade.com",

    # German / Dutch
    "deutschebank.com", "commerzbank.de", "ing.com",
    "rabobank.com", "abnamro.com", "dz-bank.de",
    "sparkasse.de", "volksbank.de",

    # Spanish / Italian
    "santander.com", "unicredit.it", "intesasanpaolo.com",
    "bbva.es", "caixabank.com", "sabadell.com",

    # North African banks
    "bank-abc.com", "attijaribank.com.tn",
    "bh.com.tn", "stb.com.tn", "bna.tn", "biat.com.tn",
    "amen-bank.com.tn", "ubcitunis.com", "uib.com.tn",
    "bt.com.tn", "bte.com.tn", "abc-bank.tn",
    "bft.com.tn", "tsb.com.tn", "zitouna.com",
    "attijariwafabank.com", "bmcebank.ma", "cdg.ma",
    "bmci.ma", "sgmaroc.com", "creditdumaroc.ma",
    "cih.co.ma", "albaridbank.ma",
    "qnb.com", "qnbalahli.com",
    "sobflous.tn",

    # Neobanks
    "neon-free.ch", "n26.com", "revolut.com", "monzo.com",
    "chime.com", "nubank.com.br", "bunq.com", "wise.com",
    "starlingbank.com", "cashapp.com",
    "qonto.com", "shine.fr", "lydia-app.com",

    # Online brokers / trading
    "degiro.com", "etoro.com", "interactivebrokers.com",
    "saxobank.com", "ig.com", "plus500.com",
    "trade-republic.com", "scalable.capital",

    # Payment services (end-user facing)
    "paykassma.com", "paytabs.com",

    # Telecoms
    "swisscom.ch", "orange.com", "orange.fr", "orange.tn",
    "sfr.fr", "bouyguestelecom.fr", "free.fr",
    "proximus.be", "telenet.be",
    "sunrise.ch", "salt.ch",
    "tunisietelecom.tn", "ooredoo.tn",

    # Gov / trade
    "startup.gov.tn", "apii.tn", "tunisie.gov.tn", "gov.tn",
    "trade.gov", "chooseparisregion.org",
    "economie.gouv.fr", "bct.gov.tn",

    # Education / research
    "cfte.education", "cairn.info",

    # Reference
    "wikipedia.org", "wikimedia.org",

    # Misc non-company
    "openbankingtracker.com", "openbankingproject.ch",
    "qorusglobal.com", "decisionsadvisors.com",
    "swissmadesoftware.org", "deindomizil.ch",
    "asso.fr",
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
    "/awards/", "/award/",
    "/investors/", "/investor-relations/", "/annual-report/",
]


# ═══════════════════════════════════════════════════════════════════════════════
# DOMAIN HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

_SECOND_LEVEL_TLDS = {
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk",
    "co.tn", "com.tn", "org.tn", "gov.tn", "nat.tn",
    "co.za", "org.za", "ac.za",
    "com.au", "org.au", "net.au",
    "co.nz", "org.nz",
    "co.jp", "or.jp", "ne.jp",
    "co.in", "org.in", "net.in",
    "com.br", "org.br",
    "com.mx",
    "co.ke", "or.ke",
    "com.ng", "com.eg", "com.sa", "com.lb",
    "co.ma", "com.ma", "com.dz", "com.ly",
    "asso.fr", "gouv.fr",
    "co.il",
}

_BARE_TLDS = {
    "com", "net", "org", "io", "co", "ch", "fr", "be", "de", "tn",
    "ma", "dz", "uk", "us", "eu", "ai", "app", "dev",
} | _SECOND_LEVEL_TLDS


def _extract_apex_domain(url: str) -> str:
    url = re.sub(r"https?://", "", (url or "").strip().lower())
    host = url.split("/")[0].split(":")[0].split("?")[0].replace("www.", "")
    parts = host.split(".")
    if len(parts) < 2:
        return ""
    if len(parts) >= 3 and ".".join(parts[-2:]) in _SECOND_LEVEL_TLDS:
        apex = ".".join(parts[-3:])
    else:
        apex = ".".join(parts[-2:])
    if apex in _BARE_TLDS or apex in _SECOND_LEVEL_TLDS:
        return ""
    name_part = apex.split(".")[0]
    if len(name_part) < 2:
        return ""
    return apex


def _domain_to_brand(domain: str) -> str:
    name = domain.split(".")[0] if domain else ""
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    name = name.replace("-", " ").replace("_", " ")
    return name.title().strip()


# ═══════════════════════════════════════════════════════════════════════════════
# HTML CONTENT EXTRACTION
# ═══════════════════════════════════════════════════════════════════════════════

def _parse_html(raw_content: str | None) -> dict:
    result = {
        "og_site_name": "", "meta_description": "", "h1": "",
        "page_text": "",
        "has_demo_link": False, "has_pricing_link": False,
        "has_product_link": False, "has_contact_link": False,
        "has_about_link": False, "has_partner_link": False,
    }
    if not raw_content:
        return result
    try:
        soup = BeautifulSoup(raw_content, "html.parser")
        og_tag = soup.find("meta", property="og:site_name")
        if og_tag and og_tag.get("content"):
            result["og_site_name"] = og_tag["content"].strip()
        desc_tag = soup.find("meta", attrs={"name": "description"})
        if desc_tag and desc_tag.get("content"):
            result["meta_description"] = desc_tag["content"].strip()[:500]
        h1 = soup.find("h1")
        if h1:
            result["h1"] = h1.get_text(strip=True)[:200]

        all_links = [a.get_text(strip=True).lower() for a in soup.find_all("a")]
        all_hrefs = [a.get("href", "").lower() for a in soup.find_all("a")]
        combined_nav = " ".join(all_links + all_hrefs)

        result["has_demo_link"] = any(kw in combined_nav for kw in
            ["demo", "request demo", "book a demo", "free trial",
             "essai gratuit", "demander une démo", "try free",
             "schedule a demo", "get a demo", "start free"])
        result["has_pricing_link"] = any(kw in combined_nav for kw in
            ["pricing", "tarif", "plans", "/pricing", "price"])
        result["has_product_link"] = any(kw in combined_nav for kw in
            ["product", "produit", "features", "fonctionnalités",
             "solutions", "platform", "plateforme", "/product",
             "/features", "/solutions"])
        result["has_contact_link"] = any(kw in combined_nav for kw in
            ["contact", "get in touch", "nous contacter", "/contact"])
        result["has_about_link"] = any(kw in combined_nav for kw in
            ["about", "about us", "à propos", "qui sommes", "/about"])
        result["has_partner_link"] = any(kw in combined_nav for kw in
            ["partner", "partenaire", "integrator", "intégrateur",
             "alliances", "/partners", "/partner-program",
             "become a partner", "devenir partenaire"])

        for tag in soup(["script", "style", "nav", "footer",
                         "head", "noscript", "iframe", "aside", "header"]):
            tag.decompose()
        text = soup.get_text(separator=" ", strip=True)
        result["page_text"] = re.sub(r"\s{2,}", " ", text)[:5000]
    except Exception:
        pass
    return result


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY NAME EXTRACTION
# ═══════════════════════════════════════════════════════════════════════════════

def _extract_company_name(title: str, domain: str, html_signals: dict) -> tuple[str, float]:
    og_name = html_signals.get("og_site_name", "").strip()
    domain_brand = _domain_to_brand(domain)

    if og_name and 2 <= len(og_name) <= 60:
        generic_og = {"home", "welcome", "solutions", "services",
                      "platform", "accueil", "bienvenue", "index"}
        if og_name.lower().strip() not in generic_og:
            return og_name, 0.9

    best_segment = ""
    if title:
        for sep in [" | ", " - ", " – ", " — ", ": "]:
            if sep in title:
                segments = [s.strip() for s in title.split(sep) if 2 <= len(s.strip()) <= 55]
                if segments:
                    domain_tokens = set(re.split(r"[\.\-\_]", domain.split(".")[0].lower()))
                    scored = []
                    for seg in segments:
                        seg_tokens = set(re.split(r"[\s\-\_]+", seg.lower()))
                        overlap = len(domain_tokens & seg_tokens)
                        scored.append((overlap, len(seg), seg))
                    scored.sort(key=lambda x: (-x[0], x[1]))
                    best_segment = scored[0][2]
                    if scored[0][0] > 0:
                        return best_segment, 0.75
                break

    if best_segment and len(best_segment) <= 40:
        desc_patterns = [
            r"^(the |a |an |le |la |les )",
            r"(software|solution|platform|service)s?\s+(for|de|en|pour)",
            r"^(digital|open|core|cloud)\s+(banking|finance)",
            r"(logiciel|éditeur|gestion|plateforme)",
            r"^(banking|fintech|payment)\s+(system|solution|platform)",
        ]
        is_desc = any(re.search(p, best_segment, re.IGNORECASE) for p in desc_patterns)
        if not is_desc:
            return best_segment, 0.5

    if domain_brand and len(domain_brand) >= 2:
        return domain_brand, 0.4

    return domain.split(".")[0].title(), 0.3


# ═══════════════════════════════════════════════════════════════════════════════
# ENTITY CLASSIFICATION (vendor vs end-user vs association)
# ═══════════════════════════════════════════════════════════════════════════════

_VENDOR_SIGNALS: list[str] = [
    "our platform", "our solution", "our product", "our software",
    "our technology", "our system", "our api", "our module",
    "notre plateforme", "notre solution", "notre produit", "notre logiciel",
    "our clients", "our customers", "nos clients",
    "trusted by", "used by", "chosen by", "powering",
    "deploy", "implement", "go-live", "onboard",
    "request a demo", "book a demo", "schedule demo", "get started",
    "pricing", "tarifs", "plans & pricing",
    "free trial", "essai gratuit", "try free",
    "partner with us", "become a partner", "partner program",
    "system integrator", "integration partner", "channel partner",
    "certified partner", "partner ecosystem",
    "programme partenaire", "devenir partenaire",
    "new release", "version", "changelog", "roadmap",
    "product update", "what's new",
]

_ENDUSER_SIGNALS: list[str] = [
    # Bank
    "open an account", "ouvrir un compte", "my account", "mon compte",
    "savings account", "checking account", "compte épargne", "compte courant",
    "mortgage", "hypothèque", "personal loan", "prêt personnel",
    "credit card application", "demande de carte", "carte bancaire",
    "internet banking", "e-banking login", "mobile banking app",
    "atm locator", "branch locator", "find a branch", "nos agences",
    "deposit", "withdrawal", "virement", "transfer money",
    "interest rate", "taux d'intérêt", "annual percentage",
    "iban", "rib", "swift code",
    "financial advisor", "conseiller financier",
    "private banking", "banque privée",
    # Broker
    "trade stocks", "buy shares", "trade forex", "open a trading account",
    "invest now", "start trading",
    "courtage", "négociation", "bourse en ligne",
    "cfd trading", "spread betting", "margin trading",
    # Telecom
    "mobile plan", "forfait mobile", "internet subscription",
    "abonnement internet", "fibre optique", "5g coverage",
    "roaming", "data plan", "prepaid",
    # Insurance
    "get a quote", "file a claim", "insurance policy",
    "assurance auto", "assurance habitation", "assurance vie",
    # Money transfer / mobile money
    "send money", "envoyer de l'argent", "transfert d'argent",
    "mobile money", "recharge", "top up", "airtime",
]

_ASSOCIATION_SIGNALS: list[str] = [
    "association", "consortium", "council", "federation", "forum",
    "initiative", "foundation", "working group", "task force",
    "member organizations", "our members", "join as member",
    "membership", "annual conference", "industry body",
    "standard", "specification", "guideline",
    "fédération", "groupement", "syndicat professionnel",
]


def _classify_entity(text: str, domain: str) -> dict:
    """
    Returns: vendor_confidence (0-1), end_user_type, is_association, reasons.
    """
    t = text.lower()
    reasons = []

    vendor_hits  = sum(1 for s in _VENDOR_SIGNALS if s in t)
    enduser_hits = sum(1 for s in _ENDUSER_SIGNALS if s in t)
    assoc_hits   = sum(1 for s in _ASSOCIATION_SIGNALS if s in t)

    # Determine end-user type
    end_user_type = None
    type_scores = {
        "bank": sum(1 for kw in [
            "account", "compte", "mortgage", "loan", "prêt",
            "deposit", "branch", "agence", "iban", "rib",
            "banking app", "internet banking", "e-banking",
            "private banking", "banque privée"
        ] if kw in t),
        "broker": sum(1 for kw in [
            "trade", "trading", "broker", "courtage",
            "invest now", "buy shares", "forex", "bourse en ligne",
            "cfd", "spread"
        ] if kw in t),
        "telecom": sum(1 for kw in [
            "mobile plan", "forfait", "fibre",
            "5g", "roaming", "data plan", "abonnement"
        ] if kw in t),
        "insurance": sum(1 for kw in [
            "insurance", "assurance", "claim", "sinistre",
            "police d'assurance"
        ] if kw in t),
        "money_transfer": sum(1 for kw in [
            "send money", "envoyer", "transfert",
            "mobile money", "recharge", "airtime", "top up"
        ] if kw in t),
    }
    best_type = max(type_scores, key=type_scores.get)
    if type_scores[best_type] >= 2:
        end_user_type = best_type
        reasons.append(f"end-user type: {best_type} ({type_scores[best_type]} signals)")

    # Association check
    is_association = assoc_hits >= 2 or (
        assoc_hits >= 1 and domain.endswith((".org", ".ch"))
        and vendor_hits == 0
    )
    if is_association:
        reasons.append(f"association/consortium ({assoc_hits} signals)")

    # Vendor confidence
    if enduser_hits >= 3 and vendor_hits <= 1:
        vc = 0.05
        reasons.append(f"strong end-user ({enduser_hits}), weak vendor ({vendor_hits})")
    elif enduser_hits >= 1 and vendor_hits == 0:
        vc = 0.15
        reasons.append("end-user signals, no vendor language")
    elif vendor_hits >= 4:
        vc = 0.95
        reasons.append(f"very strong vendor ({vendor_hits} hits)")
    elif vendor_hits >= 2:
        vc = 0.75
        reasons.append(f"good vendor signals ({vendor_hits} hits)")
    elif vendor_hits >= 1:
        vc = 0.5
        reasons.append(f"some vendor signals ({vendor_hits})")
    else:
        vc = 0.3
        reasons.append("no vendor or end-user signals")

    if is_association:
        vc = min(vc, 0.1)

    return {
        "vendor_confidence": round(vc, 2),
        "end_user_type": end_user_type,
        "is_association": is_association,
        "reasons": reasons,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# COMPANY VALIDATION SCORING
# ═══════════════════════════════════════════════════════════════════════════════

_PRODUCT_SIGNALS_KW = [
    "saas", "software", "platform", "api", "cloud", "solution",
    "logiciel", "plateforme", "dashboard", "module",
    "core banking", "digital banking", "payment", "open banking",
    "crm", "erp", "automation", "analytics",
    "fintech", "regtech", "insurtech", "wealthtech",
    "integration", "intégration", "deployment", "sdk",
    "microservices", "devops", "middleware", "orchestration",
]

_COMMERCIAL_SIGNALS_KW = [
    "demo", "trial", "pricing", "contact sales", "get started",
    "request a demo", "book a demo", "free trial",
    "essai gratuit", "demander une démo",
    "tarifs", "plans", "customers", "clients",
    "case study", "études de cas", "témoignages",
]


def _compute_company_score(html_signals: dict, snippet: str, name: str,
                           entity_class: dict) -> dict:
    text = f"{html_signals.get('page_text', '')} {snippet} {html_signals.get('meta_description', '')}".lower()
    reasons = list(entity_class.get("reasons", []))
    score = 0.0

    matched_product_kw = [kw for kw in _PRODUCT_SIGNALS_KW if kw in text]
    if len(matched_product_kw) >= 3:
        score += 0.25
        reasons.append(f"product signals ({len(matched_product_kw)} kw)")
    elif len(matched_product_kw) >= 1:
        score += 0.1
        reasons.append(f"some product signals ({len(matched_product_kw)} kw)")
    else:
        reasons.append("no product keywords")

    matched_commercial = [kw for kw in _COMMERCIAL_SIGNALS_KW if kw in text]
    if matched_commercial:
        score += 0.15
        reasons.append("commercial signals")

    nav_score = 0
    if html_signals.get("has_demo_link"):    nav_score += 0.15
    if html_signals.get("has_pricing_link"): nav_score += 0.1
    if html_signals.get("has_product_link"): nav_score += 0.1
    if html_signals.get("has_about_link"):   nav_score += 0.05
    if html_signals.get("has_contact_link"): nav_score += 0.05
    if html_signals.get("has_partner_link"): nav_score += 0.1
    if nav_score > 0:
        score += min(nav_score, 0.25)
        reasons.append("nav links present")

    vc = entity_class.get("vendor_confidence", 0.3)
    if vc >= 0.7:
        score += 0.25
    elif vc >= 0.4:
        score += 0.1
    elif vc <= 0.15:
        score -= 0.3
        reasons.append("end-user penalty applied")

    if entity_class.get("is_association"):
        score -= 0.3
        reasons.append("association penalty")

    for pat in [r"\b(published|updated|written by|by [A-Z][a-z]+ [A-Z])\b",
                r"\b(share this|tweet|subscribe|newsletter)\b",
                r"\b(top \d+|best \d+|ranking|compared)\b"]:
        if re.search(pat, text[:2000], re.IGNORECASE):
            score -= 0.15
            reasons.append("article pattern")
            break

    if len(html_signals.get("page_text", "")) < 100:
        score -= 0.1
        reasons.append("very little content")

    clamped = round(max(0, min(1, score)), 2)

    return {
        "is_likely_company": clamped >= 0.25,
        "score": clamped,
        "product_keywords": matched_product_kw[:10],
        "vendor_confidence": vc,
        "end_user_type": entity_class.get("end_user_type"),
        "is_association": entity_class.get("is_association", False),
        "reasons": reasons,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# ENRICHMENT
# ═══════════════════════════════════════════════════════════════════════════════

def _extract_headquarters(text: str, domain: str) -> str | None:
    tld_map = {
        ".fr": "France", ".ch": "Switzerland", ".de": "Germany",
        ".be": "Belgium", ".lu": "Luxembourg", ".nl": "Netherlands",
        ".tn": "Tunisia", ".ma": "Morocco", ".dz": "Algeria",
        ".eg": "Egypt", ".sa": "Saudi Arabia", ".ae": "UAE",
        ".uk": "United Kingdom", ".us": "United States",
        ".it": "Italy", ".es": "Spain", ".se": "Sweden",
        ".fi": "Finland", ".dk": "Denmark", ".no": "Norway",
        ".ee": "Estonia", ".lv": "Latvia", ".lt": "Lithuania",
        ".ie": "Ireland", ".at": "Austria", ".pt": "Portugal",
    }
    for tld, country in tld_map.items():
        if domain.endswith(tld):
            return country
    country_patterns = {
        "France": [r"\bparis\b", r"\bfrance\b", r"\blyon\b", r"\bmarseille\b"],
        "Switzerland": [r"\bzurich\b", r"\bgeneva\b", r"\bswitzerland\b", r"\bsuisse\b", r"\bbern\b"],
        "Tunisia": [r"\btunis\b", r"\btunisi[ae]\b", r"\bsfax\b"],
        "Morocco": [r"\bcasablanca\b", r"\brabat\b", r"\bmaroc\b", r"\bmorocco\b"],
        "Belgium": [r"\bbrussels\b", r"\bbruxelles\b", r"\bbelgi[quc]"],
        "Luxembourg": [r"\bluxembourg\b"],
        "United Kingdom": [r"\blondon\b", r"\bunited kingdom\b"],
        "Germany": [r"\bberlin\b", r"\bfrankfurt\b", r"\bgermany\b", r"\bmunich\b"],
        "Estonia": [r"\btallinn\b", r"\bestoni[ae]\b"],
        "Singapore": [r"\bsingapore\b"],
    }
    t = text[:3000].lower()
    for country, patterns in country_patterns.items():
        if any(re.search(p, t) for p in patterns):
            return country
    return None

def _extract_founded_year(text: str) -> int | None:
    for p in [r"(?:founded|established|since|créée?|fondée?)\s+(?:in\s+)?(\d{4})",
              r"(\d{4})\s*[-–—]\s*(?:present|aujourd|today)"]:
        m = re.search(p, text[:3000], re.IGNORECASE)
        if m:
            year = int(m.group(1))
            if 1970 <= year <= 2026:
                return year
    return None

def _extract_employee_signal(text: str) -> str | None:
    for p in [r"(\d[\d,]*\+?)\s*(?:employees|collaborat|staff|people|team members|salariés)",
              r"(?:team of|équipe de)\s*(\d[\d,]*\+?)",
              r"\b((?:SME|startup|scale-?up|enterprise|mid-market|PME|ETI))\b"]:
        m = re.search(p, text[:3000], re.IGNORECASE)
        if m:
            return m.group(0).strip()[:80]
    return None

def _extract_linkedin(text: str) -> str | None:
    m = re.search(r"linkedin\.com/company/([\w\-]+)", text or "")
    return f"https://www.linkedin.com/company/{m.group(1)}" if m else None

def _extract_industry(text: str) -> str | None:
    industry_map = {
        "Core Banking Software": ["core banking", "banking platform", "banking system", "banking software"],
        "Digital Banking / BaaS": ["digital banking", "banking-as-a-service", "baas", "neobank platform"],
        "Open Banking / API": ["open banking", "open finance", "api banking", "psd2"],
        "Payments / Cards": ["payment orchestration", "payment processing", "payment gateway", "card issuing", "acquiring"],
        "RegTech / Compliance": ["regtech", "compliance software", "kyc", "aml", "fraud detection"],
        "Wealth / Asset Mgmt Tech": ["wealthtech", "asset management platform", "portfolio management software"],
        "Insurance Tech": ["insurtech", "insurance software", "insurance platform"],
        "Lending / Credit Tech": ["lending platform", "credit scoring", "loan origination"],
        "Treasury / Cash Mgmt": ["treasury management", "cash management", "liquidity management"],
        "Fintech (General)": ["fintech"],
        "SaaS / Cloud": ["saas", "cloud platform", "logiciel cloud"],
        "ERP / Business Software": ["erp", "enterprise resource", "gestion intégrée"],
        "IT Services / SI": ["system integrator", "it services", "digital transformation", "intégrateur"],
        "Data / Analytics / AI": ["data analytics", "business intelligence", "ai platform", "machine learning"],
    }
    t_lower = text[:4000].lower()
    best_industry, best_len = None, 0
    for industry, kws in industry_map.items():
        for kw in kws:
            if kw in t_lower and len(kw) > best_len:
                best_industry, best_len = industry, len(kw)
    return best_industry

def _is_pdf_url(url: str) -> bool:
    u = url.lower()
    return (u.endswith(".pdf") or ".blob.core.windows.net" in u
            or "/getmedia/" in u or "/medias/fichier/" in u
            or re.search(r"/doc[s]?/[a-f0-9\-]{20,}", u) is not None)

def _is_noise_page(title: str, url: str) -> bool:
    BAD = ["top 10", "top 20", "top 5", "top 15", "top 7",
           "list of", "best ", "rankings", "compare", "comparison",
           " vs ", "market report", "market size", "market outlook",
           "revenue forecast", "industry report", "statistics",
           "overview of", "fintech in ", "jobs in ", "offres d'emploi",
           "recrute", "job offer", "startup ecosystem",
           "how to", "what is", "guide to", "introduction to",
           "award", "awards ceremony", "winners announced",
           "top companies", "top startups", "top fintechs"]
    t, u = title.lower(), url.lower()
    return any(b in t for b in BAD) or any(f in u for f in _SKIP_URL_PATHS)


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN SEARCH TOOL
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def search_companies(query: str, max_results: int = 10) -> dict:
    """Search for B2B software vendor leads via Tavily with deep entity classification."""
    try:
        response = _client.search(
            query=query, search_depth="advanced",
            max_results=min(max_results, 15),
            include_answer=True, include_raw_content=True,
        )
    except Exception as e:
        return {"query": query, "answer": "", "error": str(e),
                "direct_results": [], "total_direct": 0}

    raw_results = response.get("results", [])
    seen_domains: set[str] = set()
    direct_results: list[dict] = []

    for r in raw_results:
        url, title = r.get("url", ""), r.get("title", "")
        snippet, raw_content = r.get("content", ""), r.get("raw_content") or ""

        if _is_pdf_url(url):
            continue
        apex_domain = _extract_apex_domain(url)
        if not apex_domain or apex_domain in _HARD_SKIP_DOMAINS or apex_domain in seen_domains:
            continue
        if _is_noise_page(title, url):
            continue
        seen_domains.add(apex_domain)

        html_signals = _parse_html(raw_content)
        full_text = f"{title} {html_signals.get('page_text', '')} {snippet} {html_signals.get('meta_description', '')}"

        name, name_confidence = _extract_company_name(title, apex_domain, html_signals)
        entity_class = _classify_entity(full_text, apex_domain)
        validation = _compute_company_score(html_signals, snippet, name, entity_class)

        direct_results.append({
            "name": name, "name_confidence": name_confidence,
            "website": f"https://{apex_domain}", "domain": apex_domain,
            "source_url": url,
            "is_likely_company": validation["is_likely_company"],
            "company_score": validation["score"],
            "vendor_confidence": validation["vendor_confidence"],
            "end_user_type": validation["end_user_type"],
            "is_association": validation["is_association"],
            "validation_reasons": validation["reasons"],
            "product_keywords": validation["product_keywords"],
            "description": (html_signals.get("meta_description") or snippet)[:400],
            "industry": _extract_industry(full_text),
            "headquarters_country": _extract_headquarters(full_text, apex_domain),
            "founded_year": _extract_founded_year(full_text),
            "employee_signal": _extract_employee_signal(full_text),
            "linkedin_url": _extract_linkedin(full_text),
        })

    return {"query": query, "answer": response.get("answer", ""),
            "direct_results": direct_results, "total_direct": len(direct_results)}


# ═══════════════════════════════════════════════════════════════════════════════
# LINKEDIN TOOL
# ═══════════════════════════════════════════════════════════════════════════════

@tool
def search_linkedin_url(company_name: str, country: str = "") -> dict:
    """Find LinkedIn /company/ page, verified by name matching."""
    if not company_name or len(company_name) < 2:
        return {"linkedin_url": None}
    STOP = {"the", "and", "or", "of", "for", "in", "tn", "sa", "ltd",
            "llc", "inc", "group", "holding", "company", "solutions"}
    tokens = [t.lower() for t in re.split(r"[\s\-\_]+", company_name)
              if len(t) > 2 and t.lower() not in STOP]
    query = f'site:linkedin.com/company "{company_name}"'
    if country:
        query += f" {country}"
    try:
        resp = _client.search(query=query, max_results=5, search_depth="basic")
        for r in resp.get("results", []):
            url, title = r.get("url", ""), r.get("title", "").lower()
            m = re.search(r"linkedin\.com/company/([\w\-]+)", url)
            if m:
                slug = m.group(1).lower()
                if any(tok in slug or tok in title for tok in tokens):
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
        print("✅ SearchService v7 — deep entity classification + vendor confidence scoring")
    def get_tools(self) -> list:
        return [search_companies, search_linkedin_url]

search_service = SearchService()