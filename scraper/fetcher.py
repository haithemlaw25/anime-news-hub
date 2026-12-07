import base64
import hashlib
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin

import feedparser
import requests
from bs4 import BeautifulSoup
from dateutil import parser as date_parser
from deep_translator import GoogleTranslator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("anime_news_fetcher")

BASE_DIR = Path(__file__).resolve().parent.parent
NEWS_JSON_PATH = BASE_DIR / "public" / "data" / "news.json"

REQUEST_TIMEOUT = 15
JIKAN_DELAY_SECONDS = 1.2
TRANSLATION_DELAY_SECONDS = 0.4
MAX_ARTICLES = 200

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,ja;q=0.8",
}

ANN_MANGA_KEYWORDS = (
    "manga",
    "light novel",
    "chapter",
    "volume",
    "manhwa",
    "webtoon",
)
MANHWA_KEYWORDS = (
    "manhwa",
    "webtoon",
    "korean",
    "solo leveling",
    "kakao",
    "naver",
)
NATALIE_MANHWA_KEYWORDS = ("ウェブトゥーン", "webtoon", "manhwa", "韓国")
NATALIE_ANIME_KEYWORDS = ("アニメ", "anime", "劇場版", "声優", "放送")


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
    "manga": _build_placeholder_svg("MANGA", "#a855f7", "#3b0764"),
    "manhwa": _build_placeholder_svg("MANHWA", "#10b981", "#064e3b"),
}


def compute_article_id(url: str) -> str:
    return hashlib.md5(url.encode("utf-8")).hexdigest()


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
    if "1x1" in lowered or "pixel" in lowered and lowered.endswith(".gif"):
        return False
    return lowered.startswith("http://") or lowered.startswith("https://")


def extract_html_img(raw_html: str, base_url: str) -> str | None:
    if not raw_html:
        return None
    soup = BeautifulSoup(raw_html, "html.parser")
    for img in soup.find_all("img"):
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
            resolved = urljoin(entry_url, url.strip())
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


def classify_ann(title: str, summary: str) -> str:
    combined = f"{title} {summary}".lower()
    if any(kw in combined for kw in ANN_MANGA_KEYWORDS):
        return "manga"
    return "anime"


def classify_natalie(title: str, summary: str) -> str:
    combined = f"{title} {summary}"
    combined_lower = combined.lower()
    if any(kw in combined_lower for kw in NATALIE_MANHWA_KEYWORDS):
        return "manhwa"
    if any(kw in combined_lower for kw in NATALIE_ANIME_KEYWORDS):
        return "anime"
    return "manga"


def classify_anime_corner(title: str, summary: str) -> str:
    combined = f"{title} {summary}".lower()
    if any(kw in combined for kw in MANHWA_KEYWORDS):
        return "manhwa"
    if "manga" in combined:
        return "manga"
    return "anime"


def classify_nfnt(title: str, summary: str) -> str:
    combined = f"{title} {summary}".lower()
    if any(kw in combined for kw in MANHWA_KEYWORDS):
        return "manhwa"
    return "manga"


