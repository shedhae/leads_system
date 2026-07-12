# Lead Engagement System — Agent Pipeline Analysis

> A LangGraph multi-agent pipeline that turns a single **launched campaign** into
> validated, human-approved, automatically-sent cold-email sequences — and closes
> the loop by learning from past campaign performance.

---

## 1. System Overview

The system is a **5-agent pipeline** orchestrated by LangGraph (`core/workflow.py`),
triggered when an admin launches a campaign (`POST /campaigns/{id}/launch`). It runs
as a FastAPI background task via `core/orchestrator.run_pipeline()`.

A separate **runtime layer** (`services/sequence_sender2.py`, Celery + SMTP/IMAP)
handles the actual *sending* of sequences and the *reply* loop — this is decoupled
from the generation pipeline and driven by admin approval.

| Agent | Name | Core job | LLM? |
|-------|------|----------|------|
| **Agent 5** (pre-launch) | Analyzer | Refresh metrics + global insights *before* generation | ✅ |
| **Agent 1** | Collector | Discover candidate companies from the campaign ICP | ✅ |
| **Agent 2** | Scraper / Classifier | Scrape sites + classify lead/competitor/partner/noise | ✅ |
| **Agent 3** | Contact Enricher | Find contacts + extract personalization signals | ✅ |
| **Agent 4** | Copywriter | Generate 3-email sequences + reply responses | ✅ |
| **Agent 5** (post-send) | Analyzer | Aggregate performance metrics, feed back to Agent 4 | ✅ |

The shared data carrier between agents is **`GraphState`** (`core/state.py`), a
`TypedDict` that each node reads from and merges partial updates back into.

---

## 2. Per-Agent Detailed Description

### Agent 5 — Analyzer (Pre-Launch Node) — *entry point*
**File:** `agents/agent5_analyzer.py` → `agent5_pre_launch_node`

- **Role:** Runs *first*, once per launch. It is the **feedback loop's read side**.
  Before any new sequences are written, it (1) recomputes metrics for all
  previously-launched campaigns, and (2) regenerates a **global insights packet**
  (best subject, best persona, recommendations, known problems) so Agent 4 writes
  better copy than last time. No-op on the very first campaign.
- **Interacts with:**
  - `services/metrics_service` — `refresh_launched_campaign_metrics()`
  - DB tables: `campaign_metrics`, `campaign_insights`
  - LLM (Qwen via OpenRouter) — summarizes metrics into a strict-JSON insight
  - `db/Crud/campaign_insights` — persists the global insight
- **Output:** Side effect only — persists a **global `campaign_insights` row**
  (`id_campaign = NULL`). Returns `state` unchanged. Consumed later by Agent 4
  through `get_latest_feedback()`.

---

### Agent 1 — Campaign Collector
**File:** `agents/agent1_collector.py` → `agent1_node` / `CollectorAgent`

- **Role:** Reads one **launched** campaign from the DB and discovers a list of
  candidate companies that match its ICP. Three internal phases:
  - **Phase 0 (LLM):** Translates `service + ICP` into *search intelligence* —
    detects `target_type` (`end_client` / `vendor` / `mixed`), generates 15–25
    search queries split into **Track A** (direct) and **Track B** (directories).
    Has a pure-Python fallback if the LLM fails.
  - **Phase 2:** Web search via `search_service` tools (`search_companies`,
    `extract_companies_from_page`).
  - **Phase 3:** Homepage scraping (`scrape_homepage`) + pre-filter + dedup
    (drops media/directories/associations, dedupes by domain & normalized name).
- **Interacts with:**
  - `db/Crud/campaign` — `get_campaign`, `list_campaigns`
  - `services/search_service` — search & extraction tools (Tavily-backed)
  - LLM (Qwen / Grok / Ollama fallback chain)
  - `core/state` — `campaign_to_state`, `company_to_state`
- **Output (into `GraphState`):**
  `campaigns`, **`companies`** (`list[CompanyState]`: name, domain, website,
  industry, description, linkedin_url, country, campaign_id, service),
  `campaign_runs`, `total_companies_collected`, `next_agent="agent2_scraper"`.
  **No DB writes** — pure state producer.

---

### Agent 2 — Scraper & Classifier
**File:** `agents/agent2_scarper.py` → `agent2_node` / `ScraperAgent`

- **Role:** Deep-scrapes each company's website and **classifies it relative to
  what we sell** (not by industry). Decision tree, in order:
  **competitor → lead → partner → noise**. Leads get an `icp_score` (1–10).
  The classification is *product-driven*: it first derives "who we are" from
  `service`, then asks "could this company buy / compete with / partner with us?".
- **Security:** Scraped text is **untrusted** — wrapped in
  `<untrusted_scraped_text>` tags and sanitized (`sanitize_for_prompt`) to defend
  against prompt injection planted on third-party sites (OWASP LLM01).
- **Interacts with:**
  - `services/scrape1_service` — `scrape_full_profile`, `scrape_light`
  - `services/security` — `sanitize_for_prompt`, `LONG_FIELD_MAX_LEN`
  - LLM (batch of 5 companies per call)
  - Input: `state["companies"]` + `state["campaigns"][0]` (service + icp)
