# CHAPTER II: REQUIREMENTS ANALYSIS AND SPECIFICATION

---

## 1. Introduction

Requirements analysis constitutes a foundational phase in the software engineering lifecycle. Its primary objective is to systematically identify, structure, and validate what a system must do — and how well it must do it — before any design or implementation decision is made. A rigorous requirements specification serves as a contractual reference between stakeholders and developers, reducing ambiguity, preventing scope creep, and establishing measurable criteria for system acceptance.

This chapter presents the requirements analysis and specification for the **Lead Engagement System (LES)** — an intelligent, AI-driven platform designed to automate B2B outreach campaigns. The system orchestrates a multi-agent pipeline capable of autonomously discovering prospect companies, classifying them against a predefined Ideal Customer Profile (ICP), enriching contact information, generating personalized email sequences, and tracking post-send engagement metrics.

The analysis presented here was conducted through a structured process that encompasses: the selection of an agile development methodology, the identification of all actors interacting with the system, and the elicitation of both functional and non-functional requirements derived from the system's operational context.

---

## 2. Adopted Methodology: Scrum

### 2.1 Rationale for Agile Adoption

Given the inherently iterative and exploratory nature of AI-powered systems — where the behavior of individual components (LLM agents, scrapers, external APIs) is difficult to fully predict at the outset — a traditional waterfall approach would be ill-suited. Requirements and technical constraints frequently emerge only during implementation; for instance, the reliability of a scraping pipeline is only verifiable against live platforms.

The **Scrum** framework was therefore selected as the guiding methodology for this project. Scrum is an empirical, lightweight agile framework built on the three pillars of *transparency*, *inspection*, and *adaptation*. It structures development into short, time-boxed iteration cycles called **Sprints**, during which a potentially shippable product increment is produced. This iterative cadence allowed for continuous integration of feedback, rapid correction of course, and progressive refinement of both the system's capabilities and its requirements.

### 2.2 Scrum Roles

| Role              | Responsibility in this Project                                                           |
|-------------------|------------------------------------------------------------------------------------------|
| **Product Owner** | Defines and prioritizes the Product Backlog; validates deliverables against business value |
| **Scrum Master**  | Facilitates ceremonies, removes impediments, ensures adherence to Scrum principles        |
| **Development Team** | Designs, implements, tests, and documents system components across each sprint          |

### 2.3 Scrum Ceremonies

The following ceremonies were applied throughout the development cycle:

- **Sprint Planning** — At the start of each sprint, backlog items were selected, decomposed into tasks, and assigned effort estimates.
- **Daily Standups** — Brief synchronization meetings to track progress, surface blockers, and coordinate integration efforts.
- **Sprint Review** — Demonstration of the completed sprint increment to validate that deliverables met acceptance criteria.
- **Sprint Retrospective** — Reflective session to identify process improvements and carry them forward into subsequent sprints.

### 2.4 Sprint Structure

The project was organized into five main sprints, each targeting a specific system layer:

| Sprint | Focus Area                                         | Key Deliverables                                  |
|--------|----------------------------------------------------|---------------------------------------------------|
| **1**  | Foundation & Infrastructure                        | Database schema, FastAPI skeleton, Docker setup   |
| **2**  | Agent Pipeline (Agents 1 & 2)                      | Company discovery, ICP classification             |
| **3**  | Agent Pipeline (Agents 3 & 4)                      | Contact enrichment, email sequence generation     |
| **4**  | Email Delivery & Event Tracking                    | SMTP service, IMAP monitoring, metrics recording  |
| **5**  | Analytics, Agent 5 & System Integration            | KPI dashboard, pre-launch analyzer, end-to-end QA |

### 2.5 Artifact Management

- **Product Backlog** — A prioritized list of all system features and technical tasks, maintained and refined throughout the project.
- **Sprint Backlog** — The subset of backlog items committed to during each sprint, decomposed into implementable tasks.
- **Increment** — Each sprint produced a working, tested increment of the system, ensuring continuous progress toward a releasable product.

---

## 3. Actor Identification