def fetch_rss_source(
    session: requests.Session,
    feed_url: str,
    source_name: str,
    classifier: Callable[[str, str], str],
) -> list[dict[str, Any]]:
    articles: list[dict[str, Any]] = []
    try:
        logger.info("Fetching RSS feed: %s (%s)", source_name, feed_url)
        response = session.get(feed_url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        parsed = feedparser.parse(response.content)
        if parsed.bozo and not parsed.entries:
            logger.warning("Malformed RSS feed for %s: %s", source_name, parsed.bozo_exception)
            return articles

        for entry in parsed.entries:
            url = (entry.get("link") or "").strip()
            title_raw = entry.get("title") or ""
            title_original = clean_text(title_raw)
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
            category = classifier(title_original, summary_original)
            image_candidate = extract_entry_image(entry, url)

            articles.append(
                {
                    "id": compute_article_id(url),
                    "url": url,
                    "source": source_name,
                    "category": category,
                    "published_at": published_at,
                    "image_candidate": image_candidate,
                    "title_original": title_original,
                    "summary_original": summary_original,
                }
            )
        logger.info("Collected %d items from %s", len(articles), source_name)
    except Exception as exc:
        logger.error("Failed to fetch %s (%s): %s", source_name, feed_url, exc)
    return articles


def fetch_jikan_mal_news(session: requests.Session) -> list[dict[str, Any]]:
    articles: list[dict[str, Any]] = []
    seasons_url = "https://api.jikan.moe/v4/seasons/now?limit=5"
    try:
        logger.info("Fetching top 5 airing anime from Jikan: %s", seasons_url)
        resp = session.get(seasons_url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        season_data = resp.json().get("data") or []
        mal_ids = [item.get("mal_id") for item in season_data[:5] if item.get("mal_id")]
    except Exception as exc:
        logger.error("Failed to fetch Jikan seasons/now: %s", exc)
        return articles

    for mal_id in mal_ids:
        time.sleep(JIKAN_DELAY_SECONDS)
        news_url = f"https://api.jikan.moe/v4/anime/{mal_id}/news"
        try:
            logger.info("Fetching Jikan news for mal_id=%s", mal_id)
            news_resp = session.get(news_url, timeout=REQUEST_TIMEOUT)
            news_resp.raise_for_status()
            news_items = news_resp.json().get("data") or []
            for item in news_items:
                url = (item.get("url") or "").strip()
                title_original = clean_text(item.get("title") or "")
                if not url or not title_original:
                    continue

                summary_original = clean_summary(item.get("excerpt") or "")
                published_at = parse_to_utc_iso(item.get("date"))
                images = item.get("images") or {}
                image_candidate = (
                    (images.get("jpg") or {}).get("image_url")
                    or (images.get("webp") or {}).get("image_url")
                )
                if not is_valid_image_url(image_candidate):
                    image_candidate = None

                articles.append(
                    {
                        "id": compute_article_id(url),
                        "url": url,
                        "source": "MyAnimeList",
                        "category": "anime",
                        "published_at": published_at,
                        "image_candidate": image_candidate,
                        "title_original": title_original,
                        "summary_original": summary_original,
                    }
                )
        except Exception as exc:
            logger.error("Failed to fetch Jikan news for mal_id=%s: %s", mal_id, exc)

    logger.info("Collected %d items from MyAnimeList", len(articles))
    return articles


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


def translate_article(
    translator: GoogleTranslator, title_original: str, summary_original: str
) -> tuple[str, str]:
    try:
        title_ar = translator.translate(title_original) if title_original else ""
        if not title_ar:
            title_ar = title_original
        time.sleep(TRANSLATION_DELAY_SECONDS)

        if summary_original:
            summary_ar = translator.translate(summary_original) or summary_original
            time.sleep(TRANSLATION_DELAY_SECONDS)
        else:
            summary_ar = ""

        return title_ar.strip(), summary_ar.strip()
    except Exception as exc:
        logger.warning("Translation failed (%s); keeping original text.", exc)
        time.sleep(TRANSLATION_DELAY_SECONDS)
        return title_original, summary_original


def main() -> None:
    existing_by_id = load_existing_articles()
    session = requests.Session()
    session.headers.update(HEADERS)

    raw_candidates: list[dict[str, Any]] = []
    rss_sources: list[tuple[str, str, Callable[[str, str], str]]] = [
        (
            "https://www.animenewsnetwork.com/all/rss.xml?ann-edition=us",
            "Anime News Network",
            classify_ann,
        ),
        (
            "https://natalie.mu/comic/feed/news",
            "Comic Natalie",
            classify_natalie,
        ),
        (
            "https://mangabookshelf.com/feed/",
            "Manga Bookshelf",
            lambda _t, _s: "manga",
        ),
        (
            "https://animecorner.me/feed/",
            "Anime Corner",
            classify_anime_corner,
        ),
        (
            "https://noflyingnotights.com/feed/",
            "No Flying No Tights",
            classify_nfnt,
        ),
    ]

    for feed_url, source_name, classifier in rss_sources:
        raw_candidates.extend(fetch_rss_source(session, feed_url, source_name, classifier))

    raw_candidates.extend(fetch_jikan_mal_news(session))

    translator = GoogleTranslator(source="auto", target="ar")
    merged_by_id: dict[str, dict[str, Any]] = dict(existing_by_id)
    new_count = 0

    for item in raw_candidates:
        article_id = item["id"]
        if article_id in merged_by_id:
            continue

        image_url = item.pop("image_candidate", None)
        if not image_url:
            image_url = fetch_og_image(session, item["url"])
        if not image_url:
            image_url = CATEGORY_PLACEHOLDERS.get(item["category"], CATEGORY_PLACEHOLDERS["anime"])

        title_ar, summary_ar = translate_article(
            translator, item["title_original"], item["summary_original"]
        )

        merged_by_id[article_id] = {
            "id": article_id,
            "url": item["url"],
            "source": item["source"],
            "category": item["category"],
            "published_at": item["published_at"],
            "image": image_url,
            "title_original": item["title_original"],
            "summary_original": item["summary_original"],
            "title_ar": title_ar,
            "summary_ar": summary_ar,
        }
        new_count += 1

    sorted_articles = sorted(
        merged_by_id.values(),
        key=lambda a: a.get("published_at", ""),
        reverse=True,
    )[:MAX_ARTICLES]

    output_payload = {
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "articles": sorted_articles,
    }

    NEWS_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    with NEWS_JSON_PATH.open("w", encoding="utf-8") as fh:
        json.dump(output_payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")

    logger.info(
        "Saved %d total articles (%d new) to %s",
        len(sorted_articles),
        new_count,
        NEWS_JSON_PATH,
    )


if __name__ == "__main__":
    main()