- **Output (into `GraphState`):**
  **`classified_companies`** — each `CompanyState` enriched with
  `classification`, `icp_score`, `confidence`, `company_type`, `reasoning`,
  `suggested_angle`. `next_agent="agent3"`. (Caps at 8 companies per run.)

---

### Agent 3 — Contact Enricher
**File:** `agents/agent3_contact_enricher.py` → `agent3_node`

- **Role:** For every **lead** or **partner** only, it (a) finds the company
  LinkedIn URL, (b) gathers recent activity (Apify LinkedIn posts → Tavily news
  fallback), (c) **LLM-extracts personalization signals**, and (d) discovers up to
  3 decision-maker contacts and resolves their emails through a waterfall:
  **Hunter → Apify LinkedIn → pattern generation → Abstract/SMTP validation**.
  This is the only generation agent that **persists to the DB**.
- **Interacts with:**
  - `services/linkedin_service` — `find_company_linkedin`, `scrape_linkedin_posts` (Apify)
  - `services/contact_service` — discovery, Hunter, pattern-gen, validation, scoring
  - Tavily (news fallback + contact discovery)
  - LLM — signal extraction (recent_signals, pain_points, email_angles, best_hook…)
  - `db/Crud/company` + `db/Crud/contact` — **writes companies + contacts** (status `pending`)
- **Output (into `GraphState`):**
  **`enriched_companies`** — each lead/partner now carries `personalization`
  (`PersonalizationState`) and `contacts` (`list[ContactState]`). Non-lead/partner
  companies pass through unchanged. `next_agent="agent4"`.

---

### Agent 4 — Copywriter (Orchestrator)
**File:** `agents/agent4_copywriter.py` → `agent4_node` / `run_email_generation`

- **Role:** Two distinct jobs:
  1. **Sequence generation** — for each contact, generates a personalized
     **3-email sequence** (Initial → Follow-up @+3d → Breakup @+7d). It uses:
     - **Role profiles** (a CTO email ≠ a CEO email)
     - **Signal rotation** (each email uses *different* signals — no repeats)
     - **Agent 5 feedback** ("proven strategies" block) injected into the prompt
     - Fallbacks when personalization or contacts are missing.
     Each sequence is quality-scored (`assess_email_quality`) and persisted as a
     **`draft`** sequence with `pending` emails.
  2. **Reply response generation** — `generate_reply_response()` is called by the
     runtime layer when a prospect replies; it detects **intent** and drafts a
     short reply. Inbound text is sanitized and wrapped in `<untrusted_reply>`.
- **Interacts with:**
  - LLM (Qwen) — generation + reply drafting
  - `services/mail_service` — `assess_email_quality`, `check_contact_eligible`
  - `agents/agent5_analyzer.get_latest_feedback` — **closes the feedback loop**
  - `services/security` — input sanitization
  - `db/Crud/{sequence,email,campaign,contact}` — persists sequences/emails;
    marks campaign `completed`
- **Output (into `GraphState`):** `sequences` (per-contact result + stats).
  **DB side effect:** `sequences` (status `draft`) + `emails` (status `pending`).
  `next_agent="end"`.

---

## 3. Runtime / Sending Layer (post-generation)

> Not part of the LangGraph generation pipeline — driven by **admin approval** and
> **Celery**. File: `services/sequence_sender2.py`.

**Send path (human-in-the-loop):**
```
draft ──POST /sequences/{id}/validate──> validated
      ──POST /sequences/{id}/start──> active   (schedules Celery ETA tasks)
              └─ send_email_task → SMTP send (delay_days spacing, scrubbed at boundary)
```

**Reply loop:**
```
poll_imap_replies (Celery beat, every IMAP_POLL_INTERVAL)
   └─ process_reply (7-step pipeline)
        1-5 handle_imap_reply: match In-Reply-To → save reply, interrupt sequence,
            cancel pending emails, advance contact status
        6   Agent 4 generate_reply_response()  (intent + draft)
        7   persist response email as AWAITING_APPROVAL (or REJECTED if scrubbed)
   admin: POST /replies/{id}/approve → send_response_email_task → SMTP
```

Every outbound byte passes `scrub_outbound_email` (OWASP LLM05/LLM06 — fail-closed
on leaked credentials/system prompt, human approval gate).

---

## 4. Full Pipeline — Mermaid Graph

