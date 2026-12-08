# Phase 1 Report — Stabilization and Core Fixes

**Date:** 2026-12-08  
**Status:** Complete (Not deployed to production; awaiting approval for Phase 2)

---

## 1. Problems Fixed

1. **Modal Close & Escape Regression (`public/app.js`):**
   - **Problem:** Live browser QA discovered that clicking `#modal-close` or pressing `Escape` when `#article-modal` was open left the modal visible (`requestCloseModal()` relied solely on `window.history.back()` to trigger `popstate` before closing).
   - **Fix:** Updated `requestCloseModal()`, `requestCloseSettingsModal()`, and `requestCloseFiltersPanel()` to close the UI synchronously (`closeModalDirect()`, `closeSettingsModalDirect()`, `setFiltersPanelOpen(false, false)`) before calling `window.history.back()` when a matching history state is present. Re-verified in live browser testing.
2. **Oversized `public/icon.png` (`3.24 MB` -> `395 KB`):**
   - **Problem:** `public/icon.png` was `2048x2048` (`3,245,308` bytes), mismatching `manifest.json` (`512x512`) and slowing PWA/OG loading.
   - **Fix:** Backed up original to scratch (`icon.png.bak`) and resized `public/icon.png` to `512x512` (`404,375` bytes, 87.5% size reduction).
3. **Missing Cloudflare Security & Cache Headers (`public/_headers`):**
   - **Problem:** No HTTP security headers (`CSP`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`) or cache-control rules existed for `/sw.js` and `/data/news.json`.
   - **Fix:** Created `public/_headers` tailored for Cloudflare Pages, allowing Google Fonts, Firebase Auth/Firestore, and `youtube-nocookie.com` embeds.
4. **Unversioned Firestore Security Rules (`firestore.rules`):**
   - **Problem:** Firestore security rules were absent from version control.
   - **Fix:** Created `firestore.rules` enforcing owner-only `users/{userId}` access (`request.auth != null && request.auth.uid == userId`) and denying all other collections by default. *(Not deployed to live Firebase in Phase 1.)*
5. **External URL & YouTube ID Validation (`public/app.js`, `scraper/fetcher.py`):**
   - **Problem:** `article.url` lacked `http:`/`https:` scheme sanitization before assignment to `href`, and AniList `trailer.id` lacked strict 11-char regex validation.
   - **Fix:** Added `sanitizeHttpUrl()`, `isValidYouTubeId()`, and `safeCssEscape()` in `public/app.js`, plus `re.fullmatch(r"[A-Za-z0-9_-]{11}", ...)` for AniList `trailer.id` in `scraper/fetcher.py`.
6. **Firebase Auth & Sync Error Handling (`public/app.js`, `public/index.html`, `public/style.css`):**
   - **Problem:** Firebase sign-in/sign-out and Firestore sync errors were silently swallowed.
   - **Fix:** Added `#auth-error-msg` and `setSyncStatus()` / `setAuthError()` to surface popup-block, network, and sync errors clearly without overwriting local `localStorage` data.
7. **Service Worker Resilience (`public/sw.js`):**
   - **Problem:** Non-HTTP(S) schemes (e.g., browser extensions) or `cache.put` quota errors could throw unhandled rejections; old cache held the 3.24 MB icon.
   - **Fix:** Bumped `CACHE_NAME` to `"nabd-otaku-v2"`, added protocol guard (`http:`/`https:`), and added `.catch(() => {})` on `cache.put`.
8. **Responsive Narrow-Viewport Overflow Guard (`public/style.css`):**
   - **Problem:** `minmax(300px, 1fr)` could overflow `< 332px` viewports.
   - **Fix:** Updated `.news-grid` to `minmax(min(100%, 300px), 1fr)`, added `overflow-x: clip` on `html, body`, and `overscroll-behavior: contain` on `.modal-dialog`.
9. **Dead Code & Unused Dependency Cleanup (`scraper/fetcher.py`, `scraper/requirements.txt`):**
   - Removed unused `BACKFILL_LIMIT` constant from `scraper/fetcher.py` and unused `deep-translator==1.11.4` from `scraper/requirements.txt`.

---

## 2. Files Modified / Created

- **Modified:** `public/app.js`, `public/index.html`, `public/style.css`, `public/sw.js`, `public/icon.png`, `scraper/fetcher.py`, `scraper/requirements.txt`
- **Created:** `public/_headers`, `firestore.rules`, `PHASE_1_REPORT.md`, `TEST_REPORT.md`
- **Updated:** `CHANGELOG.md`

---

## 3. Remaining Issues (Deferred to Phase 2+)

- **66 Untranslated Articles (`PIPE-01`):** Will clear naturally or via Phase 2 pipeline backfill.
- **Cross-Source Story Duplication (`PIPE-03`):** Planned for Phase 2.
- **Live Firebase Auth Popup & Firestore Rules Deployment:** `firestore.rules` must be verified/deployed in Firebase Console; live Google Sign-In popup cannot be completed automatically in headless browser QA without user credentials.
- **Python Local Execution:** Python is not installed in this local Windows environment (syntax/execution runs on GitHub Actions `ubuntu-latest`).

---

## 4. Rollback Instructions

If any Phase 1 change causes an issue before committing:
```powershell
git checkout -- public/app.js public/index.html public/style.css public/sw.js public/icon.png scraper/fetcher.py scraper/requirements.txt
Remove-Item public/_headers, firestore.rules
```
If already committed, revert the commit with `git revert <commit-sha>` and re-deploy.
