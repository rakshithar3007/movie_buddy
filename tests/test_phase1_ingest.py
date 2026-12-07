"""Phase 1 data loading and cleaning verification tests."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = ROOT / "data" / "processed"


def test_processed_files_exist():
    for fname in [
        "titles_and_watch.json",
        "where_to_watch.json",
        "data_dictionary.json",
        "sources_and_credits.json",
    ]:
        assert (PROCESSED_DIR / fname).exists(), f"Missing {fname}"


def test_row_counts():
    titles = json.loads((PROCESSED_DIR / "titles_and_watch.json").read_text(encoding="utf-8"))
    watch = json.loads((PROCESSED_DIR / "where_to_watch.json").read_text(encoding="utf-8"))
    dd = json.loads((PROCESSED_DIR / "data_dictionary.json").read_text(encoding="utf-8"))
    credits = json.loads((PROCESSED_DIR / "sources_and_credits.json").read_text(encoding="utf-8"))

    assert len(titles) == 3000
    assert sum(1 for t in titles if t["type"] == "Movie") == 2477
    assert sum(1 for t in titles if t["type"] == "Series") == 523
    assert len(watch) == 8886
    assert len(dd) == 46
    assert len(credits) == 5


def test_certification_empty_mapped_to_unknown():
    titles = json.loads((PROCESSED_DIR / "titles_and_watch.json").read_text(encoding="utf-8"))
    assert all(t["certification_in"] != "" for t in titles)
    assert sum(1 for t in titles if t["certification_in"] == "Unknown") == 1226


def test_where_to_watch_joined_and_india_only():
    titles = json.loads((PROCESSED_DIR / "titles_and_watch.json").read_text(encoding="utf-8"))
    watch = json.loads((PROCESSED_DIR / "where_to_watch.json").read_text(encoding="utf-8"))

    assert all(w["region"] == "IN" for w in watch)
    joined_count = sum(len(t["where_to_watch"]) for t in titles)
    assert joined_count == len(watch)
    for t in titles:
        for w in t["where_to_watch"]:
            assert w["platform_group"] in t["platform_groups"]
