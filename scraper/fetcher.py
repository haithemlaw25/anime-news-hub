"""Main news fetcher pipeline for anime-news-hub (otakunews.pages.dev)."""

import difflib
import hashlib
import json
import logging
import os
import re
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin

import feedparser
import requests
from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning
from dateutil import parser as date_parser
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

try:
    from scraper.classifier import (
        classify_article,
        detect_nsfw,
        extract_genres,
        is_otaku_relevant,
    )
    from scraper.config import (
        CATEGORY_PLACEHOLDERS,
        FEED_JSON_PATH,
        GOOGLE_IMAGE_DOMAINS,
        HEADERS,
        LATEST_JSON_PATH,
        MAX_ANILIST_LOOKUPS,
        MAX_ARTICLE_AGE_SECONDS,
        MAX_ARTICLES,
        MAX_DELTA_TRANSLATIONS,
        MAX_WORKERS,
        NEWS_JSON_PATH,
        POSTER_CACHE_PATH,
        REQUEST_TIMEOUT,
        RSS_SOURCES,
        TITLE_SIMILARITY_THRESHOLD,
    )
    from scraper.publisher import (
        compute_article_id,
        deduplicate_articles,
        load_legacy_news_articles,
        normalize_title_for_dedup,
        publish_outputs,
    )
    from scraper.translator import translate_articles, translate_work_descriptions
except ImportError:
    from classifier import (
        classify_article,
        detect_nsfw,
        extract_genres,
        is_otaku_relevant,
    )
    from config import (
        CATEGORY_PLACEHOLDERS,
        FEED_JSON_PATH,
        GOOGLE_IMAGE_DOMAINS,
        HEADERS,
        LATEST_JSON_PATH,
        MAX_ANILIST_LOOKUPS,
        MAX_ARTICLE_AGE_SECONDS,
        MAX_ARTICLES,
        MAX_DELTA_TRANSLATIONS,
        MAX_WORKERS,
        NEWS_JSON_PATH,
        POSTER_CACHE_PATH,
        REQUEST_TIMEOUT,
        RSS_SOURCES,
        TITLE_SIMILARITY_THRESHOLD,
    )
    from publisher import (
        compute_article_id,
        deduplicate_articles,
        load_legacy_news_articles,
        normalize_title_for_dedup,
        publish_outputs,
    )
    from translator import translate_articles, translate_work_descriptions

# Ignore BeautifulSoup warning about markup
warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("anime_news_fetcher")

