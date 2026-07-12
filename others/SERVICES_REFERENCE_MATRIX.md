# 🗺️ Matrice Visuelle: Services × Agents

## Vue d'ensemble: Qui appelle Quoi?

```
                    Agent1   Agent2   Agent3   Agent4   Agent5
                    Collect  Scrape   Enrich   Write    Analyze
                    ────────────────────────────────────────────
Tavily              ⭐⭐⭐    ⭐⭐      ⭐⭐⭐    -        -
  Search            ⭐⭐⭐    ⭐⭐      ⭐⭐⭐    -        -
  Extract           -        ⭐⭐      ⭐⭐     -        -

LLM Qwen           ⭐⭐⭐    ⭐⭐      ⭐⭐     ⭐⭐⭐    ⭐
  Phase 0          ⭐⭐⭐    -         -        -        -
  Classify         -        ⭐⭐⭐     -        -        -
  Signals          -        -         ⭐⭐     -        -
  Emails           -        -         -        ⭐⭐⭐    -
  Insights         -        -         -        -        ⭐

Ollama             ⭐(FB)   ⭐(FB)   ⭐(FB)   ⭐(FB)   ⭐(FB)

Apify              -        -         ⭐⭐⭐   -        -
  LinkedIn Posts   -        -         ⭐⭐⭐   -        -
  Email Extractor  -        -         ⭐      -        -

Hunter.io          -        -         ⭐⭐     -        -

Abstract Email     -        -         ⭐      -        -

Selenium           -        -         ⭐      -        -

httpx              ⭐⭐      ⭐⭐      ⭐      -        -

BeautifulSoup      -        ⭐⭐      ⭐      -        -

Database           ⭐⭐     ⭐⭐      ⭐⭐     ⭐⭐     ⭐⭐

Légende:
⭐⭐⭐  = Critique (agent bloquerait sans)
⭐⭐   = Important (agent serait degradé)
⭐    = Optional/Fallback
⭐(FB) = Fallback uniquement
-     = Non utilisé
```

---

## 📊 Tableau de Consommation Détaillé

### Par Service (campagne type: 40 leads, 120 contacts)

```
╔═════════════════╦════════════════╦═════════════════╦═════════════════╦═════════════════╗
║ SERVICE         ║ REQUÊTES/APPELS║ COÛT ESTIMÉ     ║ TEMPS MOYEN     ║ SLA CRITIQUE?   ║
╠═════════════════╬════════════════╬═════════════════╬═════════════════╬═════════════════╣
║ Tavily          ║ 600-800        ║ $3-5            ║ 20-30 min       ║ ⭐⭐⭐ OUI      ║
║ Qwen LLM        ║ 280-380 appels ║ $8-20           ║ 40-60 min       ║ ⭐⭐⭐ OUI      ║
║ Apify           ║ 20-80 crédits  ║ $2-8            ║ 20-40 min       ║ ⭐⭐ SEMI      ║
║ Hunter.io       ║ 60-240         ║ $0-5            ║ 5-15 min        ║ ⭐⭐ SEMI      ║
║ Abstract Email  ║ 0-50           ║ $0-1            ║ <5 min          ║ ⭐ NON         ║
║ Ollama (local)  ║ N/A            ║ $0 (CPU/RAM)    ║ Fallback+300%   ║ ⭐ FALLBACK    ║
║ Selenium        ║ 0-10 pages     ║ $0 (CPU)        ║ 0-30 min        ║ ⭐ FALLBACK    ║
║ httpx           ║ 100-200        ║ $0              ║ 10-20 min       ║ ⭐ LOCAL       ║
║ BeautifulSoup   ║ 100-200        ║ $0              ║ 5-10 min        ║ ⭐ LOCAL       ║
║ Database        ║ ~200 ops       ║ $0              ║ <5 min          ║ ⭐⭐ OUI       ║
╚═════════════════╩════════════════╩═════════════════╩═════════════════╩═════════════════╝

Total Campagne: 1000+ requêtes | 700K-1.3M tokens LLM | $13-39 | 90-180 min
```

---

