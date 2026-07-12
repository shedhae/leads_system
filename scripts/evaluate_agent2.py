"""
═══════════════════════════════════════════════════════════════════════════════
AGENT 2 (SCRAPER / CLASSIFIER) — EVALUATION
═══════════════════════════════════════════════════════════════════════════════

TASK TYPE
    Agent 2 is a **multi-class classifier**: for each company it scrapes the site
    and assigns one of four product-relative classes
        lead · competitor · partner · noise
    and, for leads, an ordinal `icp_score` in 1..10. We evaluate it with the
    canonical classification metric set + an ordinal-score metric.

SCOPE — the INTEGRATOR business model
    Agent 2's decision tree is designed for ONE model: "we are a system integrator
    that sells deployment / integration SERVICES to software vendors." Under that
    model: software vendors = LEADS, other integrators/consultancies = COMPETITORS,
    complementary resellers/cloud firms = PARTNERS, media/directories/banks = NOISE.
    The evaluation is therefore run inside that scope (one fixed integrator service +
    ICP) so the agent is judged on what it was built to do.

WHY A CURATED TEST SET (not Agent 1's output)
    A 4-class classifier must be tested on a CLASS-BALANCED set. Agent 1's discovery
    output is almost entirely software vendors (~one class), on which Accuracy looks
    high but Macro-F1 / kappa are degenerate. So we use a curated set of real, in-
    scope companies deliberately spanning all four classes (the standard way to test
    a classifier). Labels are authored here (`curated_class`) — these are the GOLD.

METRICS  (all standard, none invented)
    1. Accuracy                  — overall fraction of correct classes.
    2. Macro Precision/Recall/F1 — per-class P/R/F1 averaged unweighted.
    3. Cohen's kappa             — Agent 2 vs gold, corrected for chance (Cohen, 1960).
    4. icp_score: MAE + Spearman ρ — for leads, Agent 2's 1..10 score vs the judge's.
    Plus a confusion matrix (expected in any classification write-up).

LABEL RELIABILITY (no purely-manual ground truth)
    The gold (`curated_class`) is cross-checked by an INDEPENDENT LLM annotator
    (Groq, different from Agent 2's Qwen) given the same rubric. We report the
    kappa between the curated labels and the judge as a label-reliability figure —
    the standard way to show the gold set is trustworthy (cf. inter-annotator
    agreement). The judge also supplies the reference `icp_score` for leads.

COST
    No Tavily search (no Agent 1 re-run). Agent 2 scrapes via httpx (Tavily only as
    a JS/Cloudflare fallback). Predictions + judge labels cached under
    eval_outputs_agent2/; re-runs recompute only arithmetic unless --fresh-* passed.

USAGE
    python scripts/evaluate_agent2.py                 # full curated set
    python scripts/evaluate_agent2.py --fresh-pred    # re-run Agent 2 (uses Qwen)
    python scripts/evaluate_agent2.py --fresh-judge   # re-run the Groq judge (free)
    python scripts/evaluate_agent2.py --limit 12      # quick smoke on first N companies
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

# ── make project root + scripts dir importable ─────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
for p in (str(ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np                                   # noqa: E402
from sklearn.metrics import (                        # noqa: E402
    accuracy_score, precision_recall_fscore_support,
    cohen_kappa_score, confusion_matrix,
)
from scipy.stats import spearmanr                    # noqa: E402

import evaluate_agent1 as ev1                        # noqa: E402  (judge builder + helpers)

OUT_DIR = ROOT / "scripts" / "eval_outputs_agent2"
OUT_DIR.mkdir(parents=True, exist_ok=True)

CLASSES = ["lead", "competitor", "partner", "noise"]   # canonical 4 classes
SCENARIO_ID = "integrator_mixed"


# ═══════════════════════════════════════════════════════════════════════════════
# IN-SCOPE SCENARIO  (integrator) + CURATED, CLASS-BALANCED TEST SET
# ═══════════════════════════════════════════════════════════════════════════════
INTEGRATOR_SERVICE = (
    "We are a system integrator. We provide deployment, integration and "
    "customisation SERVICES that help software vendors (fintech, CRM, data and "
    "security platforms) roll out and integrate their products at their enterprise "
    "clients. We sell services, not our own software product."
)

INTEGRATOR_ICP = {
    "industries": ["Software Vendors", "SaaS Providers", "Fintech Platforms",
                   "CRM Software", "Data Platforms", "Cybersecurity Software"],
    "countries": ["France", "United Kingdom", "Germany", "United States"],
    "keywords": ["software platform", "SaaS platform", "deployment", "integration"],
    "company_sizes": [],
}

# Real companies chosen to span all four classes under the integrator model.
# `curated_class` is the GOLD label; `group` is only for reporting diversity.
CURATED_COMPANIES: list[dict] = [
    # ── LEADS: software/platform vendors that sell a product needing deployment ──
    {"name": "Temenos", "website": "temenos.com", "country": "Switzerland", "curated_class": "lead", "group": "banking"},
    {"name": "Mambu", "website": "mambu.com", "country": "Germany", "curated_class": "lead", "group": "banking"},
    {"name": "Backbase", "website": "backbase.com", "country": "Netherlands", "curated_class": "lead", "group": "banking"},
    {"name": "Pipedrive", "website": "pipedrive.com", "country": "Estonia", "curated_class": "lead", "group": "crm"},
    {"name": "Creatio", "website": "creatio.com", "country": "United States", "curated_class": "lead", "group": "crm"},
    {"name": "Snowflake", "website": "snowflake.com", "country": "United States", "curated_class": "lead", "group": "data"},
    {"name": "Databricks", "website": "databricks.com", "country": "United States", "curated_class": "lead", "group": "data"},
    {"name": "CrowdStrike", "website": "crowdstrike.com", "country": "United States", "curated_class": "lead", "group": "security"},
    {"name": "SentinelOne", "website": "sentinelone.com", "country": "United States", "curated_class": "lead", "group": "security"},
    {"name": "UiPath", "website": "uipath.com", "country": "United States", "curated_class": "lead", "group": "automation"},

    # ── COMPETITORS: system integrators / IT-services / consultancies ────────────
    {"name": "Capgemini", "website": "capgemini.com", "country": "France", "curated_class": "competitor", "group": "si"},
    {"name": "Accenture", "website": "accenture.com", "country": "Ireland", "curated_class": "competitor", "group": "si"},
    {"name": "Sopra Steria", "website": "soprasteria.com", "country": "France", "curated_class": "competitor", "group": "si"},
    {"name": "Avanade", "website": "avanade.com", "country": "United States", "curated_class": "competitor", "group": "si"},
    {"name": "Atos", "website": "atos.net", "country": "France", "curated_class": "competitor", "group": "si"},
    {"name": "Alten", "website": "alten.com", "country": "France", "curated_class": "competitor", "group": "si"},
    {"name": "Devoteam", "website": "devoteam.com", "country": "France", "curated_class": "competitor", "group": "si"},
    {"name": "Infosys", "website": "infosys.com", "country": "India", "curated_class": "competitor", "group": "si"},
    {"name": "Wipro", "website": "wipro.com", "country": "India", "curated_class": "competitor", "group": "si"},
    {"name": "Talan", "website": "talan.com", "country": "France", "curated_class": "competitor", "group": "si"},

    # ── PARTNERS: complementary resellers / licensing / cloud (refer, collaborate) ─
    {"name": "SoftwareOne", "website": "softwareone.com", "country": "Switzerland", "curated_class": "partner", "group": "reseller"},
    {"name": "Insight Enterprises", "website": "insight.com", "country": "United States", "curated_class": "partner", "group": "reseller"},
    {"name": "Computacenter", "website": "computacenter.com", "country": "United Kingdom", "curated_class": "partner", "group": "reseller"},
    {"name": "Crayon", "website": "crayon.com", "country": "Norway", "curated_class": "partner", "group": "reseller"},
    {"name": "Rackspace", "website": "rackspace.com", "country": "United States", "curated_class": "partner", "group": "cloud"},

    # ── NOISE: media, directories, associations, end-user enterprises, unrelated ──
    {"name": "TechCrunch", "website": "techcrunch.com", "country": "United States", "curated_class": "noise", "group": "media"},
    {"name": "Appvizer", "website": "appvizer.fr", "country": "France", "curated_class": "noise", "group": "directory"},
    {"name": "Clutch", "website": "clutch.co", "country": "United States", "curated_class": "noise", "group": "directory"},
    {"name": "G2", "website": "g2.com", "country": "United States", "curated_class": "noise", "group": "directory"},
    {"name": "Numeum", "website": "numeum.fr", "country": "France", "curated_class": "noise", "group": "association"},
    {"name": "BNP Paribas", "website": "bnpparibas.com", "country": "France", "curated_class": "noise", "group": "bank"},
    {"name": "Carrefour", "website": "carrefour.com", "country": "France", "curated_class": "noise", "group": "enterprise"},
    {"name": "Siemens", "website": "siemens.com", "country": "Germany", "curated_class": "noise", "group": "enterprise"},
    {"name": "Gartner", "website": "gartner.com", "country": "United States", "curated_class": "noise", "group": "research"},
    {"name": "Wikipedia", "website": "wikipedia.org", "country": "United States", "curated_class": "noise", "group": "unrelated"},
]


# ═══════════════════════════════════════════════════════════════════════════════
# 1. RUN AGENT 2  (predictions — uses Qwen; cached)
# ═══════════════════════════════════════════════════════════════════════════════

def run_agent2(companies: list[dict], fresh: bool) -> list[dict]:
    """Run Agent 2's scrape+classify and return predictions aligned to `companies`."""
    cache = OUT_DIR / f"pred_{SCENARIO_ID}.json"
    if cache.exists() and not fresh:
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if len(cached["predictions"]) == len(companies):
            print(f"  [cache] predictions  ({cache.name})")
            return cached["predictions"]

    from agents.agent2_scarper import scraper_agent   # lazy: instantiates the agent

    inp = [{"name": c["name"], "website": c["website"], "domain": c["website"],
            "country": c.get("country", "")} for c in companies]
    print(f"  [run ] Agent 2 scrape+classify on {len(inp)} companies...")
    classified = scraper_agent.run(companies=inp, service=INTEGRATOR_SERVICE, icp=INTEGRATOR_ICP)
    by_domain = {ev1.norm_domain(p.get("domain", "")): p for p in classified}

    predictions = []
    for c in companies:
        p = by_domain.get(ev1.norm_domain(c["website"]))
        predictions.append({
            "name": c["name"], "domain": c["website"], "curated_class": c["curated_class"],
            "pred_class": (p.get("classification", "unknown") if p else "unknown"),
            "pred_icp": (int(p.get("icp_score", 0) or 0) if p else 0),
            "confidence": (int(p.get("confidence", 0) or 0) if p else 0),
            "company_type": (p.get("company_type", "") if p else ""),
        })
    cache.write_text(json.dumps({"scenario": SCENARIO_ID, "predictions": predictions},
                                indent=2, ensure_ascii=False), encoding="utf-8")
    return predictions


