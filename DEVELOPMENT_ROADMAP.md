# Development Roadmap — Otaku News 2.0

**Created:** 2026-12-08  
**Baseline:** Phase 0 Audit Complete (Phases 1–5 of v1.x shipped)

---

## Recommended Implementation Order

### Phase 1 — Security, Performance & Asset Hardening (Immediate — P0/P1)
**Goal:** Close P0/P1 security and performance gaps without changing user-facing features.
1. **Optimize `public/icon.png`:** Resize/compress from 3.24 MB to ~30–50 KB (`512x512` PNG) and clean up unused `public/icon.svg`.
2. **Add `public/_headers`:** Configure Cloudflare Pages HTTP security headers (`X-Content-Type-Options: nosniff`, `Referrer-Policy`, `X-Frame-Options: DENY`, `Content-Security-Policy`) and `Cache-Control` (`no-cache` for `sw.js` and `data/news.json`).
3. **Version `firestore.rules`:** Document and verify strict `users/{userId}` owner-only read/write rules in Firebase Console.
4. **Sanitize External URLs & `youtube_id` in `public/app.js`:** Enforce `^https?://` on `article.url` and `^[A-Za-z0-9_-]{11}$` on `youtube_id`.

### Phase 2 — Pipeline Quality & Translation Coverage (P1/P2)
**Goal:** Reach ~100% Arabic translation coverage and reduce duplicate noise.
1. **Clear Translation Backlog:** Increase `MAX_TRANSLATIONS_PER_RUN` temporarily or run a one-time backfill so all 250 articles have Arabic titles/summaries.
2. **Cross-Source Deduplication:** Add fuzzy/normalized headline similarity check in `scraper/fetcher.py` to avoid 3–4 duplicate cards for the same announcement.
3. **Concurrent `og:image` Fetching:** Move `fetch_og_image` into a bounded `ThreadPoolExecutor` for new items only.
4. **Cleanup:** Remove unused `deep-translator` from `scraper/requirements.txt` and unused `BACKFILL_LIMIT` from `scraper/fetcher.py`.

### Phase 3 — SEO & UX Polish (P2/P3)
**Goal:** Improve shareability, search indexing, and testability.
1. **Dynamic `document.title`:** Update `<title>` when opening/closing `#article-modal`.
2. **Automated Tests:** Add `pytest` unit tests for `fetcher.py` (classifiers, cleaners, YouTube regex, JSON schema) in GitHub Actions before committing `news.json`.

### Phase 4 — Admin & Observability (Future / Optional)
**Goal:** Add operational visibility and content control.
1. **Pipeline Health Summary:** Log per-source success/failure counts and translation coverage percentage in `news.json` metadata or workflow summary.
2. **Lightweight Admin Mode:** Optional Firebase-authenticated admin view (using custom claims or admin UID rule) for hiding/pinning articles or fixing translations.

---

## Risks & Rollback Recommendations

| Change | Risk | Rollback Strategy |
| :--- | :--- | :--- |
| Adding `public/_headers` (CSP) | Overly strict CSP could block Firebase SDK, Google Fonts, YouTube embeds, or Monetag ads | Test in browser DevTools Console immediately; revert `public/_headers` via `git revert` if blocked |
| Compressing `public/icon.png` | Minimal; cache busting may delay update in existing PWAs | Bump `CACHE_NAME` in `public/sw.js` (`nabd-otaku-v2`) |
| Cross-source deduplication | Could accidentally merge two distinct updates on the same franchise | Keep similarity threshold high (>= 0.85) and log skipped duplicates |
| Firestore Rules update | Misconfigured rule could break cloud bookmark/watchlist sync | Keep `localStorage` as primary source of truth; test with Firebase Rules Playground before publishing |
