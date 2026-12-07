"""Phase 2 chunking verification tests."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_PATH = ROOT / "data" / "processed" / "chunks.json"


def test_chunks_file_exists_and_count():
    assert CHUNKS_PATH.exists()
    chunks = json.loads(CHUNKS_PATH.read_text(encoding="utf-8"))
    assert len(chunks) == 3000
    assert len({c["id"] for c in chunks}) == 3000


def test_chunks_have_non_empty_text():
    chunks = json.loads(CHUNKS_PATH.read_text(encoding="utf-8"))
    assert all(isinstance(c["text"], str) and len(c["text"].strip()) > 0 for c in chunks)


def test_metadata_types_are_chromadb_compatible():
    chunks = json.loads(CHUNKS_PATH.read_text(encoding="utf-8"))
    allowed = (str, int, float, bool)
    for chunk in chunks:
        meta = chunk["metadata"]
        assert meta["title_id"] == chunk["id"]
        assert meta["certification_in"] != ""
        for k, v in meta.items():
            assert isinstance(v, allowed), f"Invalid metadata type for {k}: {type(v)}"
