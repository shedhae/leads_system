# 📐 UML Physical Architecture Diagrams - PFE Report Guide

**System:** Lead Engagement System  
**Date:** 22 mai 2026  
**Purpose:** Academic documentation of physical and logical architecture

---

## 📋 Quick Reference: 4 UML Diagrams

| Diagram | File | Purpose | Audience | Section |
|---------|------|---------|----------|---------|
| **Physical Architecture** | `PHYSICAL_ARCHITECTURE_UML.puml` | Tier-based system organization | Technical | 2.1 |
| **Deployment** | `DEPLOYMENT_DIAGRAM_UML.puml` | Hardware nodes & servers | Infrastructure | 2.2 |
| **Component Architecture** | `COMPONENT_ARCHITECTURE_UML.puml` | Component dependencies | Technical | 2.3 |
| **Class Diagram** | `CLASS_DIAGRAM_UML.puml` | Data models & services | Detailed | 2.4 |

---

## 🎓 Academic Structure for PFE Report

### Section 2: Architecture (12-15 pages)

#### 2.1 Physical Architecture (avec PHYSICAL_ARCHITECTURE_UML)

```
2.1.1 Overview
  ├─ Describe 4-tier architecture
  ├─ Explain separation of concerns
  └─ Highlight design patterns

2.1.2 Architecture Diagram (PHYSICAL_ARCHITECTURE_UML)
  ├─ Client Tier (Presentation)
  ├─ Application Tier (Business Logic)
  ├─ Data Tier (Persistence)
  └─ External Services Tier (APIs)

2.1.3 Tier Descriptions
  ├─ Client Tier: Browser, Frontend Framework
  ├─ Application Tier: FastAPI, Agents, Services
  ├─ Data Tier: PostgreSQL, ORM
  └─ External Services: Tavily, Qwen, Apify, etc.

2.1.4 Communication Patterns
  ├─ HTTP/REST (Client → API)
  ├─ SQL/JDBC (API → DB)
  ├─ LangGraph State (Agents internal)
  └─ HTTPS/REST (Services → External APIs)
```

#### 2.2 Deployment Architecture (avec DEPLOYMENT_DIAGRAM_UML)

```
2.2.1 Physical Deployment
  ├─ Server Infrastructure
  ├─ Container Strategy
  └─ Resource Allocation

2.2.2 Deployment Diagram (DEPLOYMENT_DIAGRAM_UML)
  ├─ User Computer (Client)
  ├─ Web Server (FastAPI)
  ├─ Application Server (Agents + Services)
  ├─ Database Server (PostgreSQL)
  ├─ Cache Server (Redis - optional)
  ├─ ML Server (Ollama - fallback)
  └─ External Network (Cloud APIs)

2.2.3 Server Specifications
  ├─ Web Server requirements
  ├─ Application Server requirements
  ├─ Database Server requirements
  └─ Scalability considerations
```

#### 2.3 Component Architecture (avec COMPONENT_ARCHITECTURE_UML)

```
2.3.1 Component Organization
  ├─ Presentation Layer
  ├─ API Gateway Layer
  ├─ Business Logic Layer
  ├─ Orchestration Layer
  ├─ Service Abstraction Layer
  ├─ LLM Layer
  └─ External Services Layer

2.3.2 Component Diagram (COMPONENT_ARCHITECTURE_UML)
  ├─ Component interfaces
  ├─ Inter-component communication
  └─ Dependency relationships

2.3.3 Design Patterns
  ├─ Layered Architecture
  ├─ Service Abstraction
  ├─ Agent Pattern (LangGraph)
  ├─ Factory Pattern (LLM providers)
  └─ Repository Pattern (Data access)
```

#### 2.4 Class Diagram (avec CLASS_DIAGRAM_UML)

```
2.4.1 Domain Model
  ├─ Data Models (Campaign, Company, Contact, etc.)
  ├─ State Models (GraphState, CompanyState)
  ├─ Relationships (1-to-many, many-to-many)
  └─ Constraints (FK, unique, not null)

2.4.2 Class Diagram (CLASS_DIAGRAM_UML)
  ├─ ORM Models
  ├─ Service Classes
  ├─ Agent Classes
  ├─ Repository Pattern
  └─ Interface definitions

2.4.3 Key Classes Description
  ├─ Campaign: main workflow container
  ├─ Agent1-5: pipeline stages
  ├─ GraphState: immutable state object
  └─ Services: tool abstraction layer
```

---

## 📝 How to Include in PFE Report

### PlantUML to PDF Generation

#### Option 1: Online (Quick)
```bash
# Copy PlantUML code → paste at https://www.plantuml.com/plantuml/uml/
# Export as PNG or PDF
```