## 🔗 Flux de Données Visualisé

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                     AGENT 1: COLLECTOR                                      │
│                                                                             │
│  DB → Campagnes (status=launched)                                          │
│    ↓                                                                        │
│  LLM Qwen (Phase 0)                                                         │
│    ├─ Détecte target_type (vendor/end_client/mixed)                        │
│    ├─ Génère vocabulaire recherche                                         │
│    └─ Output: 20-30 requêtes search (Track A + B)                          │
│    ↓                                                                        │
│  Tavily Search (Track A + B)                                                │
│    ├─ Track A: 15-20 queries générales                                     │
│    └─ Track B: 5-10 queries répertoires                                    │
│    ↓ OUTPUT: 200-300 entreprises brutes                                    │
│    ↓                                                                        │
│  Scrape Homepages (httpx + Tavily Extract Fallback)                         │
│    ├─ Tier 1: httpx direct (rapide)                                        │
│    └─ Tier 2: Tavily extract (si JS-heavy)                                 │
│    ↓ OUTPUT: 50-100 entreprises avec profil texte                          │
│    ↓                                                                        │
│  GraphState.companies                                                       │
└─────────────────────────────────────────────────────────────────────────────┘
                                    ↓
┌─────────────────────────────────────────────────────────────────────────────┐
│                     AGENT 2: SCRAPER                                        │
│                                                                             │
│  GraphState.companies (50-100)                                              │
│    ↓                                                                        │
│  LLM Qwen Classification (1 appel par entreprise)                           │
│    ├─ Question 1: Competitor?                                              │
│    ├─ Question 2: Lead? → icp_score                                        │
│    ├─ Question 3: Partner?                                                 │
│    └─ Question 4: Noise?                                                   │
│    ↓ OUTPUT:                                                                │
│    ├─ Leads:      20-40 (score ≥5)                                        │
│    ├─ Competitors: 10-20                                                   │
│    ├─ Partners:    5-10                                                    │
│    └─ Noise:      30-50                                                    │
│    ↓                                                                        │
│  GraphState.classified_companies                                            │
└─────────────────────────────────────────────────────────────────────────────┘
                                    ↓
┌─────────────────────────────────────────────────────────────────────────────┐
│                     AGENT 3: ENRICHER                                       │
│                                                                             │
│  GraphState.classified_companies (20-40 leads/competitors)                  │
│    ↓                                                                        │
│  Tavily: Find LinkedIn URLs                                                 │
│    ├─ Si manquant: 2 queries par entreprise                                │
│    └─ OUTPUT: linkedin.com/company/...                                     │
│    ↓                                                                        │
│  Apify: Scrape LinkedIn Posts (PRIMARY)                                     │
│    ├─ Actor: HO0w8yNyOAgiknAUX                                             │
│    ├─ Récupère: 10 posts par entreprise                                    │
│    ├─ Si 0 posts: FALLBACK → Tavily news search                            │
│    └─ OUTPUT: liste posts ou news snippets                                 │
│    ↓                                                                        │
│  LLM Qwen: Extract Personalization Signals                                  │
│    ├─ Parse posts/news                                                     │
│    ├─ Extrait: recent_signals, pain_points, strategic_focus, etc.         │
│    └─ OUTPUT: PersonalizationState                                         │
│    ↓                                                                        │
│  Tavily + Selenium: Discover Contacts (3 par entreprise)                    │
│    ├─ Tavily: 8 requêtes par entreprise (1 par titre recherché)           │
│    ├─ Selenium: Scrape /team page si Tavily échoue                        │
│    └─ OUTPUT: 60-120 contacts avec linkedIn URLs                           │
│    ↓                                                                        │
│  Hunter.io: Find Emails                                                     │
│    ├─ 1 requête par contact                                                │
│    └─ OUTPUT: emails validés ou patterns                                   │
│    ↓                                                                        │
│  Abstract Email (optionnel): Validate Emails                                │
│    └─ Si quota disponible                                                  │
│    ↓                                                                        │
│  GraphState.enriched_companies                                              │
│    └─ Avec: personalization_signals + contacts avec emails                 │
└─────────────────────────────────────────────────────────────────────────────┘
                                    ↓
