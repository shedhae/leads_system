"""
═══════════════════════════════════════════════════════════════════════════════
AGENT 3 (CONTACT ENRICHER) — EVALUATION
═══════════════════════════════════════════════════════════════════════════════

TASK TYPE
    Agent 3 does three things per lead/partner company:
      (a) discover decision-maker CONTACTS,
      (b) resolve + validate their EMAILS,
      (c) extract personalization SIGNALS from recent news/posts.
    Each maps to a standard metric family (Information Extraction / retrieval).

METRICS  (all standard, none invented)
    1. Contact discovery — Precision + yield/coverage.
       Precision = fraction of discovered contacts that are genuine decision-makers
       (judged). RECALL is intentionally NOT reported: the true set of all
       decision-makers at a company is unknowable without manual enumeration, so we
       state recall as a limitation (standard practice when the gold set is open).
    2. Email validity (deliverability) rate — fraction of produced emails that are
       syntactically valid AND have a resolvable MX/A record (RFC 5321 delivery
       path). Reported next to Agent 3's own email_status distribution.
    3. Signal extraction faithfulness — fraction of extracted factual signals that
       are GROUNDED in the source news/posts (groundedness / faithfulness, the
       standard hallucination metric for extraction + summarization).

GROUND TRUTH WITHOUT MANUAL LABELLING
    - Contact decision-maker labels and signal-groundedness labels are produced by
      an independent **LLM-as-a-judge** (Groq, separate from Agent 3's Qwen model).
    - Email validity is computed mechanically (email_validator + dnspython MX), no
      LLM involved.

SCOPE / FALLBACKS
    Hunter and Apify (LinkedIn) are at their quota limits, so this measures Agent 3's
    realistic FALLBACK paths: contacts via Tavily discovery, emails via pattern-
    generation + Abstract/SMTP validation, signals via Tavily news. That is the
    behaviour an end user hits once the paid APIs are exhausted.

COST
    Uses Tavily (news + contact discovery) + Qwen (signal extraction) + Abstract
    (email validation) per company — so this agent CANNOT be made free. Keep the
    sample small (default = the SAMPLE list). Enrichment results are cached under
    eval_outputs_agent3/; judge calls (free) and metrics recompute without re-paying
    unless --fresh-enrich is passed.

USAGE
    python scripts/evaluate_agent3.py                 # full SAMPLE
    python scripts/evaluate_agent3.py --limit 3       # smoke on first 3 companies
    python scripts/evaluate_agent3.py --fresh-enrich  # re-run Agent 3 (paid)
    python scripts/evaluate_agent3.py --fresh-judge   # re-run the Groq judge (free)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
for p in (str(ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import dns.resolver                                   # noqa: E402
from email_validator import validate_email, EmailNotValidError  # noqa: E402

import evaluate_agent1 as ev1                         # noqa: E402  (judge builder)

OUT_DIR = ROOT / "scripts" / "eval_outputs_agent3"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Factual personalization fields whose claims must be grounded in the source.
# (best_hook / email_angles are creative outreach copy, not factual extraction —
#  excluded from the faithfulness check.)
_FACTUAL_FIELDS = ["recent_signals", "strategic_focus", "use_cases",
                   "partners_mentioned", "hiring_signals", "pain_points"]


# ═══════════════════════════════════════════════════════════════════════════════
# SAMPLE  (lead / partner companies — well-known so the fallbacks have signal)
# ═══════════════════════════════════════════════════════════════════════════════
SAMPLE: list[dict] = [
    {"name": "Temenos", "domain": "temenos.com", "country": "Switzerland", "classification": "lead"},
    {"name": "Mambu", "domain": "mambu.com", "country": "Germany", "classification": "lead"},
    {"name": "Backbase", "domain": "backbase.com", "country": "Netherlands", "classification": "lead"},
    {"name": "CrowdStrike", "domain": "crowdstrike.com", "country": "United States", "classification": "lead"},
    {"name": "Snowflake", "domain": "snowflake.com", "country": "United States", "classification": "lead"},
    {"name": "SoftwareOne", "domain": "softwareone.com", "country": "Switzerland", "classification": "partner"},
]


# ═══════════════════════════════════════════════════════════════════════════════
# 1. RUN AGENT 3 ENRICHMENT  (captures source posts + signals + contacts; cached)
# ═══════════════════════════════════════════════════════════════════════════════

def _norm_contact(c: dict) -> dict:
    name = c.get("name") or " ".join(x for x in [c.get("first_name", ""), c.get("last_name", "")] if x)
    return {
        "name": name.strip(),
        "title": c.get("title", ""),
        "email": c.get("email", "") or "",
        "email_status": c.get("email_status", "none"),
        "email_confidence": c.get("email_confidence"),
        "linkedin_url": c.get("linkedin_url", ""),
        "source": c.get("source", "unknown"),
    }


def run_enrichment(companies: list[dict], fresh: bool) -> list[dict]:
    """Run Agent 3's step functions per company, capturing intermediate source text."""
    cache = OUT_DIR / "enrich_results.json"
    if cache.exists() and not fresh:
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if {r["domain"] for r in cached["records"]} >= {c["domain"] for c in companies}:
            print(f"  [cache] enrichment results  ({cache.name})")
            return [r for r in cached["records"] if r["domain"] in {c["domain"] for c in companies}]

    # lazy import — pulls in live services
    from agents.agent3_contact_enricher import (
        _find_linkedin_url, _gather_company_news,
        _extract_personalization, _discover_and_enrich_contacts,
    )

    records = []
    for i, c in enumerate(companies, 1):
        print(f"\n  [{i}/{len(companies)}] enriching {c['name']} (paid: Tavily+Qwen)...")
        try:
            linkedin = _find_linkedin_url(c)
            posts, source = _gather_company_news(c, linkedin)
            personalization = _extract_personalization(c, posts, source)
            contacts_raw = _discover_and_enrich_contacts(c, max_contacts=3)
            contacts = [_norm_contact(x) for x in contacts_raw]
        except Exception as ex:  # noqa: BLE001
            print(f"     enrichment error: {str(ex)[:120]}")
            linkedin, posts, source, personalization, contacts = "", [], "none", {}, []

        records.append({
            "name": c["name"], "domain": c["domain"], "country": c.get("country", ""),
            "classification": c.get("classification", "lead"),
            "linkedin_url": linkedin, "source": source,
            "posts": [str(p)[:500] for p in posts[:8]],
            "personalization": personalization,
            "contacts": contacts,
        })

    cache.write_text(json.dumps({"records": records}, indent=2, ensure_ascii=False), encoding="utf-8")
    return records


