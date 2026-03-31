"""
agents/agent3_collector.py  — v12  (target_type-aware pipeline)

FIXES from v11:
  CRITICAL FIX 1 — Phase 0 target_type detection:
    v11: LLM looked at ICP industries and defaulted to "vendor"
    v12: Explicit verb-based detection in prompt:
      "we help companies" / "we implement" / "consulting" → end_client
      "we build" / "our platform" / "we sell software" → vendor
      Both signals → mixed

  CRITICAL FIX 2 — Query generation adapts to target_type:
    vendor:     "Temenos alternatives France", "core banking software vendor Tunisia"
    end_client: "fintech companies France hiring DevOps", "banks Switzerland cloud migration"
    mixed:      both patterns

  CRITICAL FIX 3 — Search service blocklist is now target_type-aware:
    vendor:     blocks banks, telecoms, enterprises (they're customers, not leads)
    end_client: ALLOWS banks, telecoms, enterprises (they ARE the leads)
    Passed via search_companies(target_type=...) parameter

  CRITICAL FIX 4 — Pre-filter adapts gates:
    vendor:     rejects end_user_type (bank/broker/telecom)
    end_client: KEEPS end_user_type, rejects associations + noise only
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime

from langchain_openai import ChatOpenAI
from langchain_community.chat_models import ChatOllama

from services.search5_service import search_service
from db.postgres import save_company
from config.config import settings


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
# PHASE 0: ICP TRANSLATION (FIXED target_type detection)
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
            # Validate target_type
            tt = result.get("target_type", "")
            if tt not in ("vendor", "end_client", "mixed"):
                result["target_type"] = _detect_target_type_fallback(product, icp)
            return result
    except Exception as e:
        print(f"  ⚠ Phase 0 failed: {e}")

    # Full fallback
    tt = _detect_target_type_fallback(product, icp)
    return _build_fallback_intel(product, icp, tt)


def _detect_target_type_fallback(product: str, icp: dict) -> str:
    """Pure Python target_type detection when LLM fails or returns garbage."""
    p = product.lower()
    industries = " ".join(icp.get("industries", [])).lower()

    # Service indicators
    service_kw = ["we help", "we implement", "we consult", "consulting",
                  "implementation services", "migration services", "we deploy for",
                  "we assist", "we support", "advisory", "managed services",
                  "integration services", "transformation services",
                  "nous aidons", "services de conseil", "services d'intégration"]

    # Vendor indicators
    vendor_kw = ["we build", "our platform", "our software", "our product",
                 "our api", "our saas", "we sell", "we provide a platform",
                 "our solution enables", "notre plateforme", "notre logiciel"]

    # Industry indicates end-clients
    endclient_industries = ["bank", "retail", "telecom", "manufactur",
                            "insurance", "enterprise", "hospital", "pharma",
                            "logistics", "transport", "energy", "utility"]

    # Industry indicates vendors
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

    # Default: if product mentions "consulting", "services", "implementation" → end_client
    if any(k in p for k in ["consulting", "services", "implementation", "migration"]):
        return "end_client"

    return "vendor"


def _build_fallback_intel(product: str, icp: dict, target_type: str) -> dict:
    """Build fallback search intelligence when LLM fails."""
    countries = icp.get("countries", ["France"])
    industries = icp.get("industries", ["technology"])
    keywords = icp.get("keywords", [])

    track_a = []
    track_b = []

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
            kw = keywords[0] if keywords else industries[0] if industries else "software"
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
# PHASE 4: BATCH LLM CLASSIFICATION (target_type-aware)
# ═══════════════════════════════════════════════════════════════════════════════

_CLASSIFY_SYSTEM = """You classify B2B companies. For each company profile, answer:

1. company_type: one of "software_vendor", "system_integrator", "bank",
   "enterprise_client", "broker", "telecom", "insurance", "media",
   "association", "consultancy", "government", "other_non_target"
2. icp_match_score: 0-10 (how well does this company match the ICP below?)
3. clean_name: the correct brand name
4. one_liner: what they sell/do in one sentence

SCORING RULES based on target_type:

{scoring_rules}

ICP context:
{icp_context}

