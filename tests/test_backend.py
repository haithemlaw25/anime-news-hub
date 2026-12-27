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
        "_allow_unregistered_priority": True,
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


def test_works_db_legacy_normalized_key_dual_lookup_preserves_data(tmp_path, monkeypatch):
    from scraper import works_db

    db_path = tmp_path / "works_db.json"
    now = int(time.time())
    # Exact key shape written by pre-change _norm() (un-negated character class) and old endpoint:mal_id key.
    legacy_payload = {
        "version": 1,
        "works": {
            "anime:65799": {
                "updated_at": now,
                "result": {
                    "work_info": {
                        "anilist_id": 221356,
                        "mal_id": 65799,
                        "title_en": "Tank Chair Season 2",
                        "title_native": "TANK CHAIR-戦車椅子- Season 2",
                    }
                },
            }
        },
        "aliases": {"anime:-戦車椅子-": "anime:65799"},
        "misses": {},
    }
    db_path.write_text(json.dumps(legacy_payload, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(works_db, "DB_PATH", db_path)
    monkeypatch.setattr(works_db, "_STATE", None)
    monkeypatch.setattr(works_db, "_ALIAS_INDEX", None)
    monkeypatch.setattr(works_db, "_DIRTY", False)

    assert works_db.get_by_id("anime", 65799)["work_info"]["anilist_id"] == 221356
    status, cached = works_db.get_by_title("anime", "TANK CHAIR-戦車椅子- Season 2")
    assert status == "hit"
    assert cached["work_info"]["mal_id"] == 65799

    # Confirm Arabic normalization works (regression test for double-escaped regex).
    assert works_db._norm("أنمي   جديد!") == "أنمي جديد"

    # Writing a new work must not drop the legacy work entry or alias key.
    works_db.put_work(
        "anime",
        {"work_info": {"anilist_id": 221356, "mal_id": 65799, "title_en": "Tank Chair Season 2"}},
        search_title="Tank Chair Season 2",
    )
    works_db.save_db()
    persisted = json.loads(db_path.read_text(encoding="utf-8"))
    assert "anime:65799" in persisted["works"]
    assert persisted["aliases"]["anime:-戦車椅子-"] == "anime:65799"
    assert persisted["aliases"]["anime:tank chair season 2"] == "anilist:221356"


def test_fetch_all_feeds_deduplicates_legacy_aliases_and_skips_google_news_mirrors(monkeypatch):
    from scraper import source_registry

    scheduled_rss = []
    scheduled_discovery = []

    monkeypatch.setattr(
        fetcher,
        "RSS_SOURCES",
        [
            ("https://news.google.com/rss/search?q=site:crunchyroll.com/news&hl=en-US", "Crunchyroll News", None, "anime"),
            ("https://news.google.com/rss/search?q=site:myanimelist.net/news+manga&hl=en-US", "MAL Manga", None, "manga"),
            ("https://news.google.com/rss/search?q=site:tapas.io&hl=en-US", "Tapas News", None, "manhwa"),
        ],
    )
    monkeypatch.setattr(
        fetcher,
        "enabled_verified_sources",
        lambda: [
            {
                "name": "MyAnimeList News",
                "rss_url": "https://myanimelist.net/rss/news.xml",
                "categories": ["anime", "manga"],
                "enabled": True,
                "fetch_mode": "verified_rss",
            }
        ],
    )
    monkeypatch.setattr(
        fetcher,
        "enabled_discovery_sources",
        lambda: [
            {
                "name": "Crunchyroll News EN",
                "url": "https://www.crunchyroll.com/news",
                "categories": ["anime", "donghua"],
                "enabled": True,
                "fetch_mode": "discover_rss_or_scrape",
            },
            {
                "name": "Crunchyroll News AR",
                "url": "https://www.crunchyroll.com/ar/news",
                "categories": ["anime", "donghua"],
                "enabled": True,
                "fetch_mode": "discover_rss_or_scrape",
            },
        ],
    )
    monkeypatch.setattr(fetcher, "fetch_anilist_announcements", lambda: [])

    def fake_rss(url, name, fallback, category):
        scheduled_rss.append((name, url))
        return []

    def fake_discover(source):
        scheduled_discovery.append(source["name"])
        return []

    monkeypatch.setattr(fetcher, "fetch_rss_source", fake_rss)
    monkeypatch.setattr(fetcher, "_fetch_discovered_source", fake_discover)

    fetcher.fetch_all_feeds_concurrently()

    # Legacy Crunchyroll News aliases to Crunchyroll News EN so discovery must NOT schedule it twice.
    assert "Crunchyroll News EN" not in scheduled_discovery
    assert "Crunchyroll News AR" in scheduled_discovery
    assert [name for name, _ in scheduled_rss].count("Crunchyroll News") == 1
    # Inconsistent legacy Google News mirror for MyAnimeList News is skipped in favor of direct verified RSS.
    assert ("MyAnimeList News", "https://myanimelist.net/rss/news.xml") in scheduled_rss
    assert all(name != "MAL Manga" for name, _ in scheduled_rss)
    # Tapas and disabled sources stay excluded.
    assert all("tapas" not in name.lower() for name, _ in scheduled_rss)
    assert source_registry.source_meta("Tapas")["enabled"] is False
    assert fetcher._SOURCE_HEALTH["MAL Manga"]["status"] == "legacy_google_news_skipped"
    assert fetcher._SOURCE_HEALTH["Crunchyroll News EN"]["status"] == "duplicate_skipped"
    assert fetcher._SOURCE_HEALTH["Tapas News"]["status"] == "disabled_by_registry"


def test_discovered_feed_cache_hit_expiry_and_corrupt_fallback(tmp_path, monkeypatch):
    cache_path = tmp_path / "discovered_feeds.json"
    source = {"name": "Example Site", "url": "https://example.org/news", "categories": ["anime"]}
    calls = []

    class DummyResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body

        def close(self):
            pass

    def fake_req(session, url, **kwargs):
        calls.append(url)
        if url == "https://example.org/news":
            html = b'<html><head><link rel="alternate" type="application/rss+xml" href="/feed.xml"></head></html>'
            return DummyResp(200, html), url
        return DummyResp(404, b""), url

    monkeypatch.setattr(fetcher, "DISCOVERED_FEEDS_CACHE_PATH", cache_path)
    monkeypatch.setattr(fetcher, "_request_with_safe_redirects", fake_req)
    monkeypatch.setattr(fetcher, "_read_limited_response", lambda resp, limit: resp._body)
    monkeypatch.setattr(fetcher, "_is_safe_http_url", lambda url: url.startswith("https://"))

    # First call probes network and caches found URL.
    assert fetcher._discover_alternate_feed(source) == "https://example.org/feed.xml"
    assert len(calls) == 1
    # Second call hits cache with zero network requests.
    assert fetcher._discover_alternate_feed(source) == "https://example.org/feed.xml"
    assert len(calls) == 1

    # Expire cached entry -> must re-probe.
    data = json.loads(cache_path.read_text(encoding="utf-8"))
    data["sources"]["Example Site"]["expires_at"] = 1
    cache_path.write_text(json.dumps(data), encoding="utf-8")
    assert fetcher._discover_alternate_feed(source) == "https://example.org/feed.xml"
    assert len(calls) == 2

    # Corrupt cache file -> falls back cleanly without crashing and re-probes.
    cache_path.write_text("{corrupt json", encoding="utf-8")
    assert fetcher._discover_alternate_feed(source) == "https://example.org/feed.xml"
    assert len(calls) == 3

    # Failure / no_feed_discovered caches negative result and returns [].
    missing = {"name": "No Feed Site", "url": "https://nofeed.example/", "categories": ["anime"]}
    assert fetcher._fetch_discovered_source(missing) == []
    assert len(calls) == 4
    saved = json.loads(cache_path.read_text(encoding="utf-8"))
    assert saved["sources"]["No Feed Site"]["status"] == "no_feed_discovered"
    assert saved["sources"]["No Feed Site"]["manual_selector_verification"] is True
    assert fetcher._discover_alternate_feed(missing) is None
    assert len(calls) == 4


def test_dropped_log_is_outside_public_and_preserves_retention(tmp_path, monkeypatch):
    from datetime import timedelta
    from scraper import relevance_filter

    repo_root = relevance_filter.Path(__file__).resolve().parent.parent
    public_dir = (repo_root / "public").resolve()
    assert public_dir not in relevance_filter.DEFAULT_DROPPED_LOG.resolve().parents
    assert "public" not in relevance_filter.DEFAULT_DROPPED_LOG.parts

    target = tmp_path / "data" / "debug" / "dropped_log.json"
    monkeypatch.setattr(relevance_filter, "DEFAULT_DROPPED_LOG", target)
    old_ts = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat().replace("+00:00", "Z")
    target.parent.mkdir(parents=True, exist_ok=True)
    seed = [{"timestamp": old_ts, "source": "Old", "title": "Expired", "url": "https://old.example", "reject_reason": "x"}]
    recent_ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    seed.extend(
        {"timestamp": recent_ts, "source": "Seed", "title": f"Item {i}", "url": f"https://s.example/{i}", "reject_reason": "r"}
        for i in range(505)
    )
    target.write_text(json.dumps(seed), encoding="utf-8")

    relevance_filter._append_drop(
        {"source": "PR Times", "title_original": "Promo Figure", "url": "https://prtimes.jp/x"},
        "pure_merch_promo_without_primary_event",
    )
    rows = json.loads(target.read_text(encoding="utf-8"))
    assert len(rows) == 500
    assert all(r["title"] != "Expired" for r in rows)
    assert rows[-1]["source"] == "PR Times"
    assert not (public_dir / "data" / "dropped_log.json").exists()


def test_pipeline_ordering_caps_jp_flood_protects_minorities_and_avoids_duplicate_translation(monkeypatch):
    base_epoch = int(time.time()) - 3600
    articles = []
    # Flood of high-priority JP news + exact same-language duplicates.
    for i in range(40):
        articles.append({
            "id": f"pr-{i}",
            "url": f"https://prtimes.jp/item/{i}",
            "source": "PR Times",
            "category": "anime",
            "lang": "ja",
            "priority": 94,
            "published_epoch": base_epoch + i,
            "published_at": "2026-12-27T18:00:00Z",
            "title_original": f"PR Times Unique Anime News Item {i}",
            "summary_original": "Announcement details.",
        })
        if i < 10:
            articles.append({
                "id": f"pr-dup-{i}",
                "url": f"https://prtimes.jp/mirror/{i}",
                "source": "PR Times",
                "category": "anime",
                "lang": "ja",
                "priority": 94,
                "published_epoch": base_epoch + i,
                "published_at": "2026-12-27T18:00:00Z",
                "title_original": f"PR Times Unique Anime News Item {i}",
                "summary_original": "Duplicate copy.",
            })
    for src, pri in (("Oricon News", 92), ("MANTANWEB", 91)):
        for i in range(30):
            articles.append({
                "id": f"{src}-{i}",
                "url": f"https://{src.lower().replace(' ', '')}.jp/{i}",
                "source": src,
                "category": "anime",
                "lang": "ja",
                "priority": pri,
                "published_epoch": base_epoch + i,
                "published_at": "2026-12-27T18:00:00Z",
                "title_original": f"{src} Anime News Story {i}",
                "summary_original": "Details.",
            })
    # Minority categories with lower priority.
    for cat, src in (("manhwa", "ChapterBrief"), ("donghua", "My Donghua Review"), ("novel", "LN-News")):
        for i in range(5):
            articles.append({
                "id": f"{cat}-{i}",
                "url": f"https://{cat}.example/{i}",
                "source": src,
                "category": cat,
                "lang": "en" if cat != "novel" else "ja",
                "priority": 60,
                "published_epoch": base_epoch - 1000 + i,
                "published_at": "2026-12-27T15:00:00Z",
                "title_original": f"Minority {cat} Update Number {i}",
                "summary_original": "Important update.",
            })

    translated_ids = []

    def fake_translate(items, groq_api_key="", max_translations=40):
        translated_ids.extend(a["id"] for a in items)
        return len(items)

    monkeypatch.setattr(fetcher, "translate_articles", fake_translate)
    monkeypatch.setattr(fetcher, "resolve_official_metadata", lambda cache, items: {})
    monkeypatch.setattr(fetcher, "deduplicate_articles", lambda items: (items, 0))

    result, stats = fetcher.run_selection_and_translation_pipeline(
        articles,
        max_articles=30,
        max_translations=40,
        max_per_source=10,
        source_caps={"pr times": 5, "oricon news": 5, "mantanweb": 5},
        category_floors={"manhwa": 5, "donghua": 5, "light_novel": 5, "novel": 5},
    )

    assert len(result) == 30
    assert stats["pre_dedup_removed"] == 10
    assert all(not tid.startswith("pr-dup-") for tid in translated_ids)
    assert len(translated_ids) == len(set(translated_ids))
    assert sum(1 for a in result if a["source"] == "PR Times") <= 5
    assert sum(1 for a in result if a["source"] == "Oricon News") <= 5
    assert sum(1 for a in result if a["source"] == "MANTANWEB") <= 5
    assert sum(1 for a in result if a["category"] == "manhwa") == 5
    assert sum(1 for a in result if a["category"] == "donghua") == 5
    assert sum(1 for a in result if a["category"] == "novel") == 5


def test_unregistered_source_priority_is_clamped_to_ceiling():
    spoofed = {
        "id": "spoof-1",
        "url": "https://unknown-blog.example/post",
        "source": "Totally Unknown Blog",
        "priority": 100,
        "title_original": "Spoofed Story With High Priority",
        "summary_original": "Claims priority 100.",
        "published_epoch": int(time.time()) - 60,
        "published_at": "2026-12-27T19:00:00Z",
    }
    assert publisher._source_priority(spoofed) == 50
    kept, _ = publisher.deduplicate_articles([spoofed])
    assert kept[0]["priority"] == 50

    registered = {
        "id": "reg-1",
        "url": "https://natalie.mu/comic/news/123456",
        "source": "Comic Natalie",
        "priority": 100,
        "title_original": "Comic Natalie Official Story",
        "summary_original": "Official report.",
        "published_epoch": int(time.time()) - 60,
        "published_at": "2026-12-27T19:00:00Z",
    }
    assert publisher._source_priority(registered) == 100


def test_read_html_head_stops_at_head_close_on_heavy_page():
    class ChunkedResp:
        def __init__(self, chunks):
            self._chunks = chunks
            self.consumed = 0

        def iter_content(self, chunk_size=16384):
            for ch in self._chunks:
                self.consumed += 1
                yield ch

    resp = ChunkedResp([
        b'<html><head><link rel="alternate" type="application/rss+xml" href="/feed.xml"></head>',
        b"<body>" + b"x" * (400 * 1024) + b"</body></html>",
        b"extra-never-read",
    ])
    head = fetcher._read_html_head(resp, max_bytes=256 * 1024)
    assert b"/feed.xml" in head
    assert resp.consumed == 1


def test_candidate_feed_urls_adds_locale_fallback_for_root_relative_href():
    cands = fetcher._candidate_feed_urls("https://me.ign.com/ar/anime-2", "/anime-2.xml")
    assert cands == [
        "https://me.ign.com/anime-2.xml",
        "https://me.ign.com/ar/anime-2.xml",
    ]
    assert fetcher._candidate_feed_urls("https://example.com/news", "/feed.xml") == [
        "https://example.com/feed.xml"
    ]


def test_pr_times_rdf_rss1_parses_and_filters_corporate_noise_before_cap():
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    corporate_items = "\n".join(
        f"""
        <item rdf:about="https://prtimes.jp/main/html/rd/p/000{i}.html">
          <title>New Office Chair Launch #{i}</title>
          <link>https://prtimes.jp/main/html/rd/p/000{i}.html</link>
          <description>Ergonomic furniture retail announcement number {i}.</description>
          <dc:date>{now_iso}</dc:date>
        </item>"""
        for i in range(25)
    )
    anime_item = f"""
        <item rdf:about="https://prtimes.jp/main/html/rd/p/99999.html">
          <title>新作TVアニメ「星屑の庭」第2期制作決定＆PV公開</title>
          <link>https://prtimes.jp/main/html/rd/p/99999.html</link>
          <description>TVアニメ第2期の制作決定と最新キービジュアルを公開。</description>
          <dc:date>{now_iso}</dc:date>
        </item>"""
    rdf_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rdf:RDF
      xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
      xmlns="http://purl.org/rss/1.0/"
      xmlns:dc="http://purl.org/dc/elements/1.1/">
      <channel rdf:about="https://prtimes.jp/">
        <title>PR TIMES</title>
        <link>https://prtimes.jp/</link>
        <description>PR TIMES feed</description>
      </channel>
      {corporate_items}
      {anime_item}
    </rdf:RDF>""".encode("utf-8")

    parsed = fetcher.parse_rss_content(rdf_xml, "PR Times", "anime")
    assert len(parsed) == 1
    item = parsed[0]
    assert "星屑の庭" in item["title_original"]
    assert item["url"] == "https://prtimes.jp/main/html/rd/p/99999.html"
    assert item["summary_original"]
    assert item["published_epoch"] > 0 and item["published_at"]


def test_filter_and_bound_feed_articles_drops_old_archive_entries_newest_first():
    now_epoch = int(time.time())
    articles = [
        {"id": "old", "published_epoch": now_epoch - 60 * 86400, "title_original": "Old archive item"},
        {"id": "mid", "published_epoch": now_epoch - 5 * 86400, "title_original": "Recent item"},
        {"id": "new", "published_epoch": now_epoch - 3600, "title_original": "Newest item"},
    ]
    bounded = fetcher.filter_and_bound_feed_articles(articles, max_age_seconds=30 * 86400, now_epoch=now_epoch)
    assert [a["id"] for a in bounded] == ["new", "mid"]


def test_targeted_list_parsers_and_layout_changed_degradation():
    today_label = datetime.now(timezone.utc).strftime("%b %d, %Y")
    yen_html = f"""
    <html><body>
      <div class="feat-news-inner-txt">
        <p class="paragraph">Posted {today_label} by Editor</p>
        <h3>Exciting New Light Novel License</h3>
        <p class="paragraph">A brand-new fantasy light novel series is coming next year.</p>
        <a class="view-link" href="/news/exciting-new-license">Read more</a>
      </div>
    </body></html>""".encode("utf-8")
    yen_items = fetcher.parse_yen_press_list(yen_html, "Yen Press", "https://yenpress.com/news", category="novel")
    assert len(yen_items) == 1
    assert yen_items[0]["title_original"] == "Exciting New Light Novel License"
    assert yen_items[0]["url"] == "https://yenpress.com/news/exciting-new-license"
    assert fetcher.parse_yen_press_list(b"<html><body><div>changed</div></body></html>", "Yen Press", "https://yenpress.com/news") == []

    today_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    nb_html = f"""
    <html><body>
      <article class="nb3-row">
        <a class="nb3-thumb" href="/blog/new-novel-vol-8" aria-label="New Novel Vol. 8 Announced">
          <img src="/images/hero.webp" alt="Hero">
        </a>
        <time datetime="{today_iso}">Today</time>
        <p>Volume 8 concludes the main story arc.</p>
      </article>
    </body></html>""".encode("utf-8")
    nb_items = fetcher.parse_novelbrief_list(nb_html)
    assert len(nb_items) == 1
    assert nb_items[0]["title_original"] == "New Novel Vol. 8 Announced"
    assert fetcher.parse_novelbrief_list(b"<html><body><p>changed</p></body></html>") == []


def test_request_with_safe_redirects_enforces_deadline(monkeypatch):
    import requests
    monkeypatch.setattr(fetcher, "_is_public_http_url", lambda url: True)
    session = fetcher._build_session(max_retries=0)
    with __import__("pytest").raises(requests.Timeout, match="deadline"):
        fetcher._request_with_safe_redirects(session, "https://example.com/", deadline=time.monotonic() - 1.0)


def test_dedup_merge_unions_specialty_categories_from_secondary_source():
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    now_ep = int(time.time())
    general = {
        "id": "gen-1",
        "url": "https://www.animenewsnetwork.com/news/2026-12-27/solo-example/.123",
        "source": "Anime News Network - News",
        "priority": 96,
        "lang": "en",
        "category": "anime",
        "title_original": "Crimson Tower Key Visual Revealed",
        "summary_original": "Crimson Tower reveals a new key visual ahead of premiere.",
        "published_at": now_iso,
        "published_epoch": now_ep,
        "work_info": {"anilist_id": 555001},
    }
    specialty = {
        **general,
        "id": "spec-1",
        "url": "https://www.animenewsnetwork.com/views/korean/crimson-tower/.456",
        "source": "ANN - K-Comics",
        "priority": 91,
        "category": "manhwa",
    }
    kept, removed = publisher.deduplicate_articles([specialty, general])
    assert removed == 1
    assert len(kept) == 1
    winner = kept[0]
    assert winner["source"] == "Anime News Network - News"
    assert winner["category"] == "anime"
    assert "anime" in winner["categories"] and "manhwa" in winner["categories"]
    sharded = publisher.to_sharded_article(winner)
    assert "manhwa" in sharded["categories"]
    assert fetcher._article_matches_category(winner, "manhwa") is True

    # Also test donghua specialty preserved under Anime Corner
    ac_gen = {
        **general,
        "id": "ac-1",
        "url": "https://animecorner.me/cloud-chronicles-trailer/",
        "source": "Anime Corner",
        "priority": 89,
        "category": "anime",
        "title_original": "Cloud Chronicles Official Trailer Released",
        "summary_original": "Cloud Chronicles releases a new official trailer.",
        "work_info": {"anilist_id": 555002},
    }
    ac_donghua = {
        **ac_gen,
        "id": "ac-d-1",
        "url": "https://animecorner.me/donghua/cloud-chronicles-trailer/",
        "source": "Anime Corner - Donghua",
        "priority": 88,
        "category": "donghua",
    }
    kept2, removed2 = publisher.deduplicate_articles([ac_donghua, ac_gen])
    assert removed2 == 1
    assert "donghua" in kept2[0]["categories"]
    assert fetcher._article_matches_category(kept2[0], "donghua") is True

    # Also verify general -> specialty promotion when winner category is "general".
    generic = {**general, "id": "generic-1", "category": "general", "categories": ["general"]}
    ln_sec = {**specialty, "id": "ln-1", "source": "LN-News", "priority": 98, "category": "light_novel"}
    # Give generic higher priority via registered source or merge directly:
    publisher._merge_duplicate_anchor(generic, ln_sec)
    assert generic["category"] == "light_novel"
    assert "light_novel" in generic["categories"]


def test_honeys_anime_disabled_due_to_expired_tls():
    from scraper import source_registry
    meta = source_registry.source_meta("Honey's Anime")
    assert meta["enabled"] is False
    assert "Honey's Anime" not in {s["name"] for s in source_registry.enabled_verified_sources()}


def test_mangaupdates_api_entries_are_tagged_tracker(monkeypatch):
    class FakeResp:
        status_code = 200
        def json(self):
            return {
                "results": [{
                    "record": {
                        "title": "Example Manhwa Tracker Entry",
                        "url": "https://www.mangaupdates.com/series/abc123/example",
                        "last_updated": {"as_rfc3339": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")},
                        "description": "Tracker test record.",
                        "type": "Manhwa",
                        "image": {"url": {"original": ""}},
                        "bayesian_rating": 7.8,
                    }
                }]
            }
        def close(self):
            pass

    class FakeSession:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, *args, **kwargs): return FakeResp()

    monkeypatch.setattr(fetcher, "_build_session", lambda max_retries=0: FakeSession())
    items = fetcher._fetch_mangaupdates_api({"name": "MangaUpdates", "priority": 55, "lang": "en"})
    assert len(items) == 1
    assert items[0]["content_kind"] == "tracker"
    assert items[0]["category"] == "manhwa"


def test_fetcher_and_relevance_filter_import_when_scraper_is_sys_path_zero():
    import os
    import subprocess
    import sys
    from pathlib import Path

    repo_root = Path(__file__).resolve().parent.parent
    scraper_dir = repo_root / "scraper"
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}

    # Simulate `python scraper/fetcher.py` (sys.path[0] == scraper/, repo root absent, main() not called).
    probe = f"""
import importlib.util, sys
repo = {str(repo_root)!r}
scraper = {str(scraper_dir)!r}
sys.path = [p for p in sys.path if p not in (repo, "")]
sys.path.insert(0, scraper)
spec = importlib.util.spec_from_file_location("fetcher_direct", scraper + "/fetcher.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
assert callable(mod.evaluate_relevance)
assert mod._works_db is not None
assert mod._works_db.__name__ == "scraper.works_db"
"""
    res = subprocess.run(
        [sys.executable, "-I", "-c", probe],
        cwd=str(scraper_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"

    # Also verify standalone import of relevance_filter with only scraper/ on sys.path.
    rf_probe = f"""
import sys
repo = {str(repo_root)!r}
scraper = {str(scraper_dir)!r}
sys.path = [p for p in sys.path if p not in (repo, "")]
sys.path.insert(0, scraper)
import relevance_filter
assert callable(relevance_filter.extract_event)
assert callable(relevance_filter.evaluate_relevance)
"""
    res_rf = subprocess.run(
        [sys.executable, "-I", "-c", rf_probe],
        cwd=str(scraper_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res_rf.returncode == 0, f"stdout={res_rf.stdout}\nstderr={res_rf.stderr}"


def test_source_meta_empty_url_does_not_match_comic_natalie():
    from scraper import source_registry
    meta = source_registry.source_meta("Tapas News", "")
    assert meta["name"] == "Tapas News"
    assert meta["priority"] == 50
    assert meta["fetch_mode"] == "legacy"
    meta2 = source_registry.source_meta("Manga Bookshelf")
    assert meta2["name"] == "Manga Bookshelf"
    assert meta2["priority"] == 50


def test_translator_reuses_discovered_providers_and_long_429_cooldown(monkeypatch):
    from scraper import translator

    translator.reset_provider_circuit_breakers()
    groq_calls = []
    gemini_calls = []
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(translator, "discover_groq_models", lambda k: groq_calls.append(k) or ["qwen/qwen3-32b"])
    monkeypatch.setattr(translator, "discover_gemini_models", lambda k: gemini_calls.append(k) or ["gemini-2.5-flash"])

    p1 = translator._discover_active_providers(groq_api_key="test-groq-key")
    p2 = translator._discover_active_providers(groq_api_key="test-groq-key")
    assert p1 == p2
    assert len(groq_calls) == 1
    assert len(gemini_calls) == 1

    translator.mark_model_cooldown("groq", "qwen/qwen3-32b", duration=translator.RATE_LIMIT_COOLDOWN_SECONDS)
    assert translator.RATE_LIMIT_COOLDOWN_SECONDS >= 300.0
    assert translator.is_model_in_cooldown("groq", "qwen/qwen3-32b") is True
    translator.reset_provider_circuit_breakers()


def test_discovered_feeds_manifest_in_repo_has_no_negative_cache_entries():
    from pathlib import Path
    manifest = Path(__file__).resolve().parent.parent / "data" / "cache" / "discovered_feeds.json"
    if manifest.exists():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        negatives = [k for k, v in (data.get("sources") or {}).items() if v.get("status") != "found"]
        assert negatives == [], f"Found committed negative cache entries: {negatives}"


def test_genre_and_demographic_extraction_and_feed_preservation():
    from scraper.classifier import extract_demographics, extract_genres
    from scraper import publisher

    # The 4 previously collapsed AniList genres must now stay distinct (and come first)
    assert extract_genres("New Mecha Series", "Mobile Suit Gundam trailer", anilist_genres=["Mecha"])[0] == "Mecha"
    assert extract_genres("Magic Show", "Magical girl returns", anilist_genres=["Mahou Shoujo"])[0] == "Mahou Shoujo"
    assert extract_genres("Album News", "Opening theme song revealed", anilist_genres=["Music"])[0] == "Music"
    assert extract_genres("Dark Show", "Psychological thriller survival game", anilist_genres=["Thriller"])[0] == "Thriller"

    # Conservative keyword fallbacks work without AniList metadata
    assert "Mecha" in extract_genres("Mobile Suit Gundam RG XARX-ZERO Premieres April 2027", "")
    assert "Music" in extract_genres('Voice Actor Hina Aoki Drops New Music Video "Arena A5"', "")
    assert "Mahou Shoujo" in extract_genres("New Precure magical girl anime announced", "")
    assert "Thriller" in extract_genres("New psychological thriller survival game anime", "")

    # Demographics extraction from tags/synonyms and works
    assert "Shounen" in extract_demographics("Black Clover Final Season Announced", "")
    assert "Shounen" in extract_demographics("Blue Box Anime Gets 3rd Season", "")
    assert "Shounen" in extract_demographics("New series", "", raw_demographics=["Shonen"])
    assert "Shoujo" in extract_demographics("New series", "", raw_demographics=["Shojo"])
    assert "Seinen" in extract_demographics("Vagabond Manga Return", "")
    assert "Josei" in extract_demographics("Chihayafuru Finale", "")

    # publisher.to_sharded_article preserves compact demographics from article or work_info
    art = {
        "url": "https://example.test/gundam-demo",
        "title": "Mobile Suit Gundam RG XARX-ZERO",
        "summary": "Mecha anime trailer",
        "source": "Example",
        "category": "anime",
        "published_at": "2026-12-22T12:00:00Z",
        "genres": ["Mecha", "Action"],
        "work_info": {"genres": ["Mecha"], "demographics": ["Shounen"]},
    }
    record = publisher.to_sharded_article(art)
    assert record["genres"] == ["Mecha", "Action"]
    assert record["demographics"] == ["Shounen"]

    # Articles without demographics stay compact (no empty demographics key added)
    plain = {
        "url": "https://example.test/plain",
        "title": "Plain Anime Story",
        "summary": "Story details",
        "source": "Example",
        "category": "anime",
        "published_at": "2026-12-22T12:00:00Z",
        "genres": ["Action"],
        "work_info": None,
    }
    plain_record = publisher.to_sharded_article(plain)
    assert "demographics" not in plain_record


def test_quarantine_logging_summarizes_per_source():
    import logging

    records = []

    class _Capture(logging.Handler):
        def emit(self, record):
            records.append(record)

    target_logger = logging.getLogger("anime_news_fetcher")
    handler = _Capture(level=logging.INFO)
    target_logger.addHandler(handler)
    old_level = target_logger.level
    target_logger.setLevel(logging.INFO)
    try:
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        items = "\n".join(
            f"<item><title>Office Chair #{i}</title><link>https://prtimes.jp/p/{i}</link><description>Furniture.</description><pubDate>{now_iso}</pubDate></item>"
            for i in range(10)
        )
        xml = f'<?xml version="1.0"?><rss version="2.0"><channel><title>PR</title>{items}</channel></rss>'.encode("utf-8")
        parsed = fetcher.parse_rss_content(xml, "PR Times", "anime")
    finally:
        target_logger.removeHandler(handler)
        target_logger.setLevel(old_level)
    assert parsed == []
    info_msgs = [r.getMessage() for r in records if r.levelno == logging.INFO and "Quarantined" in r.getMessage()]
    assert len(info_msgs) == 1
    assert "Quarantined 10 item(s) from PR Times" in info_msgs[0]
