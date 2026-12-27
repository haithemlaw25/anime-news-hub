"""Article relevance, NSFW, category, and genre classification for anime-news-hub."""

import re
from typing import Iterable

try:
    from scraper.config import (
        ANILIST_GENRE_MAP,
        ANIME_KEYWORDS,
        CANONICAL_DEMOGRAPHICS,
        CANONICAL_GENRES,
        CATEGORIES,
        DEMOGRAPHIC_KEYWORDS,
        DEMOGRAPHIC_MAP,
        DONGHUA_KEYWORDS,
        GENRE_KEYWORDS,
        MANGA_KEYWORDS,
        MANHWA_KEYWORDS,
        NON_OTAKU_KEYWORDS,
        NOVEL_KEYWORDS,
        NSFW_KEYWORDS,
        OTAKU_KEYWORDS,
    )
except ImportError:
    from config import (
        ANILIST_GENRE_MAP,
        ANIME_KEYWORDS,
        CANONICAL_DEMOGRAPHICS,
        CANONICAL_GENRES,
        CATEGORIES,
        DEMOGRAPHIC_KEYWORDS,
        DEMOGRAPHIC_MAP,
        DONGHUA_KEYWORDS,
        GENRE_KEYWORDS,
        MANGA_KEYWORDS,
        MANHWA_KEYWORDS,
        NON_OTAKU_KEYWORDS,
        NOVEL_KEYWORDS,
        NSFW_KEYWORDS,
        OTAKU_KEYWORDS,
    )

_LN_PATTERN = re.compile(r"\bln\b", re.IGNORECASE)
_ADULT_GENRES = frozenset({"ecchi", "hentai", "erotica"})
_CATEGORY_DEFAULT_GENRE: dict[str, str] = {
    "anime": "Action",
    "donghua": "Fantasy",
    "manhwa": "Action",
    "manga": "Adventure",
    "novel": "Fantasy",
    "general": "Drama",
}
_KEYWORD_REGEX_CACHE: dict[str, re.Pattern[str]] = {}


