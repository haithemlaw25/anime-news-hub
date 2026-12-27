#!/usr/bin/env python3
"""Standalone read-only source probe for scraper/source_registry.py.

Never writes to public/ or site data, performs zero translations, and only
writes data/cache/discovered_feeds.json when --write-cache is explicitly passed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import feedparser
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scraper import fetcher
from scraper.source_registry import SOURCE_REGISTRY

PROBE_TIMEOUT = (3.5, 5.5)  # strictly bounded <= 10s wall-clock per source
SOURCE_DEADLINE_SECONDS = 10.0
MAX_PROBE_WORKERS = 6
HTML_HEAD_MAX_BYTES = fetcher.HTML_HEAD_DISCOVERY_MAX_BYTES  # 256 KB, stops at </head>
MAX_FEED_BYTES = 2_621_440  # 2.5 MB streaming cap for RSS/Atom/RDF feeds

WAF_STATUSES = {403, 405, 520}
SPA_NO_NEWS_FEED = {"Crunchyroll News EN", "Crunchyroll News AR"}


def _tier_for_priority(priority: int) -> str:
    if priority >= 90:
        return "T1"
    if priority >= 75:
        return "T2"
    if priority >= 55:
        return "T3"
    return "T4"


def _extract_alternate_candidates(html_bytes: bytes, final_url: str) -> list[str]:
    soup = BeautifulSoup(html_bytes, "html.parser")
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
        for cand in fetcher._candidate_feed_urls(final_url, href):
            if cand not in candidates:
                candidates.append(cand)
    return candidates


def _classify_http_error(name: str, status_code: int, server_hdr: str, body_snippet: bytes) -> str:
    low_srv = server_hdr.lower()
    low_body = body_snippet.lower()
    if "reddit" in name.lower() and status_code in (403, 404, 429):
        return f"reddit_blocked_{status_code}"
    if status_code in WAF_STATUSES or b"just a moment" in low_body or ("cloudfront" in low_srv and status_code == 403):
        return f"blocked_waf_{status_code}"
    return f"http_{status_code}"


def _probe_feed_url(session: requests.Session, url: str, deadline: float) -> tuple[int | None, int, str]:
    response = None
    try:
        response, _ = fetcher._request_with_safe_redirects(
            session, url, headers=fetcher.HEADERS, timeout=PROBE_TIMEOUT, max_redirects=3, deadline=deadline
        )
        if response is None:
            return None, 0, "feed_blocked_or_no_response"
        status = int(response.status_code)
        if status >= 400:
            return status, 0, f"feed_http_{status}"
        body = fetcher._read_limited_response(response, MAX_FEED_BYTES)
        parsed = feedparser.parse(body)
        entries = list(getattr(parsed, "entries", None) or [])
        if getattr(parsed, "bozo", False) and not entries:
            return status, 0, f"bozo:{type(getattr(parsed, 'bozo_exception', Exception())).__name__}"
        return status, len(entries), ""
    finally:
        if response is not None:
            response.close()


def _probe_single_source(source: dict[str, Any]) -> dict[str, Any]:
    name = str(source.get("name") or "Unknown source")
    priority = int(source.get("priority", 50))
    fetch_mode = str(source.get("fetch_mode") or "")
    target_url = str(source.get("rss_url") or source.get("url") or "").strip()
    start = time.monotonic()
    deadline = start + SOURCE_DEADLINE_SECONDS

    row: dict[str, Any] = {
        "source": name,
        "tier": _tier_for_priority(priority),
        "priority": priority,
        "http_status": None,
        "mode_used": fetch_mode,
        "discovered_rss_url": source.get("rss_url") if fetch_mode == "verified_rss" else None,
        "source_url": str(source.get("url") or target_url),
        "item_count": 0,
        "latency_ms": 0,
        "error": "",
    }

    if not target_url:
        row["error"] = "missing_url"
        row["latency_ms"] = int((time.monotonic() - start) * 1000)
        return row

    if name == "MangaUpdates":
        try:
            with fetcher._build_session(max_retries=0) as session:
                resp = session.post(
                    fetcher.MANGAUPDATES_API_URL,
                    json={"perpage": 15, "page": 1, "orderby": "date_added"},
                    headers={"User-Agent": "anime-news-hub/2.0 (tracker-probe)"},
                    timeout=PROBE_TIMEOUT,
                )
                try:
                    row["http_status"] = int(resp.status_code)
                    row["mode_used"] = "api_v1"
                    row["discovered_rss_url"] = fetcher.MANGAUPDATES_API_URL
                    if resp.status_code >= 400:
                        row["error"] = f"api_http_{resp.status_code}"
                    else:
                        row["item_count"] = len(resp.json().get("results") or [])
                finally:
                    resp.close()
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {str(exc)[:100]}"
        finally:
            row["latency_ms"] = int((time.monotonic() - start) * 1000)
        return row

    if name in fetcher.TARGETED_LIST_SOURCES:
        list_url = fetcher.TARGETED_LIST_SOURCES[name]
        response = None
        try:
            with fetcher._build_session(max_retries=0) as session:
                response, final_url = fetcher._request_with_safe_redirects(
                    session, list_url, headers=fetcher.HEADERS, timeout=PROBE_TIMEOUT, max_redirects=3, deadline=deadline
                )
                if response is None:
                    row["error"] = "blocked_or_no_response"
                    return row
                row["http_status"] = int(response.status_code)
                if response.status_code >= 400:
                    row["error"] = _classify_http_error(name, row["http_status"], str(response.headers.get("server") or ""), b"")
                    return row
                body = fetcher._read_limited_response(response, 512 * 1024)
            if name in ("Yen Press", "Ize Press"):
                items = fetcher.parse_yen_press_list(body, name, final_url)
                raw_cards_found = b"news-list-txt" in body or b"feat-news-inner-txt" in body
            else:
                items = fetcher.parse_novelbrief_list(body, name, final_url)
                raw_cards_found = b"nb3-row" in body
            row["mode_used"] = "targeted_list"
            row["discovered_rss_url"] = list_url
            row["item_count"] = len(items)
            if not items:
                row["error"] = "stale_gt_30d" if raw_cards_found else "layout_changed"
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {str(exc)[:100]}"
        finally:
            if response is not None:
                response.close()
            row["latency_ms"] = int((time.monotonic() - start) * 1000)
        return row

    if name in SPA_NO_NEWS_FEED:
        row["http_status"] = 200
        row["mode_used"] = "spa_check"
        row["error"] = "spa_no_news_feed"
        row["latency_ms"] = int((time.monotonic() - start) * 1000)
        return row

    response = None
    try:
        with fetcher._build_session(max_retries=0) as session:
            if fetch_mode == "verified_rss":
                status, count, err = _probe_feed_url(session, target_url, deadline)
                row["http_status"] = status
                row["item_count"] = count
                if status and status >= 400:
                    row["error"] = _classify_http_error(name, status, "", b"")
                else:
                    row["error"] = err
                return row

            req_headers = dict(fetcher.HEADERS)
            if "reddit.com" in target_url.lower():
                req_headers["User-Agent"] = "anime-news-hub/2.0 (by /u/otakunews_aggregator)"

            # Prefer already-verified official fallback feed endpoints immediately for deterministic speed.
            candidates: list[str] = []
            if name in fetcher.VERIFIED_FALLBACK_FEEDS:
                candidates.append(fetcher.VERIFIED_FALLBACK_FEEDS[name])

            if not candidates:
                response, final_url = fetcher._request_with_safe_redirects(
                    session, target_url, headers=req_headers, timeout=PROBE_TIMEOUT, max_redirects=3, deadline=deadline
                )
                if response is None:
                    row["error"] = "blocked_or_no_response"
                    return row
                row["http_status"] = int(response.status_code)
                if response.status_code >= 400:
                    snippet = b""
                    try:
                        snippet = fetcher._read_html_head(response, 4096)
                    except Exception:
                        pass
                    row["error"] = _classify_http_error(name, row["http_status"], str(response.headers.get("server") or ""), snippet)
                    return row
                body = fetcher._read_html_head(response, HTML_HEAD_MAX_BYTES)
                response.close()
                response = None
                candidates = _extract_alternate_candidates(body, final_url)

            if not candidates:
                row["error"] = "reddit_blocked" if "reddit.com" in target_url.lower() else "no_feed_discovered"
                return row

            last_status, last_err = None, "no_feed_discovered"
            for cand in candidates:
                status, count, err = _probe_feed_url(session, cand, deadline)
                last_status, last_err = status, err
                if not err and count > 0:
                    row["http_status"] = status
                    row["discovered_rss_url"] = cand
                    row["mode_used"] = "discovered_rss"
                    row["item_count"] = count
                    row["error"] = ""
                    return row
            row["http_status"] = last_status
            row["discovered_rss_url"] = candidates[0]
            row["mode_used"] = "discovered_rss"
            row["error"] = last_err
    except requests.exceptions.SSLError as exc:
        msg = str(exc)
        row["error"] = "ssl_expired" if "not within its validity" in msg.lower() else f"ssl_error:{msg[:80]}"
    except requests.exceptions.Timeout:
        row["error"] = "timeout_10s"
    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {str(exc)[:100]}"
    finally:
        if response is not None:
            response.close()
        row["latency_ms"] = int((time.monotonic() - start) * 1000)
    return row


def _format_table(rows: list[dict[str, Any]]) -> str:
    cols = [
        ("source", "SOURCE"),
        ("tier", "TIER"),
        ("priority", "PRI"),
        ("http_status", "HTTP"),
        ("mode_used", "MODE"),
        ("discovered_rss_url", "DISCOVERED_RSS_URL"),
        ("item_count", "ITEMS"),
        ("latency_ms", "MS"),
        ("error", "ERROR"),
    ]
    str_rows = [
        {key: "-" if row.get(key) in (None, "") else str(row.get(key)) for key, _ in cols}
        for row in rows
    ]
    widths = {
        key: max(len(header), *(len(r[key]) for r in str_rows)) if str_rows else len(header)
        for key, header in cols
    }
    widths["discovered_rss_url"] = min(widths["discovered_rss_url"], 60)
    widths["error"] = min(widths["error"], 38)

    def _clip(value: str, width: int) -> str:
        return value if len(value) <= width else value[: width - 3] + "..."

    header_line = " | ".join(_clip(header, widths[key]).ljust(widths[key]) for key, header in cols)
    sep_line = "-+-".join("-" * widths[key] for key, _ in cols)
    body_lines = [
        " | ".join(_clip(r[key], widths[key]).ljust(widths[key]) for key, _ in cols)
        for r in str_rows
    ]
    return "\n".join([header_line, sep_line, *body_lines])


def _write_verified_manifest(
    rows: list[dict[str, Any]],
    cache_path: Path | None = None,
    *,
    include_failures: bool = False,
) -> Path:
    target = cache_path or fetcher.DISCOVERED_FEEDS_CACHE_PATH
    now = int(time.time())
    cache = fetcher.load_discovered_feeds_cache(target)
    for row in rows:
        mode = row.get("mode_used")
        if mode in ("verified_rss", "api_v1", "targeted_list"):
            continue
        feed_url = row.get("discovered_rss_url")
        if feed_url and not row.get("error"):
            cache["sources"][row["source"]] = {
                "source_url": row["source_url"],
                "status": "found",
                "feed_url": feed_url,
                "checked_at": now,
                "expires_at": now + fetcher.DISCOVERED_FEED_FOUND_TTL_SECONDS,
                "manual_selector_verification": False,
            }
        elif include_failures:
            cache["sources"][row["source"]] = {
                "source_url": row["source_url"],
                "status": "no_feed_discovered",
                "feed_url": None,
                "checked_at": now,
                "expires_at": now + fetcher.DISCOVERED_FEED_FAILED_TTL_SECONDS,
                "manual_selector_verification": True,
            }
    fetcher.save_discovered_feeds_cache(cache, target)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only probe for enabled source_registry.py sources.")
    parser.add_argument("--json", action="store_true", help="Print results as JSON instead of a table.")
    parser.add_argument(
        "--write-cache",
        action="store_true",
        help="Explicitly update data/cache/discovered_feeds.json with discovery outcomes.",
    )
    parser.add_argument("--workers", type=int, default=MAX_PROBE_WORKERS, help="Concurrent worker count.")
    args = parser.parse_args(argv)

    enabled = [dict(src) for src in SOURCE_REGISTRY if src.get("enabled")]
    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, min(12, int(args.workers)))) as executor:
        futures = {executor.submit(_probe_single_source, src): src["name"] for src in enabled}
        for future in as_completed(futures):
            rows.append(future.result())

    rows.sort(key=lambda r: (-int(r["priority"]), r["source"].lower()))

    if args.write_cache:
        cache_path = _write_verified_manifest(rows)
        print(f"Updated discovery manifest: {cache_path}", file=sys.stderr)

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print(_format_table(rows))
        ok = sum(1 for r in rows if not r["error"] and r["item_count"] > 0)
        waf = sum(1 for r in rows if str(r["error"]).startswith("blocked_waf"))
        no_feed = sum(1 for r in rows if r["error"] == "no_feed_discovered")
        print(f"\nProbed {len(rows)} enabled sources: {ok} returned items, {waf} blocked_waf, {no_feed} no_feed_discovered, {len(rows) - ok - waf - no_feed} other.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
