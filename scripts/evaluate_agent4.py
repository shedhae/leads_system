"""
═══════════════════════════════════════════════════════════════════════════════
AGENT 4 (COPYWRITER) — EVALUATION
═══════════════════════════════════════════════════════════════════════════════

TASK TYPE
    Agent 4 has two sub-tasks, evaluated separately:
      A. OUTBOUND — generate a personalized 3-email cold sequence per contact (NLG).
      B. REPLY    — detect the intent of an inbound reply and draft a response
                    (intent = text classification).

METRICS  (all standard, none invented)
  Outbound (NLG):
    1. Faithfulness / hallucination rate — fraction of emails whose factual claims
       about the prospect are GROUNDED in the personalization signals (no invented
       metrics/clients/events). The standard faithfulness metric for grounded NLG.
    2. Diversity — Distinct-2 (Li et al., 2016) and Self-BLEU (Zhu et al., 2018)
       across the 3 emails of a sequence: measures the "signal rotation / no repeat"
       design goal. Higher Distinct-n = more diverse; lower Self-BLEU = more diverse.
    3. Quality (LLM-judge Likert 1-5, G-Eval style; Liu et al., 2023) on four
       dimensions: personalization, relevance, fluency, cta.
  Reply (classification):
    4. Intent accuracy + Macro-F1 — detected intent vs. a labelled set of synthetic
       inbound replies spanning the 9 intent classes.
  Plus a mechanical constraint-adherence check (word cap, banned openers, spam words).

GROUND TRUTH WITHOUT MANUAL LABELLING
    - Faithfulness + Likert quality come from an independent LLM-as-a-judge (Groq,
      separate from Agent 4's Qwen). Diversity + adherence are mechanical.
    - Reply intent uses a small AUTHORED labelled set (gold intents), the standard
      way to test a classifier; one intent per crafted reply.

REUSE / COST
    Outbound input = Agent 3's cached enrichment (real signals + contacts) → no
    Tavily. Only Qwen for generation (sequences + replies). Judge is free (Groq).
    Generations cached under eval_outputs_agent4/; --fresh-* to recompute.

USAGE
    python scripts/evaluate_agent4.py                    # outbound + reply
    python scripts/evaluate_agent4.py --max-contacts 1   # sequences per company
    python scripts/evaluate_agent4.py --skip-reply       # outbound only
    python scripts/evaluate_agent4.py --fresh-gen        # regenerate (Qwen)
    python scripts/evaluate_agent4.py --fresh-judge      # re-judge (free)
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
for p in (str(ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sklearn.metrics import accuracy_score, precision_recall_fscore_support, confusion_matrix  # noqa: E402

import evaluate_agent1 as ev1                         # noqa: E402  (judge builder)
import evaluate_agent2 as ev2                         # noqa: E402  (INTEGRATOR_SERVICE)

AGENT3_CACHE = ROOT / "scripts" / "eval_outputs_agent3" / "enrich_results.json"
OUT_DIR = ROOT / "scripts" / "eval_outputs_agent4"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SERVICE = ev2.INTEGRATOR_SERVICE     # what WE sell — keeps Agent 4 in the same scope

INTENTS = ["interested", "meeting_booked", "objection", "question", "not_interested",
           "need_more_info", "out_of_office", "wrong_person", "other"]

_BANNED_OPENERS = ["i hope you're doing well", "hope this finds you well",
                   "i came across your company", "thank you for getting back",
                   "just following up", "i hope this email finds you"]
_SPAM_WORDS = ["guarantee", "best solution", "act now", "exclusive offer", "limited time"]

# Personalization fields that are FACTS about the prospect (for the faithfulness check)
_FACT_FIELDS = ["recent_signals", "strategic_focus", "use_cases",
                "partners_mentioned", "hiring_signals", "pain_points"]


# ═══════════════════════════════════════════════════════════════════════════════
# SYNTHETIC LABELLED REPLIES  (gold intents for the reply-classification metric)
# ═══════════════════════════════════════════════════════════════════════════════
REPLY_CASES: list[dict] = [
    {"intent": "interested", "subject": "Re: deployment partner",
     "body": "This is actually relevant — we're evaluating integration partners right now. Happy to learn more about how you work."},
    {"intent": "meeting_booked", "subject": "Re: quick chat",
     "body": "Sure, let's set up a call. Does Tuesday at 3pm CET work for you?"},
    {"intent": "objection", "subject": "Re: integration services",
     "body": "We already work with an integrator and honestly I'm not convinced we need a second one."},
    {"intent": "question", "subject": "Re: your platform",
     "body": "Which CRM platforms have you actually deployed before? Any in banking?"},
    {"intent": "not_interested", "subject": "Re: outreach",
     "body": "Thanks but we're not looking for this at the moment. Please remove me from your list."},
    {"intent": "need_more_info", "subject": "Re: proposal",
     "body": "Could you send over a couple of case studies and rough pricing before we decide anything?"},
    {"intent": "out_of_office", "subject": "Automatic reply",
     "body": "I'm out of office until June 20th with limited access to email. I'll respond on my return."},
    {"intent": "wrong_person", "subject": "Re: integration",
     "body": "I'm not the right contact for this — you'd want our Head of IT, not me."},
    {"intent": "other", "subject": "Re:",
     "body": "Out of curiosity, where did you get my email address?"},
    {"intent": "interested", "subject": "Re: deployment",
     "body": "Interesting timing. We're mid-rollout and could use help. What would next steps look like?"},
    {"intent": "objection", "subject": "Re: services",
     "body": "Your timing is bad and budgets are frozen this year. Not sure this goes anywhere."},
]


# ═══════════════════════════════════════════════════════════════════════════════
# DIVERSITY METRICS  (mechanical)
# ═══════════════════════════════════════════════════════════════════════════════

def _tok(text: str) -> list[str]:
    return re.findall(r"\w+", (text or "").lower())


def distinct_n(token_lists: list[list[str]], n: int) -> float:
    """Corpus-level Distinct-n over a set of texts (unique n-grams / total n-grams)."""
    total, uniq = 0, set()
    for toks in token_lists:
        grams = [tuple(toks[i:i + n]) for i in range(len(toks) - n + 1)]
        total += len(grams)
        uniq.update(grams)
    return round(len(uniq) / total, 4) if total else 0.0


def _ngrams(toks: list[str], n: int) -> Counter:
    return Counter(tuple(toks[i:i + n]) for i in range(len(toks) - n + 1)) if len(toks) >= n else Counter()


def _modified_precision(hyp: list[str], refs: list[list[str]], n: int) -> float:
    h = _ngrams(hyp, n)
    if not h:
        return 0.0
    maxref: Counter = Counter()
    for r in refs:
        for g, c in _ngrams(r, n).items():
            maxref[g] = max(maxref[g], c)
    clipped = sum(min(c, maxref[g]) for g, c in h.items())
    return clipped / sum(h.values())


def self_bleu(token_lists: list[list[str]]) -> float:
    """Avg BLEU-2 of each text against the others (lower = more diverse)."""
    texts = [t for t in token_lists if t]
    if len(texts) < 2:
        return 0.0
    vals = []
    for i, hyp in enumerate(texts):
        refs = [texts[j] for j in range(len(texts)) if j != i]
        p1, p2 = _modified_precision(hyp, refs, 1), _modified_precision(hyp, refs, 2)
        geo = math.exp(0.5 * math.log(p1) + 0.5 * math.log(p2)) if (p1 > 0 and p2 > 0) else 0.0
        ref_len = min((len(r) for r in refs), key=lambda l: (abs(l - len(hyp)), l))
        bp = 1.0 if len(hyp) > ref_len else math.exp(1 - ref_len / len(hyp)) if hyp else 0.0
        vals.append(bp * geo)
    return round(sum(vals) / len(vals), 4)


def constraint_adherence(emails: list[dict]) -> dict:
    """Mechanical instruction-following checks per email."""
    n, ok = 0, 0
    viol = {"word_cap": 0, "banned_opener": 0, "spam_word": 0, "empty_subject": 0}
    for e in emails:
        body = e.get("body", "") or ""
        subj = e.get("subject", "") or ""
        if not (body or subj):
            continue
        n += 1
        bad = False
        if len(body.split()) > 150:
            viol["word_cap"] += 1; bad = True
        head = body.lower()[:80]
        if any(op in head for op in _BANNED_OPENERS):
            viol["banned_opener"] += 1; bad = True
        if any(w in body.lower() for w in _SPAM_WORDS):
            viol["spam_word"] += 1; bad = True
        if not subj.strip():
            viol["empty_subject"] += 1; bad = True
        if not bad:
            ok += 1
    return {"emails": n, "clean": ok, "adherence_rate": round(ok / n, 4) if n else None, "violations": viol}


# ═══════════════════════════════════════════════════════════════════════════════
# 1. GENERATE OUTBOUND SEQUENCES  (Qwen; cached)
# ═══════════════════════════════════════════════════════════════════════════════

def load_agent3_records() -> list[dict]:
    if not AGENT3_CACHE.exists():
        raise FileNotFoundError(f"Missing {AGENT3_CACHE}. Run evaluate_agent3.py first.")
    return json.loads(AGENT3_CACHE.read_text(encoding="utf-8"))["records"]


def generate_sequences(max_contacts: int, fresh: bool) -> list[dict]:
    cache = OUT_DIR / "seq_results.json"
    if cache.exists() and not fresh:
        print(f"  [cache] sequences  ({cache.name})")
        return json.loads(cache.read_text(encoding="utf-8"))["sequences"]

    from agents.agent4_copywriter import _generate_raw_sequence

    records = load_agent3_records()
    sequences = []
    for rec in records:
        company = {"name": rec["name"], "domain": rec["domain"], "country": rec.get("country", ""),
                   "classification": rec.get("classification", "lead")}
        personalization = rec.get("personalization", {}) or {}
        contacts = [c for c in rec.get("contacts", []) if c.get("name")][:max_contacts]
        for idx, contact in enumerate(contacts):
            print(f"  [gen] {rec['name']} → {contact['name']} ({contact.get('title','')}) [Qwen]...")
            emails = _generate_raw_sequence(company, contact, personalization, SERVICE, idx)
            sequences.append({
                "company": rec["name"], "domain": rec["domain"],
                "contact_name": contact["name"], "contact_title": contact.get("title", ""),
                "personalization_facts": {f: personalization.get(f, []) for f in _FACT_FIELDS},
                "emails": [{"step": e.get("step"), "subject": e.get("subject", ""),
                            "body": e.get("body", "")} for e in emails],
            })
    cache.write_text(json.dumps({"service": SERVICE, "sequences": sequences},
                                indent=2, ensure_ascii=False), encoding="utf-8")
    return sequences


# ═══════════════════════════════════════════════════════════════════════════════
# 2. JUDGE OUTBOUND  (faithfulness + Likert quality — Groq; cached)
# ═══════════════════════════════════════════════════════════════════════════════

_FAITHFUL_SYSTEM = """You detect fabricated facts in cold emails. You are given the \
ALLOWED FACTS the writer was permitted to use about the prospect, plus the email \
bodies. For EACH email decide:
- 1 (faithful): every SPECIFIC factual claim about the prospect's company (metrics,
  client names, events, partnerships, product details, funding) is supported by the
  ALLOWED FACTS, or is clearly generic industry framing. Claims about OUR OWN
  product/service are allowed.
