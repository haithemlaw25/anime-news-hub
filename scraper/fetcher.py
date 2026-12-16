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

try:
    from scraper.classifier import (
        classify_article,
        detect_nsfw,
        extract_genres,
        is_otaku_relevant,
    )
    from scraper.config import (
        CATEGORY_PLACEHOLDERS,
        GOOGLE_IMAGE_DOMAINS,
        HEADERS,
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
        load_legacy_news_articles,
        publish_outputs,
    )
    from scraper.translator import translate_articles
except ImportError:
    from classifier import (
        classify_article,
        detect_nsfw,
        extract_genres,
        is_otaku_relevant,
    )
    from config import (
        CATEGORY_PLACEHOLDERS,
        GOOGLE_IMAGE_DOMAINS,
        HEADERS,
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
        load_legacy_news_articles,
        publish_outputs,
    )
    from translator import translate_articles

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


def is_google_image(url: str | None) -> bool:
    if not url:
        return False
    lower = url.lower()
    return any(domain in lower for domain in GOOGLE_IMAGE_DOMAINS)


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
        data = resp.json().get("data", {}).get("Page", {}).get("media", [])
        if data and data[0].get("coverImage", {}).get("large"):
            return data[0]["coverImage"]["large"]
    except Exception as exc:
        logger.debug("AniList cover lookup failed for '%s': %s", title, exc)
    return None


def fetch_fallback_cover(title: str) -> str | None:
    try:
        resp = requests.get(
            "https://api.jikan.moe/v4/anime",
            params={"q": title, "limit": 1},
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("data"):
            img = data["data"][0].get("images", {}).get("jpg", {}).get("large_image_url")
            if img:
                return img
    except Exception:
        pass
    return None


def lookup_missing_covers(cached_posters: dict[str, str], items: list[dict[str, Any]]) -> dict[str, str]:
    lookups_remaining = MAX_ANILIST_LOOKUPS
    new_assignments: dict[str, str] = {}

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

        if not is_otaku_relevant(title_original, summary_original, tag_names):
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
        response = session.get(feed_url, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
        return parse_rss_content(response.content, source_name, category=category)
    except requests.Timeout:
        logger.warning("Timeout fetching %s from %s after %ds", source_name, feed_url, timeout)
        return []
    except requests.RequestException as exc:
        logger.error("Request error for %s (%s): %s", source_name, feed_url, exc)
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
                full_title = f"{prefix}: {title}"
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
                is_nsfw = detect_nsfw(full_title, desc)
                genres = extract_genres(
                    full_title,
                    desc,
                    anilist_genres=media.get("genres"),
                    category=category,
                )
                articles.append({
                    "id": compute_article_id(site_url),
                    "url": site_url,
                    "source": "AniList",
                    "category": category,
                    "published_at": now_iso,
                    "published_epoch": now_epoch,
                    "image_candidate": img_url if is_valid_image_url(img_url) else None,
                    "title_original": full_title,
                    "summary_original": desc,
                    "youtube_id": youtube_id,
                    "genres": genres,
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
        if not art.get("genres"):
            art["genres"] = extract_genres(
                art.get("title_original", ""),
                art.get("summary_original", ""),
                category=art.get("category", "general"),
            )

    merged_by_id = {a["id"]: a for a in existing_list}
    poster_cache = load_poster_cache()

    with requests.Session() as session:
        session.headers.update(HEADERS)

        raw_candidates = fetch_all_feeds_concurrently()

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
                "score": item.get("score"),
                "isNSFW": item.get("isNSFW", False),
            }
            new_count += 1

            if image_url and not is_google_image(image_url) and not image_url.startswith("data:image"):
                title_norm = normalize_title_for_cache(item.get("title_original", ""))
                if title_norm not in poster_cache:
                    poster_cache[title_norm] = image_url

    items_without_image = [
        a for a in merged_by_id.values() if not a.get("image") or is_google_image(a.get("image"))
    ]
    missing_cover_assignments = lookup_missing_covers(poster_cache, items_without_image)
    for article_id, cover_url in missing_cover_assignments.items():
        if article_id in merged_by_id:
            merged_by_id[article_id]["image"] = cover_url

    save_poster_cache(poster_cache)

    all_articles = list(merged_by_id.values())
    all_articles.sort(key=lambda a: a.get("published_epoch", 0), reverse=True)
    sorted_articles = all_articles[:MAX_ARTICLES]

    translated_count = translate_articles(
        sorted_articles,
        groq_api_key=groq_api_key,
        max_translations=MAX_DELTA_TRANSLATIONS,
    )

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
