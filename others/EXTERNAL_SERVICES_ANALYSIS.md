# 📊 Analyse des Services Externes - Système Lead Engagement

**Date:** 21 mai 2026  
**Scope:** Agents (agent1-5) + Services  
**Classification:** Services **RÉELLEMENT UTILISÉS** (avec appels API actifs)

---

## 🎯 Résumé Exécutif

Le système utilise **9 services externes réels** dont:
- **3 services LLM/AI** (Qwen, Ollama, + fallback)
- **4 services de data enrichment** (Tavily, Apify, Hunter, Abstract Email)
- **2 services d'infrastructure** (httpx, Selenium, BeautifulSoup)

⚠️ **EXCLUS:** Services mentionnés dans les imports mais jamais appelés
  - Apollo.io (importé, code jamais exécuté)
  - Certains fallbacks non testés

---

## 📋 Services Externes Détaillés

### 1️⃣ TAVILY SEARCH API ⭐⭐⭐⭐⭐
**Fréquence d'utilisation:** TRÈS HAUTE (utilisé 4x dans 4 services)

#### Configuration:
```python
# API Key: settings.TAVILY_API_KEY
_client = TavilyClient(api_key=settings.TAVILY_API_KEY)
```

#### Où utilisé:
| Fichier | Fonction | Utilisation |
|---------|----------|------------|
| **search_service.py** | `search_companies()` | Recherche principale de sociétés (Track A + B) |
| **scrape1_service.py** | `_fetch_html()` (Tier 2) | Extraction contenu web (fallback si httpx échoue) |
| **linkedin_service.py** | `find_company_linkedin()` | Recherche URLs LinkedIn |
| **contact_service.py** | `discover_contacts_tavily()` | Découverte contacts et noms décideurs |

#### Appels réels dans le flux:
```python
# Agent 1 → Agent 2 : recherche de sociétés
resp = _client.search(query=query, max_results=N, search_depth="basic")

# Agent 2 : scraping contenu
resp = _client.extract(urls=[url])

# Agent 3 : recherche LinkedIn + news
resp = _tavily.search(query=q, max_results=3, include_answer=False)

# Agent 3 : découverte contacts
resp = _tavily.search(query=f'"{company_name}" "{title}" linkedin')
```

#### Coûts estimés:
- **Track A + B:** ~20-30 requêtes par campagne
- **LinkedIn discovery:** ~5 requêtes par entreprise
- **Contact discovery:** ~10 requêtes par entreprise classifiée
- **Total par campagne:** 200-500 requêtes Tavily

---

### 2️⃣ LLM QWEN (via OpenRouter) ⭐⭐⭐⭐⭐
**Fréquence d'utilisation:** TRÈS HAUTE (6 appels/étape)

#### Configuration:
```python
# settings.Qwen_API_KEY
# Modèle: qwen-2.5-72b-instruct (configurable)
# Base URL: https://openrouter.ai/api/v1

llm = ChatOpenAI(
    model=os.getenv("QWEN_MODEL", "qwen-2.5-72b-instruct"),
    api_key=settings.Qwen_API_KEY,
    base_url=os.getenv("QWEN_BASE_URL", "https://openrouter.ai/api/v1"),
    temperature=0,  # ou 0.3 pour copywriting
)
```

#### Où utilisé (point clé pour chaque agent):
| Agent | Appel LLM | Prompts |
|-------|-----------|---------|
| **Agent 1** | `_phase0_translate()` | Détection target_type, vocabulaire recherche, génération requêtes (15-25) |
| **Agent 2** | `_classify_companies()` | Classification competitor/lead/partner/noise avec scoring ICP |
| **Agent 3** | `_extract_personalization_signals()` | Extraction signaux personnalisation depuis posts LinkedIn |
| **Agent 4** | `_generate_sequence()` (3x) | Génération 3 emails (150-180 mots chacun) avec profil rôle |
| **Agent 5** | `extract_global_insights()` | Analyse métriques, recommandations futures |

