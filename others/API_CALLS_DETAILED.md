# 🔧 Cartographie des Appels API par Agent

## Agent 1: COLLECTOR (Collecte des Campagnes)

```
ENTRÉE: Campagnes "launched" depuis DB
```

### Services Utilisés:

#### 1. LLM QWEN - Phase 0
**Quand:** Pour chaque campagne
**Appel réel:**
```python
# agent1_collector.py:_phase0_translate()
llm = ChatOpenAI(
    model="qwen-2.5-72b-instruct",
    api_key=settings.Qwen_API_KEY,
    base_url="https://openrouter.ai/api/v1",
    temperature=0,
)

resp = llm.invoke([
    {"role": "system", "content": _PHASE0_SYSTEM},  # 1500+ lignes
    {"role": "user", "content": f"Product: {product}\nICP: {icp}"},
])

# Parse JSON output:
# {
#   "target_type": "vendor|end_client|mixed",
#   "search_intelligence": {...},
#   "queries": {
#     "track_a": [15-20 queries],
#     "track_b": [5-10 queries]
#   }
# }
```

**Coût LLM:** ~3,000-5,000 tokens par campagne

---

#### 2. TAVILY SEARCH - Track A & B
**Quand:** Pour chaque query générée (20-30 queries)
**Appel réel:**
```python
# agent1_collector.py:_search_companies()
from tavily import TavilyClient

_tavily = TavilyClient(api_key=settings.TAVILY_API_KEY)

# Track A (Google Search)
for query in track_a_queries:
    resp = _tavily.search(
        query=query,
        max_results=10,
        search_depth="basic"
    )
    # Récupère: 10 résultats par query
    # Total: ~20 queries × 10 résultats = 200 entreprises brutes

# Track B (Directories like Crunchbase, G2)
for query in track_b_queries:
    resp = _tavily.search(
        query=query,
        max_results=10,
        search_depth="basic"
    )
    # Total: ~10 queries × 10 résultats = 100 entreprises supplémentaires
```

**Résultats:** 200-300 entreprises brutes  
**Coûts Tavily:** ~30 requêtes

---

#### 3. SCRAPE HOMEPAGE (Tavily Tier 2 Fallback)
**Quand:** Pour 50-100 entreprises post-filtering
**Appel réel:**
```python
# services/scrape1_service.py:_fetch_html()

# Tier 1: httpx direct (si JS minimal)
try:
    with httpx.Client(timeout=12, follow_redirects=True, verify=False) as c:
        r = c.get(company_url, headers={"User-Agent": _UA})
        if r.status_code == 200:
            html, method = r.text, "httpx"
except:
    # Tier 2: Tavily extract (si Cloudflare/JS-heavy)
    resp = _tavily.extract(urls=[company_url])
    html = resp["results"][0]["raw_content"]
```

**Coûts:** ~50-100 requêtes Tavily (Tier 2)

---

### ✅ Agent 1 RÉSUMÉ
```
LLM Qwen: 1 appel (~5K tokens)
Tavily:   30 requêtes search + 50-100 requêtes extract
Entreprises → GraphState: 50-100 (post-déduplication)
Temps: ~5-10 min
```

---

## Agent 2: SCRAPER (Classification & Scraping)

```
ENTRÉE: 50-100 CompanyState depuis GraphState
```

### Services Utilisés:

#### 1. LLM QWEN - Classification
**Quand:** Pour chaque entreprise
**Appel réel:**
```python
# agent2_scraper.py:_classify_companies()

for company in companies:
    llm.invoke([
        {"role": "system", "content": _CLASSIFY_SYSTEM},  # 2000+ lignes
        {"role": "user", "content": f"""
We are: {we_are}
Product: {service}
Clients to classify:
- Name: {company.name}
- Domain: {company.domain}
- Profile: {profile_text}  # ~500 mots scraped
        """},
    ])
    
    # Output: JSON array
    # {
    #   "classification": "lead|competitor|partner|noise",
    #   "icp_score": 0-10,
    #   "confidence": 0-10,
    #   "reasoning": "...",
    #   "suggested_angle": "..."
    # }
```

**Coût LLM:** ~2,000-4,000 tokens par entreprise × 50-100 = **100K-200K tokens**

---