An actor is any entity — human or external system — that interacts with the system from outside its boundary. Accurately identifying actors is a prerequisite for defining use cases and deriving requirements, as each actor represents a distinct set of interactions and expectations.

The following actors were identified for the Lead Engagement System:

---

### 3.1 Human Actors

#### 3.1.1 Campaign Manager (Primary Actor)

The Campaign Manager is the principal human user of the system. This actor is responsible for the strategic definition and operational management of outreach campaigns. Their interactions with the system are the most frequent and comprehensive.

**Interactions:**
- Defines campaign parameters (target service/product, industries, countries, company sizes, keywords)
- Creates, edits, and launches campaigns through the dashboard
- Monitors campaign progress and engagement metrics in real time
- Reviews AI-generated email sequences before or after dispatch
- Inspects discovered companies and enriched contact profiles
- Analyzes post-campaign performance data (open rates, reply rates, conversion rates)

#### 3.1.2 System Administrator (Secondary Actor)

The System Administrator manages the technical infrastructure on which the platform operates. This actor does not directly participate in campaign workflows but ensures system availability, security, and correct configuration.

**Interactions:**
- Configures environment variables and API credentials (OpenAI, Gmail, HubSpot, etc.)
- Manages database provisioning and schema migrations (Alembic)
- Monitors system health, logs, and background task queue status (Celery/Flower)
- Manages Docker containers and deployment environments
- Applies security policies and performs backup operations

---

### 3.2 External System Actors

| External Actor           | Role in the System                                                              |
|--------------------------|---------------------------------------------------------------------------------|
| **Tavily Search API**    | Provides structured web search results for B2B company discovery (Agent 1)     |
| **OpenAI / LLM APIs**   | Powers LLM-based ICP classification, email copywriting, and query generation   |
| **ScrapingBee / Apify**  | Managed scraping services for anti-bot-protected websites and LinkedIn profiles |
| **Gmail SMTP/IMAP**      | Handles outbound email delivery and inbound reply/bounce monitoring             |
| **HubSpot CRM API**      | Enables bi-directional synchronization of leads and contact records             |
| **PostgreSQL**           | Persists all campaign, company, contact, sequence, and event data               |
| **Redis**                | Acts as the message broker for the Celery asynchronous task queue               |
| **ChromaDB**             | Provides vector storage for semantic agent memory and contextual retrieval      |

---

## 4. Requirements Elicitation

Requirements were elicited through a combination of domain analysis, system context modeling, and examination of the agent pipeline's operational logic. The requirements are organized into two categories: **functional requirements**, which describe what the system must do, and **non-functional requirements**, which govern the quality constraints under which the system must operate.

---

### 4.1 Functional Requirements

Functional requirements define the specific behaviors, operations, and data transformations that the system must support. They are organized by functional domain.

---

#### FR-01: Campaign Management

| ID       | Requirement Description                                                                                     |
|----------|-------------------------------------------------------------------------------------------------------------|
| FR-01.1  | The system shall allow a Campaign Manager to create a new campaign by specifying: service/product description, target industries, target countries, company size ranges, and search keywords. |
| FR-01.2  | The system shall assign each campaign a unique identifier upon creation and set its initial status to **pending**. |
| FR-01.3  | The system shall allow a Campaign Manager to update all configurable parameters of a **pending** campaign.   |
| FR-01.4  | The system shall prevent modification of a campaign whose status is **launched**.                           |
| FR-01.5  | The system shall allow the Campaign Manager to delete a campaign, provided its status is **pending**.        |
| FR-01.6  | The system shall allow the Campaign Manager to launch a campaign, transitioning its status to **launched** and triggering the agent pipeline asynchronously. |
| FR-01.7  | The system shall provide a list view of all campaigns, filterable by status (pending, launched).            |
| FR-01.8  | The system shall record the timestamp at which each campaign was launched.                                  |

---

#### FR-02: Company Discovery (Agent 1 — Collector)

