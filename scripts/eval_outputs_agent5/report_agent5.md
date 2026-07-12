# Agent 5 (Analyzer) — Evaluation Report

_Generated: 2026-06-06 06:37:03_  •  _Judge: `groq/llama-3.3-70b-versatile`_  •  _runs = 9 (synthetic metric fixtures)_

**Task:** metrics → strict-JSON insight summarization.  **Input:** authored synthetic campaign metrics (no live sent-campaign data).

## Headline metrics

| Metric | Value |
|--------|-------|
| **JSON schema validity rate** | **1.000** |
| — parse rate | 1.000 |
| — persona-whitelist rate | 1.000 |
| best_subject exact-match accuracy | 1.000 |
| best_persona exact-match accuracy | 1.000 |
| **Faithfulness** (grounded statements) | **0.788** (33 statements) |
| **ROUGE-L** (vs reference) | **0.275** |
| Usefulness Likert (1-5) | 4.444 |

## Per-run detail

| Fixture | rep | parsed | schema | best_subject ok | best_persona ok |
|---------|-----|--------|--------|-----------------|-----------------|
| low_engagement | 1 | ✓ | ✓ | ✓ | ✓ |
| low_engagement | 2 | ✓ | ✓ | ✓ | ✓ |
| low_engagement | 3 | ✓ | ✓ | ✓ | ✓ |
| healthy_csuite | 1 | ✓ | ✓ | ✓ | ✓ |
| healthy_csuite | 2 | ✓ | ✓ | ✓ | ✓ |
| healthy_csuite | 3 | ✓ | ✓ | ✓ | ✓ |
| persona_imbalance_weak_subjects | 1 | ✓ | ✓ | ✓ | ✓ |
| persona_imbalance_weak_subjects | 2 | ✓ | ✓ | ✓ | ✓ |
| persona_imbalance_weak_subjects | 3 | ✓ | ✓ | ✓ | ✓ |