#### 2. TAVILY + BEAUTIFULSOUP - Scrape Profils
**Quand:** Pour extraire profil texte de 50-100 entreprises
**Appel réel:**
```python
# Services utilisent la 2-tier strategy:

# Tier 1: httpx direct
with httpx.Client(timeout=12) as c:
    r = c.get(domain)
    html = r.text  # Si < 5 sec

# Tier 2: Tavily extract (si lent)
resp = _tavily.extract(urls=[domain])
html = resp["results"][0]["raw_content"]

# Parse:
soup = BeautifulSoup(html, "html.parser")
text = soup.get_text(separator=" ")[:2000]  # ~2000 mots
```

**Coûts Tavily:** ~50-100 requêtes extract (si httpx timeout)

---

### ✅ Agent 2 RÉSUMÉ
```
LLM Qwen: 50-100 appels classification (~150K-200K tokens)
Tavily:   50-100 requêtes extract (fallback)
httpx:    50-100 requêtes directes
Entreprises classifiées:
  - Leads: 20-40 (icp_score 5-10)
  - Competitors: 10-20
  - Partners: 5-10
  - Noise: 30-50
Temps: ~15-25 min
```

---

## Agent 3: ENRICHER (LinkedIn + Contacts)

```
ENTRÉE: 20-40 leads/competitors depuis Agent 2
```

### Services Utilisés:

#### 1. TAVILY SEARCH - Find LinkedIn
**Quand:** Pour chaque entreprise sans URL LinkedIn
**Appel réel:**
```python
# services/linkedin_service.py:find_company_linkedin()

for company in companies:
    if not company.linkedin_url:
        # Query 1:
        resp1 = _tavily.search(
            query=f'"{company.name}" site:linkedin.com/company {company.domain}',
            max_results=5,
            search_depth="basic"
        )
        
        # Query 2 (fallback):
        if not found:
            resp2 = _tavily.search(
                query=f'{company.name} LinkedIn company page {company.country}',
                max_results=5,
            )
        
        # Validate URL match company name
        linkedin_url = _validate_linkedin_url(url, company.name)
```

**Coûts Tavily:** ~2 requêtes par entreprise = 40-80 requêtes

---

#### 2. APIFY - Scrape LinkedIn Posts
**Quand:** Pour chaque entreprise avec LinkedIn URL
**Appel réel:**
```python
# services/linkedin_service.py:scrape_linkedin_posts()

if _APIFY_AVAILABLE and _APIFY_KEY:
    _apify_client = ApifyClient(_APIFY_KEY)
    
    run_input = {
        "urls": [linkedin_url],
        "limitPerSource": min(limit, 10),
        "deepScrape": True,
        "rawData": False,
    }
    
    # Actor: HO0w8yNyOAgiknAUX (LinkedIn Company Scraper)
    run = _apify_client.actor("HO0w8yNyOAgiknAUX").call(run_input=run_input)
    
    # Fetch results:
    posts = []
    for item in _apify_client.dataset(run["defaultDatasetId"]).iterate_items():
        posts.append(item)  # Chaque item = 1 post LinkedIn
```

**Coûts Apify:** ~1-2 crédits par entreprise × 20-40 = **20-80 crédits**
**Fallback:** Si 0 posts → Tavily news search

---

#### 3. TAVILY - Fallback News Search
**Quand:** Si Apify retourne 0 posts
**Appel réel:**
```python
# services/contact_service.py:_search_company_news_tavily()

if not posts:  # Apify failed or no posts
    queries = [
        f"{company.name} announcement partnership funding 2024 2025",
        f"{company.name} {domain} news press release",
        f"{company.name} product launch expansion hiring",
    ]
    
    for q in queries:
        resp = _tavily.search(
            query=q,
            search_depth="basic",
            max_results=3,
        )
        # Extract content snippets
```

**Coûts Tavily:** ~3 requêtes par entreprise si fallback = 60-120 requêtes

---

#### 4. LLM QWEN - Extract Personalization Signals
**Quand:** Pour chaque entreprise (posts ou news)
**Appel réel:**
```python
# agent3_contact_enricher.py (indirectement via signal extraction)

llm.invoke([
    {"role": "system", "content": _SIGNAL_EXTRACTION_PROMPT},  # 1200+ lignes
    {"role": "user", "content": f"""
Company: {company_name}
Content (posts/news): {content_text[:3000]}
    """},
])

# Output JSON:
# {
#   "recent_signals": ["announcement 1", "announcement 2", ...],
#   "strategic_focus": ["priority 1", "priority 2", ...],
#   "hiring_signals": ["..."],
#   "pain_points": ["..."],
#   "best_hook": "...",  # meilleure accroche
#   "email_angles": ["angle1", "angle2", "angle3"]
# }
```

