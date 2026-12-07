"""Phase 1: Load all sheets from data/movie_buddy_starter_3000.xlsx, clean per Data dictionary, and save to data/processed/."""

from __future__ import annotations

import json
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
XLSX_PATH = ROOT / "data" / "movie_buddy_starter_3000.xlsx"
PROCESSED_DIR = ROOT / "data" / "processed"

NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def _col_to_idx(col_str: str) -> int:
    idx = 0
    for ch in col_str:
        if ch.isalpha():
            idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return idx - 1


def _parse_cell_ref(ref: str) -> int:
    return _col_to_idx("".join(ch for ch in ref if ch.isalpha()))


def load_xlsx_sheets(xlsx_path: Path) -> dict[str, list[dict[str, str]]]:
    """Read all sheets from an .xlsx file using Python stdlib only."""
    sheets_data: dict[str, list[dict[str, str]]] = {}

    with zipfile.ZipFile(xlsx_path, "r") as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall("main:si", NS):
                shared_strings.append(
                    "".join(
                        t.text or ""
                        for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
                    )
                )

        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_root}

        for sh in wb_root.findall(".//main:sheet", NS):
            name = sh.attrib["name"]
            rid = sh.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
            target = rel_map[rid]
            if not target.startswith("xl/"):
                target = "xl/" + target

            sheet_root = ET.fromstring(zf.read(target))
            raw_rows: list[list[str]] = []
            for row_el in sheet_root.findall(".//main:sheetData/main:row", NS):
                row_vals: dict[int, str] = {}
                max_c = -1
                for c_el in row_el.findall("main:c", NS):
                    ref = c_el.attrib.get("r", "")
                    c_idx = _parse_cell_ref(ref) if ref else (max_c + 1)
                    max_c = max(max_c, c_idx)
                    cell_type = c_el.attrib.get("t", "")
                    v_el = c_el.find("main:v", NS)
                    is_el = c_el.find("main:is", NS)
                    val = ""
                    if cell_type == "s" and v_el is not None and v_el.text is not None:
                        val = shared_strings[int(v_el.text)]
                    elif cell_type == "inlineStr" and is_el is not None:
                        val = "".join(
                            x.text or ""
                            for x in is_el.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
                        )
                    elif v_el is not None and v_el.text is not None:
                        val = v_el.text
                    row_vals[c_idx] = val.strip()
                if max_c >= 0:
                    raw_rows.append([row_vals.get(i, "") for i in range(max_c + 1)])

            if not raw_rows:
                sheets_data[name] = []
                continue

            headers = [h.strip() for h in raw_rows[0]]
            records: list[dict[str, str]] = []
            for row in raw_rows[1:]:
                padded = row + [""] * (len(headers) - len(row))
                record = {headers[i]: padded[i] for i in range(len(headers)) if headers[i]}
                if any(v != "" for v in record.values()):
                    records.append(record)
            sheets_data[name] = records

    return sheets_data


def _to_int(val: str) -> int | None:
    if not val:
        return None
    return int(float(val))


def _to_float(val: str) -> float | None:
    if not val:
        return None
    return float(val)


def _to_bool(val: str) -> bool:
    return val.strip().lower() in {"1", "true", "yes"}


def _split_csv(val: str) -> list[str]:
    if not val:
        return []
    return [item.strip() for item in val.split(",") if item.strip()]