# ═══════════════════════════════════════════════════════════════════════════════
# 2. LLM-AS-A-JUDGE  (independent second annotator — Groq; cached)
# ═══════════════════════════════════════════════════════════════════════════════

_JUDGE_SYSTEM = """You are an independent B2B sales-intelligence analyst. You assign \
each company exactly ONE class relative to WHAT WE SELL, using the decision tree \
below. Apply the questions IN ORDER and stop at the first YES.

WHAT WE SELL: {service}
WE ARE: a system integrator / deployment-services firm.
ICP (used only to SCORE leads, never to gate the class):
  industries: {industries} | countries: {countries} | keywords: {keywords}

DECISION TREE (product-relative, NOT industry-relative):
  Q1 COMPETITOR — they also sell system-integration / deployment / implementation /
     IT consulting SERVICES (they do what WE do). -> "competitor"
  Q2 LEAD — they BUILD or SELL their own software product/platform and would
     plausibly need deployment/integration help (a buyer of our services).
     -> "lead", with icp_score 1..10 for ICP fit
     (10 = right industry+country+keywords; 7 = right industry wrong country;
      4 = software vendor different industry; 1 = far from ICP).
  Q3 PARTNER — complementary: a reseller, software-licensing, distributor or cloud
     firm we could collaborate with or that could refer business — not a direct
     competitor and not a buyer. -> "partner"
  Q4 NOISE — everything else: media, news, directory, comparison/review site,
     marketplace, association, government, market-research/analyst firm, or an
     END-USER enterprise/bank that buys finished software rather than our services,
     or not a real single company. -> "noise"

Judge from the company's identity (name, domain) and your own knowledge. Be strict
and consistent. icp_score is 0 for competitor/partner/noise.

Return JSON ONLY, one object per company in the SAME ORDER:
{{"labels":[{{"i":1,"classification":"lead|competitor|partner|noise","icp_score":0,"reason":"<=12 words"}}, ...]}}"""


