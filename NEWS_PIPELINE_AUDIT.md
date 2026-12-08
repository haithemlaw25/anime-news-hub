# News Pipeline Audit — Otaku News (`anime-news-hub`)

**Audit Date:** 2026-12-08  
**Pipeline Script:** `scraper/fetcher.py`  
**Workflow:** `.github/workflows/fetch_news.yml` (cron `*/20 * * * *`)  
**Snapshot Audited:** `public/data/news.json` (`last_updated: 2026-12-08T15:25:37Z`)

---

## 1. Verified Snapshot Metrics (`public/data/news.json`)

| Metric | Observed Value | Notes |
| :--- | :--- | :--- |
| Total Articles | **250** (cap = `MAX_ARTICLES = 250`) | File size: 265,472 bytes |
| Arabic Translated (`[\u0600-\u06FF]` in `title_ar`) | **184 / 250 (73.6%)** | 66 articles still English-only |
| Categories | `anime`: 205, `manga`: 31, `manhwa`: 14 | 82% anime, 12.4% manga, 5.6% manhwa |
| Active Sources in Snapshot | **14 sources** | Out of 23 RSS + AniList configured |
| SVG Placeholder Images | **0 / 250** | All entries have external HTTP/HTTPS image URLs |
| YouTube PV IDs | **8 / 250** | Extracted from AniList trailers & RSS HTML |
| Articles with `genres` | **23 / 250** | Populated only from AniList entries |
| Articles with `score` | **0 / 250** | `NOT_YET_RELEASED` / new entries have `score: null` |
| Near-Duplicate Normalized Titles | **1** | Cross-source story overlap is higher (see PIPE-03) |

### Source Distribution in Current Snapshot
`Anime News Network` (55), `Polygon Anime` (35), `AniList` (34), `ComicBook Anime` (30), `Crunchyroll News` (24), `Anime Corner` (24), `GameRant Anime` (13), `CBR Anime` (11), `MyAnimeList` (9), `ScreenRant` (6), `Manga Bookshelf` (3), `Siliconera` (3), `Anime Trending` (2), `VIZ Media News` (1).

---

## 2. Findings Matrix

| ID | Finding | Classification | Priority | Details |
| :--- | :--- | :--- | :--- | :--- |
| PIPE-01 | **66 / 250 articles remain untranslated** (`title_ar == title_original`) | Verified | **P1** | `MAX_TRANSLATIONS_PER_RUN = 32` slowly drains backlog, while older/bottom items remain untranslated |
| PIPE-02 | **Google News RSS images & redirects:** `news.google.com/rss/search` entries often lack `media_thumbnail` and point to Google redirect URLs where `og:image` may be Google's logo or blocked | Partially verified | **P1** | Affects Crunchyroll, Anime UK, Siliconera, Polygon, VIZ, Kodansha, Yen Press, Webtoon feeds |
| PIPE-03 | **Cross-source story duplication:** Multiple outlets publish the same event (e.g., Jun Maeda, Shangri-La Frontier S3) with different URLs; MD5(`url`) deduplication keeps all of them | Verified | **P2** | Clutters top feed with 3–4 cards per major announcement |
| PIPE-04 | **AniList `published_at` uses `now_iso` on every fetch:** New AniList entries get stamped with current UTC time rather than AniList's actual creation/update time | Verified | **P2** | Can push AniList entries artificially to the top of the feed |
| PIPE-05 | **Unused dependency `deep-translator==1.11.4`** remains in `scraper/requirements.txt` | Verified | **P3** | Slows pip install unnecessarily |
| PIPE-06 | **Sequential `fetch_og_image()` calls** for new articles without RSS images run in `main()` rather than concurrently | Verified | **P2** | Adds latency when many Google News items lack RSS thumbnails |
| PIPE-07 | **No automated Python unit tests or local verification** (Python not installed in local dev environment) | Verified | **P2** | Changes to `fetcher.py` only tested when GitHub Actions runs |
| PIPE-08 | **Groq pre-flight + circuit breaker + batch-of-8** (`llama-3.1-8b-instant`) works and translated 184 articles | Verified | — | `scraper/fetcher.py` |

---

## 3. Translation Quality & Classification Observations

- **Groq Batch Translation:** `llama-3.1-8b-instant` with `temperature=0.3`, `max_tokens=4096`, and the Arabic anime journalism glossary produces solid headlines, though `8b-instant` occasionally leaves proper-noun-heavy titles partially untranslated or omits `summary_ar` if JSON formatting drifts.
- **Category Classification:** Keyword matching on English title+summary (`MANHWA_KEYWORDS` -> `MANGA_KEYWORDS` -> `anime`) is fast and deterministic, but occasionally misclassifies manga/manhwa articles that don't repeat those keywords in the first 240 chars.
- **Unused `BACKFILL_LIMIT = 25` constant:** Defined at line 31 of `scraper/fetcher.py` but no longer referenced after switching to `translation_queue = [art for art in sorted_articles if needs_translation(art)][:MAX_TRANSLATIONS_PER_RUN]`.