| ID       | Requirement Description                                                                                     |
|----------|-------------------------------------------------------------------------------------------------------------|
| FR-02.1  | The system shall automatically detect the type of outreach target (end-client, software vendor, or mixed) based on the campaign's service description using LLM-powered analysis. |
| FR-02.2  | The system shall generate structured search queries (Track A: direct queries; Track B: directory queries) aligned with the detected target type and ICP parameters. |
| FR-02.3  | The system shall execute web searches via the Tavily Search API and extract candidate company records (name, domain, country, industry). |
| FR-02.4  | The system shall scrape company homepages to enrich records with: business description, LinkedIn URL, industry classification, and founding signals. |
| FR-02.5  | The system shall apply pre-filtering rules to exclude non-company entities (news sites, associations, directories, government portals). |
| FR-02.6  | The system shall deduplicate candidate companies by domain and normalized company name (stripping legal suffixes such as SA, GmbH, Ltd). |
| FR-02.7  | The system shall store discovered companies in the shared pipeline state for consumption by Agent 2.        |

---

#### FR-03: Company Classification (Agent 2 — Classifier/Scraper)

| ID       | Requirement Description                                                                                     |
|----------|-------------------------------------------------------------------------------------------------------------|
| FR-03.1  | The system shall classify each discovered company into one of three categories: **LEAD**, **PARTNER**, or **OUT_OF_SCOPE**, using LLM-based analysis against the campaign ICP. |
| FR-03.2  | The system shall generate a confidence score (0.0–1.0) for each classification decision.                   |
| FR-03.3  | The system shall retry classification with additional context when the confidence score falls below a defined threshold (< 0.6), up to a maximum of two retries. |
| FR-03.4  | The system shall persist all classified company records in the database, including classification label and ICP score. |
| FR-03.5  | The system shall leverage ChromaDB vector storage to retrieve historically similar company classifications and inject them as context before LLM inference, improving consistency. |
| FR-03.6  | The system shall route only **LEAD**-classified companies to the contact enrichment stage (Agent 3).        |

---

#### FR-04: Contact Enrichment (Agent 3 — Enricher)

| ID       | Requirement Description                                                                                     |
|----------|-------------------------------------------------------------------------------------------------------------|
| FR-04.1  | The system shall identify and extract decision-maker contact profiles for each LEAD company, targeting roles such as: CEO, CTO, VP of Sales, Head of IT, and Director-level positions. |
| FR-04.2  | The system shall attempt enrichment from multiple sources in parallel: LinkedIn profile scraping, HubSpot CRM lookup, company website parsing, and third-party email finder APIs. |
| FR-04.3  | The system shall extract and store, for each contact: full name, job title, professional email address, and LinkedIn profile URL. |
| FR-04.4  | The system shall assign each contact a lifecycle status, initialized to **pending** upon creation.          |
| FR-04.5  | The system shall apply graceful fallback: if no personal contact is identified, the system shall default to a generic company inbox address and flag the contact record accordingly. |
| FR-04.6  | The system shall persist all enriched contacts to the database, linked to their respective company and campaign records. |

---

#### FR-05: Email Sequence Generation (Agent 4 — Copywriter)

| ID       | Requirement Description                                                                                     |
|----------|-------------------------------------------------------------------------------------------------------------|
| FR-05.1  | The system shall generate a personalized, multi-step email sequence for each enriched contact, using LLM-based copywriting. |
| FR-05.2  | Each email sequence shall consist of a configurable number of follow-up steps, with defined inter-step time intervals. |
| FR-05.3  | The system shall tailor email content to the contact's job title, company context, industry, and the campaign's service description. |
| FR-05.4  | The system shall assign a quality score to each generated sequence, reflecting the richness of personalization signals available. |
| FR-05.5  | The system shall persist all generated email sequences and their constituent email templates to the database. |
| FR-05.6  | The system shall enqueue email sending tasks in the Celery task queue upon sequence generation completion. |

---

#### FR-06: Email Delivery and Tracking

