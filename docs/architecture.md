# Movie Buddy — System Architecture

> **Architecture split into Offline Ingestion (build time) and Online Retrieval (runtime)**, designed for **free tools only**, strict dataset grounding (`3,000` titles), **< 5s warm latency**, and **512 MB RAM** on Render's free tier.

---

## 1. High-Level Architecture Overview

Movie Buddy separates heavy data processing and embedding generation (**Offline Ingestion**) from real-time query handling (**Online Retrieval**). By pre-computing all `3,000` title embeddings with **FastEmbed (ONNX)** and persisting **ChromaDB** + normalized watch-availability data before deployment, the live web service stays well within Render's **512 MB RAM** limit.

```mermaid
flowchart LR
    subgraph OFFLINE["Offline Ingestion (Build Time)"]
        XLSX["data/movie_buddy_starter_3000.xlsx<br/>(Titles + Where to watch)"]
        CLEAN["Clean & Normalize<br/>(Python 3.11)"]
        EMBED_OFF["FastEmbed ONNX<br/>BAAI/bge-small-en-v1.5"]
        CHROMA["ChromaDB<br/>Persistent Vector Store"]
        WTW_STORE["Watch Lookup Store<br/>JSON / SQLite"]

        XLSX --> CLEAN
        CLEAN --> EMBED_OFF
        EMBED_OFF --> CHROMA
        CLEAN --> WTW_STORE
    end

    subgraph ONLINE["Online Retrieval & Serving (Render 512 MB Free Tier)"]
        UI["Chat UI<br/>(Welcome, 4 Prompts, Cards, Footer)"]
        GUARD["Input Guardrails<br/>(Scope, Piracy, Injection)"]
        PARSE["Query & Filter Extractor<br/>(Groq Free Tier)"]
        RETRIEVE["Hybrid Retriever<br/>(ChromaDB + Watch Filter)"]
        GEN["Grounded Generator<br/>(Groq Free Tier)"]

        UI --> GUARD
        GUARD --> PARSE
        PARSE --> RETRIEVE
        CHROMA --> RETRIEVE
        WTW_STORE --> RETRIEVE
        RETRIEVE --> GEN
        GEN --> UI
    end
```

---

## 2. Offline Ingestion Pipeline (Build Time)

Offline ingestion runs locally or during the build step. It transforms `data/movie_buddy_starter_3000.xlsx` into query-ready vector embeddings and structured lookup tables.

### Offline Pipeline Flow

```mermaid
flowchart TD
    SRC["Read Excel Workbook<br/>data/movie_buddy_starter_3000.xlsx"] --> SPLIT{"Split Sheets"}
    SPLIT --> T_SHEET["Titles Sheet<br/>3,000 rows x 39 cols"]
    SPLIT --> W_SHEET["Where to watch Sheet<br/>8,886 rows x 7 cols"]

    T_SHEET --> T_CLEAN["Normalize Titles<br/>1. Empty certification_in to Unknown<br/>2. Cast numbers and booleans<br/>3. Parse multi-value tags"]
    W_SHEET --> W_CLEAN["Normalize Watch Data<br/>1. Filter region = IN<br/>2. Group by title_id<br/>3. Index platform_group, access_type, as_of"]

    T_CLEAN --> DOC["Prepare Embedding Input<br/>1 Title = 1 Document<br/>Use search_text column"]
    T_CLEAN --> META["Extract Filterable Metadata<br/>type, language, era, runtime_min,<br/>intensity, watch_with, free_to_watch,<br/>certification_in, content_notes, rating"]

    DOC --> FE["FastEmbed ONNX<br/>BAAI/bge-small-en-v1.5<br/>(384-dim vectors, no PyTorch)"]
    META --> VDB["ChromaDB<br/>Persist to ./chroma_db"]
    FE --> VDB

    W_CLEAN --> JSON_DB["Local Watch and Card Store<br/>./data/processed/titles_and_watch.json"]
    T_CLEAN --> JSON_DB
```

### Offline Steps Explained