Be RUTHLESS. If unsure, score 0.

OUTPUT: JSON array ONLY. No explanation.
[{{"idx": 0, "company_type": "", "icp_match_score": 0, "clean_name": "", "one_liner": ""}}]
"""

_SCORING_VENDOR = """target_type = "vendor" → We want SOFTWARE/PLATFORM companies.
- software_vendor: score 5-10 based on ICP match
- system_integrator: score 3-6 (potential partner)
- bank, broker, telecom, insurance, enterprise_client: score 0 (NOT targets)
- media, association, government: score 0"""

_SCORING_ENDCLIENT = """target_type = "end_client" → We want ENTERPRISES that need our services.
- bank, broker, telecom, insurance: score 5-10 if they match ICP industries/countries
- enterprise_client: score 5-10 based on ICP match
- software_vendor: score 2-4 (potential partner, not primary target)
- consultancy, system_integrator: score 0-2 (competitors, not customers)
- media, association, government: score 0"""

_SCORING_MIXED = """target_type = "mixed" → We want BOTH software vendors AND enterprise clients.
- software_vendor: score 5-10 based on ICP match
- bank, broker, telecom, insurance, enterprise_client: score 5-10 based on ICP match
- system_integrator: score 3-6
- media, association, government: score 0"""


def _phase4_classify(llm, companies: list[dict], icp: dict,
                      product: str, target_type: str) -> list[dict]:
    icp_context = (
        f"Product: {product}\n"
        f"Industries: {', '.join(icp.get('industries', []))}\n"
        f"Keywords: {', '.join(icp.get('keywords', []))}\n"
        f"Countries: {', '.join(icp.get('countries', []))}"
    )
    scoring = {"vendor": _SCORING_VENDOR, "end_client": _SCORING_ENDCLIENT,
               "mixed": _SCORING_MIXED}.get(target_type, _SCORING_MIXED)

    system = (_CLASSIFY_SYSTEM
              .replace("{icp_context}", icp_context)
              .replace("{scoring_rules}", scoring))

    BATCH = 10
    results = []
    for i in range(0, len(companies), BATCH):
        batch = companies[i:i + BATCH]
        profiles = []
        for j, c in enumerate(batch):
            profiles.append(
                f"[{j}] Name: {c.get('name', '?')} | Domain: {c.get('domain', '?')} | "
                f"Industry: {c.get('industry', '?')} | HQ: {c.get('headquarters_country', '?')} | "
                f"Desc: {c.get('description', '')[:200]} | "
                f"Product KW: {', '.join(c.get('product_keywords', [])[:5])} | "
                f"Vendor Conf: {c.get('vendor_confidence', 0)} | "
                f"End-user type: {c.get('end_user_type', 'none')} | "
                f"H1: {c.get('h1', '')[:100]}"
            )
        try:
            resp = llm.invoke([
                {"role": "system", "content": system},
                {"role": "user", "content": "\n\n".join(profiles)},
            ])
            text = resp.content.strip()
            s, e = text.find("["), text.rfind("]")
            if s != -1 and e != -1:
                parsed = json.loads(text[s:e + 1])
                for item in parsed:
                    idx = item.get("idx", 0)
                    if 0 <= idx < len(batch):
                        c = batch[idx]
                        c["llm_type"] = item.get("company_type", "unknown")
                        c["llm_score"] = item.get("icp_match_score", 0)
                        c["llm_name"] = item.get("clean_name", c.get("name", ""))
                        c["llm_one_liner"] = item.get("one_liner", "")
        except Exception as e:
            print(f"  ⚠ Batch classify failed: {e}")
        results.extend(batch)
    return results


# ═══════════════════════════════════════════════════════════════════════════════
# PRE-FILTER (target_type-aware gates)
# ═══════════════════════════════════════════════════════════════════════════════

def _pre_filter(candidates: list[dict], target_type: str) -> tuple[list[dict], list[str]]:
    passed, rejected = [], []
    for c in candidates:
        name = c.get("name", "?")
        domain = c.get("domain", "?")
        cs = c.get("company_score", 0)
        vc = c.get("vendor_confidence", 0.3)
        eut = c.get("end_user_type")

        # Gate 1: ALWAYS — association rejection
        if c.get("is_association", False):
            rejected.append(f"  ✗ {name[:35]:<35} {domain:<25} association")
            continue

        # Gate 2: Company score minimum (very low bar — just needs SOME content)
        if not c.get("is_likely_company", False) and cs < 0.15:
            rejected.append(f"  ✗ {name[:35]:<35} {domain:<25} score={cs}")
            continue

        # Gate 3: VENDOR-ONLY — reject end-user types
        if target_type == "vendor":
            if eut in ("bank", "broker", "telecom", "insurance", "money_transfer"):
                rejected.append(f"  ✗ {name[:35]:<35} {domain:<25} enduser={eut}")
                continue
            if vc < 0.3 and cs < 0.35:
                rejected.append(f"  ✗ {name[:35]:<35} {domain:<25} vc={vc}")
                continue

        # Gate 4: END_CLIENT — much more permissive, only reject obvious noise
        # Banks, telecoms, enterprises are ALLOWED — they're our targets
        # We only reject things that have zero useful content
        if target_type == "end_client":
            if cs < 0.1 and not eut:
                rejected.append(f"  ✗ {name[:35]:<35} {domain:<25} no_signal")
                continue

        passed.append(c)
    return passed, rejected


# ═══════════════════════════════════════════════════════════════════════════════
# DEDUP + NORMALIZE
# ═══════════════════════════════════════════════════════════════════════════════

_LEGAL_SUFFIXES = re.compile(
    r"\s+(SA|SAS|SARL|GmbH|AG|Ltd|LLC|Inc|BV|NV|SE|Pty|PLC|SpA|SRL)\.?$",
    re.IGNORECASE
)

def _norm(name: str) -> str:
    return _LEGAL_SUFFIXES.sub("", name).strip()

def _dedupe(companies: list[dict]) -> list[dict]:
    sd, sn, u = set(), set(), []
    for c in companies:
        d = c.get("domain", "").lower()
        n = _norm(c.get("name", "")).lower()
        if d in sd or (n and n in sn): continue
        if d: sd.add(d)
        if n: sn.add(n)
        u.append(c)
    return u


# ═══════════════════════════════════════════════════════════════════════════════
# SAVE
# ═══════════════════════════════════════════════════════════════════════════════

def _save(companies: list[dict], campaign_id: str | None) -> int:
    saved = 0
    for c in companies:
        try:
            save_company({
                "id": str(uuid.uuid4()),
                "name": c.get("llm_name") or c["name"],
                "website": c["website"],
                "domain": c["domain"],
                "description": c.get("llm_one_liner") or c.get("description", ""),
                "industry": c.get("industry"),
                "headquarters_country": c.get("headquarters_country"),
                "employee_signal": c.get("employee_signal"),
                "linkedin_url": c.get("linkedin_url"),
                "icp_score": c.get("llm_score", 0),
                "company_score": c.get("company_score", 0),
                "vendor_confidence": c.get("vendor_confidence", 0),
                "company_type": c.get("llm_type", "unknown"),
                "status": "collected",
                "score": 0,
                "segment": "COLD",
                "campaign_id": campaign_id,
                "created_at": datetime.now(),
                "updated_at": datetime.now(),
            })
            saved += 1
        except Exception as e:
            print(f"  ⚠ Save failed: {c.get('name')} — {e}")
    return saved


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN AGENT
# ═══════════════════════════════════════════════════════════════════════════════

class CollectorAgent:

    def __init__(self) -> None:
        self.name = "CollectorAgent_v12"
        self.llm = _build_llm()
        self.tools = search_service.get_tools()
        self._t = {getattr(t, "name", ""): t for t in self.tools}
        print("✅ CollectorAgent v12 — target_type-aware pipeline")

    def _call(self, name: str, args: dict):
        tool = self._t.get(name)
        if not tool: raise RuntimeError(f"Tool '{name}' not found")
        return tool.invoke(args)

    def run(self, product: str, icp: dict,
            campaign_id: str | None = None, save: bool = True) -> list[dict]:

        print(f"\n{'='*75}")
        print(f"  CollectorAgent v12 — target_type-aware")
        print(f"  Product: {product[:70]}...")
        print(f"{'='*75}\n")

        # ═══ PHASE 0+1: ICP Translation ═══
        print("🧠 Phase 0: ICP translation...")
        intel = _phase0_translate(self.llm, product, icp)
        target_type = intel.get("target_type", "vendor")
        queries_a = intel.get("queries", {}).get("track_a", [])
        queries_b = intel.get("queries", {}).get("track_b", [])

        if not queries_a and isinstance(intel.get("queries"), list):
            all_q = intel["queries"]
            queries_a = [q for q in all_q if "site:" not in q]
            queries_b = [q for q in all_q if "site:" in q]

        print(f"   🎯 Target type: {target_type}")
        print(f"   📋 Track A: {len(queries_a)} queries, Track B: {len(queries_b)} queries")
        for q in queries_a[:8]:
            print(f"     A: {q}")
        if len(queries_a) > 8:
            print(f"     ... +{len(queries_a) - 8}")
        for q in queries_b:
            print(f"     B: {q}")

        kp = intel.get("search_intelligence", {}).get("known_players", [])
        if kp:
            print(f"   🏢 Known players: {', '.join(str(p) for p in kp[:8])}")

        # ═══ PHASE 2: Search ═══
        print(f"\n🔍 Phase 2: Searching (target_type={target_type})...")
        all_cand: list[dict] = []
        dir_pages: list[dict] = []
        seen: set[str] = set()

        # Track A
        print(f"\n   Track A ({len(queries_a)} queries):")
        for q in queries_a:
            try:
                res = self._call("search_companies",
                                 {"query": q, "max_results": 10, "target_type": target_type})
                if res.get("error"):
                    print(f"   [ERR]  {q[:50]} — {res.get('error')}")
                    continue
                new = [r for r in res.get("direct_results", [])
                       if r.get("domain") and r["domain"] not in seen]
                for r in new: seen.add(r["domain"])
                all_cand.extend(new)
                dir_pages.extend(res.get("directory_hits", []))
                print(f"   [{len(new):2d} new]  {q[:65]}")
            except Exception as e:
                print(f"   [ERR]  {q[:50]} — {e}")

        # Track B queries
        for q in queries_b:
            try:
                res = self._call("search_companies",
                                 {"query": q, "max_results": 5, "target_type": target_type})
                if res.get("error"):
                    continue
                dir_pages.extend(res.get("directory_hits", []))
                for r in res.get("direct_results", []):
                    if r.get("domain") and r["domain"] not in seen:
                        seen.add(r["domain"]); all_cand.append(r)
            except Exception: pass

        # Track B scraping
        seen_urls = set()
        udirs = [dp for dp in dir_pages if dp["url"] not in seen_urls and not seen_urls.add(dp["url"])]
        if udirs:
            print(f"\n   Track B ({len(udirs)} directory pages):")
            for dp in udirs[:8]:
                try:
                    res = self._call("extract_companies_from_page", {"url": dp["url"]})
                    new = []
                    for c in res.get("candidates", []):
                        d = c.get("domain", "")
                        if d and d not in seen:
                            seen.add(d)
                            c.update({"company_score": 0, "vendor_confidence": 0.3,
                                      "is_likely_company": True, "needs_scrape": True})
                            new.append(c)
                    all_cand.extend(new)
                    print(f"   [{len(new):2d} new]  {dp['url'][:65]}")
                except Exception as e:
                    print(f"   [ERR]  {dp['url'][:50]} — {e}")

        print(f"\n   Total candidates: {len(all_cand)}")

        # ═══ PHASE 3: Homepage scraping ═══
        needs = [c for c in all_cand if c.get("needs_scrape")]
        if needs:
            print(f"\n🌐 Phase 3: Scraping {min(len(needs), 25)} homepages...")
            for c in needs[:25]:
                try:
                    p = self._call("scrape_homepage", {"url": c["website"]})
                    if p.get("error"): continue
                    for k in ["company_score", "is_likely_company", "vendor_confidence",
                              "end_user_type", "is_association", "product_keywords",
                              "description", "industry", "headquarters_country",
                              "founded_year", "employee_signal", "linkedin_url", "h1"]:
                        if p.get(k) is not None: c[k] = p[k]
                    if p.get("name_confidence", 0) > c.get("name_confidence", 0):
                        c["name"] = p["name"]; c["name_confidence"] = p["name_confidence"]
                    c["needs_scrape"] = False
                except Exception: pass

        # ═══ PRE-FILTER ═══
        print(f"\n🔎 Pre-filtering ({len(all_cand)} candidates, mode={target_type})...")
        passed, rej = _pre_filter(all_cand, target_type)
        print(f"   ✅ {len(passed)} passed  |  ❌ {len(rej)} rejected")
        if rej:
            for l in rej[:15]: print(l)
            if len(rej) > 15: print(f"   ... +{len(rej) - 15}")

        if not passed:
            print("   ⚠ No candidates passed!")
            return []

        # ═══ PHASE 4: Batch LLM classification ═══
        print(f"\n🤖 Phase 4: Classifying {len(passed)} companies ({(len(passed)+9)//10} batches, mode={target_type})...")
        classified = _phase4_classify(self.llm, passed, icp, product, target_type)

        # Post-LLM filter
        final_pass = []
        for c in classified:
            score = c.get("llm_score", 0)
            lt = c.get("llm_type", "unknown")
            # Always reject
            if lt in ("media", "association", "government", "other_non_target"): continue
            if score < 3: continue
            if c.get("llm_name"): c["name"] = c["llm_name"]
            final_pass.append(c)

        print(f"   ✅ {len(final_pass)} qualified  |  ⬇ {len(classified) - len(final_pass)} dropped")

        # ═══ PHASE 5: Dedup + save ═══
        final = _dedupe(final_pass)
        final.sort(key=lambda x: (x.get("llm_score", 0), x.get("company_score", 0)), reverse=True)

        if final and save:
            print(f"\n💾 Saving {len(final)}...")
            s = _save(final, campaign_id)
            print(f"   {s}/{len(final)} saved")

        # Report
        print(f"\n{'='*75}")
        print(f"  ✅ {len(final)} leads (target: {target_type})")
        print(f"{'='*75}\n")
        if final:
            print(f"{'─'*95}")
            print(f"  {'#':<3} {'Name':<28} {'Domain':<24} {'LLM':>3} {'CS':>4} {'VC':>4}  {'Type':<18} Industry")
            print(f"{'─'*95}")
            for i, c in enumerate(final, 1):
                print(f"  {i:<3} {_norm(c['name'])[:27]:<28} {c['domain'][:23]:<24} "
                      f"{c.get('llm_score',0):>3} {c.get('company_score',0):>4.1f} "
                      f"{c.get('vendor_confidence',0):>4.1f}  "
                      f"{c.get('llm_type','?')[:17]:<18} {(c.get('industry') or '—')[:18]}")
            print(f"{'─'*95}\n")

        return final


collector_agent = CollectorAgent()


if __name__ == "__main__":
    # TEST 1: Vendor targeting (core banking integration for vendors)
    print("\n" + "▓"*75)
    print("  TEST 1: VENDOR targeting")
    print("▓"*75)
    collector_agent.run(
        product="Core banking platform integration: we help core banking vendors deploy their platforms at client banks.",
        icp={"industries": ["Core Banking Software Vendors", "Digital Banking Platform Providers"],
             "countries": ["France", "Tunisia"], "company_sizes": ["50-500"],
             "keywords": ["core banking platform", "digital banking solution"]},
        save=False,
    )

    # TEST 2: End-client targeting (cloud consulting for enterprises)
    print("\n" + "▓"*75)
    print("  TEST 2: END_CLIENT targeting")
    print("▓"*75)
    collector_agent.run(
        product="Cloud migration and DevOps consulting: we help enterprises modernize their infrastructure to cloud-native architectures.",
        icp={"industries": ["Retail Banking", "Insurance", "E-commerce", "Telecom"],
             "countries": ["France", "Belgium"], "company_sizes": ["500-5000", "5000+"],
             "keywords": ["cloud migration", "DevOps transformation", "infrastructure modernization"]},
        save=False,
    )