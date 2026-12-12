import base64
import difflib
import hashlib
import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import feedparser
import requests
from bs4 import BeautifulSoup
from dateutil import parser as date_parser

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("anime_news_fetcher")

BASE_DIR = Path(__file__).resolve().parent.parent
NEWS_JSON_PATH = BASE_DIR / "public" / "data" / "news.json"

REQUEST_TIMEOUT = 10
MAX_WORKERS = 8
MAX_ARTICLES = 300
MAX_TRANSLATIONS_PER_RUN = 48
BATCH_SIZE = 8
TITLE_SIMILARITY_THRESHOLD = 0.85

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions".strip()
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models".strip()
GROQ_PREFERRED_MODELS = (
    "llama-3.1-8b-instant",
    "llama-3.3-70b-versatile",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
)
GROQ_TEMPERATURE = 0.3
GROQ_MAX_RETRIES = 3
GROQ_BATCH_DELAY = 2.5
GROQ_BATCH_TIMEOUT = 30
CIRCUIT_BREAKER_THRESHOLD = 3

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,ja;q=0.8",
}

# (feed_url, source_name, fallback_url, category)
RSS_SOURCES: list[tuple[str, str, str | None, str]] = [
    # Anime (English - 8 sources)
    ("https://www.animenewsnetwork.com/all/rss.xml?ann-edition=us", "Anime News Network", None, "anime"),
    ("https://animecorner.me/feed/", "Anime Corner", None, "anime"),
    ("https://myanimelist.net/rss/news.xml", "MyAnimeList", None, "anime"),
    (
        "https://news.google.com/rss/search?q=site:crunchyroll.com/news&hl=en-US&gl=US&ceid=US:en",
        "Crunchyroll News",
        None,
        "anime",
    ),
    ("https://otakuusamagazine.com/feed/", "Otaku USA", None, "anime"),
    (
        "https://anitrendz.net/news/feed/",
        "Anime Trending",
        "https://news.google.com/rss/search?q=site:anitrendz.net&hl=en-US&gl=US&ceid=US:en",
        "anime",
    ),
    ("https://honeysanime.com/feed/", "Honey's Anime", None, "anime"),
    ("https://www.siliconera.com/feed/", "Siliconera", None, "anime"),
    # Anime (Arabic - 2 sources)
    (
        "https://news.google.com/rss/search?q=anime+site:animemaw.com+OR+site:otakalk.com&hl=ar&gl=EG&ceid=EG:ar",
        "Arabic Anime News",
        None,
        "anime",
    ),
    (
        "https://news.google.com/rss/search?q=site:animeup.com&hl=ar&gl=EG&ceid=EG:ar",
        "AnimeUp Arabic",
        None,
        "anime",
    ),
    # Manga (English - 4 sources)
    ("https://mangabookshelf.com/feed/", "Manga Bookshelf", None, "manga"),
    (
        "https://news.google.com/rss/search?q=site:viz.com/blog+OR+site:viz.com/news&hl=en-US&gl=US&ceid=US:en",
        "VIZ Media News",
        None,
        "manga",
    ),
    (
        "https://news.google.com/rss/search?q=site:kodansha.us&hl=en-US&gl=US&ceid=US:en",
        "Kodansha Manga News",
        None,
        "manga",
    ),
    (
        "https://news.google.com/rss/search?q=site:yenpress.com/news&hl=en-US&gl=US&ceid=US:en",
        "Yen Press News",
        None,
        "manga",
    ),
    # Manga (Arabic - 1 source)
    (
        "https://news.google.com/rss/search?q=manhwa+site:tapas.io&hl=ar&gl=EG&ceid=EG:ar",
        "Arabic Manga News",
        None,
        "manga",
    ),
    # Manhwa (English - 2 sources)
    (
        "https://news.google.com/rss/search?q=webtoon+manhwa+adaptation+OR+release&hl=en-US&gl=US&ceid=US:en",
        "Webtoon News",
        None,
        "manhwa",
    ),
    (
        "https://news.google.com/rss/search?q=%22Naver+Webtoon%22+OR+%22Kakao+Webtoon%22+OR+%22manhwa%22&hl=en-US&gl=US&ceid=US:en",
        "Korean Webtoon News",
        None,
        "manhwa",
    ),
    # Manhwa (Arabic - 1 source)
    (
        "https://news.google.com/rss/search?q=manhwa+site:lezhin.com&hl=en-US&gl=US&ceid=US:en",
        "Lezhin Comics",
        None,
        "manhwa",
    ),
    # Donghua (Chinese animation - 1 source)
    (
        "https://news.google.com/rss/search?q=donghua+site:bilibili.com&hl=en-US&gl=US&ceid=US:en",
        "Bilibili Donghua",
        None,
        "donghua",
    ),
    # Light Novels & Web Novels (English - 2 sources)
    (
        "https://www.wuxiaworld.com/feed/",
        "Wuxia World",
        None,
        "web-novel",
    ),
    (
        "https://comicbook.com/feed/",
        "ComicBook.com",
        None,
        "web-novel",
    ),
    # Light Novels (Arabic - 1 source)
    (
        "https://news.google.com/rss/search?q=%22light%20novel%22+site:novel-full.com&hl=ar&gl=EG&ceid=EG:ar",
        "Arabic Light Novels",
        None,
        "light-novel",
    ),
]

