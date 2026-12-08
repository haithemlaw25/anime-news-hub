# Security Audit — Otaku News (`anime-news-hub`)

**Audit Date:** 2026-12-08  
**Scope:** Frontend (`public/`), Scraper (`scraper/`), CI/CD (`.github/workflows/`), Firebase/Firestore, Cloudflare Pages.

---

## 1. Executive Summary

The codebase follows safe DOM construction (`textContent`, `document.createElement`) and avoids hardcoding private API keys (`GROQ_API_KEY` is injected via GitHub Secrets). However, **4 high/medium security gaps** exist around unverified Firestore security rules, missing HTTP security headers (CSP) on Cloudflare Pages, unvalidated `url` schemes in `news.json`, and third-party embed/script surfaces.

---

## 2. Findings Matrix

| ID | Finding | Classification | Priority | Location |
| :--- | :--- | :--- | :--- | :--- |
| SEC-01 | Firestore security rules not versioned in repo; cannot verify `request.auth.uid == userId` enforcement | Unverified | **P0** | Firebase Console (`users/{uid}`) |
| SEC-02 | Missing Cloudflare `_headers` (no `Content-Security-Policy`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`) | Not implemented | **P1** | `public/_headers` (missing) |
| SEC-03 | `article.url` assigned to `href` without validating `http:`/`https:` scheme (defense-in-depth against poisoned feed links) | Verified | **P1** | `public/app.js` (`openModal`, `createArticleCard`) |
| SEC-04 | `innerHTML` used in `renderSkeletons()` (static HTML only, safe, but should be documented/avoided) | Verified | **P3** | `public/app.js` |
| SEC-05 | `GROQ_API_KEY` read strictly from `os.environ.get("GROQ_API_KEY")` and passed via `${{ secrets.GROQ_API_KEY }}` | Verified | — | `scraper/fetcher.py`, `fetch_news.yml` |
| SEC-06 | Secret scan (`gsk_`, `AIza`, `ghp_`, `github_pat_`): only public Firebase Web Client `apiKey` in `public/firebase-config.js` | Verified | — | `public/firebase-config.js` |
| SEC-07 | `.gitignore` excludes `.env`, `*.pem`, `*.key`, `secrets.*` | Verified | — | `.gitignore` |
| SEC-08 | `youtube_id` validated via 11-char regex `[A-Za-z0-9_-]{11}` in RSS; AniList `trailer.id` not regex-validated before embedding | Partially verified | **P2** | `scraper/fetcher.py`, `public/app.js` |
| SEC-09 | Unpinned dynamic CDN imports for Firebase v10.14.1 without Subresource Integrity (SRI) | Verified | **P2** | `public/app.js` |
| SEC-10 | GitHub Actions uses `actions/checkout@v4` and `actions/setup-python@v5` with `permissions: contents: write` | Verified | **P3** | `.github/workflows/fetch_news.yml` |

---

## 3. Detailed Security Analysis

### 3.1 Firebase & Firestore (`SEC-01`, `SEC-06`)
- `public/firebase-config.js` contains the public Firebase Web Client configuration (`projectId: "otaku-news-data"`). This is expected for client-side Firebase apps and is not a secret, **provided** Firestore Security Rules strictly enforce:
  ```javascript
  match /users/{userId} {
    allow read, write: if request.auth != null && request.auth.uid == userId;
  }
  ```
- Because `firestore.rules` is not in the repository, rule enforcement is **Unverified** and must be confirmed in the Firebase Console (P0).

### 3.2 XSS & URL Validation (`SEC-03`, `SEC-08`)
- All article titles, summaries, sources, and genres are rendered via `.textContent`, which prevents HTML injection.
- However, `dom.modalSourceLink.href = article.url || "#"` does not validate that `article.url` starts with `https://` or `http://`. If a compromised RSS feed or tampered Firestore bookmark injects `javascript:...`, clicking the link could execute script.
- Similarly, `article.youtube_id` from AniList is passed to `encodeURIComponent`, which is safe in the URL path, but validating `/^[A-Za-z0-9_-]{11}$/` in both `fetcher.py` and `app.js` is recommended.

### 3.3 HTTP Security Headers (`SEC-02`)
- Cloudflare Pages currently serves `public/` without a `_headers` file. Adding `_headers` with `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`, and a tailored `Content-Security-Policy` (allowing Google Fonts, Firebase, and `youtube-nocookie.com`) will harden the production deployment.
