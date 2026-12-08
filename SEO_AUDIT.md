# SEO & Discoverability Audit — Otaku News (`anime-news-hub`)

**Audit Date:** 2026-12-08  
**Target Domain:** https://otakunews.pages.dev/

---

## 1. Executive Summary

Phase 5 established strong **technical on-page SEO** (bilingual Arabic/English title & meta tags, Google Search Console verification, `robots.txt`, `sitemap.xml`, `NewsMediaOrganization` + `WebSite` JSON-LD). However, **crawling depth and performance SEO** have two major gaps: `public/icon.png` is **3.24 MB** (hurting Core Web Vitals and social preview fetching), and articles are rendered client-side from `news.json` with no dedicated crawlable article URLs in `sitemap.xml`.

---

## 2. Findings Matrix

| ID | Finding | Classification | Priority | Details |
| :--- | :--- | :--- | :--- | :--- |
| SEO-01 | `public/icon.png` is 3.24 MB (`3,245,308` bytes), used for `og:image`, `twitter:image`, `apple-touch-icon`, and `manifest.json` | Verified | **P0** | Exceeds typical social crawler limits / slows PWA & LCP |
| SEO-02 | Bilingual `<title>`, `<meta name="description">`, `<meta name="keywords">`, `canonical`, `robots` present | Verified | — | `public/index.html` |
| SEO-03 | Google Search Console verification tag present (`M8f8S_MFSOx8TMB8PzUtQwJTskDGrvNe6RB0n0Ik-ik`) | Verified | — | `public/index.html` |
| SEO-04 | Open Graph (`ar_AR` + `en_US`) and Twitter Card tags configured | Verified | — | `public/index.html` |
| SEO-05 | `NewsMediaOrganization` and `WebSite` (`SearchAction` -> `?q=`) JSON-LD present | Verified | — | `public/index.html` |
| SEO-06 | `robots.txt` and `sitemap.xml` present, but `sitemap.xml` only lists `/` (1 URL) | Verified | **P2** | `public/sitemap.xml` |
| SEO-07 | Deep-linked `?news=<id>` articles render via JS modal; no static pre-rendered HTML or dynamic `<title>` / `<meta>` update on modal open | Verified | **P2** | `public/app.js` |
| SEO-08 | `NewsArticle` JSON-LD schema not injected for individual articles | Not implemented | **P3** | `public/app.js` |
| SEO-09 | `og:image:width` / `og:image:height` not declared | Not implemented | **P3** | `public/index.html` |

---

## 3. Recommendations

1. **Compress `public/icon.png` (P0):** Resize/optimize to `512x512` PNG under **50 KB** (currently 3.24 MB), and optionally generate a `1200x630` social share card image (`og-image.png`) under 150 KB.
2. **Update `document.title` on Modal Open (P2):** Dynamically set `document.title` to `${article.title_ar} | نبض الأوتاكو` when opening `#article-modal` and restore on close.
3. **Static Pages / Sitemap Expansion (P3):** Consider generating category landing URLs or static snapshots if organic search traffic per article becomes a goal.
