#!/usr/bin/env python3
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "public" / "data"
sys.path.insert(0, str(ROOT))


def is_http_url(url: str) -> bool:
    try:
        parsed = urlparse(str(url))
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.hostname) and not parsed.username and not parsed.password
    except Exception:
        return False


def validate_article(item: dict, filename: str, idx: int, seen_ids: set, seen_urls: set) -> None:
    from scraper.config import CATEGORY_PLACEHOLDERS
    from scraper.publisher import canonicalize_url

    item_id = str(item.get("id") or "").strip()
    assert item_id, f"{filename}[{idx}]: missing article id"
    assert item_id not in seen_ids, f"{filename}[{idx}]: duplicate id {item_id!r}"
    seen_ids.add(item_id)

    title = str(item.get("title") or item.get("title_original") or "").strip()
    assert title, f"{filename}[{idx}]: missing title"

    source = str(item.get("source") or "").strip()
    assert source, f"{filename}[{idx}]: missing source"

    url = str(item.get("url") or "").strip()
    assert is_http_url(url), f"{filename}[{idx}]: unsafe or invalid URL {url!r}"
    canonical_url = canonicalize_url(url)
    assert canonical_url and canonical_url not in seen_urls, (
        f"{filename}[{idx}]: duplicate canonical URL {canonical_url!r}"
    )
    seen_urls.add(canonical_url)

    published_at = str(item.get("published_at") or "").strip()
    assert published_at, f"{filename}[{idx}]: missing publication date"
    try:
        published = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise AssertionError(f"{filename}[{idx}]: invalid publication date {published_at!r}")
    assert published.tzinfo is not None, f"{filename}[{idx}]: publication date must include a timezone"
    assert published <= datetime.now(timezone.utc).replace(microsecond=0) + __import__("datetime").timedelta(minutes=5), (
        f"{filename}[{idx}]: publication date is unexpectedly in the future"
    )

    if item.get("published_epoch") not in (None, ""):
        try:
            epoch = float(item["published_epoch"])
        except (TypeError, ValueError, OverflowError):
            raise AssertionError(f"{filename}[{idx}]: invalid published_epoch")
        assert abs(epoch - published.timestamp()) <= 5, (
            f"{filename}[{idx}]: published_epoch does not match published_at"
        )

    image = str(item.get("image") or "").strip()
    category = str(item.get("category") or "general")
    allowed_placeholders = set(CATEGORY_PLACEHOLDERS.values())
    assert image, f"{filename}[{idx}]: missing image"
    assert is_http_url(image) or image in allowed_placeholders, (
        f"{filename}[{idx}]: image must be an HTTP(S) image URL or a known category placeholder"
    )


def validate_feed_file(filename: str, require_non_empty: bool = True) -> dict:
    path = DATA_DIR / filename
    assert path.exists(), f"Missing required data file: {path}"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{filename}: root must be a JSON object"
    articles = data.get("articles")
    assert isinstance(articles, list), f"{filename}: 'articles' must be a list"
    if require_non_empty:
        assert len(articles) > 0, f"{filename}: 'articles' is empty"
    if "count" in data:
        assert data["count"] == len(articles), (
            f"{filename}: count ({data['count']}) != len(articles) ({len(articles)})"
        )

    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    for idx, item in enumerate(articles):
        assert isinstance(item, dict), f"{filename}[{idx}]: item must be an object"
        validate_article(item, filename, idx, seen_ids, seen_urls)

    print(f"  OK {filename}: {len(articles)} articles, {path.stat().st_size} bytes")
    return data


def validate_security_helpers() -> None:
    import scraper.fetcher as fetcher

    assert hasattr(fetcher, "_is_safe_http_url"), "Missing _is_safe_http_url in fetcher.py"
    assert hasattr(fetcher, "_is_public_http_url"), "Missing _is_public_http_url in fetcher.py"

    bad_urls = [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "ftp://example.com/file",
    ]
    for u in bad_urls:
        assert fetcher._is_safe_http_url(u) is False, f"_is_safe_http_url allowed {u}"

    ssrf_urls = [
        "http://127.0.0.1/",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/",
        "http://192.168.1.1/",
        "http://service.internal/",
        "http://router.local/",
    ]
    for u in ssrf_urls:
        assert fetcher._is_public_http_url(u) is False, f"_is_public_http_url allowed {u}"

    print(f"  OK security helpers ({len(bad_urls)} bad schemes, {len(ssrf_urls)} SSRF targets blocked)")


def main() -> None:
    print("Running pre-publish validation...")
    validate_feed_file("latest.json", require_non_empty=True)
    validate_feed_file("feed.json", require_non_empty=True)
    validate_feed_file("news.json", require_non_empty=True)

    archive_index = DATA_DIR / "archive-index.json"
    if archive_index.exists():
        idx_data = json.loads(archive_index.read_text(encoding="utf-8"))
        assert isinstance(idx_data, dict), "archive-index.json root must be a dict"
        print(f"  OK archive-index.json: {archive_index.stat().st_size} bytes")

    validate_security_helpers()
    print("ALL VALIDATION CHECKS PASSED.")


if __name__ == "__main__":
    main()
