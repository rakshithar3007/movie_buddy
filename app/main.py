"""Phase 7: Lightweight FastAPI server connecting ui/index.html to Movie Buddy (Render 512 MB ready)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.generator import generate_recommendation
from app.retriever import _get_collection, _get_embedder, _get_titles_map

ROOT = Path(__file__).resolve().parent.parent
UI_INDEX = ROOT / "ui" / "index.html"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Pre-warm FastEmbed ONNX, ChromaDB, and processed titles once at startup."""
    _get_titles_map()
    _get_collection()
    _get_embedder()
    yield


app = FastAPI(title="Movie Buddy", version="1.0.0", lifespan=lifespan)


class ChatRequest(BaseModel):
    query: str


@app.get("/")
def serve_ui() -> FileResponse:
    """Serve the single-page Movie Buddy UI."""
    return FileResponse(UI_INDEX)


@app.get("/health")
def health_check() -> dict[str, Any]:
    """Render health check endpoint."""
    return {"status": "ok", "titles": len(_get_titles_map())}


@app.post("/chat")
def chat(req: ChatRequest) -> dict[str, Any]:
    """Run Phase 6 guardrails + Phase 4 retrieval + Phase 5 Groq generation."""
    return generate_recommendation(req.query)
