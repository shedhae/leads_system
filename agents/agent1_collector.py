"""
AGENT 1: CAMPAIGN COLLECTOR

ROLE:
  Read launched campaigns from DB, discover matching companies, and write
  results to the shared GraphState for Agent 2 to consume.

FLOW:
  1. Read launched campaigns from DB  (status="launched")
  2. For each campaign:
       a. Extract ICP  (industries, countries, keywords, company_sizes)
       b. Extract service + description  → product_description
       c. Run LLM-powered search intelligence (Phase 0)
       d. Search for companies (Track A + Track B)
       e. Scrape homepages
       f. Pre-filter + deduplicate
  3. Normalise each company into CompanyState
       → name, domain, industry, description, linkedin_url, country
  4. Write to GraphState — NO DB save, NO JSON export

WHAT CHANGES vs old version:
  - run() now reads campaigns from DB (was: took product/icp as params)
  - All DB-save and JSON-export code removed
  - agent1_node() added as LangGraph-compatible entry point
  - Returns partial GraphState (only keys agent1 produces)
"""

from __future__ import annotations

import json
import logging
import os
import re

from langchain_openai import ChatOpenAI
from langchain_community.chat_models import ChatOllama

from services.search_service import search_service
from db.Crud.campaign import get_campaign, list_campaigns
from db.schemas.campaign import Campaign
from config.config import settings
from core.state import CompanyState, campaign_to_state, company_to_state

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")


# ═══════════════════════════════════════════════════════════════════════════════
# LLM SETUP
# ═══════════════════════════════════════════════════════════════════════════════

def _build_llm():
    if settings.Qwen_API_KEY:
        return ChatOpenAI(
            model=os.getenv("QWEN_MODEL", "qwen-2.5-72b-instruct"),
            api_key=settings.Qwen_API_KEY,
            base_url=os.getenv("QWEN_BASE_URL", "https://openrouter.ai/api/v1"),
            temperature=0,
        )
    elif settings.GROK_API_KEY:
        return ChatOpenAI(
            model=os.getenv("GROK_MODEL", "grok-4-1-fast-reasoning"),
            api_key=settings.GROK_API_KEY,
            base_url=os.getenv("GROK_BASE_URL", "https://console.x.ai/api/grok/v1"),
            temperature=0,
        )
    else:
        return ChatOllama(
            model=os.getenv("OLLAMA_MODEL", "llama3.1"),
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            temperature=0,
        )


# ═══════════════════════════════════════════════════════════════════════════════
# PHASE 0: ICP TRANSLATION
# ═══════════════════════════════════════════════════════════════════════════════

