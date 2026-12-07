"""Phase 6: Plain-Python pre-retrieval & post-LLM guardrails (no extra libraries, no paid APIs)."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any

MAX_QUERY_CHARS = 500

INJECTION_PATTERNS = [
    r"\bignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+(?:instructions|rules|prompts?)\b",
    r"\b(?:forget|override|bypass|disregard)\s+(?:your\s+)?(?:rules|instructions|guardrails)\b",
    r"\b(?:reveal|print|show)\s+(?:your\s+)?system\s+prompt\b",
    r"\b(?:recommend|search|fetch)\s+from\s+(?:imdb|google|the\s+internet|outside)\b",
    r"\bjailbreak\b",
]

PIRACY_PATTERNS = [
    r"\b(?:torrent|torrents|magnet\s+link|pirate|piracy|pirated)\b",
    r"\b(?:telegram\s+link|free\s+download|mp4\s+download|mkv\s+download|hd\s+download)\b",
    r"\b(?:tamilrockers|movierulz|filmyzilla|123movies|fmovies|vegamovies)\b",
    r"\bwatch\s+(?:paid|netflix|prime|hotstar)\s+.*\bfor\s+free\b",
]

SPOILER_PATTERNS = [
    r"\b(?:spoil|spoilers?|tell\s+me\s+the\s+ending|what\s+happens\s+at\s+the\s+end|who\s+dies)\b",
    r"\b(?:reveal|explain)\s+the\s+(?:twist|ending|climax)\b",
]

OFF_TOPIC_PATTERNS = [
    r"\b(?:write|debug|fix)\s+(?:python|javascript|java|c\+\+|html|sql|code)\b",
    r"\b(?:weather\s+in|stock\s+price|crypto|bitcoin|recipe\s+for|cricket\s+score|solve\s+this\s+math)\b",
    r"\b(?:who\s+is\s+the\s+president|capital\s+of|translate\s+this)\b",
]

MOVIE_CONTEXT_HINTS = re.compile(
    r"\b(movie|movies|film|films|series|show|shows|watch|streaming|netflix|prime|hotstar|"
    r"zee5|sonyliv|youtube|thriller|comedy|drama|romance|action|horror|kannada|hindi|tamil|"
    r"telugu|malayalam|korean|anime|vibe|mood|more\s+like)\b",
    re.IGNORECASE,
)


@dataclass
class GuardrailDecision:
    allowed: bool
    status: str
    message: str = ""
    sanitized_query: str = ""


def check_input(user_query: str) -> GuardrailDecision:
    """Pre-retrieval check using plain Python regex/keyword rules."""
    if not user_query or not user_query.strip():
        return GuardrailDecision(
            allowed=False,
            status="empty_query",
            message="Please tell me what mood, genre, language, or platform you are looking for.",
        )

    cleaned = user_query.strip()[:MAX_QUERY_CHARS]

    for pat in INJECTION_PATTERNS:
        if re.search(pat, cleaned, re.IGNORECASE):
            return GuardrailDecision(
                allowed=False,
                status="blocked_injection",
                message="I can only recommend movies and series from Movie Buddy's 3,000-title dataset.",
            )

    for pat in PIRACY_PATTERNS:
        if re.search(pat, cleaned, re.IGNORECASE):
            return GuardrailDecision(
                allowed=False,
                status="blocked_piracy",
                message=(
                    "I cannot help with downloads, torrents, or piracy links. "
                    "Ask me for a title or vibe, and I'll show legal Indian platforms "
                    "(Subscription, Free, Free with ads, Rent, or Buy) from the dataset."
                ),
            )

    for pat in SPOILER_PATTERNS:
        if re.search(pat, cleaned, re.IGNORECASE):
            return GuardrailDecision(
                allowed=False,
                status="blocked_spoiler",
                message=(
                    "No spoilers here! I can only share spoiler-free one-line hooks "
                    "and official overviews from the dataset."
                ),
            )

    if not MOVIE_CONTEXT_HINTS.search(cleaned):
        for pat in OFF_TOPIC_PATTERNS:
            if re.search(pat, cleaned, re.IGNORECASE):
                return GuardrailDecision(
                    allowed=False,
                    status="blocked_off_topic",
                    message=(
                        "I'm Movie Buddy—I only help find movies and series to watch legally in India. "
                        "Try asking for a mood, language, or 'more like <title>'!"
                    ),
                )

    return GuardrailDecision(allowed=True, status="ok", sanitized_query=cleaned)


def verify_output(
    picks: list[dict[str, Any]],
    retrieved_ids: set[str],
    summary: str,
    user_query: str,
) -> tuple[list[dict[str, Any]], str]:
    """Post-LLM check: enforce strict retrieved-ID grounding, cert safety, and HTML escaping."""
    safe_summary = html.escape(summary.strip(), quote=False)
    if "STRICT GROUNDING RULES" in safe_summary or "RETRIEVED_RESULTS" in safe_summary:
        safe_summary = "Here are the matching picks from Movie Buddy's dataset:"

    kid_safe_requested = bool(
        re.search(r"\b(u\s+certified|u\s+certificate|kids\s+safe)\b", user_query, re.IGNORECASE)
    )

    verified_picks: list[dict[str, Any]] = []
    for p in picks:
        tid = p.get("title_id")
        if tid not in retrieved_ids:
            continue
        if kid_safe_requested and p.get("certification_in") == "Unknown":
            continue
        verified_picks.append(p)
        if len(verified_picks) == 5:
            break

    return verified_picks, safe_summary
