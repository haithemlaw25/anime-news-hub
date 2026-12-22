"""Sharded static API & infinite monthly archive publisher for anime-news-hub."""

import difflib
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
        GOOGLE_IMAGE_DOMAINS,
        LATEST_JSON_PATH,
        LATEST_LIMIT,
        MAX_ARTICLE_AGE_SECONDS,
        MAX_ARTICLES,
        NEWS_JSON_PATH,
        TITLE_SIMILARITY_THRESHOLD,
    )
except ImportError:
    from config import (
        ARCHIVE_DIR,
        ARCHIVE_INDEX_PATH,
        FEED_JSON_PATH,
        FEED_LIMIT,
        GOOGLE_IMAGE_DOMAINS,
        LATEST_JSON_PATH,
        LATEST_LIMIT,
        MAX_ARTICLE_AGE_SECONDS,
        MAX_ARTICLES,
        NEWS_JSON_PATH,
        TITLE_SIMILARITY_THRESHOLD,
    )

logger = logging.getLogger("anime_news_fetcher")

_MONTH_PATTERN = re.compile(r"^\d{4}-\d{2}$")
_LATEST_MAX_BYTES = 30 * 1024
_SUMMARY_MAX_LEN = 800
_SOURCE_SUFFIX_RE = re.compile(r"\s+[-|–—]\s+[^-|–—]{2,45}$")
_BOILERPLATE_RE = re.compile(
    r"\b(?:announces?|announced|reveals?|revealed|gets?|getting|anime|manga|manhwa|donghua|"
    r"light\s+novel|web\s+novel|adaptation|adapted|new|trailer|teaser|pv|cm|key\s+visual|"
    r"visual|release\s+date|premieres?|premiering|confirmed|official|season|cour|episode|"
    r"chapter|volume|vol|news|update|video|stream|streams|streaming|announcement)\b",
    re.IGNORECASE,
)
_STOPWORDS = frozenset({
    "the", "a", "an", "of", "in", "on", "to", "for", "and", "or", "with",
    "is", "are", "was", "were", "by", "from", "at", "as", "its", "s", "it",
})


def _is_real_image(url: str | None) -> bool:
    if not url:
        return False
    lower = url.strip().lower()
    if not lower or lower.startswith("data:image"):
        return False
    return not any(domain in lower for domain in GOOGLE_IMAGE_DOMAINS)


