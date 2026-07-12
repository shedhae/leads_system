"""
═══════════════════════════════════════════════════════════════════════════════
AGENT 1 (CAMPAIGN COLLECTOR) — EVALUATION
═══════════════════════════════════════════════════════════════════════════════

TASK TYPE
    Agent 1 is an *Information Retrieval / discovery* component: given a campaign
    (service description + ICP) it returns a ranked list of candidate companies.
    We therefore evaluate it with the **canonical IR metric set**.

METRICS  (all standard, none invented)
    1. Precision@k   — fraction of the top-k returned companies that are relevant.
                       Manning, Raghavan & Schütze, *Introduction to Information
                       Retrieval* (2008), ch. 8.
    2. Recall        — fraction of the known-relevant companies that were found.
    3. F1-score      — harmonic mean of precision and recall.
    4. MAP           — Mean Average Precision: rewards ranking relevant companies
                       higher in the list (mean of per-campaign Average Precision).

HOW GROUND TRUTH IS OBTAINED WITHOUT MANUAL LABELLING
    • Relevance labels (used by Precision@k and MAP) are produced by an
      **LLM-as-a-judge** — Grok (x.ai), a *different* model from the one Agent 1
      uses for discovery (Qwen), to avoid self-preference bias.
      (Zheng et al., "Judging LLM-as-a-Judge", NeurIPS 2023; Liu et al.,
      "G-Eval", EMNLP 2023.) The judge sees the campaign service + ICP and decides,
      per company, relevant vs. not-relevant.

    • Recall uses **seed-based / known-item retrieval** (the standard IR workaround
      when the full relevant set cannot be enumerated): each test campaign ships a
      curated `gold_companies` list of real, web-prominent firms that genuinely
      match the ICP. Recall = |gold rediscovered| / |gold|. This is a *lower bound*
      on true recall and is reported as such.

REPRODUCIBILITY / COST
    Both the (slow, paid) agent runs and the judge labels are cached under
    scripts/eval_outputs_agent1/. Re-running only recomputes the arithmetic unless
    you pass --fresh-runs / --fresh-judge.

USAGE
    python scripts/evaluate_agent1.py                # run everything (uses cache)
    python scripts/evaluate_agent1.py --fresh-runs   # re-run Agent 1 (paid)
    python scripts/evaluate_agent1.py --fresh-judge  # re-run the judge only
    python scripts/evaluate_agent1.py --k 5 10       # precision@ cut-offs to report
    python scripts/evaluate_agent1.py --campaigns vendor_core_banking
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

# ── make project root importable (scripts/ -> project root) ────────────────────
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from langchain_openai import ChatOpenAI            # noqa: E402

from config.config import settings                 # noqa: E402

OUT_DIR = ROOT / "scripts" / "eval_outputs_agent1"
OUT_DIR.mkdir(parents=True, exist_ok=True)


# ═══════════════════════════════════════════════════════════════════════════════
# TEST CAMPAIGNS  (diversity benchmark)
# ═══════════════════════════════════════════════════════════════════════════════
# The system is GENERIC: it must work on whatever ICP an end user enters. We are
# therefore NOT evaluating one target market — we are evaluating *generalisation*
# across the ICP input space. This fixture set is a deliberately diverse benchmark
# that spans the axes the agents branch on:
#   • target_type : vendor (2) · end_client (2) · mixed (2)   ← Agent 1 Phase 0 / Agent 2
#   • geography   : Europe-wide · France ×2 · Germany · United States · United Kingdom
#   • industry    : core-banking · CRM · cybersecurity · manufacturing · retail · data
# Metrics are macro-averaged over these campaigns; the spread (mean ± std) tells you
# how *consistently* the system performs regardless of the ICP given to it.
#
# `gold_companies` = curated known-item set used for RECALL (real, web-prominent
# firms). RULE: every gold company is kept STRICTLY consistent with its ICP
# (industry + at least one of the ICP countries), otherwise correct country
# filtering by the agent would unfairly depress recall. Edit / extend freely.
# `expected_target_type` documents the Phase-0 branch this ICP should trigger
# (not used by the metrics; useful when sanity-checking agent behaviour).
# ───────────────────────────────────────────────────────────────────────────────
TEST_CAMPAIGNS: list[dict] = [
    {
        "id": "vendor_core_banking_eu",
        "expected_target_type": "vendor",
        "service": (
            "We build a digital core-banking software platform and APIs for banks "
            "and fintechs. Our product is a SaaS banking platform."
        ),
        "icp": {
            "industries": ["Core Banking Software", "Fintech Platforms", "SaaS Providers"],
            "countries": ["United Kingdom", "France", "Germany", "Netherlands",
                          "Switzerland", "Estonia"],
            "keywords": ["core banking platform", "banking software", "fintech API"],
            "company_sizes": [],
        },
        "gold_companies": [
            {"name": "Temenos", "domain": "temenos.com"},               # Switzerland
            {"name": "Finastra", "domain": "finastra.com"},             # United Kingdom
            {"name": "Mambu", "domain": "mambu.com"},                   # Germany
            {"name": "Thought Machine", "domain": "thoughtmachine.net"},# United Kingdom
            {"name": "Backbase", "domain": "backbase.com"},             # Netherlands
            {"name": "Sopra Banking Software", "domain": "soprabanking.com"},  # France
            {"name": "Tuum", "domain": "tuum.com"},                     # Estonia
        ],
    },
    {
        "id": "vendor_crm_saas_france",
        "expected_target_type": "vendor",
        "service": (
            "We sell a SaaS CRM and sales-automation platform. Our software helps "
            "small and mid-size businesses manage their sales pipeline."
        ),
        "icp": {
            "industries": ["CRM Software", "SaaS Providers", "Sales Software"],
            "countries": ["France"],
            "keywords": ["CRM platform", "sales automation software", "SaaS CRM"],
            "company_sizes": [],
        },
        "gold_companies": [  # all France-based CRM/SaaS vendors
            {"name": "Brevo", "domain": "brevo.com"},
            {"name": "Sellsy", "domain": "sellsy.com"},
            {"name": "Axonaut", "domain": "axonaut.com"},
            {"name": "noCRM.io", "domain": "nocrm.io"},
            {"name": "Divalto", "domain": "divalto.com"},
            {"name": "Eudonet", "domain": "eudonet.com"},
            {"name": "Karlia", "domain": "karlia.com"},
        ],
    },
    {
        "id": "mixed_cybersecurity_us",
        "expected_target_type": "mixed",
        "service": (
            "We sell our own threat-detection security platform AND provide "
            "cybersecurity consulting and managed security services."
        ),
        "icp": {
            "industries": ["Cybersecurity", "Managed Security Services", "SaaS Providers"],
            "countries": ["United States"],
            "keywords": ["threat detection", "endpoint security", "managed security"],
            "company_sizes": [],
        },
        "gold_companies": [  # all US cybersecurity vendors
            {"name": "CrowdStrike", "domain": "crowdstrike.com"},
            {"name": "Palo Alto Networks", "domain": "paloaltonetworks.com"},
            {"name": "SentinelOne", "domain": "sentinelone.com"},
            {"name": "Rapid7", "domain": "rapid7.com"},
            {"name": "Fortinet", "domain": "fortinet.com"},
            {"name": "Zscaler", "domain": "zscaler.com"},
        ],
    },
    {
        "id": "endclient_manufacturing_germany",
        "expected_target_type": "end_client",
        "service": (
            "We provide digital-transformation and cloud-migration consulting "
            "services. We help large manufacturing enterprises modernise their IT."
        ),
        "icp": {
            "industries": ["Manufacturing", "Industrial", "Automotive"],
            "countries": ["Germany"],
            "keywords": ["manufacturing", "industrial group", "digital transformation"],
            "company_sizes": ["Enterprise", "1000+"],
        },
        "gold_companies": [  # all Germany-based manufacturers
            {"name": "Siemens", "domain": "siemens.com"},
            {"name": "Robert Bosch", "domain": "bosch.com"},
            {"name": "BASF", "domain": "basf.com"},
            {"name": "ThyssenKrupp", "domain": "thyssenkrupp.com"},
            {"name": "Continental", "domain": "continental.com"},
            {"name": "Henkel", "domain": "henkel.com"},
        ],
    },
    {
        "id": "endclient_retail_france",
        "expected_target_type": "end_client",
        "service": (
            "We provide digital-transformation and e-commerce consulting services. "
            "We help large retailers modernise their online sales and IT."
        ),
        "icp": {
            "industries": ["Retail", "E-commerce", "Consumer Goods"],
            "countries": ["France"],
            "keywords": ["retail", "e-commerce", "omnichannel"],
            "company_sizes": ["Enterprise", "1000+"],
        },
        "gold_companies": [  # all France-based large retailers
            {"name": "Carrefour", "domain": "carrefour.com"},
            {"name": "Decathlon", "domain": "decathlon.com"},
            {"name": "Fnac Darty", "domain": "fnacdarty.com"},
            {"name": "Leroy Merlin", "domain": "leroymerlin.fr"},
            {"name": "Auchan", "domain": "auchan.com"},
            {"name": "Sephora", "domain": "sephora.com"},
        ],
    },
    {
        "id": "mixed_data_platform_uk",
        "expected_target_type": "mixed",
        "service": (
            "We build a data-analytics platform AND offer data-engineering and "
            "analytics consulting to help companies use their data."
        ),
        "icp": {
            "industries": ["Data Analytics", "Business Intelligence", "SaaS Providers"],
            "countries": ["United Kingdom"],
            "keywords": ["data analytics platform", "data engineering", "business intelligence"],
            "company_sizes": [],
        },
        "gold_companies": [  # all UK-based data/analytics companies
            {"name": "Matillion", "domain": "matillion.com"},
            {"name": "Quantexa", "domain": "quantexa.com"},
            {"name": "Peak", "domain": "peak.ai"},
            {"name": "Featurespace", "domain": "featurespace.com"},
            {"name": "Causaly", "domain": "causaly.com"},
            {"name": "Seldon", "domain": "seldon.io"},
        ],
    },
]


# ═══════════════════════════════════════════════════════════════════════════════
# NORMALISATION / MATCHING HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

_LEGAL_SUFFIXES = re.compile(
    r"\s+(SA|SAS|SARL|GmbH|AG|Ltd|LLC|Inc|BV|NV|SE|Pty|PLC|SpA|SRL|Co|Corp|Group)\.?$",
    re.IGNORECASE,
)


def norm_domain(value: str) -> str:
    """Reduce a URL/domain to a comparable registrable root (lowercase, no www)."""
    if not value:
        return ""
    v = value.strip().lower()
    if "://" not in v:
        v = "http://" + v
    host = urlparse(v).netloc or ""
    host = host.split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    # keep last two labels (root domain) — handles sub.example.com -> example.com
    parts = host.split(".")
    if len(parts) >= 2:
        host = ".".join(parts[-2:])
    return host


def norm_name(value: str) -> str:
    """Normalise a company name for fuzzy comparison."""
    if not value:
        return ""
    v = _LEGAL_SUFFIXES.sub("", value.strip())
    v = re.sub(r"[^a-z0-9]+", "", v.lower())
    return v


def gold_match(gold: dict, company: dict) -> bool:
    """True if a returned company is the same entity as a gold seed."""
    gd, gn = norm_domain(gold.get("domain", "")), norm_name(gold.get("name", ""))
    cd = norm_domain(company.get("domain", "") or company.get("website", ""))
    cn = norm_name(company.get("name", ""))
    if gd and cd and gd == cd:
        return True
    if gn and cn and (gn == cn or gn in cn or cn in gn):
        return True
    return False


# ═══════════════════════════════════════════════════════════════════════════════
# 1. RUN AGENT 1  (cached)
# ═══════════════════════════════════════════════════════════════════════════════

def run_agent1(campaign: dict, fresh: bool) -> list[dict]:
    """
    Execute Agent 1's discovery pipeline for one fixture and return the ranked
    list of company dicts. Calls `_process_campaign` directly so the DB is never
    touched. Cached to disk.
    """
    cache = OUT_DIR / f"run_{campaign['id']}.json"
    if cache.exists() and not fresh:
        print(f"  [cache] companies for '{campaign['id']}'  ({cache.name})")
        return json.loads(cache.read_text(encoding="utf-8"))["companies"]

    # Imported lazily: importing the module instantiates the agent (LLM + tools).
    from agents.agent1_collector import collector_agent

    print(f"  [run ] Agent 1 on '{campaign['id']}' (live web search — slow)...")
    raw = collector_agent._process_campaign(
        campaign_id=campaign["id"],
        service=campaign["service"],
        icp=campaign["icp"],
        notes="",
    )
    # keep only the fields the judge / metrics need, preserving rank order
    companies = [
        {
            "rank": i,
            "name": c.get("name", ""),
            "domain": c.get("domain", "") or c.get("website", ""),
            "industry": c.get("industry", "") or "",
            "country": c.get("headquarters_country", "") or c.get("country", "") or "",
            "description": (c.get("description", "") or "")[:600],
        }
        for i, c in enumerate(raw, 1)
    ]
    cache.write_text(
        json.dumps({"campaign": campaign["id"], "companies": companies}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"         {len(companies)} companies returned, cached -> {cache.name}")
    return companies


# ═══════════════════════════════════════════════════════════════════════════════
# 2. LLM-AS-A-JUDGE  (Grok — relevance labels, cached)
# ═══════════════════════════════════════════════════════════════════════════════

def _build_judge_llm():
    """
    Build the relevance judge on **Groq** (api.groq.com) — Llama-3.3-70B by
    default, which is independent from Agent 1's discovery model (Qwen) and so
    avoids self-preference bias.

    NOTE: the project's `GROK_API_KEY` is actually a *Groq* key (prefix `gsk_`,
    inference provider api.groq.com) — not xAI/Grok (`xai-`, api.x.ai). They are
    different services with confusingly similar names. Override the model/endpoint
    via env JUDGE_MODEL / JUDGE_BASE_URL.
    """
    if not (settings.GROK_API_KEY and len(settings.GROK_API_KEY) > 10):
        raise RuntimeError(
            "GROK_API_KEY (a Groq key, prefix 'gsk_') is required for the judge. "
            "Set it in your .env — the judge is intentionally an independent model, "
            "separate from Agent 1's Qwen discovery model."
        )
    model = os.getenv("JUDGE_MODEL", "llama-3.3-70b-versatile")
    return ChatOpenAI(
        model=model,
        api_key=settings.GROK_API_KEY,
        base_url=os.getenv("JUDGE_BASE_URL", "https://api.groq.com/openai/v1"),
        temperature=0,
    ), f"groq/{model}"


_JUDGE_SYSTEM = """You are a STRICT B2B sales-research evaluator. You are given a \
company's offering + its Ideal Customer Profile (ICP), and a list of entities that \
a discovery system returned as candidate companies.

