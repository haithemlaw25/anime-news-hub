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

try:
    from scraper.event_extractor import _prepare_article, classify_pair, extract_event
    from scraper.source_registry import PREFER_NATIVE_EN_COPY, source_meta
except ImportError:
    from event_extractor import _prepare_article, classify_pair, extract_event
    from source_registry import PREFER_NATIVE_EN_COPY, source_meta

logger = logging.getLogger("anime_news_fetcher")

_MONTH_PATTERN = re.compile(r"^\d{4}-\d{2}$")
_LATEST_MAX_BYTES = 90 * 1024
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
    if not url or not isinstance(url, str):
        return False
    from urllib.parse import urlparse
    value = url.strip()
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host == "news.google.com" or host.endswith(".news.google.com"):
        return False
    if any(domain.lower() in host for domain in GOOGLE_IMAGE_DOMAINS):
        return False
    if re.search(r"/(?:favicon|sprite|avatar|icon|logo|thumb|thumbnail)(?:[-_/.]|$)", parsed.path, re.I):
        return False
    if re.search(r"(?:width|height|[?&]w|[?&]h)=(?:[0-9]{1,2})(?:&|$)", value, re.I):
        return False
    return not value.lower().startswith("data:")


def normalize_title_for_dedup(title: str) -> str:
    """Normalize original-English title text while retaining season/part identity."""
    text = (title or "").strip().lower()
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    roman = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5",
             "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}
    text = re.sub(
        r"\b(season|part|cour|s)\s+(i{1,3}|iv|v?i{0,3}|ix|x|\d{1,2})\b",
        lambda m: f"{m.group(1)} {roman.get(m.group(2), m.group(2))}",
        text, flags=re.I,
    )
    text = re.sub(r"\b(1st|first|2nd|second|3rd|third|4th|fourth|5th|fifth)\s+(season|cour|part)\b",
                  lambda m: f"{m.group(2)} { {'1st':'1','first':'1','2nd':'2','second':'2','3rd':'3','third':'3','4th':'4','fourth':'4','5th':'5','fifth':'5'}[m.group(1)]}", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def extract_core_tokens(title: str) -> set[str]:
    norm = normalize_title_for_dedup(title)
    return {tok for tok in norm.split() if len(tok) >= 2 and tok not in _STOPWORDS}


def compute_title_similarity(title_a: str, title_b: str) -> float:
    norm_a, norm_b = normalize_title_for_dedup(title_a), normalize_title_for_dedup(title_b)
    if not norm_a or not norm_b:
        return 0.0
    seq_ratio = difflib.SequenceMatcher(None, norm_a, norm_b).ratio()
    tok_a, tok_b = extract_core_tokens(title_a), extract_core_tokens(title_b)
    union = tok_a | tok_b
    jaccard = len(tok_a & tok_b) / len(union) if union else 0.0
    return max(seq_ratio, jaccard)


_EVENT_PATTERNS = (
    ("teaser", re.compile(r"\bteasers?\b", re.I)),
    ("pv", re.compile(r"\bPV\b|promotional video", re.I)),
    ("main_trailer", re.compile(r"\b(?:main|official|full)?\s*trailers?\b", re.I)),
    ("op", re.compile(r"\b(?:opening|op)\s*(?:theme|song|sequence|video)?\b", re.I)),
    ("ed", re.compile(r"\b(?:ending|ed)\s*(?:theme|song|sequence|video)?\b", re.I)),
    ("release_date", re.compile(r"\b(?:release|premiere|air(?:ing)?|broadcast)\s+date\b|\bpremieres?\s+on\b", re.I)),
    ("adaptation", re.compile(r"\banime adaptation\b|\badapted into (?:a )?tv anime\b", re.I)),
    ("renewal", re.compile(r"\b(?:renewed|greenlit|new season confirmed|season \d+ (?:announced|confirmed))\b", re.I)),
    ("cast", re.compile(r"\b(?:cast|voice cast|voices?|joins? the cast)\b", re.I)),
    ("visual", re.compile(r"\b(?:key visual|new visual|character visual|poster revealed)\b", re.I)),
    ("movie", re.compile(r"\b(?:movie|film) announced\b", re.I)),
)
def _event_type(article: dict[str, Any]) -> str:
    text = " ".join(str(article.get(k) or "") for k in ("title_original", "title", "summary_original", "summary"))
    for event, pattern in _EVENT_PATTERNS:
        if pattern.search(text):
            return event
    return "unspecified"


def _work_ids(article: dict[str, Any]) -> set[str]:
    wi = article.get("work_info")
    if not isinstance(wi, dict):
        return set()
    ids = set()
    if wi.get("anilist_id"):
        ids.add("al:" + str(wi["anilist_id"]))
    if wi.get("mal_id"):
        ids.add("mal:" + str(wi["mal_id"]))
    return ids


def _work_id(article: dict[str, Any]) -> str:
    ids = _work_ids(article)
    return sorted(ids)[0] if ids else ""


def _multi_work(article: dict[str, Any]) -> bool:
    title = str(article.get("title_original") or article.get("title") or "")
    return bool(re.search(r"\s(?:\+|&|and|/|;|,|\|)\s*", title, re.I))


def _event_entities(article: dict[str, Any]) -> set[str]:
    text = " ".join(str(article.get(k) or "") for k in ("title_original", "title", "summary_original"))
    wi = article.get("work_info") if isinstance(article.get("work_info"), dict) else {}
    official_aliases = [
        wi.get("title_en"), wi.get("title_english"), wi.get("title_romaji"), wi.get("title_native"),
        *(wi.get("synonyms") or []),
    ]
    text += " " + " ".join(str(x) for x in official_aliases if x)
    entities: set[str] = set()
    if wi.get("studio_or_author"):
        entities.add("studio:" + normalize_title_for_dedup(str(wi["studio_or_author"])))
    for value in re.findall(r"\b(?:19|20)\d{2}\b", text):
        entities.add("year:" + value)
    for value in re.findall(
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
        r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}(?:,?\s+\d{4})?\b",
        text, re.I,
    ):
        entities.add("date:" + normalize_title_for_dedup(value))
    for value in re.findall(r"\b(?:season|cour|part)\s+\d{1,2}\b", text, re.I):
        entities.add("season:" + normalize_title_for_dedup(value))
    for value in re.findall(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\b", text):
        if value.lower() not in {"the studio", "new trailer", "key visual"}:
            entities.add("name:" + normalize_title_for_dedup(value))
    return entities


def _article_quality_score(article: dict[str, Any]) -> tuple[int, int, int, int, int, int]:
    img = article.get("image") or article.get("image_candidate") or ""
    has_img = 1 if _is_real_image(img) else 0
    wi = article.get("work_info") if isinstance(article.get("work_info"), dict) else {}
    has_work = 1 if _work_ids(article) else 0
    work_detail = sum(bool(wi.get(key)) for key in (
        "title_en", "title_romaji", "title_native", "synonyms", "format",
        "status", "genres", "studio_or_author", "description", "cover_image",
    ))
    summary = str(article.get("summary") or article.get("summary_original") or "")
    malformed = bool(re.search(r"<[^>]+>|&(?:nbsp|amp|lt|gt);|\ufffd", summary, re.I))
    summary_score = min(len(summary), 2000) - (250 if malformed else 0)
    direct = 0 if re.search(r"news\.google\.com|feedproxy|news\.yahoo\.com", str(article.get("url") or ""), re.I) else 1
    epoch, _ = _parse_sort_key(article)
    return has_img, has_work, work_detail, summary_score, direct, epoch


UNKNOWN_SOURCE_PRIORITY_CEILING = 50


def _source_priority(article: dict[str, Any], *, allow_unregistered_priority: bool = False) -> int:
    meta = source_meta(str(article.get("source") or ""), str(article.get("url") or ""))
    is_registered = meta.get("fetch_mode") != "legacy"
    default_priority = int(meta.get("priority", UNKNOWN_SOURCE_PRIORITY_CEILING))
    explicit = article.get("priority")
    override = allow_unregistered_priority or bool(article.get("_allow_unregistered_priority"))
    try:
        if explicit is not None:
            value = int(explicit)
            if is_registered or override:
                return value
            return min(value, default_priority, UNKNOWN_SOURCE_PRIORITY_CEILING)
    except (TypeError, ValueError, OverflowError):
        pass
    return default_priority


def _winner_key(article: dict[str, Any]) -> tuple[int, int, int, tuple[int, int, int, int, int, int]]:
    meta = source_meta(str(article.get("source") or ""), str(article.get("url") or ""))
    prefer_en = 1 if PREFER_NATIVE_EN_COPY and str(meta.get("lang") or "").lower() == "en" else 0
    epoch, _ = _parse_sort_key(article)
    return (_source_priority(article), prefer_en, -epoch, _article_quality_score(article))


def _covered_record(article: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": str(article.get("source") or ""),
        "url": canonicalize_url(article.get("url")),
        "priority": _source_priority(article),
    }


_SPECIALTY_CATEGORIES = frozenset({"manhwa", "donghua", "light_novel", "novel", "manga"})


def _union_categories(anchor: dict[str, Any], secondary: dict[str, Any]) -> list[str]:
    """Preserve specialty category/medium tags across dedup merges."""
    ordered: list[str] = []
    seen: set[str] = set()
    for art in (anchor, secondary):
        for raw in (art.get("category"), *(art.get("categories") if isinstance(art.get("categories"), list) else [])):
            val = str(raw or "").strip().lower()
            if val and val not in seen:
                seen.add(val)
                ordered.append(val)
    return ordered


def _merge_duplicate_anchor(anchor: dict[str, Any], secondary: dict[str, Any]) -> None:
    """Keep the ranked anchor fields while preserving useful secondary metadata."""
    merged_cats = _union_categories(anchor, secondary)
    if merged_cats:
        anchor["categories"] = merged_cats
        anchor_cat = str(anchor.get("category") or "").strip().lower()
        secondary_cat = str(secondary.get("category") or "").strip().lower()
        if (not anchor_cat or anchor_cat == "general") and secondary_cat in _SPECIALTY_CATEGORIES:
            anchor["category"] = secondary_cat
    covered = anchor.get("also_covered_by")
    covered_rows = list(covered) if isinstance(covered, list) else []
    for row in (secondary.get("also_covered_by") or []) if isinstance(secondary.get("also_covered_by"), list) else []:
        if isinstance(row, dict) and row not in covered_rows:
            covered_rows.append(row)
    row = _covered_record(secondary)
    if row.get("source") or row.get("url"):
        if row not in covered_rows:
            covered_rows.append(row)
    anchor["also_covered_by"] = covered_rows[-30:]
    anchor_source = str(anchor.get("source") or "").lower()
    secondary_source = str(secondary.get("source") or "").lower()
    # Preserve the official Arabic Crunchyroll copy for Arabic fields while
    # retaining the earlier primary record for English/source chronology.
    secondary_is_cr_ar = "crunchyroll" in secondary_source and (" ar" in secondary_source or secondary_source.endswith(" ar"))
    anchor_is_cr_ar = "crunchyroll" in anchor_source and (" ar" in anchor_source or anchor_source.endswith(" ar"))
    secondary_is_cr_en = "crunchyroll" in secondary_source and (" en" in secondary_source or secondary_source.endswith(" en"))
    if secondary_is_cr_ar and not anchor_is_cr_ar:
        for key in ("title_ar", "summary_ar"):
            if secondary.get(key):
                anchor[key] = secondary[key]
    if secondary_is_cr_en and anchor_is_cr_ar:
        for key in ("title", "summary"):
            if secondary.get(key):
                anchor[key] = secondary[key]
    first_seen = [str(x) for x in (anchor.get("first_seen_at"), secondary.get("first_seen_at"), anchor.get("published_at"), secondary.get("published_at")) if x]
    if first_seen:
        anchor["first_seen_at"] = min(first_seen)
    for key in ("image", "image_candidate", "summary_original", "summary", "title_ar", "summary_ar", "work_info"):
        if anchor.get(key) in (None, "", []) and secondary.get(key) not in (None, "", []):
            anchor[key] = secondary[key]
    if not anchor.get("priority"):
        anchor["priority"] = _source_priority(anchor)


def deduplicate_articles(
    articles: list[dict[str, Any]],
    threshold: float = TITLE_SIMILARITY_THRESHOLD,
    window_seconds: int = MAX_ARTICLE_AGE_SECONDS,
) -> tuple[list[dict[str, Any]], int]:
    """Three-zone, anchor-only deduplication. Uncertain matches remain separate cards."""
    ranked = [dict(article) for article in articles if isinstance(article, dict)]
    for article in ranked:
        article["priority"] = _source_priority(article)
        article.setdefault("content_kind", source_meta(str(article.get("source") or ""), str(article.get("url") or "")).get("content_kind", "news"))
    ranked.sort(key=_winner_key, reverse=True)

    anchors: list[dict[str, Any]] = []
    prepared_anchors: list[dict[str, Any]] = []
    anchor_indices_by_url: dict[str, list[int]] = {}
    anchor_indices_by_work: dict[str, list[int]] = {}
    removed = 0
    for candidate in ranked:
        pc = _prepare_article(candidate)
        cand_url = pc["canonical_url"]
        cand_source = str(candidate.get("source") or "").lower()
        cand_is_anilist = cand_source.startswith("anilist")
        cand_multi = _multi_work(candidate)
        cand_ep = pc["epoch"]
        cand_work_ids = pc["work_ids"]

        # Candidate filtering preserves exact semantics while avoiding O(N^2) regex work on large shards.
        if not cand_is_anilist and not cand_multi:
            check_indices = range(len(anchors))
        else:
            check_indices = anchor_indices_by_url.get(cand_url, [])

        best_anchor: dict[str, Any] | None = None
        best_result: dict[str, Any] | None = None
        best_rank: tuple[int, float] | None = None
        for idx in check_indices:
            anchor = anchors[idx]
            pa = prepared_anchors[idx]
            same_url = bool(cand_url and cand_url == pa["canonical_url"])
            if not same_url:
                if cand_is_anilist or str(anchor.get("source") or "").lower().startswith("anilist"):
                    continue
                if cand_multi or _multi_work(anchor):
                    continue
                a_ep = pa["epoch"]
                delta = abs(cand_ep - a_ep) if cand_ep and a_ep else 0
                if delta > 7 * 86400:
                    continue
                if delta > 72 * 3600 and not (cand_work_ids and cand_work_ids.intersection(pa["work_ids"])):
                    continue
            result = classify_pair(candidate, anchor, prepared_candidate=pc, prepared_anchor=pa)
            decision = result.get("decision")
            if decision not in ("MERGE", "LINK_RELATED"):
                continue
            rank = (2 if decision == "MERGE" else 1, float(result.get("score") or 0.0))
            if best_rank is None or rank > best_rank:
                best_rank, best_anchor, best_result = rank, anchor, result

        if best_anchor is None or best_result is None:
            new_idx = len(anchors)
            anchors.append(candidate)
            prepared_anchors.append(pc)
            if cand_url:
                anchor_indices_by_url.setdefault(cand_url, []).append(new_idx)
            for wid in cand_work_ids:
                anchor_indices_by_work.setdefault(wid, []).append(new_idx)
            continue

        if best_result["decision"] == "MERGE":
            _merge_duplicate_anchor(best_anchor, candidate)
            removed += 1
            continue

        anchor_id = str(best_anchor.get("id") or compute_article_id(str(best_anchor.get("url") or "")))
        candidate["related_story_id"] = anchor_id
        candidate["dedup_relation"] = "LINK_RELATED"
        new_idx = len(anchors)
        anchors.append(candidate)
        prepared_anchors.append(pc)
        if cand_url:
            anchor_indices_by_url.setdefault(cand_url, []).append(new_idx)
        for wid in cand_work_ids:
            anchor_indices_by_work.setdefault(wid, []).append(new_idx)

    logger.info(
        "Conservative dedup decisions: anchors=%d merged=%d related=%d",
        len(anchors), removed,
        sum(1 for article in anchors if article.get("dedup_relation") == "LINK_RELATED"),
    )
    return anchors, removed

def canonicalize_url(url: str | None) -> str:
    """Canonicalize HTTP(S) URL and remove common tracking parameters."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    value = (url or "").strip()
    if not value:
        return ""
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            return value.rstrip("/")
        host = parts.hostname.lower()
        if host.startswith("www."):
            host = host[4:]
        if parts.port and parts.port not in (80, 443):
            host = f"{host}:{parts.port}"
        path = re.sub(r"/{2,}", "/", parts.path or "/")
        if path != "/":
            path = path.rstrip("/")
        tracking = {"fbclid", "gclid", "gclsrc", "dclid", "mc_cid", "mc_eid", "ref", "ref_src", "source", "campaign", "igshid", "srsltid", "yclid", "msclkid", "vero_id", "mkt_tok"}
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                 if not (k.lower().startswith("utm_") or k.lower() in tracking)]
        query.sort()
        return urlunsplit(("https", host, path, urlencode(query, doseq=True), ""))
    except Exception:
        return value.rstrip("/")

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
    raw_demographics = article.get("demographics")
    if not isinstance(raw_demographics, list):
        raw_demographics = []
    wi_demographics = work_info.get("demographics") if isinstance(work_info, dict) else None
    if isinstance(wi_demographics, list):
        raw_demographics = [*raw_demographics, *wi_demographics]
    demographics: list[str] = []
    seen_demo: set[str] = set()
    for d in raw_demographics:
        val = str(d or "").strip()
        key = val.lower()
        if val and key not in seen_demo:
            seen_demo.add(key)
            demographics.append(val)
    primary_category = str(article.get("category") or "general").strip().lower() or "general"
    raw_cats = article.get("categories") if isinstance(article.get("categories"), list) else []
    merged_cats: list[str] = []
    for raw_cat in (primary_category, *raw_cats):
        cat_val = str(raw_cat or "").strip().lower()
        if cat_val and cat_val not in merged_cats:
            merged_cats.append(cat_val)

    record = {
        "id": article_id,
        "title": title,
        "title_ar": title_ar,
        "summary": summary,
        "summary_ar": summary_ar,
        "url": url,
        "image": article.get("image") or "",
        "source": str(article.get("source") or "").strip(),
        "category": primary_category,
        "categories": merged_cats,
        "genres": genres,
        "published_at": str(article.get("published_at") or "").strip(),
        "is_adult": is_adult,
        "work_info": work_info,
        "priority": int(article.get("priority") or _source_priority(article)),
        "content_kind": str(article.get("content_kind") or "news"),
        "related_story_id": article.get("related_story_id"),
        "also_covered_by": article.get("also_covered_by") if isinstance(article.get("also_covered_by"), list) else [],
        "first_seen_at": article.get("first_seen_at") or article.get("published_at"),
    }
    if demographics:
        record["demographics"] = demographics
    return record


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
        "content_kind": sharded["content_kind"],
        "related_story_id": sharded["related_story_id"],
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
            if incoming_img and _is_real_image(incoming_img) and not _is_real_image(existing_img):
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
        elif key == "categories":
            if isinstance(val, list):
                combined_cats: list[str] = []
                for raw_cat in (
                    merged.get("category"),
                    *(merged.get("categories") if isinstance(merged.get("categories"), list) else []),
                    *val,
                ):
                    cat_val = str(raw_cat or "").strip().lower()
                    if cat_val and cat_val not in combined_cats:
                        combined_cats.append(cat_val)
                merged["categories"] = combined_cats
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
        import time as _time
        t_month = _time.monotonic()
        month_articles = sorted(
            shards[month].values(),
            key=_parse_sort_key,
            reverse=True,
        )
        deduped_month, removed_in_month = deduplicate_articles(month_articles)
        logger.info(
            "Archive shard %s: %d -> %d articles (removed=%d) in %.2fs",
            month, len(month_articles), len(deduped_month), removed_in_month, _time.monotonic() - t_month,
        )
        if removed_in_month:
            total_shard_dedup += removed_in_month
            month_articles = sorted(deduped_month, key=_parse_sort_key, reverse=True)
            shards[month] = {art["id"]: art for art in month_articles if art.get("id")}
            touched_months.add(month)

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
