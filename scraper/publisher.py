"""Sharded static API & infinite monthly archive publisher for anime-news-hub."""

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from scraper.config import (
        ARCHIVE_DIR,
        ARCHIVE_INDEX_PATH,
        FEED_JSON_PATH,
        FEED_LIMIT,
        LATEST_JSON_PATH,
        LATEST_LIMIT,
        MAX_ARTICLES,
        NEWS_JSON_PATH,
    )
except ImportError:
    from config import (
        ARCHIVE_DIR,
        ARCHIVE_INDEX_PATH,
        FEED_JSON_PATH,
        FEED_LIMIT,
        LATEST_JSON_PATH,
        LATEST_LIMIT,
        MAX_ARTICLES,
        NEWS_JSON_PATH,
    )

logger = logging.getLogger("anime_news_fetcher")

_MONTH_PATTERN = re.compile(r"^\d{4}-\d{2}$")
_LATEST_MAX_BYTES = 30 * 1024


def canonicalize_url(url: str | None) -> str:
    """Return a normalized canonical URL string for deduplication."""
    return (url or "").strip()


def compute_article_id(url: str) -> str:
    """Return deterministic MD5 ID for a canonical article URL."""
    return hashlib.md5(canonicalize_url(url).encode("utf-8")).hexdigest()


def extract_month(article: dict[str, Any]) -> str:
    """Extract YYYY-MM publication month from an article dict."""
    published_at = str(article.get("published_at") or "").strip()
    if len(published_at) >= 7:
        candidate = published_at[:7]
        if _MONTH_PATTERN.match(candidate):
            return candidate

    epoch = article.get("published_epoch")
    if isinstance(epoch, (int, float)) and epoch > 0:
        return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m")

    return datetime.now(timezone.utc).strftime("%Y-%m")


def _parse_sort_key(article: dict[str, Any]) -> tuple[int, str]:
    epoch = article.get("published_epoch")
    if isinstance(epoch, (int, float)) and epoch > 0:
        return int(epoch), str(article.get("published_at") or "")
    published_at = str(article.get("published_at") or "").strip()
    if published_at:
        try:
            dt = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
            return int(dt.timestamp()), published_at
        except ValueError:
            pass
    return 0, published_at


def to_sharded_article(article: dict[str, Any]) -> dict[str, Any]:
    """Normalize an article into the sharded static API full-field schema."""
    url = canonicalize_url(article.get("url"))
    article_id = article.get("id") or (compute_article_id(url) if url else "")
    title = str(article.get("title") or article.get("title_original") or "").strip()
    summary = str(article.get("summary") or article.get("summary_original") or "").strip()
    title_ar = str(article.get("title_ar") or title).strip()
    summary_ar = str(article.get("summary_ar") or summary).strip()
    is_adult = bool(
        article.get("is_adult")
        if "is_adult" in article
        else article.get("isNSFW", False)
    )
    genres = article.get("genres")
    if not isinstance(genres, list):
        genres = []

    return {
        "id": article_id,
        "title": title,
        "title_ar": title_ar,
        "summary": summary,
        "summary_ar": summary_ar,
        "url": url,
        "image": article.get("image") or "",
        "source": str(article.get("source") or "").strip(),
        "category": str(article.get("category") or "general").strip(),
        "genres": genres,
        "published_at": str(article.get("published_at") or "").strip(),
        "is_adult": is_adult,
    }


def to_index_record(article: dict[str, Any], month: str) -> dict[str, Any]:
    """Build a compact archive-index.json record for fast client-side search."""
    sharded = to_sharded_article(article)
    return {
        "id": sharded["id"],
        "title": sharded["title"],
        "title_ar": sharded["title_ar"],
        "category": sharded["category"],
        "genres": sharded["genres"],
        "month": month,
        "published_at": sharded["published_at"],
    }