┌─────────────────────────────────────────────────────────────────────────────┐
│                     AGENT 4: COPYWRITER                                     │
│                                                                             │
│  GraphState.enriched_companies (20-40 leads × 3 contacts = 60-120 séquences)
│    ↓                                                                        │
│  Pour chaque contact, générer 3 emails:                                     │
│    ├─ Step 1: Hook + Recent Activity                                       │
│    ├─ Step 2: Pain Points + Use Cases                                      │
│    └─ Step 3: Strategic Focus + Hiring Signals                             │
│    ↓                                                                        │
│  LLM Qwen: Email Generation (3 appels par contact)                          │
│    ├─ Role-based prompting (CTO ≠ CEO ≠ Manager)                           │
│    ├─ Signal rotation (pas répétition entre emails)                        │
│    ├─ Constraints: 150-180 mots, pas spam words, personnalisé              │
│    └─ OUTPUT: {step, subject, body, delay_days}                            │
│    ↓                                                                        │
│  Mail Service: Validate Content                                             │
│    ├─ Checks: spam words, generic openers, weak CTAs, word count           │
│    └─ OUTPUT: {valid: bool, issues: []}                                    │
│    ↓                                                                        │
│  Mail Service: Create Sequence Objects                                      │
│    ├─ Generate sequence_id                                                 │
│    ├─ Set status: "pending_review"                                         │
│    └─ OUTPUT: sequence record                                              │
│    ↓                                                                        │
│  DB: Store Emails                                                           │
│    ├─ 60-120 sequences × 3 emails = 180-360 email records                 │
│    └─ Status: "draft" (avant approbation)                                 │
│    ↓                                                                        │
│  GraphState.sequences                                                       │
└─────────────────────────────────────────────────────────────────────────────┘
                                    ↓
┌─────────────────────────────────────────────────────────────────────────────┐
│                     AGENT 5: ANALYZER                                       │
│                                                                             │
│  DB: Load All Campaign Metrics                                              │
│    ├─ Pour chaque campagne lancée (status=completed)                       │
│    └─ Requête: total_sent, open_rate, reply_rate, etc.                    │
│    ↓                                                                        │
│  LLM Qwen: Extract Global Insights                                          │
│    ├─ Analyse global_metrics + per_campaign_rows                           │
│    ├─ Output JSON: {problems, insights, recommendations, top_patterns}     │
│    └─ Validation strict du schéma                                          │
│    ↓                                                                        │
│  DB: Persist Insights                                                       │
│    ├─ 1 global insight record (id_campaign=NULL)                           │
│    └─ Utilisé par Agent 4 pour futures séquences                           │
│    ↓                                                                        │
│  next_campaign = enriched_by_insights                                       │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## ⚙️ Configuration Multi-Environnement

### Variables d'Environnement Requises

```python
# ✅ OBLIGATOIRES pour production
TAVILY_API_KEY=tvly-xxxxxxxxxxxxx
QWEN_API_KEY=sk-xxxxxxxxxxxxx  (via OpenRouter)
APIFY_API_TOKEN=apk_xxxxxxxxxxxxx

# ⚠️ TRÈS RECOMMANDÉS
HUNTER_API_KEY=xxxxxxxxxxxxx
QWEN_MODEL=qwen-2.5-72b-instruct
QWEN_BASE_URL=https://openrouter.ai/api/v1

# ❌ OPTIONNELS
ABSTRACT_EMAIL_API_KEY=xxxxxxxxxxxxx
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.1
GROK_API_KEY=xxxxxxxxxxxxx  (fallback LLM alternatif)
```

### Profils de Déploiement

#### 1️⃣ PRODUCTION (Cloud Full)
```
Tavily:     ✓ Production quota
Qwen:       ✓ OpenRouter production
Apify:      ✓ Full access
Hunter:     ✓ Quota adequate
Abstract:   ✓ Si budget
Ollama:     ✗ Pas besoin
→ Coûts: $20-50/campagne
```

#### 2️⃣ PILOT (Quota Limité)
```
Tavily:     ✓ Quota/jour: 100
Qwen:       ✓ Quota/mois: 10M tokens
Apify:      ✓ 100 crédits/mois
Hunter:     ✓ 500 req/mois
Abstract:   ✗ Pas de quota
Ollama:     ✓ Comme fallback
→ Coûts: $5-10/campagne
```

