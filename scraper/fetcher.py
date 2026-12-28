"""Main news fetcher pipeline for anime-news-hub (otakunews.pages.dev)."""

import difflib
import hashlib
import json
import logging
import os
import re
import sys
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning
from dateutil import parser as date_parser
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

try:
    from scraper.classifier import (
        classify_article,
        detect_nsfw,
        extract_demographics,
        extract_genres,
        is_otaku_relevant,
    )
    from scraper.config import (
        CATEGORY_PLACEHOLDERS,
        DONGHUA_KEYWORDS,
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
        _merge_duplicate_anchor,
        _source_priority,
        canonicalize_url,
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
        extract_demographics,
        extract_genres,
        is_otaku_relevant,
    )
    from config import (
        CATEGORY_PLACEHOLDERS,
        DONGHUA_KEYWORDS,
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
        _merge_duplicate_anchor,
        _source_priority,
        canonicalize_url,
        compute_article_id,
        deduplicate_articles,
        load_legacy_news_articles,
        normalize_title_for_dedup,
        publish_outputs,
    )
    from translator import translate_articles, translate_work_descriptions

# Ignore BeautifulSoup warning about markup
try:
    from scraper.source_registry import (
        SOURCE_REGISTRY,
        canonical_source_name,
        enabled_discovery_sources,
        enabled_verified_sources,
        source_meta,
    )
    from scraper.relevance_filter import evaluate_relevance
except ImportError:
    from source_registry import (
        SOURCE_REGISTRY,
        canonical_source_name,
        enabled_discovery_sources,
        enabled_verified_sources,
        source_meta,
    )
    from relevance_filter import evaluate_relevance

warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("anime_news_fetcher")
_SOURCE_HEALTH: dict[str, dict[str, Any]] = {}
_SOURCE_HEALTH_LOCK = threading.Lock()


def _record_source_health(
    source_name: str,
    status: str,
    item_count: int = 0,
    detail: str | None = None,
    latency_ms: int | None = None,
) -> None:
    """Record source rank, latency, content type and per-run reliability outcome."""
    meta = source_meta(source_name)
    record = {
        "status": status,
        "items": max(0, int(item_count)),
        "priority": int(meta.get("priority", 50)),
        "lang": str(meta.get("lang") or "en"),
        "content_kind": str(meta.get("content_kind") or "news"),
        "latency_ms": max(0, int(latency_ms)) if latency_ms is not None else None,
        "detail": str(detail or "")[:240],
    }
    with _SOURCE_HEALTH_LOCK:
        _SOURCE_HEALTH[source_name] = record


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


