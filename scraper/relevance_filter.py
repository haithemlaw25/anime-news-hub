"""Low-false-negative relevance gate and bounded dropped-item audit log."""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    from scraper.event_extractor import extract_event
except ImportError:
    from event_extractor import extract_event

DEFAULT_DROPPED_LOG = Path(__file__).resolve().parent.parent / "data" / "debug" / "dropped_log.json"
POSITIVE_TERMS = (
    "anime", "manga", "manhwa", "webtoon", "donghua", "light novel", "web novel",
    "anime adaptation", "key visual", "licensed", "アニメ", "漫画", "マンガ", "コミック",
    "ラノベ", "ライトノベル", "劇場版", "連載", "単行本", "声優", "pv",
    "أنمي", "انمي", "مانغا", "مانجا", "مانهوا", "رواية خفيفة", "رواية ويب",
    "اقتباس", "تحويل لأنمي", "ترخيص", "فصل", "مجلد", "حلقة",
)
MERCH_TERMS = (
    "figure", "nendoroid", "perfume", "cafe", "pop-up", "popup", "lottery",
    "一番くじ", "香水", "グッズ", "コラボカフェ", "مجسم", "عطر", "مقهى", "منتجات",
)
ALLOWED_FLAIRS = {"news", "official", "license", "announcement", "pv", "trailer", "release"}
DENIED_FLAIRS = {"question", "recommendation", "discussion", "help", "meme", "fanart", "cosplay"}
TIER12_DOMAINS = {
    "natalie.mu", "ln-news.com", "animenewsnetwork.com", "animeanime.jp", "prtimes.jp",
    "crunchyroll.com", "oricon.co.jp", "mantan-web.jp", "animecorner.me", "myanimelist.net",
    "sevenseasentertainment.com", "j-novel.club", "viz.com", "kodansha.us", "yenpress.com",
}

def _text(article: dict[str, Any]) -> str:
    return " ".join(str(article.get(k) or "") for k in (
        "title_original", "title", "title_ar", "summary_original", "summary", "summary_ar"
    )).lower()

def _known_work(article: dict[str, Any], explicit: bool | None = None) -> bool:
    if explicit is not None:
        return bool(explicit)
    info = article.get("work_info")
    if article.get("work_id") or (isinstance(info, dict) and (info.get("anilist_id") or info.get("mal_id"))):
        return True
    title = str(article.get("title_original") or article.get("title") or "")
    if len(title.strip()) < 4:
        return False
    try:
        try:
            from scraper.works_db import match_title_in_text
        except ImportError:
            from works_db import match_title_in_text
        for endpoint in ("anime", "manga", "novel"):
            if match_title_in_text(endpoint, title):
                return True
    except Exception:
        return False
    return False

def _flair(article: dict[str, Any]) -> str:
    values = []
    for item in article.get("tags") or []:
        if isinstance(item, dict):
            values.extend([item.get("term"), item.get("label")])
        else:
            values.append(item)
    title = str(article.get("title_original") or article.get("title") or "")
    bracket = re.match(r"^\s*\[([^\]]{2,30})\]", title)
    if bracket:
        values.append(bracket.group(1))
    return " ".join(str(x or "") for x in values).strip().lower()

def _tier12_external_link(article: dict[str, Any]) -> bool:
    values = [str(article.get("external_url") or ""), str(article.get("summary_original") or "")]
    values.extend(str(x) for x in (article.get("links") or []) if x)
    for value in values:
        for domain in TIER12_DOMAINS:
            if re.search(r"(?:https?://)?(?:www\.)?" + re.escape(domain) + r"(?:/|\b)", value, re.I):
                return True
    return False

def _append_drop(article: dict[str, Any], reason: str, path: Path | None = None) -> None:
    target = path or DEFAULT_DROPPED_LOG
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=7)
    rows: list[dict[str, Any]] = []
    try:
        loaded = json.loads(target.read_text(encoding="utf-8")) if target.exists() else []
        if isinstance(loaded, list):
            rows = [x for x in loaded if isinstance(x, dict)]
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError):
        rows = []
    kept = []
    for row in rows:
        try:
            stamp = datetime.fromisoformat(str(row.get("timestamp") or "").replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if stamp >= cutoff:
                kept.append(row)
        except (TypeError, ValueError):
            continue
    kept.append({
        "timestamp": now.isoformat().replace("+00:00", "Z"),
        "source": str(article.get("source") or ""),
        "title": str(article.get("title_original") or article.get("title") or "")[:300],
        "url": str(article.get("url") or "")[:1000],
        "reject_reason": reason[:160],
    })
    kept = kept[-500:]
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(kept, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def evaluate_relevance(
    article: dict[str, Any],
    *,
    source_meta: dict[str, Any] | None = None,
    known_work: bool | None = None,
    dropped_log_path: Path | None = None,
) -> tuple[bool, str, str]:
    """Return (allowed, content_kind, reason); rejected items are retained in audit log."""
    meta = source_meta or {}
    text = _text(article)
    event = extract_event(article)
    events = set(event["event_types"])
    content_kind = str(meta.get("content_kind") or article.get("content_kind") or "news").lower()
    if content_kind not in {"news", "review", "schedule", "tracker", "discussion", "merch", "ranking"}:
        content_kind = "news"
    if "review" in events:
        content_kind = "review"
    elif "ranking" in events:
        content_kind = "ranking"
    elif content_kind == "news" and "merch" in events:
        content_kind = "merch"

    has_merch = any(term in text for term in MERCH_TERMS)
    has_primary_event = bool(events & {"adaptation", "new_season", "release_date", "delay", "ending", "trailer", "license", "chapter_vol"})
    # Pure retail promotions are quarantined from the breaking-news feed and audited.
    if has_merch and not has_primary_event and (meta.get("relevance_gate") or meta.get("reddit")):
        reason = "pure_merch_promo_without_primary_event"
        _append_drop(article, reason, dropped_log_path)
        return False, "merch", reason

    if meta.get("reddit") or "reddit" in str(article.get("source") or "").lower():
        flair = _flair(article)
        tokens = {x.strip(" []#") for x in re.split(r"[\s,;/|]+", flair) if x.strip(" []#")}
        allowed = any(x in ALLOWED_FLAIRS for x in tokens)
        denied = any(x in DENIED_FLAIRS for x in tokens)
        if denied and not _tier12_external_link(article):
            reason = "reddit_denied_flair_without_tier12_link"
            _append_drop(article, reason, dropped_log_path)
            return False, content_kind, reason
        if not allowed and not _tier12_external_link(article):
            reason = "reddit_missing_approved_flair"
            _append_drop(article, reason, dropped_log_path)
            return False, content_kind, reason

    if content_kind in {"review", "schedule", "tracker", "ranking"}:
        return True, content_kind, "isolated_content_kind"
    if content_kind == "merch" and not (meta.get("relevance_gate") or meta.get("reddit")):
        return True, "merch", "isolated_merch_content"
    try:
        priority = int(meta.get("priority", 0))
    except (TypeError, ValueError):
        priority = 0
    if priority >= 80 and not (meta.get("relevance_gate") or meta.get("reddit")):
        return True, content_kind, "trusted_editorial_source"

    if _known_work(article, known_work):
        return True, "news" if has_primary_event else content_kind, "known_work_allowlist"

    if any(term in text for term in POSITIVE_TERMS):
        return True, "news" if has_primary_event else content_kind, "multilingual_keyword_allowlist"

    if has_primary_event:
        return True, "news", "structured_event_allowlist"

    reason = "no_known_work_or_positive_otaku_keyword"
    _append_drop(article, reason, dropped_log_path)
    return False, content_kind, reason
