# Complete Project Audit — Otaku News 2.0

**Audit Date:** 2026-12-08  
**Website:** https://otakunews.pages.dev/  
**GitHub:** https://github.com/haithemlaw25/anime-news-hub  
**Hosting:** Cloudflare Pages (`public/`)  

---

## 1. Executive Summary

Otaku News is a functional, fast, zero-backend static Anime, Manga, and Manhwa news aggregator with automated 20-minute GitHub Actions ingestion, Groq-powered Arabic translation, a mobile-first RTL dark-mode UI, PWA support, and optional Firebase Google Auth + Firestore sync.

Across 20+ commits, Phases 1–5 delivered the core product rapidly. This audit identifies **2 P0 Critical issues** (unverified Firestore security rules in repo; 3.24 MB `public/icon.png` asset) and **several P1/P2 improvements** (66 untranslated articles in `news.json`, missing Cloudflare `_headers`/CSP, cross-source story deduplication, URL scheme validation, and lack of admin/testing tooling) that should be addressed in structured phases.

---

## 2. Feature Inventory & Verification Status

| Area | Feature | Classification | Notes |
| :--- | :--- | :--- | :--- |
| **Core Feed** | 23 RSS + AniList GraphQL ingestion (`ThreadPoolExecutor(8)`) | Verified | `scraper/fetcher.py`; 14 sources active in current snapshot |
| **Translation** | Groq `llama-3.1-8b-instant` batch-8 Arabic translation + circuit breaker | Verified | 184/250 articles translated; 66 pending backlog |
| **UI / Layout** | RTL Arabic dark-mode UI, glassmorphism, Featured Hero Card, 2-row compact mobile header | Verified | `public/index.html`, `public/style.css` |
| **Filtering** | Category tabs (`الكل`, `أنمي`, `مانغا`, `مانهوا`, `المحفوظات`), Source, Genre, Search, `?q=` | Verified | `public/app.js` |
| **Language Toggle** | Global Arabic/Original toggle in `#settings-modal` | Verified | Per-card language toggle was removed in mobile refactor; modal shows both |
| **Media & Embeds** | Broken image SVG fallback, YouTube PV badge & `youtube-nocookie.com` modal player | Verified | 8 articles currently have `youtube_id` |
| **User Features** | Read tracking, full-object Bookmarks (`otaku_bookmarks_v1`), Watchlist (`otaku_watchlist_v1`) | Verified | `localStorage` persistence |
| **Deep Linking & Nav** | `?news=<id>` auto-open modal, `history.pushState` + `popstate` Back navigation, Brand Home Reset | Verified | `public/app.js` |
| **Social Sharing** | `"📋 مشاركة"` clipboard copy with deep-link URL | Verified | `public/app.js` |
| **Firebase Sync** | Google Sign-In (`signInWithPopup`) + `users/{uid}` Firestore merge | Partially verified | Code verified in `app.js`; live auth/rules require Firebase Console check |
| **PWA** | `manifest.json`, `sw.js` (`nabd-otaku-v1`), `beforeinstallprompt` install button | Verified | `public/icon.png` is 3.24 MB (P0 performance issue) |
| **SEO** | Bilingual meta tags, Google verification, `robots.txt`, `sitemap.xml`, JSON-LD | Verified | `public/index.html` |
| **Monetization** | Empty ad-ready containers (`#ad-slot-top`, `#ad-slot-modal`) | Verified | Hidden via `.ad-slot:empty` |
| **Security Headers** | Cloudflare `_headers` (CSP, HSTS, X-Frame-Options, nosniff) | Not implemented | Missing from `public/` |
| **Admin Tools** | Admin dashboard, moderation, pinning, manual translation editor | Not implemented | No admin UI or role system exists |
| **Automated Tests** | Unit/integration tests for scraper and frontend | Not implemented | Only manual `node --check` run |

---

## 3. Critical Issues & Technical Debt Summary

### P0 — Critical
1. **Unverified Firestore Security Rules (`SEC-01`):** `firestore.rules` is not in the repository; must verify in Firebase Console that `users/{uid}` is locked to `request.auth.uid == userId`.
2. **Oversized `public/icon.png` (`SEO-01`):** 3.24 MB PNG used for PWA manifest, `apple-touch-icon`, and `og:image`, degrading load speed and social preview reliability.

### P1 — High
3. **Missing Cloudflare `_headers` (`SEC-02`):** No CSP, `X-Content-Type-Options`, or cache-control rules for `/sw.js` and `/data/news.json`.
4. **66 Untranslated Articles (`PIPE-01`):** 26.4% of `news.json` still has English `title_ar` due to the 32-item-per-run cap.
5. **Unvalidated External Link Schemes (`SEC-03`):** `article.url` is assigned to `href` without enforcing `https?://`.
6. **Google News RSS Redirects & Image Quality (`PIPE-02`):** Google News RSS links may yield generic thumbnails or failed `og:image` scrapes.

### P2 — Medium
7. **Cross-Source Story Duplication (`PIPE-03`):** Same news covered by multiple outlets appears as separate cards.
8. **AniList Timestamp Inflation (`PIPE-04`):** `now_iso` stamps AniList items as brand-new on every fetch.
9. **Client-Side Only Modal SEO (`SEO-07`):** Opening `?news=<id>` does not update `document.title`.
10. **No Automated Test Suite (`PIPE-07`):** No `pytest` or E2E smoke tests.

### P3 — Low
11. **Unused `deep-translator` in `requirements.txt` (`PIPE-05`)**, unused `BACKFILL_LIMIT` constant in `fetcher.py`, and unreferenced `public/icon.svg`.
12. **Firebase CDN imports without SRI (`SEC-09`)**.

---

## 4. Files Requiring Modification in Future Phases

- `public/icon.png` (replace with optimized <= 50 KB 512x512 PNG; remove or repurpose `public/icon.svg`)
- `public/_headers` (new file for Cloudflare Pages security & cache headers)
- `firestore.rules` (new file to version-control Firebase security rules)
- `public/app.js` (URL scheme sanitization, `document.title` update on modal open, `youtube_id` regex guard)
- `scraper/fetcher.py` (clean up unused `BACKFILL_LIMIT`, concurrent `og:image` fetching, headline similarity deduplication, `youtube_id` validation)
- `scraper/requirements.txt` (remove unused `deep-translator`)
- `tests/` (new directory for Python & JS smoke tests)