#### 3️⃣ DEV (Local + Fallbacks)
```
Tavily:     ✓ Minimal
Qwen:       ✗ Pas de quota
Apify:      ✗ Pas d'accès
Hunter:     ✗ Pas de quota
Abstract:   ✗ Pas de quota
Ollama:     ✓ Local (llama3.1)
→ Coûts: $0 (CPU only)
```

---

## 📈 Escalabilité: Coûts vs Volume

```
Campagnes/mois │ Tavily    │ LLM Qwen  │ Apify     │ Hunter    │ TOTAL/mois
───────────────┼───────────┼───────────┼───────────┼───────────┼──────────
1 (pilot)      │ $3-5      │ $8-20     │ $2-8      │ $0-5      │ $13-38
5              │ $15-25    │ $40-100   │ $10-40    │ $0-25     │ $65-190
10             │ $30-50    │ $80-200   │ $20-80    │ $0-50     │ $130-380
20             │ $60-100   │ $160-400  │ $40-160   │ $0-100    │ $260-760
50             │ $150-250  │ $400-1000 │ $100-400  │ $0-250    │ $650-1900
100            │ $300-500  │ $800-2000 │ $200-800  │ $0-500    │ $1300-3800
```

**Notes:**
- Tavily: ~$0.005 req
- Qwen: ~$0.02-0.04 per 1K tokens
- Apify: ~$0.05-0.2 per credit
- Hunter: Free tier → paid après 500/mois

---

## 🚨 Points de Défaillance Critiques

### Scenario 1: Tavily Down (20% probabilité/an)
```
Impact: Agent 1 bloqué → aucune recherche d'entreprises
Fallback: Ollama + templates statiques
Dégradation: -70% qualité, +300% temps
RTO: ~30 min (manuel + Ollama)
```

### Scenario 2: Qwen/OpenRouter Indisponible
```
Impact: Tous agents (1-5) fortement dégradés
Fallback: Ollama local (1-5 tokens/sec vs 50+ Qwen)
Dégradation: -40% qualité, +300% temps
RTO: ~2 heures (Ollama très lent)
```

### Scenario 3: Apify Quota Épuisé
```
Impact: Agent 3 perd 50% des signaux personnalisation
Fallback: Tavily news search
Dégradation: -20% signaux, +10% temps
RTO: Immediate (pas d'action requise)
```

### Scenario 4: Database Down
```
Impact: Tous agents → 0 entrées/sorties
Fallback: JSON local (Dev only)
RTO: Database restore = 30-60 min
```

---

## 💡 Optimisations Possibles

### Court terme (1-2 semaines)
1. ✅ Implémenter caching Redis (24h) pour LinkedIn URLs
2. ✅ Batch requests Tavily (grouper 5 queries)
3. ✅ Async/await pour paralélliser requests (currently serial)

### Moyen terme (1-2 mois)
1. ✅ Évaluer Ollama fine-tuned vs Qwen (coûts)
2. ✅ Réduire Tavily scope (Track B optionnel)
3. ✅ Implémenter job queue (Celery) pour distribuer load

### Long terme (3+ mois)
1. ✅ Migration vers modèle LLM self-hosted (Mistral, etc.)
2. ✅ Consolidation scraping (Tavily only, pas Apify)
3. ✅ Pipeline ML pour classification (au lieu de LLM)

---

## 📞 Contacts et Support

### Services Web
- **Tavily:** support@tavily.com
- **OpenRouter:** support@openrouter.io
- **Apify:** support@apify.com
- **Hunter.io:** support@hunter.io

### Documentation
- Tavily API: https://tavily.com/api-docs
- OpenRouter: https://openrouter.ai/docs
- Apify: https://docs.apify.com
- Hunter.io: https://hunter.io/api-documentation

### Monitoring (recommandé)
```
Service        │ SLA Target │ Alert Threshold
───────────────┼────────────┼────────────────
Tavily         │ 99.5%      │ <98%
OpenRouter     │ 99.9%      │ <99%
Apify          │ 99%        │ <97%
Hunter.io      │ 99%        │ <97%
Database       │ 99.99%     │ <99%
```

