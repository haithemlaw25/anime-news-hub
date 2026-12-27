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
from urllib.parse import urljoin

import feedparser
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scraper import fetcher
from scraper.source_registry import SOURCE_REGISTRY

PROBE_TIMEOUT = (4.0, 6.0)  # <= 10s total per request
MAX_PROBE_WORKERS = 8
MAX_BODY_BYTES = 512 * 1024


def _tier_for_priority(priority: int) -> str:
    if priority >= 90:
        return "T1"
    if priority >= 75:
        return "T2"
    if priority >= 55:
        return "T3"
    return "T4"


def _discover_rss_link(html_bytes: bytes, final_url: str) -> str | None:
    soup = BeautifulSoup(html_bytes, "html.parser")
    for link in soup.find_all("link"):
        rel = link.get("rel") or []
        rel_values = [str(x).lower() for x in (rel if isinstance(rel, list) else [rel])]
        mime = str(link.get("type") or "").lower()
        href = str(link.get("href") or "").strip()
        if "alternate" not in rel_values or not href:
            continue
        if mime not in ("application/rss+xml", "application/atom+xml", "application/xml", "text/xml"):
            continue
        candidate = urljoin(final_url, href)
        if fetcher._is_safe_http_url(candidate):
            return candidate
    return None


def _probe_single_source(source: dict[str, Any]) -> dict[str, Any]:
    name = str(source.get("name") or "Unknown source")
    priority = int(source.get("priority", 50))
    fetch_mode = str(source.get("fetch_mode") or "")
    target_url = str(source.get("rss_url") or source.get("url") or "").strip()
    start = time.monotonic()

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

    response = None
    try:
        with fetcher._build_session() as session:
            response, final_url = fetcher._request_with_safe_redirects(
                session, target_url, headers=fetcher.HEADERS, timeout=PROBE_TIMEOUT, max_redirects=3
            )
            if response is None:
                row["error"] = "blocked_or_no_response"
                return row
            row["http_status"] = int(response.status_code)
            if response.status_code >= 400:
                row["error"] = f"http_{response.status_code}"
                return row
            body = fetcher._read_limited_response(response, MAX_BODY_BYTES)
            response.close()
            response = None

            if fetch_mode == "verified_rss":
                parsed = feedparser.parse(body)
                entries = list(getattr(parsed, "entries", None) or [])
                row["item_count"] = len(entries)
                if getattr(parsed, "bozo", False) and not entries:
                    row["error"] = f"bozo:{type(getattr(parsed, 'bozo_exception', Exception())).__name__}"
                return row

            discovered = _discover_rss_link(body, final_url)
            if not discovered:
                row["error"] = "no_feed_discovered"
                return row

            row["discovered_rss_url"] = discovered
            row["mode_used"] = "discovered_rss"
            response, _ = fetcher._request_with_safe_redirects(
                session, discovered, headers=fetcher.HEADERS, timeout=PROBE_TIMEOUT, max_redirects=3
            )
            if response is None:
                row["error"] = "feed_blocked_or_no_response"
                return row
            row["http_status"] = int(response.status_code)
            if response.status_code >= 400:
                row["error"] = f"feed_http_{response.status_code}"
                return row
            feed_body = fetcher._read_limited_response(response, MAX_BODY_BYTES)
            parsed = feedparser.parse(feed_body)
            entries = list(getattr(parsed, "entries", None) or [])
            row["item_count"] = len(entries)
            if getattr(parsed, "bozo", False) and not entries:
                row["error"] = f"bozo:{type(getattr(parsed, 'bozo_exception', Exception())).__name__}"
    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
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
    widths["error"] = min(widths["error"], 40)

    def _clip(value: str, width: int) -> str:
        return value if len(value) <= width else value[: width - 3] + "..."

    header_line = " | ".join(_clip(header, widths[key]).ljust(widths[key]) for key, header in cols)
    sep_line = "-+-".join("-" * widths[key] for key, _ in cols)
    body_lines = [
        " | ".join(_clip(r[key], widths[key]).ljust(widths[key]) for key, _ in cols)
        for r in str_rows
    ]
    return "\n".join([header_line, sep_line, *body_lines])


def _write_verified_manifest(rows: list[dict[str, Any]], cache_path: Path | None = None) -> Path:
    target = cache_path or fetcher.DISCOVERED_FEEDS_CACHE_PATH
    now = int(time.time())
    cache = fetcher.load_discovered_feeds_cache(target)
    for row in rows:
        if row.get("mode_used") not in ("discovered_rss", "discover_rss_or_scrape"):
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
        else:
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
    with ThreadPoolExecutor(max_workers=max(1, min(16, int(args.workers)))) as executor:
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
        no_feed = sum(1 for r in rows if r["error"] == "no_feed_discovered")
        print(f"\nProbed {len(rows)} enabled sources: {ok} returned items, {no_feed} no_feed_discovered, {len(rows) - ok - no_feed} other errors/empty.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