#### Option 2: Local (Professional)
```bash
# Install PlantUML
java -jar plantuml.jar PHYSICAL_ARCHITECTURE_UML.puml -tpdf

# Or use Docker
docker run -v /path:/data -u $(id -u) think/plantuml:latest \
  -DOUT=/data/output PHYSICAL_ARCHITECTURE_UML.puml

# Output: PHYSICAL_ARCHITECTURE_UML.pdf
```

#### Option 3: VS Code Integration
1. Install "PlantUML" extension
2. Right-click → "Export current diagram..."
3. Choose format: PDF/PNG
4. Use in document

---

## 🎯 Academic Writing Style (Examples)

### For Physical Architecture Section:

```latex
\section{Architecture Physique}

Le système suit une architecture multicouche (N-tier) composée de quatre tiers 
distincts (voir Figure 2.1):

\subsection{Tier Client (Présentation)}
Le tier client consiste en une application React exécutée dans le navigateur 
de l'utilisateur. Ce tier gère l'interface utilisateur et la saisie des données 
relatives aux campagnes.

\subsection{Tier Application (Métier)}
Le tier application, basé sur FastAPI, sert d'intermédiaire entre le client 
et les données. Il implémente la logique métier, la validation des requêtes, 
et l'authentification via JWT.

\subsection{Tier Données (Persistance)}
Le tier données utilise PostgreSQL comme système de gestion de base de données 
relationnelle (SGBDR). Il garantit la cohérence ACID et la gestion des contraintes 
d'intégrité référentielle.

\subsection{Tier Services Externes}
Ce tier englobe les services tiers (Tavily, Qwen, Apify, Hunter.io) qui 
supportent les opérations spécialisées du système.
```

### For Component Architecture Section:

```latex
\section{Architecture des Composants}

Les composants logiciels sont organisés en 7 couches fonctionnelles (voir Figure 2.3):

\begin{itemize}
\item \textbf{Presentation Layer}: Gère l'interface utilisateur
\item \textbf{API Gateway Layer}: Routage HTTP, authentification, rate limiting
\item \textbf{Business Logic Layer}: Services métier (Campaign, Contact, etc.)
\item \textbf{Orchestration Layer}: Orchestrateur LangGraph + Agents 1-5
\item \textbf{Service Abstraction Layer}: Couche d'abstraction des services externes
\item \textbf{LLM Layer}: Gestion des fournisseurs LLM (Qwen, Ollama)
\item \textbf{External Services Layer}: APIs externes (Tavily, Apify, etc.)
\end{itemize}

Chaque couche expose des interfaces bien définies, favorisant le couplage faible 
et la maintenabilité.
```

---

## 📊 Text to Accompany Each Diagram

### PHYSICAL_ARCHITECTURE_UML.puml

**Title:** Physical Architecture - 4-Tier Organization

**Text:**
```
La Figure 2.1 présente l'architecture physique du système organisée selon 
le modèle multicouche (N-tier). Le système est décomposé en quatre tiers 
fonctionnels:

1. CLIENT_TIER: Couche de présentation exécutée côté navigateur
2. APPLICATION_TIER: Serveur FastAPI + Orchestrateur d'agents
3. DATA_TIER: Base de données PostgreSQL + couche d'abstraction ORM
4. EXTERNAL_SERVICES_TIER: Services tiers pour recherche, scraping, LLM

Les communications inter-tiers utilisent des protocoles standardisés:
- HTTP/REST pour Client→Application
- SQL/JDBC pour Application→Database
- HTTPS/REST pour Application→External Services

Cette organisation permet une séparation claire des responsabilités 
et facilite le déploiement et la scalabilité du système.
```

### DEPLOYMENT_DIAGRAM_UML.puml

**Title:** Deployment Diagram - Physical Hardware Nodes

**Text:**
```
La Figure 2.2 illustre le déploiement du système sur des nœuds physiques 
ou virtualisés:

- User Computer: Client navigateur web
- Web Server (2GB RAM, 2 cores): Instance FastAPI
- Application Server (4-8GB RAM, 4-8 cores): Orchestrateur + Agents
- Database Server (4-16GB RAM, 4-8 cores): PostgreSQL 14+
- Cache Server (optionnel, 2-8GB RAM): Redis
- ML Server (8-32GB RAM, GPU optionnel): Ollama (fallback LLM)
- External Network: Services cloud (Tavily, Qwen, Apify, etc.)

Les connexions TCP/IP utilisent des pools de connexion pour optimiser 
les performances. Le système supporte le déploiement containerisé (Docker)
pour la portabilité et la scalabilité.
```

### COMPONENT_ARCHITECTURE_UML.puml

**Title:** Component Architecture - Layers & Dependencies

