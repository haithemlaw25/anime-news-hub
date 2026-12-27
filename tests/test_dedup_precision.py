"""Golden precision suite for conservative multilingual event deduplication."""
import json
import time
from datetime import datetime, timedelta, timezone

from scraper import publisher, works_db
from scraper.event_extractor import classify_pair, extract_event
from scraper.relevance_filter import evaluate_relevance
from scraper.source_registry import SOURCE_REGISTRY, source_meta


def _stamp(hours_ago=1):
    dt = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
    return int(dt.timestamp()), dt.isoformat().replace("+00:00", "Z")


def _article(title, *, work_id=501, priority=90, hours_ago=1, source="ANN", lang="en",
             title_en="Example Series", title_native="例作品", summary=""):
    epoch, published_at = _stamp(hours_ago)
    return {
        "id": f"{source}-{title[:12]}-{hours_ago}",
        "url": f"https://{source.lower().replace(' ', '-')}.example/{abs(hash((title, hours_ago)))%1000000}",
        "source": source,
        "priority": priority,
        "lang": lang,
        "title_original": title,
        "summary_original": summary,
        "published_epoch": epoch,
        "published_at": published_at,
        "work_info": {
            "anilist_id": work_id,
            "title_en": title_en,
            "title_native": title_native,
            "title_romaji": title_en,
            "synonyms": [title_en, title_native],
        } if work_id is not None else None,
    }


def test_same_work_different_event_is_never_merged():
    delayed = _article(
        "Alya Sometimes Hides Her Feelings in Russian Season 2 Delayed to 2027",
        work_id=101, title_en="Alya Sometimes Hides Her Feelings in Russian",
        title_native="時々ボソッとロシア語でデレる隣のアーリャさん",
    )
    volume = _article(
        "Alya Sometimes Hides Her Feelings in Russian Light Novel Volume 12 Cover Revealed",
        work_id=101, title_en="Alya Sometimes Hides Her Feelings in Russian",
        title_native="時々ボソッとロシア語でデレる隣のアーリャさん",
    )
    result = classify_pair(volume, delayed)
    assert result["decision"] in {"SEPARATE", "LINK_RELATED"}
    assert result["decision"] != "MERGE"
    assert "event_type_conflict" in result["vetoes"] or "medium_conflict" in result["vetoes"]


def test_adjacent_chapter_numbers_trigger_slot_veto():
    a = _article("One Piece Chapter 1150 Preview", work_id=102, title_en="One Piece")
    b = _article("One Piece Chapter 1151 Preview", work_id=102, title_en="One Piece")
    result = classify_pair(b, a)
    assert result["decision"] == "SEPARATE"
    assert "slot_conflict:chapter_num" in result["vetoes"]


def test_main_series_and_spinoff_are_separate():
    main = _article("Solo Leveling Season 2 Trailer", work_id=103, title_en="Solo Leveling")
    spin = _article(
        "Solo Leveling: Ragnarok Manhwa Chapter 50 Released",
        work_id=104, title_en="Solo Leveling: Ragnarok", title_native="나 혼자만 레벨업: 라그나로크",
    )
    result = classify_pair(spin, main)
    assert result["decision"] == "SEPARATE"
    assert "work_id_conflict" in result["vetoes"]
    assert "medium_conflict" in result["vetoes"]


def test_pv1_and_pv2_followup_after_12_hours_are_separate():
    teaser = _article("Example Anime Teaser PV1", work_id=105, hours_ago=96)
    main = _article("Example Anime Main Trailer PV2", work_id=105, hours_ago=24)
    result = classify_pair(main, teaser)
    assert result["decision"] == "SEPARATE"
    assert "slot_conflict:pv_num" in result["vetoes"]


def test_merch_and_season_announcement_are_separate():
    merch = _article("Frieren Scale Figure Pre-Order Opens", work_id=106, title_en="Frieren")
    season = _article("Frieren Season 2 Announces Broadcast Date", work_id=106, title_en="Frieren")
    result = classify_pair(season, merch)
    assert result["decision"] == "SEPARATE"
    assert "event_type_conflict" in result["vetoes"]


def test_true_japanese_english_duplicate_merges_to_higher_priority():
    jp = _article(
        "【速報】例作品 第2期 アニメ化決定", work_id=107, priority=100,
        source="Comic Natalie", lang="ja", title_en="Example Series", title_native="例作品",
    )
    en = _article(
        "Example Series Season 2 Anime Adaptation Announced", work_id=107, priority=96,
        source="Anime News Network - News", lang="en", title_en="Example Series", title_native="例作品",
    )
    result = classify_pair(en, jp)
    assert result["decision"] == "MERGE"
    assert result["reason"] == "cross_language_structured"
    assert "example" not in " ".join(result["masked_candidate"])
    kept, removed = publisher.deduplicate_articles([en, jp])
    assert removed == 1
    assert len(kept) == 1
    assert kept[0]["priority"] == 100
    assert any(x["source"] == "Anime News Network - News" for x in kept[0]["also_covered_by"])