def judge_gold(companies: list[dict], fresh: bool) -> list[dict]:
    """Independent reference classification from Groq, aligned to `companies`. Cached."""
    cache = OUT_DIR / f"gold_{SCENARIO_ID}.json"
    if cache.exists() and not fresh:
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if len(cached["gold"]) == len(companies):
            print(f"  [cache] judge labels  ({cache.name})")
            return cached["gold"]

    llm, model_name = ev1._build_judge_llm()
    system = _JUDGE_SYSTEM.format(
        service=INTEGRATOR_SERVICE,
        industries=", ".join(INTEGRATOR_ICP["industries"]),
        countries=", ".join(INTEGRATOR_ICP["countries"]),
        keywords=", ".join(INTEGRATOR_ICP["keywords"]),
    )
    listing = "\n".join(
        f'{i}. name="{c["name"]}" | domain={c["website"]} | country={c.get("country","")}'
        for i, c in enumerate(companies, 1)
    )
    print(f"  [judge] {len(companies)} companies via {model_name}...")
    gold = _invoke_gold(llm, system, listing, len(companies))
    cache.write_text(json.dumps({"scenario": SCENARIO_ID, "judge_model": model_name, "gold": gold},
                                indent=2, ensure_ascii=False), encoding="utf-8")
    return gold


