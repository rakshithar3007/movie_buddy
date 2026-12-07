"""Phase 3 vector database & FastEmbed verification tests."""

import time
from pathlib import Path

import chromadb
from fastembed import TextEmbedding

ROOT = Path(__file__).resolve().parent.parent
CHROMA_DIR = ROOT / "data" / "chroma"
COLLECTION_NAME = "movie_buddy"
MODEL_NAME = "BAAI/bge-small-en-v1.5"


def test_chroma_dir_and_count():
    assert CHROMA_DIR.exists()
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_collection(name=COLLECTION_NAME)
    assert collection.count() == 3000


def test_embedding_dim_and_metadata_stored():
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_collection(name=COLLECTION_NAME)
    sample = collection.get(ids=["m_1726"], include=["embeddings", "metadatas", "documents"])
    assert len(sample["embeddings"][0]) == 384
    assert sample["metadatas"][0]["title"] == "Iron Man"
    assert sample["metadatas"][0]["language"] == "English"


def test_family_thriller_search_fast_and_relevant():
    embedder = TextEmbedding(model_name=MODEL_NAME)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_collection(name=COLLECTION_NAME)

    t0 = time.perf_counter()
    q_vec = next(embedder.embed(["family thriller mystery suspense"])).tolist()
    res = collection.query(query_embeddings=[q_vec], n_results=300, include=["metadatas", "distances"])
    elapsed_ms = (time.perf_counter() - t0) * 1000

    assert elapsed_ms < 1000
    family_thrillers = [
        m for m in res["metadatas"][0]
        if "Family" in m.get("watch_with", "")
        and "Thriller" in m.get("genres", "")
        and "Gore" not in m.get("content_notes", "")
        and "Adults only" not in m.get("content_notes", "")
    ]
    assert len(family_thrillers) >= 3
