"""Phase 4: Zero-LLM deterministic two-stage hybrid retriever using ChromaDB + FastEmbed."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import chromadb
from dotenv import load_dotenv
from fastembed import TextEmbedding

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

CHROMA_DIR = ROOT / os.getenv("CHROMA_DIR", "data/chroma")
TITLES_PATH = ROOT / "data" / "processed" / "titles_and_watch.json"
COLLECTION_NAME = os.getenv("CHROMA_COLLECTION", "movie_buddy")
MODEL_NAME = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")

LANGUAGE_ALIASES: dict[str, str] = {
    "english": "English",
    "hollywood": "English",
    "hindi": "Hindi",
    "bollywood": "Hindi",
    "kannada": "Kannada",
    "sandalwood": "Kannada",
    "tamil": "Tamil",
    "kollywood": "Tamil",
    "telugu": "Telugu",
    "tollywood": "Telugu",
    "malayalam": "Malayalam",
    "mollywood": "Malayalam",
    "korean": "Korean",
    "japanese": "Japanese",
    "spanish": "Spanish",
    "french": "French",
}

PLATFORM_ALIASES: dict[str, str] = {
    "netflix": "Netflix",
    "amazon prime": "Amazon Prime Video",
    "prime video": "Amazon Prime Video",
    "jiohotstar": "JioHotstar",
    "hotstar": "JioHotstar",
    "disney+ hotstar": "JioHotstar",
    "zee5": "ZEE5",
    "sonyliv": "SonyLIV",
    "sony liv": "SonyLIV",
    "youtube": "YouTube",
    "sun nxt": "Sun NXT",
    "mx player": "MX Player",
    "apple tv": "Apple TV",
    "lionsgate play": "Lionsgate Play",
    "aha": "aha",
}

GENRE_KEYWORDS: dict[str, str] = {
    "thriller": "Thriller",
    "mystery": "Mystery",
    "comedy": "Comedy",
    "drama": "Drama",
    "romance": "Romance",
    "romantic": "Romance",
    "action": "Action",
    "horror": "Horror",
    "sci-fi": "Science Fiction",
    "science fiction": "Science Fiction",
    "crime": "Crime",
    "animation": "Animation",
    "animated": "Animation",
    "documentary": "Documentary",
    "adventure": "Adventure",
}


@dataclass
class QueryFilters:
    """Structured constraints parsed deterministically from a user query."""

    raw_query: str
    vibe_query: str
    type: str | None = None
    languages: list[str] = field(default_factory=list)
    era: str | None = None
    min_year: int | None = None
    max_year: int | None = None
    max_runtime_min: float | None = None
    max_seasons: int | None = None
    free_to_watch: bool | None = None
    intensity: str | None = None
    certification_in: str | None = None
    watch_with: str | None = None
    platforms: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    avoid_content_notes: list[str] = field(default_factory=list)
    hidden_gem: bool = False
    more_like_title: str | None = None


@lru_cache(maxsize=1)
def _get_embedder() -> TextEmbedding:
    return TextEmbedding(model_name=MODEL_NAME)


@lru_cache(maxsize=1)
def _get_collection() -> chromadb.Collection:
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return client.get_collection(name=COLLECTION_NAME)


@lru_cache(maxsize=1)
def _get_titles_map() -> dict[str, dict[str, Any]]:
    titles = json.loads(TITLES_PATH.read_text(encoding="utf-8"))
    return {t["title_id"]: t for t in titles}


def parse_query(query: str) -> QueryFilters:
    """Deterministically parse facts, free, runtime, and vibe from a natural-language query."""
    q = query.strip()
    ql = q.lower()
    filters = QueryFilters(raw_query=q, vibe_query=q)

    # More like <title>
    m_like = re.search(r"(?:more\s+like|similar\s+to)\s+['\"]?([^,.;?!]+)['\"]?", ql)
    if m_like:
        # Stop at common filter connectors if user chained them (e.g., "more like KGF but in Hindi")
        candidate_title = re.split(r"\b(?:but|in|on|under|with|for)\b", m_like.group(1))[0].strip()
        if candidate_title:
            filters.more_like_title = candidate_title

    # Content type
    if re.search(r"\b(series|tv\s*shows?|shows?|web\s*series|mini\s*series)\b", ql):
        filters.type = "Series"
    elif re.search(r"\b(movies?|films?)\b", ql):
        filters.type = "Movie"

    # Languages / industries
    langs: list[str] = []
    for alias, lang in LANGUAGE_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", ql) and lang not in langs:
            langs.append(lang)
    filters.languages = langs

    # Era / Year
    m_era = re.search(r"\b(19\d0|20\d0)s\b", ql)
    if m_era:
        filters.era = f"{m_era.group(1)}s"
    elif re.search(r"\b90s\b", ql):
        filters.era = "1990s"
    elif re.search(r"\b80s\b", ql):
        filters.era = "1980s"

    m_after = re.search(r"\b(?:after|since|from)\s+(19\d{2}|20\d{2})\b", ql)
    if m_after:
        filters.min_year = int(m_after.group(1))
    m_before = re.search(r"\b(?:before|until)\s+(19\d{2}|20\d{2})\b", ql)
    if m_before:
        filters.max_year = int(m_before.group(1))

    # Runtime / length
    m_hrs = re.search(r"\b(?:under|less\s+than|below|max)\s+(\d+(?:\.\d+)?)\s*(?:hrs?|hours?)\b", ql)
    m_min = re.search(r"\b(?:under|less\s+than|below|max)\s+(\d+)\s*(?:mins?|minutes?)\b", ql)
    if m_hrs:
        filters.max_runtime_min = float(m_hrs.group(1)) * 60.0
    elif m_min:
        filters.max_runtime_min = float(m_min.group(1))
    elif re.search(r"\bshort\b", ql):
        filters.max_runtime_min = 90.0

    m_seasons = re.search(r"\b(\d+)\s*seasons?\b", ql)
    if m_seasons:
        filters.max_seasons = int(m_seasons.group(1))
    elif re.search(r"\bmini\s*series\b", ql):
        filters.max_seasons = 1

    # Free to watch
    if re.search(r"\b(free\s+to\s+watch|for\s+free|free|without\s+paying)\b", ql):
        filters.free_to_watch = True

    # Intensity
    if re.search(r"\b(light|lighthearted|feel\s*good|chill|easy)\b", ql):
        filters.intensity = "Light"
    elif re.search(r"\b(heavy|dark|intense|gritty)\b", ql):
        filters.intensity = "Heavy"

    # Certification
    if re.search(r"\b(u\s+certified|u\s+certificate|kids\s+safe)\b", ql):
        filters.certification_in = "U"
    elif re.search(r"\bua\s+certified\b", ql):
        filters.certification_in = "UA"
    elif re.search(r"\badults?\s+only\b", ql):
        filters.certification_in = "A"

    # Watch with
    for ww in ("family", "friends", "date", "alone"):
        if re.search(rf"\b{ww}\b", ql):
            filters.watch_with = ww.capitalize()
            break

    # Platforms
    plats: list[str] = []
    for alias, pgroup in PLATFORM_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", ql) and pgroup not in plats:
            plats.append(pgroup)
    filters.platforms = plats

    # Genres
    genres: list[str] = []
    for kw, genre in GENRE_KEYWORDS.items():
        if re.search(rf"\b{re.escape(kw)}\b", ql) and genre not in genres:
            genres.append(genre)
    filters.genres = genres

    # Content notes exclusions
    avoid: list[str] = []
    if re.search(r"\b(?:no|without|avoid)\s+gore\b", ql):
        avoid.append("Gore")
    if re.search(r"\b(?:no|without|avoid)\s+violence\b", ql):
        avoid.append("Violence")
    if re.search(r"\b(?:no|without|avoid)\s+(?:nudity|sexual(?:\s+content)?)\b", ql):
        avoid.append("Sexual content")
    if re.search(r"\b(?:no|without|avoid)\s+drugs\b", ql):
        avoid.append("Drugs")
    if re.search(r"\b(?:no|without|avoid)\s+(?:strong\s+language|swearing|profanity)\b", ql):
        avoid.append("Strong language")
    filters.avoid_content_notes = avoid

    if re.search(r"\b(hidden\s+gems?|underrated)\b", ql):
        filters.hidden_gem = True

    return filters


def build_chroma_where(f: QueryFilters, skip: set[str] | None = None) -> dict[str, Any] | None:
    """Build a ChromaDB metadata `where` clause for exact facts, free, and runtime."""
    skip = skip or set()
    clauses: list[dict[str, Any]] = []

    if f.type and "type" not in skip:
        clauses.append({"type": f.type})
    if f.languages and "languages" not in skip:
        if len(f.languages) == 1:
            clauses.append({"language": f.languages[0]})
        else:
            clauses.append({"language": {"$in": f.languages}})
    if f.era and "era" not in skip:
        clauses.append({"era": f.era})
    if f.min_year is not None and "year" not in skip:
        clauses.append({"release_year": {"$gte": f.min_year}})
    if f.max_year is not None and "year" not in skip:
        clauses.append({"release_year": {"$lte": f.max_year}})
    if f.max_runtime_min is not None and "runtime" not in skip:
        clauses.append({"runtime_min": {"$lte": f.max_runtime_min}})
    if f.max_seasons is not None and "seasons" not in skip:
        clauses.append({"seasons": {"$lte": f.max_seasons}})
    if f.free_to_watch is True and "free" not in skip:
        clauses.append({"free_to_watch": True})
    if f.intensity and "intensity" not in skip:
        clauses.append({"intensity": f.intensity})
    if f.certification_in and "certification" not in skip:
        clauses.append({"certification_in": f.certification_in})

    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def _find_seed_title(title_query: str) -> dict[str, Any] | None:
    """Case-insensitive lookup against title and original_title."""
    titles_map = _get_titles_map()
    tq = title_query.strip().lower()
    for t in titles_map.values():
        if t["title"].lower() == tq or t["original_title"].lower() == tq:
            return t
    for t in titles_map.values():
        if tq in t["title"].lower():
            return t
    return None


def _passes_post_filters(
    meta: dict[str, Any], f: QueryFilters, skip: set[str] | None = None
) -> bool:
    skip = skip or set()

    if f.watch_with and "watch_with" not in skip:
        if f.watch_with not in meta.get("watch_with", ""):
            return False

    if f.genres and "genres" not in skip:
        meta_genres = meta.get("genres", "")
        if not any(g in meta_genres for g in f.genres):
            return False

    if f.platforms and "platforms" not in skip:
        meta_plats = meta.get("platform_groups", "")
        if not any(p in meta_plats for p in f.platforms):
            return False

    if f.avoid_content_notes and "avoid" not in skip:
        notes = meta.get("content_notes", "")
        if any(bad in notes for bad in f.avoid_content_notes):
            return False

    # Guardrail: empty certification_in was mapped to Unknown; never treat Unknown as kid-safe U
    if f.watch_with == "Family" and "Gore" in meta.get("content_notes", ""):
        return False

    return True


def _run_vector_search(
    query_vec: list[float],
    f: QueryFilters,
    skip: set[str] | None = None,
    exclude_id: str | None = None,
    n_results: int = 80,
) -> list[dict[str, Any]]:
    collection = _get_collection()
    titles_map = _get_titles_map()
    where_clause = build_chroma_where(f, skip=skip)

    res = collection.query(
        query_embeddings=[query_vec],
        n_results=n_results,
        where=where_clause,
        include=["metadatas", "distances"],
    )

    candidates: list[dict[str, Any]] = []
    if not res["metadatas"] or not res["metadatas"][0]:
        return candidates

    for meta, dist in zip(res["metadatas"][0], res["distances"][0]):
        tid = meta["title_id"]
        if exclude_id and tid == exclude_id:
            continue
        if not _passes_post_filters(meta, f, skip=skip):
            continue

        sim = max(0.0, 1.0 - float(dist))
        rating = float(meta.get("rating") or 0.0)
        pop = float(meta.get("popularity") or 0.0)

        if f.hidden_gem:
            score = sim * 0.7 + (rating / 10.0) * 0.25 - min(pop / 500.0, 0.2)
        else:
            score = sim * 0.85 + (rating / 10.0) * 0.15

        full = titles_map[tid]
        candidates.append(
            {
                "title_id": tid,
                "title": full["title"],
                "type": full["type"],
                "language": full["language"],
                "release_year": full["release_year"],
                "runtime_min": full["runtime_min"],
                "seasons": full["seasons"],
                "rating": full["rating"],
                "certification_in": full["certification_in"],
                "intensity": full["intensity"],
                "genres": full["genres"],
                "hook": full["hook"],
                "overview": full["overview"],
                "where_to_watch": [
                    {
                        "platform": w["platform_group"],
                        "access_type": w["access_type"],
                        "as_of": w["as_of"],
                    }
                    for w in full["where_to_watch"]
                ],
                "tmdb_url": full["tmdb_url"],
                "poster_url": full["poster_url"],
                "similarity": round(sim, 4),
                "score": round(score, 4),
            }
        )

    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates


def _suggest_relaxations(
    query_vec: list[float], f: QueryFilters, exclude_id: str | None = None
) -> list[str]:
    """Identify which single filter, when dropped, yields matches."""
    candidates_to_drop = [
        ("free", f.free_to_watch is True, "Remove 'free to watch'"),
        ("runtime", f.max_runtime_min is not None, f"Relax runtime limit (>{int(f.max_runtime_min or 0)} min)"),
        ("platforms", bool(f.platforms), f"Remove platform filter ({', '.join(f.platforms)})"),
        ("languages", bool(f.languages), f"Expand language beyond {', '.join(f.languages)}"),
        ("era", f.era is not None, f"Remove era filter ({f.era})"),
        ("intensity", f.intensity is not None, f"Remove intensity filter ({f.intensity})"),
        ("watch_with", f.watch_with is not None, f"Remove 'watch with {f.watch_with}' filter"),
        ("type", f.type is not None, f"Allow both Movies and Series"),
    ]
    suggestions: list[str] = []
    active_labels: list[str] = []
    for key, active, label in candidates_to_drop:
        if not active:
            continue
        active_labels.append(label)
        hits = _run_vector_search(query_vec, f, skip={key}, exclude_id=exclude_id, n_results=30)
        if hits:
            suggestions.append(f"{label} ({len(hits)} match{'es' if len(hits) != 1 else ''})")
    if not suggestions and active_labels:
        suggestions.append("Multiple filters conflict; try relaxing: " + "; ".join(active_labels[:3]))
    return suggestions


def retrieve(query: str, top_k: int = 5) -> dict[str, Any]:
    """Retrieve up to top_k grounded titles using ChromaDB + FastEmbed without an LLM."""
    if not query or not query.strip():
        return {
            "status": "empty_query",
            "message": "Please tell me what mood, genre, language, or platform you are looking for.",
            "results": [],
            "relaxation_suggestions": [],
        }

    filters = parse_query(query)
    collection = _get_collection()
    embedder = _get_embedder()
    exclude_id: str | None = None

    if filters.more_like_title:
        seed = _find_seed_title(filters.more_like_title)
        if seed is None:
            return {
                "status": "seed_not_found",
                "message": f"'{filters.more_like_title}' is not in Movie Buddy's 3,000-title dataset, so I cannot look up matches for it.",
                "filters": filters.__dict__,
                "results": [],
                "relaxation_suggestions": [],
            }
        exclude_id = seed["title_id"]
        seed_data = collection.get(ids=[exclude_id], include=["embeddings"])
        query_vec = [float(x) for x in seed_data["embeddings"][0]]
    else:
        query_vec = next(embedder.embed([filters.vibe_query])).tolist()

    results = _run_vector_search(query_vec, filters, exclude_id=exclude_id)[:top_k]

    if not results:
        suggestions = _suggest_relaxations(query_vec, filters, exclude_id=exclude_id)
        return {
            "status": "no_match",
            "message": "Nothing in the 3,000-title dataset matches all of your filters.",
            "filters": filters.__dict__,
            "results": [],
            "relaxation_suggestions": suggestions,
        }

    return {
        "status": "ok",
        "message": f"Found {len(results)} match{'es' if len(results) != 1 else ''} in the dataset.",
        "filters": filters.__dict__,
        "results": results,
        "relaxation_suggestions": [],
    }
