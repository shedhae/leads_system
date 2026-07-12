"""
═══════════════════════════════════════════════════════════════════════════════
AGENT 5 (ANALYZER) — EVALUATION
═══════════════════════════════════════════════════════════════════════════════

TASK TYPE
    Agent 5's insights layer is an **abstractive summarization + structured
    generation** task: given campaign performance metrics it must emit a strict-JSON
    feedback packet (problems / insights / recommendations / top_patterns) that
    Agent 4 consumes. We evaluate it with the standard metric set for that task.

METRICS  (all standard, none invented)
    1. JSON schema validity rate — fraction of outputs that parse AND validate
       against the required `InsightsPayload` schema (well-formedness, the standard
       metric for structured/constrained generation).
    2. Field exact-match accuracy — `best_subject` (must be copied verbatim from the
       input `top_subjects`) and `best_persona` (must equal the highest-reply-rate
       persona). Both have a COMPUTABLE ground truth → exact-match accuracy.
    3. Faithfulness — fraction of generated insights/recommendations grounded in the
       input metrics, no invented numbers (groundedness; judged by an independent
       Groq model). The standard summarization-faithfulness metric.
    4. ROUGE-L (F1) — lexical overlap of the generated insights vs. an authored
       reference summary (Lin, 2004). LCS-based, implemented locally.
    Bonus: usefulness Likert (judge, 1-5) on recommendation actionability.

GROUND TRUTH WITHOUT A LIVE DB
    Agent 5 normally reads campaign_metrics from SENT campaigns — which don't exist
    in this DB (nothing has been emailed). So we feed AUTHORED synthetic metric
    fixtures (realistic numbers) straight into the agent's own prompt/parse/validate
    functions, bypassing the DB. Each fixture carries a computable ground truth
    (expected best_subject/persona) and an authored reference summary. This is a
    standard synthetic-input evaluation; documented as such.

COST
    Qwen only (insight generation; a few calls per fixture × reps). Judge is free
    (Groq). No Tavily. Generations cached under eval_outputs_agent5/.

USAGE
    python scripts/evaluate_agent5.py                 # all fixtures, 3 reps each
    python scripts/evaluate_agent5.py --reps 1        # one generation per fixture
    python scripts/evaluate_agent5.py --fresh-gen     # regenerate (Qwen)
    python scripts/evaluate_agent5.py --fresh-judge   # re-judge (free)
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

import evaluate_agent1 as ev1                         # noqa: E402  (judge builder)
from db.schemas.campaign_insights import InsightsPayload  # noqa: E402

OUT_DIR = ROOT / "scripts" / "eval_outputs_agent5"
OUT_DIR.mkdir(parents=True, exist_ok=True)

_VALID_PERSONAS = {"C-Suite", "VP/Director", "Manager", "Individual Contributor"}


# ═══════════════════════════════════════════════════════════════════════════════
# SYNTHETIC METRIC FIXTURES  (each carries a computable ground truth + reference)
# ═══════════════════════════════════════════════════════════════════════════════
def _gm(totals, rates, personas, subjects):
    return {"totals": totals, "rates": rates,
            "funnel": {"sent": totals["total_sent"], "opened": totals["total_opened"],
                       "clicked": totals["total_clicked"], "replied": totals["total_replied"],
                       "converted": totals["total_converted"]},
            "persona_performance": personas, "top_subjects": subjects}


FIXTURES: list[dict] = [
    {
        "id": "low_engagement",
        "global_metrics": _gm(
            {"total_companies": 80, "total_contacts": 420, "total_sent": 400,
             "total_opened": 80, "total_clicked": 20, "total_replied": 12, "total_converted": 2},
            {"open_rate": 0.20, "click_rate": 0.05, "reply_rate": 0.03, "conversion_rate": 0.005},
            {"C-Suite": {"sent": 100, "replied": 6, "reply_rate": 0.06},
             "VP/Director": {"sent": 120, "replied": 4, "reply_rate": 0.033},
             "Manager": {"sent": 150, "replied": 2, "reply_rate": 0.013},
             "Individual Contributor": {"sent": 30, "replied": 0, "reply_rate": 0.0}},
            [{"subject": "Quick question about your deployment roadmap", "sent": 120, "replied": 7, "score": 0.058},
             {"subject": "Cutting your integration timeline", "sent": 100, "replied": 3, "score": 0.03},
             {"subject": "Idea for your platform rollout", "sent": 90, "replied": 2, "score": 0.022}],
        ),
        "per_campaign_rows": [
            {"id_campaign": "c1", "total_companies": 40, "total_contacts": 210, "total_sent": 200,
             "total_opened": 40, "total_clicked": 10, "total_replied": 7, "total_converted": 1,
             "open_rate": 0.20, "click_rate": 0.05, "reply_rate": 0.035, "conversion_rate": 0.005},
            {"id_campaign": "c2", "total_companies": 40, "total_contacts": 210, "total_sent": 200,
             "total_opened": 40, "total_clicked": 10, "total_replied": 5, "total_converted": 1,
             "open_rate": 0.20, "click_rate": 0.05, "reply_rate": 0.025, "conversion_rate": 0.005},
        ],
        "reference": ("Reply rate is low at 3% across 400 sent emails and open rate is only 20%. "
                      "C-Suite contacts reply best at 6% while Individual Contributors did not reply at all. "
                      "The subject 'Quick question about your deployment roadmap' drove the most replies."),
    },
    {
        "id": "healthy_csuite",
        "global_metrics": _gm(
            {"total_companies": 60, "total_contacts": 320, "total_sent": 300,
             "total_opened": 150, "total_clicked": 60, "total_replied": 45, "total_converted": 12},
            {"open_rate": 0.50, "click_rate": 0.20, "reply_rate": 0.15, "conversion_rate": 0.04},
            {"C-Suite": {"sent": 80, "replied": 16, "reply_rate": 0.20},
             "VP/Director": {"sent": 90, "replied": 14, "reply_rate": 0.156},
             "Manager": {"sent": 100, "replied": 12, "reply_rate": 0.12},
             "Individual Contributor": {"sent": 30, "replied": 3, "reply_rate": 0.10}},
            [{"subject": "Worth 15 minutes on your rollout?", "sent": 110, "replied": 20, "score": 0.18},
             {"subject": "Your integration timeline", "sent": 100, "replied": 15, "score": 0.15},
             {"subject": "A faster path to go-live", "sent": 90, "replied": 10, "score": 0.111}],
        ),
        "per_campaign_rows": [
            {"id_campaign": "c3", "total_companies": 60, "total_contacts": 320, "total_sent": 300,
             "total_opened": 150, "total_clicked": 60, "total_replied": 45, "total_converted": 12,
             "open_rate": 0.50, "click_rate": 0.20, "reply_rate": 0.15, "conversion_rate": 0.04},
        ],
        "reference": ("Performance is strong: 50% open rate and 15% reply rate across 300 sent emails. "
                      "C-Suite is the best persona at 20% reply rate. The subject "
                      "'Worth 15 minutes on your rollout?' performed best with 20 replies."),
    },
    {
        "id": "persona_imbalance_weak_subjects",
        "global_metrics": _gm(
            {"total_companies": 55, "total_contacts": 260, "total_sent": 250,
             "total_opened": 70, "total_clicked": 10, "total_replied": 8, "total_converted": 1},
            {"open_rate": 0.28, "click_rate": 0.04, "reply_rate": 0.032, "conversion_rate": 0.004},
            {"Manager": {"sent": 200, "replied": 5, "reply_rate": 0.025},
             "Individual Contributor": {"sent": 40, "replied": 2, "reply_rate": 0.05},
             "C-Suite": {"sent": 10, "replied": 1, "reply_rate": 0.10},
             "VP/Director": {"sent": 0, "replied": 0, "reply_rate": 0.0}},
            [{"subject": "Checking in", "sent": 70, "replied": 3, "score": 0.043},
             {"subject": "Following up on my last email", "sent": 130, "replied": 3, "score": 0.023},
             {"subject": "Re: integration services", "sent": 50, "replied": 2, "score": 0.04}],
        ),
        "per_campaign_rows": [
            {"id_campaign": "c4", "total_companies": 55, "total_contacts": 260, "total_sent": 250,
             "total_opened": 70, "total_clicked": 10, "total_replied": 8, "total_converted": 1,
             "open_rate": 0.28, "click_rate": 0.04, "reply_rate": 0.032, "conversion_rate": 0.004},
        ],
        "reference": ("Sending is heavily skewed to Managers (200 of 250 emails) while C-Suite, the best "
                      "persona at 10% reply rate, received only 10. Subjects are weak and generic — reply "
                      "rate is just 3.2% and click rate 4%. The best subject was 'Checking in'."),
    },
]


# ═══════════════════════════════════════════════════════════════════════════════
# GROUND TRUTH (computable from each fixture)
# ═══════════════════════════════════════════════════════════════════════════════

def expected_best_subject(gm: dict) -> str:
    subs = gm.get("top_subjects", [])
    if not subs:
        return ""
    return max(subs, key=lambda s: (s["replied"], s["score"]))["subject"]


def expected_best_persona(gm: dict) -> str:
    pp = {k: v for k, v in gm.get("persona_performance", {}).items() if v.get("sent", 0) > 0}
    if not pp:
        return ""
    return max(pp.items(), key=lambda kv: kv[1]["reply_rate"])[0]


# ═══════════════════════════════════════════════════════════════════════════════
# ROUGE-L  (LCS-based F1 — implemented locally, no deps)
# ═══════════════════════════════════════════════════════════════════════════════

def _tok(text: str) -> list[str]:
    return re.findall(r"\w+", (text or "").lower())


def _lcs_len(a: list[str], b: list[str]) -> int:
    prev = [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            cur[j] = prev[j - 1] + 1 if a[i - 1] == b[j - 1] else max(prev[j], cur[j - 1])
        prev = cur
    return prev[-1]


def rouge_l(hyp: str, ref: str) -> float:
    h, r = _tok(hyp), _tok(ref)
    if not h or not r:
        return 0.0
    lcs = _lcs_len(h, r)
    prec, rec = lcs / len(h), lcs / len(r)
    return round(2 * prec * rec / (prec + rec), 4) if (prec + rec) else 0.0


# ═══════════════════════════════════════════════════════════════════════════════
# 1. GENERATE INSIGHTS  (Qwen; cached)
# ═══════════════════════════════════════════════════════════════════════════════

def generate_insights(reps: int, fresh: bool) -> list[dict]:
    cache = OUT_DIR / "gen_results.json"
    if cache.exists() and not fresh:
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if cached.get("reps") == reps:
            print(f"  [cache] generations  ({cache.name})")
            return cached["runs"]

    from agents.agent5_analyzer import (
        _build_llm, _SYSTEM_PROMPT, _build_user_prompt, _parse_llm_json,
    )
    from langchain_core.messages import HumanMessage, SystemMessage

    llm = _build_llm()
    runs = []
    for fx in FIXTURES:
        for rep in range(1, reps + 1):
            print(f"  [gen] {fx['id']} rep {rep}/{reps} [Qwen]...")
            try:
                resp = llm.invoke([
                    SystemMessage(content=_SYSTEM_PROMPT),
                    HumanMessage(content=_build_user_prompt(fx["global_metrics"], fx["per_campaign_rows"])),
                ])
                raw = resp.content or ""
            except Exception as ex:  # noqa: BLE001
                print(f"     gen failed: {str(ex)[:90]}")
                raw = ""
            parsed = _parse_llm_json(raw)
            runs.append({"fixture": fx["id"], "rep": rep, "raw": raw[:4000], "parsed": parsed})

    cache.write_text(json.dumps({"reps": reps, "runs": runs}, indent=2, ensure_ascii=False), encoding="utf-8")
    return runs


# ═══════════════════════════════════════════════════════════════════════════════
# 2. SCHEMA VALIDITY + FIELD EXACT-MATCH  (mechanical)
# ═══════════════════════════════════════════════════════════════════════════════

def schema_and_fields(runs: list[dict]) -> dict:
    fx_by_id = {f["id"]: f for f in FIXTURES}
    parse_ok = schema_ok = persona_in_wl = 0
    subj_total = subj_correct = pers_total = pers_correct = 0

    for r in runs:
        parsed = r["parsed"]
        if parsed is None:
            continue
        parse_ok += 1
        try:
            payload = InsightsPayload(**parsed)
        except Exception:  # noqa: BLE001
            continue
        schema_ok += 1

        bp = payload.top_patterns.best_persona
        bs = payload.top_patterns.best_subject
        if bp == "" or bp in _VALID_PERSONAS:
            persona_in_wl += 1

        gm = fx_by_id[r["fixture"]]["global_metrics"]
        # subject exact-match (verbatim from input)
        subj_total += 1
        if bs == expected_best_subject(gm):
            subj_correct += 1
        # persona exact-match
        pers_total += 1
        if bp == expected_best_persona(gm):
            pers_correct += 1

    n = len(runs)
    return {
        "n_runs": n,
        "parse_rate": round(parse_ok / n, 4) if n else None,
        "schema_valid_rate": round(schema_ok / n, 4) if n else None,
        "persona_whitelist_rate": round(persona_in_wl / n, 4) if n else None,
        "best_subject_accuracy": round(subj_correct / subj_total, 4) if subj_total else None,
        "best_persona_accuracy": round(pers_correct / pers_total, 4) if pers_total else None,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# 3. JUDGE: faithfulness + usefulness  (Groq; cached)   +  ROUGE-L (mechanical)
# ═══════════════════════════════════════════════════════════════════════════════

_FAITH_SYSTEM = """You verify FAITHFULNESS of campaign-analysis statements against \
the metric DATA they were derived from. For each statement decide:
- 1 (grounded): the claim is supported by the DATA (numbers, personas, subjects given).
- 0 (ungrounded): it cites a number/fact not present in the DATA, or contradicts it.
Return JSON ONLY: {"labels":[{"i":1,"label":0|1,"reason":"<=10 words"}, ...]}"""

_USEFUL_SYSTEM = """Rate how ACTIONABLE this set of recommendations is for an email-\
writing agent, as a single integer 1-5 (5 = concrete and directly usable, 1 = vague).
Return JSON ONLY: {"usefulness": n}"""


def judge_runs(runs: list[dict], fresh: bool) -> dict:
    cache = OUT_DIR / "judge_results.json"
    if cache.exists() and not fresh:
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if len(cached["items"]) == len([r for r in runs if r["parsed"]]):
            print(f"  [cache] judge  ({cache.name})")
            return cached

    llm, model_name = ev1._build_judge_llm()
    fx_by_id = {f["id"]: f for f in FIXTURES}
    items = []
    for r in runs:
        parsed = r["parsed"]
        if not parsed:
            continue
        # Faithfulness applies to INSIGHTS (factual observations) only. Recommendations
        # are prescriptive advice, not factual claims — they are scored by usefulness.
        statements = [s for s in (parsed.get("insights", []) or [])
                      if isinstance(s, str) and s.strip()]
        gm = fx_by_id[r["fixture"]]["global_metrics"]
        data_txt = json.dumps({"rates": gm["rates"], "totals": gm["totals"],
                               "persona_performance": gm["persona_performance"],
                               "top_subjects": gm["top_subjects"]}, indent=1)

        faith = []
        if statements:
            listing = "\n".join(f"{i}. {s}" for i, s in enumerate(statements, 1))
            user = f"DATA:\n{data_txt}\n\nSTATEMENTS:\n{listing}\n\nReturn labels."
            faith = _judge_labels(llm, _FAITH_SYSTEM, user, len(statements))

        recs = [s for s in (parsed.get("recommendations", []) or []) if isinstance(s, str) and s.strip()]
        usefulness = _judge_scalar(llm, _USEFUL_SYSTEM,
                                   "RECOMMENDATIONS:\n" + "\n".join(f"- {x}" for x in recs) +
                                   "\n\nReturn the JSON.", "usefulness") if recs else None

        items.append({"fixture": r["fixture"], "rep": r["rep"],
                      "faithful": faith, "usefulness": usefulness})
        print(f"  [judge] {r['fixture']} rep{r['rep']}: faithful={sum(faith)}/{len(faith)} useful={usefulness}")

    out = {"judge_model": model_name, "items": items}
    cache.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def _judge_labels(llm, system: str, user: str, n: int) -> list[int]:
    try:
        resp = llm.invoke([{"role": "system", "content": system}, {"role": "user", "content": user}])
        t = resp.content.strip()
        s, e = t.find("{"), t.rfind("}")
        raw = json.loads(t[s:e + 1]).get("labels", []) if s != -1 else []
    except Exception:  # noqa: BLE001
        raw = []
    by_i = {}
    for it in raw:
        try:
            by_i[int(it["i"])] = 1 if int(it.get("label", 0)) == 1 else 0
        except Exception:  # noqa: BLE001
            continue
    return [by_i.get(i, 0) for i in range(1, n + 1)]


def _judge_scalar(llm, system: str, user: str, key: str) -> int | None:
    try:
        resp = llm.invoke([{"role": "system", "content": system}, {"role": "user", "content": user}])
        t = resp.content.strip()
        s, e = t.find("{"), t.rfind("}")
        d = json.loads(t[s:e + 1]) if s != -1 else {}
        return max(1, min(5, int(d.get(key, 0) or 0)))
    except Exception:  # noqa: BLE001
        return None


# ═══════════════════════════════════════════════════════════════════════════════
# 4. AGGREGATE
# ═══════════════════════════════════════════════════════════════════════════════

def aggregate(runs: list[dict], judged: dict) -> dict:
    sf = schema_and_fields(runs)

    # faithfulness
    faith = [l for it in judged["items"] for l in it["faithful"]]
    faithfulness = round(sum(faith) / len(faith), 4) if faith else None
    use = [it["usefulness"] for it in judged["items"] if it["usefulness"] is not None]
    usefulness = round(sum(use) / len(use), 3) if use else None

    # ROUGE-L vs reference (per parsed run: join insights)
    fx_by_id = {f["id"]: f for f in FIXTURES}
    rl = []
    for r in runs:
        if not r["parsed"]:
            continue
        hyp = " ".join(r["parsed"].get("insights", []) or [])
        ref = fx_by_id[r["fixture"]]["reference"]
        if hyp:
            rl.append(rouge_l(hyp, ref))
    rouge = round(sum(rl) / len(rl), 4) if rl else None

    return {
        "schema": sf,
        "faithfulness": faithfulness,
        "n_statements_judged": len(faith),
        "rouge_l": rouge,
        "usefulness_likert": usefulness,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# 5. REPORT
# ═══════════════════════════════════════════════════════════════════════════════

def write_report(agg: dict, runs: list[dict], judge_model: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    s = agg["schema"]

    def f(x):
        return "N/A" if x is None else f"{x:.3f}"

    lines = [
        "# Agent 5 (Analyzer) — Evaluation Report",
        "",
        f"_Generated: {ts}_  •  _Judge: `{judge_model}`_  •  _runs = {s['n_runs']} "
        f"(synthetic metric fixtures)_",
        "",
        "**Task:** metrics → strict-JSON insight summarization.  "
        "**Input:** authored synthetic campaign metrics (no live sent-campaign data).",
        "",
        "## Headline metrics",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| **JSON schema validity rate** | **{f(s['schema_valid_rate'])}** |",
        f"| — parse rate | {f(s['parse_rate'])} |",
        f"| — persona-whitelist rate | {f(s['persona_whitelist_rate'])} |",
        f"| best_subject exact-match accuracy | {f(s['best_subject_accuracy'])} |",
        f"| best_persona exact-match accuracy | {f(s['best_persona_accuracy'])} |",
        f"| **Faithfulness** (grounded statements) | **{f(agg['faithfulness'])}** "
        f"({agg['n_statements_judged']} statements) |",
        f"| **ROUGE-L** (vs reference) | **{f(agg['rouge_l'])}** |",
        f"| Usefulness Likert (1-5) | {f(agg['usefulness_likert'])} |",
        "",
        "## Per-run detail",
        "",
        "| Fixture | rep | parsed | schema | best_subject ok | best_persona ok |",
        "|---------|-----|--------|--------|-----------------|-----------------|",
    ]
    fx_by_id = {fx["id"]: fx for fx in FIXTURES}
    for r in runs:
        parsed = r["parsed"]
        ok_parse = "✓" if parsed else "✗"
        schema_ok = subj_ok = pers_ok = "—"
        if parsed:
            try:
                pl = InsightsPayload(**parsed)
                schema_ok = "✓"
                gm = fx_by_id[r["fixture"]]["global_metrics"]
                subj_ok = "✓" if pl.top_patterns.best_subject == expected_best_subject(gm) else "✗"
                pers_ok = "✓" if pl.top_patterns.best_persona == expected_best_persona(gm) else "✗"
            except Exception:  # noqa: BLE001
                schema_ok = "✗"
        lines.append(f"| {r['fixture']} | {r['rep']} | {ok_parse} | {schema_ok} | {subj_ok} | {pers_ok} |")

    (OUT_DIR / "report_agent5.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT_DIR / "metrics_agent5.json").write_text(
        json.dumps({"aggregate": agg, "judge_model": judge_model, "generated": ts},
                   indent=2, ensure_ascii=False), encoding="utf-8")


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate Agent 5 (Analyzer).")
    ap.add_argument("--reps", type=int, default=3, help="generations per fixture (for validity rate)")
    ap.add_argument("--fresh-gen", action="store_true", help="regenerate insights (Qwen)")
    ap.add_argument("--fresh-judge", action="store_true", help="re-judge (free)")
    args = ap.parse_args()

    print("=" * 80)
    print(f"AGENT 5 EVALUATION — {len(FIXTURES)} fixtures × {args.reps} reps (synthetic metrics)")
    print("=" * 80)

    runs = generate_insights(args.reps, fresh=args.fresh_gen)
    judged = judge_runs(runs, fresh=args.fresh_judge)
    agg = aggregate(runs, judged)
    write_report(agg, runs, judged["judge_model"])

    s = agg["schema"]
    print("\n" + "=" * 80)
    print("AGGREGATE")
    print(f"  JSON validity : {s['schema_valid_rate']} (parse {s['parse_rate']})")
    print(f"  best_subject  : {s['best_subject_accuracy']}  best_persona: {s['best_persona_accuracy']}")
    print(f"  Faithfulness  : {agg['faithfulness']} ({agg['n_statements_judged']} statements)")
    print(f"  ROUGE-L       : {agg['rouge_l']}")
    print(f"  Usefulness    : {agg['usefulness_likert']} / 5")
    print("=" * 80)
    print(f"\nReport : {OUT_DIR / 'report_agent5.md'}")
    print(f"Metrics: {OUT_DIR / 'metrics_agent5.json'}")


if __name__ == "__main__":
    main()