**Coût LLM:** ~2,000-3,000 tokens par entreprise × 20-40 = **40K-120K tokens**

---

#### 5. TAVILY - Discover Contacts
**Quand:** Pour chaque entreprise, chercher 3 décideurs
**Appel réel:**
```python
# services/contact_service.py:discover_contacts_tavily()

target_titles = [
    "CTO", "Chief Technology Officer", "Head of Engineering",
    "VP Engineering", "CEO", "Chief Product Officer", "Directeur Technique",
]

for title in target_titles[:8]:
    # Query 1:
    resp = _tavily.search(
        query=f'"{company_name}" "{title}" linkedin',
        max_results=5,
        search_depth="basic"
    )
    
    # Extract from results:
    # - LinkedIn profile URL: linkedin.com/in/...
    # - Name from title: "John Doe - CTO at CompanyName"
    # - Verify company match

# Fallback broader search si < 3 contacts
resp_fallback = _tavily.search(
    query=f'"{company_name}" (CEO OR CTO OR Founder OR "Head of Engineering") linkedin',
    max_results=5,
)
```

**Coûts Tavily:** ~8-10 requêtes par entreprise × 20-40 = **160-400 requêtes**

---

#### 6. HUNTER.IO - Email Finding
**Quand:** Pour chaque contact découvert
**Appel réel:**
```python
# services/contact_service.py:find_email_hunter()

for contact in discovered_contacts:
    params = {
        "domain": company.domain,
        "first_name": contact.first_name,
        "last_name": contact.last_name,
        "api_key": settings.HUNTER_API_KEY,
    }
    
    resp = httpx.get(
        "https://api.hunter.io/v2/email-finder",
        params=params,
        timeout=12
    )
    
    # Response:
    # {
    #   "data": {
    #     "email": "john.doe@company.com",
    #     "first_name": "John",
    #     "last_name": "Doe",
    #     "position": "CTO",
    #     "seniority": "executive",
    #     "confidence": "high"
    #   }
    # }
```

**Coûts Hunter:** ~1-2 requêtes par contact × 60-120 contacts = **60-240 requêtes**

---

#### 7. ABSTRACT EMAIL API - Email Validation
**Quand:** Pour valider emails générés par patterns (optionnel)
**Appel réel:**
```python
# services/contact_service.py:validate_email_abstract()

if _ABSTRACT_EMAIL_KEY:
    resp = httpx.post(
        f"{_ABSTRACT_EMAIL_BASE}verification",
        params={
            "email": email,
            "api_key": _ABSTRACT_EMAIL_KEY,
        },
        timeout=10
    )
    
    # Response:
    # { "is_valid_format": true/false, ... }
```

**Coûts Abstract:** ~0-50 requêtes (optionnel)

---

#### 8. SELENIUM - Team Page Scraping (Fallback)
**Quand:** Si Tavily/Apify échouent pour découverte contacts
**Appel réel:**
```python
# services/contact_service.py:discover_contacts_website()

from selenium import webdriver
from selenium.webdriver.chrome.options import Options

options = Options()
# options.add_argument("--headless")  # optionnel
driver = webdriver.Chrome(
    service=Service(ChromeDriverManager().install()),
    options=options
)

for path in ["/team", "/about", "/about-us", "/people"]:
    url = urljoin(company.domain, path)
    driver.get(url)
    
    # Wait for elements:
    WebDriverWait(driver, 10).until(
        EC.presence_of_elements_located((By.CLASS_NAME, "team-member"))
    )
    
    # Extract names/titles:
    elements = driver.find_elements(By.XPATH, "//div[@class='team-member']")
    for el in elements:
        name = el.find_element(By.CLASS_NAME, "name").text
        title = el.find_element(By.CLASS_NAME, "title").text
```

**Coûts:** CPU only, 10-30 sec par page

---

### ✅ Agent 3 RÉSUMÉ
```
Tavily:         120-480 requêtes (LinkedIn + contacts + fallback news)
Apify:          20-80 crédits (LinkedIn scraping)
Hunter.io:      60-240 requêtes (email finding)
Abstract Email: 0-50 requêtes (validation)
LLM Qwen:       20-40 appels (~40K-120K tokens)
Selenium:       0-10 pages (fallback si tout échoue)

Outputs par entreprise:
  - linkedin_url: ✓
  - personalization signals: ✓
  - 3 contacts avec emails: ✓
Temps: ~20-40 min
```