MANHWA_KEYWORDS = (
    "manhwa",
    "webtoon",
    "korean",
    "solo leveling",
    "tower of god",
    "omniscient reader",
    "kakao",
    "naver",
    "tapas",
    "tappytoon",
    "lezhin",
)

MANGA_KEYWORDS = (
    "manga",
    "light novel",
    "chapter",
    "volume",
    "viz media",
    "kodansha",
    "shonen jump",
    "mangaplus",
    "seinen",
    "shojo",
)


def _build_placeholder_svg(label: str, accent: str, secondary: str) -> str:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450">'
        f"<defs>"
        f'<linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="#0b1120"/>'
        f'<stop offset="55%" stop-color="#162032"/>'
        f'<stop offset="100%" stop-color="{secondary}"/>'
        f"</linearGradient>"
        f"</defs>"
        f'<rect width="800" height="450" fill="url(#g)"/>'
        f'<circle cx="680" cy="95" r="120" fill="{accent}" fill-opacity="0.12"/>'
        f'<circle cx="130" cy="370" r="150" fill="{accent}" fill-opacity="0.08"/>'
        f'<rect x="330" y="160" width="140" height="8" rx="4" fill="{accent}" fill-opacity="0.7"/>'
        f'<text x="400" y="235" text-anchor="middle" fill="#e2e8f0" '
        f'font-family="sans-serif" font-size="42" font-weight="700" letter-spacing="4">{label}</text>'
        f'<text x="400" y="278" text-anchor="middle" fill="#94a3b8" '
        f'font-family="sans-serif" font-size="18" letter-spacing="2">OTAKU NEWS HUB</text>'
        f"</svg>"
    )
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


CATEGORY_PLACEHOLDERS = {
    "anime": _build_placeholder_svg("ANIME", "#38bdf8", "#0c4a6e"),
    "manga": _build_placeholder_svg("MANGA", "#10b981", "#064e3b"),
    "manhwa": _build_placeholder_svg("MANHWA", "#ec4899", "#4c1d95"),
    "donghua": _build_placeholder_svg("DONGHUA", "#8b5cf6", "#4c1d95"),
    "novel": _build_placeholder_svg("NOVEL", "#f59e0b", "#92400e"),
    "light-novel": _build_placeholder_svg("LIGHT NOVEL", "#14b8a6", "#166534"),
    "web-novel": _build_placeholder_svg("WEB NOVEL", "#06b6d4", "#197462"),
}


def compute_article_id(url: str) -> str:
    return hashlib.md5(url.encode("utf-8")).hexdigest()


def normalize_title_for_dedup(title: str) -> str:
    return re.sub(r"[^a-z0-9\u0600-\u06ff]+", " ", (title or "").lower()).strip()


def is_duplicate_story(candidate_title: str, existing_norm_titles: list[str]) -> bool:
    norm = normalize_title_for_dedup(candidate_title)
    if not norm or len(norm) < 12:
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


def clean_summary(raw_html: str, max_len: int = 240) -> str:
    text = clean_text(raw_html)
    if len(text) <= max_len:
        return text
    truncated = text[: max_len - 3].rstrip()
    if " " in truncated and len(truncated) > 40:
        truncated = truncated.rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{truncated}..."