#### Templates prompts utilisés:
- **Phase 0:** 1,500+ lignes (ICP → target_type detection)
- **Classification:** 2,000+ lignes (decision tree competitor/lead)
- **Signal extraction:** 1,200+ lignes
- **Email generation:** 3,000+ lignes (role-based personalization)
- **Insights:** 1,500+ lignes

#### Coûts estimés:
- **Par campagne:** ~50-100 appels LLM
- **Tokens/appel:** 2,000-8,000 (prompt) + 500-2,000 (réponse)
- **Total:** 200K-500K tokens par campagne

---

### 3️⃣ OLLAMA (LLM Local - Fallback) ⭐⭐
**Fréquence d'utilisation:** BASSE (uniquement si Qwen indisponible)

#### Configuration:
```python
# settings.Qwen_API_KEY = None/empty → fallback à Ollama
llm = ChatOllama(
    model=os.getenv("OLLAMA_MODEL", "llama3.1"),
    base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
    temperature=0,
)
```

#### Où utilisé:
- Tous les agents (agent1-5)
- Mode "développement" ou si quota OpenRouter épuisé

#### État:
✅ Installé et configuré (docker-compose.yml)  
⚠️ Modèle: llama3.1 (peut être changé)  
⚠️ Performances: 3-5x plus lent que Qwen

---

### 4️⃣ APIFY (Web Scraping / LinkedIn) ⭐⭐⭐⭐
**Fréquence d'utilisation:** HAUTE (LinkedIn posts + email extraction)

#### Configuration:
```python
# settings.APIFY_API_TOKEN
_APIFY_KEY = getattr(settings, "APIFY_API_TOKEN", None)
_APIFY_ACTOR_ID = "HO0w8yNyOAgiknAUX"  # LinkedIn Company Scraper
_apify_client = ApifyClient(_APIFY_KEY)
```

#### Où utilisé:
| Fichier | Fonction | Utilisation |
|---------|----------|------------|
| **linkedin_service.py** | `scrape_linkedin_posts()` | Scrape posts récents LinkedIn (primary) |
| **contact_service.py** | `discover_contacts_website()` | Extraction emails patterns via Apify |

#### Appels réels:
```python
# Agent 3: scrape LinkedIn posts
run_input = {
    "urls": [linkedin_url],
    "limitPerSource": min(limit, 10),
    "deepScrape": True,
}
run = client.actor(_APIFY_ACTOR_ID).call(run_input=run_input)

# Extraction posts depuis dataset
for item in client.dataset(run["defaultDatasetId"]).iterate_items():
    posts.append(item)
```

#### Coûts estimés:
- **Par entreprise LinkedIn:** 1-2 requêtes Apify
- **Par campagne:** 50-200 requêtes (si 50-100 leads)
- **Crédits Apify:** ~500-2000 par campagne

#### État:
⚠️ **Source primaire** mais :
- Fallback Tavily si 0 résultats
- Timeout géré gracieusement

---

### 5️⃣ HUNTER.IO EMAIL FINDER ⭐⭐⭐
**Fréquence d'utilisation:** MOYENNE-HAUTE (enrichissement emails)

#### Configuration:
```python
# settings.HUNTER_API_KEY ou os.getenv("HUNTER_API_KEY")
_HUNTER_KEY = getattr(settings, "HUNTER_API_KEY", None) or os.getenv("HUNTER_API_KEY", "")
_HUNTER_BASE = "https://api.hunter.io/v2/email-finder"
```

#### Où utilisé:
- **contact_service.py**: `find_email_hunter(first_name, last_name, domain)`
- Appel pour chaque contact trouvé (après Tavily)

#### Appels réels:
```python
params = {
    "domain": domain,
    "first_name": first_name,
    "last_name": last_name,
    "api_key": _HUNTER_KEY,
}
resp = httpx.get(_HUNTER_BASE, params=params, timeout=_TIMEOUT)
```

