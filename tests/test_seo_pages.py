"""Unit tests for deterministic static SEO page generation."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scraper.generate_seo_pages import generate, json_for_script, make_slug  # noqa: E402


def article(article_id, title, published_at, **extra):
    value = {
        "id": article_id,
        "title": title,
        "title_ar": "عنوان تجريبي",
        "summary": "English summary",
        "summary_ar": "ملخص تجريبي",
        "url": "https://example.com/story",
        "image": "https://example.com/image.jpg",
        "source": "Example Source",
        "category": "anime",
        "published_at": published_at,
        "is_adult": False,
    }
    value.update(extra)
    return value


def setup_repo(tmp_path, articles):
    public = tmp_path / "public"
    (public / "data").mkdir(parents=True)
    (public / "data" / "feed.json").write_text(
        json.dumps({"articles": articles}, ensure_ascii=False), encoding="utf-8"
    )
    (public / "sitemap.xml").write_text("old sitemap", encoding="utf-8")
    return public


def test_slug_uses_english_title_and_non_latin_fallback():
    assert make_slug("A Great Anime: Season 2!", "1234567890") == "a-great-anime-season-2-12345678"
    assert make_slug("عنوان عربي فقط", "abcdef123456") == "news-abcdef12"


def test_jsonld_cannot_close_script_element():
    encoded = json_for_script({"headline": "</script><script>alert(1)</script>"})
    assert "</script>" not in encoded.lower()
    assert "\\u003c/script\\u003e" in encoded


def test_generator_caps_pages_removes_stale_and_is_deterministic(tmp_path):
    entries = [
        article(f"id{i:04d}", f"Anime News {i}", f"2026-12-{(i % 28) + 1:02d}T12:00:00Z")
        for i in range(205)
    ]
    entries += [
        article("adult0001", "Adult title", "2026-12-31T00:00:00Z", is_adult=True),
        article("badurl001", "Unsafe URL", "2026-12-31T00:00:00Z", url="javascript:alert(1)"),
        article("baddate01", "Invalid date", "not-a-date"),
        article("arabic001", "عنوان عربي", "2026-12-31T00:00:00Z"),
    ]
    public = setup_repo(tmp_path, entries)
    stale = public / "news" / "stale-article"
    stale.mkdir(parents=True)
    (stale / "index.html").write_text("stale", encoding="utf-8")

    first = generate(tmp_path)
    news_dir = public / "news"
    pages = sorted(news_dir.glob("*/index.html"))
    assert first["selected"] == 200
    assert first["sitemap_entries"] == 200
    assert first["removed_stale_entries"] == 1
    assert len(pages) == 200
    assert not stale.exists()
    assert (news_dir / "news-arabic001" / "index.html").is_file()

    page_text = pages[0].read_text(encoding="utf-8")
    assert 'rel="canonical"' in page_text
    assert 'type="application/ld+json"' in page_text
    assert 'rel="noopener noreferrer"' in page_text
    assert 'href="/" class="home-link"' in page_text
    assert "onclick=" not in page_text.lower()
    assert "<script>" not in page_text.lower()

    sitemap_before = (public / "sitemap.xml").read_text(encoding="utf-8")
    page_before = pages[0].read_text(encoding="utf-8")
    second = generate(tmp_path)
    assert second["generated_or_updated"] == 0
    assert second["sitemap_changed"] is False
    assert (public / "sitemap.xml").read_text(encoding="utf-8") == sitemap_before
    assert pages[0].read_text(encoding="utf-8") == page_before
    assert len(list(news_dir.glob("*/index.html"))) == 200
