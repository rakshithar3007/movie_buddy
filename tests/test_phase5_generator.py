"""Phase 5 Groq free-tier generator tests."""

from app.generator import GROQ_MODEL, MAX_TOKENS, TEMPERATURE, generate_recommendation


def test_model_config_matches_spec():
    assert GROQ_MODEL == "openai/gpt-oss-20b"
    assert TEMPERATURE == 0.2
    assert MAX_TOKENS == 500


def test_live_scenario_valid_query():
    out = generate_recommendation(
        "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"
    )
    assert out["status"] == "ok"
    assert 1 <= len(out["picks"]) <= 5
    assert out["latency_ms"] < 5000
    for p in out["picks"]:
        assert p["why_it_matches"]
        assert p["tmdb_url"].startswith("https://www.themoviedb.org/")
        assert isinstance(p["where_to_watch"], list)


def test_live_scenario_no_match():
    out = generate_recommendation(
        "Kannada thriller movie under 90 minutes free to watch on Netflix"
    )
    assert out["status"] == "no_match"
    assert out["picks"] == []
    assert len(out["relaxation_suggestions"]) >= 1
    assert out["latency_ms"] < 5000