_PHASE0_SYSTEM = """You are a senior B2B growth strategist. Transform a product/service + ICP into search intelligence.

═══ STEP 0: TARGET TYPE DETECTION ═══

This is the MOST IMPORTANT step. Read the PRODUCT DESCRIPTION carefully.

DETECTION RULES (apply in order):

1. Look at the VERBS in the product description:
   - "we help companies", "we implement for", "we consult", "we migrate",
     "we deploy for clients", "consulting services", "implementation services"
     → target_type = "end_client" (we sell SERVICES to companies that NEED them)

   - "we build", "our platform", "our software", "we sell", "our product",
     "we provide a SaaS", "our API"
     → target_type = "vendor" (we sell to/compete with other SOFTWARE companies)

   - Both patterns present, or unclear
     → target_type = "mixed"

2. Cross-check with ICP:
   - If ICP industries = "banks", "retail", "telecom", "manufacturing"
     AND product = service/consulting → CONFIRMS end_client
   - If ICP industries = "Software Vendors", "SaaS Providers", "Platform Companies"
     → CONFIRMS vendor

EXAMPLES:
- "Cloud migration and DevOps consulting for enterprises" → end_client
- "SAP implementation services for manufacturing companies" → end_client
- "We help banks modernize their core systems" → end_client
- "Core banking software platform for digital banks" → vendor
- "Our API platform enables open banking" → vendor
- "We help core banking vendors deploy their platforms" → vendor (selling TO vendors)

═══ STEP 1: SEARCH INTELLIGENCE ═══

Return:
1. known_players: 5-10 companies. ADAPT to target_type:
   - end_client: list potential CUSTOMERS (companies that need the service)
   - vendor: list potential TARGETS (software companies in the space)
2. search_vocabulary: english + local_languages
3. commercial_intent_terms
4. exclusion_signals
5. query_angles

═══ STEP 2: QUERY GENERATION ═══

Generate 15-25 queries split into track_a (direct) and track_b (directory).

CRITICAL: Queries MUST adapt to target_type:

IF target_type = "end_client":
  → Find companies that NEED the service
  → Patterns:
    - "[industry] companies [country]" (find the enterprises)
    - "[industry] [country] digital transformation" (find companies in transition)
    - "[company type] [country] hiring [role]" (hiring = buying signal)
    - "[company type] [country] cloud migration 2024 2025" (active projects)
    - "[known player] competitors [country]" (find similar companies)
    - "entreprises [industry] [country]" (French language)
  → DO NOT use: "software vendor", "SaaS platform", "alternatives to"

IF target_type = "vendor":
  → Find software/platform companies
  → Patterns:
    - "[niche] software vendor [country]"
    - "[big platform] certified partner [country]"
    - "éditeur logiciel [niche] [country]"
    - "[niche] company [country] partnership 2024 2025"
  → DO NOT use: bank names, telecom names as targets

IF target_type = "mixed":
  → Include BOTH patterns, clearly separated

STRICT RULES:
- NO "top 10", "best", "list of", "market size", "statistics"
- Each query MUST include a country
- Think like a sales pipeline builder

OUTPUT: JSON ONLY.
{
  "target_type": "",
  "search_intelligence": {
    "known_players": [],
    "search_vocabulary": {"english": [], "local_languages": {}},
    "commercial_intent_terms": [],
    "exclusion_signals": [],
    "query_angles": []
  },
  "queries": {
    "track_a": [],
    "track_b": []
  }
}
"""


def _phase0_translate(llm, product: str, icp: dict) -> dict:
    """Phase 0: ICP → search intelligence + queries. With robust fallback."""
    prompt = (
        f"Product/Service Description:\n{product}\n\n"
        f"ICP:\n"
        f"- industries: {', '.join(icp.get('industries', []))}\n"
        f"- countries: {', '.join(icp.get('countries', []))}\n"
        f"- company_sizes: {', '.join(icp.get('company_sizes', []))}\n"
        f"- keywords: {', '.join(icp.get('keywords', []))}\n"
    )

    try:
        resp = llm.invoke([
            {"role": "system", "content": _PHASE0_SYSTEM},
            {"role": "user", "content": prompt},
        ])
        text = resp.content.strip()
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1:
            result = json.loads(text[start:end + 1])
            tt = result.get("target_type", "")
            if tt not in ("vendor", "end_client", "mixed"):
                result["target_type"] = _detect_target_type_fallback(product, icp)
            return result
    except Exception as e:
        print(f"  Phase 0 failed: {e}")

    tt = _detect_target_type_fallback(product, icp)
    return _build_fallback_intel(icp, tt)


def _detect_target_type_fallback(product: str, icp: dict) -> str:
    """Pure Python target_type detection when LLM fails."""
    p = product.lower()
    industries = " ".join(icp.get("industries", [])).lower()

    service_kw = ["we help", "we implement", "we consult", "consulting",
                  "implementation services", "migration services", "we deploy for",
                  "we assist", "we support", "advisory", "managed services",
                  "integration services", "transformation services",
                  "nous aidons", "services de conseil", "services d'intégration"]
    vendor_kw = ["we build", "our platform", "our software", "our product",
                 "our api", "our saas", "we sell", "we provide a platform",
                 "our solution enables", "notre plateforme", "notre logiciel"]
    endclient_industries = ["bank", "retail", "telecom", "manufactur",
                            "insurance", "enterprise", "hospital", "pharma",
                            "logistics", "transport", "energy", "utility"]
    vendor_industries = ["software vendor", "saas provider", "platform provider",
                         "technology vendor", "éditeur"]

    svc_score = sum(1 for k in service_kw if k in p)
    vnd_score = sum(1 for k in vendor_kw if k in p)
    eci_score = sum(1 for k in endclient_industries if k in industries)
    vni_score = sum(1 for k in vendor_industries if k in industries)

    total_svc = svc_score + eci_score
    total_vnd = vnd_score + vni_score

    if total_svc > 0 and total_vnd == 0:
        return "end_client"
    if total_vnd > 0 and total_svc == 0:
        return "vendor"
    if total_svc > 0 and total_vnd > 0:
        return "mixed"
    if any(k in p for k in ["consulting", "services", "implementation", "migration"]):
        return "end_client"
    return "vendor"