# ═══════════════════════════════════════════════════════════════════════════════
# 2. EMAIL VALIDITY  (mechanical: syntax + MX/A — no LLM)
# ═══════════════════════════════════════════════════════════════════════════════

_mx_cache: dict[str, bool] = {}

def _domain_deliverable(domain: str) -> bool:
    if domain in _mx_cache:
        return _mx_cache[domain]
    ok = False
    for rtype in ("MX", "A"):
        try:
            if dns.resolver.resolve(domain, rtype):
                ok = True
                break
        except Exception:  # noqa: BLE001
            continue
    _mx_cache[domain] = ok
    return ok


def email_is_valid(email: str) -> bool:
    """Syntactically valid AND the domain has a delivery path (MX or A record)."""
    if not email or "@" not in email:
        return False
    try:
        validate_email(email, check_deliverability=False)
    except EmailNotValidError:
        return False
    return _domain_deliverable(email.rsplit("@", 1)[1].lower())


# ═══════════════════════════════════════════════════════════════════════════════
# 3. LLM-AS-A-JUDGE  (contacts = decision-makers?  signals = grounded?)  cached
# ═══════════════════════════════════════════════════════════════════════════════

_CONTACT_JUDGE_SYSTEM = """You evaluate whether discovered contacts are genuine \
DECISION-MAKERS worth cold-emailing at a B2B company. For each contact decide:
- 1 (decision-maker): a real person holding a senior / relevant role — C-level, VP,
  Head, Director, Lead, or Manager of a relevant function (sales, IT, product, eng,
  procurement, operations). The kind of person a B2B seller would target.
- 0 (not): not a real person (a page title, company name, generic phrase), an
  irrelevant/too-junior role, or clearly not a decision-maker.
Return JSON ONLY: {"labels":[{"i":1,"label":0|1,"reason":"<=10 words"}, ...]}"""