---

## Agent 4: COPYWRITER (Génération Emails)

```
ENTRÉE: 20-40 leads × 3 contacts = 60-120 sequences
```

### Services Utilisés:

#### 1. LLM QWEN - Email Generation (3x)
**Quand:** Pour chaque contact, générer 1 séquence = 3 emails
**Appel réel:**
```python
# agent4_copywriter.py:_generate_sequence()

for contact in contacts:
    role_profile = _get_role_profile(contact.title)
    signals_per_step = _assign_signals_per_step(personalization)
    
    for step in [1, 2, 3]:
        llm.invoke([
            {"role": "system", "content": _EMAIL_GENERATION_SYSTEM},  # 3000+ lignes
            {"role": "user", "content": f"""
COMPANY: {company.name}
CONTACT: {contact.name} ({contact.title})
PERSONALIZATION:
  - Recent signals: {signals_per_step[step]['content']}
  - Role profile: {role_profile['tone']}, {role_profile['angle']}
  - Differentiators: {company.differentiators}

Generate an email for STEP {step}:
- Subject: <50 chars
- Body: 150-180 words max
- Include specific personalization signals
- Strong CTA for step {step}
            """},
        ])
        
        # Output JSON:
        # {
        #   "step": 1|2|3,
        #   "subject": "...",
        #   "body": "...",
        #   "delay_days": 1|4|7
        # }
```

**Coût LLM:** 
- Per email: ~1,500-2,500 tokens
- Per sequence (3 emails): ~5,000-7,500 tokens
- Total: 60-120 sequences × 7,500 = **450K-900K tokens**

---

#### 2. Mail Service - Quality Assessment
**Quand:** Pour chaque email générée
**Appel réel:**
```python
# services/mail_service.py:validate_email_content()

for email in sequence:
    validation = validate_email_content.invoke({
        "email": {
            "step": step,
            "subject": subject,
            "body": body,
            "delay_days": delay
        }
    })
    
    # Checks:
    # - subject non-vide
    # - body 150-180 mots
    # - pas de spam words
    # - pas d'ouvertures génériques
    # - pas de CTAs faibles
    
    # Output:
    # {
    #   "valid": true|false,
    #   "issues": ["spam_word: guarantee", "generic_opener: ..."],
    #   "word_count": 165
    # }
```

**Coûts:** Local (Python), pas d'API

---

#### 3. Mail Service - Create Sequence Objects
**Quand:** Pour chaque contact
**Appel réel:**
```python
# services/mail_service.py:create_sequence_object()

sequence = create_sequence_object.invoke({
    "contact_email": contact.email,
    "contact_name": contact.name,
    "campaign_id": campaign.id,
})

# Output:
# {
#   "sequence_id": "seq_abc123xyz",
#   "contact_email": "john@company.com",
#   "status": "pending_review",
#   "campaign_id": "camp_123"
# }
```

**Coûts:** Local (UUID generation), pas d'API

---

#### 4. DB - Create Email Records
**Quand:** Pour chaque email générée
**Appel réel:**
```python
# DB CRUD call:
from db.Crud.email import create_email

email_obj = create_email(
    sequence_id=sequence.sequence_id,
    step=1,
    subject="...",
    body="...",
    delay_days=1,
    status="draft",
    db=session
)
```

**Coûts:** Local (DB write), pas d'API

---

### ✅ Agent 4 RÉSUMÉ
```
LLM Qwen: 60-120 × 3 appels = 180-360 appels (~450K-900K tokens)
Mail Service: validation + création (local)
DB: créer 60-120 sequences × 3 emails = 180-360 records

Output: 60-120 séquences 3-emails dans DB
Temps: ~30-60 min
```

---

## Agent 5: ANALYZER (Insights)

```
ENTRÉE: Métriques de toutes les campagnes lancées
```

### Services Utilisés:

#### 1. DB - Load Metrics
**Quand:** Une fois par analyse
**Appel réel:**
```python
# agent5_analyzer.py:_load_campaign_metrics_rows()

rows = db.query(CampaignMetrics).all()

# Retourne pour chaque campagne:
# {
#   "id_campaign": "camp_123",
#   "total_companies": 100,
#   "total_contacts": 300,
#   "total_sent": 250,
#   "open_rate": 0.32,
#   "click_rate": 0.18,
#   "reply_rate": 0.08,
#   "conversion_rate": 0.03,
#   ...
# }
```

