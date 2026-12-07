"""Phase 4 zero-LLM hybrid retrieval verification tests."""

from app.retriever import parse_query, retrieve


def test_parse_query_facts_free_runtime():
    f = parse_query("Something light about friendship, Kannada or Hindi, under 2 hours, free to watch")
    assert f.intensity == "Light"
    assert set(f.languages) == {"Kannada", "Hindi"}
    assert f.max_runtime_min == 120.0
    assert f.free_to_watch is True


def test_retrieve_multifilter_returns_grounded_picks():
    out = retrieve("Something light about friendship, Kannada or Hindi, under 2 hours, free to watch")
    assert out["status"] == "ok"
    assert 1 <= len(out["results"]) <= 5
    for item in out["results"]:
        assert item["language"] in {"Kannada", "Hindi"}
        assert item["intensity"] == "Light"
        assert item["runtime_min"] is not None and item["runtime_min"] <= 120.0
        assert "score" in item and "similarity" in item


def test_more_like_excludes_seed_title():
    out = retrieve("More like Iron Man")
    assert out["status"] == "ok"
    assert 1 <= len(out["results"]) <= 5
    assert all(r["title_id"] != "m_1726" for r in out["results"])


def test_no_match_reports_and_suggests_relaxation():
    out = retrieve("Kannada thriller movie under 90 minutes free to watch on Netflix")
    assert out["status"] == "no_match"
    assert out["results"] == []
    assert "Nothing in the 3,000-title dataset matches" in out["message"]
    assert len(out["relaxation_suggestions"]) >= 1
