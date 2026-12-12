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
import warnings
from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning
from dateutil import parser as date_parser

# Ignore BeautifulSoup warning about markup
warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("anime_news_fetcher")

BASE_DIR = Path(__file__).resolve().parent.parent
NEWS_JSON_PATH = BASE_DIR / "public" / "data" / "news.json"
POSTER_CACHE_PATH = BASE_DIR / "public" / "data" / "poster_cache.json"

REQUEST_TIMEOUT = 10
MAX_WORKERS = 8
MAX_ARTICLES = 300
MAX_TRANSLATIONS_PER_RUN = 48
BATCH_SIZE = 8
TITLE_SIMILARITY_THRESHOLD = 0.85
MAX_ANILIST_LOOKUPS = 15

# 72 hours = 3 days in seconds
MAX_ARTICLE_AGE_SECONDS = 72 * 3600
# Max articles to translate per run (newest first)
MAX_DELTA_TRANSLATIONS = 40

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions".strip()
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models".strip()
GROQ_PREFERRED_MODELS = (
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
)
GROQ_TEMPERATURE = 0.3
GROQ_MAX_RETRIES = 3
GROQ_BATCH_DELAY = 2.5
GROQ_BATCH_TIMEOUT = 30
CIRCUIT_BREAKER_THRESHOLD = 3

OTAKU_KEYWORDS = (
    "anime", "manga", "manhwa", "manhua", "donghua", "webtoon", "manhwa",
    "light novel", "web novel", "isekai", "shonen", "seinen", "shojo",
    "ova", "cour", "episodic", "episode",
    "crunchyroll", "anilist", "myanimelist", "mal",
    "shueisha", "kodansha", "kadokawa", "mappa", "ufotable", "toei",
    "أنمي", "مانغا", "مانهوا", "دونغهوا", "رواية خفيفة", "ويب تون",
    "نوفل", "رواية", "موسم", "حلقة", "موسم", "موسم",
)

NON_OTAKU_KEYWORDS = (
    "witcher", "star wars", "marvel", "dc comics", "x-men", "doctor doom", "thanos", "ultron",
    "sony", "ps5", "playstation", "xbox", "steam", "pc game", "sonic", "cyberpunk",
    "avengers", "doomsday", "robert downey", "keanu reeves", "capcom", "resident evil",
    "sanrio", "hello kitty", "wolverine", "polygon", "kenner", "gta", "naughty dog",
    "fantastic four", "spider-man", "batman", "superman", "justice league", "mcu",
    "game awards", "tga", "game of the year", "nintendo", "switch", "zelda",
    "persona", "final fantasy", "dragon quest", "elden ring", "fromsoftware",
    "armored core", "silksong", "hollow knight", "metroid", "pokemon", "pokémon",
    "digimon", "yugioh", "yu-gi-oh", "magic the gathering", "mtg", "dungeons & dragons",
    "critical role", "baldur's gate", "skyrim", "fallout", "elder scrolls",
    "call of duty", "battlefield", "apex legends", "fortnite", "valorant",
    "league of legends", "dota", "counter-strike", "cs2", "cs:go",
    "overwatch", "rocket league", "minecraft", "roblox", "among us",
    "god of war", "horizon", "last of us", "uncharted", "ghost of tsushima",
    "spiderman", "miles morales", "ratchet", "clank", "demon's souls",
    "returnal", "deathloop", "prey", "dishonored", "dishonored 2",
    "hitman", "assassin's creed", "far cry", "watch dogs", "division",
    "rainbow six", "siege", "destiny", "destiny 2", "halo", "gears of war",
    "forza", "gran turismo", "need for speed", "burnout", "f1", "fia",
    "madden", "fifa", "ea sports", "2k", "nba 2k", "mlb the show",
    "street fighter", "tekken", "guilty gear", "blazblue", "king of fighters",
    "smash bros", "super smash", "pikmin", "kirby", "donkey kong",
    "metroid prime", "metroid dread", "pokemon scarlet", "pokemon violet",
    "pokemon legends", "pokemon arceus", "pokémon scarlet", "pokémon violet",
)

GOOGLE_IMAGE_DOMAINS = ("googleusercontent.com", "gstatic.com", "google.com", "lh3.googleusercontent.com")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,ja;q=0.8",
}

