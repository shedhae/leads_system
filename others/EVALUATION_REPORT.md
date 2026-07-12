# Multi-Agent Lead-Engagement Pipeline — Evaluation Report

_Academic evaluation of the 5-agent LangGraph pipeline using standard, citable metrics only._

**Date:** 2026-06-06 · **LLM-as-a-judge:** `groq/llama-3.3-70b-versatile` (independent of the agents' generation model, `qwen-2.5-72b-instruct`).

---

## 1. Overview

The system is a five-agent pipeline that turns a launched campaign into validated, human-approved cold-email sequences. Each agent performs a different NLP/ML task, so each is evaluated with the **canonical metric set for its task type** — no invented metrics.

| Agent | Role | Task type | Headline result |
|-------|------|-----------|-----------------|
| **1 — Collector** | Discover companies from an ICP | Information Retrieval | MAP **0.37**, Precision **0.28** |
| **2 — Classifier** | lead / competitor / partner / noise | Multi-class classification | Accuracy **0.77**, κ **0.69** |
| **3 — Enricher** | Find contacts + emails + signals | Information Extraction | Contact-prec **1.0**, faithfulness **0.84** |
| **4 — Copywriter** | 3-email sequences + reply intent | NLG + classification | Quality **4.5/5**, reply-acc **0.82** |
| **5 — Analyzer** | Metrics → JSON insights | Summarization | JSON-valid **1.0**, faithfulness **0.79** |

---

## 2. Common methodology

**Reference labels without manual annotation.** Subjective judgements (relevance, decision-maker status, faithfulness, copy quality) are produced by an **LLM-as-a-judge** (Zheng et al., 2023; Liu et al., 2023 — *G-Eval*). The judge runs on **Groq Llama-3.3-70B**, a *different* model and provider from the agents' Qwen, which mitigates self-preference bias. Mechanical metrics (email validity, diversity, ROUGE-L, schema validity, exact-match accuracy) use no LLM.

**Reproducibility & cost control.** Every agent run and judge call is cached to JSON; metrics recompute without re-paying for APIs. Where a paid run was unavoidable (Agent 1 web search), it was executed once and cached. Each `scripts/evaluate_agentN.py` is standalone and re-runnable via the project venv with `PYTHONUTF8=1`.

**Ground-truth strategies (per task):**
- *Retrieval (A1):* relevance labels by judge; **seed-based / known-item recall** (curated `gold_companies`) — reported as a lower bound.
- *Classification (A2):* **curated, class-balanced** gold set; judge re-labels it to report **label reliability** (Cohen's κ between curated gold and judge = **1.000**).
- *Extraction (A3):* contact decision-maker status + signal groundedness judged; email validity mechanical.
- *NLG (A4):* faithfulness + Likert quality judged; diversity + constraint adherence mechanical; reply-intent vs. an authored labelled set.
- *Summarization (A5):* **authored synthetic metric fixtures** (the DB has no sent-campaign data); each carries a computable ground truth (best subject/persona) and an authored reference summary.

---

## 3. Agent 1 — Collector (Information Retrieval)

**Metrics:** Precision@k, Recall, F1, MAP (Manning, Raghavan & Schütze, *Introduction to Information Retrieval*, 2008). Evaluated as a **generalization benchmark** over 6 diverse ICP fixtures (target_type vendor/end_client/mixed × geographies × industries); metrics are macro-averaged.

| Metric | Value |
|--------|-------|
| Precision (overall) | 0.284 |
| Precision@5 / @10 | 0.367 / 0.317 |
| Recall (seed-based, lower bound) | 0.131 |
| F1 | 0.132 |
| **MAP** | **0.372** |

**Per-campaign (n=6):**

| Campaign (ICP) | Ret | Rel | Prec | Recall | AP |
|---|--:|--:|--:|--:|--:|
| vendor · core-banking (EU) | 40 | 13 | 0.325 | 0.143 | 0.461 |
| vendor · CRM-SaaS (FR) | 30 | 7 | 0.233 | 0.143 | 0.441 |
| mixed · cybersecurity (US) | 33 | 11 | 0.333 | 0.167 | 0.498 |
| end_client · manufacturing (DE) | 36 | 5 | 0.139 | 0.333 | 0.176 |
| end_client · retail (FR) | 24 | 1 | 0.042 | 0.000 | 0.048 |
| mixed · data-platform (UK) | 38 | 24 | 0.632 | 0.000 | 0.606 |

**Findings.** Moderate precision with **high variance** (std ≈ 0.19; 0.04 → 0.63): quality depends strongly on the ICP. MAP (0.37) > Precision (0.28) means relevant companies are ranked near the top. **Weakest on end-client ICPs** — the strongest, citable weakness.

**Limitations.** Recall is a strict lower bound (the agent surfaces a long tail of valid companies beyond the famous seeds); the judge shows mild leniency on borderline directories.

---

## 4. Agent 2 — Classifier (Multi-class)

**Metrics:** Accuracy, Macro Precision/Recall/F1, Cohen's κ (Cohen, 1960), MAE + Spearman ρ on the ordinal `icp_score`; computed with scikit-learn. **Scope:** the integrator business model (Agent 2's design target). **Gold:** a curated, class-balanced set of 35 real companies. **Label reliability:** κ(curated gold, independent judge) = **1.000**.

| Metric | Value |
|--------|-------|
| Accuracy | 0.771 |
| Macro Precision / Recall / F1 | 0.619 / 0.675 / 0.642 |
| **Cohen's κ** | **0.687** (*substantial*, Landis & Koch) |
| `icp_score` MAE / Spearman ρ | 1.8 (1–10) / 0.0 |

**Per-class F1:** lead **0.87** · competitor **0.86** · noise **0.84** · **partner 0.00**.

**Findings.** Strong on three of four classes; **the `partner` class fails completely (F1 = 0)** — all 5 partners were scattered into lead/competitor/noise. Because the independent judge agreed with the curated partner labels, this is a genuine model weakness, not bad gold.

**Limitations.** Agent 2's decision tree is hard-wired for the *integrator → software-vendor* model; product-vendor and end-client ICPs are out of scope and were excluded. `icp_score` rank-correlation is uninformative at n=10.

---

## 5. Agent 3 — Contact Enricher (Information Extraction)

**Metrics:** contact precision (decision-maker, judged) + coverage; email validity (syntax via `email_validator` + MX/A via `dnspython`); signal faithfulness (judged groundedness). **Scope:** fallback paths (Hunter + Apify at quota → Tavily discovery + pattern-generation + Abstract/SMTP validation) on 6 lead/partner companies.

| Metric | Value |
|--------|-------|
| **Contact precision** (decision-maker) | 1.000 (18/18) |
| Contacts / company · coverage | 3.0 · 100% have ≥1 contact + email |
| **Email validity rate** (syntax + MX) | 1.000 (18/18; 15 Abstract-verified) |
| **Signal faithfulness** (grounded) | 0.836 (122 claims) |
| Source coverage (Tavily fallback) | 100% |

**Findings.** Even with the paid APIs exhausted, the fallback chain is fully functional: 3 real decision-makers per company, deliverable emails, ~84% of extracted signals grounded.

**Limitations.** **Recall is not reported** — the full set of a company's decision-makers is unknowable without manual enumeration (open-gold). **Sample bias:** the 6 firms are large and well-known (easy discovery); obscure SMEs would score lower. Email validity is a deliverability **upper bound** (true mailbox existence needs SMTP RCPT, port 25 blocked).

---

## 6. Agent 4 — Copywriter (NLG + reply classification)

**Metrics.** *Outbound:* faithfulness (judged groundedness), diversity (Distinct-2 — Li et al., 2016; Self-BLEU — Zhu et al., 2018), quality via LLM-judge Likert (G-Eval), mechanical constraint adherence. *Reply:* intent accuracy + Macro-F1 on 11 authored labelled replies.

**A. Outbound sequences (n=6, 18 emails)**

| Metric | Value |
|--------|-------|
| **Faithfulness** (grounded emails) | 0.778 (14/18) |
| Diversity — Distinct-2 (↑) / Self-BLEU (↓) | 0.948 / 0.177 |
| Quality — personalization / relevance / fluency / cta (1–5) | 4.17 / 5.0 / 4.83 / 4.0 |
| **Quality — overall** | **4.5 / 5** |
| Constraint adherence | 1.000 (18/18, zero violations) |

**B. Reply-intent classification (n=11):** Accuracy **0.818**, Macro-F1 **0.778**.

**Findings.** Excellent diversity (the "signal-rotation / no-repeat" design works), high quality, and perfect rule adherence (word caps, no banned openers/spam, subjects present). **Faithfulness 0.78 is the citable weakness** — 4 of 6 sequences had exactly one email (of 3) that invented a specific fact despite the "never invent facts" rule (~22% email-level hallucination). Both reply misses were borderline adjacent intents.

**Limitations.** Likert quality and faithfulness are single-judge; a human panel would strengthen them. Reply set is small and authored.

---

## 7. Agent 5 — Analyzer (Summarization + structured generation)

**Metrics:** JSON schema validity rate (well-formedness); field exact-match accuracy for `best_subject`/`best_persona` (computable ground truth); faithfulness (judged groundedness of insights); ROUGE-L (Lin, 2004, LCS-F1) vs. an authored reference; usefulness Likert. **Input:** 3 authored synthetic metric fixtures × 3 reps (no sent-campaign data exists in the DB).

| Metric | Value |
|--------|-------|
| **JSON schema validity rate** | 1.000 |
| best_subject / best_persona exact-match accuracy | 1.000 / 1.000 |
| **Faithfulness** (insights grounded) | 0.788 (26/33) |
| ROUGE-L (vs reference) | 0.275 |
| Usefulness Likert (1–5) | 4.44 |

**Findings.** Perfect structured-generation discipline (always valid JSON, always the correct verbatim subject and highest-reply persona). Faithfulness 0.79 — ~21% of insights mildly over-reach (e.g. "below the industry average", a comparison absent from the data). ROUGE-L 0.28 reflects abstractive rather than extractive phrasing.

**Limitations.** Synthetic input (documented); faithfulness scored on insights only (recommendations are prescriptive advice, scored by usefulness instead); ROUGE-L against a single authored reference.

---

## 8. Cross-cutting limitations (threats to validity)

1. **LLM-as-a-judge** is the reference for subjective metrics. Mitigated by using an independent model/provider and, for Agent 2, reporting gold-vs-judge reliability (κ = 1.0). It is not a human panel.
2. **Open-gold recall** (Agents 1, 3): true recall is unknowable without manual enumeration; reported figures are lower bounds.
3. **Sample sizes** are modest (PFE-scale): 6 ICPs (A1), 35 companies (A2), 6 companies (A3), 6 sequences + 11 replies (A4), 9 runs (A5).
4. **Sample/scope bias:** A3 uses well-known firms (easy mode); A2 is restricted to its in-scope integrator model; A5 uses synthetic inputs.
5. **Email deliverability** is an upper bound (no SMTP RCPT probing).

---

## 9. Reproducing the evaluation

```bash
# project venv; UTF-8 needed on Windows
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 ./venv/Scripts/python.exe scripts/evaluate_agent1.py
#                                                                         ...agent2.py ... agent5.py
```
Each script writes `scripts/eval_outputs_agentN/report_agentN.md` and `metrics_agentN.json`. Flags: `--fresh-*` to bypass caches; `--limit` / `--cap` / `--reps` to control sample size.

---

## 10. References

- Manning, Raghavan & Schütze (2008). *Introduction to Information Retrieval.* Cambridge UP. — Precision@k, Recall, F1, MAP.
- Cohen, J. (1960). *A Coefficient of Agreement for Nominal Scales.* — Cohen's κ.
- Landis & Koch (1977). *The Measurement of Observer Agreement for Categorical Data.* — κ interpretation.
- Lin, C-Y. (2004). *ROUGE: A Package for Automatic Evaluation of Summaries.* — ROUGE-L.
- Li et al. (2016). *A Diversity-Promoting Objective Function for Neural Conversation Models.* — Distinct-n.
- Zhu et al. (2018). *Texygen.* — Self-BLEU.
- Zheng et al. (2023). *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena.* — LLM-as-a-judge.
- Liu et al. (2023). *G-Eval: NLG Evaluation using GPT-4 with Better Human Alignment.* — LLM-judge Likert.
- Pedregosa et al. (2011). *scikit-learn.* — classification metrics implementation.
