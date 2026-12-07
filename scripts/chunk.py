"""Phase 2: Build 1-Title-1-Chunk documents and flat ChromaDB metadata from data/processed/titles_and_watch.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = ROOT / "data" / "processed"
INPUT_PATH = PROCESSED_DIR / "titles_and_watch.json"
OUTPUT_PATH = PROCESSED_DIR / "chunks.json"


def build_chunk_text(record: dict[str, Any]) -> str:
    """Build embedding text from search_text enriched with mood, themes, creator, and cast."""
    parts = [record["search_text"].strip()]
    if record.get("mood"):
        parts.append(f"Mood: {', '.join(record['mood'])}.")
    if record.get("themes"):
        parts.append(f"Themes: {', '.join(record['themes'])}.")
    if record.get("director_or_creator"):
        parts.append(f"Director/Creator: {record['director_or_creator']}.")
    if record.get("top_cast"):
        parts.append(f"Cast: {', '.join(record['top_cast'])}.")
    return " ".join(p for p in parts if p)


def build_chunk_metadata(record: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Build flat ChromaDB-compatible metadata (str, int, float, bool only; no None or lists)."""
    meta: dict[str, str | int | float | bool] = {
        "title_id": record["title_id"],
        "type": record["type"],
        "title": record["title"],
        "language": record["language"],
        "industry": record["industry"],
        "era": record["era"],
        "length_bucket": record["length_bucket"],
        "certification_in": record["certification_in"],
        "intensity": record["intensity"],
        "free_to_watch": bool(record["free_to_watch"]),
        "has_plot": bool(record["has_plot"]),
        "genres": ", ".join(record.get("genres", [])),
        "mood": ", ".join(record.get("mood", [])),
        "themes": ", ".join(record.get("themes", [])),
        "watch_with": ", ".join(record.get("watch_with", [])),
        "content_notes": ", ".join(record.get("content_notes", [])),
        "platform_groups": ", ".join(record.get("platform_groups", [])),
        "access_types": ", ".join(record.get("access_types", [])),
        "data_as_of": record["data_as_of"],
    }

    for num_key in (
        "release_year",
        "runtime_min",
        "seasons",
        "episodes",
        "binge_hours",
        "rating",
        "vote_count",
        "popularity",
    ):
        val = record.get(num_key)
        if val is not None:
            meta[num_key] = val

    return meta


def build_chunks(
    input_path: Path = INPUT_PATH, output_path: Path = OUTPUT_PATH
) -> list[dict[str, Any]]:
    """Create 1-Title-1-Chunk records and save to data/processed/chunks.json."""
    titles = json.loads(input_path.read_text(encoding="utf-8"))
    chunks: list[dict[str, Any]] = []

    for record in titles:
        chunks.append(
            {
                "id": record["title_id"],
                "text": build_chunk_text(record),
                "metadata": build_chunk_metadata(record),
            }
        )

    output_path.write_text(
        json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return chunks


if __name__ == "__main__":
    chunks = build_chunks()
    print(f"Saved {len(chunks)} chunks to {OUTPUT_PATH}")

    # Show 2 sample chunks (1 Movie, 1 Series)
    movie_sample = next(c for c in chunks if c["metadata"]["type"] == "Movie")
    series_sample = next(c for c in chunks if c["metadata"]["type"] == "Series")

    for label, sample in [("Sample Chunk 1 (Movie)", movie_sample), ("Sample Chunk 2 (Series)", series_sample)]:
        print(f"\n--- {label} ---")
        print(json.dumps(sample, ensure_ascii=False, indent=2))