def test_crunchyroll_tie_keeps_earlier_primary_and_official_arabic_fields():
    en = _article(
        "Example Series Season 2 Anime Adaptation Announced",
        work_id=109, priority=93, hours_ago=12, source="Crunchyroll News EN",
    )
    en["title_ar"] = "إعلان اقتباس الموسم الثاني من السلسلة"
    en["summary_ar"] = "ملخص مترجم آلياً"
    ar = _article(
        "Example Series Season 2 Anime Adaptation Announced",
        work_id=109, priority=93, hours_ago=4, source="Crunchyroll News AR", lang="ar",
    )
    ar["title_ar"] = "كرانشي رول: الإعلان العربي الرسمي عن الموسم الثاني"
    ar["summary_ar"] = "النص العربي الأصلي من كرانشي رول"
    kept, removed = publisher.deduplicate_articles([ar, en])
    assert removed == 1
    assert len(kept) == 1
    assert kept[0]["source"] == "Crunchyroll News EN"
    assert kept[0]["title_ar"] == ar["title_ar"]
    assert kept[0]["summary_ar"] == ar["summary_ar"]
    assert any(x["source"] == "Crunchyroll News AR" for x in kept[0]["also_covered_by"])


def test_compatible_launch_bundle_with_same_work_and_year_can_merge():
    a = _article(
        "Example Anime Releases New Trailer and Reveals Summer 2027 Premiere",
        work_id=108, hours_ago=8, title_en="Example Anime",
    )
    b = _article(
        "Example Anime Reveals Summer 2027 Premiere Date and Key Visual",
        work_id=108, hours_ago=2, title_en="Example Anime",
    )
    result = classify_pair(b, a)
    assert result["decision"] in {"MERGE", "LINK_RELATED"}
    assert result["decision"] != "SEPARATE"


def test_pr_times_known_work_rescue_and_pure_merch_quarantine(tmp_path):
    meta = source_meta("PR Times")
    known = {
        "source": "PR Times",
        "title_original": "Oshi no Ko Announces Special Stage Event",
        "summary_original": "A stage event has been confirmed for the upcoming season.",
        "url": "https://prtimes.jp/main/html/rd/p/000000001.000000001.html",
    }
    allowed, kind, reason = evaluate_relevance(known, source_meta=meta, known_work=True, dropped_log_path=tmp_path / "dropped_log.json")
    assert allowed is True
    assert reason == "known_work_allowlist"

    pure_merch = {
        "source": "PR Times",
        "title_original": "Oshi no Ko Perfume and Cafe Collaboration",
        "summary_original": "A limited fragrance and cafe campaign is announced.",
        "url": "https://prtimes.jp/main/html/rd/p/000000002.000000001.html",
    }
    allowed, kind, reason = evaluate_relevance(
        pure_merch, source_meta=meta, known_work=True,
        dropped_log_path=tmp_path / "dropped_log.json",
    )
    assert allowed is False
    assert reason == "pure_merch_promo_without_primary_event"
    log = json.loads((tmp_path / "dropped_log.json").read_text(encoding="utf-8"))
    assert len(log) == 1
    assert log[0]["source"] == "PR Times"
    assert log[0]["reject_reason"] == reason


def test_mixed_promo_and_major_announcement_is_allowed():
    article = {
        "source": "PR Times",
        "title_original": "Example Anime Announces Season 2 and Pop-Up Cafe Collaboration",
        "summary_original": "The second season is confirmed alongside a promotional cafe.",
        "url": "https://prtimes.jp/example",
    }
    allowed, kind, reason = evaluate_relevance(article, source_meta=source_meta("PR Times"), known_work=False)
    assert allowed is True
    assert kind == "news"


def test_reddit_flair_gate_allows_news_and_rejects_discussion_without_tier12_link(tmp_path):
    meta = source_meta("Reddit r/Donghua")
    approved = {
        "source": "Reddit r/Donghua",
        "title_original": "[News] New Donghua Trailer Announced",
        "summary_original": "Official trailer details.",
        "tags": ["News"],
        "url": "https://www.reddit.com/r/Donghua/comments/123/news/",
    }
    allowed, _, _ = evaluate_relevance(approved, source_meta=meta, known_work=False, dropped_log_path=tmp_path / "drops.json")
    assert allowed is True

    discussion = {
        "source": "Reddit r/Donghua",
        "title_original": "[Discussion] Which Donghua should I watch?",
        "summary_original": "Let's discuss recommendations.",
        "tags": ["Discussion"],
        "url": "https://www.reddit.com/r/Donghua/comments/124/discussion/",
    }
    allowed, _, reason = evaluate_relevance(
        discussion, source_meta=meta, known_work=False, dropped_log_path=tmp_path / "drops.json",
    )
    assert allowed is False
    assert reason == "reddit_denied_flair_without_tier12_link"

    linked = dict(discussion)
    linked["links"] = ["https://www.animenewsnetwork.com/news/official-donghua-announcement"]
    allowed, _, _ = evaluate_relevance(linked, source_meta=meta, known_work=False, dropped_log_path=tmp_path / "drops.json")
    assert allowed is True