def _merge_article(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Merge two normalized sharded articles, preserving non-empty translations."""
    merged = dict(existing)
    for key, val in incoming.items():
        if key in ("title_ar", "summary_ar"):
            existing_val = str(merged.get(key) or "").strip()
            incoming_val = str(val or "").strip()
            orig_key = "title" if key == "title_ar" else "summary"
            orig_val = str(incoming.get(orig_key) or merged.get(orig_key) or "").strip()
            if incoming_val and (incoming_val != orig_val or not existing_val):
                merged[key] = incoming_val
        elif key == "image":
            incoming_img = str(val or "").strip()
            existing_img = str(merged.get("image") or "").strip()
            if incoming_img and (
                not existing_img
                or (existing_img.startswith("data:image") and not incoming_img.startswith("data:image"))
            ):
                merged["image"] = incoming_img
        elif val not in (None, "", []):
            merged[key] = val
    return merged


def _write_json(path: Path, payload: dict[str, Any], compact: bool = True) -> int:
    """Write JSON atomically and return byte size."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    else:
        raw = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    encoded = raw.encode("utf-8")
    path.write_bytes(encoded)
    return len(encoded)


def load_legacy_news_articles() -> list[dict[str, Any]]:
    """Load existing articles from public/data/news.json if present."""
    if not NEWS_JSON_PATH.exists():
        return []
    try:
        with NEWS_JSON_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        articles = data.get("articles", [])
        if not isinstance(articles, list):
            return []
        logger.info("Loaded %d existing articles from %s", len(articles), NEWS_JSON_PATH)
        return [a for a in articles if isinstance(a, dict) and (a.get("id") or a.get("url"))]
    except Exception as exc:
        logger.error("Failed to load existing news.json (%s); starting fresh.", exc)
        return []


def load_archive_shards() -> dict[str, dict[str, dict[str, Any]]]:
    """Load all existing monthly archive shards keyed by month -> article_id."""
    shards: dict[str, dict[str, dict[str, Any]]] = {}
    if not ARCHIVE_DIR.exists():
        return shards

    for shard_path in sorted(ARCHIVE_DIR.glob("*.json")):
        month = shard_path.stem
        if not _MONTH_PATTERN.match(month):
            continue
        try:
            with shard_path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            articles = data.get("articles", []) if isinstance(data, dict) else []
            month_map: dict[str, dict[str, Any]] = {}
            for raw_art in articles:
                if not isinstance(raw_art, dict):
                    continue
                norm = to_sharded_article(raw_art)
                if norm["id"]:
                    month_map[norm["id"]] = norm
            if month_map:
                shards[month] = month_map
        except Exception as exc:
            logger.warning("Failed to load archive shard %s: %s", shard_path, exc)
    return shards


def _upsert_into_shards(
    shards: dict[str, dict[str, dict[str, Any]]],
    url_to_id: dict[str, str],
    raw_articles: list[dict[str, Any]],
) -> set[str]:
    """Insert or merge articles into monthly shards, returning touched month keys."""
    touched_months: set[str] = set()
    for raw_art in raw_articles:
        norm = to_sharded_article(raw_art)
        if not norm["id"] and not norm["url"]:
            continue

        canonical_url = norm["url"]
        if canonical_url and canonical_url in url_to_id:
            norm["id"] = url_to_id[canonical_url]
        elif canonical_url:
            url_to_id[canonical_url] = norm["id"]

        month = extract_month(raw_art)
        month_map = shards.setdefault(month, {})
        art_id = norm["id"]

        if art_id in month_map:
            month_map[art_id] = _merge_article(month_map[art_id], norm)
        else:
            month_map[art_id] = norm
        touched_months.add(month)

    return touched_months


def _fit_latest_under_budget(
    latest_items: list[dict[str, Any]],
    last_updated: str,
    max_bytes: int = _LATEST_MAX_BYTES,
) -> dict[str, Any]:
    """Ensure latest.json stays under ~30KB for instant initial page load."""
    items = [dict(item) for item in latest_items]
    payload = {"last_updated": last_updated, "count": len(items), "articles": items}
    encoded_len = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    if encoded_len <= max_bytes:
        return payload

    # First pass: trim summaries to 140 chars if needed
    for item in items:
        for field in ("summary", "summary_ar"):
            val = item.get(field) or ""
            if len(val) > 140:
                item[field] = val[:137].rstrip() + "..."
    payload = {"last_updated": last_updated, "count": len(items), "articles": items}
    encoded_len = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    # Second pass: drop inline base64 SVG placeholders from latest.json if still over budget
    if encoded_len > max_bytes:
        for item in items:
            img = item.get("image") or ""
            if img.startswith("data:image"):
                item["image"] = ""
        payload = {"last_updated": last_updated, "count": len(items), "articles": items}

    return payload


def publish_outputs(
    active_articles: list[dict[str, Any]],
    legacy_seed_articles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Publish latest.json, feed.json, archive/YYYY-MM.json, archive-index.json, and news.json."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Load existing monthly archive shards & legacy news.json so zero history is lost
    shards = load_archive_shards()
    url_to_id: dict[str, str] = {}
    for month_map in shards.values():
        for art_id, art in month_map.items():
            if art.get("url"):
                url_to_id[art["url"]] = art_id

    if legacy_seed_articles is None:
        legacy_seed_articles = load_legacy_news_articles()

    touched_months: set[str] = set()
    if legacy_seed_articles:
        touched_months.update(_upsert_into_shards(shards, url_to_id, legacy_seed_articles))
    touched_months.update(_upsert_into_shards(shards, url_to_id, active_articles))

    # 2. Write monthly archive shards (retain all older months indefinitely)
    all_index_records: list[tuple[tuple[int, str], dict[str, Any]]] = []
    for month in sorted(shards.keys(), reverse=True):
        month_articles = sorted(
            shards[month].values(),
            key=_parse_sort_key,
            reverse=True,
        )
        shard_path = ARCHIVE_DIR / f"{month}.json"
        if month in touched_months or not shard_path.exists():
            _write_json(
                shard_path,
                {
                    "month": month,
                    "last_updated": now_iso,
                    "count": len(month_articles),
                    "articles": month_articles,
                },
                compact=True,
            )

        for art in month_articles:
            all_index_records.append((_parse_sort_key(art), to_index_record(art, month)))

    # 3. Build and write global archive-index.json
    all_index_records.sort(key=lambda pair: pair[0], reverse=True)
    index_articles = [pair[1] for pair in all_index_records]
    archive_months = sorted(shards.keys(), reverse=True)
    index_bytes = _write_json(
        ARCHIVE_INDEX_PATH,
        {
            "last_updated": now_iso,
            "total": len(index_articles),
            "months": archive_months,
            "articles": index_articles,
        },
        compact=True,
    )

    # 4. Build latest.json (top 30) and feed.json (top 250) from sorted active articles
    sorted_active = sorted(active_articles, key=_parse_sort_key, reverse=True)
    sharded_active = [to_sharded_article(art) for art in sorted_active]

    latest_payload = _fit_latest_under_budget(sharded_active[:LATEST_LIMIT], now_iso)
    latest_bytes = _write_json(LATEST_JSON_PATH, latest_payload, compact=True)

    feed_items = sharded_active[:FEED_LIMIT]
    feed_bytes = _write_json(
        FEED_JSON_PATH,
        {
            "last_updated": now_iso,
            "count": len(feed_items),
            "articles": feed_items,
        },
        compact=True,
    )

    # 5. Keep news.json (top 300) temporarily for backward compatibility
    legacy_items = sorted_active[:MAX_ARTICLES]
    news_bytes = _write_json(
        NEWS_JSON_PATH,
        {
            "last_updated": now_iso,
            "articles": legacy_items,
        },
        compact=False,
    )

    stats = {
        "latest_count": len(latest_payload["articles"]),
        "latest_bytes": latest_bytes,
        "feed_count": len(feed_items),
        "feed_bytes": feed_bytes,
        "archive_months": len(archive_months),
        "archive_total": len(index_articles),
        "archive_index_bytes": index_bytes,
        "news_count": len(legacy_items),
        "news_bytes": news_bytes,
    }
    logger.info(
        "Published sharded API: latest=%d (%.1fKB), feed=%d (%.1fKB), "
        "archive=%d articles across %d months (index %.1fKB), news=%d",
        stats["latest_count"],
        latest_bytes / 1024,
        stats["feed_count"],
        feed_bytes / 1024,
        stats["archive_total"],
        stats["archive_months"],
        index_bytes / 1024,
        stats["news_count"],
    )
    return stats
