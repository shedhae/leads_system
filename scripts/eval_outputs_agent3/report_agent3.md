# Agent 3 (Contact Enricher) — Evaluation Report

_Generated: 2026-06-06 05:51:40_  •  _Judge: `groq/llama-3.3-70b-versatile`_  •  _n = 6 companies_

**Scope:** fallback paths (Hunter/Apify at quota → Tavily discovery + pattern-gen + Abstract).

## Headline metrics

| Metric | Value |
|--------|-------|
| Contact precision (decision-maker) | 1.000 (18 judged) |
| **Email validity rate** (syntax + MX) | **1.000** (18/18) |
| **Signal faithfulness** (grounded) | **0.836** (122 claims) |

## Contact discovery

| Metric | Value |
|--------|-------|
| Total contacts | 18 |
| Avg contacts / company | 3.0 |
| Coverage: ≥1 contact | 1.000 |
| Coverage: ≥1 email | 1.000 |
| Precision (decision-maker) | 1.000 |

_Recall is not reported: the full set of a company's decision-makers is unknowable without manual enumeration (open-gold limitation)._

## Email validity

- Produced: 18  |  Valid (syntax + MX/A): 18  |  Rate: 1.000
- Agent 3 email_status distribution: `{'generated': 3, 'verified': 15}`

_Pattern-generated emails: validity = syntactic + domain delivery path. True mailbox existence needs SMTP RCPT (port 25 blocked here) so this is a deliverability upper bound._

## Signal extraction faithfulness

- Faithfulness (grounded / total): 0.836 over 122 claims
- Source coverage (companies with usable news): 1.000 (6/6)

## Per-company detail

| Company | source | contacts | emails | signals(grounded/total) |
|---------|--------|----------|--------|-------------------------|
| Temenos | tavily | 3 | 3 | 17/22 |
| Mambu | tavily | 3 | 3 | 15/21 |
| Backbase | tavily | 3 | 3 | 19/21 |
| CrowdStrike | tavily | 3 | 3 | 16/19 |
| Snowflake | tavily | 3 | 3 | 22/22 |
| SoftwareOne | tavily | 3 | 3 | 13/17 |