def _build_session(max_retries: int = 1, backoff_factor: float = 0.25) -> requests.Session:
    """Create a requests Session with bounded retries so dead hosts cannot stall CI."""
    session = requests.Session()
    session.headers.update(HEADERS)
    retry = Retry(
        total=max(0, int(max_retries)),
        connect=max(0, int(max_retries)),
        read=max(0, int(max_retries)),
        backoff_factor=max(0.0, float(backoff_factor)),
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


def is_duplicate_story(candidate_title: str, existing_norm_titles: set[str] | list[str]) -> bool:
    """Fast pre-API pass: exact original-English fingerprint only; semantic matching is post-enrichment."""
    norm = normalize_title_for_dedup(candidate_title)
    return bool(norm and len(norm) >= 8 and norm in existing_norm_titles)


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
                dt = now
                epoch = now_epoch
            return epoch, dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except (ValueError, TypeError, OverflowError):
            pass

    if parsed_struct:
        try:
            dt = datetime(*parsed_struct[:6], tzinfo=timezone.utc)
            epoch = int(dt.timestamp())
            if epoch > five_min_future:
                dt = now
                epoch = now_epoch
            return epoch, dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        except (TypeError, ValueError):
            pass

    return 0, ""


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
    try:
        parsed = urlparse(lowered)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        if parsed.hostname.lower() == "news.google.com" or parsed.hostname.lower().endswith(".news.google.com"):
            return False
        if re.search(r"/(?:favicon|sprite|avatar|icon|logo|thumb|thumbnail)(?:[-_/.]|$)", parsed.path, re.I):
            return False
        from urllib.parse import parse_qsl
        dims = dict(parse_qsl(parsed.query))
        for key in ("width", "w", "height", "h"):
            match = re.search(r"\d+", str(dims.get(key) or ""))
            if match and int(match.group()) < 120:
                return False
    except (ValueError, TypeError, AttributeError):
        return False
    return True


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


_BLOCKED_OG_HOSTS: set[str] = set()
_BLOCKED_OG_LOCK = threading.Lock()
_GENERIC_SUMMARY_RE = re.compile(
    r"(?:^(?:read\s+more|view\s+the\s+full\s+article|continue\s+reading)\b|"
    r"\bNew\s+.{1,40}\s+(?:release|announcement)\s+on\s+AniList\b|"
    r"إصدار\s+جديد(?:\s+س[ُ]?\s*جل)?\s+على\s+AniList)",
    re.IGNORECASE,
)


def _is_generic_or_missing_summary(summary: str | None, title: str = "") -> bool:
    cleaned = str(summary or "").strip()
    if not cleaned or len(cleaned) < 45:
        return True
    if _GENERIC_SUMMARY_RE.search(cleaned):
        return True
    t_clean = str(title or "").strip().lower()
    if t_clean and (cleaned.lower() == t_clean or cleaned.lower() in t_clean):
        return True
    return False


MAX_HTTP_REDIRECTS = 5
MAX_RSS_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_OG_RESPONSE_BYTES = 64 * 1024
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


def _is_global_ip(value: str) -> bool:
    """Return True only for globally routable IPv4/IPv6 addresses."""
    import ipaddress

    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    # Treat IPv4-mapped IPv6 exactly like the embedded IPv4 address.
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return bool(address.is_global)


def _is_public_http_url(url: str) -> bool:
    """Validate HTTP(S) URL, permitted port, and every resolved DNS address."""
    import ipaddress
    import socket
    from urllib.parse import urlsplit

    try:
        parsed = urlsplit(str(url))
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https") or not parsed.hostname:
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        hostname = parsed.hostname.strip().lower().rstrip(".")
        if not hostname or "%" in hostname:
            return False
        port = parsed.port or (443 if scheme == "https" else 80)
        if port not in (80, 443):
            return False
    except (TypeError, ValueError):
        return False

    blocked_exact = {"localhost", "ip6-localhost", "ip6-loopback"}
    blocked_suffixes = (".localhost", ".local", ".internal", ".home.arpa")
    if hostname in blocked_exact or hostname.endswith(blocked_suffixes):
        return False

    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        return _is_global_ip(str(literal))

    # Fail closed if DNS fails, returns no records, or ANY answer is non-public.
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (OSError, socket.gaierror, UnicodeError, ValueError):
        return False
    if not infos:
        return False

    seen = set()
    for info in infos:
        try:
            sockaddr = info[4]
            if not sockaddr or not _is_global_ip(sockaddr[0]):
                return False
            address = ipaddress.ip_address(sockaddr[0])
            if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
                address = address.ipv4_mapped
            seen.add(str(address))
        except (IndexError, TypeError, ValueError):
            return False
    return bool(seen)


def _request_with_safe_redirects(
    session: requests.Session,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int | float | tuple[float, float] = REQUEST_TIMEOUT,
    max_redirects: int = MAX_HTTP_REDIRECTS,
    deadline: float | None = None,
) -> tuple[requests.Response | None, str]:
    """GET a public HTTP(S) URL, validating every hop and closing redirect responses."""
    current_url = url
    redirects = 0
    while True:
        if not _is_public_http_url(current_url):
            return None, current_url
        req_timeout = timeout
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0.1:
                raise requests.Timeout(f"Per-source deadline exceeded for {current_url}")
            if isinstance(timeout, tuple) and len(timeout) == 2:
                req_timeout = (min(float(timeout[0]), remaining), min(float(timeout[1]), remaining))
            else:
                tval = float(timeout)
                req_timeout = (min(tval, remaining), min(tval, remaining))
        response = None
        try:
            response = session.get(
                current_url,
                headers=headers,
                timeout=req_timeout,
                stream=True,
                allow_redirects=False,
            )
            if response.status_code not in _REDIRECT_STATUSES:
                return response, current_url
            location = (response.headers.get("Location") or "").strip()
            if not location or redirects >= max_redirects:
                return None, current_url
            next_url = urljoin(current_url, location)
        except requests.RequestException:
            if response is not None:
                response.close()
            raise
        except Exception:
            if response is not None:
                response.close()
            raise
        finally:
            # Redirect responses are never handed to the caller.
            if response is not None and response.status_code in _REDIRECT_STATUSES:
                response.close()
        current_url = next_url
        redirects += 1


HTML_HEAD_DISCOVERY_MAX_BYTES = 256 * 1024
FEED_RECENCY_WINDOW_SECONDS = 30 * 86400
SLOW_CADENCE_RECENCY_SECONDS = 45 * 86400


def _read_html_head(response: requests.Response, max_bytes: int = HTML_HEAD_DISCOVERY_MAX_BYTES) -> bytes:
    """Stream HTML bytes and stop as soon as </head> is seen or max_bytes is reached."""
    if not hasattr(response, "iter_content"):
        return _read_limited_response(response, max_bytes)
    chunks: list[bytes] = []
    total = 0
    tail = b""
    for chunk in response.iter_content(chunk_size=16 * 1024):
        if not chunk:
            continue
        remaining = max_bytes - total
        if remaining <= 0:
            break
        piece = chunk[:remaining]
        chunks.append(piece)
        total += len(piece)
        window = (tail + piece).lower()
        end_idx = window.find(b"</head>")
        if end_idx != -1:
            break
        tail = window[-16:]
    return b"".join(chunks)


def _candidate_feed_urls(final_url: str, href: str) -> list[str]:
    """Resolve an alternate feed href, plus a locale-prefixed fallback when omitted (e.g. IGN /ar/)."""
    raw_href = str(href or "").strip()
    if not raw_href:
        return []
    candidates: list[str] = []
    primary = urljoin(final_url, raw_href)
    if _is_safe_http_url(primary):
        candidates.append(primary)
    if raw_href.startswith("/") and not raw_href.startswith("//"):
        parsed_page = urlparse(final_url)
        segments = [seg for seg in (parsed_page.path or "").split("/") if seg]
        if segments and re.fullmatch(r"[a-z]{2}(?:-[a-z]{2})?", segments[0], re.I):
            locale = segments[0]
            if not raw_href.lower().startswith(f"/{locale.lower()}/"):
                localized = f"{parsed_page.scheme}://{parsed_page.netloc}/{locale}{raw_href}"
                if _is_safe_http_url(localized) and localized not in candidates:
                    candidates.append(localized)
    return candidates


def filter_and_bound_feed_articles(
    articles: list[dict[str, Any]],
    *,
    max_age_seconds: int = FEED_RECENCY_WINDOW_SECONDS,
    now_epoch: int | None = None,
) -> list[dict[str, Any]]:
    """Sort feed entries newest-first and drop stale archive items before caps/dedup."""
    ordered = sorted(
        (a for a in articles if isinstance(a, dict)),
        key=lambda a: int(a.get("published_epoch") or 0),
        reverse=True,
    )
    if max_age_seconds <= 0:
        return ordered
    ref_epoch = int(time.time()) if now_epoch is None else int(now_epoch)
    cutoff = ref_epoch - int(max_age_seconds)
    return [a for a in ordered if int(a.get("published_epoch") or 0) >= cutoff]


def _read_limited_response(response: requests.Response, max_bytes: int) -> bytes:
    """Read a streamed response with a hard cap on decoded bytes."""
    declared = response.headers.get("Content-Length")
    if declared:
        try:
            declared_length = int(declared)
        except (TypeError, ValueError):
            declared_length = None
        if declared_length is not None and declared_length > max_bytes:
            raise ValueError(f"Response exceeds {max_bytes} byte limit")
    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if not chunk:
            continue
        total += len(chunk)
        if total > max_bytes:
            raise ValueError(f"Response exceeds {max_bytes} byte limit")
        chunks.append(chunk)
    return b"".join(chunks)


def _is_safe_rss_xml(content: bytes) -> bool:
    """Reject DTD/entity declarations in ASCII, UTF-16, and UTF-32 XML."""
    import codecs

    # XML's initial '<' and optional '<?' make the byte order detectable
    # even when the document has no BOM.
    if content.startswith(codecs.BOM_UTF32_LE):
        encoding = "utf-32"
    elif content.startswith(codecs.BOM_UTF32_BE):
        encoding = "utf-32"
    elif content.startswith(codecs.BOM_UTF16_LE):
        encoding = "utf-16"
    elif content.startswith(codecs.BOM_UTF16_BE):
        encoding = "utf-16"
    elif len(content) >= 4 and content[0] == 0 and content[1] == 0 and content[2] == 0:
        encoding = "utf-32-be"
    elif len(content) >= 4 and content[1] == 0 and content[2] == 0 and content[3] == 0:
        encoding = "utf-32-le"
    elif len(content) >= 4 and content[0] == 0 and content[2] == 0:
        encoding = "utf-16-be"
    elif len(content) >= 4 and content[1] == 0 and content[3] == 0:
        encoding = "utf-16-le"
    else:
        # Latin-1 preserves ASCII markup bytes and cannot fail for legacy
        # single-byte XML encodings.
        encoding = "latin-1"

    try:
        text = content.decode(encoding)
    except (UnicodeDecodeError, LookupError):
        # Malformed/ambiguous encoded XML is rejected rather than passed on.
        return False

    upper = text.upper()
    return "<!DOCTYPE" not in upper and "<!ENTITY" not in upper


def _build_og_session() -> requests.Session:
    """Create a requests Session with NO retries for fast-failing OG metadata fetches."""
    session = requests.Session()
    session.headers.update(HEADERS)
    adapter = HTTPAdapter(max_retries=Retry(total=0))
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def fetch_og_metadata(
    session: requests.Session,
    article_url: str,
    *,
    need_image: bool = True,
    need_description: bool = False,
) -> tuple[str | None, str | None]:
    """Fetch OG metadata with SSRF-safe redirects, bounded reads, and guaranteed close."""
    if not need_image and not need_description:
        return None, None
    try:
        host = urlparse(article_url).netloc.lower()
    except ValueError:
        return None, None
    if host:
        with _BLOCKED_OG_LOCK:
            if host in _BLOCKED_OG_HOSTS:
                return None, None

    response = None
    try:
        response, final_url = _request_with_safe_redirects(
            session, article_url, headers=HEADERS, timeout=(2.5, 3.0)
        )
        if response is None:
            return None, None
        current_host = urlparse(final_url).netloc.lower()
        if response.status_code in (403, 429):
            if current_host:
                with _BLOCKED_OG_LOCK:
                    _BLOCKED_OG_HOSTS.add(current_host)
            return None, None
        response.raise_for_status()
        content = _read_limited_response(response, MAX_OG_RESPONSE_BYTES)
        soup = BeautifulSoup(content, "html.parser")
        img_out: str | None = None
        desc_out: str | None = None
        if need_image:
            for attr_key, attr_val in (
                ("property", "og:image"),
                ("name", "og:image"),
                ("name", "twitter:image"),
                ("property", "twitter:image"),
            ):
                meta = soup.find("meta", attrs={attr_key: re.compile(rf"^{re.escape(attr_val)}$", re.I)})
                if meta and meta.get("content"):
                    resolved = urljoin(final_url, str(meta["content"]).strip())
                    if is_valid_image_url(resolved):
                        img_out = resolved
                        break
        if need_description:
            for attr_key, attr_val in (
                ("property", "og:description"),
                ("name", "og:description"),
                ("name", "twitter:description"),
                ("property", "twitter:description"),
                ("name", "description"),
            ):
                meta = soup.find("meta", attrs={attr_key: re.compile(rf"^{re.escape(attr_val)}$", re.I)})
                if meta and meta.get("content"):
                    candidate = clean_summary(str(meta["content"]))
                    if not _is_generic_or_missing_summary(candidate):
                        desc_out = candidate
                        break
        return img_out, desc_out
    except Exception as exc:
        logger.debug("Could not extract OG metadata from %s: %s", article_url, exc)
        return None, None
    finally:
        if response is not None:
            response.close()


def fetch_og_image(session: requests.Session, article_url: str) -> str | None:
    img_out, _ = fetch_og_metadata(session, article_url, need_image=True, need_description=False)
    return img_out


def _has_raster_image_signature(content: bytes) -> bool:
    """Check common raster image signatures without downloading the whole image."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if content.startswith(b"\xff\xd8\xff"):
        return True
    if content[:6] in (b"GIF87a", b"GIF89a"):
        return True
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return True
    if len(content) >= 12 and content[4:8] == b"ftyp" and content[8:12] in (b"avif", b"avis"):
        return True
    return content.startswith(b"BM")


def verify_image_url(image_url: str) -> bool:
    """Verify a remote image with an SSRF-safe bounded GET and a raster signature check."""
    if not is_valid_image_url(image_url):
        return False
    response = None
    try:
        with _build_og_session() as session:
            response, final_url = _request_with_safe_redirects(
                session,
                image_url,
                headers={**HEADERS, "Range": "bytes=0-31"},
                timeout=(2.5, 3.0),
                max_redirects=3,
            )
            if response is None or response.status_code not in (200, 206):
                return False
            if not is_valid_image_url(final_url):
                return False
            content_type = str(response.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if not content_type.startswith("image/"):
                return False
            first_chunk = next(response.iter_content(chunk_size=32), b"")
            return _has_raster_image_signature(first_chunk)
    except Exception as exc:
        logger.debug("Image probe failed for %s: %s", image_url, exc)
        return False
    finally:
        if response is not None:
            response.close()


def verify_article_images(
    articles: list[dict[str, Any]],
    cache: dict[str, Any],
    max_requests: int = 48,
) -> tuple[int, int, int]:
    """Probe a bounded number of unique article images and cache positive/negative results."""
    entries = cache.setdefault("image_validation_cache", {})
    if not isinstance(entries, dict):
        entries = {}
        cache["image_validation_cache"] = entries

    now = int(time.time())
    placeholders = {str(value).strip().lower() for value in CATEGORY_PLACEHOLDERS.values() if value}
    pending: dict[str, tuple[str, list[dict[str, Any]]]] = {}
    failed = 0

    for article in articles:
        image_url = str(article.get("image") or "").strip()
        if not image_url or image_url.lower() in placeholders:
            continue
        if not is_valid_image_url(image_url):
            article["image"] = CATEGORY_PLACEHOLDERS.get(article.get("category"), CATEGORY_PLACEHOLDERS["anime"])
            failed += 1
            continue

        key = hashlib.sha256(image_url.encode("utf-8")).hexdigest()
        cached = entries.get(key)
        try:
            cache_expires = int(cached.get("expires_at") or 0) if isinstance(cached, dict) else 0
        except (TypeError, ValueError, OverflowError):
            cache_expires = 0
        if isinstance(cached, dict) and cache_expires > now:
            if cached.get("ok") is False:
                article["image"] = CATEGORY_PLACEHOLDERS.get(article.get("category"), CATEGORY_PLACEHOLDERS["anime"])
                failed += 1
            continue
        if key not in pending:
            pending[key] = (image_url, [])
        pending[key][1].append(article)

    batch = list(pending.items())[:max(0, int(max_requests))]
    checked = 0
    if batch:
        with ThreadPoolExecutor(max_workers=min(6, len(batch))) as executor:
            futures = {
                executor.submit(verify_image_url, image_url): (key, image_url, related_articles)
                for key, (image_url, related_articles) in batch
            }
            for future in as_completed(futures):
                key, image_url, related_articles = futures[future]
                try:
                    valid = bool(future.result())
                except Exception:
                    valid = False
                checked += 1
                entries[key] = {
                    "ok": valid,
                    "expires_at": now + (30 * 86400 if valid else 6 * 3600),
                }
                if not valid:
                    failed += len(related_articles)
                    for article in related_articles:
                        article["image"] = CATEGORY_PLACEHOLDERS.get(
                            article.get("category"), CATEGORY_PLACEHOLDERS["anime"]
                        )

    if len(entries) > 5000:
        entries = {
            key: value for key, value in entries.items()
            if isinstance(value, dict)
            and str(value.get("expires_at") or "").isdigit()
            and int(value.get("expires_at") or 0) > now
        }
        cache["image_validation_cache"] = entries

    deferred = max(0, len(pending) - checked)
    return checked, failed, deferred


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
    text = str(title or "").lower()
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    roman = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5",
             "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}
    text = re.sub(
        r"\b(season|s|part|cour)\s+(viii|vii|vi|ix|iv|iii|ii|v|i|x|\d{1,2})\b",
        lambda m: f"{m.group(1)} {roman.get(m.group(2), m.group(2))}",
        text,
    )
    return re.sub(r"[^\w\s]", "", text).strip()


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
  synonyms
  description(asHtml: false)
  format
  episodes
  chapters
  status
  startDate { year month day }
  endDate { year month day }
  nextAiringEpisode { episode airingAt }
  averageScore
  coverImage { extraLarge large }
  bannerImage
  genres
  tags { name rank isMediaSpoiler }
  isAdult
  trailer { id site }
  studios(isMain: true) { nodes { name } }
  staff(perPage: 3) { edges { role node { name { full } } } }
  relations {
    edges {
      relationType(version: 2)
      node {
        id
        idMal
        siteUrl
        type
        format
        status
        startDate { year month day }
        endDate { year month day }
        nextAiringEpisode { episode airingAt }
        title { english romaji native }
      }
    }
  }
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
            if min(len(q_norm), len(c_norm)) / max(len(q_norm), len(c_norm)) >= 0.78:
                return True
        if difflib.SequenceMatcher(None, q_norm, c_norm).ratio() >= 0.78:
            return True
        q_tokens = set(q_norm.split())
        c_tokens = set(c_norm.split())
        if q_tokens and c_tokens:
            overlap = len(q_tokens & c_tokens) / max(len(q_tokens), len(c_tokens))
            if overlap >= 0.75:
                return True
    return False


_SEASON_WORD_MAP = {
    "1st": 1, "first": 1, "i": 1, "2nd": 2, "second": 2, "ii": 2, "الثاني": 2, "الثانية": 2,
    "3rd": 3, "third": 3, "iii": 3, "الثالث": 3, "الثالثة": 3,
    "4th": 4, "fourth": 4, "iv": 4, "الرابع": 4, "الرابعة": 4,
    "5th": 5, "fifth": 5, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "6th": 6, "seventh": 7, "7th": 7, "8th": 8, "eighth": 8, "9th": 9, "ninth": 9, "10th": 10, "tenth": 10, "الخامس": 5, "الخامسة": 5,
}
_SEASON_NUM_RE = re.compile(
    r"(?:\b(?:season|s|part|cour)\s*(\d{1,2})\b|"
    r"\b(\d{1,2})(?:st|nd|rd|th)\s+(?:season|cour)\b|"
    r"\b(VIII|VII|VI|IX|IV|III|II|V|I|X)\b|"
    r"(?:الموسم|الجزء)\s+(الثاني|الثالث|الرابع|الخامس|الثانية|الثالثة))",
    re.IGNORECASE,
)
_SEQUEL_TOKEN_RE = re.compile(
    r"\b(?:sequel|new\s+season|next\s+season|continuation|2nd\s+season|3rd\s+season)\b|"
    r"(?:موسم\s+جديد|تتمة)",
    re.IGNORECASE,
)
_ANNOUNCEMENT_TOKEN_RE = re.compile(
    r"\b(?:pv|trailer|teaser|premiere[sd]?|debut[sd]?|announces?|announced|reveals?|revealed|"
    r"key\s+visual|green-?lit|adaptation\s+announced|streams?\s+trailer)\b|"
    r"(?:الفيديو\s+الترويجي|عرض\s+ترويجي|العرض\s+التشويقي|إعلان|موعد\s+العرض)",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b(202[0-9]|203[0-5])\b")


def parse_headline_fingerprint(headline: str) -> dict[str, Any]:
    """Parse season/part/sequel, media format, year, and announcement cues from a headline."""
    text = str(headline or "").strip()
    season_num: int | None = None
    for m in _SEASON_NUM_RE.finditer(text):
        for g in m.groups():
            if not g:
                continue
            g_low = g.lower()
            if g_low.isdigit():
                val = int(g_low)
                if 1 <= val <= 20:
                    season_num = max(season_num or 0, val)
            elif g_low in _SEASON_WORD_MAP:
                season_num = max(season_num or 0, _SEASON_WORD_MAP[g_low])

    is_sequel = bool((season_num and season_num >= 2) or _SEQUEL_TOKEN_RE.search(text))

    media_format: str | None = None
    low = text.lower()
    if re.search(r"\b(?:movie|film|theatrical)\b|فيلم", low):
        media_format = "MOVIE"
    elif re.search(r"\b(?:light\s+novel|web\s+novel|ranobe)\b|رواية\s+خفيفة", low):
        media_format = "NOVEL"
    elif re.search(r"\b(?:manhwa|webtoon)\b|مانهوا", low):
        media_format = "MANHWA"
    elif re.search(r"\bmanga\b|مانغا|مانجا", low):
        media_format = "MANGA"
    elif re.search(r"\b(?:anime|donghua|ova|ona|tv\s+series)\b|أنمي|انمي|دونغهوا", low):
        media_format = "ANIME"

    year_match = _YEAR_RE.search(text)
    year = int(year_match.group(1)) if year_match else None
    is_announcement = bool(_ANNOUNCEMENT_TOKEN_RE.search(text))

    return {
        "season_num": season_num,
        "is_sequel": is_sequel,
        "media_format": media_format,
        "year": year,
        "is_announcement": is_announcement,
    }


def _parse_anilist_date(date_obj: dict[str, Any] | None) -> tuple[int, int, int] | None:
    if not isinstance(date_obj, dict):
        return None
    y = date_obj.get("year")
    if not isinstance(y, int) or y <= 0:
        return None
    m = date_obj.get("month")
    d = date_obj.get("day")
    return (y, int(m) if isinstance(m, int) and m > 0 else 1, int(d) if isinstance(d, int) and d > 0 else 1)


def _jikan_status_agrees(anilist_status: str | None, jikan_status: str | None) -> bool:
    if not anilist_status or not jikan_status:
        return True
    al = str(anilist_status).upper()
    jk = str(jikan_status).lower()
    if al == "FINISHED":
        return "finished" in jk or "complete" in jk
    if al == "RELEASING":
        return "airing" in jk or "publishing" in jk or "current" in jk
    if al == "NOT_YET_RELEASED":
        return "not yet" in jk or "upcoming" in jk
    return True


def verify_work_metadata(
    work_info: dict[str, Any],
    headline: str,
    *,
    summary: str = "",
    media_raw: dict[str, Any] | None = None,
    jikan_status: str | None = None,
    today: tuple[int, int, int] | None = None,
    direct_id_match: bool = False,
) -> dict[str, Any]:
    """Fail-closed verification gate: emit match_confidence, status_verified, and trailer_verified."""
    if today is None:
        now = datetime.now(timezone.utc)
        today = (now.year, now.month, now.day)

    fp = parse_headline_fingerprint(headline + " " + summary)
    search_title = extract_series_title(headline, summary)
    q_norm = normalize_title_for_cache(search_title)

    aliases = [
        work_info.get("title_en"), work_info.get("title_english"),
        work_info.get("title_romaji"), work_info.get("title_native"),
        *(work_info.get("synonyms") or []),
    ]
    confidence = 1.0 if direct_id_match else 0.0
    if not direct_id_match and q_norm:
        best_sim = 0.0
        for cand in aliases:
            c_norm = normalize_title_for_cache(cand or "")
            if not c_norm:
                continue
            if q_norm == c_norm:
                best_sim = 0.95
                break
            if q_norm in c_norm or c_norm in q_norm:
                best_sim = max(best_sim, 0.85)
            else:
                best_sim = max(best_sim, difflib.SequenceMatcher(None, q_norm, c_norm).ratio())
        confidence = best_sim

    wi_fmt = str(work_info.get("format") or "").upper()
    fp_fmt = fp.get("media_format")
    if fp_fmt == "MOVIE" and wi_fmt and wi_fmt != "MOVIE":
        confidence = 0.0
    elif fp_fmt == "NOVEL" and wi_fmt and wi_fmt != "NOVEL":
        confidence = 0.0
    elif fp_fmt in ("MANGA", "MANHWA") and wi_fmt in ("TV", "MOVIE", "OVA", "ONA"):
        confidence = 0.0
    elif fp_fmt == "ANIME" and wi_fmt in ("MANGA", "NOVEL", "ONE_SHOT"):
        confidence = 0.0
    if fp.get("season_num"):
        alias_text = " ".join(str(x or "") for x in aliases) if not direct_id_match else " ".join(
            str(x or "") for x in (
                work_info.get("title_en"), work_info.get("title_romaji"),
                work_info.get("title_native"), *(work_info.get("synonyms") or []),
            )
        )
        alias_season = parse_headline_fingerprint(alias_text).get("season_num")
        if alias_season != fp["season_num"]:
            confidence = 0.0

    start_date = _parse_anilist_date((media_raw or {}).get("startDate"))
    end_date = _parse_anilist_date((media_raw or {}).get("endDate"))
    next_airing = (media_raw or {}).get("nextAiringEpisode")

    if fp.get("year") and start_date and abs(int(fp["year"]) - start_date[0]) > 1:
        confidence -= 0.25

    raw_status = str(work_info.get("status") or "").upper()
    has_contradiction = False
    status_verified = False

    # Cross-check status using actual dates + sources compared to today
    if start_date and start_date > today:
        work_info["status"] = "NOT_YET_RELEASED"
        status_verified = True
    elif isinstance(next_airing, dict) and next_airing.get("episode"):
        work_info["status"] = "RELEASING"
        status_verified = True
    elif raw_status == "FINISHED" or (end_date and end_date < today):
        # Contradiction check: PV/trailer/premiere/Season 2+ cannot be stamped FINISHED on Season 1
        if fp.get("is_sequel") or fp.get("is_announcement"):
            # If headline explicitly targets Season 2+ or PV/trailer/premiere, fail closed unless title itself shows Season 2+
            title_combined = f"{work_info.get('title_en') or ''} {work_info.get('title_romaji') or ''}"
            target_fp = parse_headline_fingerprint(title_combined)
            if fp.get("season_num") and target_fp.get("season_num") == fp.get("season_num") and not fp.get("is_announcement"):
                status_verified = _jikan_status_agrees("FINISHED", jikan_status)
            else:
                has_contradiction = True
                status_verified = False
                confidence -= 0.35
        else:
            if _jikan_status_agrees("FINISHED", jikan_status):
                work_info["status"] = "FINISHED"
                status_verified = True
            else:
                has_contradiction = True
                status_verified = False
                confidence -= 0.25
    elif raw_status in ("NOT_YET_RELEASED", "RELEASING"):
        if _jikan_status_agrees(raw_status, jikan_status):
            status_verified = True
        else:
            has_contradiction = True
            status_verified = False
            confidence -= 0.2

    confidence = max(0.0, min(1.0, round(confidence, 2)))
    if confidence < 0.6:
        status_verified = False

    trailer_url = work_info.get("trailer_url")
    trailer_verified = bool(trailer_url and confidence >= 0.7 and status_verified and not has_contradiction)

    work_info["match_confidence"] = confidence
    work_info["status_verified"] = bool(status_verified)
    work_info["trailer_verified"] = bool(trailer_verified)
    return work_info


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
    cover_img = cover_obj.get("extraLarge") or cover_obj.get("large") or media.get("bannerImage")
    cover_img = cover_img if is_valid_image_url(cover_img) else None
    raw_genres = [str(g).strip() for g in (media.get("genres") or []) if g]
    raw_tags = media.get("tags") or []
    raw_demographics = extract_demographics(
        "",
        "",
        raw_demographics=[
            str(t.get("name")).strip()
            for t in raw_tags
            if isinstance(t, dict) and t.get("name") and not t.get("isMediaSpoiler")
        ],
    )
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
    valid_avg = isinstance(avg_score, (int, float)) and avg_score > 0
    anilist_score = round(float(avg_score) / 10.0, 1) if valid_avg else None

    return {
        "anilist_id": anilist_id,
        "mal_id": mal_id,
        "title_en": title_obj.get("english") or None,
        "title_romaji": title_obj.get("romaji") or None,
        "title_native": title_obj.get("native") or None,
        "synonyms": list(media.get("synonyms") or []),
        "banner_image": media.get("bannerImage") if is_valid_image_url(media.get("bannerImage")) else None,
        "format": media.get("format") or None,
        "episodes": media.get("episodes"),
        "chapters": media.get("chapters"),
        "status": media.get("status") or None,
        "score": avg_score if valid_avg else None,
        "anilist_score": anilist_score,
        "studio_or_author": _extract_studio_or_author(media),
        "cover_image": cover_img,
        "genres": raw_genres,
        **({"demographics": raw_demographics} if raw_demographics else {}),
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
    raw_demographics = extract_demographics(
        "",
        "",
        raw_demographics=[
            str(g.get("name")).strip()
            for g in (item.get("demographics") or [])
            if isinstance(g, dict) and g.get("name")
        ],
    )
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
    valid_raw = isinstance(raw_score, (int, float)) and raw_score > 0
    score = round(raw_score * 10) if valid_raw else None
    mal_score = round(float(raw_score), 1) if valid_raw else None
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
        "synonyms": list((item.get("title_synonyms") or [])),
        "format": item.get("type") or None,
        "episodes": item.get("episodes"),
        "chapters": item.get("chapters"),
        "status": item.get("status") or None,
        "score": score,
        "mal_score": mal_score,
        "studio_or_author": studio_or_author,
        "cover_image": cover_img,
        "genres": raw_genres,
        **({"demographics": raw_demographics} if raw_demographics else {}),
        "is_adult": is_adult,
        "anilist_url": None,
        "mal_url": mal_url,
        "trailer_url": trailer_url,
        "description": clean_summary(item.get("synopsis") or "", max_len=700) or None,
    }


def extract_series_title(headline: str, summary: str = "") -> str:
    """Extract a likely English work title from headline and body without dropping sequel constraints."""
    title = clean_text(headline or "")
    body = clean_text(summary or "")
    combined = title + " " + body[:1200]
    for candidate_text in (title, body[:1200]):
        quoted = re.search(r"[\"'\u201c\u2018]([^\"'\u201d\u2019]{3,100})[\"'\u201d\u2019]", candidate_text)
        if quoted:
            candidate = quoted.group(1).strip()
            if len(candidate) >= 4:
                return candidate[:100]
    title_tokens = {x.lower() for x in re.findall(r"[A-Za-z][A-Za-z0-9'-]+", title) if len(x) > 3}
    title_tokens -= {"season", "movie", "anime", "manga", "cour", "part", "trailer", "teaser"}
    if len(title_tokens) <= 3 and body:
        phrases = re.findall(r"\b[A-Z][A-Za-z0-9'’-]+(?:\s+[A-Z][A-Za-z0-9'’-]+){1,8}\b", body[:1200])
        matching = [p for p in phrases if title_tokens.intersection(
            x.lower() for x in re.findall(r"[A-Za-z][A-Za-z0-9'-]+", p)
        )]
        if matching:
            return max(matching, key=len)[:100]
    text = _SERIES_PREFIX_RE.sub("", title)
    text = _SERIES_SUFFIX_RE.sub("", text)
    text = re.sub(r"\s+(?:ULT|ULTIMATE|SPECIAL EDITION|COMPLETE EDITION|NEW PV|PV|CM)\s*$", "", text, flags=re.I)
    # Strip editorial suffixes, but retain Season/Cour/Part numbers and media format.
    text = re.sub(r"\s*[:|–—-]\s*(?:official|new|first|latest|full)\s+(?:trailer|teaser|visual|pv|announcement).*$", "", text, flags=re.I)
    text = re.sub(r"\s+\((?:official|new|latest|trailer|teaser|pv|announcement)\)$", "", text, flags=re.I)
    if len(text.strip()) < 4:
        # The headline may abbreviate the work name; use a title-cased named phrase in the English description.
        match = re.search(r"\b([A-Z][A-Za-z0-9'’:-]+(?:\s+[A-Z][A-Za-z0-9'’:-]+){1,7})\b", body)
        if match:
            text = match.group(1)
    split_match = _SERIES_SPLIT_RE.search(text)
    if split_match and split_match.start() >= 4:
        text = text[:split_match.start()].strip(" :,-–—")
    return text[:100].strip()


def extract_series_title_candidates(headline: str, summary: str = "") -> list[str]:
    """Return distinct title candidates from English headline and description."""
    candidates: list[str] = []
    for source in (headline or "", summary or ""):
        quoted = re.findall(r"[\"'\u201c\u2018]([^\"'\u201d\u2019]{4,100})[\"'\u201d\u2019]", source)
        for value in quoted:
            value = value.strip()
            if value and value not in candidates:
                candidates.append(value)
        parts = re.split(r"\s+(?:\+|&|and|with)\s+|[;|,]\s*", source, flags=re.I)
        for part in parts:
            candidate = extract_series_title(part)
            if len(candidate) >= 4 and candidate not in candidates:
                candidates.append(candidate)
    primary = extract_series_title(headline, summary)
    if primary and primary not in candidates:
        candidates.insert(0, primary)
    return candidates[:5]

def _pick_best_anilist_candidate(
    media_list: list[dict[str, Any]],
    search_title: str,
    headline: str,
) -> dict[str, Any] | None:
    """Select a unique high-confidence official match using every AniList title alias."""
    fp = parse_headline_fingerprint(headline)
    ranked: list[tuple[float, dict[str, Any]]] = []
    query_norm = normalize_title_for_cache(search_title)
    for candidate in media_list:
        if not isinstance(candidate, dict):
            continue
        title_obj = candidate.get("title") or {}
        aliases = [
            title_obj.get("english") or "", title_obj.get("romaji") or "",
            title_obj.get("native") or "", *(candidate.get("synonyms") or []),
        ]
        scores = []
        for alias in aliases:
            norm = normalize_title_for_cache(str(alias))
            if not norm:
                continue
            if query_norm == norm:
                scores.append(1.0)
            elif query_norm in norm or norm in query_norm:
                scores.append(min(len(query_norm), len(norm)) / max(len(query_norm), len(norm)))
            else:
                scores.append(difflib.SequenceMatcher(None, query_norm, norm).ratio())
        name_score = max(scores, default=0.0)
        if name_score < 0.78:
            continue
        fmt = str(candidate.get("format") or "").upper()
        expected_format = fp.get("media_format")
        if expected_format == "MOVIE" and fmt != "MOVIE":
            continue
        if expected_format == "NOVEL" and fmt != "NOVEL":
            continue
        if expected_format in ("MANGA", "MANHWA") and fmt in ("TV", "MOVIE", "OVA", "ONA"):
            continue
        if expected_format == "ANIME" and fmt in ("MANGA", "NOVEL", "ONE_SHOT"):
            continue
        if fp.get("season_num"):
            alias_text = " ".join(str(x or "") for x in aliases)
            alias_fp = parse_headline_fingerprint(alias_text)
            if alias_fp.get("season_num") != fp["season_num"]:
                continue
        score = name_score * 5.0
        if fp.get("year"):
            start = _parse_anilist_date(candidate.get("startDate"))
            if start and start[0] == fp["year"]:
                score += 0.5
        ranked.append((score, candidate))
    ranked.sort(key=lambda x: x[0], reverse=True)
    if not ranked:
        return None
    if len(ranked) > 1 and ranked[0][1].get("id") != ranked[1][1].get("id"):
        if ranked[0][0] - ranked[1][0] < 0.25:
            return None
    return ranked[0][1]

def _resolve_sequel_from_anilist_media(
    entry: dict[str, Any],
    headline: str,
    inferred_type: str | None,
) -> dict[str, Any]:
    """If headline targets a newer season/sequel or announcement on a FINISHED entry, traverse SEQUEL relations."""
    fp = parse_headline_fingerprint(headline)
    if not (fp.get("is_sequel") or fp.get("is_announcement")):
        return entry
    if str(entry.get("status") or "").upper() != "FINISHED":
        return entry

    target_season = fp.get("season_num") or 2
    current = entry
    visited: set[int] = {int(entry["id"])} if entry.get("id") else set()
    hops = 0
    max_hops = max(1, min(3, target_season - 1))

    while hops < max_hops:
        edges = ((current.get("relations") or {}).get("edges") or [])
        sequel_node: dict[str, Any] | None = None
        for edge in edges:
            if not isinstance(edge, dict):
                continue
            if str(edge.get("relationType") or "").upper() != "SEQUEL":
                continue
            node = edge.get("node")
            if not isinstance(node, dict) or not node.get("id"):
                continue
            if int(node["id"]) in visited:
                continue
            if inferred_type and node.get("type") and str(node["type"]).upper() != inferred_type:
                continue
            sequel_node = node
            break

        if not sequel_node:
            break

        visited.add(int(sequel_node["id"]))
        hops += 1
        # Fetch full metadata for the sequel node
        try:
            q = f"""
            query ($id: Int) {{
              Media(id: $id) {{
                {_ANILIST_MEDIA_FIELDS}
              }}
            }}
            """
            resp = requests.post(
                "https://graphql.anilist.co",
                headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
                json={"query": q, "variables": {"id": int(sequel_node["id"])}},
                timeout=REQUEST_TIMEOUT,
            )
            if resp.status_code == 200:
                full_seq = (resp.json().get("data") or {}).get("Media")
                if isinstance(full_seq, dict):
                    current = full_seq
                    if str(current.get("status") or "").upper() in ("NOT_YET_RELEASED", "RELEASING"):
                        break
                    continue
        except Exception:
            pass
        current = sequel_node
        break

    return current


def fetch_anilist_metadata(
    title: str,
    category: str = "anime",
    anilist_id: int | None = None,
    mal_id: int | None = None,
    media_type: str | None = None,
    canonical_title: str | None = None,
    summary: str = "",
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
              Page(perPage: 5) {{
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
                candidate_headline = f"{title} {summary}".strip()
                candidate = _pick_best_anilist_candidate(media_list, search_title, candidate_headline)
                if candidate:
                    entry = _resolve_sequel_from_anilist_media(candidate, candidate_headline, inferred_type)

        if entry:
            work_info = _build_work_info_from_anilist(entry)
            verify_work_metadata(
                work_info,
                title,
                summary=summary,
                media_raw=entry,
                direct_id_match=bool(anilist_id or mal_id),
            )
            return {
                "work_info": work_info,
                "image": work_info["cover_image"],
                "genres": work_info["genres"],
                "is_adult": work_info["is_adult"],
                "_media_raw": entry,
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
                verify_work_metadata(work_info, full_title, media_raw=media, direct_id_match=True)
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


_JIKAN_FAILS = 0
_JIKAN_TRIPPED = False
_JIKAN_OPEN_UNTIL = 0.0
_JIKAN_HALF_OPEN = False
_JIKAN_COOLDOWN_SECONDS = 60.0


def _request_with_retry(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: int = 4,
    max_retries: int = 1,
) -> requests.Response | None:
    """Perform a GET request with timeout, retry, and Jikan circuit breaker with HALF-OPEN recovery."""
    global _JIKAN_FAILS, _JIKAN_TRIPPED, _JIKAN_OPEN_UNTIL, _JIKAN_HALF_OPEN
    is_jikan = "api.jikan.moe" in url
    if is_jikan and _JIKAN_TRIPPED:
        if time.monotonic() < _JIKAN_OPEN_UNTIL:
            return None
        _JIKAN_HALF_OPEN = True
        logger.info("Jikan circuit breaker HALF-OPEN: allowing probe request")
    for attempt in range(max_retries + 1):
        try:
            resp = requests.get(
                url,
                params=params,
                headers=HEADERS,
                timeout=timeout,
            )
            if resp.status_code == 429 or 500 <= resp.status_code < 600:
                if is_jikan:
                    _JIKAN_FAILS += 1
                    if _JIKAN_HALF_OPEN or _JIKAN_FAILS >= 2:
                        _JIKAN_TRIPPED = True
                        _JIKAN_HALF_OPEN = False
                        _JIKAN_OPEN_UNTIL = time.monotonic() + _JIKAN_COOLDOWN_SECONDS
                        logger.warning(
                            "Jikan circuit breaker OPEN for %.0fs after %d failures (HTTP %d)",
                            _JIKAN_COOLDOWN_SECONDS,
                            _JIKAN_FAILS,
                            resp.status_code,
                        )
                        return None
                if attempt < max_retries:
                    delay = 2 ** (attempt + 1)
                    logger.debug("HTTP %d from %s; retrying in %ds", resp.status_code, url, delay)
                    time.sleep(delay)
                    continue
                return None
            if is_jikan:
                if _JIKAN_TRIPPED or _JIKAN_HALF_OPEN:
                    logger.info("Jikan circuit breaker CLOSED: recovered successfully")
                _JIKAN_FAILS = 0
                _JIKAN_TRIPPED = False
                _JIKAN_HALF_OPEN = False
                _JIKAN_OPEN_UNTIL = 0.0
            return resp
        except (requests.Timeout, requests.ConnectionError, requests.RequestException) as exc:
            if is_jikan:
                _JIKAN_FAILS += 1
                if _JIKAN_HALF_OPEN or _JIKAN_FAILS >= 2:
                    _JIKAN_TRIPPED = True
                    _JIKAN_HALF_OPEN = False
                    _JIKAN_OPEN_UNTIL = time.monotonic() + _JIKAN_COOLDOWN_SECONDS
                    logger.warning(
                        "Jikan circuit breaker OPEN for %.0fs after %d failures (%s)",
                        _JIKAN_COOLDOWN_SECONDS,
                        _JIKAN_FAILS,
                        exc,
                    )
                    return None
            if attempt < max_retries:
                delay = 2 ** (attempt + 1)
                logger.debug("Request error for %s (%s); retrying in %ds", url, exc, delay)
                time.sleep(delay)
                continue
            logger.debug("Request failed after %d retries for %s: %s", max_retries, url, exc)
            return None
    return None


def _fetch_mal_v2_item(mal_id: int, endpoint: str) -> dict[str, Any] | None:
    client_id = (os.environ.get("MAL_CLIENT_ID") or "").strip()
    if not client_id or not mal_id:
        return None
    fields = "id,title,alternative_titles,main_picture,mean,genres,synopsis,status,num_episodes,num_chapters,nsfw,media_type"
    url = f"https://api.myanimelist.net/v2/{endpoint}/{int(mal_id)}"
    try:
        resp = requests.get(url, params={"fields": fields}, headers={"X-MAL-CLIENT-ID": client_id}, timeout=8)
        if resp.status_code != 200:
            return None
        data = resp.json()
        if not isinstance(data, dict) or not data.get("id"):
            return None
        pic = data.get("main_picture") or {}
        alt = data.get("alternative_titles") or {}
        logger.info("MAL v2 poster/meta hit: %s/%s", endpoint, mal_id)
        return {
            "mal_id": data.get("id"),
            "url": f"https://myanimelist.net/{endpoint}/{data.get('id')}",
            "title": data.get("title"),
            "title_english": alt.get("en") or None,
            "title_synonyms": [x for x in [alt.get("ja"), *(alt.get("synonyms") or [])] if x],
            "synopsis": data.get("synopsis"),
            "score": data.get("mean"),
            "status": data.get("status"),
            "episodes": data.get("num_episodes"),
            "chapters": data.get("num_chapters"),
            "genres": [{"name": g.get("name")} for g in (data.get("genres") or []) if isinstance(g, dict) and g.get("name")],
            "rating": "Rx - Hentai" if data.get("nsfw") == "black" else None,
            "images": {"jpg": {"large_image_url": pic.get("large") or pic.get("medium") or "", "image_url": pic.get("medium") or pic.get("large") or ""}},
        }
    except Exception as exc:
        logger.debug("MAL v2 lookup failed for %s/%s: %s", endpoint, mal_id, exc)
    return None


def _fetch_mal_v2_search(search_title: str, endpoint: str) -> dict[str, Any] | None:
    client_id = (os.environ.get("MAL_CLIENT_ID") or "").strip()
    if not client_id or not search_title:
        return None
    fields = "id,title,alternative_titles,main_picture,mean,genres,synopsis,status,num_episodes,num_chapters,nsfw,media_type"
    url = f"https://api.myanimelist.net/v2/{endpoint}"
    try:
        resp = requests.get(url, params={"q": search_title, "limit": 1, "fields": fields}, headers={"X-MAL-CLIENT-ID": client_id}, timeout=8)
        if resp.status_code != 200:
            return None
        nodes = (resp.json().get("data") or [])
        if not nodes:
            return None
        data = nodes[0].get("node") if isinstance(nodes[0], dict) else None
        if not isinstance(data, dict) or not data.get("id"):
            return None
        alt = data.get("alternative_titles") or {}
        if not _is_plausible_title_match(search_title, alt.get("en"), data.get("title")):
            return None
        pic = data.get("main_picture") or {}
        logger.info("MAL v2 search hit: %s/%s for %s", endpoint, data.get("id"), search_title)
        return {
            "mal_id": data.get("id"),
            "url": f"https://myanimelist.net/{endpoint}/{data.get('id')}",
            "title": data.get("title"),
            "title_english": alt.get("en") or None,
            "synopsis": data.get("synopsis"),
            "score": data.get("mean"),
            "status": data.get("status"),
            "episodes": data.get("num_episodes"),
            "chapters": data.get("num_chapters"),
            "genres": [{"name": g.get("name")} for g in (data.get("genres") or []) if isinstance(g, dict) and g.get("name")],
            "rating": "Rx - Hentai" if data.get("nsfw") == "black" else None,
            "images": {"jpg": {"large_image_url": pic.get("large") or pic.get("medium") or "", "image_url": pic.get("medium") or pic.get("large") or ""}},
        }
    except Exception as exc:
        logger.debug("MAL v2 search failed for %s: %s", search_title, exc)
    return None


try:
    from scraper import works_db as _works_db
except ImportError:
    try:
        import works_db as _works_db
    except ImportError:
        _works_db = None


def fetch_mal_metadata(
    title: str,
    category: str = "anime",
    mal_id: int | None = None,
    media_type: str | None = None,
    canonical_title: str | None = None,
) -> dict[str, Any] | None:
    """MAL v2 lookup as an independent provider, before Jikan fallback."""
    endpoint = media_type.lower() if media_type and media_type.lower() in ("anime", "manga") else (
        "manga" if category in ("manga", "manhwa", "novel") else "anime"
    )
    search_title = (canonical_title or extract_series_title(title)).strip()
    if _works_db is not None:
        if mal_id:
            cached = _works_db.get_by_id("mal:" + endpoint, mal_id)
            if cached:
                return cached
            status, cached = _works_db.get_by_title("mal-id:" + str(mal_id), search_title)
            if status == "hit" and cached:
                return cached
            if status == "miss":
                return None
        else:
            status, cached = _works_db.get_by_title("mal:" + endpoint, search_title)
            if status == "hit" and cached:
                return cached
            if status == "miss":
                return None
    raw = _fetch_mal_v2_item(mal_id, endpoint) if mal_id else _fetch_mal_v2_search(search_title, endpoint)
    if not isinstance(raw, dict):
        if _works_db is not None and search_title:
            _works_db.put_miss(("mal-id:" + str(mal_id)) if mal_id else ("mal:" + endpoint), search_title)
        return None
    wi = _build_work_info_from_jikan(raw, endpoint)
    result = {"work_info": wi, "image": wi.get("cover_image"),
              "genres": wi.get("genres") or [], "is_adult": wi.get("is_adult", False)}
    if _works_db is not None:
        _works_db.put_work("mal:" + endpoint, result, search_title=search_title)
        if mal_id:
            _works_db.put_work("mal-id:" + str(mal_id), result, search_title=search_title)
    return result


def fetch_jikan_metadata(
    title: str,
    category: str = "anime",
    mal_id: int | None = None,
    media_type: str | None = None,
    canonical_title: str | None = None,
) -> dict[str, Any] | None:
    """Jikan v4 only; it is deliberately independent from MAL v2 availability."""
    endpoint = media_type.lower() if media_type and media_type.lower() in ("anime", "manga") else (
        "manga" if category in ("manga", "manhwa", "novel") else "anime"
    )
    search_title = (canonical_title or extract_series_title(title)).strip()
    try:
        if _works_db is not None and mal_id:
            cached = _works_db.get_by_id("jikan:" + endpoint, mal_id)
            if cached:
                return cached
            status, cached = _works_db.get_by_title("jikan-id:" + str(mal_id), search_title)
            if status == "hit" and cached:
                return cached
            if status == "miss":
                return None
        if _works_db is not None and not mal_id:
            status, cached = _works_db.get_by_title("jikan:" + endpoint, search_title)
            if status == "hit" and cached:
                return cached
            if status == "miss":
                return None
        url = f"https://api.jikan.moe/v4/{endpoint}/{int(mal_id)}" if mal_id else f"https://api.jikan.moe/v4/{endpoint}"
        params = None if mal_id else {"q": search_title, "limit": 5}
        response = _request_with_retry(url, params=params)
        if response is None or response.status_code == 404:
            if _works_db is not None and search_title:
                _works_db.put_miss(("jikan-id:" + str(mal_id)) if mal_id else ("jikan:" + endpoint), search_title)
            return None
        response.raise_for_status()
        payload = response.json()
        records = payload.get("data") if isinstance(payload, dict) else []
        if isinstance(records, dict):
            records = [records]
        matches = []
        for item in records or []:
            if not isinstance(item, dict):
                continue
            aliases = [item.get("title_english"), item.get("title"), item.get("title_japanese")]
            if mal_id or any(_is_plausible_title_match(search_title, alias, item.get("title")) for alias in aliases if alias):
                matches.append(item)
        if len(matches) != 1:
            if _works_db is not None and search_title:
                _works_db.put_miss(("jikan-id:" + str(mal_id)) if mal_id else ("jikan:" + endpoint), search_title)
            return None
        wi = _build_work_info_from_jikan(matches[0], endpoint)
        result = {"work_info": wi, "image": wi.get("cover_image"),
                  "genres": wi.get("genres") or [], "is_adult": wi.get("is_adult", False)}
        if _works_db is not None:
            _works_db.put_work("jikan:" + endpoint, result, search_title=search_title)
            if mal_id:
                _works_db.put_work("jikan-id:" + str(mal_id), result, search_title=search_title)
        return result
    except Exception as exc:
        logger.debug("Jikan lookup failed for '%s': %s", title, exc)
        if _works_db is not None and search_title and not mal_id:
            _works_db.put_miss("jikan:" + endpoint, search_title)
    return None

def _fetch_kitsu_synopsis(search_title: str, endpoint: str = "anime") -> str | None:
    """Fallback synopsis lookup from Kitsu API."""
    if not search_title:
        return None
    ep = "manga" if endpoint in ("manga", "manhwa", "novel") else "anime"
    try:
        r = requests.get(
            f"https://kitsu.io/api/edge/{ep}",
            params={"filter[text]": search_title, "page[limit]": 1},
            timeout=8,
        )
        if r.status_code != 200:
            return None
        items = r.json().get("data") or []
        if not items:
            return None
        attrs = items[0].get("attributes") or {}
        titles = attrs.get("titles") or {}
        if not _is_plausible_title_match(
            search_title,
            titles.get("en") or titles.get("en_jp"),
            attrs.get("canonicalTitle"),
        ):
            return None
        syn = (attrs.get("synopsis") or "").strip()
        return syn or None
    except Exception as exc:
        logger.debug("Kitsu synopsis lookup failed for %s: %s", search_title, exc)
    return None


def _fetch_mangaupdates_synopsis(search_title: str) -> str | None:
    """Fallback synopsis lookup from MangaUpdates API for manga/manhwa/novels."""
    if not search_title:
        return None
    try:
        r = requests.post(
            "https://api.mangaupdates.com/v1/series/search",
            json={"search": search_title, "perpage": 1},
            timeout=8,
        )
        if r.status_code != 200:
            return None
        res = r.json().get("results") or []
        if not res:
            return None
        rec = res[0].get("record") or {}
        if not _is_plausible_title_match(search_title, rec.get("title"), None):
            return None
        desc = re.sub(r"<[^>]+>", " ", str(rec.get("description") or ""))
        desc = re.sub(r"\s+", " ", desc).strip()
        return desc or None
    except Exception as exc:
        logger.debug("MangaUpdates synopsis lookup failed for %s: %s", search_title, exc)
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
    """Merge incoming work_info fields without overwriting existing non-null scores/descriptions."""
    preserve_existing = {"mal_score", "anilist_score", "imdb_score", "score", "description", "description_ar", "imdb_url"}
    score_fields = {"mal_score", "anilist_score", "imdb_score", "score"}
    for k, v in incoming.items():
        if v in (None, "", []):
            continue
        if k in score_fields and (not isinstance(v, (int, float)) or v <= 0):
            continue
        if k in preserve_existing and target.get(k) not in (None, "", [], 0, 0.0):
            continue
        target[k] = v


def _enrich_all_ratings(
    wi: dict[str, Any],
    category: str,
    omdb_cache: dict[str, dict[str, Any]],
    *,
    media_type: str | None = None,
    anilist_tried: bool = False,
    jikan_tried: bool = False,
) -> tuple[bool, str | None]:
    """Populate anilist_score, mal_score, and imdb_score together without overwriting >0 scores."""
    omdb_dirty = False
    jikan_status: str | None = None
    wi_type = _infer_media_kind(category, wi.get("format"), wi.get("anilist_url") or wi.get("mal_url"), media_type)

    if not anilist_tried and wi.get("anilist_score") in (None, 0, 0.0) and (wi.get("anilist_id") or wi.get("mal_id")):
        al_meta = fetch_anilist_metadata(
            "",
            category=category,
            anilist_id=wi.get("anilist_id"),
            mal_id=None if wi.get("anilist_id") else wi.get("mal_id"),
            media_type=wi_type.upper(),
        )
        if al_meta and isinstance(al_meta.get("work_info"), dict):
            _merge_work_info_non_destructive(wi, al_meta["work_info"])

    if wi.get("mal_score") in (None, 0, 0.0):
        jikan_title = wi.get("title_en") or wi.get("title_romaji") or ""
        if not jikan_tried and (wi.get("mal_id") or jikan_title):
            jk_meta = fetch_jikan_metadata(
                jikan_title,
                category=category,
                mal_id=wi.get("mal_id"),
                media_type=wi_type,
                canonical_title=jikan_title or None,
            )
            if jk_meta and isinstance(jk_meta.get("work_info"), dict):
                jikan_status = jk_meta["work_info"].get("status")
                _merge_work_info_non_destructive(wi, jk_meta["work_info"])
        if wi.get("mal_id") and wi.get("mal_score") in (None, 0, 0.0):
            shiki = fetch_shikimori_score(int(wi["mal_id"]), media_kind=wi_type)
            if shiki:
                _merge_work_info_non_destructive(wi, shiki)

    omdb_title = wi.get("title_en") or wi.get("title_romaji")
    if omdb_title and wi.get("imdb_score") in (None, 0, 0.0):
        before_len = len(omdb_cache)
        omdb_res = fetch_omdb_rating(omdb_title, cache=omdb_cache)
        if len(omdb_cache) != before_len:
            omdb_dirty = True
        if omdb_res:
            _merge_work_info_non_destructive(wi, omdb_res)

    return omdb_dirty, jikan_status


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
    placeholders = {str(v).strip().lower() for v in CATEGORY_PLACEHOLDERS.values() if v}
    return (not is_valid_image_url(lowered)) or lowered in placeholders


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
        if _works_db is not None:
            _works_db.save_db()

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
            retry_omdb_dirty, retry_jk_status = _enrich_all_ratings(wi, cat, omdb_cache, media_type=m_kind)
            if retry_omdb_dirty:
                omdb_dirty = True
            verify_work_metadata(
                wi,
                (target_item.get("title_original") or target_item.get("title") or title_q) if target_item else title_q,
                summary=(target_item.get("summary_original") or target_item.get("summary") or "") if target_item else "",
                jikan_status=retry_jk_status,
                direct_id_match=bool(al_id or mal_id),
            )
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

        title_candidates = extract_series_title_candidates(title, summary)
        if re.search(r"\s(?:\+|&|\band\b|/|;|,|\|)\s", title, re.I) and len(title_candidates) > 1:
            item.setdefault("work_info", None)
            continue
        search_key = (
            canonical_title.strip()
            if isinstance(canonical_title, str) and canonical_title.strip()
            else extract_series_title(title, summary)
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

            meta = None
            anilist_cache_status = "none"
            if _works_db is not None:
                _ep = media_type.lower() if media_type and media_type.lower() in ("anime", "manga") else ("manga" if category in ("manga", "manhwa", "novel") else "anime")
                if mal_id:
                    meta = _works_db.get_by_id(_ep, mal_id)
                if meta is None and not anilist_id and not mal_id:
                    meta = _works_db.match_title_in_text(_ep, search_key or title)
                if meta is None and search_key:
                    anilist_cache_endpoint = (
                        "anilist-id:" + str(anilist_id or mal_id)
                        if (anilist_id or mal_id) else "anilist:" + _ep
                    )
                    anilist_cache_status, anilist_cached = _works_db.get_by_title(anilist_cache_endpoint, search_key)
                    if anilist_cache_status == "hit":
                        meta = anilist_cached
                if meta is not None:
                    print(f"[WORKS_DB] EARLY HIT {_ep}:{search_key or mal_id}", flush=True)
            if meta is None and anilist_cache_status != "miss":
                meta = fetch_anilist_metadata(
                    title,
                    category=category,
                    anilist_id=anilist_id,
                    mal_id=mal_id,
                    media_type=media_type,
                    canonical_title=search_key,
                    summary=summary,
                )
                if _works_db is not None and search_key:
                    cache_endpoint = (
                        "anilist-id:" + str(anilist_id or mal_id)
                        if (anilist_id or mal_id) else "anilist:" + _ep
                    )
                    if meta and isinstance(meta.get("work_info"), dict):
                        _works_db.put_work(cache_endpoint, meta, search_title=search_key)
                    else:
                        _works_db.put_miss(cache_endpoint, search_key)
            mal_tried = False
            if not meta:
                mal_tried = True
                meta = fetch_mal_metadata(
                    title, category=category, mal_id=mal_id,
                    media_type=media_type,
                    canonical_title=search_key if isinstance(search_key, str) else None,
                )
            jikan_tried = False
            if not meta or not meta.get("image"):
                jikan_tried = True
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
            if meta and meta.get("work_info") and not (meta["work_info"].get("description") or "").strip():
                _fb_title = (search_key or title).strip()
                _fb_desc = _fetch_kitsu_synopsis(
                    _fb_title,
                    endpoint="manga" if category in ("manga", "manhwa", "novel") else "anime",
                )
                if not _fb_desc and category in ("manga", "manhwa", "novel"):
                    _fb_desc = _fetch_mangaupdates_synopsis(_fb_title)
                if _fb_desc:
                    meta["work_info"]["description"] = _fb_desc
                    logger.info("Fallback synopsis hit for %s", _fb_title)
            if meta and meta.get("work_info"):
                wi = meta["work_info"]
                enrich_omdb_dirty, jk_status = _enrich_all_ratings(wi, category, omdb_cache, media_type=media_type, anilist_tried=True, jikan_tried=jikan_tried)
                if enrich_omdb_dirty:
                    omdb_dirty = True
                verify_work_metadata(
                    wi,
                    title,
                    summary=summary,
                    media_raw=meta.get("_media_raw"),
                    jikan_status=jk_status,
                    direct_id_match=bool(anilist_id or mal_id),
                )
                if wi.get("match_confidence", 0) < 0.6:
                    meta = dict(meta)
                    meta["work_info"] = None
                    meta["image"] = None
                    meta["genres"] = []
                    if _works_db is not None and search_key:
                        failed_cache_endpoint = (
                            "anilist-id:" + str(anilist_id or mal_id)
                            if (anilist_id or mal_id) else "anilist:" + _ep
                        )
                        _works_db.put_miss(failed_cache_endpoint, search_key)
                if _update_pending_retry(metadata_cache, wi, category, omdb_cache, title):
                    meta_dirty = True

            mem_cache[cache_key] = meta
            lookups_remaining -= 1
            time.sleep(0.35)

        if meta:
            item["work_info"] = meta.get("work_info")
            wi_demos = (meta.get("work_info") or {}).get("demographics") if isinstance(meta.get("work_info"), dict) else None
            demos = extract_demographics(title, summary, raw_demographics=wi_demos)
            if demos:
                item["demographics"] = demos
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


def _is_safe_http_url(url: str) -> bool:
    """Allow only absolute http/https URLs with a non-empty host."""
    from urllib.parse import urlparse
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


def parse_rss_content(
    content: bytes,
    source_name: str,
    category: str = "anime",
) -> list[dict[str, Any]]:
    articles: list[dict[str, Any]] = []
    parsed = feedparser.parse(content)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"Malformed RSS feed: {parsed.bozo_exception}")

    quarantined_counts: dict[str, int] = {}
    for entry in parsed.entries:
        url = (entry.get("link") or "").strip()
        title_original = clean_text(entry.get("title") or "")
        if not url or not title_original or not _is_safe_http_url(url):
            continue
        url = canonicalize_url(url)

        raw_summary = entry.get("summary") or ""
        summary_original = clean_summary(raw_summary)
        if _is_generic_or_missing_summary(summary_original, title_original):
            encoded_val = ""
            if entry.get("content"):
                first_content = entry["content"][0]
                if isinstance(first_content, dict):
                    encoded_val = first_content.get("value") or ""
            elif entry.get("content_encoded"):
                encoded_val = entry.get("content_encoded") or ""
            if encoded_val:
                encoded_clean = clean_summary(encoded_val)
                if encoded_clean and not _is_generic_or_missing_summary(encoded_clean, title_original):
                    raw_summary = encoded_val
                    summary_original = encoded_clean

        entry_tags = entry.get("tags", [])
        tag_names = [
            t.get("term") if isinstance(t, dict) else str(t)
            for t in entry_tags
        ]
        tag_names = [str(t) for t in tag_names if t]

        meta = source_meta(source_name)
        meta["reddit"] = bool(meta.get("reddit") or "community feed" in source_name.lower() or "light novel releases" in source_name.lower())
        link_values = []
        for link_item in entry.get("links") or []:
            if isinstance(link_item, dict) and link_item.get("href"):
                link_values.append(str(link_item["href"]))
        relevance_article = {
            "title_original": title_original, "summary_original": summary_original,
            "source": source_name, "url": url, "tags": tag_names, "links": link_values,
            "lang": meta.get("lang", "en"),
        }
        allowed, content_kind, relevance_reason = evaluate_relevance(relevance_article, source_meta=meta)
        if not allowed:
            quarantined_counts[relevance_reason] = quarantined_counts.get(relevance_reason, 0) + 1
            logger.debug("Quarantined item from %s: %s", source_name, relevance_reason)
            continue

        published_epoch, published_at = parse_to_utc_epoch(
            entry.get("published") or entry.get("updated"),
            entry.get("published_parsed") or entry.get("updated_parsed"),
        )
        if published_epoch <= 0 or not published_at:
            continue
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
            "priority": int(meta.get("priority", 50)),
            "lang": meta.get("lang", "en"),
            "content_kind": content_kind,
            "monitor_only": bool(meta.get("monitor_only")),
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
    if quarantined_counts:
        summary = ", ".join(f"{reason}={count}" for reason, count in sorted(quarantined_counts.items()))
        logger.info(
            "Quarantined %d item(s) from %s (%s)",
            sum(quarantined_counts.values()),
            source_name,
            summary,
        )
    return articles


def fetch_rss_with_timeout(
    session: requests.Session,
    feed_url: str,
    source_name: str,
    category: str = "anime",
    timeout: int = REQUEST_TIMEOUT,
) -> list[dict[str, Any]]:
    response = None
    try:
        req_headers = dict(HEADERS)
        if "reddit.com" in feed_url.lower():
            req_headers["User-Agent"] = "anime-news-hub/2.0 (by /u/otakunews_aggregator)"
        response, final_url = _request_with_safe_redirects(
            session,
            feed_url,
            headers=req_headers,
            timeout=timeout,
            max_redirects=MAX_HTTP_REDIRECTS,
        )
        if response is None:
            logger.warning("Rejected unsafe URL or redirect chain for %s", source_name)
            return []
        response.raise_for_status()
        content = _read_limited_response(response, MAX_RSS_RESPONSE_BYTES)
        if not _is_safe_rss_xml(content):
            logger.warning("Rejected RSS XML containing DTD/entity declarations from %s", source_name)
            return []
        return parse_rss_content(content, source_name, category=category)
    except requests.Timeout:
        logger.warning("Timeout fetching %s from %s after %ds", source_name, feed_url, timeout)
        return []
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Request error for %s (%s): %s", source_name, feed_url, exc)
        return []
    finally:
        if response is not None:
            response.close()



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
    started_at = time.monotonic()
    def elapsed_ms() -> int:
        return int((time.monotonic() - started_at) * 1000)
    with _build_session() as session:
        primary_error = ""
        primary_status = "failed"
        try:
            articles = _parse_rss_url(session, feed_url, source_name, category)
            if articles:
                _record_source_health(source_name, "ok", len(articles), "primary", elapsed_ms())
                logger.info("Source [%s]: fetched %d items", source_name, len(articles))
                return articles
            primary_status = "empty"
            primary_error = "Feed returned 0 valid entries"
        except Exception as exc:
            primary_status = "failed"
            primary_error = f"{type(exc).__name__}: {exc}"
            logger.warning("Primary feed failed for %s (%s): %s", source_name, feed_url, exc)

        if fallback_url:
            try:
                articles = _parse_rss_url(session, fallback_url, source_name, category)
                if articles:
                    _record_source_health(source_name, "fallback_ok", len(articles), primary_error, elapsed_ms())
                    logger.info("Source [%s] (fallback): fetched %d items", source_name, len(articles))
                    return articles
                _record_source_health(source_name, "empty", 0, f"Primary: {primary_error}; fallback returned 0 valid entries", elapsed_ms())
                logger.warning("Fallback returned 0 valid entries for %s (%s)", source_name, fallback_url)
            except Exception as fb_exc:
                detail = f"Primary: {primary_error}; fallback: {type(fb_exc).__name__}: {fb_exc}"
                _record_source_health(source_name, "failed", 0, detail, elapsed_ms())
                logger.warning("Fallback failed for %s (%s): %s", source_name, fallback_url, fb_exc)
        else:
            _record_source_health(source_name, primary_status, 0, primary_error, elapsed_ms())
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
                verify_work_metadata(work_info, full_title, media_raw=media, direct_id_match=True)
                articles.append({
                    "id": compute_article_id(site_url),
                    "url": site_url,
                    "source": source_label,
                    "category": category,
                    "published_at": now_iso,
                    "published_epoch": now_epoch,
                    "image_candidate": next((u for u in ((media.get("bannerImage") or "").strip(), f"https://i.ytimg.com/vi/{youtube_id}/hqdefault.jpg" if youtube_id else None, img_url) if u and is_valid_image_url(u)), None),
                    "title_original": full_title,
                    "summary_original": f"{prefix}: {title} has been added to AniList. Check the official work card below for details and synopsis.",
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
        _record_source_health("AniList GraphQL", "ok" if articles else "empty", len(articles))
    except Exception as exc:
        _record_source_health("AniList GraphQL", "failed", 0, f"{type(exc).__name__}: {exc}")
        logger.error("Failed to fetch AniList announcements: %s", exc)
    return articles


_REPO_DISCOVERED_FEEDS_CACHE_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "cache" / "discovered_feeds.json"
).resolve()
DISCOVERED_FEEDS_CACHE_PATH = _REPO_DISCOVERED_FEEDS_CACHE_PATH
DISCOVERED_FEED_FOUND_TTL_SECONDS = 7 * 86400
DISCOVERED_FEED_FAILED_TTL_SECONDS = 24 * 3600
_DISCOVERED_FEEDS_LOCK = threading.Lock()

DEFAULT_MAX_PER_SOURCE = 25
HIGH_VOLUME_SOURCE_CAPS: dict[str, int] = {
    "pr times": 15,
    "oricon news": 15,
    "mantanweb": 15,
}
DEFAULT_CATEGORY_FLOORS: dict[str, int] = {
    "manhwa": 20,
    "donghua": 20,
    "light_novel": 15,
    "novel": 15,
}


def load_discovered_feeds_cache(path: Path | None = None) -> dict[str, Any]:
    """Load the non-public discovered-feed manifest safely; corrupt files reset cleanly."""
    target = path or DISCOVERED_FEEDS_CACHE_PATH
    empty = {"version": 1, "sources": {}}
    if not target.exists():
        return empty
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(loaded, dict) and isinstance(loaded.get("sources"), dict):
            return {
                "version": int(loaded.get("version") or 1),
                "sources": {
                    str(k): v for k, v in loaded["sources"].items() if isinstance(v, dict)
                },
            }
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
        logger.warning("Discovered feeds cache at %s is corrupt; resetting cleanly", target)
    return empty


def save_discovered_feeds_cache(cache: dict[str, Any], path: Path | None = None) -> None:
    """Persist the discovered-feed manifest atomically outside public/.

    Never persist negative ``no_feed_discovered`` entries into the git-tracked
    repository manifest so scheduled runs cannot re-dirty CI.
    """
    target = path or DISCOVERED_FEEDS_CACHE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    raw_sources = cache.get("sources") if isinstance(cache.get("sources"), dict) else {}
    try:
        is_repo_manifest = target.resolve() == _REPO_DISCOVERED_FEEDS_CACHE_PATH
    except OSError:
        is_repo_manifest = False
    sources = (
        {k: v for k, v in raw_sources.items() if isinstance(v, dict) and v.get("status") == "found"}
        if is_repo_manifest
        else raw_sources
    )
    payload = {
        "version": 1,
        "sources": sources,
    }
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _is_google_news_url(url: str) -> bool:
    try:
        host = (urlparse(str(url or "")).hostname or "").lower()
    except ValueError:
        return False
    return host == "news.google.com" or host.endswith(".news.google.com")


# Live-verified official XML/API endpoints for sources whose HTML omits <link rel="alternate">.
VERIFIED_FALLBACK_FEEDS: dict[str, str] = {
    "LN-News": "https://ln-news.com/feed",
    "Anime! Anime!": "https://animeanime.jp/rss20/index.rdf",
    "PR Times": "https://prtimes.jp/index.rdf",
    "Kodansha": "https://kodansha.us/feed/",
    "My Donghua Review": "https://mydonghuareview.com/feed/",
    "ChapterBrief": "https://www.chapterbrief.net/rss.xml",
    "Yu Alexius": "https://yualexius.com/feed",
    "IGN Middle East": "https://me.ign.com/ar/anime-2.xml",
    "ANN - K-Comics": "https://www.animenewsnetwork.com/views/rss.xml?topic=korean",
    "Anime Corner - Donghua": "https://animecorner.me/category/news/donghua-news/feed/",
}
MANGAUPDATES_API_URL = "https://api.mangaupdates.com/v1/series/search"
TARGETED_LIST_SOURCES: dict[str, str] = {
    "Yen Press": "https://yenpress.com/news",
    "Ize Press": "https://yenpress.com/imprint/ize",
    "NovelBrief": "https://novelbrief.com/blog/category/news",
}


def _discover_alternate_feed(
    source: dict[str, Any],
    *,
    cache_path: Path | None = None,
    found_ttl_seconds: int = DISCOVERED_FEED_FOUND_TTL_SECONDS,
    failed_ttl_seconds: int = DISCOVERED_FEED_FAILED_TTL_SECONDS,
    force_refresh: bool = False,
) -> str | None:
    """Discover declared RSS/Atom/RDF alternates (with locale fallback) + TTL manifest cache."""
    root = str(source.get("url") or "").strip()
    if not root:
        return None
    name = str(source.get("name") or root).strip()
    target_cache = cache_path or DISCOVERED_FEEDS_CACHE_PATH
    now = int(time.time())

    if not force_refresh:
        with _DISCOVERED_FEEDS_LOCK:
            cache = load_discovered_feeds_cache(target_cache)
            entry = cache["sources"].get(name)
            if isinstance(entry, dict) and str(entry.get("source_url") or "").strip() == root:
                try:
                    expires_at = int(entry.get("expires_at") or 0)
                except (TypeError, ValueError, OverflowError):
                    expires_at = 0
                if expires_at > now:
                    status = str(entry.get("status") or "")
                    cached_feed = str(entry.get("feed_url") or "").strip()
                    if status == "found" and cached_feed and _is_safe_http_url(cached_feed):
                        return cached_feed
                    if status == "no_feed_discovered":
                        return None

    discovered: str | None = None
    response = None
    deadline = time.monotonic() + 10.0
    try:
        with _build_session(max_retries=0) as session:
            response, final_url = _request_with_safe_redirects(
                session, root, headers=HEADERS, timeout=(3.0, 4.5), max_redirects=3, deadline=deadline
            )
            if response is not None and response.status_code < 400:
                body = _read_html_head(response, HTML_HEAD_DISCOVERY_MAX_BYTES)
                response.close()
                response = None
                soup = BeautifulSoup(body, "html.parser")
                candidates: list[str] = []
                for link in soup.find_all("link"):
                    rel = link.get("rel") or []
                    rel_values = [str(x).lower() for x in (rel if isinstance(rel, list) else [rel])]
                    mime = str(link.get("type") or "").lower()
                    href = str(link.get("href") or "").strip()
                    if "alternate" not in rel_values or not href:
                        continue
                    if mime not in ("application/rss+xml", "application/atom+xml", "application/xml", "text/xml"):
                        continue
                    for cand in _candidate_feed_urls(final_url, href):
                        if cand not in candidates:
                            candidates.append(cand)
                if len(candidates) == 1:
                    discovered = candidates[0]
                elif candidates:
                    # Multiple candidates (e.g. root-relative href missing /ar/ locale): pick first HTTP 200 XML.
                    for cand in candidates:
                        check_resp = None
                        try:
                            check_resp, _ = _request_with_safe_redirects(
                                session, cand, headers=HEADERS, timeout=(2.5, 3.5), max_redirects=3, deadline=deadline
                            )
                            if check_resp is not None and check_resp.status_code < 400:
                                discovered = cand
                                break
                        except Exception:
                            continue
                        finally:
                            if check_resp is not None:
                                check_resp.close()
                    if not discovered:
                        discovered = candidates[0]
    except Exception as exc:
        logger.info("RSS discovery failed for %s: %s", name, type(exc).__name__)
    finally:
        if response is not None:
            response.close()

    if not discovered and name in VERIFIED_FALLBACK_FEEDS:
        discovered = VERIFIED_FALLBACK_FEEDS[name]

    with _DISCOVERED_FEEDS_LOCK:
        cache = load_discovered_feeds_cache(target_cache)
        if discovered:
            cache["sources"][name] = {
                "source_url": root,
                "status": "found",
                "feed_url": discovered,
                "checked_at": now,
                "expires_at": now + max(1, int(found_ttl_seconds)),
                "manual_selector_verification": False,
            }
        else:
            cache["sources"][name] = {
                "source_url": root,
                "status": "no_feed_discovered",
                "feed_url": None,
                "checked_at": now,
                "expires_at": now + max(1, int(failed_ttl_seconds)),
                "manual_selector_verification": True,
            }
        save_discovered_feeds_cache(cache, target_cache)

    return discovered


def parse_yen_press_list(html_bytes: bytes, source_name: str, base_url: str, category: str = "manga") -> list[dict[str, Any]]:
    """Targeted lightweight list-page parser for Yen Press / Ize Press (no full-article fetches)."""
    soup = BeautifulSoup(html_bytes, "html.parser")
    cards = soup.select(".feat-news-inner-txt, .news-list-txt")
    if not cards:
        logger.info("Source [%s]: layout_changed (0 Yen/Ize cards matched)", source_name)
        return []
    meta = source_meta(source_name, base_url)
    items: list[dict[str, Any]] = []
    for card in cards[:20]:
        title_el = card.select_one("h3, h2")
        link_el = card.select_one('a[href*="/news/"], a[href*="/titles/"]') or card.find_parent("a", href=True)
        if not title_el or not link_el or not link_el.get("href"):
            continue
        href = urljoin(base_url, str(link_el["href"]).strip())
        if not _is_safe_http_url(href):
            continue
        title = clean_text(title_el.get_text(" ", strip=True))
        if not title:
            continue
        date_text = ""
        summary = ""
        for p in card.select("p"):
            txt = clean_text(p.get_text(" ", strip=True))
            if txt.lower().startswith("posted ") and not date_text:
                m = re.search(r"posted\s+([A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})", txt, re.I)
                date_text = m.group(1) if m else ""
            elif txt and len(txt) > len(summary) and not txt.lower().startswith("posted "):
                summary = clean_summary(txt)
        epoch, pub_iso = parse_to_utc_epoch(date_text)
        if epoch <= 0 or not pub_iso:
            continue
        img_el = card.find_parent().select_one("img[src]") if card.find_parent() else None
        img_url = urljoin(base_url, str(img_el["src"]).strip()) if img_el and img_el.get("src") else None
        if img_url and not is_valid_image_url(img_url):
            img_url = None
        canon = canonicalize_url(href)
        items.append({
            "id": compute_article_id(canon),
            "url": canon,
            "source": source_name,
            "priority": int(meta.get("priority", 50)),
            "lang": meta.get("lang", "en"),
            "content_kind": meta.get("content_kind", "news"),
            "monitor_only": bool(meta.get("monitor_only")),
            "category": classify_article(title, summary, default_category=category, source=source_name),
            "published_at": pub_iso,
            "published_epoch": epoch,
            "image_candidate": img_url,
            "title_original": title,
            "summary_original": summary,
            "youtube_id": None,
            "genres": extract_genres(title, summary, category=category),
            "score": None,
            "isNSFW": detect_nsfw(title, summary),
        })
    return filter_and_bound_feed_articles(items)


def parse_novelbrief_list(html_bytes: bytes, source_name: str = "NovelBrief", base_url: str = "https://novelbrief.com/blog/category/news") -> list[dict[str, Any]]:
    """Targeted lightweight list-page parser for NovelBrief (no full-article fetches)."""
    soup = BeautifulSoup(html_bytes, "html.parser")
    cards = soup.select("article.nb3-row")
    if not cards:
        logger.info("Source [%s]: layout_changed (0 article.nb3-row cards matched)", source_name)
        return []
    meta = source_meta(source_name, base_url)
    items: list[dict[str, Any]] = []
    for card in cards[:20]:
        link_el = card.select_one('a[href^="/blog/"]')
        if not link_el or not link_el.get("href"):
            continue
        href = urljoin(base_url, str(link_el["href"]).strip())
        if not _is_safe_http_url(href):
            continue
        title = clean_text(str(link_el.get("aria-label") or ""))
        if not title:
            heading = card.select_one("h2, h3")
            title = clean_text(heading.get_text(" ", strip=True)) if heading else ""
        if not title:
            continue
        time_el = card.select_one("time[datetime]")
        raw_date = str(time_el.get("datetime") or time_el.get_text(" ", strip=True)) if time_el else ""
        epoch, pub_iso = parse_to_utc_epoch(raw_date)
        if epoch <= 0 or not pub_iso:
            continue
        p_el = card.select_one("p")
        summary = clean_summary(p_el.get_text(" ", strip=True)) if p_el else ""
        img_el = card.select_one("img[src]")
        img_url = urljoin(base_url, str(img_el["src"]).strip()) if img_el and img_el.get("src") else None
        if img_url and not is_valid_image_url(img_url):
            img_url = None
        canon = canonicalize_url(href)
        items.append({
            "id": compute_article_id(canon),
            "url": canon,
            "source": source_name,
            "priority": int(meta.get("priority", 75)),
            "lang": meta.get("lang", "en"),
            "content_kind": meta.get("content_kind", "news"),
            "monitor_only": False,
            "category": classify_article(title, summary, default_category="novel", source=source_name),
            "published_at": pub_iso,
            "published_epoch": epoch,
            "image_candidate": img_url,
            "title_original": title,
            "summary_original": summary,
            "youtube_id": None,
            "genres": extract_genres(title, summary, category="novel"),
            "score": None,
            "isNSFW": detect_nsfw(title, summary),
        })
    return filter_and_bound_feed_articles(items, max_age_seconds=SLOW_CADENCE_RECENCY_SECONDS)


def _fetch_mangaupdates_api(source: dict[str, Any]) -> list[dict[str, Any]]:
    """Fetch recent tracker additions from MangaUpdates official public API v1."""
    name = str(source.get("name") or "MangaUpdates")
    started = time.monotonic()
    items: list[dict[str, Any]] = []
    try:
        with _build_session(max_retries=0) as session:
            resp = session.post(
                MANGAUPDATES_API_URL,
                json={"perpage": 15, "page": 1, "orderby": "date_added"},
                headers={"User-Agent": "anime-news-hub/2.0 (tracker-sync)"},
                timeout=(3.5, 5.5),
            )
            try:
                if resp.status_code >= 400:
                    _record_source_health(name, "failed", 0, f"api_http_{resp.status_code}", int((time.monotonic() - started) * 1000))
                    return []
                payload = resp.json()
            finally:
                resp.close()
        for row in (payload.get("results") or [])[:15]:
            rec = row.get("record") if isinstance(row, dict) else None
            if not isinstance(rec, dict):
                continue
            url = str(rec.get("url") or "").strip()
            title = clean_text(str(rec.get("title") or ""))
            if not url or not title or not _is_safe_http_url(url):
                continue
            canon = canonicalize_url(url)
            lu = rec.get("last_updated") if isinstance(rec.get("last_updated"), dict) else {}
            epoch, pub_iso = parse_to_utc_epoch(lu.get("as_rfc3339"))
            if epoch <= 0 or not pub_iso:
                continue
            summary = clean_summary(str(rec.get("description") or ""))
            img_obj = rec.get("image") if isinstance(rec.get("image"), dict) else {}
            img_url = None
            img_u = img_obj.get("url") if isinstance(img_obj.get("url"), dict) else {}
            cand = str(img_u.get("original") or img_u.get("thumb") or "").strip()
            if cand and is_valid_image_url(cand):
                img_url = cand
            rec_type = str(rec.get("type") or "").lower()
            cat = "manhwa" if "manhwa" in rec_type or "korean" in rec_type else "manga"
            items.append({
                "id": compute_article_id(canon),
                "url": canon,
                "source": name,
                "priority": int(source.get("priority", 55)),
                "lang": source.get("lang", "en"),
                "content_kind": "tracker",
                "monitor_only": False,
                "category": cat,
                "published_at": pub_iso,
                "published_epoch": epoch,
                "image_candidate": img_url,
                "title_original": title,
                "summary_original": summary,
                "youtube_id": None,
                "genres": [],
                "score": rec.get("bayesian_rating"),
                "isNSFW": detect_nsfw(title, summary),
            })
        items = filter_and_bound_feed_articles(items)
        _record_source_health(name, "ok" if items else "empty", len(items), "api_v1", int((time.monotonic() - started) * 1000))
    except Exception as exc:
        _record_source_health(name, "failed", 0, f"api_err:{type(exc).__name__}", int((time.monotonic() - started) * 1000))
    return items


def _fetch_targeted_list_source(source: dict[str, Any]) -> list[dict[str, Any]]:
    name = str(source.get("name") or "")
    url = TARGETED_LIST_SOURCES.get(name) or str(source.get("url") or "")
    category = next(iter(source.get("categories") or ["manga"]), "manga")
    started = time.monotonic()
    response = None
    try:
        with _build_session(max_retries=0) as session:
            response, final_url = _request_with_safe_redirects(
                session, url, headers=HEADERS, timeout=(3.5, 5.5), max_redirects=3, deadline=started + 10.0
            )
            if response is None or response.status_code >= 400:
                status_code = response.status_code if response is not None else "blocked"
                _record_source_health(name, "failed", 0, f"list_http_{status_code}", int((time.monotonic() - started) * 1000))
                return []
            body = _read_limited_response(response, 512 * 1024)
        if name in ("Yen Press", "Ize Press"):
            items = parse_yen_press_list(body, name, final_url, category=category)
        elif name == "NovelBrief":
            items = parse_novelbrief_list(body, name, final_url)
        else:
            items = []
        _record_source_health(name, "ok" if items else "layout_changed", len(items), "targeted_list", int((time.monotonic() - started) * 1000))
        return items
    except Exception as exc:
        _record_source_health(name, "failed", 0, f"list_err:{type(exc).__name__}", int((time.monotonic() - started) * 1000))
        return []
    finally:
        if response is not None:
            response.close()


def _fetch_discovered_source(source: dict[str, Any]) -> list[dict[str, Any]]:
    name = str(source.get("name") or "Unknown source")
    if name == "MangaUpdates":
        return _fetch_mangaupdates_api(source)
    if name in TARGETED_LIST_SOURCES:
        return _fetch_targeted_list_source(source)
    feed_url = _discover_alternate_feed(source)
    if not feed_url:
        _record_source_health(name, "no_feed_discovered", 0, "No declared RSS/Atom alternate; generic list scraping disabled")
        return []
    category = next(iter(source.get("categories") or ["anime"]), "anime")
    items = fetch_rss_source(feed_url, name, None, category)
    if name == "Anime Corner - Donghua" and items:
        raw_count = len(items)
        items = [
            it for it in items
            if any(
                kw in f"{it.get('title_original', '')} {it.get('summary_original', '')}".lower()
                for kw in DONGHUA_KEYWORDS
            )
        ]
        if not items:
            _record_source_health(name, "empty", 0, f"Filtered {raw_count} feed items; 0 matched Donghua keywords")
        else:
            _record_source_health(name, "ok", len(items), f"Matched {len(items)}/{raw_count} Donghua items")
    items = filter_and_bound_feed_articles(items)
    for item in items:
        item["priority"] = int(source.get("priority", item.get("priority", 50)))
        item["lang"] = source.get("lang", item.get("lang", "en"))
        item["content_kind"] = source.get("content_kind", item.get("content_kind", "news"))
        item["monitor_only"] = bool(source.get("monitor_only"))
    return items


def decode_google_news_candidates(articles: list[dict[str, Any]], max_items: int = 12) -> int:
    """Optional bounded Google News redirect decoder; failures preserve the original RSS URL."""
    pending = [
        article for article in articles
        if isinstance(article, dict)
        and re.search(r"^https?://news\.google\.com/rss/articles/", str(article.get("url") or ""), re.I)
        and not article.get("resolved_url")
    ][:max(0, min(24, int(max_items)))]
    if not pending:
        return 0
    try:
        from googlenewsdecoder import new_decoderv1
    except Exception:
        return 0
    decoded_count = 0
    for article in pending:
        try:
            result = new_decoderv1(str(article.get("url") or ""), interval=0.1)
            decoded = None
            if isinstance(result, dict) and result.get("status"):
                decoded = result.get("decoded_url") or result.get("url")
            elif isinstance(result, str):
                decoded = result
            if decoded and _is_safe_http_url(str(decoded)):
                article["resolved_url"] = canonicalize_url(str(decoded))
                decoded_count += 1
        except Exception as exc:
            logger.debug("Google News redirect decode skipped: %s", type(exc).__name__)
    return decoded_count


def fetch_all_feeds_concurrently() -> list[dict[str, Any]]:
    raw_candidates: list[dict[str, Any]] = []
    source_counts: dict[str, int] = {}
    ok_sources: list[str] = []
    fallback_sources: list[str] = []
    empty_sources: list[str] = []
    failed_sources: list[str] = []
    with _SOURCE_HEALTH_LOCK:
        _SOURCE_HEALTH.clear()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {}
        seen_urls: set[str] = set()
        scheduled_names: set[str] = set()
        for feed_url, source_name, fallback_url, category in RSS_SOURCES:
            low = source_name.lower()
            if "tapas" in low or "manhwa community feed" in low or "light novel releases" in low or "donghua community feed" in low:
                _record_source_health(source_name, "disabled_by_registry", 0, "Excluded by ranked source registry policy")
                continue
            meta = source_meta(source_name, feed_url)
            if not meta.get("enabled", True) or meta.get("fetch_mode") == "legacy":
                _record_source_health(source_name, "disabled_unranked_source", 0, "Not in the approved ranked source registry or awaiting manual URL verification")
                continue
            normalized_url = canonicalize_url(feed_url)
            canon_name = canonical_source_name(source_name).lower()
            meta_name = str(meta.get("name") or canon_name).strip().lower()
            meta_rss = canonicalize_url(str(meta.get("rss_url") or ""))
            # Prefer verified direct RSS URLs over inconsistent legacy Google News search mirrors.
            if (
                meta.get("fetch_mode") == "verified_rss"
                and meta_rss
                and not _is_google_news_url(meta_rss)
                and _is_google_news_url(normalized_url)
            ):
                _record_source_health(
                    source_name,
                    "legacy_google_news_skipped",
                    0,
                    f"Skipped Google News mirror in favor of verified RSS for {meta.get('name') or source_name}",
                )
                continue
            if (
                low in scheduled_names
                or canon_name in scheduled_names
                or meta_name in scheduled_names
                or normalized_url in seen_urls
            ):
                _record_source_health(
                    source_name,
                    "duplicate_skipped",
                    0,
                    f"Already scheduled via {meta.get('name') or source_name}",
                )
                continue
            seen_urls.add(normalized_url)
            scheduled_names.update({low, canon_name, meta_name})
            future = executor.submit(fetch_rss_source, feed_url, source_name, fallback_url, category)
            futures[future] = source_name

        for source in enabled_verified_sources():
            name = source["name"]
            url = source["rss_url"]
            low = name.lower()
            canon_name = canonical_source_name(name).lower()
            normalized_url = canonicalize_url(url)
            if low in scheduled_names or canon_name in scheduled_names or normalized_url in seen_urls:
                _record_source_health(name, "duplicate_skipped", 0, "Already scheduled by alias or URL")
                continue
            seen_urls.add(normalized_url)
            scheduled_names.update({low, canon_name})
            future = executor.submit(fetch_rss_source, url, name, None, next(iter(source.get("categories") or ["anime"])))
            futures[future] = name

        for source in enabled_discovery_sources():
            name = source["name"]
            low = name.lower()
            canon_name = canonical_source_name(name).lower()
            normalized_url = canonicalize_url(str(source.get("url") or ""))
            if (
                low in scheduled_names
                or canon_name in scheduled_names
                or (normalized_url and normalized_url in seen_urls)
            ):
                _record_source_health(name, "duplicate_skipped", 0, "Already scheduled by alias or URL")
                continue
            if normalized_url:
                seen_urls.add(normalized_url)
            scheduled_names.update({low, canon_name})
            future = executor.submit(_fetch_discovered_source, source)
            futures[future] = name

        future = executor.submit(fetch_anilist_announcements)
        futures[future] = "AniList GraphQL"

        for future in as_completed(futures):
            source_name = futures[future]
            try:
                result = future.result(timeout=REQUEST_TIMEOUT * 3)
                health = _SOURCE_HEALTH.get(source_name, {})
                status = health.get("status", "ok" if result else "empty")
                if any(item.get("monitor_only") for item in result):
                    monitor_count = sum(1 for item in result if item.get("monitor_only"))
                    logger.info("Monitor-only source %s observed %d items (not published)", source_name, monitor_count)
                    result = [item for item in result if not item.get("monitor_only")]
                raw_candidates.extend(result)
                if result:
                    ok_sources.append(f"{source_name}({len(result)})")
                    if status == "fallback_ok":
                        fallback_sources.append(source_name)
                elif status in ("failed", "no_feed_discovered"):
                    failed_sources.append(source_name)
                else:
                    empty_sources.append(source_name)
                for item in result:
                    src = item.get("source") or source_name
                    source_counts[src] = source_counts.get(src, 0) + 1
            except Exception as exc:
                failed_sources.append(f"{source_name}({type(exc).__name__})")
                logger.warning("Worker error/timeout for %s: %s (skipping gracefully)", source_name, exc)

    total_sources = len(futures)
    with _SOURCE_HEALTH_LOCK:
        health_snapshot = dict(_SOURCE_HEALTH)
    for source_name, health in sorted(
        health_snapshot.items(),
        key=lambda pair: (-int(pair[1].get("priority", 0)), pair[0].lower()),
    ):
        logger.info(
            "SOURCE_HEALTH name=%s priority=%s status=%s latency_ms=%s items=%s lang=%s kind=%s detail=%s",
            source_name, health.get("priority"), health.get("status"), health.get("latency_ms"),
            health.get("items"), health.get("lang"), health.get("content_kind"), health.get("detail"),
        )
    logger.info(
        "Per-source fetched summary (%d total items across %d active sources): %s",
        len(raw_candidates), len(source_counts),
        ", ".join(f"{k}={v}" for k, v in sorted(source_counts.items())),
    )
    logger.info(
        "Source reliability report: total=%d | ok=%d | empty=%d | failed_or_undiscovered=%d",
        total_sources, len(ok_sources), len(empty_sources), len(failed_sources),
    )
    if fallback_sources:
        logger.warning("Sources using fallback feeds (%d): %s", len(fallback_sources), ", ".join(sorted(fallback_sources)))
    if empty_sources:
        logger.warning("Empty sources (%d): %s", len(empty_sources), ", ".join(sorted(empty_sources)))
    if failed_sources:
        logger.warning("Failed/undiscovered sources (%d): %s", len(failed_sources), ", ".join(sorted(failed_sources)))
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
    """Drop stale/undated records and normalize malformed or future timestamp fields."""
    now = datetime.now(timezone.utc)
    now_epoch = int(now.timestamp())
    cutoff = now_epoch - max_age_seconds
    kept = []
    purged = 0
    for article in articles:
        raw_epoch = article.get("published_epoch")
        try:
            epoch = int(float(raw_epoch)) if raw_epoch not in (None, "") else 0
        except (TypeError, ValueError, OverflowError):
            epoch = 0

        raw_date = str(article.get("published_at") or "").strip()
        normalized_date = ""
        if raw_date:
            parsed_epoch, normalized_date = parse_to_utc_epoch(raw_date)
            if parsed_epoch > 0:
                epoch = parsed_epoch
            elif epoch <= 0:
                epoch = 0

        if epoch <= 0:
            purged += 1
            continue

        if epoch > now_epoch + 300:
            epoch = now_epoch
            normalized_date = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        elif not normalized_date:
            normalized_date = datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        if epoch < cutoff:
            purged += 1
            continue

        if article.get("published_epoch") != epoch or article.get("published_at") != normalized_date:
            article = dict(article)
            article["published_epoch"] = epoch
            article["published_at"] = normalized_date
        kept.append(article)

    if purged:
        logger.info("Purged %d stale or invalid-date articles (age limit %d hours)", purged, max_age_seconds // 3600)
    return kept


def repair_suspicious_work_info(
    articles: list[dict[str, Any]],
    max_repairs: int = 12,
) -> int:
    """Capped self-healing pass for existing mismatched or unverified work_info records."""
    repaired = 0
    seen_work_ids: set[str] = set()
    omdb_cache = load_omdb_cache()
    omdb_dirty = False

    for art in articles:
        if repaired >= max_repairs:
            break
        wi = art.get("work_info")
        if not isinstance(wi, dict):
            continue
        title = art.get("title_original") or art.get("title") or ""
        fp = parse_headline_fingerprint(title)
        is_contradictory = (
            str(wi.get("status") or "").upper() == "FINISHED"
            and (fp.get("is_sequel") or fp.get("is_announcement"))
        )
        needs_verification = "status_verified" not in wi or "trailer_verified" not in wi or "match_confidence" not in wi
        missing_scores = (
            (wi.get("anilist_score") in (None, 0, 0.0) and (wi.get("anilist_id") or wi.get("mal_id")))
            or (wi.get("mal_score") in (None, 0, 0.0) and (wi.get("mal_id") or wi.get("title_en") or wi.get("title_romaji")))
        )
        if not (is_contradictory or needs_verification or missing_scores):
            continue
        identity = str(wi.get("anilist_id") or wi.get("mal_id") or _metadata_work_key(wi, title))
        if identity in seen_work_ids:
            continue
        seen_work_ids.add(identity)

        cat = art.get("category", "anime")
        media_raw: dict[str, Any] | None = None
        jk_status: str | None = None
        media_type, al_id, mal_id = extract_official_ids_from_url(art.get("url"))

        if is_contradictory:
            al_meta = fetch_anilist_metadata(
                title,
                category=cat,
                anilist_id=al_id,
                mal_id=mal_id,
                media_type=media_type,
                summary=art.get("summary_original") or art.get("summary") or "",
            )
            if al_meta and isinstance(al_meta.get("work_info"), dict):
                media_raw = al_meta.get("_media_raw")
                # Replace mismatched Season 1 record with resolved sequel if different ID
                if al_meta["work_info"].get("anilist_id") and al_meta["work_info"]["anilist_id"] != wi.get("anilist_id"):
                    _merge_work_info_non_destructive(al_meta["work_info"], {
                        k: wi[k] for k in ("description_ar", "imdb_score", "imdb_url") if wi.get(k)
                    })
                    wi = al_meta["work_info"]
                    art["work_info"] = wi
        elif wi.get("anilist_id") and needs_verification:
            al_meta = fetch_anilist_metadata(
                title,
                category=cat,
                anilist_id=wi.get("anilist_id"),
                media_type=media_type,
            )
            if al_meta:
                media_raw = al_meta.get("_media_raw")

        if missing_scores:
            o_dirty, jk_status = _enrich_all_ratings(wi, cat, omdb_cache, media_type=media_type)
            if o_dirty:
                omdb_dirty = True

        verify_work_metadata(
            wi,
            title,
            summary=art.get("summary_original") or art.get("summary") or "",
            media_raw=media_raw,
            jikan_status=jk_status,
            direct_id_match=bool(al_id or mal_id),
        )
        repaired += 1
        time.sleep(0.35)

    if omdb_dirty:
        save_omdb_cache(omdb_cache)
    if repaired:
        logger.info("Repaired/re-verified %d suspicious work_info entries (cap=%d)", repaired, max_repairs)
    return repaired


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


def sanitize_translated_text(value: str | None, max_len: int = 1400) -> str:
    """Final plain-text sanitizer for translated Arabic strings and RSS/template residue."""
    soup = BeautifulSoup(str(value or ""), "html.parser")
    for node in soup(["script", "style", "noscript"]):
        node.decompose()
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"(?:&nbsp;|&#160;|&amp;|&quot;|&#39;)", " ", text, flags=re.I)
    text = re.sub(r"<[^>]*>|\b(?:CDATA|RSS|feedburner)\b", " ", text, flags=re.I)
    text = re.sub(r"[\uFFFD\u200B-\u200F\u202A-\u202E]", "", text)
    text = re.sub(r"[<>]{2,}|(?:\(\s*\)|\[\s*\]|\{\s*\})", " ", text)
    text = re.sub(r"[\u25A1\u25A0\uFFFC]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" \t\r\n-–—|:;")
    return text[:max_len].strip()


def apply_og_image_fallback(
    articles: list[dict[str, Any]],
    cache: dict[str, Any],
    max_requests: int = 10,
) -> int:
    """Bounded final image fallback; relies on the existing SSRF-safe redirect validator."""
    entries = cache.setdefault("og_image_cache", {})
    if not isinstance(entries, dict):
        entries = {}
        cache["og_image_cache"] = entries
    now = int(time.time())
    placeholders = {str(v).strip().lower() for v in CATEGORY_PLACEHOLDERS.values() if v}
    pending = []
    for article in articles:
        current_image = str(article.get("image") or "").strip().lower()
        if is_valid_image_url(current_image) and current_image not in placeholders:
            continue
        url = str(article.get("url") or "").strip()
        if not url:
            continue
        host = (urlparse(url).hostname or "").lower()
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()
        cached = entries.get(key)
        if isinstance(cached, dict) and int(cached.get("expires_at") or 0) > now:
            if is_valid_image_url(cached.get("image")):
                article["image"] = cached["image"]
            continue
        # Aggregator URLs are not scraped; their logos and redirect wrappers are unreliable.
        if host == "news.google.com" or host.endswith(".news.google.com"):
            entries[key] = {"image": None, "expires_at": now + 7 * 86400, "reason": "aggregator"}
            continue
        pending.append((key, article))
    requested = 0
    if not pending:
        return 0
    with _build_og_session() as session:
        for key, article in pending:
            if requested >= max_requests:
                break
            requested += 1
            image, _ = fetch_og_metadata(session, str(article.get("url") or ""), need_image=True, need_description=False)
            if image and is_valid_image_url(image):
                article["image"] = image
                entries[key] = {"image": image, "expires_at": now + 30 * 86400}
            else:
                entries[key] = {"image": None, "expires_at": now + 7 * 86400, "reason": "not-found"}
    return sum(
        1 for _, article in pending[:requested]
        if is_valid_image_url(article.get("image"))
        and str(article.get("image") or "").strip().lower() not in placeholders
    )


def _article_title_fingerprint(article: dict[str, Any]) -> str:
    """Fast deterministic same-language fingerprint for obvious duplicate collapse."""
    raw = str(article.get("title_original") or article.get("title") or "").strip()
    if not raw:
        return ""
    latin = normalize_title_for_dedup(raw)
    if len(latin) >= 12:
        return f"latin:{latin}"
    collapsed = re.sub(r"\s+", " ", raw.lower()).strip()
    if len(collapsed) >= 8:
        return f"raw:{collapsed}"
    return ""


def pre_deduplicate_same_language(articles: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Collapse exact URL and obvious same-language duplicate titles BEFORE capping/translation."""
    ranked = [dict(a) for a in articles if isinstance(a, dict)]
    ranked.sort(
        key=lambda a: (
            _source_priority(a),
            int(a.get("published_epoch") or 0),
        ),
        reverse=True,
    )
    by_url: dict[str, dict[str, Any]] = {}
    by_lang_title: dict[tuple[str, str], dict[str, Any]] = {}
    kept: list[dict[str, Any]] = []
    removed = 0

    for item in ranked:
        canon_url = canonicalize_url(item.get("url"))
        lang = str(item.get("lang") or source_meta(str(item.get("source") or ""), canon_url).get("lang") or "en").lower()
        fp = _article_title_fingerprint(item)
        anchor = by_url.get(canon_url) if canon_url else None
        if anchor is None and fp:
            anchor = by_lang_title.get((lang, fp))
        if anchor is not None:
            _merge_duplicate_anchor(anchor, item)
            removed += 1
            continue
        kept.append(item)
        if canon_url:
            by_url[canon_url] = item
        if fp:
            by_lang_title[(lang, fp)] = item

    return kept, removed


def _article_matches_category(article: dict[str, Any], target_category: str) -> bool:
    target = str(target_category or "").strip().lower()
    if not target:
        return False
    cat = str(article.get("category") or "").strip().lower()
    extra_cats = {
        str(c).strip().lower()
        for c in (article.get("categories") if isinstance(article.get("categories"), list) else [])
        if c
    }
    if cat == target or target in extra_cats:
        return True
    if target == "light_novel" and (cat == "novel" or "novel" in extra_cats):
        meta_cats = {
            str(c).lower()
            for c in (source_meta(str(article.get("source") or ""), str(article.get("url") or "")).get("categories") or [])
        }
        return "light_novel" in meta_cats
    return False


def _source_cap_for(source_name: str, max_per_source: int, source_caps: dict[str, int]) -> int:
    key = canonical_source_name(source_name).lower()
    raw_key = str(source_name or "").strip().lower()
    if raw_key in source_caps:
        return max(0, int(source_caps[raw_key]))
    if key in source_caps:
        return max(0, int(source_caps[key]))
    return max(0, int(max_per_source))


def select_balanced_articles(
    articles: list[dict[str, Any]],
    max_articles: int = MAX_ARTICLES,
    *,
    max_per_source: int = DEFAULT_MAX_PER_SOURCE,
    source_caps: dict[str, int] | None = None,
    category_floors: dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Select up to max_articles enforcing category floors and per-source caps by priority."""
    caps = {k.lower(): int(v) for k, v in (HIGH_VOLUME_SOURCE_CAPS if source_caps is None else source_caps).items()}
    floors = DEFAULT_CATEGORY_FLOORS if category_floors is None else category_floors

    ordered = sorted(
        filter_and_bound_feed_articles(articles),
        key=lambda a: (_source_priority(a), int(a.get("published_epoch") or 0)),
        reverse=True,
    )
    selected: list[dict[str, Any]] = []
    selected_ids: set[int] = set()
    per_source_counts: dict[str, int] = {}

    def _try_add(item: dict[str, Any]) -> bool:
        if len(selected) >= max_articles:
            return False
        obj_id = id(item)
        if obj_id in selected_ids:
            return False
        src = str(item.get("source") or "Unknown source")
        src_key = canonical_source_name(src).lower()
        cap = _source_cap_for(src, max_per_source, caps)
        if per_source_counts.get(src_key, 0) >= cap:
            return False
        selected.append(item)
        selected_ids.add(obj_id)
        per_source_counts[src_key] = per_source_counts.get(src_key, 0) + 1
        return True

    # Phase 1: protect minority categories before global fill.
    for cat, quota in floors.items():
        if len(selected) >= max_articles:
            break
        needed = max(0, int(quota))
        if not needed:
            continue
        added = 0
        for item in ordered:
            if added >= needed or len(selected) >= max_articles:
                break
            if _article_matches_category(item, cat) and _try_add(item):
                added += 1

    # Phase 2: fill remaining capacity by priority, then recency, obeying per-source caps.
    for item in ordered:
        if len(selected) >= max_articles:
            break
        _try_add(item)

    overflow = [item for item in ordered if id(item) not in selected_ids]
    selected.sort(key=lambda a: int(a.get("published_epoch") or 0), reverse=True)
    return selected, overflow


def run_selection_and_translation_pipeline(
    all_articles: list[dict[str, Any]],
    *,
    groq_api_key: str = "",
    poster_cache: dict[str, Any] | None = None,
    max_articles: int = MAX_ARTICLES,
    max_translations: int = MAX_DELTA_TRANSLATIONS,
    max_per_source: int = DEFAULT_MAX_PER_SOURCE,
    source_caps: dict[str, int] | None = None,
    category_floors: dict[str, int] | None = None,
    merged_by_id: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Pre-dedup -> balanced cap/floors -> translate -> enrich -> cross-lang dedup -> backfill."""
    pre_deduped, pre_dedup_removed = pre_deduplicate_same_language(all_articles)
    if pre_dedup_removed:
        logger.info("Pre-translation same-language/URL dedup removed %d duplicates", pre_dedup_removed)

    selected, overflow = select_balanced_articles(
        pre_deduped,
        max_articles=max_articles,
        max_per_source=max_per_source,
        source_caps=source_caps,
        category_floors=category_floors,
    )

    translated_count = translate_articles(
        selected,
        groq_api_key=groq_api_key,
        max_translations=max_translations,
    )
    for art in selected:
        for field in ("title_ar", "summary_ar"):
            if art.get(field):
                art[field] = sanitize_translated_text(art[field])

    cache = poster_cache if poster_cache is not None else {}
    items_needing_metadata = sorted(
        [
            a for a in selected
            if not isinstance(a.get("work_info"), dict) or _needs_poster_enrichment(a.get("image"))
        ],
        key=lambda a: a.get("published_epoch", 0),
        reverse=True,
    )
    missing_cover_assignments = resolve_official_metadata(cache, items_needing_metadata)
    selected_by_id = {a.get("id"): a for a in selected if a.get("id")}
    for article_id, cover_url in missing_cover_assignments.items():
        if article_id in selected_by_id:
            selected_by_id[article_id]["image"] = cover_url
        if merged_by_id is not None and article_id in merged_by_id:
            merged_by_id[article_id]["image"] = cover_url
    if missing_cover_assignments:
        logger.info("Enriched %d missing/placeholder posters via AniList/MAL/Jikan", len(missing_cover_assignments))

    selected, final_dedup = deduplicate_articles(selected)
    if final_dedup:
        logger.info("Post-enrichment event dedup merged %d cross-source duplicates", final_dedup)

    backfilled_count = 0
    if final_dedup > 0 and len(selected) < max_articles and overflow:
        caps = {k.lower(): int(v) for k, v in (HIGH_VOLUME_SOURCE_CAPS if source_caps is None else source_caps).items()}
        existing_ids = {a.get("id") for a in selected if a.get("id")}
        existing_urls = {canonicalize_url(a.get("url")) for a in selected if a.get("url")}
        per_source_counts: dict[str, int] = {}
        for art in selected:
            src_key = canonical_source_name(str(art.get("source") or "Unknown source")).lower()
            per_source_counts[src_key] = per_source_counts.get(src_key, 0) + 1
        backfill: list[dict[str, Any]] = []
        slots = max_articles - len(selected)
        for item in overflow:
            if len(backfill) >= slots:
                break
            if item.get("id") in existing_ids or canonicalize_url(item.get("url")) in existing_urls:
                continue
            src = str(item.get("source") or "Unknown source")
            src_key = canonical_source_name(src).lower()
            cap = _source_cap_for(src, max_per_source, caps)
            if per_source_counts.get(src_key, 0) >= cap:
                continue
            backfill.append(item)
            per_source_counts[src_key] = per_source_counts.get(src_key, 0) + 1
        if backfill:
            remaining_budget = max(0, max_translations - translated_count)
            if remaining_budget > 0:
                translated_count += translate_articles(
                    backfill,
                    groq_api_key=groq_api_key,
                    max_translations=remaining_budget,
                )
            for art in backfill:
                for field in ("title_ar", "summary_ar"):
                    if art.get(field):
                        art[field] = sanitize_translated_text(art[field])
            selected.extend(backfill)
            selected, extra_dedup = deduplicate_articles(selected)
            final_dedup += extra_dedup
            backfilled_count = len(backfill)

    selected = sorted(selected, key=lambda a: int(a.get("published_epoch") or 0), reverse=True)[:max_articles]
    return selected, {
        "pre_dedup_removed": pre_dedup_removed,
        "translated_count": translated_count,
        "final_dedup_removed": final_dedup,
        "backfilled_count": backfilled_count,
    }


def main() -> None:
    groq_api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not groq_api_key:
        logger.warning("GROQ_API_KEY is not set; using Google Translate fallback.")

    raw_legacy_articles, existing_by_id = load_existing_articles()

    existing_list = purge_old_articles(list(existing_by_id.values()), MAX_ARTICLE_AGE_SECONDS)
    existing_list = purge_non_otaku_articles(existing_list)
    existing_list = fix_google_images(existing_list)

    for art in existing_list:
        meta = source_meta(str(art.get("source") or ""), str(art.get("url") or ""))
        art.setdefault("priority", int(meta.get("priority", 50)))
        art.setdefault("content_kind", meta.get("content_kind", "news"))
        art.setdefault("first_seen_at", art.get("published_at"))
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
        wi_demos = (art.get("work_info") or {}).get("demographics") if isinstance(art.get("work_info"), dict) else None
        raw_demos = [*(art.get("demographics") or []), *(wi_demos or [])]
        demos = extract_demographics(t_orig, s_orig, raw_demographics=raw_demos)
        if demos:
            art["demographics"] = demos
        art["isNSFW"] = detect_nsfw(
            t_orig,
            s_orig,
            raw_genres=art.get("genres"),
            anilist_is_adult=bool(art.get("isNSFW") or art.get("is_adult")),
        )

    merged_by_id = {a["id"]: a for a in existing_list}
    poster_cache = load_poster_cache()

    with _build_og_session() as og_session:
        raw_candidates = fetch_all_feeds_concurrently()
        decoded_google_urls = decode_google_news_candidates(raw_candidates, max_items=12)
        if decoded_google_urls:
            logger.info("Decoded %d opaque Google News URLs for canonical matching", decoded_google_urls)
        # Drop expired (>72h) items early before near-duplicate matching and OG fetching
        raw_candidates = purge_old_articles(raw_candidates, MAX_ARTICLE_AGE_SECONDS)

        # Exact URL duplicates are collapsed by the ranked, priority-aware engine.
        # Similar titles are never discarded before work metadata and structured events exist.
        raw_candidates, raw_url_merges = deduplicate_articles(raw_candidates)
        if raw_url_merges:
            logger.info("Collapsed %d exact-URL feed duplicates before enrichment", raw_url_merges)

        new_items: list[dict[str, Any]] = []
        for item in raw_candidates:
            article_id = item["id"]
            if article_id in merged_by_id:
                existing = merged_by_id[article_id]
                if int(item.get("priority") or 0) > int(existing.get("priority") or source_meta(existing.get("source", "")).get("priority", 50)):
                    first_seen = existing.get("first_seen_at") or existing.get("published_at")
                    preserved_image = existing.get("image")
                    merged_cats: list[str] = []
                    for raw_cat in (
                        item.get("category"),
                        *(item.get("categories") if isinstance(item.get("categories"), list) else []),
                        existing.get("category"),
                        *(existing.get("categories") if isinstance(existing.get("categories"), list) else []),
                    ):
                        cat_val = str(raw_cat or "").strip().lower()
                        if cat_val and cat_val not in merged_cats:
                            merged_cats.append(cat_val)
                    merged_by_id[article_id] = {**existing, **item, "first_seen_at": first_seen}
                    if merged_cats:
                        merged_by_id[article_id]["categories"] = merged_cats
                    if not is_valid_image_url(merged_by_id[article_id].get("image")) and is_valid_image_url(preserved_image):
                        merged_by_id[article_id]["image"] = preserved_image
                else:
                    _merge_duplicate_anchor(existing, item)
                continue
            new_items.append(item)

        items_needing_og = [
            item for item in new_items
            if _is_generic_or_missing_summary(item.get("summary_original"), item.get("title_original", ""))
        ]
        if items_needing_og:
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as og_executor:
                og_futures = {
                    og_executor.submit(
                        fetch_og_metadata,
                        og_session,
                        item["url"],
                        need_image=False,
                        need_description=True,
                    ): item
                    for item in items_needing_og
                }
                for future in as_completed(og_futures):
                    item = og_futures[future]
                    try:
                        img_res, desc_res = future.result()
                        if img_res and not item.get("image_candidate"):
                            item["image_candidate"] = img_res
                        if desc_res and _is_generic_or_missing_summary(
                            item.get("summary_original"), item.get("title_original", "")
                        ):
                            item["summary_original"] = desc_res
                    except Exception:
                        pass

        new_count = 0
        for item in new_items:
            article_id = item["id"]
            image_url = item.pop("image_candidate", None)
            if not is_valid_image_url(image_url):
                image_url = None

            if _works_db is not None and (not image_url or not item.get("work_info")):
                _ep = "manga" if item.get("category") in ("manga", "manhwa", "novel") else "anime"
                is_grouped_story = bool(re.search(r"\s(?:\+|&|\band\b|/|;|,|\|)\s", item.get("title_original", ""), re.I))
                _hw = None if is_grouped_story else _works_db.match_title_in_text(_ep, item.get("title_original", ""))
                if _hw:
                    if not image_url and _hw.get("image"):
                        image_url = _hw["image"]
                    if not item.get("work_info") and _hw.get("work_info"):
                        item["work_info"] = _hw["work_info"]
            if _is_generic_or_missing_summary(item.get("summary_original"), item.get("title_original", "")):
                item["summary_original"] = ""
            if not image_url:
                series_key = normalize_title_for_cache(
                    extract_series_title(item.get("title_original", "")) or item.get("title_original", "")
                )
                if series_key in poster_cache and not _needs_poster_enrichment(poster_cache[series_key]):
                    image_url = poster_cache[series_key]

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
                "priority": int(item.get("priority", 50)),
                "lang": item.get("lang", "en"),
                "content_kind": item.get("content_kind", "news"),
                "also_covered_by": item.get("also_covered_by") or [],
                "first_seen_at": item.get("first_seen_at") or item.get("published_at"),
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
    sorted_articles, pipeline_stats = run_selection_and_translation_pipeline(
        all_articles,
        groq_api_key=groq_api_key,
        poster_cache=poster_cache,
        max_articles=MAX_ARTICLES,
        max_translations=MAX_DELTA_TRANSLATIONS,
        merged_by_id=merged_by_id,
    )
    translated_count = pipeline_stats["translated_count"]

    save_poster_cache(poster_cache)

    repair_suspicious_work_info(sorted_articles, max_repairs=12)

    translate_work_descriptions(sorted_articles, groq_api_key=groq_api_key)

    # Final image order: RSS candidate -> verified official cover -> bounded OG fallback -> placeholder.
    metadata_state = load_metadata_cache()
    image_checked, image_failed, image_deferred = verify_article_images(
        sorted_articles, metadata_state, max_requests=48
    )

    placeholders = {str(value).strip().lower() for value in CATEGORY_PLACEHOLDERS.values() if value}
    cover_candidates = []
    for article in sorted_articles:
        current_image = str(article.get("image") or "").strip().lower()
        if current_image and current_image not in placeholders:
            continue
        work_info = article.get("work_info") if isinstance(article.get("work_info"), dict) else {}
        official_cover = work_info.get("cover_image")
        if is_valid_image_url(official_cover) and str(official_cover).strip().lower() not in placeholders:
            article["image"] = official_cover
            cover_candidates.append(article)

    cover_checked, cover_failed, cover_deferred = verify_article_images(
        cover_candidates, metadata_state, max_requests=16
    )
    image_checked += cover_checked
    image_failed += cover_failed
    image_deferred += cover_deferred

    images_before_og = {article.get("id"): article.get("image") for article in sorted_articles}
    og_fallback_count = apply_og_image_fallback(sorted_articles, metadata_state)
    if og_fallback_count:
        logger.info("OG image fallback supplied %d images (bounded to 10/run)", og_fallback_count)
    og_candidates = [
        article for article in sorted_articles
        if article.get("image") and article.get("image") != images_before_og.get(article.get("id"))
    ]
    og_checked, og_failed, og_deferred = verify_article_images(
        og_candidates, metadata_state, max_requests=10
    )
    image_checked += og_checked
    image_failed += og_failed
    image_deferred += og_deferred

    logger.info(
        "Image verification: %d checked, %d replaced, %d deferred by per-run caps.",
        image_checked, image_failed, image_deferred,
    )
    t_stage = time.monotonic()
    logger.info("Post-verification stage: saving metadata cache...")
    save_metadata_cache(metadata_state)
    logger.info("Post-verification stage: metadata cache saved in %.2fs", time.monotonic() - t_stage)
    for art in sorted_articles:
        if not is_valid_image_url(art.get("image")):
            art["image"] = CATEGORY_PLACEHOLDERS.get(art.get("category"), CATEGORY_PLACEHOLDERS["anime"])
        art.pop("anilist_genres", None)
        art.pop("canonical_title", None)

    # Capture all existing & newly fetched articles into archive seed BEFORE final 72h purge
    archive_seed = list(raw_legacy_articles) + list(sorted_articles)
    sorted_articles = purge_old_articles(sorted_articles, MAX_ARTICLE_AGE_SECONDS)

    t_pub = time.monotonic()
    logger.info("Post-verification stage: publishing outputs (active=%d, archive_seed=%d)...", len(sorted_articles), len(archive_seed))
    stats = publish_outputs(
        sorted_articles,
        legacy_seed_articles=archive_seed,
    )
    logger.info("Post-verification stage: publish_outputs completed in %.2fs", time.monotonic() - t_pub)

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