def parse_to_utc_iso(raw_date: str | None, parsed_struct: Any = None) -> str:
    if raw_date:
        try:
            dt = date_parser.parse(raw_date, fuzzy=True)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                dt = dt.astimezone(timezone.utc)
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except (ValueError, TypeError, OverflowError):
            pass

    if parsed_struct:
        try:
            dt = datetime(*parsed_struct[:6], tzinfo=timezone.utc)
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except (TypeError, ValueError):
            pass

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_valid_image_url(candidate: str | None) -> bool:
    if not candidate:
        return False
    lowered = candidate.strip().lower()
    if not lowered or lowered.startswith("data:image/gif"):
        return False
    if "1x1" in lowered or ("pixel" in lowered and lowered.endswith(".gif")):
        return False
    return lowered.startswith("http://") or lowered.startswith("https://")


def extract_html_img(raw_html: str, base_url: str) -> str | None:
    if not raw_html:
        return None
    soup = BeautifulSoup(raw_html, "html.parser")
    for img in soup.find_all("img"):
        if img.get("width") == "1" or img.get("height") == "1":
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
        response = session.get(article_url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        meta = soup.find("meta", attrs={"property": re.compile(r"^og:image$", re.I)})
        if meta and meta.get("content"):
            resolved = urljoin(article_url, str(meta["content"]).strip())
            if is_valid_image_url(resolved):
                return resolved
    except Exception as exc:
        logger.debug("Could not extract og:image from %s: %s", article_url, exc)
    return None


def classify_article(title: str, summary: str) -> str | None:
    combined = f"{title} {summary}".lower()
    if any(kw in combined for kw in MANHWA_KEYWORDS):
        return "manhwa"
    if any(kw in combined for kw in MANGA_KEYWORDS):
        return "manga"
    if "anime" in combined or "anime news" in combined or "anime review" in combined:
        return "anime"
    if "donghua" in combined or "chinese anime" in combined:
        return "donghua"
    if "light novel" in combined or "light novel" in summary.lower():
        return "light-novel"
    if "web novel" in combined or "web novel" in summary.lower():
        return "web-novel"
    if "novel" in combined:
        return "novel"
    if "hentai" in combined or "adult" in combined:
        return "manhwa"  # adult content typically manhwa in this context
    return None


YOUTUBE_ID_PATTERN = re.compile(
    r"(?:youtube\.com/(?:watch\?v=|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)


def extract_youtube_id(*texts: str) -> str | None:
    for text in texts:
        if not text:
            continue
        match = YOUTUBE_ID_PATTERN.search(text)
        if match:
            return match.group(1)
    return None


def detect_nsfw(title: str, summary: str) -> bool:
    combined = f"{title} {summary}".lower()
    nsfw_keywords = ("nsfw", "adult", "sexual", "nudity", "explicit", "hentai", "18+", "ecchi", "lewd")
    return any(kw in combined for kw in nsfw_keywords)


def fetch_rss_with_timeout(
    session: requests.Session,
    feed_url: str,
    source_name: str,
    category: str,
    timeout: int = REQUEST_TIMEOUT,
) -> list[dict[str, Any]]:
    try:
        response = session.get(feed_url, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
        return parse_rss_content(response.content, source_name, category)
    except requests.Timeout:
        logger.warning("Timeout fetching %s from %s after %ds", source_name, feed_url, timeout)
        return []
    except requests.RequestException as e:
        logger.error("Request error for %s (%s): %s", source_name, feed_url, e)
        return []


def parse_rss_content(
    content: bytes,
    source_name: str,
    category: str,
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
        published_at = parse_to_utc_iso(
            entry.get("published") or entry.get("updated"),
            entry.get("published_parsed") or entry.get("updated_parsed"),
        )
        image_candidate = extract_entry_image(entry, url)
        content_html = ""
        if entry.get("content") and isinstance(entry["content"][0], dict):
            content_html = entry["content"][0].get("value") or ""
        youtube_id = extract_youtube_id(url, entry.get("summary") or "", content_html)
        is_nsfw = detect_nsfw(title_original, summary_original)
        detected_category = classify_article(title_original, summary_original) or category

        articles.append(
            {
                "id": compute_article_id(url),
                "url": url,
                "source": source_name,
                "category": detected_category,
                "published_at": published_at,
                "image_candidate": image_candidate,
                "title_original": title_original,
                "summary_original": summary_original,
                "youtube_id": youtube_id,
                "genres": [],
                "score": None,
                "isNSFW": is_nsfw,
            }
        )
    return articles


def _parse_rss_url(
    session: requests.Session,
    feed_url: str,
    source_name: str,
    category: str = "anime",
) -> list[dict[str, Any]]:
    logger.info("Fetching RSS feed: %s (%s) [category: %s]", source_name, feed_url, category)
    return fetch_rss_with_timeout(session, feed_url, source_name, category)


def fetch_rss_source(
    feed_url: str,
    source_name: str,
    fallback_url: str | None = None,
    category: str = "anime",
) -> list[dict[str, Any]]:
    with requests.Session() as session:
        session.headers.update(HEADERS)
        try:
            articles = _parse_rss_url(session, feed_url, source_name, category)
            if articles:
                logger.info("Collected %d items from %s", len(articles), source_name)
                return articles
            raise ValueError("Feed returned 0 entries")
        except Exception as exc:
            logger.error("Failed to fetch %s (%s): %s", source_name, feed_url, exc)
            if fallback_url:
                try:
                    articles = _parse_rss_url(session, fallback_url, source_name, category)
                    logger.info("Collected %d items from %s (fallback)", len(articles), source_name)
                    return articles
                except Exception as fb_exc:
                    logger.error("Fallback failed for %s (%s): %s", source_name, fallback_url, fb_exc)
    return []


def fetch_anilist_announcements() -> list[dict[str, Any]]:
    articles: list[dict[str, Any]] = []
    query = """
    query {
      anime: Page(perPage: 15) {
        media(sort: ID_DESC, type: ANIME, status: NOT_YET_RELEASED, format_in: [TV, MOVIE, OVA, ONA]) {
          id
          siteUrl
          title { romaji english }
          description(asHtml: false)
          coverImage { large }
          averageScore
          genres
          status
          trailer { id site }
        }
      }
      manhwa: Page(perPage: 10) {
        media(sort: ID_DESC, type: MANGA, countryOfOrigin: "KR") {
          id
          siteUrl
          title { romaji english }
          description(asHtml: false)
          coverImage { large }
          averageScore
          genres
          status
          trailer { id site }
        }
      }
    }
    """
    try:
        logger.info("Fetching upcoming anime & Korean manhwa announcements from AniList")
        resp = requests.post(
            "https://graphql.anilist.co",
            headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
            json={"query": query},
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json().get("data") or {}
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        groups = [
            ((data.get("anime") or {}).get("media") or [], "anime", "New Anime Announcement"),
            ((data.get("manhwa") or {}).get("media") or [], "manhwa", "New Manhwa Announcement"),
        ]
        for media_list, category, prefix in groups:
            for media in media_list:
                site_url = (media.get("siteUrl") or "").strip()
                title_obj = media.get("title") or {}
                title = clean_text(title_obj.get("english") or title_obj.get("romaji") or "")
                if not site_url or not title:
                    continue
                desc = clean_summary(media.get("description") or f"{prefix} on AniList.")
                img_url = (media.get("coverImage") or {}).get("large")
                trailer = media.get("trailer") or {}
                raw_yt_id = str(trailer.get("id") or "").strip()
                youtube_id = (
                    raw_yt_id
                    if str(trailer.get("site") or "").lower() == "youtube"
                    and re.fullmatch(r"[A-Za-z0-9_-]{11}", raw_yt_id)
                    else None
                )
                is_nsfw = detect_nsfw(f"{prefix}: {title}", desc)
                articles.append(
                    {
                        "id": compute_article_id(site_url),
                        "url": site_url,
                        "source": "AniList",
                        "category": category,
                        "published_at": now_iso,
                        "image_candidate": img_url if is_valid_image_url(img_url) else None,
                        "title_original": f"{prefix}: {title}",
                        "summary_original": desc,
                        "youtube_id": youtube_id,
                        "genres": media.get("genres") or [],
                        "score": media.get("averageScore"),
                        "isNSFW": is_nsfw,
                    }
                )
        logger.info("Collected %d items from AniList", len(articles))
    except Exception as exc:
        logger.error("Failed to fetch AniList announcements: %s", exc)
    return articles


def fetch_all_feeds_concurrently() -> list[dict[str, Any]]:
    raw_candidates: list[dict[str, Any]] = []

    # Fetch RSS sources with proper unpacking of 4-tuple
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {}
        for feed_url, source_name, fallback_url, category in RSS_SOURCES:
            future = executor.submit(fetch_rss_source, feed_url, source_name, fallback_url, category)
            futures[future] = source_name

        # Fetch AniList announcements
        future = executor.submit(fetch_anilist_announcements)
        futures[future] = "AniList"

        for future in as_completed(futures):
            source_name = futures[future]
            try:
                result = future.result(timeout=REQUEST_TIMEOUT * 2)
                raw_candidates.extend(result)
            except Exception as exc:
                logger.error("Worker error for %s: %s", source_name, exc)
    return raw_candidates


def load_existing_articles() -> dict[str, dict[str, Any]]:
    if not NEWS_JSON_PATH.exists():
        return {}
    try:
        with NEWS_JSON_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        existing: dict[str, dict[str, Any]] = {}
        for article in data.get("articles", []):
            article_id = article.get("id")
            if article_id:
                existing[article_id] = article
        logger.info("Loaded %d existing articles from %s", len(existing), NEWS_JSON_PATH)
        return existing
    except Exception as exc:
        logger.error("Failed to load existing news.json (%s); starting fresh.", exc)
        return {}


def needs_translation(article: dict[str, Any]) -> bool:
    title_orig = (article.get("title_original") or "").strip()
    title_ar = (article.get("title_ar") or "").strip()
    if title_orig and (not title_ar or title_ar == title_orig):
        return True

    summary_orig = (article.get("summary_original") or "").strip()
    summary_ar = (article.get("summary_ar") or "").strip()
    if summary_orig and (not summary_ar or summary_ar == summary_orig):
        return True

    return False


class GroqCircuitBreaker:
    def __init__(self, threshold: int = CIRCUIT_BREAKER_THRESHOLD) -> None:
        self.threshold = threshold
        self.consecutive_failures = 0
        self.is_open = False

    def record_success(self) -> None:
        self.consecutive_failures = 0

    def record_failure(self, reason: str) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.threshold and not self.is_open:
            self.is_open = True
            logger.error(
                "Groq circuit breaker tripped after %d consecutive failures (%s); "
                "disabling Groq for the rest of this run.",
                self.consecutive_failures,
                reason,
            )


def verify_groq_api(groq_api_key: str) -> str | None:
    if not groq_api_key:
        return None
    logger.info(
        "Groq pre-flight check: key_len=%d, prefix=%s",
        len(groq_api_key),
        groq_api_key[:4],
    )
    try:
        resp = requests.get(
            GROQ_MODELS_URL,
            headers={
                "Authorization": f"Bearer {groq_api_key}",
                "Accept": "application/json",
            },
            timeout=REQUEST_TIMEOUT,
        )
        if resp.status_code != 200:
            logger.error(
                "Groq pre-flight failed: HTTP %d | Body: %s",
                resp.status_code,
                resp.text[:300],
            )
            return None

        models_data = resp.json().get("data") or []
        available_ids = [m.get("id") for m in models_data if isinstance(m, dict) and m.get("id")]
        safe_ids = [
            m for m in available_ids
            if not any(bad in m.lower() for bad in ("guard", "whisper", "tts"))
        ]
        if not safe_ids:
            logger.error("Groq pre-flight failed: no chat/translation models available.")
            return None

        chosen_model = next(
            (m for m in GROQ_PREFERRED_MODELS if m in safe_ids),
            safe_ids[0],
        )
        logger.info("Groq pre-flight succeeded; using model=%s", chosen_model)
        return chosen_model
    except Exception as exc:
        logger.error("Groq pre-flight exception: %s", exc)
        return None


def translate_batch_with_groq(
    groq_api_key: str,
    model_name: str | None,
    circuit_breaker: GroqCircuitBreaker,
    batch_items: list[dict[str, Any]],
) -> dict[int, tuple[str, str]]:
    if not groq_api_key or not model_name or circuit_breaker.is_open or not batch_items:
        return {}

    system_prompt = (
        "You are an expert Arabic anime, manga, and manhwa news translator. "
        "Translate EVERY item's 'title' and 'summary' into natural, journalistic Modern Standard Arabic (العربية). "
        "NEVER leave 'title_ar' or 'summary_ar' in English; always translate the full sentence into Arabic while "
        "preserving official anime/manga/character/studio proper nouns and using this exact glossary: "
        "Season -> موسم, Cour -> شطر/كُور, Light Novel -> رواية خفيفة, One-shot -> فصل ون-شوت, "
        "PV / Trailer -> عرض تشويقي, Key Visual -> ملصق ترويجي, OVA -> حلقة خاصة (OVA), "
        "Manhwa -> مانهوا, Webtoon -> ويبتون. "
        "Do NOT include trailing truncated '...' artifacts if unnecessary. "
        "Output raw JSON ONLY (no markdown, no code fences, no extra text) with a single key "
        '"translations" containing an array of objects, each with keys "id" (matching the input integer id), '
        '"title_ar", and "summary_ar". If an item\'s "summary" is empty, set "summary_ar" to "".'
    )
    user_payload = json.dumps({"items": batch_items}, ensure_ascii=False)

    headers = {
        "Authorization": f"Bearer {groq_api_key}",
        "Content-Type": "application/json",
    }
    request_body = {
        "model": model_name,
        "temperature": GROQ_TEMPERATURE,
        "max_tokens": 4096,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_payload},
        ],
    }

    for attempt in range(GROQ_MAX_RETRIES):
        try:
            resp = requests.post(
                GROQ_API_URL,
                headers=headers,
                json=request_body,
                timeout=GROQ_BATCH_TIMEOUT,
            )

            if resp.status_code in (400, 401, 403, 404):
                logger.error(
                    "Groq batch HTTP %d: %s",
                    resp.status_code,
                    resp.text[:300],
                )
                circuit_breaker.record_failure(f"HTTP {resp.status_code}")
                return {}

            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After")
                try:
                    wait_seconds = float(retry_after) if retry_after else 2.0 * (2**attempt)
                except ValueError:
                    wait_seconds = 2.0 * (2**attempt)
                if attempt == GROQ_MAX_RETRIES - 1:
                    logger.error("Groq batch HTTP 429: %s", resp.text[:300])
                    circuit_breaker.record_failure("HTTP 429")
                    return {}
                logger.warning("Groq rate limit (429); backing off %.1fs", wait_seconds)
                time.sleep(wait_seconds)
                continue

            if resp.status_code >= 500:
                if attempt == GROQ_MAX_RETRIES - 1:
                    logger.error("Groq batch HTTP %d: %s", resp.status_code, resp.text[:300])
                    circuit_breaker.record_failure(f"HTTP {resp.status_code}")
                    return {}
                wait_seconds = 2.0 * (2**attempt)
                logger.warning("Groq server error (%d); retrying in %.1fs", resp.status_code, wait_seconds)
                time.sleep(wait_seconds)
                continue

            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"].strip()
            if content.startswith("```"):
                content = re.sub(r"^```(?:json)?\s*", "", content, flags=re.I)
                content = re.sub(r"\s*```$", "", content)
            if not content.startswith("{") and not content.startswith("["):
                match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", content)
                if match:
                    content = match.group(1)
            parsed = json.loads(content)
            if isinstance(parsed, list):
                translations_list = parsed
            elif isinstance(parsed, dict):
                translations_list = parsed.get("translations") or []
            else:
                translations_list = []

            results: dict[int, tuple[str, str]] = {}
            for entry in translations_list:
                if not isinstance(entry, dict) or "id" not in entry:
                    continue
                try:
                    item_id = int(entry["id"])
                except (TypeError, ValueError):
                    continue
                title_ar = str(entry.get("title_ar") or "").strip()
                summary_ar = str(entry.get("summary_ar") or "").strip()
                results[item_id] = (title_ar, summary_ar)

            if not results:
                logger.warning("Groq batch returned 0 parsed translations; raw=%s", content[:300])

            circuit_breaker.record_success()
            return results
        except Exception as exc:
            if attempt == GROQ_MAX_RETRIES - 1:
                logger.warning("Groq batch translation failed (%s); keeping original text.", exc)
                circuit_breaker.record_failure(type(exc).__name__)
                return {}
            wait_seconds = 2.0 * (2**attempt)
            logger.warning("Groq batch attempt %d error (%s); retrying in %.1fs", attempt + 1, exc, wait_seconds)
            time.sleep(wait_seconds)

    return {}


def main() -> None:
    groq_api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not groq_api_key:
        logger.warning("GROQ_API_KEY is not set; skipping Arabic translation and using original text.")
        groq_model = None
    else:
        groq_model = verify_groq_api(groq_api_key)

    existing_by_id = load_existing_articles()
    raw_candidates = fetch_all_feeds_concurrently()

    merged_by_id: dict[str, dict[str, Any]] = dict(existing_by_id)
    circuit_breaker = GroqCircuitBreaker()

    with requests.Session() as session:
        session.headers.update(HEADERS)

        existing_norm_titles = [
            normalize_title_for_dedup(art.get("title_original") or "")
            for art in merged_by_id.values()
            if art.get("title_original")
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

        # Fetch missing og:image concurrently for new items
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
                image_url = CATEGORY_PLACEHOLDERS.get(item["category"], CATEGORY_PLACEHOLDERS["anime"])

            merged_by_id[article_id] = {
                "id": article_id,
                "url": item["url"],
                "source": item["source"],
                "category": item["category"],
                "published_at": item["published_at"],
                "image": image_url,
                "title_original": item["title_original"],
                "summary_original": item["summary_original"],
                "title_ar": item["title_original"],
                "summary_ar": item["summary_original"],
                "youtube_id": item.get("youtube_id"),
                "genres": item.get("genres") or [],
                "score": item.get("score"),
                "isNSFW": item.get("isNSFW", False),
            }
            new_count += 1

    sorted_articles = sorted(
        merged_by_id.values(),
        key=lambda a: a.get("published_at", ""),
        reverse=True,
    )[:MAX_ARTICLES]

    translation_queue = [
        art for art in sorted_articles if needs_translation(art)
    ][:MAX_TRANSLATIONS_PER_RUN]
    translated_count = 0

    if groq_model and translation_queue:
        total_chunks = (len(translation_queue) + BATCH_SIZE - 1) // BATCH_SIZE
        for chunk_idx in range(total_chunks):
            if circuit_breaker.is_open:
                break
            start = chunk_idx * BATCH_SIZE
            chunk = translation_queue[start : start + BATCH_SIZE]
            batch_payload = [
                {
                    "id": idx,
                    "title": (art.get("title_original") or "").strip(),
                    "summary": (art.get("summary_original") or "").strip(),
                }
                for idx, art in enumerate(chunk)
            ]
            logger.info(
                "Translating batch %d/%d (%d articles) via Groq",
                chunk_idx + 1,
                total_chunks,
                len(chunk),
            )
            batch_results = translate_batch_with_groq(
                groq_api_key,
                groq_model,
                circuit_breaker,
                batch_payload,
            )
            for idx, art in enumerate(chunk):
                if idx in batch_results:
                    t_ar, s_ar = batch_results[idx]
                    if t_ar and t_ar != art.get("title_original"):
                        art["title_ar"] = t_ar
                        translated_count += 1
                    if art.get("summary_original") and s_ar and s_ar != art.get("summary_original"):
                        art["summary_ar"] = s_ar

            if chunk_idx < total_chunks - 1 and not circuit_breaker.is_open:
                time.sleep(GROQ_BATCH_DELAY)

    output_payload = {
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "articles": sorted_articles,
    }

    NEWS_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    with NEWS_JSON_PATH.open("w", encoding="utf-8") as fh:
        json.dump(output_payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")

    with NEWS_JSON_PATH.open("r", encoding="utf-8") as fh:
        saved_data = json.load(fh)
    top_24 = saved_data.get("articles", [])[:24]
    arabic_top_24 = sum(
        1 for a in top_24 if re.search(r"[\u0600-\u06FF]", a.get("title_ar") or "")
    )
    logger.info(
        "Verified saved %s: %d/24 top articles contain Arabic characters in title_ar.",
        NEWS_JSON_PATH,
        arabic_top_24,
    )

    logger.info(
        "Saved %d total articles (%d new, %d translated) to %s",
        len(sorted_articles),
        new_count,
        translated_count,
        NEWS_JSON_PATH,
    )


if __name__ == "__main__":
    main()
