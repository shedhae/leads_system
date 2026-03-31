"""
agents/agent3_collector.py  — v8

Lead collection agent: finds real software companies matching an ICP.

Architecture (v8):
  1. Smart query generation — forces homepage results, uses vendor partner
     pages, French/Arabic queries, and site: directives for directories
  2. Tavily search via search3_service v5 — returns pre-validated,
     pre-enriched company candidates with name confidence scores
  3. ICP relevance filter — does this company actually match what we need?
  4. Optional LLM name-fix — ONLY for companies with name_confidence < 0.6
     (surgical, not blanket — saves tokens and avoids introducing errors)
  5. Final dedup + save

Key improvements over v7:
  - Search service now extracts real company names (og:site_name, domain
    coherence) — eliminates "Bpifrance → thoughtmachine.net" type mismatches
  - Company validation score from search service filters out non-companies
  - ICP relevance scoring ensures results match the target profile
  - Richer output: industry, HQ country, employee signal, product keywords
  - LLM only used for 2 low-stakes tasks: query gen + name fixing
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

from services.search3_service import search_service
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

# Minimum company_score from search service to keep a result
_MIN_COMPANY_SCORE = 0.25

# Minimum name_confidence to keep without LLM name-fix attempt
_MIN_NAME_CONFIDENCE = 0.6


# ═══════════════════════════════════════════════════════════════════════════════
# ICP RELEVANCE SCORING
# ═══════════════════════════════════════════════════════════════════════════════

def _score_icp_relevance(company: dict, icp: dict, product: str) -> tuple[float, list[str]]:
    """
    Score how well a company matches the ICP (0.0 - 1.0).
    Returns (score, reasons).
    """
    score = 0.0
    reasons = []

    # Combine all text we know about the company
    text = " ".join([
        company.get("description", ""),
        " ".join(company.get("product_keywords", [])),
        company.get("industry", "") or "",
    ]).lower()

    product_lower = product.lower()

    # ── Industry match ───────────────────────────────────────────────────
    icp_industries = [i.lower() for i in icp.get("industries", [])]
    icp_keywords   = [k.lower() for k in icp.get("keywords", [])]
    company_industry = (company.get("industry") or "").lower()

    # Check if company's detected industry overlaps with ICP industries
    if company_industry:
        for ind in icp_industries:
            # Fuzzy match: check if key tokens overlap
            ind_tokens = set(ind.split())
            ci_tokens = set(company_industry.split())
            if ind_tokens & ci_tokens:
                score += 0.3
                reasons.append(f"industry match: {company_industry}")
                break

    # ── Keyword match (from ICP keywords + product description) ──────────
    all_search_terms = icp_keywords + [product_lower]
    matched_kw = []
    for kw in icp_keywords:
        kw_tokens = kw.lower().split()
        # At least half the tokens in the keyword must appear in company text
        matches = sum(1 for t in kw_tokens if t in text)
        if matches >= max(1, len(kw_tokens) // 2):
            matched_kw.append(kw)

    if len(matched_kw) >= 2:
        score += 0.3
        reasons.append(f"strong keyword match: {', '.join(matched_kw[:3])}")
    elif len(matched_kw) >= 1:
        score += 0.15
        reasons.append(f"partial keyword match: {matched_kw[0]}")

    # ── Product keyword overlap ──────────────────────────────────────────
    product_kw = company.get("product_keywords", [])
    if len(product_kw) >= 3:
        score += 0.15
        reasons.append(f"rich product signals ({len(product_kw)} keywords)")
    elif len(product_kw) >= 1:
        score += 0.05

    # ── Country match ────────────────────────────────────────────────────
    icp_countries = [c.lower() for c in icp.get("countries", [])]
    hq = (company.get("headquarters_country") or "").lower()
    if hq and any(hq in c or c in hq for c in icp_countries):
        score += 0.2
        reasons.append(f"HQ country match: {hq}")

    # ── Company score boost (from search service validation) ─────────────
    cs = company.get("company_score", 0)
    if cs >= 0.5:
        score += 0.1
        reasons.append("high company validation score")

    if not reasons:
        reasons.append("no ICP signals detected")

    return round(min(1.0, score), 2), reasons


# ═══════════════════════════════════════════════════════════════════════════════
# QUERY GENERATION
# ═══════════════════════════════════════════════════════════════════════════════

_QUERY_SYSTEM = (
    "You generate web search queries to find REAL SOFTWARE COMPANY HOMEPAGES.\n\n"
    "CRITICAL RULES:\n"
    "1. Each query must be designed to land on a company's OWN WEBSITE, not news articles\n"
    "2. Include the word 'company' or 'vendor' or 'éditeur' to force company results\n"
    "3. Add the country name to EVERY query\n"
    "4. Mix query types:\n"
    "   a) Direct: '[niche] software company [country]'\n"
    "   b) Partner: '[big vendor] certified partner [country]' (finds local implementors)\n"
    "   c) Directory: '[niche] [country] site:techbehemoths.com'\n"
    "   d) Specific: '[specific product type] vendor [country] homepage'\n"
    "   e) French: 'éditeur logiciel [niche] [pays]' (for francophone markets)\n"
    "   f) Buying signal: '[niche] company [country] partnership 2024 2025'\n\n"
    "NEVER include: top 10, best, list, ranking, statistics, market size, comparison, jobs\n"
    "NEVER use: site:crunchbase.com, site:linkedin.com, site:forbes.com\n\n"
    "Generate exactly 8-12 queries. No duplicates.\n\n"
    "OUTPUT: JSON array of strings ONLY. No explanation.\n"
    "Example: [\"core banking software company Tunisia\", \"Temenos certified partner France\"]"
)

_QUERY_PROMPT = ChatPromptTemplate.from_messages([
    ("system", _QUERY_SYSTEM),
    ("human", "{input}"),
])

_NAME_FIX_SYSTEM = (
    "You fix company names. Given a domain and a bad/generic name guess, "
    "return ONLY the correct company brand name. "
    "If you don't know the company, return the domain name formatted as a brand "
    "(e.g., 'thoughtmachine.net' → 'Thought Machine').\n\n"
    "Rules:\n"
    "- Return ONLY the brand name, nothing else\n"
    "- No quotes, no explanation, no punctuation\n"
    "- Max 50 characters\n"
    "- If the name guess is already good, return it unchanged"
)


class CollectorAgent:

    def __init__(self) -> None:
        self.name = "CollectorAgent_v8"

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
        print("✅ CollectorAgent v8 initialized — smart extraction + ICP scoring")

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

        # Find relevant vendors for partner queries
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
            lang += "\nMUST include at least 2-3 French-language queries."

        return (
            f"Product/Service: {product}\n\n"
            f"Ideal Customer Profile:\n"
            f"- Industries : {', '.join(industries)}\n"
            f"- Countries  : {', '.join(countries)}\n"
            f"- Sizes      : {', '.join(company_sizes) if company_sizes else 'any'}\n"
            f"- Keywords   : {', '.join(keywords) if keywords else 'none'}\n\n"
            f"IMPORTANT: We're looking for SOFTWARE COMPANIES / VENDORS that serve these "
            f"industries — NOT the banks/enterprises themselves.\n\n"
            f"Suggested vendors for partner queries: {', '.join(vendors)}\n"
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
        return lines[:12]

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

        # Hardcoded fallback (industry-agnostic)
        countries  = icp.get("countries", [""])
        industries = icp.get("industries", ["software"])
        keywords   = icp.get("keywords", [])
        c = " ".join(countries)
        i = industries[0] if industries else "software"
        kw = keywords[0] if keywords else i

        fallback = [
            f"{i} software company {c}",
            f"{kw} vendor {c}",
            f"{kw} platform {c}",
            f"éditeur logiciel {i.lower()} {c}",
            f"{i} solution vendor {c} site:techbehemoths.com",
            f"{kw} company {c} 2025",
            f"{i} implementation partner {c}",
            f"{kw} provider {c} homepage",
        ]
        return fallback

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
    # LLM Name Fix (surgical — only for low-confidence names)
    # ─────────────────────────────────────────────────────────────────────────

    def _fix_name_llm(self, domain: str, bad_name: str) -> str:
        """Ask LLM to fix a single company name. Returns original on failure."""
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
    # Dedup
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

    # ─────────────────────────────────────────────────────────────────────────
    # Save
    # ─────────────────────────────────────────────────────────────────────────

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
        v8 pipeline:
          1. Generate diverse search queries (LLM with robust fallback)
          2. Search via Tavily → pre-validated, enriched candidates
          3. Filter: company_score threshold + ICP relevance scoring
          4. Fix low-confidence names (surgical LLM pass)
          5. Final dedup + sort by ICP relevance + save
        """
        print(f"\n{'='*70}")
        print(f"  CollectorAgent v8 — smart extraction + ICP scoring")
        print(f"  Product: {product[:65]}...")
        print(f"{'='*70}\n")

        # ── 1. Generate queries ──────────────────────────────────────────
        print("📝 Generating search queries...")
        queries = self._generate_queries(product, icp)
        print(f"   {len(queries)} queries generated:")
        for q in queries:
            print(f"     • {q}")

        # ── 2. Search (domain-dedup across queries) ──────────────────────
        print(f"\n🔍 Searching ({len(queries)} queries)...")
        all_candidates : list[dict] = []
        seen_domains   : set[str]   = set()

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

        # ── 3. Filter: company score + ICP relevance ─────────────────────
        print(f"\n🔎 Filtering (company validation + ICP relevance)...")
        passed   = []
        rejected = []

        for c in all_candidates:
            name   = c.get("name", "")
            domain = c.get("domain", "")
            cs     = c.get("company_score", 0)

            # Gate 1: Is this even a real company page?
            if not c.get("is_likely_company", False) and cs < _MIN_COMPANY_SCORE:
                rejected.append(
                    f"  ✗ {name[:45]:<45} | {domain:<30} | "
                    f"company_score={cs} (below {_MIN_COMPANY_SCORE})"
                )
                continue

            # Gate 2: Does it match our ICP?
            icp_score, icp_reasons = _score_icp_relevance(c, icp, product)

            # We keep companies with ANY ICP signal (score > 0) OR
            # companies with very high company_score (they're clearly
            # real software companies, worth investigating even if ICP
            # match is weak)
            if icp_score == 0 and cs < 0.5:
                rejected.append(
                    f"  ✗ {name[:45]:<45} | {domain:<30} | "
                    f"icp_score=0, company_score={cs}"
                )
                continue

            c["icp_score"]   = icp_score
            c["icp_reasons"] = icp_reasons
            passed.append(c)

        print(f"   ✅ {len(passed)} passed  |  ❌ {len(rejected)} rejected")
        if rejected:
            print("\n   Rejected:")
            for line in rejected[:25]:  # cap output
                print(line)
            if len(rejected) > 25:
                print(f"   ... and {len(rejected) - 25} more")

        # ── 4. Fix low-confidence names ──────────────────────────────────
        names_to_fix = [
            c for c in passed
            if c.get("name_confidence", 1) < _MIN_NAME_CONFIDENCE
        ]
        if names_to_fix:
            print(f"\n🔧 Fixing {len(names_to_fix)} low-confidence names...")
            for c in names_to_fix:
                old_name = c["name"]
                c["name"] = self._fix_name_llm(c["domain"], old_name)
                if c["name"] != old_name:
                    print(f"   {old_name} → {c['name']}  ({c['domain']})")

        # ── 5. Final dedup + sort ────────────────────────────────────────
        final = self._dedupe(passed)
        # Sort by ICP relevance (highest first), then company score
        final.sort(key=lambda x: (x.get("icp_score", 0), x.get("company_score", 0)), reverse=True)

        if len(final) < len(passed):
            print(f"   Dedup: {len(passed)} → {len(final)}")

        # ── 6. Save ──────────────────────────────────────────────────────
        if final and save:
            print("\n💾 Saving...")
            saved = self._save(final, campaign_id)
            print(f"   {saved}/{len(final)} saved")

        # ── Report ───────────────────────────────────────────────────────
        print(f"\n{'='*70}")
        print(f"  ✅ Done — {len(final)} qualified companies")
        print(f"{'='*70}\n")

        if final:
            print(f"{'─'*70}")
            print(f"  {'#':<4} {'Name':<35} {'Domain':<28} {'ICP':>4} {'Co':>4}  Industry")
            print(f"{'─'*70}")
            for i, c in enumerate(final, 1):
                print(
                    f"  {i:<4} {c['name'][:34]:<35} {c['domain'][:27]:<28} "
                    f"{c.get('icp_score',0):>4.1f} {c.get('company_score',0):>4.1f}  "
                    f"{(c.get('industry') or '—')[:25]}"
                )
            print(f"{'─'*70}\n")

        return final