| ID       | Requirement Description                                                                                     |
|----------|-------------------------------------------------------------------------------------------------------------|
| FR-06.1  | The system shall send email sequences via SMTP (Gmail or SendGrid), with staggered dispatch timing to comply with provider rate limits. |
| FR-06.2  | The system shall record the delivery status of each individual email (sent, failed).                        |
| FR-06.3  | The system shall monitor inbound email events — including replies, bounces, and auto-replies — via IMAP or webhook callbacks. |
| FR-06.4  | The system shall update the status of each email record upon detection of an engagement event (opened, clicked, replied, bounced). |
| FR-06.5  | The system shall update the lifecycle status of the corresponding contact upon receiving a reply (contacted → replied → interested → meeting_booked → converted). |
| FR-06.6  | The system shall automatically retry failed email delivery tasks with exponential backoff (up to 3 attempts). |

---

#### FR-07: Metrics and Analytics (Agent 5 — Analyzer)

| ID       | Requirement Description                                                                                     |
|----------|-------------------------------------------------------------------------------------------------------------|
| FR-07.1  | The system shall compute and persist aggregate engagement metrics per campaign: total sent, opened, clicked, replied, and converted counts. |
| FR-07.2  | The system shall calculate derived KPI rates: open rate, click-through rate, reply rate, and conversion rate. |
| FR-07.3  | The system shall expose campaign metrics through a dedicated API endpoint for dashboard consumption.        |
| FR-07.4  | The system shall provide a real-time statistics endpoint returning live counts of sequences by status and emails by status. |
| FR-07.5  | Agent 5 (Pre-Launch Analyzer) shall execute before each campaign launch to refresh global insights from historical campaign data and inject them into the pipeline context. |

---

#### FR-08: System API and Integration

| ID       | Requirement Description                                                                                     |
|----------|-------------------------------------------------------------------------------------------------------------|
| FR-08.1  | The system shall expose a RESTful API with well-defined endpoints for all core operations: campaign CRUD, launch, sequences, emails, metrics, and webhooks. |
| FR-08.2  | The system shall provide a health check endpoint (`/health`) returning system availability status.          |
| FR-08.3  | The system shall accept webhook callbacks from email providers to process inbound engagement events (bounces, replies). |
| FR-08.4  | The system shall support bi-directional synchronization with HubSpot CRM for lead and contact data.         |
| FR-08.5  | All API responses shall be serialized as structured JSON, with consistent error codes and human-readable error messages. |

---

### 4.2 Non-Functional Requirements

Non-functional requirements (NFRs) define the quality attributes and operational constraints the system must satisfy. They do not describe what the system does, but rather how well it does it.

---

#### NFR-01: Performance

| ID        | Requirement Description                                                                                       |
|-----------|---------------------------------------------------------------------------------------------------------------|
| NFR-01.1  | The API shall respond to standard CRUD requests (campaign creation, listing, retrieval) within **500 milliseconds** under nominal load. |
| NFR-01.2  | Email sending tasks shall be processed asynchronously and shall not block API thread execution regardless of queue size. |
| NFR-01.3  | The agent pipeline shall complete company discovery and classification for a typical campaign (50–200 companies) within **10 minutes** of launch. |
| NFR-01.4  | Campaign metrics endpoints shall return pre-aggregated results and shall not perform expensive real-time database aggregations on each request. |

---

#### NFR-02: Reliability and Fault Tolerance

| ID        | Requirement Description                                                                                       |
|-----------|---------------------------------------------------------------------------------------------------------------|
| NFR-02.1  | Failed Celery tasks (SMTP errors, API timeouts) shall be automatically retried up to **3 times** with exponential backoff before being marked as permanently failed. |
| NFR-02.2  | The agent pipeline shall implement conditional routing: if any agent produces no output or raises an unrecoverable error, the pipeline shall short-circuit gracefully without corrupting existing data. |
| NFR-02.3  | The system shall provide fallback LLM providers: if the primary provider (e.g., OpenAI) is unavailable, the system shall transparently switch to an alternative (e.g., Anthropic Claude, local Ollama). |
| NFR-02.4  | The system shall maintain database transaction integrity: all agent writes shall be atomic, and partial pipeline failures shall not result in orphaned or inconsistent records. |

---

#### NFR-03: Scalability

