#!/usr/bin/env python3
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "public" / "data"
sys.path.insert(0, str(ROOT))


def is_http_url(url: str) -> bool:
    try:
        parsed = urlparse(str(url))
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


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

    seen_ids = set()
    seen_urls = set()
    for idx, item in enumerate(articles):
        assert isinstance(item, dict), f"{filename}[{idx}]: item must be an object"
        url = (item.get("url") or "").strip()
        assert is_http_url(url), f"{filename}[{idx}]: unsafe or invalid URL {url!r}"
        item_id = item.get("id")
        if item_id:
            assert item_id not in seen_ids, f"{filename}[{idx}]: duplicate id {item_id!r}"
            seen_ids.add(item_id)
        assert url not in seen_urls, f"{filename}[{idx}]: duplicate url {url!r}"
        seen_urls.add(url)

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
