# Agent 4 (Copywriter) — Evaluation Report

_Generated: 2026-06-06 06:14:07_  •  _Judge: `groq/llama-3.3-70b-versatile`_

## A. Outbound sequences (n = 6)

| Metric | Value |
|--------|-------|
| **Faithfulness** (grounded emails) | **0.778** (18 emails) |
| Diversity — Distinct-2 (↑) | 0.948 |
| Diversity — Self-BLEU (↓) | 0.177 |
| Quality — personalization (1-5) | 4.167 |
| Quality — relevance (1-5) | 5.000 |
| Quality — fluency (1-5) | 4.833 |
| Quality — cta (1-5) | 4.000 |
| **Quality — overall (1-5)** | **4.500** |
| Constraint adherence | 1.000 (18/18 emails) |

_Constraint violations_: `{'word_cap': 0, 'banned_opener': 0, 'spam_word': 0, 'empty_subject': 0}`

_Diversity is computed across the 3 emails of each sequence (signal rotation). Distinct-2 higher = less repetition; Self-BLEU lower = more diverse._

## B. Reply intent classification (n = 11)

| Metric | Value |
|--------|-------|
| **Accuracy** | **0.818** |
| Macro F1 | 0.778 |

Confusion (rows = gold, cols = predicted): interested, meeting_booked, need_more_info, not_interested, objection, other, out_of_office, question, wrong_person

| gold \\ pred | interested | meeting_booked | need_more_info | not_interested | objection | other | out_of_office | question | wrong_person |
|---|---|---|---|---|---|---|---|---|---|
| **interested** | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| **meeting_booked** | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| **need_more_info** | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| **not_interested** | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| **objection** | 0 | 0 | 0 | 1 | 1 | 0 | 0 | 0 | 0 |
| **other** | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| **out_of_office** | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| **question** | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| **wrong_person** | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |

Per-reply: interested→interested; meeting_booked→meeting_booked; objection→objection; question→question; not_interested→not_interested; need_more_info→need_more_info; out_of_office→out_of_office; wrong_person→wrong_person; other→question; interested→interested; objection→not_interested