def test_reviews_trackers_rankings_and_merch_are_isolated_not_silently_dropped(tmp_path):
    review = {"source": "ANN - Reviews", "title_original": "A Quiet Film Review", "url": "https://example.com/review"}
    allowed, kind, _ = evaluate_relevance(review, source_meta=source_meta("ANN - Reviews"), known_work=False, dropped_log_path=tmp_path / "drops.json")
    assert allowed and kind == "review"

    tracker = {"source": "MangaUpdates", "title_original": "Release tracker entry", "url": "https://example.com/tracker"}
    allowed, kind, _ = evaluate_relevance(tracker, source_meta=source_meta("MangaUpdates"), known_work=False, dropped_log_path=tmp_path / "drops.json")
    assert allowed and kind == "tracker"

    ranking = {"source": "Oricon News", "title_original": "Anime sales ranking updated", "url": "https://oricon.co.jp/example"}
    allowed, kind, _ = evaluate_relevance(ranking, source_meta=source_meta("Oricon News"), known_work=False, dropped_log_path=tmp_path / "drops.json")
    assert allowed and kind == "ranking"

    merch = {"source": "Tokyo Otaku Mode", "title_original": "Frieren Scale Figure Pre-Order Opens", "url": "https://otakumode.com/example"}
    allowed, kind, _ = evaluate_relevance(merch, source_meta=source_meta("Tokyo Otaku Mode"), known_work=False, dropped_log_path=tmp_path / "drops.json")
    assert allowed and kind == "merch"


def test_anchor_only_comparison_prevents_transitive_merge():
    a = _article(
        "Example Anime Season 2 Trailer", work_id=110, priority=100, hours_ago=10, source="Anchor A",
        summary="The production committee confirms a planned premiere in 2027.",
    )
    a["_allow_unregistered_priority"] = True
    b = _article(
        "Example Anime Season 2 Trailer", work_id=110, priority=90, hours_ago=8, source="Secondary B",
        summary="A trailer has been released for the upcoming second season.",
    )
    b["_allow_unregistered_priority"] = True
    c = _article(
        "Example Anime Season 2 Trailer", work_id=110, priority=80, hours_ago=6, source="Candidate C",
        summary="The production committee confirms a planned premiere in 2028.",
    )
    c["_allow_unregistered_priority"] = True
    ab = classify_pair(b, a)
    bc = classify_pair(c, b)
    ac = classify_pair(c, a)
    assert ab["decision"] == "MERGE"
    assert bc["decision"] == "MERGE"
    assert ac["decision"] == "SEPARATE"
    kept, removed = publisher.deduplicate_articles([a, b, c])
    assert removed == 1
    assert len(kept) == 2
    anchor = next(x for x in kept if x["priority"] == 100)
    separate = next(x for x in kept if x["priority"] == 80)
    assert any(x["source"] == b["source"] for x in anchor["also_covered_by"])
    assert all(x["source"] != c["source"] for x in anchor["also_covered_by"])
    assert not separate.get("related_story_id")


def test_dual_lookup_keeps_existing_works_db_alias_keys(tmp_path, monkeypatch):
    db_path = tmp_path / "works_db.json"
    payload = {
        "version": 1,
        "works": {
            "anilist:12345": {
                "updated_at": int(time.time()),
                "result": {"work_info": {"anilist_id": 12345, "title_en": "Solo Leveling"}},
            }
        },
        "aliases": {"anime:solo leveling": "anilist:12345"},
        "misses": {},
    }
    db_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(works_db, "DB_PATH", db_path)
    monkeypatch.setattr(works_db, "_STATE", None)
    monkeypatch.setattr(works_db, "_ALIAS_INDEX", None)
    status, result = works_db.get_by_title("anime", "Solo Leveling")
    assert status == "hit"
    assert result["work_info"]["anilist_id"] == 12345


def test_ranked_registry_has_explicit_priorities_and_disabled_sources_stay_disabled():
    assert len(SOURCE_REGISTRY) == 44
    assert source_meta("Comic Natalie")["priority"] == 100
    assert source_meta("LN-News")["priority"] == 98
    assert source_meta("ANN - Press Releases")["priority"] == 93
    assert source_meta("Crunchyroll News AR")["priority"] == 93
    assert source_meta("Tapas")["enabled"] is False
    assert source_meta("TrueGaming Boards")["enabled"] is False
    assert source_meta("Reddit r/Donghua")["enabled"] is True
    assert source_meta("Reddit r/Donghua")["reddit"] is True
    assert source_meta("Reddit r/LightNovels")["fetch_mode"] == "discover_rss_or_scrape"
    assert source_meta("Anime Trending")["monitor_only"] is True
    assert source_meta("MangaUpdates")["content_kind"] == "tracker"