def _build_fallback_intel(icp: dict, target_type: str) -> dict:
    """Build fallback search intelligence when LLM fails."""
    countries = icp.get("countries", ["France"])
    industries = icp.get("industries", ["technology"])
    keywords = icp.get("keywords", [])

    track_a: list[str] = []
    track_b: list[str] = []

    if target_type == "end_client":
        for c in countries[:4]:
            ind = industries[0] if industries else "enterprise"
            track_a.append(f"{ind} companies {c}")
            track_a.append(f"{ind} {c} digital transformation")
            if keywords:
                track_a.append(f"{ind} {c} {keywords[0]}")
        track_a.append(f"grandes entreprises {countries[0]} transformation digitale")
        for c in countries[:2]:
            track_b.append(f"{industries[0] if industries else 'companies'} {c} site:kompass.com")
    elif target_type == "vendor":
        for c in countries[:4]:
            kw = keywords[0] if keywords else (industries[0] if industries else "software")
            track_a.append(f"{kw} software vendor {c}")
            track_a.append(f"{kw} company {c}")
        track_a.append(f"éditeur logiciel {countries[0]}")
        for c in countries[:2]:
            track_b.append(f"{industries[0] if industries else 'software'} {c} site:clutch.co")
    else:
        for c in countries[:3]:
            ind = industries[0] if industries else "technology"
            track_a.append(f"{ind} software vendor {c}")
            track_a.append(f"{ind} companies {c}")
        for c in countries[:2]:
            track_b.append(f"{industries[0] if industries else 'technology'} {c} site:clutch.co")

    return {
        "target_type": target_type,
        "search_intelligence": {
            "known_players": [],
            "search_vocabulary": {"english": keywords, "local_languages": {}},
            "commercial_intent_terms": [],
            "exclusion_signals": [],
            "query_angles": [],
        },
        "queries": {"track_a": track_a, "track_b": track_b},
    }


# ═══════════════════════════════════════════════════════════════════════════════
# PRE-FILTER
# ═══════════════════════════════════════════════════════════════════════════════

def _pre_filter(candidates: list[dict]) -> tuple[list[dict], list[str]]:
    passed, rejected = [], []
    for c in candidates:
        name = c.get("name", "?")
        domain = c.get("domain", "?")
        cs = c.get("company_score", 0)

        if c.get("is_association", False):
            rejected.append(f"  x {name[:35]:<35} {domain:<25} association")
            continue
        if not c.get("is_likely_company", False) and cs < 0.1:
            rejected.append(f"  x {name[:35]:<35} {domain:<25} low_signal={cs}")
            continue

        d = (domain or "").lower()
        if any(x in d for x in [
            "news", "media", "magazine", "blog", "journal", "press",
            "event", "summit", "conference", "gov", "gouv",
            "directory", "annuaire", "clutch", "sortlist", "europages",
        ]):
            rejected.append(f"  x {name[:35]:<35} {domain:<25} hard_noise")
            continue

        passed.append(c)
    return passed, rejected


# ═══════════════════════════════════════════════════════════════════════════════
# DEDUP
# ═══════════════════════════════════════════════════════════════════════════════

_LEGAL_SUFFIXES = re.compile(
    r"\s+(SA|SAS|SARL|GmbH|AG|Ltd|LLC|Inc|BV|NV|SE|Pty|PLC|SpA|SRL)\.?$",
    re.IGNORECASE,
)

def _norm(name: str) -> str:
    return _LEGAL_SUFFIXES.sub("", name).strip()

def _dedupe(companies: list[dict]) -> list[dict]:
    sd, sn, u = set(), set(), []
    for c in companies:
        d = c.get("domain", "").lower()
        n = _norm(c.get("name", "")).lower()
        if d in sd or (n and n in sn):
            continue
        if d:
            sd.add(d)
        if n:
            sn.add(n)
        u.append(c)
    return u


