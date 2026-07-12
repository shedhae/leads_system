# Agent 2 (Scraper / Classifier) — Evaluation Report

_Generated: 2026-06-06 05:14:26_  •  _Judge: `groq/llama-3.3-70b-versatile`_  •  _n = 35 companies_

**Scope:** integrator business model.  **Gold:** curated class-balanced set.  
**Task:** 4-class classification (lead/competitor/partner/noise) + `icp_score`.

**Label reliability** — Cohen's κ(curated gold, independent judge) = **1.000** (substantial agreement — validates the gold labels).

## Headline metrics  (Agent 2 vs curated gold)

| Metric | Value |
|--------|-------|
| Accuracy | 0.771 |
| Macro Precision | 0.619 |
| Macro Recall | 0.675 |
| **Macro F1** | **0.642** |
| **Cohen's κ** | **0.687** |

## Per-class  (Agent 2 vs curated gold)

| Class | Precision | Recall | F1 | Support |
|-------|-----------|--------|----|---------|
| lead | 0.769 | 1.000 | 0.870 | 10 |
| competitor | 0.818 | 0.900 | 0.857 | 10 |
| partner | 0.000 | 0.000 | 0.000 | 5 |
| noise | 0.889 | 0.800 | 0.842 | 10 |

## Confusion matrix  (rows = curated gold, cols = Agent 2 prediction)

| gold \\ pred | lead | competitor | partner | noise | unknown |
|---|---|---|---|---|---|
| **lead** | 10 | 0 | 0 | 0 | 0 |
| **competitor** | 0 | 9 | 0 | 0 | 1 |
| **partner** | 2 | 2 | 0 | 1 | 0 |
| **noise** | 1 | 0 | 0 | 8 | 1 |
| **unknown** | 0 | 0 | 0 | 0 | 0 |

## `icp_score` agreement (Agent 2 vs judge, dual-lead companies)

- pairs: 10
- MAE: 1.8 (1..10 scale)
- Spearman ρ: 0.0

## Per-company detail

| Company | curated gold | Agent 2 | judge | icp(A2/judge) | ok |
|---------|--------------|---------|-------|---------------|----|
| Temenos | lead | lead | lead | 9/7 | ✓ |
| Mambu | lead | lead | lead | 8/7 | ✓ |
| Backbase | lead | lead | lead | 8/7 | ✓ |
| Pipedrive | lead | lead | lead | 6/7 | ✓ |
| Creatio | lead | lead | lead | 7/10 | ✓ |
| Snowflake | lead | lead | lead | 9/10 | ✓ |
| Databricks | lead | lead | lead | 9/10 | ✓ |
| CrowdStrike | lead | lead | lead | 7/10 | ✓ |
| SentinelOne | lead | lead | lead | 7/10 | ✓ |
| UiPath | lead | lead | lead | 8/10 | ✓ |
| Capgemini | competitor | competitor | competitor | 0/0 | ✓ |
| Accenture | competitor | competitor | competitor | 0/0 | ✓ |
| Sopra Steria | competitor | competitor | competitor | 0/0 | ✓ |
| Avanade | competitor | competitor | competitor | 0/0 | ✓ |
| Atos | competitor | competitor | competitor | 0/0 | ✓ |
| Alten | competitor | unknown | competitor | 0/0 | ✗ |
| Devoteam | competitor | competitor | competitor | 0/0 | ✓ |
| Infosys | competitor | competitor | competitor | 0/0 | ✓ |
| Wipro | competitor | competitor | competitor | 0/0 | ✓ |
| Talan | competitor | competitor | competitor | 0/0 | ✓ |
| SoftwareOne | partner | lead | partner | 7/0 | ✗ |
| Insight Enterprises | partner | competitor | partner | 0/0 | ✗ |
| Computacenter | partner | competitor | partner | 0/0 | ✗ |
| Crayon | partner | noise | partner | 0/0 | ✗ |
| Rackspace | partner | lead | partner | 7/0 | ✗ |
| TechCrunch | noise | noise | noise | 0/0 | ✓ |
| Appvizer | noise | noise | noise | 0/0 | ✓ |
| Clutch | noise | noise | noise | 0/0 | ✓ |
| G2 | noise | unknown | noise | 0/0 | ✗ |
| Numeum | noise | noise | noise | 0/0 | ✓ |
| BNP Paribas | noise | noise | noise | 0/0 | ✓ |
| Carrefour | noise | noise | noise | 0/0 | ✓ |
| Siemens | noise | lead | noise | 7/0 | ✗ |
| Gartner | noise | noise | noise | 0/0 | ✓ |
| Wikipedia | noise | noise | noise | 0/0 | ✓ |