"""Deterministic unit tests for scraper parsing, classification, and publishing."""

import json
import time
from datetime import datetime, timezone

from scraper import fetcher
from scraper import publisher
from scraper.classifier import classify_article, detect_nsfw, extract_genres, is_otaku_relevant


def test_classifier_prefers_specific_content_categories():
    assert classify_article("New donghua anime announced", "Chinese animation update") == "donghua"
    assert classify_article("New light novel release", "Novel adaptation news") == "novel"
    assert classify_article("New manhwa chapter", "Korean webtoon update") == "manhwa"
    assert classify_article("New manga chapter", "Japanese comic update") == "manga"
    assert classify_article("Anime season announced", "Studio confirms release") == "anime"
    assert classify_article("New manga series receives an anime adaptation", "TV anime production confirmed", default_category="manga") == "anime"
    assert classify_article("New series gets TV anime", "Production announced", default_category="manga") == "anime"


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


def test_publication_dates_are_consistent_and_undated_articles_are_rejected():
    now = datetime.now(timezone.utc)
    epoch, published_at = fetcher.parse_to_utc_epoch("2099-01-01T00:00:00Z")
    parsed = datetime.fromisoformat(published_at.replace("Z", "+00:00"))

    assert 0 < epoch <= int(now.timestamp()) + 2
    assert abs(epoch - int(parsed.timestamp())) <= 1
    assert abs((parsed - now).total_seconds()) <= 2
    assert fetcher.parse_to_utc_epoch(None) == (0, "")
    assert fetcher.parse_to_utc_epoch("not-a-valid-publication-date") == (0, "")

    fresh_epoch = int(now.timestamp())
    kept = fetcher.purge_old_articles([
        {"id": "fresh", "published_epoch": fresh_epoch},
        {"id": "numeric-string", "published_epoch": str(fresh_epoch)},
        {"id": "future-epoch", "published_epoch": fresh_epoch + 3600},
        {"id": "not-a-number", "published_epoch": "NaN"},
        {"id": "undated"},
        {"id": "malformed", "published_at": "not-a-valid-publication-date"},
        {"id": "old", "published_epoch": 1},
    ], max_age_seconds=72 * 3600)
    assert [article["id"] for article in kept] == ["fresh", "numeric-string", "future-epoch"]
    assert isinstance(kept[1]["published_epoch"], int)
    assert kept[2]["published_epoch"] <= int(datetime.now(timezone.utc).timestamp()) + 2
    assert abs(
        kept[2]["published_epoch"]
        - int(datetime.fromisoformat(kept[2]["published_at"].replace("Z", "+00:00")).timestamp())
    ) <= 1


def test_publisher_deduplicates_and_keeps_higher_quality_story():
    base = {
        "url": "https://source-a.example/frieren-season-2",
        "source": "Source A",
        "priority": 90,
        "title": "Frieren Season 2 release date announced",
        "title_original": "Frieren Season 2 release date announced",
        "published_at": "2026-12-22T12:00:00Z",
        "published_epoch": 1797940800,
        "summary": "Frieren Season 2 premiere date in March 2027.",
        "summary_original": "Frieren Season 2 premiere date in March 2027.",
        "work_info": {"anilist_id": 12345},
        "image": "",
    }
    enriched = {
        **base,
        "summary": "Frieren Season 2 premiere date in March 2027. A substantially longer summary with useful context about the production and expected release window.",
        "summary_original": "Frieren Season 2 premiere date in March 2027. A substantially longer summary with useful context about the production and expected release window.",
        "image": "https://cdn.example.com/frieren.jpg",
        "source": "Trusted source",
        "priority": 100,
    }
    kept, removed = publisher.deduplicate_articles([base, enriched], threshold=0.8)
    assert removed == 1
    assert len(kept) == 1
    assert kept[0]["image"] == enriched["image"]
    assert kept[0]["summary"] == enriched["summary"]
    assert kept[0]["priority"] == 100
    assert kept[0]["also_covered_by"]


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
        "id", "title", "title_ar", "category", "genres", "month", "published_at",
        "content_kind", "related_story_id",
    }