```mermaid
flowchart TD
    A["Admin: POST /campaigns/{id}/launch"] --> ORCH["core.orchestrator.run_pipeline()"]
    ORCH --> WF["LangGraph workflow_app"]

    subgraph GEN["Generation Pipeline (LangGraph)"]
        A5pre["Agent 5 — Pre-Launch<br/>refresh metrics + global insights"]
        A1["Agent 1 — Collector<br/>ICP → search → companies"]
        A2["Agent 2 — Scraper/Classifier<br/>lead / competitor / partner / noise"]
        A3["Agent 3 — Contact Enricher<br/>signals + contacts (DB write)"]
        A4["Agent 4 — Copywriter<br/>3-email sequences (draft)"]

        A5pre --> A1
        A1 -->|companies?| A2
        A1 -.->|empty/error| EN([END])
        A2 -->|classified?| A3
        A2 -.->|empty/error| EN
        A3 -->|enriched?| A4
        A3 -.->|empty/error| EN
        A4 --> EN
    end

    WF --> A5pre

    A4 -. "draft sequences + pending emails" .-> DB[("Database")]
    A3 -. "companies + contacts" .-> DB

    subgraph RUNTIME["Runtime Layer (Celery + SMTP/IMAP)"]
        VAL["Admin validate → start"]
        SEND["send_email_task (SMTP)"]
        POLL["poll_imap_replies (beat)"]
        PROC["process_reply (7 steps)"]
        RGEN["Agent 4 generate_reply_response()"]
        APPR["Admin approve → send_response_email_task"]

        VAL --> SEND
        POLL --> PROC --> RGEN --> APPR
    end

    DB --> VAL
    SEND --> PROSPECT(["Prospect inbox"])
    PROSPECT -->|reply| POLL
    APPR --> PROSPECT

    SEND -. "metrics" .-> A5fb["Agent 5 — insights<br/>(feedback loop)"]
    A5fb -. "proven strategies" .-> A4
```

---

## 5. Full Pipeline — ASCII Graph

```
                 ┌───────────────────────────────────────────────┐
                 │  Admin: POST /campaigns/{id}/launch            │
                 └───────────────────────┬───────────────────────┘
                                         │ background task
                                         ▼
                          core.orchestrator.run_pipeline()
                                         │
                                         ▼  LangGraph workflow_app
   ╔═════════════════════════════ GENERATION PIPELINE ═══════════════════════════╗
   ║                                                                             ║
   ║   ┌────────────────────────┐   feedback (proven strategies)                ║
   ║   │ AGENT 5  (pre-launch)  │◀───────────────────────────────┐              ║
   ║   │ refresh metrics +      │                                 │              ║
   ║   │ global insights        │                                 │              ║
   ║   └───────────┬────────────┘                                 │              ║
   ║               ▼                                               │              ║
   ║   ┌────────────────────────┐  companies                      │              ║
   ║   │ AGENT 1  Collector     │──────────────┐  (empty → END)   │              ║
   ║   │ ICP→search→companies   │              ▼                  │              ║
   ║   └────────────────────────┘   ┌────────────────────────┐    │              ║
   ║                                 │ AGENT 2  Classifier    │    │              ║
   ║                                 │ lead/competitor/       │    │              ║
   ║                                 │ partner/noise          │    │              ║
   ║                                 └───────────┬────────────┘    │              ║
   ║                            classified_companies (empty → END) │              ║
   ║                                             ▼                 │              ║
   ║                                 ┌────────────────────────┐    │              ║
   ║                                 │ AGENT 3  Enricher      │    │              ║
   ║                                 │ signals + contacts ────┼──► DB             ║
   ║                                 └───────────┬────────────┘    │              ║
   ║                             enriched_companies (empty → END)  │              ║
   ║                                             ▼                 │              ║
   ║                                 ┌────────────────────────┐    │              ║
   ║                                 │ AGENT 4  Copywriter    │────┘  reads       ║
   ║                                 │ 3-email sequences      │       feedback    ║
   ║                                 │ (draft) ───────────────┼──► DB             ║
   ║                                 └───────────┬────────────┘                   ║
   ║                                             ▼                                ║
   ║                                           [END]                              ║
   ╚═════════════════════════════════════════════════════════════════════════════╝
                                         │ draft sequences + pending emails
                                         ▼
   ╔═════════════════════════ RUNTIME LAYER (Celery + SMTP/IMAP) ═════════════════╗
   ║  Admin validate → start ─► send_email_task ──SMTP──► Prospect inbox          ║
   ║                                                          │ reply             ║
   ║  poll_imap_replies (beat) ◄──────────────────────────────┘                  ║
   ║        └─► process_reply (7 steps) ─► Agent 4 generate_reply_response()      ║
   ║                  └─► response email AWAITING_APPROVAL                        ║
   ║                          └─► Admin approve ─► send_response_email_task ─SMTP─►║
   ║  sent emails ─► metrics ─► Agent 5 insights ─► (feeds next campaign's A4)    ║
   ╚═════════════════════════════════════════════════════════════════════════════╝
```

---

## 6. Data Flow Summary (state keys)

| Step | Produces in `GraphState` | Consumed by |
|------|--------------------------|-------------|
| Agent 5 pre | *(side effect: `campaign_insights`)* | Agent 4 |
| Agent 1 | `companies`, `campaigns` | Agent 2 |
| Agent 2 | `classified_companies` | Agent 3 |
| Agent 3 | `enriched_companies` (+ DB: companies, contacts) | Agent 4 |
| Agent 4 | `sequences` (+ DB: sequences=draft, emails=pending) | Runtime layer |
| Runtime  | sent emails, replies, response emails | Agent 5 (metrics) |

**The feedback loop:** Agent 4 (sent) → metrics → Agent 5 (insights) →
Agent 4 (next campaign). This makes the system *self-improving* across campaigns.