_SIGNAL_JUDGE_SYSTEM = """You check FAITHFULNESS of extracted sales signals against \
the SOURCE text they were derived from. For each signal claim decide:
- 1 (grounded): the claim is stated in, or directly and reasonably inferable from,
  the SOURCE text.
- 0 (ungrounded): the claim has no basis in the SOURCE text or contradicts it
  (a hallucination / generic filler not supported by the source).
Return JSON ONLY: {"labels":[{"i":1,"label":0|1,"reason":"<=10 words"}, ...]}"""


def _judge_labels(llm, system: str, user: str, n: int) -> list[int]:
    try:
        resp = llm.invoke([{"role": "system", "content": system},
                           {"role": "user", "content": user}])
        text = resp.content.strip()
        s, e = text.find("{"), text.rfind("}")
        raw = json.loads(text[s:e + 1]).get("labels", []) if s != -1 else []
    except Exception as ex:  # noqa: BLE001
        print(f"     judge failed: {str(ex)[:90]}")
        raw = []
    by_i = {}
    for it in raw:
        try:
            by_i[int(it["i"])] = 1 if int(it.get("label", 0)) == 1 else 0
        except Exception:  # noqa: BLE001
            continue
    return [by_i.get(i, 0) for i in range(1, n + 1)]


def judge_all(records: list[dict], fresh: bool) -> dict:
    """Produce contact-relevance + signal-groundedness labels for every record. Cached."""
    cache = OUT_DIR / "judge_results.json"
    if cache.exists() and not fresh:
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if set(cached["by_domain"]) >= {r["domain"] for r in records}:
            print(f"  [cache] judge labels  ({cache.name})")
            return cached

    llm, model_name = ev1._build_judge_llm()
    by_domain = {}
    for r in records:
        dom = r["domain"]
        # contacts
        contacts = r["contacts"]
        contact_labels = []
        if contacts:
            listing = "\n".join(f'{i}. name="{c["name"]}" | title="{c["title"]}"'
                                for i, c in enumerate(contacts, 1))
            user = f'Company: {r["name"]}\nCONTACTS:\n{listing}\n\nReturn labels.'
            contact_labels = _judge_labels(llm, _CONTACT_JUDGE_SYSTEM, user, len(contacts))

        # signals (only if there is source content)
        claims = []
        for field in _FACTUAL_FIELDS:
            for val in (r["personalization"].get(field) or []):
                if isinstance(val, str) and val.strip():
                    claims.append({"field": field, "claim": val.strip()})
        signal_labels = []
        has_source = r["source"] != "none" and r["posts"]
        if claims and has_source:
            src = "\n".join(r["posts"])[:4000]
            listing = "\n".join(f'{i}. [{c["field"]}] {c["claim"]}' for i, c in enumerate(claims, 1))
            user = f"SOURCE TEXT:\n{src}\n\nEXTRACTED SIGNAL CLAIMS:\n{listing}\n\nReturn labels."
            signal_labels = _judge_labels(llm, _SIGNAL_JUDGE_SYSTEM, user, len(claims))

        print(f"  [judge] {r['name']}: {len(contact_labels)} contacts, "
              f"{len(signal_labels)} signals (source={r['source']})")
        by_domain[dom] = {
            "contact_labels": contact_labels,
            "signal_labels": signal_labels,
            "n_claims": len(claims), "has_source": bool(has_source),
        }

    out = {"judge_model": model_name, "by_domain": by_domain}
    cache.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