**Coûts:** Local (DB query)

---

#### 2. LLM QWEN - Extract Global Insights
**Quand:** Une fois par analyse (avant chaque nouveau launch)
**Appel réel:**
```python
# agent5_analyzer.py:extract_global_insights()

global_metrics = compute_global_metrics(db)
per_campaign_rows = _load_campaign_metrics_rows(db)

llm.invoke([
    {"role": "system", "content": _SYSTEM_PROMPT},  # 1500+ lignes
    {"role": "user", "content": f"""
GLOBAL METRICS (across all launched campaigns):
{json.dumps(global_metrics, indent=2)}

PER-CAMPAIGN METRICS:
{json.dumps(per_campaign_rows, indent=2)}

Return the JSON feedback packet now.
    """},
])

# Output JSON:
# {
#   "problems": ["low_open_rate", "weak_subjects"],
#   "insights": ["Open rate is 32%, below industry 42%"],
#   "recommendations": ["Use shorter subject lines"],
#   "top_patterns": {
#     "best_subject": "...",  # verbatim from top_subjects
#     "best_persona": "C-Suite"  # highest reply_rate
#   }
# }
```

**Coût LLM:** ~3,000-5,000 tokens (une fois)

---

#### 3. DB - Persist Insights
**Quand:** Après LLM extraction
**Appel réel:**
```python
# DB CRUD call:
from db.Crud.campaign_insights import create_insight

saved = create_insight(
    payload=payload,
    id_campaign=None,  # Global insight
    db=db
)
```

**Coûts:** Local (DB write)

---

### ✅ Agent 5 RÉSUMÉ
```
LLM Qwen: 1 appel (~5K tokens)
DB: query metrics + persist insights

Output: 1 global insight record
Temps: ~2-5 min
```

---

## 📊 TOTAUX PAR CAMPAGNE TYPE (100 contacts → 40 leads)

| Service | Requêtes | Tokens | Coûts | Temps |
|---------|----------|--------|-------|-------|
| **Tavily** | 600-800 | - | $3-5 | 20-30 min |
| **Qwen LLM** | 280-380 appels | 700K-1.3M | $8-20 | 40-60 min |
| **Apify** | - | - | 20-80 crédits ($2-8) | 20-40 min |
| **Hunter.io** | 60-240 | - | $0-5 | 5-15 min |
| **Abstract Email** | 0-50 | - | $0-1 | <5 min |
| **Selenium** | - | - | $0 (CPU) | 0-30 min |
| **TOTAL** | **1000+** | **700K-1.3M** | **$13-39** | **90-180 min** |

---

## 🎯 Cas Limites et Fallbacks

### Si Tavily échoue
```
Agent 1-3 →  Ollama local fallback
Qualité: 30-50% moins bonne
Temps: +50% (Ollama lent)
```

### Si Qwen/OpenRouter indisponible
```
Tous les agents → ChatOllama fallback
Temps: +300% (Ollama très lent)
Qualité: -40%
```

### Si Apify échoue
```
Agent 3 → Tavily news search fallback
Qualité: Posts moins qualifiés
Signaux: -20%
```

### Si Hunter.io quota dépassé
```
Agent 3 → Générer patterns d'emails
Qualité: Probabilité emails invalides +30%
```

---

## 🔐 Gestion des Erreurs par Agent

```python
# Pattern standard dans tous les agents:

def _safe_invoke(tool_fn, kwargs, fallback=None, label=""):
    try:
        return tool_fn.invoke(kwargs)
    except Exception as e:
        logger.warning(f"[{label}] failed: {str(e)[:120]}")
        return fallback  # Retourne valeur par défaut
```

### Stratégies par service:

| Service | Timeout | Fallback | Impact |
|---------|---------|----------|--------|
| Tavily | 10 sec | Next query ou None | Quelques résultats perdus |
| Qwen | 30 sec | Ollama ou hardcoded template | Qualité réduite |
| Apify | 20 sec | Tavily news | Signaux moins riches |
| Hunter | 12 sec | Pattern generation | Email moins fiable |
| Selenium | 30 sec | Skip | Page skippée |

