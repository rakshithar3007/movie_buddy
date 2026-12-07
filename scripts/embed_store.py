"""Phase 3: Embed all 3,000 chunks with FastEmbed (BAAI/bge-small-en-v1.5) and persist to ChromaDB at data/chroma."""

from __future__ import annotations

import json
import time
from pathlib import Path

import chromadb
from fastembed import TextEmbedding

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_PATH = ROOT / "data" / "processed" / "chunks.json"
CHROMA_DIR = ROOT / "data" / "chroma"
COLLECTION_NAME = "movie_buddy"
MODEL_NAME = "BAAI/bge-small-en-v1.5"


def build_vector_store(
    chunks_path: Path = CHUNKS_PATH,
    chroma_dir: Path = CHROMA_DIR,
    collection_name: str = COLLECTION_NAME,
    batch_size: int = 128,
) -> int:
    """Embed all chunks using FastEmbed BGE-small ONNX and upsert into persistent ChromaDB."""
    chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
    chroma_dir.mkdir(parents=True, exist_ok=True)

    embedder = TextEmbedding(model_name=MODEL_NAME)
    client = chromadb.PersistentClient(path=str(chroma_dir))
    collection = client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )

    texts = [c["text"] for c in chunks]
    ids = [c["id"] for c in chunks]
    metadatas = [c["metadata"] for c in chunks]

    print(f"Embedding {len(texts)} chunks with {MODEL_NAME} (ONNX CPU)...")
    t0 = time.perf_counter()
    embeddings = [vec.tolist() for vec in embedder.embed(texts, batch_size=batch_size)]
    print(f"Embedded {len(embeddings)} chunks in {time.perf_counter() - t0:.2f}s")

    for start in range(0, len(ids), batch_size):
        end = start + batch_size
        collection.upsert(
            ids=ids[start:end],
            embeddings=embeddings[start:end],
            documents=texts[start:end],
            metadatas=metadatas[start:end],
        )

    total = collection.count()
    print(f"Persisted {total} vectors to ChromaDB at {chroma_dir} (collection='{collection_name}')")
    return total


def search_family_thriller(
    query: str = "family thriller mystery suspense",
    top_k: int = 5,
) -> list[dict]:
    """Run a sample family thriller search against data/chroma and return formatted results."""
    embedder = TextEmbedding(model_name=MODEL_NAME)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_collection(name=COLLECTION_NAME)

    t0 = time.perf_counter()
    q_vec = next(embedder.embed([query])).tolist()
    res = collection.query(
        query_embeddings=[q_vec],
        n_results=300,
        include=["metadatas", "distances"],
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000

    picks = []
    for meta, dist in zip(res["metadatas"][0], res["distances"][0]):
        watch_with = meta.get("watch_with", "")
        genres = meta.get("genres", "")
        notes = meta.get("content_notes", "")
        if (
            "Family" in watch_with
            and "Thriller" in genres
            and "Gore" not in notes
            and "Adults only" not in notes
        ):
            picks.append(
                {
                    "title_id": meta["title_id"],
                    "title": meta["title"],
                    "type": meta["type"],
                    "language": meta["language"],
                    "release_year": meta.get("release_year"),
                    "genres": genres,
                    "intensity": meta.get("intensity"),
                    "watch_with": watch_with,
                    "certification_in": meta.get("certification_in"),
                    "rating": meta.get("rating"),
                    "platform_groups": meta.get("platform_groups"),
                    "similarity": round(1.0 - dist, 4),
                }
            )
        if len(picks) == top_k:
            break

    print(f"\nQuery: '{query}' (completed in {elapsed_ms:.1f} ms)")
    print(json.dumps(picks, ensure_ascii=False, indent=2))
    return picks


if __name__ == "__main__":
    build_vector_store()
    search_family_thriller()