# ═══════════════════════════════════════════════════════════════════════════════
# Singleton
# ═══════════════════════════════════════════════════════════════════════════════

collector_agent = CollectorAgent()


if __name__ == "__main__":
    test_icp = {
       "industries": [
        # TYPE OF COMPANY (éditeurs de plateformes)
        "Core Banking Software Vendors",
        "Digital Banking Platform Providers",
        "Open Banking API Vendors",
        "Banking Middleware Providers",
        "Payment Orchestration Platforms",
        "Treasury Management Software"
    ],
    "countries": [
        "France",      # Sopra, Cegid, Société Générale Tech
        "Belgium",     # KBC, BNP Paribas Fortis
        "Switzerland", # UBS, Credit Suisse Tech
        "Tunisia",     # Vermeg, Amen IT
    ],
    "company_sizes": ["50-500", "500-2000"],  # Vendors mid-size (pas les géants US)

    "keywords": [
        # Ce que disent leurs sites
        "core banking platform",
        "digital banking solution",
        "banking middleware",
        "cloud core banking",
        "open banking APIs",
        "payment orchestration platform",
        "banking SaaS",
        "éditeur core banking",
        "plateforme bancaire digitale",
        "logiciel bancaire cloud"
    ],

    "buying_signals": [
        # Signaux qu’ils cherchent des intégrateurs
        "seeking system integrators",
        "channel partner program",
        "integration partner network",
        "expanded to new markets",
        "new banking platform launch",
        "ISO 20022 compliance",
        "hiring field implementation engineers"
    ],

    "target_job_titles": [
        "VP Partnerships",
        "Head of Channel Sales",
        "Director of Alliances",
        "CTO",
        "Head of Professional Services",
        "Partner Enablement Manager",
        "VP System Integration",
        "Director of Field Engineering"
    ]
    }

    companies = collector_agent.run(
        product     =  "Core banking platform integration and deployment services: "
        "we help core banking vendors deploy, customize, integrate, and go-live "
        "their platforms at client banks. Full cycle: assessment, data migration, "
        "custom development, training, and 24/7 support.",
        icp         = test_icp,
        campaign_id = None,
        save        = False,
    )

    print(f"\n{'═'*70}")
    print(f"  FINAL RESULTS: {len(companies)} companies")
    print(f"{'═'*70}\n")
    for i, c in enumerate(companies, 1):
        print(f"[{i:2d}] {c['name']:<35} | {c['website']:<35} | ICP={c.get('icp_score',0):.1f}")
        if c.get("industry"):
            print(f"     Industry: {c['industry']}")
        if c.get("headquarters_country"):
            print(f"     HQ: {c['headquarters_country']}")
        if c.get("description"):
            print(f"     Desc: {c['description'][:100]}...")
        print()