def _invoke_gold(llm, system: str, listing: str, n: int) -> list[dict]:
    user = f"COMPANIES ({n}):\n{listing}\n\nReturn the JSON labels array now."
    try:
        resp = llm.invoke([{"role": "system", "content": system},
                           {"role": "user", "content": user}])
        text = resp.content.strip()
        s, e = text.find("{"), text.rfind("}")
        raw = json.loads(text[s:e + 1]).get("labels", []) if s != -1 else []
    except Exception as ex:  # noqa: BLE001
        print(f"         gold judge failed: {ex} — defaulting to 'noise'")
        raw = []

    by_i = {}
    for it in raw:
        try:
            cls = str(it.get("classification", "noise")).lower().strip()
            if cls not in CLASSES:
                cls = "noise"
            by_i[int(it["i"])] = (cls, int(it.get("icp_score", 0) or 0), str(it.get("reason", "")))
        except Exception:  # noqa: BLE001
            continue

    gold = []
    for i in range(1, n + 1):
        cls, icp_s, reason = by_i.get(i, ("noise", 0, "no judgment returned"))
        gold.append({"i": i, "judge_class": cls, "judge_icp": icp_s, "reason": reason})
    return gold


# ═══════════════════════════════════════════════════════════════════════════════
# 3. METRICS
# ═══════════════════════════════════════════════════════════════════════════════