def clean_where_to_watch(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Clean Where to watch rows: enforce region == IN and trim fields."""
    cleaned: list[dict[str, Any]] = []
    for row in rows:
        region = row.get("region", "").strip().upper()
        if region != "IN":
            continue
        cleaned.append(
            {
                "title_id": row.get("title_id", "").strip(),
                "title": row.get("title", "").strip(),
                "platform": row.get("platform", "").strip(),
                "platform_group": row.get("platform_group", "").strip(),
                "access_type": row.get("access_type", "").strip(),
                "region": region,
                "as_of": row.get("as_of", "").strip(),
            }
        )
    return cleaned


def clean_titles(
    rows: list[dict[str, str]], watch_by_id: dict[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    """Clean Titles rows per Data dictionary rules and attach Where to watch records."""
    cleaned: list[dict[str, Any]] = []
    for row in rows:
        title_id = row.get("title_id", "").strip()
        cert = row.get("certification_in", "").strip() or "Unknown"
        watch_entries = watch_by_id.get(title_id, [])
        platform_groups = sorted(
            {w["platform_group"] for w in watch_entries if w.get("platform_group")}
        )
        access_types = sorted(
            {w["access_type"] for w in watch_entries if w.get("access_type")}
        )

        cleaned.append(
            {
                "title_id": title_id,
                "type": row.get("type", "").strip(),
                "title": row.get("title", "").strip(),
                "original_title": row.get("original_title", "").strip(),
                "language": row.get("language", "").strip(),
                "industry": row.get("industry", "").strip(),
                "origin_country": _split_csv(row.get("origin_country", "")),
                "release_year": _to_int(row.get("release_year", "")),
                "era": row.get("era", "").strip(),
                "runtime_min": _to_float(row.get("runtime_min", "")),
                "length_bucket": row.get("length_bucket", "").strip(),
                "seasons": _to_int(row.get("seasons", "")),
                "episodes": _to_int(row.get("episodes", "")),
                "binge_hours": _to_float(row.get("binge_hours", "")),
                "status": row.get("status", "").strip() or None,
                "certification_in": cert,
                "genres": _split_csv(row.get("genres", "")),
                "keywords": _split_csv(row.get("keywords", "")),
                "mood": _split_csv(row.get("mood", "")),
                "themes": _split_csv(row.get("themes", "")),
                "intensity": row.get("intensity", "").strip(),
                "watch_with": _split_csv(row.get("watch_with", "")),
                "content_notes": _split_csv(row.get("content_notes", "")),
                "hook": row.get("hook", "").strip(),
                "overview": row.get("overview", "").strip(),
                "director_or_creator": row.get("director_or_creator", "").strip(),
                "top_cast": _split_csv(row.get("top_cast", "")),
                "rating": _to_float(row.get("rating", "")),
                "vote_count": _to_int(row.get("vote_count", "")),
                "popularity": _to_float(row.get("popularity", "")),
                "streaming_in": _split_csv(row.get("streaming_in", "")),
                "free_to_watch": _to_bool(row.get("free_to_watch", "")),
                "watch_page_url": row.get("watch_page_url", "").strip(),
                "poster_url": row.get("poster_url", "").strip(),
                "tmdb_url": row.get("tmdb_url", "").strip(),
                "imdb_url": row.get("imdb_url", "").strip(),
                "has_plot": _to_bool(row.get("has_plot", "")),
                "search_text": row.get("search_text", "").strip(),
                "data_as_of": row.get("data_as_of", "").strip(),
                "platform_groups": platform_groups,
                "access_types": access_types,
                "where_to_watch": watch_entries,
            }
        )
    return cleaned


def run_ingestion(
    xlsx_path: Path = XLSX_PATH, out_dir: Path = PROCESSED_DIR
) -> dict[str, int]:
    """Load all 4 sheets, clean them, save to data/processed/, and return row counts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_sheets = load_xlsx_sheets(xlsx_path)

    cleaned_watch = clean_where_to_watch(raw_sheets.get("Where to watch", []))
    watch_by_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in cleaned_watch:
        watch_by_id[entry["title_id"]].append(entry)

    cleaned_titles = clean_titles(raw_sheets.get("Titles", []), watch_by_id)
    data_dictionary = raw_sheets.get("Data dictionary", [])
    sources_and_credits = raw_sheets.get("Sources and credits", [])

    (out_dir / "titles_and_watch.json").write_text(
        json.dumps(cleaned_titles, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "where_to_watch.json").write_text(
        json.dumps(cleaned_watch, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "data_dictionary.json").write_text(
        json.dumps(data_dictionary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "sources_and_credits.json").write_text(
        json.dumps(sources_and_credits, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    return {
        "Titles": len(cleaned_titles),
        "Where to watch": len(cleaned_watch),
        "Data dictionary": len(data_dictionary),
        "Sources and credits": len(sources_and_credits),
    }


if __name__ == "__main__":
    counts = run_ingestion()
    print("Row counts saved to data/processed/:")
    for sheet_name, count in counts.items():
        print(f"  - {sheet_name}: {count}")

    titles = json.loads((PROCESSED_DIR / "titles_and_watch.json").read_text(encoding="utf-8"))
    print("\nSample 4 cleaned rows (titles_and_watch.json):")
    # Show a mix: a Hollywood movie, a Kannada/regional title, a Series, and a free-to-watch title
    samples = []
    for t in titles:
        if len(samples) == 0 and t["type"] == "Movie":
            samples.append(t)
        elif len(samples) == 1 and t["language"] == "Kannada":
            samples.append(t)
        elif len(samples) == 2 and t["type"] == "Series":
            samples.append(t)
        elif len(samples) == 3 and t["free_to_watch"]:
            samples.append(t)
        if len(samples) == 4:
            break

    for idx, s in enumerate(samples, 1):
        preview = {
            "title_id": s["title_id"],
            "type": s["type"],
            "title": s["title"],
            "language": s["language"],
            "release_year": s["release_year"],
            "runtime_min": s["runtime_min"],
            "seasons": s["seasons"],
            "certification_in": s["certification_in"],
            "intensity": s["intensity"],
            "free_to_watch": s["free_to_watch"],
            "platform_groups": s["platform_groups"],
            "where_to_watch_count": len(s["where_to_watch"]),
            "where_to_watch_sample": s["where_to_watch"][:2],
        }
        print(f"\nSample {idx}:")
        print(json.dumps(preview, ensure_ascii=False, indent=2))