YOUTUBE_ID_PATTERN = re.compile(
    r"(?:youtube\.com/(?:watch\?v=|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
_TRACKER_URL_TOKENS = (
    "1x1",
    "doubleclick",
    "feedburner",
    "facebook.com/tr",
    "gravatar.com",
    "redditstatic.com/avatars",
    "scorecardresearch",
    "pixel.gif",
    "spacer.gif",
)


def _build_session() -> requests.Session:
    """Create a requests Session with browser-like headers and retry backoff."""
    session = requests.Session()
    session.headers.update(HEADERS)
    retry = Retry(
        total=2,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def is_google_image(url: str | None) -> bool:
    if not url:
        return False
    lower = url.lower()
    return any(domain in lower for domain in GOOGLE_IMAGE_DOMAINS)


def is_duplicate_story(candidate_title: str, existing_norm_titles: list[str]) -> bool:
    norm = normalize_title_for_dedup(candidate_title)
    if not norm or len(norm) < 8:
        return False
    for existing in existing_norm_titles:
        if difflib.SequenceMatcher(None, norm, existing).ratio() >= TITLE_SIMILARITY_THRESHOLD:
            return True
    return False


def clean_text(raw_html: str) -> str:
    if not raw_html:
        return ""
    text = BeautifulSoup(raw_html, "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def clean_summary(raw_html: str, max_len: int = 800) -> str:
    text = clean_text(raw_html)
    if len(text) <= max_len:
        return text
    truncated = text[: max_len - 3].rstrip()
    if " " in truncated and len(truncated) > 40:
        truncated = truncated.rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{truncated}..."


def parse_to_utc_epoch(raw_date: str | None, parsed_struct: Any = None) -> tuple[int, str]:
    """Parse date and return (epoch_seconds, iso8601_string). Penalize missing/future dates."""
    now = datetime.now(timezone.utc)
    now_epoch = int(now.timestamp())
    five_min_future = now_epoch + 300

    if raw_date:
        try:
            dt = date_parser.parse(raw_date, fuzzy=True)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                dt = dt.astimezone(timezone.utc)
            epoch = int(dt.timestamp())
            if epoch > five_min_future:
                epoch = now_epoch
            return epoch, dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except (ValueError, TypeError, OverflowError):
            pass

    if parsed_struct:
        try:
            dt = datetime(*parsed_struct[:6], tzinfo=timezone.utc)
            epoch = int(dt.timestamp())
            if epoch > five_min_future:
                epoch = now_epoch
            return epoch, dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except (TypeError, ValueError):
            pass

    return 0, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_valid_image_url(candidate: str | None) -> bool:
    if not candidate:
        return False
    lowered = candidate.strip().lower()
    if not lowered or lowered.startswith("data:image/gif") or lowered.startswith("data:image/svg"):
        return False
    if any(tok in lowered for tok in _TRACKER_URL_TOKENS):
        return False
    if is_google_image(lowered):
        return False
    return lowered.startswith("http://") or lowered.startswith("https://")


def _parse_dim_px(val: Any) -> int | None:
    if val is None:
        return None
    match = re.search(r"\d+", str(val))
    return int(match.group()) if match else None


def extract_html_img(raw_html: str, base_url: str) -> str | None:
    if not raw_html:
        return None
    soup = BeautifulSoup(raw_html, "html.parser")
    for img in soup.find_all("img"):
        width = _parse_dim_px(img.get("width"))
        height = _parse_dim_px(img.get("height"))
        if (width is not None and width < 100) or (height is not None and height < 100):
            continue
        for attr in ("src", "data-src", "data-lazy-src", "data-original"):
            val = img.get(attr)
            if isinstance(val, str) and val.strip():
                resolved = urljoin(base_url, val.strip())
                if is_valid_image_url(resolved):
                    return resolved
    return None


def extract_entry_image(entry: Any, entry_url: str) -> str | None:
    media_thumbnails = entry.get("media_thumbnail") or []
    for item in media_thumbnails:
        url = item.get("url") if isinstance(item, dict) else None
        if url:
            resolved = urljoin(entry_url, str(url).strip())
            if is_valid_image_url(resolved):
                return resolved

    media_contents = entry.get("media_content") or []
    for item in media_contents:
        if not isinstance(item, dict):
            continue
        medium = str(item.get("medium", "")).lower()
        mime_type = str(item.get("type", "")).lower()
        url = item.get("url")
        if url and (not mime_type or mime_type.startswith("image/") or medium == "image"):
            resolved = urljoin(entry_url, str(url).strip())
            if is_valid_image_url(resolved):
                return resolved

    enclosures = entry.get("enclosures") or []
    for item in enclosures:
        if not isinstance(item, dict):
            continue
        mime_type = str(item.get("type", "")).lower()
        url = item.get("href") or item.get("url")
        if url and (not mime_type or mime_type.startswith("image/")):
            resolved = urljoin(entry_url, str(url).strip())
            if is_valid_image_url(resolved):
                return resolved

    summary_html = entry.get("summary") or ""
    img_url = extract_html_img(summary_html, entry_url)
    if img_url:
        return img_url

    contents = entry.get("content") or []
    for content_item in contents:
        value = content_item.get("value") if isinstance(content_item, dict) else None
        if value:
            img_url = extract_html_img(value, entry_url)
            if img_url:
                return img_url

    return None


def fetch_og_image(session: requests.Session, article_url: str) -> str | None:
    try:
        response = session.get(
            article_url,
            headers=HEADERS,
            timeout=4,
            stream=True,
        )
        response.raise_for_status()
        content = b""
        for i, chunk in enumerate(response.iter_content(chunk_size=8192)):
            if i >= 3:
                break
            content += chunk
        soup = BeautifulSoup(content, "html.parser")
        for attr_key, attr_val in (
            ("property", "og:image"),
            ("name", "og:image"),
            ("name", "twitter:image"),
            ("property", "twitter:image"),
        ):
            meta = soup.find("meta", attrs={attr_key: re.compile(rf"^{re.escape(attr_val)}$", re.I)})
            if meta and meta.get("content"):
                resolved = urljoin(article_url, str(meta["content"]).strip())
                if is_valid_image_url(resolved):
                    return resolved
    except Exception as exc:
        logger.debug("Could not extract og:image from %s: %s", article_url, exc)
    return None


def extract_youtube_id(*texts: str) -> str | None:
    for text in texts:
        if not text:
            continue
        match = YOUTUBE_ID_PATTERN.search(text)
        if match:
            return match.group(1)
    return None


def load_poster_cache() -> dict[str, str]:
    if not POSTER_CACHE_PATH.exists():
        return {}
    try:
        with POSTER_CACHE_PATH.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_poster_cache(cache: dict[str, str]) -> None:
    POSTER_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with POSTER_CACHE_PATH.open("w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, indent=2)


def normalize_title_for_cache(title: str) -> str:
    return re.sub(r"[^\w\s]", "", title.lower()).strip()


_SERIES_PREFIX_RE = re.compile(
    r"^(?:new\s+(?:anime|manga|manhwa|donghua|novel)\s+announcement)\s*:\s*",
    re.IGNORECASE,
)
_SERIES_SUFFIX_RE = re.compile(r"\s+[-|–—]\s+[^-|–—]{2,50}$")
_SERIES_SPLIT_RE = re.compile(
    r"\b(?:announces?|announced|reveals?|revealed|gets?|getting|premieres?|confirmed|"
    r"launches?|debuts?|releases?|drops?|unveils?|streams?|streaming|trailer|teaser|"
    r"key\s+visual|season\s+\d+|cour\s+\d+|episode\s+\d+|chapter\s+\d+|volume\s+\d+|"
    r"anime\s+adaptation|manga\s+adaptation)\b",
    re.IGNORECASE,
)
_ANILIST_URL_RE = re.compile(r"anilist\.co/(anime|manga)/(\d+)", re.IGNORECASE)
_MAL_URL_RE = re.compile(r"myanimelist\.net/(anime|manga)/(\d+)", re.IGNORECASE)
_ADULT_GENRE_NAMES = frozenset({"ecchi", "hentai", "erotica"})

_ANILIST_MEDIA_FIELDS = """
  id
  idMal
  siteUrl
  title { english romaji native }
  description(asHtml: false)
  format
  episodes
  chapters
  status
  averageScore
  coverImage { extraLarge large }
  genres
  isAdult
  trailer { id site }
  studios(isMain: true) { nodes { name } }
  staff(perPage: 3) { edges { role node { name { full } } } }
"""


def extract_official_ids_from_url(url: str | None) -> tuple[str | None, int | None, int | None]:
    """Extract (media_type, anilist_id, mal_id) from AniList or MyAnimeList URLs."""
    text = (url or "").strip()
    if not text:
        return None, None, None
    al_match = _ANILIST_URL_RE.search(text)
    if al_match:
        return al_match.group(1).upper(), int(al_match.group(2)), None
    mal_match = _MAL_URL_RE.search(text)
    if mal_match:
        return mal_match.group(1).upper(), None, int(mal_match.group(2))
    return None, None, None


def _is_plausible_title_match(search_title: str, title_en: str | None, title_romaji: str | None) -> bool:
    """Ensure SEARCH_MATCH returned an actual match rather than an unrelated series."""
    q_norm = normalize_title_for_cache(search_title)
    if not q_norm or len(q_norm) < 3:
        return False
    for candidate in (title_en, title_romaji):
        c_norm = normalize_title_for_cache(candidate or "")
        if not c_norm:
            continue
        if q_norm in c_norm or c_norm in q_norm:
            return True
        if difflib.SequenceMatcher(None, q_norm, c_norm).ratio() >= 0.55:
            return True
        q_tokens = set(q_norm.split())
        c_tokens = set(c_norm.split())
        if q_tokens and c_tokens:
            overlap = len(q_tokens & c_tokens) / max(len(q_tokens), len(c_tokens))
            if overlap >= 0.5:
                return True
    return False


def _extract_studio_or_author(media: dict[str, Any]) -> str | None:
    studios = ((media.get("studios") or {}).get("nodes") or [])
    for node in studios:
        if isinstance(node, dict) and node.get("name"):
            return str(node["name"]).strip()
    edges = ((media.get("staff") or {}).get("edges") or [])
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        role = str(edge.get("role") or "").lower()
        name = ((edge.get("node") or {}).get("name") or {}).get("full")
        if name and any(tok in role for tok in ("story", "original creator", "art")):
            return str(name).strip()
    for edge in edges:
        if isinstance(edge, dict):
            name = ((edge.get("node") or {}).get("name") or {}).get("full")
            if name:
                return str(name).strip()
    return None


def _build_work_info_from_anilist(media: dict[str, Any]) -> dict[str, Any]:
    title_obj = media.get("title") or {}
    cover_obj = media.get("coverImage") or {}
    cover_img = cover_obj.get("extraLarge") or cover_obj.get("large")
    cover_img = cover_img if is_valid_image_url(cover_img) else None
    raw_genres = [str(g).strip() for g in (media.get("genres") or []) if g]
    is_adult = bool(media.get("isAdult", False)) or any(
        g.lower() in _ADULT_GENRE_NAMES for g in raw_genres
    )
    anilist_id = media.get("id")
    mal_id = media.get("idMal")
    site_url = (media.get("siteUrl") or "").strip() or None
    fmt = str(media.get("format") or "").upper()
    media_kind = "manga" if (fmt in ("MANGA", "NOVEL", "ONE_SHOT") or (site_url and "/manga/" in site_url)) else "anime"
    if not site_url and anilist_id:
        site_url = f"https://anilist.co/{media_kind}/{anilist_id}"
    mal_url = f"https://myanimelist.net/{media_kind}/{mal_id}" if mal_id else None

    trailer = media.get("trailer") or {}
    trailer_id = str(trailer.get("id") or "").strip()
    trailer_url = (
        f"https://www.youtube.com/watch?v={trailer_id}"
        if str(trailer.get("site") or "").lower() == "youtube" and trailer_id
        else None
    )

    avg_score = media.get("averageScore")
    anilist_score = round(float(avg_score) / 10.0, 1) if isinstance(avg_score, (int, float)) else None

    return {
        "anilist_id": anilist_id,
        "mal_id": mal_id,
        "title_en": title_obj.get("english") or None,
        "title_romaji": title_obj.get("romaji") or None,
        "title_native": title_obj.get("native") or None,
        "format": media.get("format") or None,
        "episodes": media.get("episodes"),
        "chapters": media.get("chapters"),
        "status": media.get("status") or None,
        "score": avg_score,
        "anilist_score": anilist_score,
        "studio_or_author": _extract_studio_or_author(media),
        "cover_image": cover_img,
        "genres": raw_genres,
        "is_adult": is_adult,
        "anilist_url": site_url,
        "mal_url": mal_url,
        "trailer_url": trailer_url,
        "description": clean_summary(media.get("description") or "", max_len=700) or None,
    }


def _build_work_info_from_jikan(item: dict[str, Any], endpoint: str) -> dict[str, Any]:
    img = (item.get("images") or {}).get("jpg", {}).get("large_image_url")
    cover_img = img if is_valid_image_url(img) else None
    raw_genres = [
        str(g.get("name")).strip()
        for key in ("genres", "themes", "explicit_genres")
        for g in (item.get(key) or [])
        if isinstance(g, dict) and g.get("name")
    ]
    rating = str(item.get("rating") or "").lower()
    is_adult = (
        bool(item.get("explicit_genres"))
        or "rx" in rating
        or "r+" in rating
        or any(g.lower() in _ADULT_GENRE_NAMES for g in raw_genres)
    )
    studios = item.get("studios") or []
    authors = item.get("authors") or []
    studio_or_author = None
    if endpoint == "anime" and studios and isinstance(studios[0], dict):
        studio_or_author = studios[0].get("name")
    elif authors and isinstance(authors[0], dict):
        studio_or_author = authors[0].get("name")
    raw_score = item.get("score")
    score = round(raw_score * 10) if isinstance(raw_score, (int, float)) else None
    mal_score = round(float(raw_score), 1) if isinstance(raw_score, (int, float)) else None
    mal_id = item.get("mal_id")
    mal_url = item.get("url") or (f"https://myanimelist.net/{endpoint}/{mal_id}" if mal_id else None)
    trailer_obj = item.get("trailer") or {}
    trailer_url = trailer_obj.get("url") or None
    if not trailer_url and trailer_obj.get("youtube_id"):
        trailer_url = f"https://www.youtube.com/watch?v={trailer_obj['youtube_id']}"

    return {
        "anilist_id": None,
        "mal_id": mal_id,
        "title_en": item.get("title_english") or item.get("title") or None,
        "title_romaji": item.get("title") or None,
        "title_native": item.get("title_japanese") or None,
        "format": item.get("type") or None,
        "episodes": item.get("episodes"),
        "chapters": item.get("chapters"),
        "status": item.get("status") or None,
        "score": score,
        "mal_score": mal_score,
        "studio_or_author": studio_or_author,
        "cover_image": cover_img,
        "genres": raw_genres,
        "is_adult": is_adult,
        "anilist_url": None,
        "mal_url": mal_url,
        "trailer_url": trailer_url,
        "description": clean_summary(item.get("synopsis") or "", max_len=700) or None,
    }


def extract_series_title(headline: str) -> str:
    """Extract the clean series title from a news headline for AniList/Jikan lookup."""
    text = (headline or "").strip()
    text = _SERIES_PREFIX_RE.sub("", text)
    text = _SERIES_SUFFIX_RE.sub("", text)
    quoted = re.search(r"[\"'\u201c\u2018]([^\"'\u201d\u2019]{3,80})[\"'\u201d\u2019]", text)
    if quoted:
        return quoted.group(1).strip()
    split_match = _SERIES_SPLIT_RE.search(text)
    if split_match and split_match.start() >= 4:
        text = text[: split_match.start()].strip(" :,-–—")
    return text[:90].strip()


def fetch_anilist_metadata(
    title: str,
    category: str = "anime",
    anilist_id: int | None = None,
    mal_id: int | None = None,
    media_type: str | None = None,
    canonical_title: str | None = None,
) -> dict[str, Any] | None:
    """Query AniList GraphQL by direct ID or title for full work_info, genres, and isAdult."""
    inferred_type = media_type or (
        "ANIME" if category in ("anime", "donghua") else "MANGA" if category in ("manga", "manhwa", "novel") else None
    )

    try:
        entry: dict[str, Any] | None = None
        if anilist_id:
            query = f"""
            query ($id: Int, $type: MediaType) {{
              Media(id: $id, type: $type) {{
                {_ANILIST_MEDIA_FIELDS}
              }}
            }}
            """
            variables: dict[str, Any] = {"id": anilist_id}
            if inferred_type:
                variables["type"] = inferred_type
            resp = requests.post(
                "https://graphql.anilist.co",
                headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
                json={"query": query, "variables": variables},
                timeout=REQUEST_TIMEOUT,
            )
            if resp.status_code == 200:
                entry = (resp.json().get("data") or {}).get("Media")
        elif mal_id:
            query = f"""
            query ($idMal: Int, $type: MediaType) {{
              Media(idMal: $idMal, type: $type) {{
                {_ANILIST_MEDIA_FIELDS}
              }}
            }}
            """
            variables = {"idMal": mal_id}
            if inferred_type:
                variables["type"] = inferred_type
            resp = requests.post(
                "https://graphql.anilist.co",
                headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
                json={"query": query, "variables": variables},
                timeout=REQUEST_TIMEOUT,
            )
            if resp.status_code == 200:
                entry = (resp.json().get("data") or {}).get("Media")
        else:
            if canonical_title is not None:
                search_title = canonical_title.strip()
                if not search_title:
                    return None
            else:
                search_title = extract_series_title(title)
            if not search_title or len(search_title) < 3:
                return None

            query = f"""
            query ($search: String, $type: MediaType) {{
              Page(perPage: 1) {{
                media(search: $search, type: $type, sort: SEARCH_MATCH) {{
                  {_ANILIST_MEDIA_FIELDS}
                }}
              }}
            }}
            """
            variables = {"search": search_title}
            if inferred_type:
                variables["type"] = inferred_type
            resp = requests.post(
                "https://graphql.anilist.co",
                headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
                json={"query": query, "variables": variables},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            media_list = (resp.json().get("data") or {}).get("Page", {}).get("media", [])
            if not media_list and inferred_type:
                variables.pop("type", None)
                resp = requests.post(
                    "https://graphql.anilist.co",
                    headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
                    json={"query": query, "variables": variables},
                    timeout=REQUEST_TIMEOUT,
                )
                resp.raise_for_status()
                media_list = (resp.json().get("data") or {}).get("Page", {}).get("media", [])
            if media_list:
                candidate = media_list[0]
                t_obj = candidate.get("title") or {}
                if _is_plausible_title_match(search_title, t_obj.get("english"), t_obj.get("romaji")):
                    entry = candidate

        if entry:
            work_info = _build_work_info_from_anilist(entry)
            return {
                "work_info": work_info,
                "image": work_info["cover_image"],
                "genres": work_info["genres"],
                "is_adult": work_info["is_adult"],
            }
    except Exception as exc:
        logger.debug("AniList metadata lookup failed for '%s': %s", title, exc)
    return None


def _infer_media_kind(
    category: str = "anime",
    fmt: str | None = None,
    url: str | None = None,
    media_type: str | None = None,
) -> str:
    """Strictly determine 'anime' vs 'manga' from media_type, format, URL, or category."""
    if media_type and media_type.upper() in ("ANIME", "MANGA"):
        return media_type.lower()
    fmt_u = str(fmt or "").upper()
    if fmt_u in ("MANGA", "NOVEL", "ONE_SHOT"):
        return "manga"
    if fmt_u in ("TV", "TV_SHORT", "MOVIE", "SPECIAL", "OVA", "ONA", "MUSIC"):
        return "anime"
    url_l = str(url or "").lower()
    if "/manga/" in url_l:
        return "manga"
    if "/anime/" in url_l:
        return "anime"
    return "manga" if category in ("manga", "manhwa", "novel") else "anime"


def fetch_anilist_metadata_batch(
    items: list[dict[str, Any]],
    batch_size: int = 18,
) -> dict[str, dict[str, Any]]:
    """Batch-fetch AniList metadata using GraphQL aliases & variables (15-20 per POST) with partial error handling."""
    results: dict[str, dict[str, Any]] = {}
    if not items:
        return results

    batch_size = max(1, min(20, batch_size))
    for start in range(0, len(items), batch_size):
        chunk = items[start : start + batch_size]
        var_defs: list[str] = []
        alias_fields: list[str] = []
        variables: dict[str, Any] = {}
        alias_to_item: dict[str, dict[str, Any]] = {}

        for idx, spec in enumerate(chunk):
            alias = f"w{idx}"
            al_id = spec.get("anilist_id")
            mal_id = spec.get("mal_id")
            search_title = (spec.get("canonical_title") or spec.get("title") or "").strip()
            mtype = spec.get("media_type")
            if not mtype and spec.get("category") in ("anime", "donghua", "manga", "manhwa", "novel"):
                mtype = "ANIME" if spec["category"] in ("anime", "donghua") else "MANGA"

            if al_id:
                var_defs.append(f"$id{idx}: Int")
                variables[f"id{idx}"] = int(al_id)
                args = [f"id: $id{idx}"]
            elif mal_id:
                var_defs.append(f"$idMal{idx}: Int")
                variables[f"idMal{idx}"] = int(mal_id)
                args = [f"idMal: $idMal{idx}"]
            elif search_title and len(search_title) >= 3:
                var_defs.append(f"$search{idx}: String")
                variables[f"search{idx}"] = search_title
                args = [f"search: $search{idx}"]
            else:
                continue

            if mtype and str(mtype).upper() in ("ANIME", "MANGA"):
                var_defs.append(f"$type{idx}: MediaType")
                variables[f"type{idx}"] = str(mtype).upper()
                args.append(f"type: $type{idx}")

            alias_fields.append(
                f"{alias}: Page(perPage: 1) {{ media({', '.join(args)}, sort: SEARCH_MATCH) {{ {_ANILIST_MEDIA_FIELDS} }} }}"
            )
            alias_to_item[alias] = spec

        if not alias_fields:
            continue

        query = f"query ({', '.join(var_defs)}) {{\n  " + "\n  ".join(alias_fields) + "\n}"
        try:
            resp = requests.post(
                "https://graphql.anilist.co",
                headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
                json={"query": query, "variables": variables},
                timeout=REQUEST_TIMEOUT,
            )
            if resp.status_code == 429:
                wait = min(30, int(resp.headers.get("Retry-After", "10")))
                time.sleep(wait)
                resp = requests.post(
                    "https://graphql.anilist.co",
                    headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
                    json={"query": query, "variables": variables},
                    timeout=REQUEST_TIMEOUT,
                )
            if resp.status_code not in (200, 404):
                logger.debug("AniList batch HTTP %d", resp.status_code)
                continue
            payload = resp.json()
            data = payload.get("data") or {}
            for alias, spec in alias_to_item.items():
                page_obj = data.get(alias)
                media_list = (page_obj.get("media") or []) if isinstance(page_obj, dict) else []
                media = media_list[0] if media_list and isinstance(media_list[0], dict) else None
                if not isinstance(media, dict):
                    continue
                if not spec.get("anilist_id") and not spec.get("mal_id"):
                    search_title = (spec.get("canonical_title") or spec.get("title") or "").strip()
                    t_obj = media.get("title") or {}
                    if not _is_plausible_title_match(search_title, t_obj.get("english"), t_obj.get("romaji")):
                        continue
                work_info = _build_work_info_from_anilist(media)
                key = str(spec.get("key") or alias)
                results[key] = {
                    "work_info": work_info,
                    "image": work_info["cover_image"],
                    "genres": work_info["genres"],
                    "is_adult": work_info["is_adult"],
                }
        except Exception as exc:
            logger.debug("AniList batch lookup failed: %s", exc)
        if start + batch_size < len(items):
            time.sleep(0.4)

    return results


def _request_with_retry(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: int = 8,
    max_retries: int = 2,
) -> requests.Response | None:
    """Perform a GET request with 8s timeout and exponential backoff (2s, 4s) on timeout, 429, or 5xx."""
    for attempt in range(max_retries + 1):
        try:
            resp = requests.get(
                url,
                params=params,
                headers=HEADERS,
                timeout=timeout,
            )
            if resp.status_code == 429 or 500 <= resp.status_code < 600:
                if attempt < max_retries:
                    delay = 2 ** (attempt + 1)
                    logger.debug("HTTP %d from %s; retrying in %ds", resp.status_code, url, delay)
                    time.sleep(delay)
                    continue
                return None
            return resp
        except (requests.Timeout, requests.ConnectionError, requests.RequestException) as exc:
            if attempt < max_retries:
                delay = 2 ** (attempt + 1)
                logger.debug("Request error for %s (%s); retrying in %ds", url, exc, delay)
                time.sleep(delay)
                continue
            logger.debug("Request failed after %d retries for %s: %s", max_retries, url, exc)
            return None
    return None


def fetch_jikan_metadata(
    title: str,
    category: str = "anime",
    mal_id: int | None = None,
    media_type: str | None = None,
    canonical_title: str | None = None,
) -> dict[str, Any] | None:
    """Query Jikan API v4 by MAL ID or title for work_info, cover image, genres, and adult rating."""
    endpoint = (
        media_type.lower()
        if media_type and media_type.lower() in ("anime", "manga")
        else ("manga" if category in ("manga", "manhwa", "novel") else "anime")
    )
    try:
        if mal_id:
            resp = _request_with_retry(f"https://api.jikan.moe/v4/{endpoint}/{mal_id}")
            if resp is None or resp.status_code == 404:
                return None
            resp.raise_for_status()
            item = resp.json().get("data")
            if isinstance(item, dict):
                work_info = _build_work_info_from_jikan(item, endpoint)
                return {
                    "work_info": work_info,
                    "image": work_info["cover_image"],
                    "genres": work_info["genres"],
                    "is_adult": work_info["is_adult"],
                }
            return None

        if canonical_title is not None:
            search_title = canonical_title.strip()
            if not search_title:
                return None
        else:
            search_title = extract_series_title(title)
        if not search_title or len(search_title) < 3:
            return None

        resp = _request_with_retry(
            f"https://api.jikan.moe/v4/{endpoint}",
            params={"q": search_title, "limit": 1},
        )
        if resp is None or resp.status_code == 404:
            return None
        resp.raise_for_status()
        data = resp.json()
        if data.get("data"):
            item = data["data"][0]
            if _is_plausible_title_match(search_title, item.get("title_english"), item.get("title")):
                work_info = _build_work_info_from_jikan(item, endpoint)
                return {
                    "work_info": work_info,
                    "image": work_info["cover_image"],
                    "genres": work_info["genres"],
                    "is_adult": work_info["is_adult"],
                }
    except Exception as exc:
        logger.debug("Jikan lookup failed for '%s': %s", title, exc)
    return None


def fetch_shikimori_score(mal_id: int, media_kind: str = "anime") -> dict[str, Any] | None:
    """Fallback to Shikimori API when Jikan times out or has no mal_score."""
    if not mal_id:
        return None
    endpoint = "mangas" if media_kind == "manga" else "animes"
    url = f"https://shikimori.one/api/{endpoint}/{int(mal_id)}"
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "AnimeNewsHub/1.0", "Accept": "application/json"},
            timeout=8,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        if not isinstance(data, dict):
            return None
        raw_score = data.get("score")
        if raw_score is None:
            return None
        val = round(float(raw_score), 1)
        if val <= 0:
            return None
        mal_kind = "manga" if media_kind == "manga" else "anime"
        return {
            "mal_score": val,
            "mal_url": f"https://myanimelist.net/{mal_kind}/{int(mal_id)}",
        }
    except Exception as exc:
        logger.debug("Shikimori lookup failed for %s/%s: %s", endpoint, mal_id, exc)
        return None


OMDB_CACHE_PATH = POSTER_CACHE_PATH.parent / "omdb_cache.json"
METADATA_CACHE_PATH = POSTER_CACHE_PATH.parent / "metadata_cache.json"


def load_metadata_cache() -> dict[str, Any]:
    if not METADATA_CACHE_PATH.exists():
        return {"pending_retry": {}}
    try:
        with METADATA_CACHE_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {"pending_retry": {}}
        if not isinstance(data.get("pending_retry"), dict):
            data["pending_retry"] = {}
        return data
    except Exception:
        return {"pending_retry": {}}


def save_metadata_cache(cache: dict[str, Any]) -> None:
    METADATA_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with METADATA_CACHE_PATH.open("w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, indent=2)


def _metadata_work_key(wi: dict[str, Any] | None, fallback_title: str = "") -> str:
    if isinstance(wi, dict):
        if wi.get("anilist_id"):
            return f"al:{wi['anilist_id']}"
        if wi.get("mal_id"):
            return f"mal:{wi['mal_id']}"
        t = wi.get("title_en") or wi.get("title_romaji") or fallback_title
    else:
        t = fallback_title
    return f"title:{normalize_title_for_cache(t)}" if t else ""


def _merge_work_info_non_destructive(target: dict[str, Any], incoming: dict[str, Any]) -> None:
    """Merge incoming work_info fields without overwriting existing non-null mal_score/description/description_ar."""
    preserve_existing = {"mal_score", "anilist_score", "description", "description_ar", "imdb_score", "imdb_url"}
    for k, v in incoming.items():
        if v in (None, "", []):
            continue
        if k in preserve_existing and target.get(k) not in (None, "", []):
            continue
        target[k] = v


def _update_pending_retry(
    metadata_cache: dict[str, Any],
    wi: dict[str, Any] | None,
    category: str,
    omdb_cache: dict[str, dict[str, Any]],
    fallback_title: str = "",
    increment_attempt: bool = True,
) -> bool:
    """Add work to pending_retry (max 3 attempts), or remove once populated / mark exhausted."""
    pending = metadata_cache.setdefault("pending_retry", {})
    wkey = _metadata_work_key(wi, fallback_title)
    if not wkey or not isinstance(wi, dict):
        return False

    missing: list[str] = []
    if not wi.get("description"):
        missing.append("description")
    if wi.get("mal_id") and wi.get("mal_score") is None:
        missing.append("mal_score")

    omdb_key_set = bool((os.environ.get("OMDB_API_KEY") or "").strip())
    omdb_title = wi.get("title_en") or wi.get("title_romaji")
    if omdb_key_set and omdb_title and wi.get("imdb_score") is None:
        norm_omdb = normalize_title_for_cache(omdb_title)
        if norm_omdb not in omdb_cache:
            missing.append("imdb_score")

    if missing:
        prev = pending.get(wkey) if isinstance(pending.get(wkey), dict) else {}
        prev_attempts = int(prev.get("attempts") or 0)
        attempts = min(3, prev_attempts + (1 if increment_attempt else 0))
        exhausted = attempts >= 3
        entry = {
            "title": omdb_title or fallback_title,
            "category": category,
            "anilist_id": wi.get("anilist_id"),
            "mal_id": wi.get("mal_id"),
            "missing": missing,
            "attempts": attempts,
            "exhausted": exhausted,
        }
        if pending.get(wkey) != entry:
            pending[wkey] = entry
            return True
        return False
    elif wkey in pending:
        pending.pop(wkey, None)
        return True
    return False


def load_omdb_cache() -> dict[str, dict[str, Any]]:
    if not OMDB_CACHE_PATH.exists():
        return {}
    try:
        with OMDB_CACHE_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_omdb_cache(cache: dict[str, dict[str, Any]]) -> None:
    OMDB_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OMDB_CACHE_PATH.open("w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, indent=2)


def fetch_omdb_rating(
    title: str,
    year: int | str | None = None,
    cache: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Fetch IMDb rating and URL via OMDb API, cached persistently per canonical title."""
    api_key = (os.environ.get("OMDB_API_KEY") or "").strip()
    clean_title = (title or "").strip()
    if not api_key or not clean_title:
        return None

    norm_key = normalize_title_for_cache(clean_title)
    if not norm_key:
        return None

    own_cache = cache is None
    if cache is None:
        cache = load_omdb_cache()

    if norm_key in cache:
        cached = cache[norm_key]
        if isinstance(cached, dict) and cached.get("imdb_score") is not None and cached.get("imdb_url"):
            return {"imdb_score": cached["imdb_score"], "imdb_url": cached["imdb_url"]}
        return None

    params: dict[str, str] = {"apikey": api_key, "t": clean_title}
    if year:
        params["y"] = str(year)

    try:
        resp = _request_with_retry("https://www.omdbapi.com/", params=params)
        if resp is None:
            return None
        if resp.status_code == 401:
            logger.debug("OMDb API returned 401 Unauthorized; omitting IMDb rating.")
            return None
        resp.raise_for_status()
        data = resp.json()
        if data.get("Response") == "True":
            raw_rating = str(data.get("imdbRating") or "").strip()
            imdb_id = str(data.get("imdbID") or "").strip()
            if raw_rating and raw_rating.upper() != "N/A" and imdb_id.startswith("tt"):
                try:
                    result = {
                        "imdb_score": round(float(raw_rating), 1),
                        "imdb_url": f"https://www.imdb.com/title/{imdb_id}/",
                    }
                    cache[norm_key] = result
                    if own_cache:
                        save_omdb_cache(cache)
                    return dict(result)
                except ValueError:
                    pass
        cache[norm_key] = {}
        if own_cache:
            save_omdb_cache(cache)
    except Exception as exc:
        logger.debug("OMDb lookup failed for '%s': %s", clean_title, exc)
    return None


def _needs_poster_enrichment(image_url: str | None) -> bool:
    if not image_url:
        return True
    lowered = image_url.strip().lower()
    return lowered.startswith("data:image") or is_google_image(lowered)


def resolve_official_metadata(cached_posters: dict[str, str], items: list[dict[str, Any]]) -> dict[str, str]:
    """Deterministically resolve official work_info, genres, is_adult, and missing covers."""
    lookups_remaining = MAX_ANILIST_LOOKUPS
    new_assignments: dict[str, str] = {}
    mem_cache: dict[tuple[Any, ...], dict[str, Any] | None] = {}
    omdb_cache = load_omdb_cache()
    metadata_cache = load_metadata_cache()
    omdb_dirty = False
    meta_dirty = False
    posters_dirty = False
    processed_count = 0

    def _checkpoint(force: bool = False) -> None:
        nonlocal omdb_dirty, meta_dirty, posters_dirty
        if not force and processed_count % 8 != 0:
            return
        if posters_dirty:
            save_poster_cache(cached_posters)
            posters_dirty = False
        if omdb_dirty:
            save_omdb_cache(omdb_cache)
            omdb_dirty = False
        if meta_dirty:
            save_metadata_cache(metadata_cache)
            meta_dirty = False

    # Retry queued items from previous runs first
    pending_retry = metadata_cache.get("pending_retry") or {}
    if pending_retry:
        items_by_wkey = {
            _metadata_work_key(it.get("work_info"), it.get("title_original") or it.get("title") or ""): it
            for it in items
            if isinstance(it.get("work_info"), dict)
        }
        for wkey, entry in list(pending_retry.items()):
            if lookups_remaining <= 0:
                break
            if entry.get("exhausted") or int(entry.get("attempts") or 0) >= 3:
                continue
            cat = entry.get("category", "anime")
            al_id = entry.get("anilist_id")
            mal_id = entry.get("mal_id")
            title_q = entry.get("title") or ""
            target_item = items_by_wkey.get(wkey)
            wi = dict(target_item["work_info"]) if target_item else {"anilist_id": al_id, "mal_id": mal_id, "title_en": title_q}
            m_kind = _infer_media_kind(cat, wi.get("format"), wi.get("anilist_url") or wi.get("mal_url"))
            if (not wi.get("description") or wi.get("anilist_score") is None) and al_id:
                al_meta = fetch_anilist_metadata("", category=cat, anilist_id=al_id, media_type=m_kind.upper())
                if al_meta and al_meta.get("work_info"):
                    _merge_work_info_non_destructive(wi, al_meta["work_info"])
            if mal_id and (wi.get("mal_score") is None or not wi.get("description")):
                jk_meta = fetch_jikan_metadata("", category=cat, mal_id=mal_id, media_type=m_kind)
                if jk_meta and jk_meta.get("work_info"):
                    _merge_work_info_non_destructive(wi, jk_meta["work_info"])
                if wi.get("mal_score") is None:
                    shiki = fetch_shikimori_score(int(mal_id), media_kind=m_kind)
                    if shiki:
                        _merge_work_info_non_destructive(wi, shiki)
            omdb_t = wi.get("title_en") or wi.get("title_romaji") or title_q
            if omdb_t and wi.get("imdb_score") is None:
                before_len = len(omdb_cache)
                omdb_res = fetch_omdb_rating(omdb_t, cache=omdb_cache)
                if len(omdb_cache) != before_len:
                    omdb_dirty = True
                if omdb_res:
                    wi["imdb_score"] = omdb_res["imdb_score"]
                    wi["imdb_url"] = omdb_res["imdb_url"]
            if target_item:
                target_item["work_info"] = wi
            if _update_pending_retry(metadata_cache, wi, cat, omdb_cache, title_q):
                meta_dirty = True
            lookups_remaining -= 1
            processed_count += 1
            _checkpoint()

    for item in items:
        article_id = item["id"]
        if isinstance(item.get("work_info"), dict) and not _needs_poster_enrichment(item.get("image")):
            continue

        title = item.get("title_original") or item.get("title") or ""
        summary = item.get("summary_original") or item.get("summary") or ""
        category = item.get("category", "anime")
        canonical_title = item.get("canonical_title")
        media_type, anilist_id, mal_id = extract_official_ids_from_url(item.get("url"))

        search_key = (
            canonical_title.strip()
            if isinstance(canonical_title, str) and canonical_title.strip()
            else extract_series_title(title)
        )
        norm_title = normalize_title_for_cache(search_key or title)

        cache_key: tuple[Any, ...] | None = None
        if anilist_id:
            cache_key = ("anilist", media_type, anilist_id)
        elif mal_id:
            cache_key = ("mal", media_type, mal_id)
        elif norm_title and not (isinstance(canonical_title, str) and not canonical_title.strip()):
            cache_key = ("title", category, norm_title)

        if cache_key is None:
            item.setdefault("work_info", None)
            continue

        if cache_key in mem_cache:
            meta = mem_cache[cache_key]
        else:
            if lookups_remaining <= 0:
                if _needs_poster_enrichment(item.get("image")) and norm_title in cached_posters:
                    cover_cached = cached_posters[norm_title]
                    if not _needs_poster_enrichment(cover_cached):
                        new_assignments[article_id] = cover_cached
                item.setdefault("work_info", None)
                continue

            meta = fetch_anilist_metadata(
                title,
                category=category,
                anilist_id=anilist_id,
                mal_id=mal_id,
                media_type=media_type,
                canonical_title=canonical_title if isinstance(canonical_title, str) else None,
            )
            if not meta or not meta.get("image"):
                wi_mal_id = (meta.get("work_info") or {}).get("mal_id") if meta else None
                jikan_meta = fetch_jikan_metadata(
                    title,
                    category=category,
                    mal_id=mal_id or wi_mal_id,
                    media_type=media_type,
                    canonical_title=canonical_title if isinstance(canonical_title, str) else None,
                )
                if jikan_meta:
                    if not meta:
                        meta = jikan_meta
                    else:
                        meta["image"] = jikan_meta.get("image") or meta.get("image")
                        if not meta.get("genres"):
                            meta["genres"] = jikan_meta.get("genres") or []
                        meta["is_adult"] = meta.get("is_adult", False) or jikan_meta.get("is_adult", False)
                        if meta.get("work_info") and jikan_meta.get("work_info"):
                            _merge_work_info_non_destructive(meta["work_info"], jikan_meta["work_info"])
            elif meta.get("work_info") and meta["work_info"].get("mal_score") is None:
                wi = meta["work_info"]
                wi_type = _infer_media_kind(category, wi.get("format"), wi.get("anilist_url") or wi.get("mal_url"), media_type)
                jikan_title = wi.get("title_en") or wi.get("title_romaji") or ""
                jikan_meta = fetch_jikan_metadata(
                    jikan_title,
                    category=category,
                    mal_id=wi.get("mal_id"),
                    media_type=wi_type,
                    canonical_title=jikan_title or None,
                )
                if jikan_meta and jikan_meta.get("work_info"):
                    _merge_work_info_non_destructive(wi, jikan_meta["work_info"])

            if meta and meta.get("work_info"):
                wi = meta["work_info"]
                if wi.get("mal_id") and wi.get("mal_score") is None:
                    wi_type = _infer_media_kind(category, wi.get("format"), wi.get("anilist_url") or wi.get("mal_url"), media_type)
                    shiki = fetch_shikimori_score(int(wi["mal_id"]), media_kind=wi_type)
                    if shiki:
                        _merge_work_info_non_destructive(wi, shiki)
                omdb_title = wi.get("title_en") or wi.get("title_romaji")
                if omdb_title and wi.get("imdb_score") is None:
                    before_len = len(omdb_cache)
                    omdb_res = fetch_omdb_rating(omdb_title, cache=omdb_cache)
                    if len(omdb_cache) != before_len:
                        omdb_dirty = True
                    if omdb_res:
                        wi["imdb_score"] = omdb_res["imdb_score"]
                        wi["imdb_url"] = omdb_res["imdb_url"]
                if _update_pending_retry(metadata_cache, wi, category, omdb_cache, title):
                    meta_dirty = True

            mem_cache[cache_key] = meta
            lookups_remaining -= 1
            time.sleep(0.35)

        if meta:
            item["work_info"] = meta.get("work_info")
            if meta.get("genres"):
                item["anilist_genres"] = meta["genres"]
                item["genres"] = extract_genres(
                    title,
                    summary,
                    anilist_genres=meta["genres"],
                    category=category,
                )
            if detect_nsfw(
                title,
                summary,
                raw_genres=meta.get("genres"),
                anilist_is_adult=bool(meta.get("is_adult")),
            ):
                item["isNSFW"] = True
                item["is_adult"] = True
            cover = meta.get("image")
            if cover and is_valid_image_url(cover):
                if norm_title:
                    cached_posters[norm_title] = cover
                    posters_dirty = True
                if _needs_poster_enrichment(item.get("image")):
                    new_assignments[article_id] = cover
        else:
            item.setdefault("work_info", None)

        processed_count += 1
        _checkpoint()

    _checkpoint(force=True)

    return new_assignments


def parse_rss_content(
    content: bytes,
    source_name: str,
    category: str = "anime",
) -> list[dict[str, Any]]:
    articles: list[dict[str, Any]] = []
    parsed = feedparser.parse(content)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"Malformed RSS feed: {parsed.bozo_exception}")

    for entry in parsed.entries:
        url = (entry.get("link") or "").strip()
        title_original = clean_text(entry.get("title") or "")
        if not url or not title_original:
            continue

        raw_summary = entry.get("summary") or ""
        if not raw_summary and entry.get("content"):
            first_content = entry["content"][0]
            if isinstance(first_content, dict):
                raw_summary = first_content.get("value") or ""

        summary_original = clean_summary(raw_summary)

        entry_tags = entry.get("tags", [])
        tag_names = [
            t.get("term") if isinstance(t, dict) else str(t)
            for t in entry_tags
        ]
        tag_names = [str(t) for t in tag_names if t]

        if not is_otaku_relevant(title_original, summary_original, tag_names, trusted_source=True):
            continue

        published_epoch, published_at = parse_to_utc_epoch(
            entry.get("published") or entry.get("updated"),
            entry.get("published_parsed") or entry.get("updated_parsed"),
        )
        image_candidate = extract_entry_image(entry, url)
        youtube_id = extract_youtube_id(url, entry.get("summary") or "", raw_summary)
        is_nsfw = detect_nsfw(title_original, summary_original)
        detected_category = classify_article(
            title_original,
            summary_original,
            default_category=category,
            source=source_name,
        )
        genres = extract_genres(
            title_original,
            summary_original,
            category=detected_category,
            tags=tag_names,
        )

        articles.append({
            "id": compute_article_id(url),
            "url": url,
            "source": source_name,
            "category": detected_category,
            "published_at": published_at,
            "published_epoch": published_epoch,
            "image_candidate": image_candidate,
            "title_original": title_original,
            "summary_original": summary_original,
            "youtube_id": youtube_id,
            "genres": genres,
            "score": None,
            "isNSFW": is_nsfw,
        })
    return articles


def fetch_rss_with_timeout(
    session: requests.Session,
    feed_url: str,
    source_name: str,
    category: str = "anime",
    timeout: int = REQUEST_TIMEOUT,
) -> list[dict[str, Any]]:
    try:
        req_headers = dict(HEADERS)
        if "reddit.com" in feed_url:
            req_headers["User-Agent"] = "anime-news-hub/2.0 (by /u/otakunews_aggregator)"
        response = session.get(feed_url, headers=req_headers, timeout=timeout)
        response.raise_for_status()
        return parse_rss_content(response.content, source_name, category=category)
    except requests.Timeout:
        logger.warning("Timeout fetching %s from %s after %ds", source_name, feed_url, timeout)
        return []
    except requests.RequestException as exc:
        logger.warning("Request error for %s (%s): %s", source_name, feed_url, exc)
        return []


def _parse_rss_url(
    session: requests.Session,
    feed_url: str,
    source_name: str,
    category: str = "anime",
) -> list[dict[str, Any]]:
    logger.info("Fetching RSS feed: %s (%s) [category: %s]", source_name, feed_url, category)
    return fetch_rss_with_timeout(session, feed_url, source_name, category=category)


def fetch_rss_source(
    feed_url: str,
    source_name: str,
    fallback_url: str | None = None,
    category: str = "anime",
) -> list[dict[str, Any]]:
    with _build_session() as session:
        try:
            articles = _parse_rss_url(session, feed_url, source_name, category)
            if articles:
                logger.info("Source [%s]: fetched %d items", source_name, len(articles))
                return articles
            raise ValueError("Feed returned 0 entries")
        except Exception as exc:
            logger.warning("Primary feed failed for %s (%s): %s", source_name, feed_url, exc)
            if fallback_url:
                try:
                    articles = _parse_rss_url(session, fallback_url, source_name, category)
                    logger.info("Source [%s] (fallback): fetched %d items", source_name, len(articles))
                    return articles
                except Exception as fb_exc:
                    logger.warning("Fallback failed for %s (%s): %s", source_name, fallback_url, fb_exc)
    return []


def fetch_anilist_announcements() -> list[dict[str, Any]]:
    articles: list[dict[str, Any]] = []
    query = f"""
    query {{
      anime: Page(perPage: 12) {{
        media(sort: ID_DESC, type: ANIME, status_in: [NOT_YET_RELEASED, RELEASING], format_in: [TV, MOVIE, OVA, ONA]) {{
          {_ANILIST_MEDIA_FIELDS}
        }}
      }}
      manhwa: Page(perPage: 10) {{
        media(sort: ID_DESC, type: MANGA, countryOfOrigin: "KR") {{
          {_ANILIST_MEDIA_FIELDS}
        }}
      }}
      donghua: Page(perPage: 10) {{
        media(sort: ID_DESC, type: ANIME, countryOfOrigin: "CN") {{
          {_ANILIST_MEDIA_FIELDS}
        }}
      }}
      novel: Page(perPage: 10) {{
        media(sort: ID_DESC, type: MANGA, format: NOVEL) {{
          {_ANILIST_MEDIA_FIELDS}
        }}
      }}
    }}
    """
    try:
        logger.info("Fetching Anime, Manhwa, Donghua & Novel releases from AniList GraphQL")
        with _build_session() as session:
            resp = session.post(
                "https://graphql.anilist.co",
                headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
                json={"query": query},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            data = resp.json().get("data") or {}
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        now_epoch = int(datetime.now(timezone.utc).timestamp())

        groups = [
            ((data.get("anime") or {}).get("media") or [], "anime", "AniList Anime Releases", "New Anime Announcement"),
            ((data.get("manhwa") or {}).get("media") or [], "manhwa", "AniList Manhwa Releases", "New Manhwa Announcement"),
            ((data.get("donghua") or {}).get("media") or [], "donghua", "AniList Donghua Releases", "New Donghua Announcement"),
            ((data.get("novel") or {}).get("media") or [], "novel", "Light Novel Releases", "New Light Novel Release"),
        ]
        for media_list, category, source_label, prefix in groups:
            group_count = 0
            for media in media_list:
                site_url = (media.get("siteUrl") or "").strip()
                title_obj = media.get("title") or {}
                title = clean_text(title_obj.get("english") or title_obj.get("romaji") or "")
                if not site_url or not title:
                    continue
                full_title = f"{prefix}: {title}"
                desc = clean_summary(media.get("description") or f"{prefix} on AniList.")
                cover_obj = media.get("coverImage") or {}
                img_url = cover_obj.get("extraLarge") or cover_obj.get("large")
                trailer = media.get("trailer") or {}
                raw_yt_id = str(trailer.get("id") or "").strip()
                youtube_id = (
                    raw_yt_id
                    if str(trailer.get("site") or "").lower() == "youtube"
                    and re.fullmatch(r"[A-Za-z0-9_-]{11}", raw_yt_id)
                    else None
                )
                raw_genres = media.get("genres") or []
                is_nsfw = detect_nsfw(
                    full_title,
                    desc,
                    raw_genres=raw_genres,
                    anilist_is_adult=bool(media.get("isAdult", False)),
                )
                genres = extract_genres(
                    full_title,
                    desc,
                    anilist_genres=raw_genres,
                    category=category,
                )
                work_info = _build_work_info_from_anilist(media)
                articles.append({
                    "id": compute_article_id(site_url),
                    "url": site_url,
                    "source": source_label,
                    "category": category,
                    "published_at": now_iso,
                    "published_epoch": now_epoch,
                    "image_candidate": img_url if is_valid_image_url(img_url) else None,
                    "title_original": full_title,
                    "summary_original": desc,
                    "youtube_id": youtube_id,
                    "genres": genres,
                    "anilist_genres": raw_genres,
                    "score": media.get("averageScore"),
                    "isNSFW": is_nsfw,
                    "is_adult": is_nsfw,
                    "work_info": work_info,
                })
                group_count += 1
            logger.info("Source [%s]: fetched %d items", source_label, group_count)
    except Exception as exc:
        logger.error("Failed to fetch AniList announcements: %s", exc)
    return articles


def fetch_all_feeds_concurrently() -> list[dict[str, Any]]:
    raw_candidates: list[dict[str, Any]] = []
    source_counts: dict[str, int] = {}

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {}
        for feed_url, source_name, fallback_url, category in RSS_SOURCES:
            future = executor.submit(fetch_rss_source, feed_url, source_name, fallback_url, category)
            futures[future] = source_name

        future = executor.submit(fetch_anilist_announcements)
        futures[future] = "AniList GraphQL"

        for future in as_completed(futures):
            source_name = futures[future]
            try:
                result = future.result(timeout=REQUEST_TIMEOUT * 3)
                raw_candidates.extend(result)
                for item in result:
                    src = item.get("source") or source_name
                    source_counts[src] = source_counts.get(src, 0) + 1
            except Exception as exc:
                logger.warning("Worker error/timeout for %s: %s (skipping gracefully)", source_name, exc)

    logger.info(
        "Per-source fetched summary (%d total items across %d active sources): %s",
        len(raw_candidates),
        len(source_counts),
        ", ".join(f"{k}={v}" for k, v in sorted(source_counts.items())),
    )
    return raw_candidates


def load_existing_articles() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Load existing articles from news.json for migration and active-feed merging."""
    raw_articles = load_legacy_news_articles()
    by_id: dict[str, dict[str, Any]] = {}
    for article in raw_articles:
        article_id = article.get("id")
        if article_id:
            by_id[article_id] = article
    return raw_articles, by_id


def purge_old_articles(articles: list[dict[str, Any]], max_age_seconds: int) -> list[dict[str, Any]]:
    """Remove articles older than max_age_seconds."""
    now_epoch = int(datetime.now(timezone.utc).timestamp())
    cutoff = now_epoch - max_age_seconds
    kept = []
    purged = 0
    for article in articles:
        epoch = article.get("published_epoch", 0)
        if epoch and epoch < cutoff:
            purged += 1
            continue
        kept.append(article)
    if purged:
        logger.info("Purged %d articles older than %d hours", purged, max_age_seconds // 3600)
    return kept


def purge_non_otaku_articles(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove non-otaku articles (gaming, superhero, etc.) from the feed."""
    kept = []
    purged = 0
    for article in articles:
        title = article.get("title_original") or article.get("title") or ""
        summary = article.get("summary_original") or article.get("summary") or ""
        if not is_otaku_relevant(title, summary, trusted_source=True):
            purged += 1
            continue
        kept.append(article)
    if purged:
        logger.info("Purged %d non-otaku articles", purged)
    return kept


def fix_google_images(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace google image URLs with category placeholders."""
    fixed = 0
    updated: list[dict[str, Any]] = []
    for article in articles:
        img_url = article.get("image")
        if img_url and is_google_image(img_url):
            article = dict(article)
            article["image"] = CATEGORY_PLACEHOLDERS.get(
                article.get("category", "anime"),
                CATEGORY_PLACEHOLDERS["anime"],
            )
            fixed += 1
        updated.append(article)
    if fixed:
        logger.info("Fixed %d google image URLs with category placeholders", fixed)
    return updated


def main() -> None:
    groq_api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not groq_api_key:
        logger.warning("GROQ_API_KEY is not set; using Google Translate fallback.")

    raw_legacy_articles, existing_by_id = load_existing_articles()

    existing_list = purge_old_articles(list(existing_by_id.values()), MAX_ARTICLE_AGE_SECONDS)
    existing_list = purge_non_otaku_articles(existing_list)
    existing_list = fix_google_images(existing_list)

    for art in existing_list:
        t_orig = art.get("title_original") or art.get("title") or ""
        s_orig = art.get("summary_original") or art.get("summary") or ""
        cat = art.get("category", "general")
        # Re-evaluate genres with word-boundary matching to eliminate legacy false-positive Sci-Fi tags
        art["genres"] = extract_genres(
            t_orig,
            s_orig,
            anilist_genres=art.get("genres") if art.get("source", "").startswith("AniList") else None,
            category=cat,
        )
        art["isNSFW"] = detect_nsfw(
            t_orig,
            s_orig,
            raw_genres=art.get("genres"),
            anilist_is_adult=bool(art.get("isNSFW") or art.get("is_adult")),
        )

    existing_list, existing_dedup = deduplicate_articles(existing_list)
    if existing_dedup:
        logger.info("Cleaned %d existing cross-source duplicates", existing_dedup)

    merged_by_id = {a["id"]: a for a in existing_list}
    poster_cache = load_poster_cache()

    with _build_session() as session:
        raw_candidates = fetch_all_feeds_concurrently()

        existing_norm_titles = [
            normalize_title_for_dedup(art.get("title_original") or art.get("title") or "")
            for art in merged_by_id.values()
            if (art.get("title_original") or art.get("title"))
        ]

        new_items: list[dict[str, Any]] = []
        dedup_skipped = 0
        for item in raw_candidates:
            article_id = item["id"]
            if article_id in merged_by_id:
                continue
            if is_duplicate_story(item["title_original"], existing_norm_titles):
                dedup_skipped += 1
                continue
            existing_norm_titles.append(normalize_title_for_dedup(item["title_original"]))
            new_items.append(item)

        if dedup_skipped:
            logger.info("Skipped %d cross-source near-duplicate stories", dedup_skipped)

        items_needing_og = [item for item in new_items if not item.get("image_candidate")]
        if items_needing_og:
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as og_executor:
                og_futures = {
                    og_executor.submit(fetch_og_image, session, item["url"]): item
                    for item in items_needing_og
                }
                for future in as_completed(og_futures):
                    item = og_futures[future]
                    try:
                        item["image_candidate"] = future.result()
                    except Exception:
                        item["image_candidate"] = None

        new_count = 0
        for item in new_items:
            article_id = item["id"]
            image_url = item.pop("image_candidate", None)

            if not image_url:
                series_key = normalize_title_for_cache(
                    extract_series_title(item.get("title_original", "")) or item.get("title_original", "")
                )
                if series_key in poster_cache and not _needs_poster_enrichment(poster_cache[series_key]):
                    image_url = poster_cache[series_key]

            if not image_url:
                image_url = CATEGORY_PLACEHOLDERS.get(
                    item["category"],
                    CATEGORY_PLACEHOLDERS["anime"],
                )

            merged_by_id[article_id] = {
                "id": article_id,
                "url": item["url"],
                "source": item["source"],
                "category": item["category"],
                "published_at": item["published_at"],
                "published_epoch": item.get("published_epoch", 0),
                "image": image_url,
                "title_original": item["title_original"],
                "summary_original": item["summary_original"],
                "title_ar": item["title_original"],
                "summary_ar": item["summary_original"],
                "youtube_id": item.get("youtube_id"),
                "genres": item.get("genres") or [],
                "anilist_genres": item.get("anilist_genres"),
                "score": item.get("score"),
                "isNSFW": item.get("isNSFW", False),
                "is_adult": item.get("is_adult", item.get("isNSFW", False)),
                "work_info": item.get("work_info"),
            }
            new_count += 1

            if image_url and not is_google_image(image_url) and not image_url.startswith("data:image"):
                series_key = normalize_title_for_cache(
                    extract_series_title(item.get("title_original", "")) or item.get("title_original", "")
                )
                if series_key and series_key not in poster_cache:
                    poster_cache[series_key] = image_url

    all_articles = list(merged_by_id.values())
    all_articles.sort(key=lambda a: a.get("published_epoch", 0), reverse=True)
    all_articles, final_dedup = deduplicate_articles(all_articles)
    if final_dedup:
        logger.info("Final deduplication pass removed %d cross-source duplicates", final_dedup)
    sorted_articles = all_articles[:MAX_ARTICLES]

    translated_count = translate_articles(
        sorted_articles,
        groq_api_key=groq_api_key,
        max_translations=MAX_DELTA_TRANSLATIONS,
    )

    items_needing_metadata = sorted(
        [
            a for a in sorted_articles
            if not isinstance(a.get("work_info"), dict) or _needs_poster_enrichment(a.get("image"))
        ],
        key=lambda a: a.get("published_epoch", 0),
        reverse=True,
    )
    missing_cover_assignments = resolve_official_metadata(poster_cache, items_needing_metadata)
    for article_id, cover_url in missing_cover_assignments.items():
        if article_id in merged_by_id:
            merged_by_id[article_id]["image"] = cover_url
    if missing_cover_assignments:
        logger.info("Enriched %d missing/placeholder posters via AniList/Jikan", len(missing_cover_assignments))

    save_poster_cache(poster_cache)

    translate_work_descriptions(sorted_articles, groq_api_key=groq_api_key)

    for art in sorted_articles:
        art.pop("anilist_genres", None)
        art.pop("canonical_title", None)

    stats = publish_outputs(
        sorted_articles,
        legacy_seed_articles=raw_legacy_articles,
    )

    top_24 = sorted_articles[:24]
    arabic_top_24 = sum(
        1 for a in top_24 if re.search(r"[؀-ۿ]", a.get("title_ar") or "")
    )
    logger.info(
        "Verified top 24 articles: %d/24 contain Arabic characters in title_ar.",
        arabic_top_24,
    )
    logger.info(
        "Pipeline complete: %d active articles (%d new, %d translated), %d archived across %d months.",
        stats["news_count"],
        new_count,
        translated_count,
        stats["archive_total"],
        stats["archive_months"],
    )


if __name__ == "__main__":
    main()