#### Coûts estimés:
- **Par contact découvert:** 1 requête Hunter
- **Par campagne:** 50-150 requêtes
- **Plan Hunter:** Généralement 500 req/mois

---

### 6️⃣ ABSTRACT EMAIL API ⭐⭐
**Fréquence d'utilisation:** BASSE (validation emails seulement)

#### Configuration:
```python
_ABSTRACT_EMAIL_KEY = getattr(settings, "ABSTRACT_EMAIL_API_KEY", None)
_ABSTRACT_EMAIL_BASE = "https://emailreputation.abstractapi.com/v1/"
```

#### Où utilisé:
- **contact_service.py**: `validate_email_abstract(email)`
- Validation des emails générés par patterns

#### État:
⚠️ **Optionnel** - pas utilisé systématiquement  
⚠️ **Fallback** pour validation seulement

---

### 7️⃣ SELENIUM WEBDRIVER ⭐⭐⭐
**Fréquence d'utilisation:** MOYENNE (scraping pages dynamiques)

#### Configuration:
```python
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

options = Options()
driver = webdriver.Chrome(
    service=Service(ChromeDriverManager().install()),
    options=options
)
```

#### Où utilisé:
- **contact_service.py**: `discover_contacts_website()`
- Scraping pages "Team" / "About" avec JavaScript

#### Appels réels:
```python
driver.get(url)
WebDriverWait(driver, 10).until(EC.presence_of_elements_located((By.CLASS_NAME, "..."))
elements = driver.find_elements(By.XPATH, "...")
```

#### État:
⚠️ **Lent** (10-30 sec par page)  
⚠️ **Fallback** seulement si Tavily/Apify échouent

---

### 8️⃣ HTTPX (HTTP Client) ⭐⭐⭐⭐
**Fréquence d'utilisation:** TRÈS HAUTE (requêtes web générales)

#### Configuration:
```python
import httpx

with httpx.Client(timeout=_TIMEOUT, follow_redirects=True, verify=False) as c:
    r = c.get(url, headers={"User-Agent": _UA})
```

#### Où utilisé:
| Fichier | Utilisation |
|---------|-------------|
| **scrape1_service.py** | Tier 1 fetching des homepages |
| **contact_service.py** | Requêtes Hunter.io, Abstract Email |
| **Services généraux** | Toutes les requêtes HTTP non-spécialisées |

#### État:
✅ **Robuste**  
⚠️ **Timeouts:** 10-12 sec

---

### 9️⃣ BEAUTIFULSOUP4 (HTML Parser) ⭐⭐⭐⭐
**Fréquence d'utilisation:** TRÈS HAUTE (parsing pages scraped)

#### Configuration:
```python
from bs4 import BeautifulSoup

soup = BeautifulSoup(html, "html.parser")
text = soup.get_text(separator=" ", strip=True)
```

#### Où utilisé:
- **scrape1_service.py**: Extraction contenu depuis HTML
- **contact_service.py**: Parsing pages team/about
- **Tous les services scraping**

#### État:
✅ **Stable et fiable**

---

## 🔗 Dépendances entre Services

```
Agent 1 (Collector)
  ├─→ TAVILY (recherche)
  ├─→ LLM QWEN (Phase 0)
  └─→ DB
       ↓
Agent 2 (Scraper)
  ├─→ TAVILY (scraping contenu)
  ├─→ HTTPX + BEAUTIFULSOUP (parsing)
  ├─→ LLM QWEN (classification)
  └─→ DB
       ↓
Agent 3 (Enricher)
  ├─→ TAVILY (LinkedIn discovery)
  ├─→ APIFY (LinkedIn posts scraping)
  ├─→ SELENIUM (contact discovery)
  ├─→ HUNTER.IO (email finding)
  ├─→ ABSTRACT EMAIL (validation)
  ├─→ LLM QWEN (signal extraction)
  └─→ DB
       ↓
Agent 4 (Copywriter)
  ├─→ LLM QWEN (email generation 3x)
  └─→ DB
       ↓
Agent 5 (Analyzer)
  ├─→ LLM QWEN (insights)
  └─→ DB
```

