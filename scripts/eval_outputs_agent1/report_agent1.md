# Agent 1 (Collector) — Evaluation Report

_Generated: 2026-06-06 04:24:39_  •  _Judge model: `groq/llama-3.3-70b-versatile`_

**Task:** Information Retrieval (company discovery).  **Metrics:** Precision@k, Recall, F1, MAP (Manning et al., 2008).

- Relevance labels: LLM-as-a-judge (Grok, independent of Agent 1's Qwen model).
- Recall: seed-based / known-item (curated `gold_companies`), a lower bound.

## Aggregate (macro-averaged over campaigns)

| Metric | Value |
|--------|-------|
| Precision (overall) | 0.284 |
| Precision@5 | 0.367 |
| Precision@10 | 0.317 |
| Recall (seed-based) | 0.131 |
| F1-score | 0.132 |
| **MAP** | **0.372** |

## Per-campaign

| Campaign | Returned | Relevant | Precision | P@5 | P@10 | Recall | F1 | AP |
|---|---|---|---|---|---|---|---|---|
| vendor_core_banking_eu | 40 | 13 | 0.325 | 0.600 | 0.300 | 0.143 (1/7) | 0.199 | 0.461 |
| vendor_crm_saas_france | 30 | 7 | 0.233 | 0.200 | 0.400 | 0.143 (1/7) | 0.177 | 0.441 |
| mixed_cybersecurity_us | 33 | 11 | 0.333 | 0.400 | 0.600 | 0.167 (1/6) | 0.222 | 0.498 |
| endclient_manufacturing_germany | 36 | 5 | 0.139 | 0.200 | 0.100 | 0.333 (2/6) | 0.196 | 0.176 |
| endclient_retail_france | 24 | 1 | 0.042 | 0.000 | 0.000 | 0.000 (0/6) | 0.000 | 0.048 |
| mixed_data_platform_uk | 38 | 24 | 0.632 | 0.800 | 0.500 | 0.000 (0/6) | 0.000 | 0.606 |

## Recall detail (gold companies)

**vendor_core_banking_eu** — found: Tuum  | missed: Temenos, Finastra, Mambu, Thought Machine, Backbase, Sopra Banking Software
**vendor_crm_saas_france** — found: Sellsy  | missed: Brevo, Axonaut, noCRM.io, Divalto, Eudonet, Karlia
**mixed_cybersecurity_us** — found: CrowdStrike  | missed: Palo Alto Networks, SentinelOne, Rapid7, Fortinet, Zscaler
**endclient_manufacturing_germany** — found: Siemens, Robert Bosch  | missed: BASF, ThyssenKrupp, Continental, Henkel
**endclient_retail_france** — found: —  | missed: Carrefour, Decathlon, Fnac Darty, Leroy Merlin, Auchan, Sephora
**mixed_data_platform_uk** — found: —  | missed: Matillion, Quantexa, Peak, Featurespace, Causaly, Seldon