# ═══════════════════════════════════════════════════════════════════════════════
# 4. METRICS
# ═══════════════════════════════════════════════════════════════════════════════

def compute_metrics(records: list[dict], judged: dict) -> dict:
    bd = judged["by_domain"]
    n = len(records)

    # ── contacts ──
    total_contacts = sum(len(r["contacts"]) for r in records)
    companies_with_contact = sum(1 for r in records if r["contacts"])
    companies_with_email = sum(1 for r in records if any(c["email"] for c in r["contacts"]))
    dm_labels = [l for r in records for l in bd.get(r["domain"], {}).get("contact_labels", [])]
    contact_precision = (sum(dm_labels) / len(dm_labels)) if dm_labels else None

    # ── emails ──
    emails = [c["email"] for r in records for c in r["contacts"] if c["email"]]
    valid_emails = sum(1 for e in emails if email_is_valid(e))
    email_validity = (valid_emails / len(emails)) if emails else None
    status_dist: dict[str, int] = {}
    for r in records:
        for c in r["contacts"]:
            status_dist[c["email_status"]] = status_dist.get(c["email_status"], 0) + 1

    # ── signal faithfulness ──
    sig_labels = [l for r in records for l in bd.get(r["domain"], {}).get("signal_labels", [])]
    faithfulness = (sum(sig_labels) / len(sig_labels)) if sig_labels else None
    companies_with_source = sum(1 for r in records if bd.get(r["domain"], {}).get("has_source"))

    return {
        "n_companies": n,
        "contacts": {
            "total": total_contacts,
            "avg_per_company": round(total_contacts / n, 3) if n else 0,
            "coverage_any_contact": round(companies_with_contact / n, 3) if n else 0,
            "coverage_any_email": round(companies_with_email / n, 3) if n else 0,
            "precision_decision_maker": round(contact_precision, 4) if contact_precision is not None else None,
            "n_judged": len(dm_labels),
        },
        "email": {
            "produced": len(emails),
            "valid": valid_emails,
            "validity_rate": round(email_validity, 4) if email_validity is not None else None,
            "status_distribution": status_dist,
        },
        "signals": {
            "faithfulness": round(faithfulness, 4) if faithfulness is not None else None,
            "n_claims_judged": len(sig_labels),
            "companies_with_source": companies_with_source,
            "source_coverage": round(companies_with_source / n, 3) if n else 0,
        },
    }


# ═══════════════════════════════════════════════════════════════════════════════
# 5. REPORT
# ═══════════════════════════════════════════════════════════════════════════════