def _keyword_matches(keyword: str, text_lower: str) -> bool:
    """Match ASCII keywords on word boundaries to avoid substring false positives (e.g. 'ai' in 'trailer')."""
    if keyword.isascii() and any(ch.isalnum() for ch in keyword):
        pattern = _KEYWORD_REGEX_CACHE.get(keyword)
        if pattern is None:
            pattern = re.compile(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", re.IGNORECASE)
            _KEYWORD_REGEX_CACHE[keyword] = pattern
        return bool(pattern.search(text_lower))
    return keyword in text_lower


def is_otaku_relevant(
    title: str,
    summary: str,
    tags: Iterable[str] | None = None,
    trusted_source: bool = False,
) -> bool:
    """Return True if the article is relevant to anime/manga/manhwa/donghua/novel."""
    combined = f"{title} {summary}".lower()
    if any(_keyword_matches(kw, combined) for kw in NON_OTAKU_KEYWORDS):
        return False
    if trusted_source:
        return True
    if any(_keyword_matches(kw, combined) for kw in OTAKU_KEYWORDS):
        return True
    if tags:
        for tag in tags:
            tag_lower = str(tag).lower()
            if any(_keyword_matches(kw, tag_lower) for kw in OTAKU_KEYWORDS):
                return True
    return False


def detect_nsfw(
    title: str,
    summary: str,
    raw_genres: Iterable[str] | None = None,
    anilist_is_adult: bool = False,
) -> bool:
    """Return True if AniList flags isAdult, genres include Ecchi/Hentai/Erotica, or NSFW keywords match."""
    if anilist_is_adult:
        return True
    if raw_genres:
        for g in raw_genres:
            if str(g).strip().lower() in _ADULT_GENRES:
                return True
    combined = f"{title} {summary}".lower()
    return any(_keyword_matches(kw, combined) for kw in NSFW_KEYWORDS)


def classify_article(
    title: str,
    summary: str,
    default_category: str = "general",
    source: str = "",
) -> str:
    """Classify an article into one of the canonical categories.

    Priority order ensures specific categories (donghua, novel, manhwa) are not
    shadowed by broader terms like 'anime' or 'manga'.
    """
    combined = f"{title} {summary}".lower()
    source_lower = (source or "").lower()

    if re.search(r"\b(?:anime adaptation|adapted into (?:a )?tv anime|tv anime|anime series adaptation)\b", combined):
        return "anime"

    if "donghua" in source_lower or any(kw in combined for kw in DONGHUA_KEYWORDS):
        return "donghua"

    if any(kw in combined for kw in NOVEL_KEYWORDS) or _LN_PATTERN.search(combined):
        return "novel"

    if any(kw in combined for kw in MANHWA_KEYWORDS):
        return "manhwa"

    if any(kw in combined for kw in MANGA_KEYWORDS):
        return "manga"

    if any(kw in combined for kw in ANIME_KEYWORDS):
        return "anime"

    if default_category in CATEGORIES:
        return default_category
    return "general"


def extract_genres(
    title: str,
    summary: str,
    anilist_genres: Iterable[str] | None = None,
    category: str = "general",
    tags: Iterable[str] | None = None,
    groq_genres: Iterable[str] | None = None,
) -> list[str]:
    """Extract 1 to 4 canonical genres using AniList/Jikan metadata, Groq AI, and word-boundary keywords."""
    selected: list[str] = []
    seen: set[str] = set()

    def _add_genre(genre: str) -> None:
        if genre in CANONICAL_GENRES and genre not in seen and len(selected) < 4:
            seen.add(genre)
            selected.append(genre)

    if anilist_genres:
        for raw_genre in anilist_genres:
            mapped = ANILIST_GENRE_MAP.get(str(raw_genre).strip().lower())
            if mapped:
                _add_genre(mapped)

    if groq_genres:
        for raw_genre in groq_genres:
            cleaned = str(raw_genre).strip()
            mapped = ANILIST_GENRE_MAP.get(cleaned.lower()) or cleaned
            _add_genre(mapped)

    if len(selected) < 4:
        tag_text = " ".join(str(t) for t in tags) if tags else ""
        combined = f"{title} {summary} {tag_text}".lower()
        scored: list[tuple[int, str]] = []
        for genre in CANONICAL_GENRES:
            if genre in seen:
                continue
            keywords = GENRE_KEYWORDS.get(genre, ())
            hits = sum(1 for kw in keywords if _keyword_matches(kw, combined))
            if hits > 0:
                scored.append((hits, genre))

        scored.sort(key=lambda item: item[0], reverse=True)
        for _, genre in scored:
            _add_genre(genre)
            if len(selected) >= 4:
                break

    if not selected:
        _add_genre(_CATEGORY_DEFAULT_GENRE.get(category, "Drama"))

    return selected


def extract_demographics(
    title: str,
    summary: str,
    raw_demographics: Iterable[str] | None = None,
    tags: Iterable[str] | None = None,
) -> list[str]:
    """Extract canonical demographics (Shounen, Shoujo, Seinen, Josei) from metadata and conservative keywords."""
    selected: list[str] = []
    seen: set[str] = set()

    def _add_demo(demo: str) -> None:
        if demo in CANONICAL_DEMOGRAPHICS and demo not in seen:
            seen.add(demo)
            selected.append(demo)

    for source in (raw_demographics, tags):
        if not source:
            continue
        for raw_val in source:
            mapped = DEMOGRAPHIC_MAP.get(str(raw_val).strip().lower())
            if mapped:
                _add_demo(mapped)

    if title or summary or tags:
        tag_text = " ".join(str(t) for t in tags) if tags else ""
        combined = f"{title} {summary} {tag_text}".lower()
        for demo in CANONICAL_DEMOGRAPHICS:
            if demo in seen:
                continue
            keywords = DEMOGRAPHIC_KEYWORDS.get(demo, ())
            if any(_keyword_matches(kw, combined) for kw in keywords):
                _add_demo(demo)

    return selected