def test_canonical_url_compatibility_and_tracking_parameter_dedup():
    legacy_url = "https://example.test/story/123"
    tracked_url = "https://EXAMPLE.test/story/123/?utm_source=rss&fbclid=abc"
    assert publisher.canonicalize_url(tracked_url) == legacy_url
    legacy = {
        "url": legacy_url, "title_original": "The Clockwork Garden Season IV",
        "title": "The Clockwork Garden Season IV", "published_at": "2026-12-22T10:00:00Z",
        "published_epoch": 1797933600, "image": "",
    }
    incoming = {
        **legacy, "url": tracked_url, "image": "https://cdn.example.test/garden.jpg",
        "source": "Second source",
    }
    kept, removed = publisher.deduplicate_articles([legacy, incoming])
    assert removed == 1
    assert len(kept) == 1
    assert kept[0]["image"] == "https://cdn.example.test/garden.jpg"
    assert "season 4" in publisher.normalize_title_for_dedup("The Clockwork Garden Season IV")
    assert publisher.normalize_title_for_dedup("The Clockwork Garden Season IV") == publisher.normalize_title_for_dedup("The Clockwork Garden Season ٤")
    assert fetcher.normalize_title_for_cache("Clockwork Garden Season IV") == fetcher.normalize_title_for_cache("Clockwork Garden Season ٤")


def test_semantic_dedup_requires_same_work_event_entities_and_single_work():
    common = {
        "published_at": "2026-12-22T10:00:00Z", "published_epoch": 1797933600,
        "work_info": {"anilist_id": 88001},
    }
    first = {
        **common, "url": "https://ann.example/news/a", "source": "ANN",
        "title_original": "Medalist Movie release date announced",
        "summary_original": "Medalist Movie will premiere on March 12, 2027.",
    }
    second = {
        **common, "url": "https://corner.example/news/b", "source": "Anime Corner",
        "title_original": "Medalist Movie release date confirmed",
        "summary_original": "Medalist Movie is set to premiere on March 12, 2027.",
        "image": "https://cdn.example.test/medalist.jpg",
    }
    kept, removed = publisher.deduplicate_articles([first, second])
    assert removed == 1 and len(kept) == 1
    assert kept[0]["image"] == second["image"]

    teaser = {
        **common, "url": "https://a.example/teaser", "source": "ANN",
        "title_original": "Medalist teaser trailer released",
        "summary_original": "Medalist teaser trailer features the main cast.",
    }
    trailer = {
        **common, "url": "https://b.example/trailer", "source": "Anime Corner",
        "title_original": "Medalist main trailer released",
        "summary_original": "Medalist main trailer features the main cast.",
    }
    grouped = {
        **common, "url": "https://c.example/group", "source": "ANN",
        "title_original": "Medalist + Another Film main trailer released",
        "summary_original": "Medalist and Another Film share a new trailer.",
    }
    automatic = {
        **common, "url": "https://anilist.co/anime/88001", "source": "AniList",
        "title_original": "Medalist main trailer released",
        "summary_original": "Medalist main trailer features the main cast.",
    }
    result, removed = publisher.deduplicate_articles([teaser, trailer, grouped, automatic])
    assert removed == 0
    assert len(result) == 4


def test_work_title_extraction_uses_english_description_and_strips_generic_noise():
    short = "Tensura S4 announced"
    body = 'The fourth season of "That Time I Got Reincarnated as a Slime" is now in production.'
    assert fetcher.extract_series_title(short, body) == "That Time I Got Reincarnated as a Slime"
    assert fetcher.extract_series_title(
        "Clockwork S4 announced",
        "The Clockwork Garden will return for its fourth season.",
    ) == "The Clockwork Garden"
    assert fetcher.extract_series_title("How Not to Summon a Demon Lord ULT") == "How Not to Summon a Demon Lord"
    grouped = fetcher.extract_series_title_candidates(
        "Slime S4 + Clayman's Revenge",
        'Both "That Time I Got Reincarnated as a Slime" and "Clayman\'s Revenge" are discussed.',
    )
    assert len(grouped) >= 2
    assert len(fetcher.extract_series_title_candidates("The Glass Comet, The Clockwork Garden")) >= 2
    assert fetcher.extract_series_title(
        "The Clockwork Garden S2 teaser",
        'The upcoming "The Clockwork Garden" season two teaser has been confirmed.',
    ) == "The Clockwork Garden"