**Text:**
```
La Figure 2.3 présente l'architecture des composants logiciels organisée 
en 7 couches:

Chaque couche expose des interfaces bien définies (IService) permettant 
le découplage des dépendances. Les flèches pleines (——) représentent 
les dépendances directes, tandis que les flèches pointillées (-.->) 
représentent les dépendances optionnelles ou asynchrones.

L'architecture implémente plusieurs patterns de conception:
- Layered Architecture: séparation claire des responsabilités
- Service Abstraction: interfaces pour chaque service
- Factory Pattern: création dynamique de fournisseurs LLM
- Repository Pattern: accès aux données via abstraction

Cette organisation favorise la testabilité, la maintenance et l'évolution 
du système.
```

### CLASS_DIAGRAM_UML.puml

**Title:** Class Diagram - Domain Model & Services

**Text:**
```
La Figure 2.4 détaille le modèle de classes incluant:

1. **Data Models**: ORM SQLAlchemy (Campaign, Company, Contact, Sequence, Email)
2. **State Models**: Objets immuables pour le pipeline LangGraph
3. **Service Classes**: Implémentations des interfaces de service
4. **Agent Classes**: Pipeline d'agents (Agent1-5 + Orchestrator)
5. **Repository Pattern**: Classes d'accès aux données

Les relations entre classes reflètent la structure du domaine:
- 1 Campaign → many Companies, Sequences
- 1 Company → many Contacts
- 1 Sequence → many Emails

Les services implémentent les interfaces (Interface) pour permettre 
la substitution et les tests unitaires.
```

---

## 🔧 Customization for Your Report

### Colors & Styling

Edit the PlantUML header:
```plantuml
skinparam backgroundColor #FEFEFE
skinparam component {
    BackgroundColor #E8F4F8      ' Light blue
    BorderColor #0066CC          ' Dark blue
}
skinparam package {
    BackgroundColor #F0F0F0      ' Gray
    BorderColor #333333          ' Dark gray
}
```

### Font Changes

```plantuml
skinparam defaultFontName "Times New Roman"  ' For academic style
' or
skinparam defaultFontName "Arial"             ' For modern style
```

### Adding Your University Logo

Add to PlantUML:
```plantuml
title Lead Engagement System - Physical Architecture
scale 1.5
' Logo can be added via document settings in Word/LaTeX
```

---

## 📚 References in Text

### How to cite diagrams in academic style:

**English:**
```
"As shown in Figure 2.1, the system follows a 4-tier architecture..."
"The deployment diagram (Figure 2.2) illustrates the physical distribution..."
"According to the component architecture (Figure 2.3), each layer..."
"The class diagram (Figure 2.4) depicts the domain model..."
```

**French:**
```
"Comme illustré à la Figure 2.1, le système suit une architecture..."
"Le diagramme de déploiement (Figure 2.2) montre la distribution..."
"Selon l'architecture des composants (Figure 2.3), chaque couche..."
"Le diagramme des classes (Figure 2.4) décrit le modèle du domaine..."
```

---

## 📋 Checklist for PFE Report

- [ ] All 4 UML diagrams generated (PNG + PDF)
- [ ] Diagrams placed in correct sections (2.1, 2.2, 2.3, 2.4)
- [ ] Captions added (Figure numbering)
- [ ] Figure references in text (voir Figure 2.X)
- [ ] Supporting text for each diagram
- [ ] Consistency with code (actual classes/relationships)
- [ ] Academic language and terminology
- [ ] Legend/notes explaining symbols and patterns
- [ ] Colors accessible (not RGB-only, works in B&W print)
- [ ] Resolution sufficient (≥300 DPI for print)

---

## 🎨 Export Instructions

### For Word/Google Docs:
```
1. Generate PNG at https://www.plantuml.com/plantuml/uml/
2. Insert → Image → (PNG file)
3. Adjust size & caption
```

### For LaTeX/Overleaf:
```latex
\begin{figure}[h]
\centering
\includegraphics[width=0.95\textwidth]{PHYSICAL_ARCHITECTURE_UML.pdf}
\caption{Architecture physique du système (4 tiers)}
\label{fig:arch-physical}
\end{figure}

Voir la Figure \ref{fig:arch-physical}...
```

### For PowerPoint Presentation:
```
1. Export as PNG (transparent background)
2. Insert → Image → (PNG file)
3. Add speaker notes
```

---

## ✅ Quality Checklist

- [x] Diagrams follow UML 2.0 standards
- [x] Academic/formal style (no informal elements)
- [x] Clear separation of concerns
- [x] Proper notation (interfaces, inheritance, composition)
- [x] All major components included
- [x] External services visible
- [x] Database relationships clear
- [x] Communication patterns explicit
- [x] Scalability implied in design
- [x] Security considerations visible (JWT, API Keys)

---

## 📞 Support

If diagrams need adjustment:
1. Edit `.puml` file directly
2. Regenerate with PlantUML
3. Or provide feedback for manual adjustments

All diagrams are **version-controlled** and can be updated anytime.