For EACH entity decide if it is a RELEVANT candidate for this campaign.

RELEVANT (1) — ALL of these must hold:
  - It is a real, single OPERATING COMPANY (it sells its own product/service).
  - It fits the ICP: right industry/segment AND the correct target type for what the
    campaign sells (a vendor campaign wants vendors; an end_client campaign wants the
    enterprises that would BUY the service).
  - Its country plausibly matches the ICP countries.

NOT RELEVANT (0) — mark 0 if ANY of these apply (be strict, reject by default when unsure):
  - INTERMEDIARY / AGGREGATOR: software directory, comparison/review site, "best
    tools" listing, marketplace, app store, procurement portal, lead-gen site
    (e.g. Appvizer, Capterra, G2, GoodFirms, Clutch, UGAP, Sortlist).
  - MEDIA / CONTENT: news outlet, blog, magazine, press, event/conference site.
  - RESEARCH / ADVISORY: market-research, analyst, consulting-report, statistics firm
    (e.g. Xerfi, Businesscoot, Gartner-like).
  - ASSOCIATION / GOV / EDUCATION / generic association or federation.
  - WRONG TARGET TYPE: e.g. a bank when the campaign sells software TO software vendors,
    or a software vendor when the campaign targets end-client enterprises.
  - Not a company at all (a page title, a topic, a person), or clearly off-ICP.