| ID        | Requirement Description                                                                                       |
|-----------|---------------------------------------------------------------------------------------------------------------|
| NFR-03.1  | The system's asynchronous task queue shall support horizontal worker scaling: additional Celery workers can be provisioned without application code changes. |
| NFR-03.2  | The database connection pool shall support a configurable number of concurrent connections (default: 20 connections, 10 overflow) to handle peak multi-user load. |
| NFR-03.3  | The system architecture shall support multiple simultaneous campaign pipelines without resource contention between campaigns. |

---

#### NFR-04: Security

| ID        | Requirement Description                                                                                       |
|-----------|---------------------------------------------------------------------------------------------------------------|
| NFR-04.1  | All sensitive credentials (API keys, SMTP passwords, database connection strings) shall be loaded exclusively from environment variables and shall never be hard-coded in the source code. |
| NFR-04.2  | Sensitive configuration values (e.g., email passwords) shall be declared as `SecretStr` types to prevent their exposure in application logs, stack traces, or serialized API responses. |
| NFR-04.3  | The API shall enforce Cross-Origin Resource Sharing (CORS) policies, restricting accepted origins in production environments. |
| NFR-04.4  | The `.env` configuration file containing credentials shall be excluded from version control via `.gitignore`, and only a sanitized `.env.example` template shall be committed. |

---

#### NFR-05: Maintainability

| ID        | Requirement Description                                                                                       |
|-----------|---------------------------------------------------------------------------------------------------------------|
| NFR-05.1  | The system shall follow a modular, layered architecture separating concerns across: API layer, agent layer, service layer, and persistence layer — with no cross-layer dependency violations. |
| NFR-05.2  | All database schema changes shall be managed through **Alembic** migration scripts, ensuring reproducible schema evolution across all environments. |
| NFR-05.3  | All API endpoints, data models, and agent behaviors shall be documented using inline docstrings and auto-generated OpenAPI documentation (available at `/docs`). |
| NFR-05.4  | The system shall emit structured, leveled log messages (INFO, WARNING, ERROR) at all critical execution boundaries — agent entry/exit points, task enqueue/dequeue events, and external API calls. |

---

#### NFR-06: Portability and Deployability

| ID        | Requirement Description                                                                                       |
|-----------|---------------------------------------------------------------------------------------------------------------|
| NFR-06.1  | All system services (API, database, task queue, frontend) shall be containerized using Docker and orchestrable via Docker Compose for local development. |
| NFR-06.2  | The system shall be deployable to any standard Linux server (Ubuntu 20.04 LTS+) without modification to the application source code. |
| NFR-06.3  | The system shall support environment-driven configuration, enabling seamless transition between development, staging, and production environments through environment variable substitution alone. |

---

#### NFR-07: Usability

| ID        | Requirement Description                                                                                       |
|-----------|---------------------------------------------------------------------------------------------------------------|
| NFR-07.1  | The system shall provide interactive API documentation (Swagger UI at `/docs`) enabling developers to explore and test all endpoints without external tooling. |
| NFR-07.2  | All API error responses shall include a human-readable `detail` field clearly explaining the cause of the error (e.g., "Cannot edit a campaign with status 'launched'. Only pending campaigns can be updated."). |
| NFR-07.3  | Campaign status transitions shall be clearly enforced with informative rejection messages when an invalid operation is attempted (e.g., launching an already-launched campaign). |

---

## Conclusion

This chapter has established the analytical foundations upon which the Lead Engagement System is built. The adoption of the Scrum methodology provided a structured yet flexible framework for managing the inherent complexity of an AI-agent-driven system. The identification of human and external system actors clarified the interaction boundaries of the platform, while the structured elicitation of functional and non-functional requirements produced a precise, traceable specification.

The functional requirements capture the complete operational lifecycle of the system — from campaign definition and company discovery, through contact enrichment and email generation, to delivery, tracking, and analytics. The non-functional requirements ensure that the system meets the quality standards expected of a production-grade B2B outreach platform: performant under load, resilient to failure, secure in its handling of credentials, and maintainable over time.

These requirements serve as the reference baseline against which the design decisions and implementation choices presented in the subsequent chapters are justified.