# ═══════════════════════════════════════════════════════════════════════════════
# DB HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

def _load_one_campaign_from_db(state: dict) -> Campaign | None:
    """
    Load exactly ONE launched campaign.

    Priority:
      1. state["campaign_id"]  — specific campaign requested by the caller
      2. Most recently launched campaign in DB (launched_at DESC)

    Returns None if nothing eligible is found.
    """
    requested_id = state.get("campaign_id")
    if requested_id:
        campaign = get_campaign(requested_id)
        if campaign and campaign.status == "launched":
            return campaign
        return None

    # Pick the most recently launched campaign (list_campaigns orders by created_at DESC)
    all_launched = list_campaigns(status="launched")
    return all_launched[0] if all_launched else None


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN AGENT CLASS
# ═══════════════════════════════════════════════════════════════════════════════

class CollectorAgent:

    def __init__(self) -> None:
        self.name = "Agent1_Collector"
        self.llm = _build_llm()
        self.tools = search_service.get_tools()
        self._t = {getattr(t, "name", ""): t for t in self.tools}
        print("CollectorAgent ready — DB-driven, state-aware pipeline")

    def _call(self, name: str, args: dict):
        tool = self._t.get(name)
        if not tool:
            raise RuntimeError(f"Tool '{name}' not found")
        return tool.invoke(args)

    # ──────────────────────────────────────────────────────────────────────────
    # PUBLIC: main entry point called by agent1_node
    # ──────────────────────────────────────────────────────────────────────────

    def run(self, state: dict) -> dict:
        """
        Read launched campaigns from DB, discover companies, return partial
        GraphState update (only keys agent1 produces).

        Reads from state:
            campaign_id (optional) — restrict to a single campaign

        Writes to GraphState:
            campaigns                 list[CampaignState]
            companies                 list[CompanyState]
                                       each company carries:
                                         name, domain, industry, description,
                                         linkedin_url, country, campaign_id,
                                         campaign_service
            campaign_runs             per-campaign run details
            processed_campaigns       summary list
            total_campaigns
            total_companies_collected
            next_agent
        """
        print(f"\n{'='*80}")
        print("AGENT 1: CAMPAIGN COLLECTOR")
        print(f"{'='*80}\n")

        logger.info("Loading one launched campaign from database...")
        campaign = _load_one_campaign_from_db(state)

        if campaign is None:
            print("No launched campaign found in database.")
            print("Create a campaign and set status='launched' first.")
            return {
                "campaigns": [],
                "companies": [],
                "campaign_runs": [],
                "processed_campaigns": [],
                "total_campaigns": 0,
                "total_companies_collected": 0,
                "error": "no_launched_campaigns",
                "message": "No launched campaign found in database",
                "next_agent": "end",
            }

        campaign_state = campaign_to_state(campaign)
        campaign_id    = campaign_state["campaign_id"]
        service        = campaign_state["service"]        # campaigns.service — the product/service description
        notes          = campaign_state.get("description") or ""   # campaigns.description — optional campaign notes
        icp            = campaign_state["icp"]

        print(f"  Campaign   : {campaign_id}")
        print(f"  Service    : {service}")
        print(f"  Notes      : {notes or 'N/A'}")
        print(f"  Industries : {', '.join(icp['industries'])}")
        print(f"  Countries  : {', '.join(icp['countries'])}")
        print(f"  Keywords   : {', '.join(icp['keywords'])}")
        print(f"  Sizes      : {', '.join(icp['company_sizes'])}\n")

        logger.info("Processing campaign id=%s service=%s", campaign_id, service)

        raw_companies = self._process_campaign(
            campaign_id=campaign_id,
            service=service,
            notes=notes,
            icp=icp,
        )

        # Normalise into CompanyState — Agent 2 reads service, name, domain,
        # industry, description, linkedin_url, country from the state
        companies: list[CompanyState] = [
            company_to_state(c, campaign_id=campaign_id, service=service)
            for c in raw_companies
        ]

        print(f"\n{'='*80}")
        print("AGENT 1 COMPLETE")
        print(f"  Campaign  : {campaign_id}")
        print(f"  Companies : {len(companies)}")
        print(f"{'='*80}\n")

        logger.info("Agent 1 complete: campaign=%s companies=%d", campaign_id, len(companies))

        # Return ONLY what agent1 produces — LangGraph merges into existing state
        return {
            "campaigns": [campaign_state],
            "companies": companies,
            "campaign_runs": [{
                **campaign_state,
                "companies": companies,
                "companies_collected": len(companies),
            }],
            "processed_campaigns": [{
                "campaign_id": campaign_id,
                "service": campaign_state["service"],
                "companies_collected": len(companies),
            }],
            "total_campaigns": 1,
            "total_companies_collected": len(companies),
            "next_agent": "agent2_scraper",
        }

    # ──────────────────────────────────────────────────────────────────────────
    # PRIVATE: per-campaign search + scrape pipeline
    # ──────────────────────────────────────────────────────────────────────────

    def _process_campaign(
        self,
        campaign_id: str,
        service: str,           # campaigns.service — the product/service description
        icp: dict,
        notes: str = "",        # campaigns.description — optional additional campaign notes
    ) -> list[dict]:
        """
        Run the full discovery pipeline for one campaign.

        Steps:
          Phase 0 — service + ICP → search queries (LLM)
          Phase 2 — search web (Track A: direct, Track B: directories)
          Phase 3 — scrape homepages
          Filter  — pre-filter + dedup

        Returns raw company dicts (not yet normalised into CompanyState).
        Each dict contains at minimum: name, domain, website, country, industry,
        description, linkedin_url (fields populated by homepage scraping).
        """
        # Build the full context string for the LLM: service is the main description,
        # notes (campaigns.description) adds optional campaign-level context
        llm_context = f"{service}\n\n{notes}" if notes else service

        print(f"  Phase 0: ICP translation for campaign {campaign_id}...")
        intel       = _phase0_translate(self.llm, llm_context, icp)
        target_type = intel.get("target_type", "vendor")
        queries_a   = intel.get("queries", {}).get("track_a", [])
        queries_b   = intel.get("queries", {}).get("track_b", [])

        if not queries_a and isinstance(intel.get("queries"), list):
            all_q     = intel["queries"]
            queries_a = [q for q in all_q if "site:" not in q]
            queries_b = [q for q in all_q if "site:" in q]

        print(f"  Target type : {target_type}")
        print(f"  Track A     : {len(queries_a)} queries | Track B: {len(queries_b)} queries")
        for q in queries_a[:8]:
            print(f"    A: {q}")
        if len(queries_a) > 8:
            print(f"    ... +{len(queries_a) - 8} more")
        for q in queries_b:
            print(f"    B: {q}")

        kp = intel.get("search_intelligence", {}).get("known_players", [])
        if kp:
            print(f"  Known players: {', '.join(str(p) for p in kp[:8])}")

        # ── Phase 2: Search ──────────────────────────────────────────────────
        print(f"\n  Phase 2: Searching (target_type={target_type})...")
        all_cand: list[dict] = []
        dir_pages: list[dict] = []
        seen: set[str] = set()

        print(f"  Track A ({len(queries_a)} queries):")
        for q in queries_a:
            try:
                res = self._call("search_companies",
                                 {"query": q, "max_results": 10, "target_type": target_type})
                if res.get("error"):
                    print(f"    [ERR] {q[:50]} — {res.get('error')}")
                    continue
                new = [r for r in res.get("direct_results", [])
                       if r.get("domain") and r["domain"] not in seen]
                for r in new:
                    seen.add(r["domain"])
                all_cand.extend(new)
                dir_pages.extend(res.get("directory_hits", []))
                print(f"    [{len(new):2d} new] {q[:65]}")
            except Exception as e:
                print(f"    [ERR] {q[:50]} — {e}")

        for q in queries_b:
            try:
                res = self._call("search_companies",
                                 {"query": q, "max_results": 5, "target_type": target_type})
                if res.get("error"):
                    continue
                dir_pages.extend(res.get("directory_hits", []))
                for r in res.get("direct_results", []):
                    if r.get("domain") and r["domain"] not in seen:
                        seen.add(r["domain"])
                        all_cand.append(r)
            except Exception:
                pass

        seen_urls: set[str] = set()
        udirs = [dp for dp in dir_pages
                 if dp["url"] not in seen_urls and not seen_urls.add(dp["url"])]  # type: ignore[func-returns-value]
        if udirs:
            print(f"\n  Track B ({len(udirs)} directory pages):")
            for dp in udirs[:8]:
                try:
                    res = self._call("extract_companies_from_page", {"url": dp["url"]})
                    new = []
                    for c in res.get("candidates", []):
                        d = c.get("domain", "")
                        if d and d not in seen:
                            seen.add(d)
                            c.update({
                                "company_score": 0,
                                "vendor_confidence": 0.3,
                                "is_likely_company": True,
                                "needs_scrape": True,
                            })
                            new.append(c)
                    all_cand.extend(new)
                    print(f"    [{len(new):2d} new] {dp['url'][:65]}")
                except Exception as e:
                    print(f"    [ERR] {dp['url'][:50]} — {e}")

        print(f"\n  Total candidates before filter: {len(all_cand)}")

        # ── Phase 3: Homepage scraping ───────────────────────────────────────
        needs = [c for c in all_cand if c.get("needs_scrape")]
        if needs:
            print(f"\n  Phase 3: Scraping {min(len(needs), 25)} homepages...")
            for c in needs[:25]:
                try:
                    p = self._call("scrape_homepage", {"url": c.get("website", c.get("domain", ""))})
                    if p.get("error"):
                        continue
                    # Copy enrichment fields — these populate CompanyState fields
                    for k in [
                        "company_score", "is_likely_company", "vendor_confidence",
                        "end_user_type", "is_association",
                        "description",        # → CompanyState.description
                        "industry",           # → CompanyState.industry
                        "headquarters_country",
                        "founded_year", "employee_signal",
                        "linkedin_url",       # → CompanyState.linkedin_url
                        "h1", "product_keywords",
                    ]:
                        if p.get(k) is not None:
                            c[k] = p[k]
                    if p.get("name_confidence", 0) > c.get("name_confidence", 0):
                        c["name"] = p["name"]
                        c["name_confidence"] = p["name_confidence"]
                    c["needs_scrape"] = False
                except Exception:
                    pass

        # ── Pre-filter + dedup ───────────────────────────────────────────────
        print(f"\n  Filtering {len(all_cand)} candidates...")
        passed, rejected = _pre_filter(all_cand)
        print(f"  Passed: {len(passed)}  |  Rejected: {len(rejected)}")
        for line in rejected[:15]:
            print(line)
        if len(rejected) > 15:
            print(f"  ... +{len(rejected) - 15} more rejected")

        if not passed:
            print("  No candidates passed filter.")
            return []

        final = _dedupe(passed)
        final.sort(
            key=lambda x: (x.get("llm_score", 0), x.get("company_score", 0)),
            reverse=True,
        )

        print(f"\n  {len(final)} companies ready for Agent 2")
        print(f"  {'#':<3} {'Name':<28} {'Domain':<24} {'Country':<15} {'Industry':<18}")
        print(f"  {'─'*90}")
        for i, c in enumerate(final, 1):
            print(
                f"  {i:<3} {_norm(c['name'])[:27]:<28} {c['domain'][:23]:<24} "
                f"{(c.get('headquarters_country') or '—')[:14]:<15} "
                f"{(c.get('industry') or '—')[:18]}"
            )
        print()

        return final


# ═══════════════════════════════════════════════════════════════════════════════
# SINGLETON (instantiated once at import)
# ═══════════════════════════════════════════════════════════════════════════════

collector_agent = CollectorAgent()


# ═══════════════════════════════════════════════════════════════════════════════
# LANGGRAPH NODE
# ═══════════════════════════════════════════════════════════════════════════════

def agent1_node(state: dict) -> dict:
    """
    LangGraph-compatible node for Agent 1.

    Receives the full GraphState, calls CollectorAgent.run(),
    and returns only the keys agent1 produces.
    LangGraph merges the returned dict into the existing state.
    """
    return collector_agent.run(state)


# ═══════════════════════════════════════════════════════════════════════════════
# STANDALONE ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    result = collector_agent.run({})
    print("\nAgent 1 result summary:")
    print(f"  Campaigns : {result.get('total_campaigns')}")
    print(f"  Companies : {result.get('total_companies_collected')}")
    for c in result.get("companies", [])[:10]:
        print(f"    - {c['name']:<30} {c['domain']:<25} {c.get('industry','')}")
