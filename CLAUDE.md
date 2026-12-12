# Project: نبض الأوتاكو (Otaku News / anime-news-hub)

## Architecture & Core Rules
- **Stack:** Bilingual (Arabic RTL / English LTR) Jamstack PWA hosted on Cloudflare Pages (`otakunews.pages.dev`), with GitHub Actions (`scraper/fetcher.py`) updating `public/data/news.json` every 15 minutes and Firebase Auth/Firestore handling user bookmarks and sync.
- **Incremental Refactoring Only:** Never rewrite the project from scratch. Preserve existing Firebase Auth/Firestore integration, PWA Service Worker (`sw.js`), and bilingual RTL/LTR switching.

## Data & Scraper Rules
- **RSS Summaries Only:** Never scrape full articles from origin websites (prevents IP/Cloudflare blocks and token waste).
- **Categories & Cap:** 7 categories (`anime`, `manga`, `manhwa`, `donghua`, `novel`, `light-novel`, `web-novel`), `isNSFW` flag, strict 300-item cap sorted newest-first, parallel fetching with timeouts, and strict Delta Translation (translate only newly discovered items).

## UI/UX & Performance Standards
- **100% Inline SVG Icons:** Never use emojis anywhere in the UI; always use crisp inline SVG icons.
- **Themes & Cards:** Support Dark, Light, and System-Auto themes; Glassmorphic cards displaying Source Name and Timestamp; 60–70% truncated summaries with "اضغط لعرض المزيد" / "Show more" toggle; labeled full-news button (not icon-only); "Last Site Update" visible outside settings.
- **Zero-Lag Rendering:** Use Skeleton Loaders, Progressive Rendering, `loading="lazy"` images, and GPU-composited animations (`transform`, `opacity` only).

## Mandatory Autonomous Testing Gate
- Before completing any task, always run local syntax/build checks and verify changes across Mobile (`375x812`) and Desktop (`1280x800`) in both RTL and LTR, auto-fixing any errors before finishing.