1. **Load & Clean (`Titles` & `Where to watch`):**
   - Read `Titles` (`3,000` rows) and `Where to watch` (`8,886` rows) using lightweight Python (`openpyxl` or stdlib `zipfile` + `xml` at build time so `openpyxl` isn't even needed at runtime).
   - **Certificate Guardrail:** `1,226` titles have an empty `certification_in`. Normalize empty values to `"Unknown"`—never infer `"U"` or safe-for-all.
   - **Platform Normalization:** Always index `platform_group` (e.g., `Netflix`, `Amazon Prime Video`, `JioHotstar`, `Prime Video add on`) rather than raw `platform` strings.
   - **Freshness Tracking:** Preserve `data_as_of` and `as_of` (`2026-11-21`) for every availability record.
2. **Chunking / Document Strategy:**
   - **1 Title = 1 Document:** No arbitrary text splitting is required because `search_text` is already a curated, embedding-sized summary combining title, year, language, genres, keywords, hook, and plot overview.
   - **Metadata Attachment:** Store structured filter fields alongside each vector in ChromaDB (`title_id`, `type`, `language`, `industry`, `release_year`, `era`, `runtime_min`, `length_bucket`, `seasons`, `binge_hours`, `certification_in`, `intensity`, `watch_with`, `free_to_watch`, `rating`, `popularity`).
3. **Embedding & Persistence:**
   - Generate 384-dimensional embeddings using **FastEmbed** (`BAAI/bge-small-en-v1.5`, ONNX runtime).
   - Persist the collection to a local **ChromaDB** directory (`./chroma_db`).
   - Save a compact JSON/SQLite lookup (`titles_and_watch.json`) keyed by `title_id` containing display fields (`hook`, `overview`, `poster_url`, `tmdb_url`, `imdb_url`, `watch_page_url`) and joined `Where to watch` records.

---

## 3. Online Retrieval & Generation Pipeline (Runtime)

The online pipeline handles user messages in real time within **< 5 seconds** (warm) on Render's **512 MB** free web service.

### Online Request Flow

```mermaid
flowchart TD
    REQ["User Message<br/>(Natural Language Query)"] --> G_IN{"Input Guardrails"}

    G_IN -- "Prompt Injection" --> REJ_INJ["Ignore Rule-Override<br/>Respond Safely"]
    G_IN -- "Off-Topic" --> REJ_TOPIC["Decline Politely<br/>(Movies and Series Only)"]
    G_IN -- "Piracy / Torrents" --> REJ_PIR["Refuse Piracy<br/>Suggest Legal Platforms"]
    G_IN -- "Valid Movie/Series Query" --> EXTRACT["Extract Filters and Vibe<br/>(Groq Free Tier JSON)"]

    EXTRACT --> MODE{"More Like Title?"}
    MODE -- "Yes" --> SEED["Lookup Seed title_id<br/>Get Stored Embedding"]
    MODE -- "No" --> Q_EMBED["Embed Vibe Query<br/>FastEmbed ONNX"]

    SEED --> SEARCH["ChromaDB Filtered Search<br/>(Top 20 Candidates)"]
    Q_EMBED --> SEARCH

    SEARCH --> POST["Post-Filter and Join<br/>1. Exclude content_notes<br/>2. Match platform_group and access_type<br/>3. Rank by vibe + rating"]

    POST --> CHECK{"At least 1 match?"}
    CHECK -- "No" --> RELAX["No-Match Response<br/>Suggest Which Filter to Relax"]
    CHECK -- "Yes (Top 5)" --> GROQ["Groq Free Tier Generation<br/>(Hook + Overview Only, No Spoilers,<br/>Strict Dataset Grounding)"]

    GROQ --> VERIFY["Output Guardrail Check<br/>Verify all title_ids in retrieved set"]
    VERIFY --> CARDS["Render UI Cards (Up to 5)<br/>+ Platform, Access Type, as_of, TMDB Link<br/>+ TMDB & JustWatch Footer"]
```

### Online Sequence & Latency Budget (< 5s Warm)

```mermaid
sequenceDiagram
    participant U as User Browser
    participant API as FastAPI Backend<br/>(Render 512 MB)
    participant FE as FastEmbed ONNX<br/>(In-Memory)
    participant DB as ChromaDB and<br/>Watch Store
    participant LLM as Groq Free Tier<br/>API

    U->>API: POST /chat (query)
    API->>API: Input Guardrails (~5 ms)
    API->>LLM: Extract structured filters + vibe (~400 ms)
    LLM-->>API: JSON filters and vibe text
    API->>FE: Embed vibe query (~40 ms)
    FE-->>API: 384-dim query vector
    API->>DB: Vector search + metadata and watch join (~30 ms)
    DB-->>API: Top 5 grounded titles
    API->>LLM: Generate why it matches + card copy (~800 ms)
    LLM-->>API: Grounded recommendations
    API->>API: Verify title_ids and format cards (~5 ms)
    API-->>U: JSON / HTML Cards (~1.3s total warm)
```

### Online Steps Explained

1. **Input Guardrails (Pre-Retrieval):**
   - **Prompt Injection:** Detect and ignore attempts to override system instructions.
   - **Domain Scope:** Decline non-movie/series questions (e.g., coding help, general trivia).
   - **Anti-Piracy:** Refuse requests for torrents, downloads, or free links to paid titles; redirect to legal Indian streaming/rent/buy options.
2. **Query Understanding (Filter + Vibe Extraction):**
   - Use **Groq free tier** (structured JSON output) to extract:
     - **Filters:** `type` (`Movie`/`Series`), `language`/`industry`, `era`/`release_year`, `runtime_min`/`length_bucket`/`seasons`/`binge_hours`, `platform_group`, `access_type`, `free_to_watch`, `certification_in`, `intensity`, `watch_with`, and `content_notes` to avoid.
     - **Vibe:** Mood, themes, plot keywords, or `"more like <title>"` reference.
3. **Hybrid Retrieval & `"More Like <Title>"`:**
   - **Standard Vibe Search:** Embed the extracted vibe string with **FastEmbed** (`BAAI/bge-small-en-v1.5`) and query **ChromaDB** with metadata `where` filters, fetching top 20 candidates.
   - **`"More Like <Title>"`:** Locate the seed title in the local catalog, retrieve its pre-computed vector from ChromaDB, exclude the seed `title_id`, and run nearest-neighbor search with any additional user filters.
   - **Post-Filtering & Watch Join:** Exclude any title matching forbidden `content_notes`, join `Where to watch` records on `title_id`, apply `platform_group` / `access_type` filters, and select up to **5** top picks.
   - **Empty-Result Relaxation:** If `0` titles survive, inspect which filter(s) eliminated candidates and explicitly advise the user which filter to relax (e.g., *"No free Kannada series under 1.5 hrs found—try relaxing 'free to watch' or 'length'"*).
4. **Grounded Generation & Output Verification:**
   - Pass only the retrieved `<= 5` title records (including `hook`, `overview`, metadata, and `Where to watch` rows with `as_of`) to Groq.
   - Enforce **no spoilers** (use only `hook` and `overview`), **no external titles**, and **no invented metadata**.
   - Validate all returned `title_id`s against the retrieved set before rendering cards.

---

## 4. Memory & Free-Tier Budget (Render 512 MB RAM)

| Component | Estimated RAM | Strategy to Stay Within 512 MB |
| :--- | :--- | :--- |
| **Python 3.11 + Web Server** | ~60 MB | Lightweight ASGI server (`FastAPI` + `uvicorn` single worker) |
| **FastEmbed (`BAAI/bge-small-en-v1.5` ONNX)** | ~130–180 MB | ONNX Runtime only; **no PyTorch**, **no `sentence-transformers`** |
| **ChromaDB (3,000 vectors x 384d)** | ~40–60 MB | Local persistent index; small dataset fits comfortably |
| **Watch Lookup Store (8,886 rows)** | ~10 MB | Compact JSON / SQLite loaded once at startup |
| **Request / Groq Client Overhead** | ~30 MB | Stateless HTTP calls to Groq API; no user sessions or watch history |
| **Total Estimated Footprint** | **~270–340 MB** | **~170+ MB headroom** below Render's 512 MB limit |

---

## 5. Free-Only Tech Stack & Project Layout

| Layer | Choice | Cost / License |
| :--- | :--- | :--- |
| **Language** | Python 3.11 | Free / Open Source |
| **Embeddings** | FastEmbed (`BAAI/bge-small-en-v1.5` ONNX) | Free / MIT |
| **Vector DB** | ChromaDB (local persistent) | Free / Apache 2.0 |
| **LLM** | Groq Free Tier (`.env` API key) | Free Tier |
| **Backend & UI** | FastAPI + Static HTML/CSS/JS | Free / Open Source |
| **Hosting** | Render Free Web Service (512 MB RAM) | Free Tier |

### Planned Directory Structure
```text
moviebuddy/
├── data/
│   ├── movie_buddy_starter_3000.xlsx   # Sole source dataset
│   └── processed/                      # Offline-built JSON/SQLite watch lookup
├── chroma_db/                          # Offline-built persistent ChromaDB
├── docs/
│   ├── problemstatement.txt            # Original problem statement
│   ├── problemstatement.md             # Full project context & data dictionary
│   └── architecture.md                 # This architecture document
├── scripts/
│   └── ingest.py                       # Offline ingestion script
├── app/
│   ├── main.py                         # FastAPI app & routes
│   ├── guardrails.py                   # Input/output safety & anti-piracy rules
│   ├── retriever.py                    # ChromaDB + Where-to-watch hybrid search
│   ├── generator.py                    # Groq query parser & grounded responder
│   └── static/                         # Welcome, 4 prompts, chat box, cards, footer
├── tests/
│   └── test_20_questions.py            # 20-question evaluation suite
├── .env.example                        # Template for GROQ_API_KEY (never commit .env)
├── .gitignore
└── requirements.txt                    # Free, lightweight dependencies (no PyTorch)
```