def classify_metrics(y_true: list[str], y_pred: list[str]) -> dict:
    """Standard multi-class metrics of y_pred against y_true (gold)."""
    labels = CLASSES + sorted({l for l in (y_true + y_pred) if l not in CLASSES})
    p, r, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=CLASSES, zero_division=0)
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=CLASSES, average="macro", zero_division=0)
    return {
        "n": len(y_true),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_precision": round(float(macro_p), 4),
        "macro_recall": round(float(macro_r), 4),
        "macro_f1": round(float(macro_f1), 4),
        "cohen_kappa": round(float(cohen_kappa_score(y_true, y_pred, labels=labels)), 4),
        "per_class": {CLASSES[i]: {"precision": round(float(p[i]), 4),
                                   "recall": round(float(r[i]), 4),
                                   "f1": round(float(f1[i]), 4),
                                   "support": int(support[i])} for i in range(len(CLASSES))},
        "labels": labels,
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
    }


def icp_metrics(pairs: list[tuple[int, int]]) -> dict:
    """MAE + Spearman of Agent 2's icp_score vs the judge's, on dual-lead items."""
    block = {"n_pairs": len(pairs), "mae": None, "spearman": None}
    if pairs:
        ref = np.array([a for a, _ in pairs], dtype=float)
        pred = np.array([b for _, b in pairs], dtype=float)
        block["mae"] = round(float(np.mean(np.abs(ref - pred))), 4)
        if len(pairs) >= 3 and ref.std() > 0 and pred.std() > 0:
            rho, _ = spearmanr(ref, pred)
            block["spearman"] = None if np.isnan(rho) else round(float(rho), 4)
    return block


# ═══════════════════════════════════════════════════════════════════════════════
# 4. REPORT
# ═══════════════════════════════════════════════════════════════════════════════