def write_report(m: dict, records: dict, judged: dict) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c, e, s = m["contacts"], m["email"], m["signals"]

    def f(x):
        return "N/A" if x is None else f"{x:.3f}"

    lines = [
        "# Agent 3 (Contact Enricher) — Evaluation Report",
        "",
        f"_Generated: {ts}_  •  _Judge: `{judged['judge_model']}`_  •  _n = {m['n_companies']} companies_",
        "",
        "**Scope:** fallback paths (Hunter/Apify at quota → Tavily discovery + pattern-gen + Abstract).",
        "",
        "## Headline metrics",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Contact precision (decision-maker) | {f(c['precision_decision_maker'])} ({c['n_judged']} judged) |",
        f"| **Email validity rate** (syntax + MX) | **{f(e['validity_rate'])}** ({e['valid']}/{e['produced']}) |",
        f"| **Signal faithfulness** (grounded) | **{f(s['faithfulness'])}** ({s['n_claims_judged']} claims) |",
        "",
        "## Contact discovery",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Total contacts | {c['total']} |",
        f"| Avg contacts / company | {c['avg_per_company']} |",
        f"| Coverage: ≥1 contact | {f(c['coverage_any_contact'])} |",
        f"| Coverage: ≥1 email | {f(c['coverage_any_email'])} |",
        f"| Precision (decision-maker) | {f(c['precision_decision_maker'])} |",
        "",
        "_Recall is not reported: the full set of a company's decision-makers is "
        "unknowable without manual enumeration (open-gold limitation)._",
        "",
        "## Email validity",
        "",
        f"- Produced: {e['produced']}  |  Valid (syntax + MX/A): {e['valid']}  |  "
        f"Rate: {f(e['validity_rate'])}",
        f"- Agent 3 email_status distribution: `{e['status_distribution']}`",
        "",
        "_Pattern-generated emails: validity = syntactic + domain delivery path. True "
        "mailbox existence needs SMTP RCPT (port 25 blocked here) so this is a "
        "deliverability upper bound._",
        "",
        "## Signal extraction faithfulness",
        "",
        f"- Faithfulness (grounded / total): {f(s['faithfulness'])} over {s['n_claims_judged']} claims",
        f"- Source coverage (companies with usable news): {f(s['source_coverage'])} "
        f"({s['companies_with_source']}/{m['n_companies']})",
        "",
        "## Per-company detail",
        "",
        "| Company | source | contacts | emails | signals(grounded/total) |",
        "|---------|--------|----------|--------|-------------------------|",
    ]
    bd = judged["by_domain"]
    for r in records:
        d = bd.get(r["domain"], {})
        n_emails = sum(1 for ct in r["contacts"] if ct["email"])
        sl = d.get("signal_labels", [])
        lines.append(f"| {r['name']} | {r['source']} | {len(r['contacts'])} | {n_emails} | "
                     f"{sum(sl)}/{len(sl) if sl else d.get('n_claims', 0)} |")

    (OUT_DIR / "report_agent3.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT_DIR / "metrics_agent3.json").write_text(
        json.dumps({"metrics": m, "judge_model": judged["judge_model"], "generated": ts},
                   indent=2, ensure_ascii=False), encoding="utf-8")


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate Agent 3 (Contact Enricher).")
    ap.add_argument("--limit", type=int, default=0, help="smoke: only first N companies (0 = all)")
    ap.add_argument("--fresh-enrich", action="store_true", help="re-run Agent 3 (paid: Tavily+Qwen)")
    ap.add_argument("--fresh-judge", action="store_true", help="re-run the Groq judge (free)")
    args = ap.parse_args()

    companies = SAMPLE[:args.limit] if args.limit else SAMPLE

    print("=" * 80)
    print(f"AGENT 3 EVALUATION — {len(companies)} lead/partner companies (fallback paths)")
    print("=" * 80)

    records = run_enrichment(companies, fresh=args.fresh_enrich)
    judged = judge_all(records, fresh=args.fresh_judge)
    m = compute_metrics(records, judged)
    write_report(m, records, judged)

    c, e, s = m["contacts"], m["email"], m["signals"]
    print("\n" + "=" * 80)
    print("AGGREGATE")
    print(f"  Contacts      : total={c['total']} avg/co={c['avg_per_company']} "
          f"cov(contact)={c['coverage_any_contact']} cov(email)={c['coverage_any_email']}")
    print(f"  Contact prec. : {c['precision_decision_maker']} (decision-maker, {c['n_judged']} judged)")
    print(f"  Email validity: {e['validity_rate']} ({e['valid']}/{e['produced']})  dist={e['status_distribution']}")
    print(f"  Signal faithf.: {s['faithfulness']} ({s['n_claims_judged']} claims, "
          f"source_cov={s['source_coverage']})")
    print("=" * 80)
    print(f"\nReport : {OUT_DIR / 'report_agent3.md'}")
    print(f"Metrics: {OUT_DIR / 'metrics_agent3.json'}")


if __name__ == "__main__":
    main()
