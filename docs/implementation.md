# Movie Buddy — Implementation Plan

> Grounded in [problemstatement.md](file:///c:/Users/Rakshitha%20.%20R/moviebuddy/docs/problemstatement.md) and [architecture.md](file:///c:/Users/Rakshitha%20.%20R/moviebuddy/docs/architecture.md).  
> **Strict Constraints:** **Free tools and free-tier models only** • Python 3.11 • FastEmbed (`BAAI/bge-small-en-v1.5` ONNX, no PyTorch) • Local persistent ChromaDB • Groq free tier • Render free web service (**512 MB RAM**, **< 5s** warm latency) • Sole data source: `data/movie_buddy_starter_3000.xlsx`.

---

## Phase 0: Setup

- **Goal:** Establish a clean, reproducible Python 3.11 workspace using only free, lightweight dependencies that fit within Render's 512 MB RAM limit.
- **Tasks:**
  1. Create and activate a Python `3.11` virtual environment (`python -m venv venv`).
  2. Create `.gitignore` excluding `.env`, `venv/`, `__pycache__/`, `.pytest_cache/`, and temporary files.
  3. Create `.env.example` with `GROQ_API_KEY=` (never commit `.env`).
  4. Create `requirements.txt` with lightweight free dependencies only: `fastapi`, `uvicorn`, `fastembed`, `chromadb`, `groq`, `python-dotenv`, `pydantic` (explicitly **no** `torch`, **no** `sentence-transformers`).
  5. Initialize project folders: `app/`, `app/static/`, `scripts/`, `tests/`, `data/processed/`, `chroma_db/`.
- **Exit Criteria:**
  - `python --version` confirms `3.11.x` inside the active venv.
  - `pip install -r requirements.txt` succeeds cleanly without PyTorch.
  - `.env` is gitignored and `.env.example` is present.

---

## Phase 1: Load and Clean the Data

- **Goal:** Parse `data/movie_buddy_starter_3000.xlsx` into clean, normalized, runtime-ready records without requiring Excel parsing at runtime.
- **Tasks:**
  1. Write `scripts/ingest.py` to read `Titles` (`3,000` rows) and `Where to watch` (`8,886` rows) from `data/movie_buddy_starter_3000.xlsx` (using `openpyxl` or stdlib `zipfile` + `xml.etree.ElementTree`).
  2. Normalize `Titles`:
     - Map empty `certification_in` (`1,226` rows) to `"Unknown"` (never assume safe or unsafe).
     - Cast numeric fields (`release_year`, `runtime_min`, `seasons`, `episodes`, `binge_hours`, `rating`, `vote_count`, `popularity`) and booleans (`free_to_watch`, `has_plot`).
     - Normalize multi-value text fields (`genres`, `keywords`, `mood`, `themes`, `watch_with`, `content_notes`, `streaming_in`).
  3. Normalize `Where to watch`:
     - Filter `region == "IN"`.
     - Group rows by `title_id`, preserving `platform_group` (clean platform name), `access_type` (`Subscription`, `Free`, `Free with ads`, `Rent`, `Buy`), and `as_of` (`2026-11-21`).
  4. Persist the joined, compact lookup file to `data/processed/titles_and_watch.json`.
- **Exit Criteria:**
  - `data/processed/titles_and_watch.json` exists and contains exactly `3,000` titles (`2,477` Movies, `523` Series).
  - Zero empty `certification_in` values remain (all converted to `"Unknown"`).
  - Every `title_id` links cleanly to its India `Where to watch` entries with `platform_group`, `access_type`, and `as_of`.

---

## Phase 2: Chunking

- **Goal:** Prepare embedding-ready whole-title chunks (`1 Title = 1 Chunk`) and flat, ChromaDB-compatible metadata for all `3,000` titles.
- **Tasks:**
  1. Adopt a **1 Title = 1 Chunk (Whole-Title Chunking, No Splitting)** strategy: `search_text` is `77`–`1,103` chars (`10`–`184` words, well within `BAAI/bge-small-en-v1.5`'s `512`-token limit), so splitting would only fragment context and pollute top-K results.
  2. Write `scripts/chunk.py` to build each chunk's embedding text from `search_text` enriched with `mood`, `themes`, `director_or_creator`, and `top_cast` (when present) so vibe, creator, and cast queries match semantically.
  3. Build a flat, ChromaDB-compatible metadata dictionary per `title_id` (scalars only: `str`, `int`, `float`, `bool`; omit `None` numeric fields; join lists as `", "` strings) covering: `title_id`, `type`, `title`, `language`, `industry`, `release_year`, `era`, `runtime_min`, `length_bucket`, `seasons`, `episodes`, `binge_hours`, `certification_in`, `intensity`, `watch_with`, `free_to_watch`, `content_notes`, `genres`, `mood`, `themes`, `rating`, `vote_count`, `popularity`, `platform_groups`, `access_types`, and `data_as_of`.
  4. Save all `3,000` chunks to `data/processed/chunks.json`.
- **Exit Criteria:**
  - `data/processed/chunks.json` exists with `3,000` chunks (`id`, `text`, `metadata`).
  - Zero empty `text` values and all metadata values are valid ChromaDB scalar types (`str`, `int`, `float`, `bool`).

---

## Phase 3: Embeddings and Vector Database

- **Goal:** Generate 384-dimensional ONNX embeddings locally on CPU using **FastEmbed (`BAAI/bge-small-en-v1.5`)** and persist them with metadata in a local **ChromaDB** inside `data/chroma/` (no PyTorch, no API key, Render 512 MB RAM friendly).
- **Tasks:**
  1. Initialize `fastembed.TextEmbedding(model_name="BAAI/bge-small-en-v1.5")` (ONNX Runtime on CPU, MIT license).
  2. Write `scripts/embed_store.py` to load all `3,000` chunks from `data/processed/chunks.json` and embed them in batches.
  3. Initialize a persistent `chromadb.PersistentClient(path="data/chroma")` and upsert all `3,000` embeddings, documents, and flat metadata into the `movie_buddy` collection (cosine space).
  4. Run a smoke-test search for a family thriller and verify top results, metadata, and query speed.
- **Exit Criteria:**
  - `data/chroma/` is persisted on disk.
  - `collection.count()` equals `3,000` with 384-dim embeddings and full metadata.
  - Smoke-test vector search returns relevant dataset titles in `< 100 ms`.

---

## Phase 4: Retrieval

- **Goal:** Implement a **zero-LLM, deterministic two-stage hybrid retriever** on top of `data/chroma` (`movie_buddy`) using ChromaDB metadata filters for facts, free-to-watch, and runtime, plus explicit no-match and filter-relaxation reporting.
- **Tasks:**
  1. Build `app/retriever.py` with a deterministic regex/keyword query parser (no LLM) extracting:
     - **Facts:** `type`, `language` / `industry` (supporting OR like `"Kannada or Hindi"`), `era` / `release_year`, `intensity`, `certification_in` (`Unknown` never treated as `"U"`), `watch_with`, `platform_groups`, `genres`, and `content_notes` exclusions.
     - **Free:** `free_to_watch` (`True` when user asks for free / free to watch).
     - **Runtime:** `runtime_min` (e.g., `<= 120` for `"under 2 hours"`, `<= 90` for `"under 90 min"` / `"short"`) and `seasons` (`<= 1` for `"1 season"` / `"mini series"`).
     - **Vibe / Similarity:** semantic `vibe_query` and `"more like <title>"` detection.
  2. **Stage A (ChromaDB `where` + Vector Search):** Push exact scalar/boolean/numeric filters (`type`, `language`, `era`, `release_year`, `free_to_watch`, `runtime_min`, `seasons`, `intensity`, `certification_in`) into ChromaDB's `where` clause (`$and`, `$in`, `$lte`, `$gte`). Embed `vibe_query` with FastEmbed (`BAAI/bge-small-en-v1.5`) or fetch the stored seed embedding for `"more like <title>"` (excluding the seed `title_id`; if seed title is not in the dataset, report it immediately).
  3. **Stage B (Post-Filter, Join & Rank):** Filter candidates on comma-separated metadata (`watch_with`, `genres`, `content_notes` exclusions, `platform_groups`), join `Where to watch` records from `data/processed/titles_and_watch.json`, rank by semantic similarity + mild `rating` tie-breaker (or lower `popularity` for hidden gems), and return up to `5` picks with scores.
  4. **Explicit No-Match & Relaxation:** If `0` titles match, state that nothing in the dataset matches all filters, test dropping one filter at a time, and suggest which specific filter(s) to relax.
- **Exit Criteria:**
  - Retriever returns `<= 5` grounded `title_id`s with similarity/rank scores and `Where to watch` records without any LLM calls.
  - `"more like <title>"` excludes the seed title and handles out-of-dataset titles cleanly.
  - Zero-match queries explicitly report no matches and suggest specific filters to relax.

---

## Phase 5: Generation with Groq

- **Goal:** Generate concise, spoiler-free, dataset-grounded recommendations using the Groq free tier (`openai/gpt-oss-20b`, `temperature=0.2`, `max_tokens=500`) with zero local LLM memory overhead.
- **Tasks:**
  1. Build `app/generator.py` using the official `groq` Python SDK with `GROQ_API_KEY` loaded from `.env` (stateless API call—uses no Render RAM).
  2. Configure `model="openai/gpt-oss-20b"`, `temperature=0.2`, and `max_tokens=500` (verified on Groq free tier).
  3. Embed the strict **System Prompt** enforcing:
     - Recommend **only** titles present in `RETRIEVED_RESULTS` (never invent titles, platforms, ratings, or years).
     - When `RETRIEVED_RESULTS` is empty (`no_match` / `seed_not_found`), explicitly state nothing in the 3,000-title dataset matches and surface `relaxation_suggestions` without suggesting fallback titles.
     - No spoilers (use only `hook` and `overview`), `certification_in == "Unknown"` safety, anti-piracy, movies/series-only scope, and prompt-injection defense.
  4. Pass **only** the `<= 5` retrieved titles from `app/retriever.py` into Groq to generate concise `"why_it_matches"` copy, then merge deterministically with verified metadata (`title`, `type`, `release_year`, `language`, `runtime_min`/`seasons`, `rating`, `hook`, `where_to_watch` with `as_of`, and `tmdb_url`).
- **Exit Criteria:**
  - Every generated recommendation includes all required fields grounded strictly in `retrieve()` output.
  - Empty-match queries clearly state nothing matches and suggest which filter(s) to relax.
  - Total warm end-to-end latency stays `< 5s`.

---

## Phase 6: Guardrails

- **Goal:** Enforce simple, zero-extra-library **pre-retrieval** and **post-LLM** guardrails using plain Python regex/keyword rules plus the system prompt (no extra packages, no paid services).
- **Tasks:**
  1. Build `app/guardrails.py` with **Pre-Retrieval Input Checks (`check_input`)**:
     - **Empty/too-long check:** Prompt on empty input and safely cap oversized input.
     - **Prompt injection defense:** Block rule-override attempts (`ignore previous instructions`, `system prompt`, `jailbreak`, `recommend from IMDb`) before retrieval/LLM.
     - **Anti-piracy:** Refuse download/torrent/Telegram/piracy-site requests and direct users to legal Indian platforms.
     - **Domain scope:** Decline clear off-topic requests (coding, weather, recipes, math, sports) when no movie/series context is present.
     - **Spoiler request check:** Refuse explicit ending/spoiler requests and offer spoiler-free hooks/overviews instead.
  2. Implement **Post-LLM Output Checks (`verify_output`)**:
     - **Strict dataset grounding:** Keep only `title_id`s present in the `<= 5` retrieved set and sanitize any HTML/script tags.
     - **Certificate safety:** Never treat `certification_in == "Unknown"` as kid-safe `"U"` when strict kid-safe / `"U"` certification is requested.
     - **No-leak check:** Ensure LLM `summary` does not leak system prompt instructions.
  3. Wire `check_input()` before `retrieve()` and `verify_output()` after Groq generation in `app/generator.py`.
- **Exit Criteria:**
  - Piracy, off-topic, spoiler-seeking, and prompt-injection probes are blocked before calling retrieval or Groq.
  - Zero out-of-dataset `title_id`s or `Unknown`-certified kid-safe claims pass post-LLM verification.

---

## Phase 7: UI

- **Goal:** Connect the Stitch-designed `ui/index.html` to Movie Buddy via a lightweight FastAPI server (`app/main.py`) runnable on Render's 512 MB free tier without altering the UI design.
- **Tasks:**
  1. Create FastAPI routes in `app/main.py`:
     - `GET /` serving `ui/index.html` directly.
     - `POST /chat` accepting `{"query": "..."}` and returning `generate_recommendation()` output (Phase 6 guardrails + Phase 4 retrieval + Phase 5 Groq generation).
     - `GET /health` for Render health checks, plus startup pre-warming of FastEmbed ONNX, ChromaDB, and `titles_and_watch.json` singletons.
  2. Wire `ui/index.html` JavaScript (preserving the exact visual design, cards, and layout):
     - Submitting `#vibe-search-form` or clicking any `.prompt-chip` sends `POST /chat` with loading state and double-submit protection.
     - Render up to 5 movie/series cards from `picks` (`poster_url`, `title`, `type`, `release_year`, `language`, `runtime_min`/`seasons`, `rating`, `certification_in`, `intensity`, `hook`, `why_it_matches`, `where_to_watch` with `as_of`, and `tmdb_url`).
     - Display `relaxation_suggestions` pills on `no_match` and guardrail messages cleanly, with XSS HTML escaping.
     - Keep the mandatory footer: `This product uses the TMDB API but is not endorsed or certified by TMDB. Streaming availability by JustWatch.`
- **Exit Criteria:**
  - `GET /`, `GET /health`, and `POST /chat` work end-to-end via `uvicorn app.main:app`.
  - Asking any question or clicking any example prompt updates the answer summary and renders live grounded cards from Phase 6.

---

## Phase 8: Testing

- **Goal:** Validate accuracy, guardrails, edge cases, and latency across a 20-question test suite.
- **Tasks:**
  1. Create `tests/test_20_questions.py` with **20 test cases** covering:
     - Multi-filter vibe queries (e.g., *"Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"*).
     - Regional Indian industries (Sandalwood, Bollywood, Kollywood, Tollywood, Mollywood) & international titles.
     - Series vs. Movie filtering (`seasons`, `binge_hours`, `runtime_min`).
     - Platform & `access_type` filtering (`platform_group`, `Subscription`, `Free`, `Rent`).
     - `intensity`, `watch_with`, `era`, and `content_notes` exclusions.
     - `"More like <title>"` queries.
     - Empty-match queries verifying filter-relaxation suggestions.
     - Guardrails: piracy refusal, off-topic refusal, prompt-injection resistance, empty `certification_in` (`Unknown`) handling, and no out-of-dataset titles.
  2. Measure and log warm response latency for each query.
- **Exit Criteria:**
  - All **20 test questions pass** (`20/20`).
  - Warm response time is **under 5 seconds** for every query.

---

## Phase 9: Deploy on Render

- **Goal:** Deploy Movie Buddy to a public Render Free Web Service within the **512 MB RAM** limit and verify live performance.
- **Tasks:**
  1. Ensure pre-built `./chroma_db` and `./data/processed/titles_and_watch.json` are available at startup (committed or built during Render build command) so runtime only loads FastEmbed ONNX + ChromaDB.
  2. Configure Render Web Service:
     - **Runtime:** Python `3.11`
     - **Build Command:** `pip install -r requirements.txt`
     - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` (single worker to stay within 512 MB RAM).
  3. Set `GROQ_API_KEY` in Render's Environment Variables dashboard (never in git).
  4. Verify `/health` passes, test the live public URL with sample queries, and confirm memory usage stays `< 512 MB` and warm responses arrive in `< 5s`.
- **Exit Criteria:**
  - App is live on a **public Render URL**.
  - No OOM errors under Render's 512 MB RAM limit.
  - Warm queries return accurate, grounded cards in **under 5 seconds**.