def write_report(main_m: dict, reliability_kappa: float, icp: dict,
                 rows: list[dict], judge_model: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    labels = main_m["labels"]

    lines = [
        "# Agent 2 (Scraper / Classifier) — Evaluation Report",
        "",
        f"_Generated: {ts}_  •  _Judge: `{judge_model}`_  •  _n = {main_m['n']} companies_",
        "",
        "**Scope:** integrator business model.  **Gold:** curated class-balanced set.  ",
        "**Task:** 4-class classification (lead/competitor/partner/noise) + `icp_score`.",
        "",
        f"**Label reliability** — Cohen's κ(curated gold, independent judge) = "
        f"**{reliability_kappa:.3f}** "
        f"({'substantial' if reliability_kappa >= 0.6 else 'moderate' if reliability_kappa >= 0.4 else 'fair/low'} "
        "agreement — validates the gold labels).",
        "",
        "## Headline metrics  (Agent 2 vs curated gold)",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Accuracy | {main_m['accuracy']:.3f} |",
        f"| Macro Precision | {main_m['macro_precision']:.3f} |",
        f"| Macro Recall | {main_m['macro_recall']:.3f} |",
        f"| **Macro F1** | **{main_m['macro_f1']:.3f}** |",
        f"| **Cohen's κ** | **{main_m['cohen_kappa']:.3f}** |",
        "",
        "## Per-class  (Agent 2 vs curated gold)",
        "",
        "| Class | Precision | Recall | F1 | Support |",
        "|-------|-----------|--------|----|---------|",
    ]
    for cls in CLASSES:
        m = main_m["per_class"][cls]
        lines.append(f"| {cls} | {m['precision']:.3f} | {m['recall']:.3f} | "
                     f"{m['f1']:.3f} | {m['support']} |")

    lines += ["", "## Confusion matrix  (rows = curated gold, cols = Agent 2 prediction)", "",
              "| gold \\\\ pred | " + " | ".join(labels) + " |",
              "|" + "---|" * (len(labels) + 1)]
    for i, lab in enumerate(labels):
        lines.append(f"| **{lab}** | " + " | ".join(str(v) for v in main_m["confusion_matrix"][i]) + " |")

    lines += ["", "## `icp_score` agreement (Agent 2 vs judge, dual-lead companies)", "",
              f"- pairs: {icp['n_pairs']}",
              f"- MAE: {icp['mae'] if icp['mae'] is not None else 'N/A'} (1..10 scale)",
              f"- Spearman ρ: {icp['spearman'] if icp['spearman'] is not None else 'N/A'}"]

    lines += ["", "## Per-company detail", "",
              "| Company | curated gold | Agent 2 | judge | icp(A2/judge) | ok |",
              "|---------|--------------|---------|-------|---------------|----|"]
    for r in rows:
        ok = "✓" if r["pred_class"] == r["curated_class"] else "✗"
        lines.append(f"| {r['name']} | {r['curated_class']} | {r['pred_class']} | "
                     f"{r['judge_class']} | {r['pred_icp']}/{r['judge_icp']} | {ok} |")

    (OUT_DIR / "report_agent2.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT_DIR / "metrics_agent2.json").write_text(
        json.dumps({"scope": "integrator", "gold": "curated", "judge_model": judge_model,
                    "label_reliability_kappa": round(float(reliability_kappa), 4),
                    "classification": main_m, "icp_score": icp,
                    "per_company": rows, "generated": ts}, indent=2, ensure_ascii=False),
        encoding="utf-8")


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate Agent 2 (Classifier) — integrator scope.")
    ap.add_argument("--fresh-pred", action="store_true", help="re-run Agent 2 (uses Qwen)")
    ap.add_argument("--fresh-judge", action="store_true", help="re-run the Groq judge (free)")
    ap.add_argument("--limit", type=int, default=0, help="smoke: only first N companies (0 = all)")
    args = ap.parse_args()

    companies = CURATED_COMPANIES[:args.limit] if args.limit else CURATED_COMPANIES

    print("=" * 80)
    print(f"AGENT 2 EVALUATION — integrator scope — {len(companies)} curated companies")
    from collections import Counter
    print("class balance (curated gold):", dict(Counter(c["curated_class"] for c in companies)))
    print("=" * 80)

    preds = run_agent2(companies, fresh=args.fresh_pred)
    gold = judge_gold(companies, fresh=args.fresh_judge)

    gm = OUT_DIR / f"gold_{SCENARIO_ID}.json"
    judge_model = json.loads(gm.read_text(encoding="utf-8")).get("judge_model", "unknown")

    # align rows
    rows = []
    for c, p, g in zip(companies, preds, gold):
        rows.append({"name": c["name"], "curated_class": c["curated_class"],
                     "pred_class": p["pred_class"], "pred_icp": p["pred_icp"],
                     "judge_class": g["judge_class"], "judge_icp": g["judge_icp"]})

    y_curated = [r["curated_class"] for r in rows]
    y_pred = [r["pred_class"] for r in rows]
    y_judge = [r["judge_class"] for r in rows]

    main_m = classify_metrics(y_curated, y_pred)                 # Agent 2 vs gold
    reliability = cohen_kappa_score(y_curated, y_judge,
                                    labels=sorted(set(y_curated + y_judge)))  # gold vs judge
    icp_pairs = [(r["judge_icp"], r["pred_icp"]) for r in rows
                 if r["curated_class"] == "lead" and r["pred_class"] == "lead"]
    icp = icp_metrics(icp_pairs)

    write_report(main_m, reliability, icp, rows, judge_model)

    print("\n" + "=" * 80)
    print("AGGREGATE  (Agent 2 vs curated gold)")
    print(f"  n             : {main_m['n']}")
    print(f"  Accuracy      : {main_m['accuracy']:.3f}")
    print(f"  Macro P/R/F1  : {main_m['macro_precision']:.3f} / "
          f"{main_m['macro_recall']:.3f} / {main_m['macro_f1']:.3f}")
    print(f"  Cohen's kappa : {main_m['cohen_kappa']:.3f}")
    print(f"  icp_score     : MAE={icp['mae']} Spearman={icp['spearman']} (n={icp['n_pairs']})")
    print(f"  label reliab. : kappa(curated,judge) = {reliability:.3f}")
    print("=" * 80)
    print(f"\nReport : {OUT_DIR / 'report_agent2.md'}")
    print(f"Metrics: {OUT_DIR / 'metrics_agent2.json'}")


if __name__ == "__main__":
    main()
