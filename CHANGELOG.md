# Changelog — Otaku News (`anime-news-hub`)

All notable changes verified from `git log` up to `2026-12-08`.

## [Phase 4 — Homepage & UX Upgrade] — 2026-12-08
### Added / Improved
- Added `#hero-spotlight` (featured hero + up to 3 side cards), conditional `#trailers-section`, and conditional `#manga-manhwa-section` strictly bound to real `public/data/news.json` items (omitted when 0 match).
- Added `#header-lang-btn` in the header and full bilingual RTL (`ar`) / LTR (`en`) switching across `<html dir/lang>`, brand text, tabs, section headings, relative timestamps, and card actions.
- Fixed mobile header overlap at `375x812` (`flex-shrink: 0` on `.brand`, compact mobile action buttons) and added `:focus-visible` keyboard focus styles.
- Added `HOMEPAGE_DESIGN_REPORT.md` with multi-viewport browser QA results.

## [Phase 2 — Pipeline Quality & Translation Coverage] — 2026-12-08
### Added / Improved
- Added cross-source near-duplicate story deduplication (`difflib.SequenceMatcher` >= 0.85) in `scraper/fetcher.py`.
- Parallelized `fetch_og_image()` calls for new articles using `ThreadPoolExecutor(max_workers=8)`.
- Increased `MAX_TRANSLATIONS_PER_RUN` to `48` (6 batches of 8) to clear the remaining Arabic translation backlog.

## [Phase 1 — Stabilization & Core Fixes] — 2026-12-08
### Fixed
- Fixed `#article-modal`, `#settings-modal`, and `#filters-panel` close/Escape handlers in `public/app.js` so UI closes synchronously before syncing `window.history.back()`.
- Resized `public/icon.png` from `2048x2048` (3.24 MB) to `512x512` (395 KB) to match `manifest.json` and improve LCP/PWA install performance.
- Added `sanitizeHttpUrl()`, `isValidYouTubeId()`, and `safeCssEscape()` in `public/app.js`, plus strict 11-char YouTube ID validation for AniList trailers in `scraper/fetcher.py`.
- Added visible Firebase Auth & Firestore sync error/status feedback (`#auth-error-msg`, `setSyncStatus()`) in `public/index.html`, `public/style.css`, and `public/app.js`.
- Hardened `public/sw.js` (`nabd-otaku-v2`) to ignore non-HTTP(S) schemes and handle `cache.put` errors gracefully.
- Improved narrow-viewport CSS responsiveness in `public/style.css` (`minmax(min(100%, 300px), 1fr)`, `overflow-x: clip`, `overscroll-behavior: contain`).
- Removed unused `deep-translator` from `scraper/requirements.txt` and unused `BACKFILL_LIMIT` from `scraper/fetcher.py`.

### Added
- `public/_headers`: Cloudflare Pages security headers (CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`) and cache rules.
- `firestore.rules`: Version-controlled owner-only Firestore security rules for `users/{userId}`.
- `PHASE_1_REPORT.md` and `TEST_REPORT.md`.

## [Phase 0 Audit] — 2026-12-08
### Added
- Completed full Phase 0 repository, security, SEO, and news pipeline audit:
  - `PROJECT_AUDIT.md`
  - `CURRENT_ARCHITECTURE.md`
  - `SECURITY_AUDIT.md`
  - `SEO_AUDIT.md`
  - `NEWS_PIPELINE_AUDIT.md`
  - `DEVELOPMENT_ROADMAP.md`
  - `CHANGELOG.md`

## [v1.5 — PWA, Bilingual SEO & Search] — 2026-12-08
- `75227de` Added Google Search Console verification meta tag to `public/index.html`.
- `8a7aa96` Added official `public/icon.png` app icon.
- `b5f1891` Switched PWA icon to `icon.png`, added bilingual Arabic/English SEO, `WebSite` + `NewsMediaOrganization` JSON-LD, and `?q=` URL search support.
- `6d80551` Implemented PWA `manifest.json`, Service Worker (`public/sw.js`), `robots.txt`, `sitemap.xml`, and `.ad-slot` containers.

## [v1.4 — Mobile-First UI, Auth & Sync] — 2026-12-08
- `f676ed2` Made header brand `"نبض الأوتاكو"` a clickable Home Reset button.
- `4749257` Refactored header into a compact 2-row mobile-first layout, added `#settings-modal`, simplified card footer to 2 buttons, and added `history.pushState` / `popstate` Back-button navigation.
- `f6fed62` Added local-first full-object bookmarks (`otaku_bookmarks_v1`), watchlist keywords (`otaku_watchlist_v1`), and Firebase Google Auth + Firestore `users/{uid}` sync.

## [v1.3 — Deep-Linking & Rich Media UX] — 2026-12-08
- `499d7e3` Added per-article `?news=<id>` deep-link sharing and modal auto-open.
- `dad8bb5` Added `news.json` cache-busting, embedded `youtube-nocookie.com` PV player, score/genre pills, genre filter, and social share copy button.

## [v1.2 — Pipeline & Groq Batch Translation] — 2026-12-08
- `5cc6a41` Replaced failing feeds with Google News RSS fallbacks, upgraded AniList GraphQL (anime + Korean manhwa), added YouTube PV ID extraction and Arabic anime glossary.
- `0d4be3a` Expanded to 25+ anime, manga, and manhwa sources.
- `2c2ee67`–`d013549` Refactored Groq translation to sequential 8-item batches (`llama-3.1-8b-instant`) with pre-flight model check, circuit breaker, and WAF headers.
- `b8528ab` Added concurrent RSS fetching (`ThreadPoolExecutor(8)`), Groq API integration, and `.gitignore`.

## [v1.0 — Initial Release] — 2026-12-07
- Built initial static RTL dark-mode Anime/Manga/Manhwa news aggregator, AniList/Linear.app UI upgrade, Python scraper, and GitHub Actions 20-minute cron workflow.
