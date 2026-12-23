"""Deterministic unit tests for scraper parsing, classification, and publishing."""

from scraper import fetcher
from scraper import publisher
from scraper.classifier import classify_article, detect_nsfw, extract_genres, is_otaku_relevant


def test_classifier_prefers_specific_content_categories():
    assert classify_article("New donghua anime announced", "Chinese animation update") == "donghua"
    assert classify_article("New light novel release", "Novel adaptation news") == "novel"
    assert classify_article("New manhwa chapter", "Korean webtoon update") == "manhwa"
    assert classify_article("New manga chapter", "Japanese comic update") == "manga"
    assert classify_article("Anime season announced", "Studio confirms release") == "anime"


def test_relevance_nsfw_and_genre_classification():
    assert is_otaku_relevant("Anime season announced", "A new trailer is available")
    assert not is_otaku_relevant("Local football results", "The league table updated")
    assert detect_nsfw("New series", "Story details", raw_genres=["Ecchi"])
    assert detect_nsfw("General update", "No adult tags", anilist_is_adult=True)
    genres = extract_genres(
        "Fantasy adventure anime",
        "A mysterious world and a long journey",
        anilist_genres=["Action", "Fantasy", "Action", "Unknown"],
        category="anime",
    )
    assert genres[:2] == ["Action", "Fantasy"]
    assert len(genres) <= 4
    assert len(genres) == len(set(genres))


def test_rss_parser_normalizes_article_and_rejects_unsafe_links():
    xml = b"""<?xml version="1.0"?>
    <rss version="2.0"><channel>
      <title>Example Anime Feed</title>
      <item>
        <title>Anime announces a new season</title>
        <link>https://example.com/anime-season</link>
        <description><![CDATA[The studio confirmed a new season with a full production update and release information.]]></description>
        <pubDate>Tue, 22 Dec 2026 12:00:00 GMT</pubDate>
      </item>
      <item>
        <title>Unsafe story</title>
        <link>javascript:alert(1)</link>
        <description>This item must not enter the published feed because its destination is unsafe.</description>
      </item>
    </channel></rss>"""
    articles = fetcher.parse_rss_content(xml, "Example Source", "anime")
    assert len(articles) == 1
    article = articles[0]
    assert article["url"] == "https://example.com/anime-season"
    assert article["source"] == "Example Source"
    assert article["category"] == "anime"
    assert article["id"] == publisher.compute_article_id(article["url"])
    assert article["published_epoch"] > 0
    assert article["title_original"] == "Anime announces a new season"
    assert article["summary_original"].startswith("The studio confirmed")


def test_rss_parser_rejects_malformed_document():
    import pytest

    with pytest.raises(ValueError, match="Malformed RSS feed"):
        fetcher.parse_rss_content(b"this is not an RSS document", "Broken", "anime")


def test_publisher_deduplicates_and_keeps_higher_quality_story():
    base = {
        "title": "Frieren Season 2 announced",
        "published_at": "2026-12-22T12:00:00Z",
        "published_epoch": 1797940800,
        "summary": "Short summary.",
        "image": "",
    }
    enriched = {
        **base,
        "summary": "A substantially longer summary with useful context about the production, announcement, and expected release window.",
        "image": "https://cdn.example.com/frieren.jpg",
        "source": "Trusted source",
    }
    kept, removed = publisher.deduplicate_articles([base, enriched], threshold=0.8)
    assert removed == 1
    assert kept == [enriched]


def test_publisher_shard_schema_is_stable_and_normalizes_optional_fields():
    article = {
        "url": "https://example.com/story",
        "title_original": "Example Anime Story",
        "summary_original": "A useful summary",
        "source": "Example",
        "category": "anime",
        "published_at": "2026-12-22T12:00:00Z",
        "isNSFW": True,
        "genres": ["Action"],
        "work_info": [],
    }
    record = publisher.to_sharded_article(article)
    assert record["id"] == publisher.compute_article_id(article["url"])
    assert record["title"] == "Example Anime Story"
    assert record["title_ar"] == record["title"]
    assert record["summary_ar"] == record["summary"]
    assert record["is_adult"] is True
    assert record["work_info"] is None
    assert record["genres"] == ["Action"]
    index = publisher.to_index_record(article, "2026-12")
    assert index["month"] == "2026-12"
    assert set(index) == {
        "id", "title", "title_ar", "category", "genres", "month", "published_at"
    }