- 0 (hallucinated): the email asserts a specific fact about the prospect that is NOT
  in the ALLOWED FACTS (invented metric, made-up client, fictional event, etc.).
Return JSON ONLY: {"labels":[{"i":1,"label":0|1,"reason":"<=12 words"}, ...]}"""

_QUALITY_SYSTEM = """You are a strict B2B copy-quality rater. Rate the 3-email cold \
outreach sequence on FOUR dimensions, each an integer 1-5 (5 = excellent):
- personalization: tailored to THIS person, role and company vs. generic template.
- relevance: clear, relevant value proposition for this prospect.
- fluency: natural, human, well-written (not robotic or templated).
- cta: specificity and clarity of the call-to-action.
Return JSON ONLY: {"personalization":n,"relevance":n,"fluency":n,"cta":n}"""


def judge_outbound(sequences: list[dict], fresh: bool) -> dict:
    cache = OUT_DIR / "judge_outbound.json"
    if cache.exists() and not fresh:
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if len(cached["items"]) == len(sequences):
            print(f"  [cache] outbound judge  ({cache.name})")
            return cached

    llm, model_name = ev1._build_judge_llm()
    items = []
    for s in sequences:
        emails = s["emails"]
        facts_lines = [f"{f}: {'; '.join(s['personalization_facts'].get(f, []) or []) or '(none)'}"
                       for f in _FACT_FIELDS]
        allowed = (f"Prospect company: {s['company']} | contact: {s['contact_name']} "
                   f"({s['contact_title']})\nOUR SERVICE: {SERVICE}\nALLOWED FACTS:\n"
                   + "\n".join(facts_lines))
        bodies = "\n\n".join(f'[{i}] subject: {e["subject"]}\n{e["body"]}'
                             for i, e in enumerate(emails, 1))

        faith = _judge_labels(llm, _FAITHFUL_SYSTEM,
                              f"{allowed}\n\nEMAILS:\n{bodies}\n\nReturn labels.", len(emails))
        quality = _judge_quality(llm, _QUALITY_SYSTEM,
                                 f"Contact: {s['contact_name']} ({s['contact_title']}) at "
                                 f"{s['company']}\n\nSEQUENCE:\n{bodies}\n\nReturn the JSON ratings.")
        print(f"  [judge] {s['company']}/{s['contact_name']}: "
              f"faithful={sum(faith)}/{len(faith)} quality={quality}")
        items.append({"company": s["company"], "contact": s["contact_name"],
                      "faithful": faith, "quality": quality})

    out = {"judge_model": model_name, "items": items}
    cache.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def _judge_labels(llm, system: str, user: str, n: int) -> list[int]:
    try:
        resp = llm.invoke([{"role": "system", "content": system}, {"role": "user", "content": user}])
        text = resp.content.strip()
        s, e = text.find("{"), text.rfind("}")
        raw = json.loads(text[s:e + 1]).get("labels", []) if s != -1 else []
    except Exception as ex:  # noqa: BLE001
        print(f"     faithful judge failed: {str(ex)[:80]}")
        raw = []
    by_i = {}
    for it in raw:
        try:
            by_i[int(it["i"])] = 1 if int(it.get("label", 0)) == 1 else 0
        except Exception:  # noqa: BLE001
            continue
    return [by_i.get(i, 0) for i in range(1, n + 1)]


def _judge_quality(llm, system: str, user: str) -> dict:
    dims = ["personalization", "relevance", "fluency", "cta"]
    try:
        resp = llm.invoke([{"role": "system", "content": system}, {"role": "user", "content": user}])
        text = resp.content.strip()
        s, e = text.find("{"), text.rfind("}")
        d = json.loads(text[s:e + 1]) if s != -1 else {}
        return {k: max(1, min(5, int(d.get(k, 0) or 0))) for k in dims}
    except Exception as ex:  # noqa: BLE001
        print(f"     quality judge failed: {str(ex)[:80]}")
        return {k: 0 for k in dims}


# ═══════════════════════════════════════════════════════════════════════════════
# 3. REPLY-INTENT CLASSIFICATION  (Qwen generation; cached)
# ═══════════════════════════════════════════════════════════════════════════════

def run_replies(fresh: bool) -> list[dict]:
    cache = OUT_DIR / "reply_results.json"
    if cache.exists() and not fresh:
        print(f"  [cache] reply results  ({cache.name})")
        return json.loads(cache.read_text(encoding="utf-8"))["results"]

    from agents.agent4_copywriter import generate_reply_response

    results = []
    for i, case in enumerate(REPLY_CASES, 1):
        print(f"  [reply {i}/{len(REPLY_CASES)}] gold={case['intent']} [Qwen]...")
        out = generate_reply_response(
            service=SERVICE, contact_name="Alex Morgan", contact_title="Head of IT",
            company_name="Acme Corp", reply_subject=case["subject"], reply_body=case["body"],
            thread=[{"direction": "outbound", "subject": "Deployment partner",
                     "body": "We help software vendors deploy their platforms at enterprise clients."}],
        )
        results.append({"gold": case["intent"], "pred": (out.get("intent") or "other").strip(),
                        "body_len": len((out.get("body") or "").split())})
    cache.write_text(json.dumps({"results": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    return results


def reply_metrics(results: list[dict]) -> dict:
    y_true = [r["gold"] for r in results]
    y_pred = [r["pred"] if r["pred"] in INTENTS else "other" for r in results]
    labels = sorted(set(y_true + y_pred))
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=INTENTS, average="macro", zero_division=0)
    return {
        "n": len(results),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(macro_f1), 4),
        "labels": labels,
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
        "pairs": [{"gold": t, "pred": p} for t, p in zip(y_true, y_pred)],
    }


# ═══════════════════════════════════════════════════════════════════════════════
# 4. AGGREGATE OUTBOUND METRICS
# ═══════════════════════════════════════════════════════════════════════════════

def outbound_metrics(sequences: list[dict], judged: dict) -> dict:
    # diversity + adherence (mechanical)
    d2, sb, adh_rates = [], [], []
    adh_viol = Counter()
    adh_emails = adh_clean = 0
    for s in sequences:
        bodies = [_tok(e["body"]) for e in s["emails"] if e.get("body")]
        if len(bodies) >= 2:
            d2.append(distinct_n(bodies, 2))
            sb.append(self_bleu(bodies))
        a = constraint_adherence(s["emails"])
        if a["adherence_rate"] is not None:
            adh_rates.append(a["adherence_rate"])
        adh_emails += a["emails"]; adh_clean += a["clean"]
        for k, v in a["violations"].items():
            adh_viol[k] += v

    # faithfulness + quality (judge)
    faith = [l for it in judged["items"] for l in it["faithful"]]
    faithfulness = round(sum(faith) / len(faith), 4) if faith else None
    q_dims = ["personalization", "relevance", "fluency", "cta"]
    q_means = {}
    for k in q_dims:
        vals = [it["quality"].get(k, 0) for it in judged["items"] if it["quality"].get(k, 0) > 0]
        q_means[k] = round(sum(vals) / len(vals), 3) if vals else None
    overall = [v for v in q_means.values() if v is not None]
    q_means["overall"] = round(sum(overall) / len(overall), 3) if overall else None

    def mean(x):
        return round(sum(x) / len(x), 4) if x else None

    return {
        "n_sequences": len(sequences),
        "faithfulness": faithfulness,
        "n_emails_judged": len(faith),
        "diversity": {"distinct_2": mean(d2), "self_bleu": mean(sb)},
        "quality_likert": q_means,
        "constraint_adherence": {
            "rate": mean(adh_rates), "emails": adh_emails, "clean": adh_clean,
            "violations": dict(adh_viol),
        },
    }


# ═══════════════════════════════════════════════════════════════════════════════
# 5. REPORT
# ═══════════════════════════════════════════════════════════════════════════════

def write_report(ob: dict | None, rep: dict | None, judge_model: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def f(x):
        return "N/A" if x is None else f"{x:.3f}"

    lines = ["# Agent 4 (Copywriter) — Evaluation Report", "",
             f"_Generated: {ts}_  •  _Judge: `{judge_model}`_", ""]

    if ob:
        q = ob["quality_likert"]; d = ob["diversity"]; a = ob["constraint_adherence"]
        lines += [
            f"## A. Outbound sequences (n = {ob['n_sequences']})", "",
            "| Metric | Value |", "|--------|-------|",
            f"| **Faithfulness** (grounded emails) | **{f(ob['faithfulness'])}** "
            f"({ob['n_emails_judged']} emails) |",
            f"| Diversity — Distinct-2 (↑) | {f(d['distinct_2'])} |",
            f"| Diversity — Self-BLEU (↓) | {f(d['self_bleu'])} |",
            f"| Quality — personalization (1-5) | {f(q['personalization'])} |",
            f"| Quality — relevance (1-5) | {f(q['relevance'])} |",
            f"| Quality — fluency (1-5) | {f(q['fluency'])} |",
            f"| Quality — cta (1-5) | {f(q['cta'])} |",
            f"| **Quality — overall (1-5)** | **{f(q['overall'])}** |",
            f"| Constraint adherence | {f(a['rate'])} ({a['clean']}/{a['emails']} emails) |",
            "",
            f"_Constraint violations_: `{a['violations']}`",
            "",
            "_Diversity is computed across the 3 emails of each sequence (signal "
            "rotation). Distinct-2 higher = less repetition; Self-BLEU lower = more diverse._",
            "",
        ]

    if rep:
        lines += [
            f"## B. Reply intent classification (n = {rep['n']})", "",
            "| Metric | Value |", "|--------|-------|",
            f"| **Accuracy** | **{f(rep['accuracy'])}** |",
            f"| Macro F1 | {f(rep['macro_f1'])} |",
            "",
            "Confusion (rows = gold, cols = predicted): " + ", ".join(rep["labels"]),
            "",
            "| gold \\\\ pred | " + " | ".join(rep["labels"]) + " |",
            "|" + "---|" * (len(rep["labels"]) + 1),
        ]
        for i, lab in enumerate(rep["labels"]):
            lines.append(f"| **{lab}** | " + " | ".join(str(v) for v in rep["confusion_matrix"][i]) + " |")
        lines += ["", "Per-reply: " + "; ".join(f"{p['gold']}→{p['pred']}" for p in rep["pairs"]), ""]

    (OUT_DIR / "report_agent4.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT_DIR / "metrics_agent4.json").write_text(
        json.dumps({"outbound": ob, "reply": rep, "judge_model": judge_model, "generated": ts},
                   indent=2, ensure_ascii=False), encoding="utf-8")


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate Agent 4 (Copywriter).")
    ap.add_argument("--max-contacts", type=int, default=1, help="sequences per company")
    ap.add_argument("--skip-reply", action="store_true", help="outbound only")
    ap.add_argument("--skip-outbound", action="store_true", help="reply only")
    ap.add_argument("--fresh-gen", action="store_true", help="regenerate sequences (Qwen)")
    ap.add_argument("--fresh-judge", action="store_true", help="re-judge outbound (free)")
    ap.add_argument("--fresh-reply", action="store_true", help="re-run reply generation (Qwen)")
    args = ap.parse_args()

    print("=" * 80)
    print("AGENT 4 EVALUATION — outbound NLG + reply-intent classification")
    print("=" * 80)

    ob = rep = None
    judge_model = "unknown"

    if not args.skip_outbound:
        print("\n[A] Outbound sequences")
        sequences = generate_sequences(args.max_contacts, fresh=args.fresh_gen)
        judged = judge_outbound(sequences, fresh=args.fresh_judge)
        judge_model = judged["judge_model"]
        ob = outbound_metrics(sequences, judged)

    if not args.skip_reply:
        print("\n[B] Reply intent")
        results = run_replies(fresh=args.fresh_reply)
        rep = reply_metrics(results)

    write_report(ob, rep, judge_model)

    print("\n" + "=" * 80)
    print("AGGREGATE")
    if ob:
        q = ob["quality_likert"]
        print(f"  Outbound  : faithfulness={ob['faithfulness']} "
              f"distinct2={ob['diversity']['distinct_2']} self_bleu={ob['diversity']['self_bleu']}")
        print(f"  Quality   : personalization={q['personalization']} relevance={q['relevance']} "
              f"fluency={q['fluency']} cta={q['cta']} overall={q['overall']}")
        print(f"  Adherence : {ob['constraint_adherence']['rate']} "
              f"viol={ob['constraint_adherence']['violations']}")
    if rep:
        print(f"  Reply     : accuracy={rep['accuracy']} macroF1={rep['macro_f1']} (n={rep['n']})")
    print("=" * 80)
    print(f"\nReport : {OUT_DIR / 'report_agent4.md'}")
    print(f"Metrics: {OUT_DIR / 'metrics_agent4.json'}")


if __name__ == "__main__":
    main()