def test_anilist_match_rejects_wrong_season_and_ambiguous_titles():
    season_one = {
        "id": 8101, "format": "TV",
        "title": {"english": "The Clockwork Garden", "romaji": "Clockwork Garden"},
        "synonyms": ["Clockwork Garden"],
    }
    season_four = {
        "id": 8104, "format": "TV",
        "title": {"english": "The Clockwork Garden Season 4", "romaji": "Clockwork Garden 4"},
        "synonyms": [],
    }
    assert fetcher._pick_best_anilist_candidate(
        [season_one], "The Clockwork Garden Season 4", "The Clockwork Garden Season 4"
    ) is None
    assert fetcher._pick_best_anilist_candidate(
        [season_four], "The Clockwork Garden Season 4", "The Clockwork Garden Season 4"
    ) == season_four
    twin = {**season_four, "id": 8105}
    assert fetcher._pick_best_anilist_candidate(
        [season_four, twin], "The Clockwork Garden Season 4", "The Clockwork Garden Season 4"
    ) is None


def test_mal_v2_provider_is_independent_when_jikan_is_unavailable(monkeypatch):
    monkeypatch.setattr(fetcher, "_works_db", None)
    monkeypatch.setattr(fetcher, "_fetch_mal_v2_search", lambda title, endpoint: {
        "mal_id": 9901, "title": "The Clockwork Garden", "title_english": "The Clockwork Garden",
    })
    monkeypatch.setattr(fetcher, "_build_work_info_from_jikan", lambda item, endpoint: {
        "mal_id": item["mal_id"], "title_en": item["title_english"], "cover_image": None,
        "genres": [], "is_adult": False,
    })
    monkeypatch.setattr(fetcher, "fetch_jikan_metadata", lambda *args, **kwargs: None)
    result = fetcher.fetch_mal_metadata("The Clockwork Garden", category="anime")
    assert result["work_info"]["mal_id"] == 9901


def test_image_validation_cover_priority_og_fallback_and_translation_sanitizer(monkeypatch):
    assert not fetcher.is_valid_image_url("https://news.google.com/images/logo.png")
    assert not fetcher.is_valid_image_url("https://cdn.example.test/icon-32.png")
    assert not fetcher.is_valid_image_url("https://cdn.example.test/image.jpg?w=64")
    cover = "https://cdn.example.test/official-cover.jpg"
    media = {
        "id": 99001, "format": "TV",
        "title": {"english": "The Glass Comet", "romaji": "Glass Comet", "native": None},
        "coverImage": {"extraLarge": cover, "large": cover},
        "genres": [], "isAdult": False,
    }
    official = fetcher._build_work_info_from_anilist(media)
    assert official["cover_image"] == cover
    og = "https://cdn.example.test/article-og.jpg"
    articles = [
        {"url": "https://publisher.example/covered", "image": cover},
        {"url": "https://publisher.example/no-cover", "image": ""},
        {"url": "https://news.google.com/rss/articles/abc", "image": ""},
    ]
    context = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    session = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    context.__enter__.return_value = session
    monkeypatch.setattr(fetcher, "_build_og_session", lambda: context)
    calls = []
    def fake_og(sess, url, **kwargs):
        calls.append(url)
        return og, None
    monkeypatch.setattr(fetcher, "fetch_og_metadata", fake_og)
    cache = {}
    count = fetcher.apply_og_image_fallback(articles, cache, max_requests=1)
    assert count == 1
    assert articles[0]["image"] == cover
    assert articles[1]["image"] == og
    assert len(calls) == 1 and "news.google.com" not in calls[0]
    cleaned = fetcher.sanitize_translated_text("<p>مرحبا � []</p><script>bad residue</script> &nbsp;")
    assert "مرحبا" in cleaned and "�" not in cleaned and "<p>" not in cleaned
    assert "bad residue" not in cleaned

    failed_article = {"url": "https://publisher.example/dead", "image": ""}
    attempts = []
    monkeypatch.setattr(fetcher, "fetch_og_metadata", lambda *args, **kwargs: (attempts.append(args[1]) or None, None))
    failure_cache = {}
    fetcher.apply_og_image_fallback([failed_article], failure_cache, max_requests=1)
    fetcher.apply_og_image_fallback([failed_article], failure_cache, max_requests=1)
    assert attempts == ["https://publisher.example/dead"]


