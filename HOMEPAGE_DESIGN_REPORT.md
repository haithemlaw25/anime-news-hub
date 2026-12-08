# Homepage Design & Verification Report — Otaku News 2.0 (Phase 4)

**Date:** 2026-12-08  
**Status:** Complete & Locally Verified (Not deployed to production; awaiting approval)

---

## 1. Real `public/data/news.json` Fields Used

Inspected `public/data/news.json` (`250` articles) before writing any code. Every UI element maps strictly to real fields:

- **Keys:** `id`, `url`, `source`, `category` (`anime`, `manga`, `manhwa`), `published_at`, `image`, `title_original`, `summary_original`, `title_ar`, `summary_ar`, `youtube_id` (8 articles), `genres` (23 articles), `score`.
- **Zero Synthetic Data:** No fake view counts, no fake trending scores, no `Math.random()` badges, and no hardcoded sample articles.

---

## 2. Homepage & UX Upgrades (`public/index.html`, `public/style.css`, `public/app.js`)

1. **Featured Hero Spotlight (`#hero-spotlight`):**
   - Renders on the unfiltered `"all"` homepage using the top 1–4 real articles from `news.json` (1 large editorial hero card + up to 3 compact side cards), and hides completely when filtering/searching or when empty.
2. **Conditional Categorized Sections:**
   - `#trailers-section`: Renders up to 4 real articles with valid 11-char `youtube_id`s; omitted completely if 0 match.
   - `#manga-manhwa-section`: Renders up to 4 real `manga`/`manhwa` highlights; omitted completely if 0 match.
   - Category tabs (`anime`, `manga`, `manhwa`) dynamically hide when their filtered count is `0`.
   - `#news-grid` starts at `filtered.slice(gridStartIndex)` so spotlight articles are never duplicated immediately below `#hero-spotlight`.
3. **Seamless Arabic (RTL) / English (LTR) Switching (`#header-lang-btn` + `#global-lang-toggle`):**
   - Switches `<html dir="rtl" lang="ar">` <-> `<html dir="ltr" lang="en">`, localized brand text, header buttons, category tabs, section titles, search placeholder, relative timestamps (`منذ ساعتين` <-> `2h ago`), trailer badges, bookmark/share buttons, and load-more label.
4. **Accessibility & Focus States:**
   - Added `:focus-visible` outlines across all interactive controls, semantic `<section>`/`<article>` structure, and `loading="lazy"` on grid/side images (`loading="eager"` on hero image).

---

## 3. Bugs Caught & Fixed During Self-Verification

1. **Mobile Header Overlap at `375x812`:**
   - *Caught:* Initial QA showed `#brand-home-btn` shrinking to `63px` and overlapping `#search-toggle-btn` and `#filters-toggle-btn`.
   - *Fixed:* Added `flex-shrink: 0` on `.brand`, `flex: 0 1 auto` on `.header-actions`, `.hide-xs` on `#filters-btn-label` / `#settings-btn-label`, and compact mobile sizing at `@media (max-width: 480px)`. Re-verified `0` overlaps in both AR (`min gap 6.4px`) and EN at `375x812`.
2. **Incomplete English Mode Localization:**
   - *Caught:* Initial EN toggle left brand text, category tabs, relative timestamps, and trailer badges in Arabic.
   - *Fixed:* Localized all UI labels and `formatArabicRelativeTime()` in `public/app.js` for both `ar` and `original` (`en`) modes, and re-verified in the browser.

---

## 4. Final Multi-Viewport Browser Test Results (`http://127.0.0.1:4173/`)

| Check | Result | Observed Details |
| :--- | :--- | :--- |
| Syntax (`node --check public/app.js`) | **PASS** | Exit code 0 |
| Initial Load & Conditional Sections (`1440x900`) | **PASS** | HTTP 200; 0 console/page errors; `#hero-spotlight` (4), `#trailers-section` (4), `#manga-manhwa-section` (4), `#news-grid` (24 + `عرض المزيد (222)`) |
| RTL / LTR Toggle (`#header-lang-btn`) | **PASS** | Switched `dir="ltr" lang="en"` + all EN labels/cards, and restored `dir="rtl" lang="ar"` |
| Category Filter, Search & Brand Reset | **PASS** | `[data-category="manga"]` hid spotlight/editorial sections and showed 24 manga items; `"One Piece"` filtered to 3 items; `#brand-home-btn` restored full home view |
| Trailer Modal, `Escape`, Bookmarks & Watchlist | **PASS** | `#trailers-grid` opened YouTube embed modal, `Escape` closed it; bookmark toggled `0 <-> 1`; watchlist added/removed `"One Piece"` |
| Multi-Viewport Overflow (`1440x900`, `1280x800`, `768x1024`, `375x812`) | **PASS** | `0` out-of-bounds cards, `0` header overlaps, `0` document overflow, `0` console errors |
