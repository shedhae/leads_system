"""
agents/agent3_collector.py  — v10

Fixes from v9 test (38 results, 34% noise):

KEY CHANGES:
  1. vendor_confidence is now a float (0-1) from search service, not boolean
     → Gate uses 0.3 threshold: below = reject as likely end-user
  2. end_user_type from search service used as hard reject gate
     → If classified as "bank"/"broker"/"telecom"/"insurance" = instant reject
  3. Association rejection — .org/.ch sites with membership language
  4. ICP scoring requires vendor_confidence >= 0.3 to get full score
     → Otherwise capped at 0.3 max (can't be a top lead if we're not
       sure it's even a vendor)
  5. Query generation improved — per-country queries instead of all countries
     in one query, which dilutes results
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime

from langchain_openai import ChatOpenAI
from langchain_community.chat_models import ChatOllama
from langchain_core.prompts import ChatPromptTemplate

from services.search4_service import search_service
from db.postgres import save_company
from config.config import settings


# ═══════════════════════════════════════════════════════════════════════════════
# CONSTANTS
# ═══════════════════════════════════════════════════════════════════════════════

_FRANCOPHONE_COUNTRIES = {
    "tunisia", "tunisie", "morocco", "maroc", "algeria", "algerie",
    "senegal", "ivory coast", "cote d'ivoire", "cameroon", "cameroun",
    "mali", "burkina faso", "madagascar", "lebanon", "liban",
    "france", "belgium", "belgique", "luxembourg", "switzerland", "suisse",
}

_ARABIC_COUNTRIES = {
    "tunisia", "egypt", "saudi arabia", "uae", "jordan", "lebanon",
    "morocco", "algeria", "iraq", "kuwait", "qatar", "bahrain",
}

_VENDOR_PARTNER_PAGES = {
    "banking": ["Temenos", "Finastra", "Mambu", "Backbase", "Sopra Banking"],
    "fintech": ["Temenos", "Finastra", "Mambu", "Backbase"],
    "erp": ["Odoo", "SAP", "Oracle", "Microsoft Dynamics", "Sage"],
    "crm": ["Salesforce", "HubSpot", "Zoho CRM"],
    "hr": ["SAP SuccessFactors", "Oracle HCM", "Workday"],
    "payment": ["Stripe", "Adyen", "Worldline"],
    "insurance": ["Guidewire", "Duck Creek", "Sapiens"],
}

# Thresholds
_MIN_COMPANY_SCORE     = 0.2
_MIN_VENDOR_CONFIDENCE = 0.3   # below this = likely end-user, reject
_MIN_NAME_CONFIDENCE   = 0.6


# ═══════════════════════════════════════════════════════════════════════════════
# VENDOR LANGUAGE (used in ICP scoring as a boost/penalty)
# ═══════════════════════════════════════════════════════════════════════════════

_VENDOR_LANGUAGE = [
    "our platform", "our solution", "our product", "our software",
    "notre plateforme", "notre solution", "notre produit",
    "deploy", "implement", "go-live", "onboard",
    "our clients", "our customers", "nos clients",
    "trusted by", "used by", "chosen by",
    "pricing", "request a demo", "book a demo", "get started",
    "partner with us", "become a partner",
    "system integrator", "integration partner",
    "partner program", "channel partner",
]


# ═══════════════════════════════════════════════════════════════════════════════
# ICP RELEVANCE SCORING (v3 — vendor-gated, per-field)
# ═══════════════════════════════════════════════════════════════════════════════

def _score_icp_relevance(company: dict, icp: dict, product: str) -> tuple[float, list[str]]:
    score = 0.0
    reasons = []

    text = " ".join([
        company.get("description", ""),
        " ".join(company.get("product_keywords", [])),
        company.get("industry", "") or "",
    ]).lower()

    # ── Industry match (max 0.25) ────────────────────────────────────────
    icp_industries = [i.lower() for i in icp.get("industries", [])]
    company_industry = (company.get("industry") or "").lower()

    if company_industry:
        for ind in icp_industries:
            ind_tokens = set(ind.split())
            ci_tokens = set(company_industry.replace("/", " ").replace("-", " ").split())
            overlap = ind_tokens & ci_tokens
            if len(overlap) >= 2 or ind in company_industry or company_industry in ind:
                score += 0.25
                reasons.append(f"industry: {company_industry}")
                break

    # ── Keyword match (max 0.3) — tighter: 2/3 token overlap ────────────
    icp_keywords = [k.lower() for k in icp.get("keywords", [])]
    matched_kw = []
    for kw in icp_keywords:
        kw_tokens = kw.split()
        if len(kw_tokens) <= 2:
            matches = sum(1 for t in kw_tokens if t in text)
            if matches == len(kw_tokens):
                matched_kw.append(kw)
        else:
            matches = sum(1 for t in kw_tokens if t in text)
            if matches >= max(2, (len(kw_tokens) * 2) // 3):
                matched_kw.append(kw)

    if len(matched_kw) >= 3:
        score += 0.3
        reasons.append(f"strong kw: {', '.join(matched_kw[:3])}")
    elif len(matched_kw) >= 2:
        score += 0.2
        reasons.append(f"good kw: {', '.join(matched_kw[:2])}")
    elif len(matched_kw) >= 1:
        score += 0.1
        reasons.append(f"partial kw: {matched_kw[0]}")

    # ── Vendor language check (boost/penalty) ────────────────────────────
    vendor_matches = sum(1 for v in _VENDOR_LANGUAGE if v in text)
    if vendor_matches >= 2:
        score += 0.1
        reasons.append(f"vendor language ({vendor_matches})")
    elif vendor_matches == 0 and score > 0:
        score -= 0.1
        reasons.append("no vendor language — may be end-user")

    # ── Product keyword richness ─────────────────────────────────────────
    product_kw = company.get("product_keywords", [])
    if len(product_kw) >= 4:
        score += 0.1
        reasons.append(f"rich product signals ({len(product_kw)})")
    elif len(product_kw) >= 2:
        score += 0.05

    # ── Country match ────────────────────────────────────────────────────
    icp_countries = [c.lower() for c in icp.get("countries", [])]
    hq = (company.get("headquarters_country") or "").lower()
    if hq and any(hq in c or c in hq for c in icp_countries):
        score += 0.15
        reasons.append(f"HQ: {hq}")

    # ── Company score boost ──────────────────────────────────────────────
    cs = company.get("company_score", 0)
    if cs >= 0.5:
        score += 0.1
        reasons.append("high validation score")

    # ── Vendor confidence gate ───────────────────────────────────────────
    # If vendor_confidence is low, cap the ICP score — we can't be confident
    # this is a real lead if we're not sure it's a vendor
    vc = company.get("vendor_confidence", 0.3)
    if vc < _MIN_VENDOR_CONFIDENCE and score > 0.3:
        score = 0.3
        reasons.append(f"ICP capped: vendor_confidence={vc}")

    if vc >= 0.7:
        score += 0.05
        reasons.append("confirmed vendor")

    if not reasons:
        reasons.append("no ICP signals")

    return round(min(1.0, max(0, score)), 2), reasons


# ═══════════════════════════════════════════════════════════════════════════════
# QUERY GENERATION
# ═══════════════════════════════════════════════════════════════════════════════

_QUERY_SYSTEM = (
    "You generate web search queries to find REAL SOFTWARE VENDOR HOMEPAGES.\n\n"
    "CRITICAL RULES:\n"
    "1. We want SOFTWARE VENDORS / EDITORS — companies that BUILD and SELL software products\n"
    "2. We do NOT want: banks, brokers, telecoms, consultancies, news sites, associations\n"
    "3. Include 'vendor', 'company', 'éditeur', or 'software' in most queries\n"
    "4. Add the country name to EVERY query\n"
    "5. Generate 1-2 queries PER COUNTRY (not all countries in one query)\n"
    "6. Mix query types:\n"
    "   a) Direct: '[niche] software vendor [country]'\n"
    "   b) Partner: '[big platform] certified partner [country]'\n"
    "   c) French: 'éditeur logiciel [niche] [pays]' (for francophone)\n"
    "   d) Arabic: Arabic script for Arabic-speaking markets\n"
    "   e) Signal: '[niche] vendor [country] partnership 2024 2025'\n"
    "   f) Specific: 'payment orchestration software company [country]'\n\n"
    "NEVER include: top 10, best, list, ranking, statistics, market size, jobs\n"
    "NEVER use: site:crunchbase.com, site:linkedin.com, site:forbes.com\n\n"
    "Generate 10-16 queries. No duplicates. One query per line in a JSON array.\n\n"
    "OUTPUT: JSON array of strings ONLY. No explanation.\n"
    "Example: [\"core banking software vendor Tunisia\", \"Temenos certified partner France\"]"
)

_QUERY_PROMPT = ChatPromptTemplate.from_messages([
    ("system", _QUERY_SYSTEM),
    ("human", "{input}"),
])

_NAME_FIX_SYSTEM = (
    "You fix company names. Given a domain and a bad/generic name guess, "
    "return ONLY the correct company brand name.\n"
    "If you don't know the company, return the domain formatted as a brand "
    "(e.g., 'thoughtmachine.net' → 'Thought Machine').\n"
    "Rules: return ONLY the brand name, no quotes, no explanation, max 50 chars."
)


class CollectorAgent:

    def __init__(self) -> None:
        self.name = "CollectorAgent_v10"

        if settings.Qwen_API_KEY:
            self.llm = ChatOpenAI(
                model       = os.getenv("QWEN_MODEL", "qwen-2.5-72b-instruct"),
                api_key     = settings.Qwen_API_KEY,
                base_url    = os.getenv("QWEN_BASE_URL", "https://openrouter.ai/api/v1"),
                temperature = 0,
            )
        elif settings.GROK_API_KEY:
            self.llm = ChatOpenAI(
                model       = os.getenv("GROK_MODEL", "grok-4-1-fast-reasoning"),
                api_key     = settings.GROK_API_KEY,
                base_url    = os.getenv("GROK_BASE_URL", "https://console.x.ai/api/grok/v1"),
                temperature = 0,
            )
        else:
            self.llm = ChatOllama(
                model    = os.getenv("OLLAMA_MODEL", "llama3.1"),
                base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
                temperature = 0,
            )

        self.query_prompt = _QUERY_PROMPT
        self.tools        = search_service.get_tools()
        print("✅ CollectorAgent v10 — vendor confidence gating + end-user type rejection")

    # ─────────────────────────────────────────────────────────────────────────
    # Query generation
    # ─────────────────────────────────────────────────────────────────────────

    def _build_query_task(self, product: str, icp: dict) -> str:
        industries    = icp.get("industries", [])
        countries     = icp.get("countries", [])
        company_sizes = icp.get("company_sizes", [])
        keywords      = icp.get("keywords", [])
        countries_lower = [c.lower() for c in countries]
        is_francophone = any(c in _FRANCOPHONE_COUNTRIES for c in countries_lower)
        is_arabic      = any(c in _ARABIC_COUNTRIES for c in countries_lower)

        ind_lower = " ".join(industries).lower() + " " + " ".join(keywords).lower()
        vendors = []
        for cat, vlist in _VENDOR_PARTNER_PAGES.items():
            if cat in ind_lower:
                vendors.extend(vlist[:3])
        vendors = list(dict.fromkeys(vendors))[:5]
        if not vendors:
            vendors = ["Temenos", "Odoo", "SAP"]

        lang = ""
        if is_francophone:
            lang += "\nMUST include 2-3 French-language queries."
        if is_arabic:
            lang += "\nMUST include 1-2 Arabic-script queries."

        return (
            f"Product/Service we sell: {product}\n\n"
            f"We want to find SOFTWARE VENDORS that match this profile:\n"
            f"- Industries they serve: {', '.join(industries)}\n"
            f"- Countries (generate queries per country): {', '.join(countries)}\n"
            f"- Company sizes: {', '.join(company_sizes) if company_sizes else 'any'}\n"
            f"- Keywords on their websites: {', '.join(keywords) if keywords else 'none'}\n\n"
            f"IMPORTANT: Find companies that BUILD and SELL software products.\n"
            f"NOT banks, NOT consulting firms, NOT news sites, NOT associations.\n\n"
            f"Big platforms whose partner pages to search: {', '.join(vendors)}\n"
            f"{lang}"
        )

    def _parse_queries(self, text: str) -> list[str]:
        text = (text or "").strip()
        start, end = text.find("["), text.rfind("]")
        if start != -1 and end != -1:
            fragment = text[start:end + 1]
            fragment = re.sub(r",\s*]", "]", fragment)
            try:
                parsed = json.loads(fragment)
                if isinstance(parsed, list):
                    clean = [str(q).strip() for q in parsed if str(q).strip()]
                    if clean:
                        return clean
            except json.JSONDecodeError:
                pass
        queries = re.findall(r'"([^"]{8,120})"', text)
        if queries:
            return queries
        lines = [l.strip().strip('"').strip("'").strip("-").strip()
                 for l in text.splitlines() if len(l.strip()) > 8]
        return lines[:16]

    def _generate_queries(self, product: str, icp: dict) -> list[str]:
        try:
            task     = self._build_query_task(product, icp)
            response = self.llm.invoke(self.query_prompt.format_messages(input=task))
            queries  = self._parse_queries(response.content)
            if len(queries) >= 4:
                seen, clean = set(), []
                for q in queries:
                    ql = q.lower().strip()
                    if ql not in seen and len(q) > 5:
                        seen.add(ql)
                        clean.append(q)
                return clean
        except Exception as e:
            print(f"  ⚠  Query generation failed: {e}")

        # Hardcoded fallback — generates per-country queries
        countries  = icp.get("countries", ["France"])
        industries = icp.get("industries", ["software"])
        keywords   = icp.get("keywords", [])
        i = industries[0] if industries else "banking software"
        kw = keywords[0] if keywords else i

        fallback = []
        for c in countries[:4]:
            fallback.append(f"{i} software vendor {c}")
            fallback.append(f"{kw} vendor {c}")
        fallback.extend([
            f"Temenos certified partner {countries[0]}",
            f"Finastra implementation partner {countries[0]}",
        ])
        if any(c.lower() in _FRANCOPHONE_COUNTRIES for c in countries):
            fallback.append(f"éditeur logiciel {i.lower()} France")
            fallback.append(f"éditeur logiciel bancaire Tunisie")

        # Deduplicate
        seen, clean = set(), []
        for q in fallback:
            ql = q.lower()
            if ql not in seen:
                seen.add(ql)
                clean.append(q)
        return clean[:14]

    # ─────────────────────────────────────────────────────────────────────────
    # Search
    # ─────────────────────────────────────────────────────────────────────────

    def _find_tool(self, name: str):
        for t in self.tools:
            if getattr(t, "name", "") == name:
                return t
        return None

    def _search_raw(self, query: str) -> list[dict]:
        tool = self._find_tool("search_companies")
        if not tool:
            raise RuntimeError("search_companies tool not found")
        result = tool.invoke({"query": query, "max_results": 10})
        return result.get("direct_results", [])

    # ─────────────────────────────────────────────────────────────────────────
    # LLM Name Fix
    # ─────────────────────────────────────────────────────────────────────────

    def _fix_name_llm(self, domain: str, bad_name: str) -> str:
        try:
            prompt = f"Domain: {domain}\nCurrent name guess: {bad_name}\nCorrect brand name:"
            response = self.llm.invoke([
                {"role": "system", "content": _NAME_FIX_SYSTEM},
                {"role": "user", "content": prompt},
            ])
            fixed = response.content.strip().strip('"').strip("'").strip()
            if 2 <= len(fixed) <= 55:
                return fixed
        except Exception:
            pass
        return bad_name

    # ─────────────────────────────────────────────────────────────────────────
    # Dedup + Save
    # ─────────────────────────────────────────────────────────────────────────

    def _dedupe(self, companies: list[dict]) -> list[dict]:
        seen, unique = set(), []
        for c in companies:
            key = c.get("domain", "").lower().strip()
            if not key or key in seen:
                continue
            seen.add(key)
            unique.append(c)
        return unique

    def _save(self, companies: list[dict], campaign_id: str | None) -> int:
        saved = 0
        for c in companies:
            try:
                save_company({
                    "id"                  : str(uuid.uuid4()),
                    "name"                : c["name"],
                    "website"             : c["website"],
                    "domain"              : c["domain"],
                    "description"         : c.get("description", ""),
                    "industry"            : c.get("industry"),
                    "headquarters_country": c.get("headquarters_country"),
                    "employee_signal"     : c.get("employee_signal"),
                    "linkedin_url"        : c.get("linkedin_url"),
                    "icp_score"           : c.get("icp_score", 0),
                    "company_score"       : c.get("company_score", 0),
                    "vendor_confidence"   : c.get("vendor_confidence", 0),
                    "status"              : "collected",
                    "score"               : 0,
                    "segment"             : "COLD",
                    "campaign_id"         : campaign_id,
                    "created_at"          : datetime.now(),
                    "updated_at"          : datetime.now(),
                })
                saved += 1
            except Exception as e:
                print(f"  ⚠  Save failed: {c.get('name')} — {e}")
        return saved

    # ─────────────────────────────────────────────────────────────────────────
    # Main pipeline
    # ─────────────────────────────────────────────────────────────────────────

    def run(
        self,
        product    : str,
        icp        : dict,
        campaign_id: str | None = None,
        save       : bool = True,
    ) -> list[dict]:
        """
        v10 pipeline:
          1. Generate queries (per-country, LLM + fallback)
          2. Tavily search → enriched candidates with entity classification
          3. Gate 1: company_score threshold
          4. Gate 2: end_user_type hard reject (bank/broker/telecom/insurance)
          5. Gate 3: vendor_confidence threshold
          6. Gate 4: association rejection
          7. Gate 5: ICP relevance scoring (vendor-gated)
          8. Fix low-confidence names (surgical LLM)
          9. Dedup + sort by ICP score + save
        """
        print(f"\n{'='*70}")
        print(f"  CollectorAgent v10 — vendor confidence gating")
        print(f"  Product: {product[:65]}...")
        print(f"{'='*70}\n")

        # ── 1. Generate queries ──────────────────────────────────────────
        print("📝 Generating search queries...")
        queries = self._generate_queries(product, icp)
        print(f"   {len(queries)} queries:")
        for q in queries:
            print(f"     • {q}")

        # ── 2. Search ────────────────────────────────────────────────────
        print(f"\n🔍 Searching ({len(queries)} queries)...")
        all_candidates: list[dict] = []
        seen_domains: set[str] = set()

        for query in queries:
            try:
                results = self._search_raw(query)
                new = []
                for r in results:
                    d = r.get("domain", "")
                    if d and d not in seen_domains:
                        seen_domains.add(d)
                        new.append(r)
                all_candidates.extend(new)
                print(f"   [{len(new):2d} new / {len(results):2d} raw]  {query}")
            except Exception as e:
                print(f"   [ ERR ]  {query}  — {e}")

        print(f"\n   Total unique candidates: {len(all_candidates)}")

        # ── 3-7. Multi-gate filtering ────────────────────────────────────
        print(f"\n🔎 Filtering (5 gates)...")
        passed = []
        rejected = []

        for c in all_candidates:
            name   = c.get("name", "")
            domain = c.get("domain", "")
            cs     = c.get("company_score", 0)
            vc     = c.get("vendor_confidence", 0.3)
            eut    = c.get("end_user_type")

            # Gate 1: Company score
            if not c.get("is_likely_company", False) and cs < _MIN_COMPANY_SCORE:
                rejected.append(f"  ✗ {name[:35]:<35} {domain:<25} G1:company_score={cs}")
                continue

            # Gate 2: End-user type hard reject
            if eut in ("bank", "broker", "telecom", "insurance", "money_transfer"):
                rejected.append(f"  ✗ {name[:35]:<35} {domain:<25} G2:end_user={eut}")
                continue

            # Gate 3: Vendor confidence
            if vc < _MIN_VENDOR_CONFIDENCE and cs < 0.4:
                rejected.append(f"  ✗ {name[:35]:<35} {domain:<25} G3:vendor_conf={vc}")
                continue

            # Gate 4: Association
            if c.get("is_association", False):
                rejected.append(f"  ✗ {name[:35]:<35} {domain:<25} G4:association")
                continue

            # Gate 5: ICP relevance
            icp_score, icp_reasons = _score_icp_relevance(c, icp, product)

            # Keep if: ICP > 0 OR (high company_score AND decent vendor_confidence)
            if icp_score == 0 and not (cs >= 0.5 and vc >= 0.5):
                rejected.append(f"  ✗ {name[:35]:<35} {domain:<25} G5:icp=0")
                continue

            c["icp_score"] = icp_score
            c["icp_reasons"] = icp_reasons
            passed.append(c)

        print(f"   ✅ {len(passed)} passed  |  ❌ {len(rejected)} rejected")
        if rejected:
            print("\n   Rejected:")
            for line in rejected[:35]:
                print(line)
            if len(rejected) > 35:
                print(f"   ... and {len(rejected) - 35} more")

        # ── 8. Fix low-confidence names ──────────────────────────────────
        names_to_fix = [c for c in passed if c.get("name_confidence", 1) < _MIN_NAME_CONFIDENCE]
        if names_to_fix:
            print(f"\n🔧 Fixing {len(names_to_fix)} low-confidence names...")
            for c in names_to_fix:
                old_name = c["name"]
                c["name"] = self._fix_name_llm(c["domain"], old_name)
                if c["name"] != old_name:
                    print(f"   {old_name} → {c['name']}  ({c['domain']})")

        # ── 9. Dedup + sort ──────────────────────────────────────────────
        final = self._dedupe(passed)
        final.sort(key=lambda x: (
            x.get("icp_score", 0),
            x.get("company_score", 0),
            x.get("vendor_confidence", 0),
        ), reverse=True)

        if len(final) < len(passed):
            print(f"   Dedup: {len(passed)} → {len(final)}")

        # ── 10. Save ─────────────────────────────────────────────────────
        if final and save:
            print("\n💾 Saving...")
            saved = self._save(final, campaign_id)
            print(f"   {saved}/{len(final)} saved")

        # ── Report ───────────────────────────────────────────────────────
        print(f"\n{'='*70}")
        print(f"  ✅ Done — {len(final)} qualified vendor leads")
        print(f"{'='*70}\n")

        if final:
            print(f"{'─'*90}")
            print(f"  {'#':<4} {'Name':<30} {'Domain':<25} {'ICP':>5} {'Co':>5} {'VC':>5}  Industry")
            print(f"{'─'*90}")
            for i, c in enumerate(final, 1):
                print(
                    f"  {i:<4} {c['name'][:29]:<30} {c['domain'][:24]:<25} "
                    f"{c.get('icp_score', 0):>5.2f} {c.get('company_score', 0):>5.2f} "
                    f"{c.get('vendor_confidence', 0):>5.2f}  "
                    f"{(c.get('industry') or '—')[:20]}"
                )
            print(f"{'─'*90}\n")

        return final


# ═══════════════════════════════════════════════════════════════════════════════
# Singleton
# ═══════════════════════════════════════════════════════════════════════════════

collector_agent = CollectorAgent()


if __name__ == "__main__":
    test_icp = {
        "industries": [
            "Core Banking Software Vendors",
            "Digital Banking Platform Providers",
            "Open Banking API Vendors",
            "Banking Middleware Providers",
            "Payment Orchestration Platforms",
            "Treasury Management Software",
        ],
        "countries": ["France", "Belgium", "Switzerland", "Tunisia"],
        "company_sizes": ["50-500", "500-2000"],
        "keywords": [
            "core banking platform",
            "digital banking solution",
            "banking middleware",
            "cloud core banking",
            "open banking APIs",
            "payment orchestration platform",
            "banking SaaS",
            "éditeur core banking",
            "plateforme bancaire digitale",
            "logiciel bancaire cloud",
        ],
        "buying_signals": [
            "seeking system integrators",
            "channel partner program",
            "integration partner network",
            "expanded to new markets",
            "new banking platform launch",
            "ISO 20022 compliance",
        ],
        "target_job_titles": [
            "VP Partnerships", "Head of Channel Sales",
            "Director of Alliances", "CTO",
            "Head of Professional Services",
        ],
    }

    companies = collector_agent.run(
        product=(
            "Core banking platform integration and deployment services: "
            "we help core banking vendors deploy, customize, integrate, "
            "and go-live their platforms at client banks."
        ),
        icp=test_icp,
        campaign_id=None,
        save=False,
    )

    print(f"\n{'═'*90}")
    print(f"  FINAL: {len(companies)} vendor leads")
    print(f"{'═'*90}\n")
    for i, c in enumerate(companies, 1):
        print(f"[{i:2d}] {c['name']:<30} | {c['website']:<35} | ICP={c.get('icp_score',0):.2f} | VC={c.get('vendor_confidence',0):.2f}")
        if c.get("industry"):
            print(f"     Industry: {c['industry']}")
        if c.get("headquarters_country"):
            print(f"     HQ: {c['headquarters_country']}")
        if c.get("description"):
            print(f"     {c['description'][:120]}...")
        print()