def test_rss_source_health_distinguishes_primary_fallback_and_failure(monkeypatch):
    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(fetcher, "_build_session", FakeSession)
    fetcher._SOURCE_HEALTH.clear()

    def primary_fails_then_fallback_works(_session, url, _name, _category):
        if url == "primary":
            raise ValueError("primary unavailable")
        return [{"id": "fallback-article"}]

    monkeypatch.setattr(fetcher, "_parse_rss_url", primary_fails_then_fallback_works)
    articles = fetcher.fetch_rss_source("primary", "Unit Source", "fallback", "anime")
    assert articles == [{"id": "fallback-article"}]
    assert fetcher._SOURCE_HEALTH["Unit Source"]["status"] == "fallback_ok"
    assert fetcher._SOURCE_HEALTH["Unit Source"]["items"] == 1

    monkeypatch.setattr(
        fetcher, "_parse_rss_url",
        lambda *_args: (_ for _ in ()).throw(ValueError("source unavailable")),
    )
    fetcher.fetch_rss_source("primary", "Broken Source", None, "anime")
    assert fetcher._SOURCE_HEALTH["Broken Source"]["status"] == "failed"


def test_remote_image_probe_requires_raster_signature_and_caches_results(monkeypatch):
    assert fetcher._has_raster_image_signature(b"\x89PNG\r\n\x1a\n" + b"0" * 24)
    assert fetcher._has_raster_image_signature(b"\xff\xd8\xff" + b"0" * 29)
    assert fetcher._has_raster_image_signature(b"RIFF" + b"0" * 4 + b"WEBP" + b"0" * 20)
    assert not fetcher._has_raster_image_signature(b"<html>not an image</html>")

    good = "https://cdn.example.test/good.png"
    broken = "https://cdn.example.test/broken.png"

    class FakeResponse:
        status_code = 206
        headers = {"Content-Type": "image/png; charset=binary"}

        def __init__(self, body):
            self.body = body
            self.closed = False

        def iter_content(self, chunk_size):
            assert chunk_size == 32
            yield self.body

        def close(self):
            self.closed = True

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    response = FakeResponse(b"\x89PNG\r\n\x1a\n" + b"0" * 24)
    monkeypatch.setattr(fetcher, "_build_og_session", FakeSession)
    monkeypatch.setattr(
        fetcher, "_request_with_safe_redirects",
        lambda *_args, **_kwargs: (response, good),
    )
    assert fetcher.verify_image_url(good)
    assert response.closed

    invalid_response = FakeResponse(b"<html>not an image</html>")
    invalid_response.headers = {"Content-Type": "text/html"}
    monkeypatch.setattr(
        fetcher, "_request_with_safe_redirects",
        lambda *_args, **_kwargs: (invalid_response, good),
    )
    assert not fetcher.verify_image_url(good)
    assert invalid_response.closed

    checked_urls = []

    def fake_verify(url):
        checked_urls.append(url)
        return url == good

    monkeypatch.setattr(fetcher, "verify_image_url", fake_verify)
    articles = [
        {"id": "good", "category": "anime", "image": good},
        {"id": "broken", "category": "anime", "image": broken},
    ]
    cache = {}
    checked, failed, deferred = fetcher.verify_article_images(articles, cache, max_requests=5)

    assert (checked, failed, deferred) == (2, 1, 0)
    assert articles[0]["image"] == good
    assert articles[1]["image"] == fetcher.CATEGORY_PLACEHOLDERS["anime"]
    assert set(checked_urls) == {good, broken}

    cached_broken = [{"id": "broken-again", "category": "anime", "image": broken}]
    checked, failed, deferred = fetcher.verify_article_images(cached_broken, cache, max_requests=5)
    assert (checked, failed, deferred) == (0, 1, 0)
    assert cached_broken[0]["image"] == fetcher.CATEGORY_PLACEHOLDERS["anime"]
    assert len(checked_urls) == 2