RSS_SOURCES: list[tuple[str, str, str | None, str]] = [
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
    (
        "https://news.google.com/rss/search?q=أخبار+الأنمي+OR+أنمي+جديد&hl=ar&gl=SA&ceid=SA:ar",
        "Arabic Anime News",
        None,
        "anime",
    ),
    (
        "https://news.google.com/rss/search?q=مانغا+OR+مانهوا&hl=ar&gl=SA&ceid=SA:ar",
        "Arabic Manga/Manhwa",
        None,
        "manga",
    ),
    (
        "https://news.google.com/rss/search?q=donghua+anime+OR+chinese+anime&hl=en-US&gl=US&ceid=US:en",
        "Donghua News",
        None,
        "donghua",
    ),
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
    (
        "https://news.google.com/rss/search?q=chinese+animation+donghua+release&hl=en-US&gl=US&ceid=US:en",
        "Donghua News",
        None,
        "donghua",
    ),
]

MANHWA_KEYWORDS = (
    "manhwa", "webtoon", "korean", "solo leveling", "tower of god",
    "omniscient reader", "kakao", "naver", "tapas", "tappytoon", "lezhin",
)

MANGA_KEYWORDS = (
    "manga", "light novel", "chapter", "volume", "viz media", "kodansha",
    "shonen jump", "mangaplus", "seinen", "shojo",
)


def is_otaku_relevant(title: str, summary: str, tags: list[str] = None) -> bool:
    combined = f"{title} {summary}".lower()
    if not any(kw in combined for kw in OTAKU_KEYWORDS):
        return False
    if any(kw in combined for kw in NON_OTAKU_KEYWORDS):
        return False
    if tags:
        for tag in tags:
            if any(kw in tag.lower() for kw in OTAKU_KEYWORDS):
                return True
    return True


def is_google_image(url: str | None) -> bool:
    if not url:
        return False
    lower = url.lower()
    return any(domain in lower for domain in GOOGLE_IMAGE_DOMAINS)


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
    return re.sub(r"[^a-z0-9؀-ۿ]+", " ", (title or "").lower()).strip()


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
            # Penalize future dates (>5 min in future) by clamping to now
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

    # No valid date - penalize heavily (epoch = 0 so it sorts to bottom)
    return 0, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_valid_image_url(candidate: str | None) -> bool:
    if not candidate:
        return False
    lowered = candidate.strip().lower()
    if not lowered or lowered.startswith("data:image/gif"):
        return False
    if "1x1" in lowered or ("pixel" in lowered and lowered.endswith(".gif")):
        return False
    if is_google_image(lowered):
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
        response = session.get(
            article_url,
            headers=HEADERS,
            timeout=4,
            stream=True,
            chunk_size=8192,
        )
        response.raise_for_status()
        content = b""
        for i, chunk in enumerate(response.iter_content(chunk_size=8192)):
            if i >= 3:
                break
            content += chunk
        soup = BeautifulSoup(content, "html.parser")
        for prop in ("property", "name"):
            meta = soup.find("meta", attrs={prop: re.compile(r"^og:image$", re.I)})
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
        return "manhwa"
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