---

## 💾 Configuration Requise (settings/env variables)

| Service | Setting Name | Environment Var | Requis? | Type |
|---------|--------------|-----------------|---------|------|
| Tavily | `TAVILY_API_KEY` | `TAVILY_API_KEY` | ✅ OUI | string |
| OpenRouter/Qwen | `Qwen_API_KEY` | `QWEN_API_KEY` | ✅ OUI | string |
| Apify | `APIFY_API_TOKEN` | `APIFY_API_TOKEN` | ✅ OUI | string |
| Hunter.io | `HUNTER_API_KEY` | `HUNTER_API_KEY` | ⚠️ SEMI | string |
| Abstract Email | `ABSTRACT_EMAIL_API_KEY` | `ABSTRACT_EMAIL_API_KEY` | ❌ NON | string |
| Ollama (local) | - | `OLLAMA_BASE_URL` | ❌ NON | string |
| Ollama Model | - | `OLLAMA_MODEL` | ❌ NON | string |

---

## 📊 Consommation de Ressources (par campagne type: 100 contacts)

| Service | Requêtes | Coût (approx) | Temps |
|---------|----------|---------------|-------|
| **Tavily** | 300-500 | $1.50-$2.50 | 10-15 min |
| **Qwen LLM** | 50-100 | $5-$15 | 15-30 min |
| **Apify** | 100-200 | $2-$5 | 20-30 min |
| **Hunter.io** | 50-150 | $0-$5 | 5-10 min |
| **Abstract Email** | 0-50 | $0-$1 | <5 min |
| **Selenium** | 0-20 | $0 (CPU only) | 5-10 min |
| **TOTAL** | | **~$10-$30** | **60-90 min** |

---

## ⚠️ Risques et Considérations

### 🔴 Critiques
1. **Tavily quota limits** (si usage bas-tier):
   - Peut affecter Agent 1, 2, 3
   - Mitigation: Ollama comme fallback

2. **Qwen API indisponibilité**:
   - 5 agents en dépendent
   - Mitigation: Ollama fallback

3. **Apify reliability**:
   - LinkedIn scraping détecte les bots → blocages possibles
   - Mitigation: Tavily fallback pour posts

### 🟡 Moyens
1. **Rate limiting Hunter.io** (quotas bas)
2. **Selenium timeouts** (lent)
3. **Coûts LLM** accumulables rapidement

### 🟢 Faibles
1. Httpx/BeautifulSoup très robustes
2. Abstract Email optionnel

---

## 📝 Services Mentionnés Mais NON Utilisés

| Service | Raison | Fichier |
|---------|--------|---------|
| **Apollo.io** | Importé mais jamais `invoke()` appelé | contact_service.py:L160-165 |
| **GROK API** | Fallback LLM (ne s'utilise que si Qwen échoue ET Ollama échoue) | agent1-5 |

---

## 🚀 Recommandations

### Court terme
1. ✅ **Documenter les quotas** pour chaque service
2. ✅ **Ajouter monitoring** des appels API
3. ✅ **Tester fallbacks** (Ollama si Qwen indispo)

### Moyen terme
1. **Optimiser requêtes Tavily** (réduire Track A → Track B seulement si nécessaire)
2. **Cacher résultats LinkedIn** (24h cache au lieu de rescraper)
3. **Implémenter rate limiting** Client-side

### Long terme
1. **Évaluer coût/bénéfice Apify** vs Selenium pure
2. **Considérer self-hosted LLM** pour volumes importants
3. **Consolider avec un seul outil scraping** (Tavily seulement?)

---

## 📞 Support et Documentation

- **Tavily:** https://tavily.com/api-docs
- **OpenRouter:** https://openrouter.ai/docs
- **Apify:** https://apify.com/api/client/python
- **Hunter.io:** https://hunter.io/api
- **Abstract Email:** https://www.abstractapi.com/email-validation-api