def test_works_db_persists_positive_alias_and_negative_cooldown(tmp_path, monkeypatch):
    from scraper import works_db
    monkeypatch.setattr(works_db, "DB_PATH", tmp_path / "works_db.json")
    monkeypatch.setattr(works_db, "_STATE", None)
    monkeypatch.setattr(works_db, "_ALIAS_INDEX", None)
    monkeypatch.setattr(works_db, "_DIRTY", False)
    works_db.put_work("anilist:anime", {
        "work_info": {
            "anilist_id": 77001, "mal_id": 77002, "title_en": "The Clockwork Garden",
            "title_romaji": "Clockwork Garden", "synonyms": ["Clockwork Bloom"],
        }
    }, search_title="The Clockwork Garden")
    works_db.put_miss("anilist:anime", "An Uncatalogued Work")
    works_db.save_db()
    monkeypatch.setattr(works_db, "_STATE", None)
    monkeypatch.setattr(works_db, "_ALIAS_INDEX", None)
    status, cached = works_db.get_by_title("anilist:anime", "The Clockwork Garden")
    assert status == "hit" and cached["work_info"]["anilist_id"] == 77001
    status, cached = works_db.get_by_title("anilist:anime", "An Uncatalogued Work")
    assert status == "miss" and cached is None
    assert works_db.match_title_in_text("anilist:anime", "News: Clockwork Bloom trailer") is not None
    cached_entry = works_db.load_db()["works"]["anilist:77001"]
    cached_entry["updated_at"] = 1
    assert works_db.match_title_in_text("anilist:anime", "News: Clockwork Bloom trailer") is None


def test_works_db_recovers_from_malformed_cache_values(tmp_path, monkeypatch):
    from scraper import works_db

    db_path = tmp_path / "works_db.json"
    db_path.write_text(
        json.dumps({"works": [], "aliases": "broken", "misses": None}),
        encoding="utf-8",
    )
    monkeypatch.setattr(works_db, "DB_PATH", db_path)
    monkeypatch.setattr(works_db, "_STATE", None)
    monkeypatch.setattr(works_db, "_ALIAS_INDEX", None)
    monkeypatch.setattr(works_db, "_DIRTY", False)

    state = works_db.load_db()
    assert state == works_db._empty_db()
    assert works_db.get_by_id("anilist:anime", "not-an-id") is None

    works_db.put_work(
        "anilist:anime",
        {"work_info": {"anilist_id": 88101, "synonyms": "Single Alias"}},
        search_title="Single Alias",
    )
    works_db.save_db()
    status, cached = works_db.get_by_title("anilist:anime", "Single Alias")
    assert status == "hit"
    assert cached["work_info"]["anilist_id"] == 88101
    assert "anilist:anime:s" not in works_db.load_db()["aliases"]

    entry = works_db.load_db()["works"]["anilist:88101"]
    entry["updated_at"] = "not-a-timestamp"
    assert not works_db._is_fresh(entry)
    entry["updated_at"] = int(time.time()) + 3600
    assert not works_db._is_fresh(entry)


def test_future_fictional_work_dedup_uses_work_id_and_event():
    shared = {
        "published_at": "2026-12-22T10:00:00Z", "published_epoch": 1797933600,
        "work_info": {"anilist_id": 99007},
    }
    one = {
        **shared, "url": "https://future.example/a", "source": "Source A",
        "title_original": "The Glass Comet key visual revealed",
        "summary_original": "The Glass Comet key visual features illustrator Mira Vale.",
    }
    two = {
        **shared, "url": "https://future.example/b", "source": "Source B",
        "title_original": "The Glass Comet new key visual revealed",
        "summary_original": "The Glass Comet key visual features illustrator Mira Vale.",
        "image": "https://cdn.example.test/glass-comet.jpg",
    }
    kept, removed = publisher.deduplicate_articles([one, two])
    assert removed == 1 and kept[0]["image"] == two["image"]


def test_semantic_dedup_accepts_shared_mal_id_and_rejects_conflicting_dates():
    first = {
        "url": "https://source-a.example/announcement",
        "source": "Source A",
        "title_original": "The Glass Comet release date announced",
        "summary_original": "The Glass Comet premieres on April 8, 2027.",
        "published_at": "2026-12-22T10:00:00Z", "published_epoch": 1797933600,
        "work_info": {"anilist_id": 99007, "mal_id": 99008},
    }
    same_work_other_provider = {
        **first,
        "url": "https://source-b.example/announcement",
        "source": "Source B",
        "work_info": {"mal_id": 99008},
        "summary_original": "The Glass Comet is set to premiere on April 8, 2027.",
        "image": "https://cdn.example.test/glass-comet.jpg",
    }
    kept, removed = publisher.deduplicate_articles([first, same_work_other_provider])
    assert removed == 1 and kept[0]["image"] == same_work_other_provider["image"]

    conflicting_date = {
        **same_work_other_provider,
        "url": "https://source-c.example/announcement",
        "summary_original": "The Glass Comet is set to premiere on April 9, 2027.",
    }
    kept, removed = publisher.deduplicate_articles([first, conflicting_date])
    assert removed == 0 and len(kept) == 2