def normalize_title_for_dedup(title: str) -> str:
    """Normalize a headline by stripping source suffixes, quotes, punctuation, and news boilerplate."""
    text = (title or "").strip()
    text = _SOURCE_SUFFIX_RE.sub("", text)
    text = re.sub(r"^(?:new\s+(?:anime|manga|manhwa|donghua|novel)\s+announcement)\s*:\s*", "", text, flags=re.IGNORECASE)
    text = _BOILERPLATE_RE.sub(" ", text)
    text = re.sub(r"[^a-z0-9\u0600-\u06ff]+", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def extract_core_tokens(title: str) -> set[str]:
    """Extract meaningful series tokens from a normalized title."""
    norm = normalize_title_for_dedup(title)
    return {tok for tok in norm.split() if len(tok) >= 2 and tok not in _STOPWORDS}


def compute_title_similarity(title_a: str, title_b: str) -> float:
    """Return semantic similarity [0.0, 1.0] combining normalized SequenceMatcher and token Jaccard."""
    norm_a = normalize_title_for_dedup(title_a)
    norm_b = normalize_title_for_dedup(title_b)
    if not norm_a or not norm_b or len(norm_a) < 6 or len(norm_b) < 6:
        return 0.0
    seq_ratio = difflib.SequenceMatcher(None, norm_a, norm_b).ratio()
    tok_a = extract_core_tokens(title_a)
    tok_b = extract_core_tokens(title_b)
    if tok_a and tok_b:
        union = tok_a | tok_b
        jaccard = len(tok_a & tok_b) / len(union) if union else 0.0
        return max(seq_ratio, jaccard)
    return seq_ratio


def _article_quality_score(article: dict[str, Any]) -> tuple[int, int, int, int]:
    """Score an article so deduplication keeps the item with a valid image and longer summary."""
    img = article.get("image") or article.get("image_candidate") or ""
    has_img = 1 if _is_real_image(img) else 0
    summary = str(article.get("summary") or article.get("summary_original") or "")
    has_ar = 1 if re.search(r"[\u0600-\u06ff]", str(article.get("title_ar") or "")) else 0
    epoch, _ = _parse_sort_key(article)
    return (has_img, len(summary), has_ar, epoch)


def deduplicate_articles(
    articles: list[dict[str, Any]],
    threshold: float = TITLE_SIMILARITY_THRESHOLD,
    window_seconds: int = MAX_ARTICLE_AGE_SECONDS,
) -> tuple[list[dict[str, Any]], int]:
    """Remove cross-source semantic duplicates within a 72-hour window, keeping highest quality."""
    kept: list[dict[str, Any]] = []
    kept_epochs: list[int] = []
    kept_titles: list[str] = []
    removed = 0

    for art in articles:
        title = str(art.get("title") or art.get("title_original") or "").strip()
        epoch, _ = _parse_sort_key(art)
        if not title:
            kept.append(art)
            kept_epochs.append(epoch)
            kept_titles.append("")
            continue

        dup_idx: int | None = None
        for idx, existing_title in enumerate(kept_titles):
            if not existing_title:
                continue
            existing_epoch = kept_epochs[idx]
            if epoch > 0 and existing_epoch > 0 and abs(epoch - existing_epoch) > window_seconds:
                continue
            if compute_title_similarity(title, existing_title) >= threshold:
                dup_idx = idx
                break

        if dup_idx is None:
            kept.append(art)
            kept_epochs.append(epoch)
            kept_titles.append(title)
        else:
            removed += 1
            if _article_quality_score(art) > _article_quality_score(kept[dup_idx]):
                kept[dup_idx] = art
                kept_epochs[dup_idx] = epoch
                kept_titles[dup_idx] = title

    return kept, removed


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
        if _MONTH_PATTERN.match(candidate) and candidate >= "2000-01":
            return candidate

    epoch = article.get("published_epoch")
    if isinstance(epoch, (int, float)) and epoch >= 946684800:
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


def _trim_summary(text: str, max_len: int = _SUMMARY_MAX_LEN) -> str:
    """Retain up to max_len characters without premature truncation."""
    cleaned = str(text or "").strip()
    if len(cleaned) <= max_len:
        return cleaned
    truncated = cleaned[: max_len - 3].rstrip()
    if " " in truncated and len(truncated) > 40:
        truncated = truncated.rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{truncated}..."


def to_sharded_article(article: dict[str, Any]) -> dict[str, Any]:
    """Normalize an article into the sharded static API full-field schema."""
    url = canonicalize_url(article.get("url"))
    article_id = article.get("id") or (compute_article_id(url) if url else "")
    title = str(article.get("title") or article.get("title_original") or "").strip()
    summary = _trim_summary(article.get("summary") or article.get("summary_original") or "")
    title_ar = str(article.get("title_ar") or title).strip()
    summary_ar = _trim_summary(article.get("summary_ar") or summary)
    is_adult = bool(
        article.get("is_adult")
        if "is_adult" in article
        else article.get("isNSFW", False)
    )
    genres = article.get("genres")
    if not isinstance(genres, list):
        genres = []
    work_info = article.get("work_info")
    if not isinstance(work_info, dict):
        work_info = None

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
        "work_info": work_info,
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
        elif key == "work_info":
            if isinstance(val, dict):
                existing_wi = merged.get("work_info")
                if isinstance(existing_wi, dict):
                    combined_wi = dict(existing_wi)
                    protected = {"mal_score", "anilist_score", "imdb_score", "score", "description", "description_ar", "imdb_url"}
                    score_fields = {"mal_score", "anilist_score", "imdb_score", "score"}
                    for wi_k, wi_v in val.items():
                        if wi_v in (None, "", []):
                            continue
                        if wi_k in score_fields and (not isinstance(wi_v, (int, float)) or wi_v <= 0):
                            continue
                        if wi_k in protected and combined_wi.get(wi_k) not in (None, "", [], 0, 0.0):
                            continue
                        combined_wi[wi_k] = wi_v
                    merged["work_info"] = combined_wi
                else:
                    merged["work_info"] = val
            elif "work_info" not in merged:
                merged["work_info"] = None
        elif val not in (None, "", []):
            merged[key] = val
    return merged


def _write_json(path: Path, payload: dict[str, Any], compact: bool = True) -> int:
    """Write JSON atomically via temp file + os.replace() and return byte size."""
    import os
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    else:
        raw = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    encoded = raw.encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as tmp_fh:
            tmp_fh.write(encoded)
            tmp_fh.flush()
            os.fsync(tmp_fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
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

    # First pass: drop inline base64 SVG placeholders from latest.json before touching summaries
    for item in items:
        img = item.get("image") or ""
        if img.startswith("data:image"):
            item["image"] = ""
    payload = {"last_updated": last_updated, "count": len(items), "articles": items}
    encoded_len = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    # Second pass: trim summaries to 140 chars only if still over budget
    if encoded_len > max_bytes:
        for item in items:
            for field in ("summary", "summary_ar"):
                val = item.get(field) or ""
                if len(val) > 140:
                    item[field] = val[:137].rstrip() + "..."
        payload = {"last_updated": last_updated, "count": len(items), "articles": items}
        encoded_len = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    # Third pass: trim summaries further to 90 chars if still over budget
    if encoded_len > max_bytes:
        for item in items:
            for field in ("summary", "summary_ar"):
                val = item.get(field) or ""
                if len(val) > 90:
                    item[field] = val[:87].rstrip() + "..."
        payload = {"last_updated": last_updated, "count": len(items), "articles": items}
        encoded_len = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    # Final pass: drop oldest trailing items from latest.json until under max_bytes (feed.json keeps all)
    while encoded_len > max_bytes and len(items) > 1:
        items.pop()
        payload = {"last_updated": last_updated, "count": len(items), "articles": items}
        encoded_len = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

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

    # 2. Deduplicate and write monthly archive shards (retain all older months indefinitely)
    all_index_records: list[tuple[tuple[int, str], dict[str, Any]]] = []
    total_shard_dedup = 0
    for month in sorted(shards.keys(), reverse=True):
        month_articles = sorted(
            shards[month].values(),
            key=_parse_sort_key,
            reverse=True,
        )
        deduped_month, removed_in_month = deduplicate_articles(month_articles)
        if removed_in_month:
            total_shard_dedup += removed_in_month
            shards[month] = {art["id"]: art for art in deduped_month if art.get("id")}
            touched_months.add(month)
            month_articles = deduped_month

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

    if total_shard_dedup:
        logger.info("Deduplicated %d cross-source duplicates across archive shards", total_shard_dedup)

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