def load_poster_cache() -> dict[str, str]:
    if not POSTER_CACHE_PATH.exists():
        return {}
    try:
        with POSTER_CACHE_PATH.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_poster_cache(cache: dict[str, str]) -> None:
    with POSTER_CACHE_PATH.open("w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, indent=2)


def normalize_title_for_cache(title: str) -> str:
    return re.sub(r"[^\w\s]", "", title.lower()).strip()


def fetch_anilist_cover(title: str) -> str | None:
    query = """
    query ($search: String) {
      Page(pageSize: 1) {
        media(search: $search, type: [ANIME, MANGA, LIGHT_NOVEL], status: PUBLISHING, isAdult: false) {
          coverImage { large }
        }
      }
    }
    """
    try:
        resp = requests.post(
            "https://graphql.anilist.co",
            headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
            json={"query": query, "variables": {"search": title}},
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json().get("data", {}).get("page", {}).get("media", [])
        if data and data[0].get("coverImage", {}).get("large"):
            return data[0]["coverImage"]["large"]
    except Exception as e:
        logger.debug("AniList cover lookup failed for '%s': %s", title, e)
    return None


def fetch_fallback_cover(title: str) -> str | None:
    try:
        resp = requests.get(
            f"https://api.jikan.moe/v4/anime",
            params={"q": title, "limit": 1},
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("data"):
            img = data["data"][0].get("image", {}).get("large")
            if img:
                return img
    except Exception:
        pass
    return None


def lookup_missing_covers(cached_posters: dict[str, str], items: list[dict[str, Any]]) -> dict[str, str]:
    lookups_remaining = MAX_ANILIST_LOOKUPS
    new_assignments = {}

    for item in items:
        article_id = item["id"]
        if item.get("image"):
            continue
        title = item.get("title_original", "") or ""
        norm_title = normalize_title_for_cache(title)
        if norm_title in cached_posters:
            new_assignments[article_id] = cached_posters[norm_title]
            continue

        if lookups_remaining <= 0:
            break

        cover = fetch_anilist_cover(title)
        if not cover:
            cover = fetch_fallback_cover(title)

        if cover and is_valid_image_url(cover):
            cached_posters[norm_title] = cover
            new_assignments[article_id] = cover
            lookups_remaining -= 1
            time.sleep(0.4)

    return new_assignments


def fetch_rss_with_timeout(
    session: requests.Session,
    feed_url: str,
    source_name: str,
    timeout: int = REQUEST_TIMEOUT,
) -> list[dict[str, Any]]:
    try:
        response = session.get(feed_url, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
        return parse_rss_content(response.content, source_name)
    except requests.Timeout:
        logger.warning("Timeout fetching %s from %s after %ds", source_name, feed_url, timeout)
        return []
    except requests.RequestException as e:
        logger.error("Request error for %s (%s): %s", source_name, feed_url, e)
        return []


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
        tag_names = [t.get("term") or t if isinstance(t, str) else str(t) for t in entry_tags]

        if not is_otaku_relevant(title_original, summary_original, tag_names):
            continue

        published_epoch, published_at = parse_to_utc_epoch(
            entry.get("published") or entry.get("updated"),
            entry.get("published_parsed") or entry.get("updated_parsed"),
        )
        image_candidate = extract_entry_image(entry, url)
        youtube_id = extract_youtube_id(url, entry.get("summary") or "", raw_summary)
        is_nsfw = detect_nsfw(title_original, summary_original)
        detected_category = classify_article(title_original, summary_original) or category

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
            "genres": [],
            "score": None,
            "isNSFW": is_nsfw,
        })
    return articles


def _parse_rss_url(
    session: requests.Session,
    feed_url: str,
    source_name: str,
    category: str = "anime",
) -> list[dict[str, Any]]:
    logger.info("Fetching RSS feed: %s (%s) [category: %s]", source_name, feed_url, category)
    return fetch_rss_with_timeout(session, feed_url, source_name)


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
        now_epoch = int(datetime.now(timezone.utc).timestamp())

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
                articles.append({
                    "id": compute_article_id(site_url),
                    "url": site_url,
                    "source": "AniList",
                    "category": category,
                    "published_at": now_iso,
                    "published_epoch": now_epoch,
                    "image_candidate": img_url if is_valid_image_url(img_url) else None,
                    "title_original": f"{prefix}: {title}",
                    "summary_original": desc,
                    "youtube_id": youtube_id,
                    "genres": media.get("genres") or [],
                    "score": media.get("averageScore"),
                    "isNSFW": is_nsfw,
                })
        logger.info("Collected %d items from AniList", len(articles))
    except Exception as exc:
        logger.error("Failed to fetch AniList announcements: %s", exc)
    return articles


def fetch_all_feeds_concurrently() -> list[dict[str, Any]]:
    raw_candidates: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {}
        for feed_url, source_name, fallback_url, category in RSS_SOURCES:
            future = executor.submit(fetch_rss_source, feed_url, source_name, fallback_url, category)
            futures[future] = source_name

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


def clean_obsolete_images(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned = []
    for article in articles:
        img_url = article.get("image")
        if img_url and is_google_image(img_url):
            article = dict(article)
            article["image"] = None
        cleaned.append(article)
    return cleaned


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
        title = article.get("title_original", "") or ""
        summary = article.get("summary_original", "") or ""
        if not is_otaku_relevant(title, summary):
            purged += 1
            continue
        kept.append(article)
    if purged:
        logger.info("Purged %d non-otaku articles", purged)
    return kept


def fix_google_images(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace google image URLs with category placeholders."""
    fixed = 0
    for article in articles:
        img_url = article.get("image")
        if img_url and is_google_image(img_url):
            article = dict(article)
            article["image"] = CATEGORY_PLACEHOLDERS.get(article["category"], CATEGORY_PLACEHOLDERS["anime"])
            fixed += 1
    if fixed:
        logger.info("Fixed %d google image URLs with category placeholders", fixed)
    return articles


def translate_batch_google(texts: list[str], target_lang: str = "ar") -> list[str]:
    """Fallback translation using Google Translate (free, no API key)."""
    translated = []
    for text in texts:
        if not text or not text.strip():
            translated.append("")
            continue
        try:
            # Use Google Translate web endpoint (no API key required)
            url = "https://translate.googleapis.com/translate_a/single"
            params = {
                "client": "gtx",
                "sl": "auto",
                "tl": target_lang,
                "dt": "t",
                "q": text,
            }
            resp = requests.get(url, params=params, headers=HEADERS, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if data and data[0] and data[0][0] and data[0][0][0]:
                translated.append(data[0][0][0])
            else:
                translated.append(text)
        except Exception as e:
            logger.debug("Google translate failed for '%s': %s", text[:50], e)
            translated.append(text)
        time.sleep(0.1)  # Rate limiting
    return translated


class GroqCircuitBreaker:
    def __init__(self):
        self.failures = 0
        self.is_open = False

    def record_success(self):
        self.failures = 0
        self.is_open = False

    def record_failure(self):
        self.failures += 1
        if self.failures >= CIRCUIT_BREAKER_THRESHOLD:
            self.is_open = True
            logger.warning("Groq circuit breaker OPEN - too many failures")


def translate_batch_with_groq(
    api_key: str,
    model: str,
    circuit_breaker: GroqCircuitBreaker,
    batch_payload: list[dict[str, Any]],
) -> dict[int, tuple[str, str]]:
    results = {}
    for attempt in range(GROQ_MAX_RETRIES):
        try:
            prompt = build_translation_prompt(batch_payload)
            resp = requests.post(
                GROQ_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": GROQ_TEMPERATURE,
                    "max_tokens": 2000,
                },
                timeout=GROQ_BATCH_TIMEOUT,
            )
            if resp.status_code == 429:
                raise requests.RequestException("Rate limited")
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            parsed = parse_translation_response(content, batch_payload)
            circuit_breaker.record_success()
            return parsed
        except Exception as e:
            circuit_breaker.record_failure()
            logger.warning("Groq translation attempt %d/%d failed: %s", attempt + 1, GROQ_MAX_RETRIES, e)
            if circuit_breaker.is_open:
                break
            time.sleep(2 ** attempt)
    return results


def build_translation_prompt(batch_payload: list[dict[str, Any]]) -> str:
    items = []
    for item in batch_payload:
        items.append(f"ID: {item['id']}\nTitle: {item['title']}\nSummary: {item['summary']}")
    joined = "\n---\n".join(items)
    return f"""Translate the following anime/manga news items to Arabic. Keep names, titles, and proper nouns in their original form when appropriate. Return JSON array with objects: {{"id": int, "title_ar": str, "summary_ar": str}}.

{joined}"""


def parse_translation_response(content: str, batch_payload: list[dict[str, Any]]) -> dict[int, tuple[str, str]]:
    results = {}
    try:
        # Try to extract JSON from response
        json_match = re.search(r'\[.*\]', content, re.DOTALL)
        if json_match:
            translations = json.loads(json_match.group())
            for t in translations:
                idx = t.get("id")
                if idx is not None and idx < len(batch_payload):
                    title_ar = t.get("title_ar", "").strip()
                    summary_ar = t.get("summary_ar", "").strip()
                    if title_ar or summary_ar:
                        results[idx] = (title_ar, summary_ar)
    except Exception as e:
        logger.debug("Failed to parse translation response: %s", e)
    return results


def main() -> None:
    groq_api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not groq_api_key:
        logger.warning("GROQ_API_KEY is not set; using Google Translate fallback.")
        groq_model = None
    else:
        groq_model = "llama-3.3-70b-versatile"

    # Load existing articles
    existing_by_id = load_existing_articles()

    # Purge old articles (>72h) from existing
    existing_list = list(existing_by_id.values())
    existing_list = purge_old_articles(existing_list, MAX_ARTICLE_AGE_SECONDS)
    existing_by_id = {a["id"]: a for a in existing_list}

    # Purge non-otaku articles from existing
    existing_list = list(existing_by_id.values())
    existing_list = purge_non_otaku_articles(existing_list)
    existing_by_id = {a["id"]: a for a in existing_list}

    # Fix google images in existing
    existing_list = list(existing_by_id.values())
    existing_list = fix_google_images(existing_list)
    existing_by_id = {a["id"]: a for a in existing_list}

    merged_by_id = existing_by_id.copy()

    poster_cache = load_poster_cache()

    with requests.Session() as session:
        session.headers.update(HEADERS)

        raw_candidates = fetch_all_feeds_concurrently()

        existing_norm_titles = [
            normalize_title_for_dedup(art.get("title_original") or "")
            for art in existing_by_id.values()
            if art.get("title_original")
        ]

        new_items: list[dict[str, Any]] = []
        dedup_skipped = 0
        for item in raw_candidates:
            article_id = item["id"]
            if article_id in existing_by_id:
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
                title_norm = normalize_title_for_cache(item.get("title_original", ""))
                if title_norm in poster_cache:
                    image_url = poster_cache[title_norm]

            if not image_url:
                image_url = CATEGORY_PLACEHOLDERS.get(item["category"], CATEGORY_PLACEHOLDERS["anime"])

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
                "score": item.get("score"),
                "isNSFW": item.get("isNSFW", False),
            }
            new_count += 1

            if image_url and not is_google_image(image_url) and not image_url.startswith("data:image"):
                title_norm = normalize_title_for_cache(item.get("title_original", ""))
                if title_norm not in poster_cache:
                    poster_cache[title_norm] = image_url

    # Look up missing covers using AniList/Jikan for items without images
    items_without_image = [a for a in merged_by_id.values() if not a.get("image") or is_google_image(a.get("image"))]
    missing_cover_assignments = lookup_missing_covers(poster_cache, items_without_image)
    for article_id, cover_url in missing_cover_assignments.items():
        if article_id in merged_by_id:
            merged_by_id[article_id]["image"] = cover_url

    save_poster_cache(poster_cache)

    # Sort by epoch descending (newest first), cap at MAX_ARTICLES
    all_articles = list(merged_by_id.values())
    all_articles.sort(key=lambda a: a.get("published_epoch", 0), reverse=True)
    sorted_articles = all_articles[:MAX_ARTICLES]

    # Delta Translation: translate up to MAX_DELTA_TRANSLATIONS newest untranslated articles
    translation_queue = [
        art for art in sorted_articles if needs_translation(art)
    ][:MAX_DELTA_TRANSLATIONS]
    translated_count = 0

    if translation_queue:
        # Try Groq first if available
        if groq_model:
            circuit_breaker = GroqCircuitBreaker()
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

        # Fallback: Google Translate for remaining untranslated
        remaining_untranslated = [art for art in translation_queue if needs_translation(art)]
        if remaining_untranslated:
            logger.info("Fallback translating %d articles via Google Translate", len(remaining_untranslated))
            titles = [art.get("title_original", "") for art in remaining_untranslated]
            summaries = [art.get("summary_original", "") for art in remaining_untranslated]
            titles_ar = translate_batch_google(titles)
            summaries_ar = translate_batch_google(summaries)
            for art, t_ar, s_ar in zip(remaining_untranslated, titles_ar, summaries_ar):
                if t_ar and t_ar != art.get("title_original"):
                    art["title_ar"] = t_ar
                    translated_count += 1
                if s_ar and s_ar != art.get("summary_original"):
                    art["summary_ar"] = s_ar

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
        1 for a in top_24 if re.search(r"[؀-ۿ]", a.get("title_ar") or "")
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