Judge on FIT and ENTITY TYPE, not on how famous it is. When in doubt, label 0.

Return JSON ONLY, an array with one object per entity in the SAME ORDER:
{"labels":[{"i":1,"relevant":0|1,"reason":"<=12 words"}, ...]}"""


def judge_relevance(campaign: dict, companies: list[dict], fresh: bool) -> list[dict]:
    """Return list of {i, relevant, reason} aligned to `companies`. Cached."""
    cache = OUT_DIR / f"judge_{campaign['id']}.json"
    if cache.exists() and not fresh:
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if len(cached.get("labels", [])) == len(companies):
            print(f"  [cache] judge labels for '{campaign['id']}'  ({cache.name})")
            return cached["labels"]

    if not companies:
        cache.write_text(json.dumps({"labels": [], "judge_model": None}, indent=2), encoding="utf-8")
        return []

    llm, model_name = _build_judge_llm()
    icp = campaign["icp"]
    listing = "\n".join(
        f'{c["rank"]}. name="{c["name"]}" | domain={c["domain"]} | '
        f'industry={c["industry"]} | country={c["country"]} | desc="{c["description"][:200]}"'
        for c in companies
    )
    user = (
        f"CAMPAIGN OFFERING:\n{campaign['service']}\n\n"
        f"ICP:\n"
        f"- industries: {', '.join(icp['industries'])}\n"
        f"- countries: {', '.join(icp['countries'])}\n"
        f"- keywords: {', '.join(icp['keywords'])}\n\n"
        f"CANDIDATE COMPANIES ({len(companies)}):\n{listing}\n\n"
        f"Return the JSON labels array now."
    )

    print(f"  [judge] '{campaign['id']}' — {len(companies)} companies via {model_name}...")
    labels = _invoke_judge(llm, user, len(companies))

    cache.write_text(
        json.dumps({"campaign": campaign["id"], "judge_model": model_name, "labels": labels},
                   indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return labels


def _invoke_judge(llm, user: str, n: int) -> list[dict]:
    """Call the judge once, parse strict JSON, normalise to n aligned labels."""
    try:
        resp = llm.invoke([{"role": "system", "content": _JUDGE_SYSTEM},
                           {"role": "user", "content": user}])
        text = resp.content.strip()
        start, end = text.find("{"), text.rfind("}")
        data = json.loads(text[start:end + 1]) if start != -1 else {}
        raw = data.get("labels", [])
    except Exception as e:  # noqa: BLE001
        print(f"         judge call failed: {e} — defaulting to 0 (not relevant)")
        raw = []

    by_index = {}
    for item in raw:
        try:
            by_index[int(item["i"])] = (1 if int(item.get("relevant", 0)) == 1 else 0,
                                        str(item.get("reason", "")))
        except Exception:  # noqa: BLE001
            continue

    labels = []
    for i in range(1, n + 1):
        rel, reason = by_index.get(i, (0, "no judgment returned"))
        labels.append({"i": i, "relevant": rel, "reason": reason})
    return labels


# ═══════════════════════════════════════════════════════════════════════════════
# 3. METRICS
# ═══════════════════════════════════════════════════════════════════════════════

def precision_at_k(rel: list[int], k: int) -> float:
    if not rel:
        return 0.0
    top = rel[:k]
    return sum(top) / len(top)


def average_precision(rel: list[int]) -> float:
    """
    Average Precision over the ranked list. AP = (Σ_i rel_i · P@i) / R_ret, where
    R_ret = number of relevant items retrieved. (Manning et al., 2008, §8.4.)
    """
    hits, ap = 0, 0.0
    for i, r in enumerate(rel, 1):
        if r:
            hits += 1
            ap += hits / i
    return ap / hits if hits else 0.0


def compute_campaign_metrics(campaign: dict, companies: list[dict],
                             labels: list[dict], ks: list[int]) -> dict:
    rel = [lab["relevant"] for lab in labels]
    n = len(rel)
    relevant_retrieved = sum(rel)

    # Precision (overall = P@all) used for F1
    precision = relevant_retrieved / n if n else 0.0

    # Recall — seed-based / known-item
    gold = campaign.get("gold_companies", [])
    found = [g for g in gold if any(gold_match(g, c) for c in companies)]
    recall = len(found) / len(gold) if gold else None

    f1 = None
    if recall is not None:
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    return {
        "campaign": campaign["id"],
        "returned": n,
        "relevant_retrieved": relevant_retrieved,
        "precision": round(precision, 4),
        "precision_at_k": {str(k): round(precision_at_k(rel, k), 4) for k in ks},
        "recall": round(recall, 4) if recall is not None else None,
        "gold_total": len(gold),
        "gold_found": len(found),
        "gold_found_names": [g["name"] for g in found],
        "gold_missed_names": [g["name"] for g in gold if g not in found],
        "f1": round(f1, 4) if f1 is not None else None,
        "average_precision": round(average_precision(rel), 4),
    }


def aggregate(per_campaign: list[dict], ks: list[int]) -> dict:
    def mean(vals):
        vals = [v for v in vals if v is not None]
        return round(sum(vals) / len(vals), 4) if vals else None

    return {
        "n_campaigns": len(per_campaign),
        "macro_precision": mean([c["precision"] for c in per_campaign]),
        "macro_precision_at_k": {
            str(k): mean([c["precision_at_k"][str(k)] for c in per_campaign]) for k in ks
        },
        "macro_recall": mean([c["recall"] for c in per_campaign]),
        "macro_f1": mean([c["f1"] for c in per_campaign]),
        "MAP": mean([c["average_precision"] for c in per_campaign]),  # mean of AP
    }


# ═══════════════════════════════════════════════════════════════════════════════
# 4. REPORT
# ═══════════════════════════════════════════════════════════════════════════════

def write_report(per_campaign: list[dict], agg: dict, ks: list[int], judge_model: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    k_headers = " | ".join(f"P@{k}" for k in ks)

    lines = [
        "# Agent 1 (Collector) — Evaluation Report",
        "",
        f"_Generated: {ts}_  •  _Judge model: `{judge_model}`_",
        "",
        "**Task:** Information Retrieval (company discovery).  "
        "**Metrics:** Precision@k, Recall, F1, MAP (Manning et al., 2008).",
        "",
        "- Relevance labels: LLM-as-a-judge (Grok, independent of Agent 1's Qwen model).",
        "- Recall: seed-based / known-item (curated `gold_companies`), a lower bound.",
        "",
        "## Aggregate (macro-averaged over campaigns)",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Precision (overall) | {_fmt(agg['macro_precision'])} |",
    ]
    for k in ks:
        lines.append(f"| Precision@{k} | {_fmt(agg['macro_precision_at_k'][str(k)])} |")
    lines += [
        f"| Recall (seed-based) | {_fmt(agg['macro_recall'])} |",
        f"| F1-score | {_fmt(agg['macro_f1'])} |",
        f"| **MAP** | **{_fmt(agg['MAP'])}** |",
        "",
        "## Per-campaign",
        "",
        f"| Campaign | Returned | Relevant | Precision | {k_headers} | Recall | F1 | AP |",
        "|" + "---|" * (7 + len(ks)),
    ]
    for c in per_campaign:
        pk = " | ".join(_fmt(c["precision_at_k"][str(k)]) for k in ks)
        lines.append(
            f"| {c['campaign']} | {c['returned']} | {c['relevant_retrieved']} | "
            f"{_fmt(c['precision'])} | {pk} | "
            f"{_fmt(c['recall'])} ({c['gold_found']}/{c['gold_total']}) | "
            f"{_fmt(c['f1'])} | {_fmt(c['average_precision'])} |"
        )

    lines += ["", "## Recall detail (gold companies)", ""]
    for c in per_campaign:
        lines.append(f"**{c['campaign']}** — found: {', '.join(c['gold_found_names']) or '—'}  "
                     f"| missed: {', '.join(c['gold_missed_names']) or '—'}")

    (OUT_DIR / "report_agent1.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT_DIR / "metrics_agent1.json").write_text(
        json.dumps({"aggregate": agg, "per_campaign": per_campaign,
                    "judge_model": judge_model, "generated": ts}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _fmt(v) -> str:
    return "N/A" if v is None else f"{v:.3f}"


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate Agent 1 (Collector) with IR metrics.")
    ap.add_argument("--fresh-runs", action="store_true", help="re-run Agent 1 (ignores run cache; paid)")
    ap.add_argument("--fresh-judge", action="store_true", help="re-run the Grok judge (ignores judge cache)")
    ap.add_argument("--k", nargs="+", type=int, default=[5, 10], help="Precision@k cut-offs")
    ap.add_argument("--campaigns", nargs="+", default=None, help="subset of fixture ids to evaluate")
    args = ap.parse_args()

    fixtures = TEST_CAMPAIGNS
    if args.campaigns:
        wanted = set(args.campaigns)
        fixtures = [c for c in TEST_CAMPAIGNS if c["id"] in wanted]
        if not fixtures:
            print(f"No fixtures match {args.campaigns}. Available: {[c['id'] for c in TEST_CAMPAIGNS]}")
            sys.exit(1)

    print("=" * 80)
    print(f"AGENT 1 EVALUATION — {len(fixtures)} campaign(s), Precision@{args.k}")
    print("=" * 80)

    per_campaign, judge_model = [], "unknown"
    for campaign in fixtures:
        print(f"\n> {campaign['id']}")
        companies = run_agent1(campaign, fresh=args.fresh_runs)
        labels = judge_relevance(campaign, companies, fresh=args.fresh_judge)

        jm_file = OUT_DIR / f"judge_{campaign['id']}.json"
        if jm_file.exists():
            judge_model = json.loads(jm_file.read_text(encoding="utf-8")).get("judge_model") or judge_model

        m = compute_campaign_metrics(campaign, companies, labels, args.k)
        per_campaign.append(m)
        print(f"  -> returned={m['returned']} relevant={m['relevant_retrieved']} "
              f"P={_fmt(m['precision'])} R={_fmt(m['recall'])} "
              f"F1={_fmt(m['f1'])} AP={_fmt(m['average_precision'])}")

    agg = aggregate(per_campaign, args.k)
    write_report(per_campaign, agg, args.k, judge_model)

    print("\n" + "=" * 80)
    print("AGGREGATE")
    print(f"  Precision   : {_fmt(agg['macro_precision'])}")
    for k in args.k:
        print(f"  Precision@{k} : {_fmt(agg['macro_precision_at_k'][str(k)])}")
    print(f"  Recall      : {_fmt(agg['macro_recall'])}")
    print(f"  F1          : {_fmt(agg['macro_f1'])}")
    print(f"  MAP         : {_fmt(agg['MAP'])}")
    print("=" * 80)
    print(f"\nReport : {OUT_DIR / 'report_agent1.md'}")
    print(f"Metrics: {OUT_DIR / 'metrics_agent1.json'}")


if __name__ == "__main__":
    main()
