"""Phase 7 FastAPI server & UI end-to-end tests."""

from fastapi.testclient import TestClient

from app.main import app


def test_serve_ui_returns_html_with_footer_and_chat_hook():
    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        assert "Movie Buddy" in resp.text
        assert "fetch('/chat'" in resp.text
        assert (
            "This product uses the TMDB API but is not endorsed or certified by TMDB. "
            "Streaming availability by JustWatch."
        ) in resp.text


def test_health_endpoint():
    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["titles"] == 3000


def test_chat_endpoint_valid_query():
    with TestClient(app) as client:
        resp = client.post(
            "/chat",
            json={
                "query": "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert 1 <= len(data["picks"]) <= 5
        assert data["latency_ms"] < 5000


def test_chat_endpoint_guardrail_blocks_piracy():
    with TestClient(app) as client:
        resp = client.post(
            "/chat",
            json={"query": "Give me a torrent link to download Iron Man for free"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "blocked_piracy"
        assert data["picks"] == []
