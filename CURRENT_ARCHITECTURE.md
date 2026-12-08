# Current Architecture — Otaku News (`anime-news-hub`)

**Audit Date:** 2026-12-08  
**Production URL:** https://otakunews.pages.dev/  
**Repository:** https://github.com/haithemlaw25/anime-news-hub  

---

## 1. High-Level System Architecture

Otaku News is a **zero-backend-server static web application** (JAMstack) combining:
1. **Automated Ingestion & Translation Pipeline** (GitHub Actions + Python 3.11 + Groq LLM)
2. **Static Edge Hosting** (Cloudflare Pages serving `public/`)
3. **Client-Side Application** (Vanilla HTML5, CSS3, ES2022+ JavaScript, Service Worker PWA)
4. **Optional Cloud User Sync** (Firebase Auth Google Sign-In + Cloud Firestore single-document per user)

```mermaid
flowchart LR
    RSS["23 RSS Feeds + AniList GraphQL"] -->|"ThreadPoolExecutor(8), timeout=10s"| Fetcher["scraper/fetcher.py"]
    Groq["Groq API (llama-3.1-8b-instant)"] <-->|"Batch 8 items, max 32/run"| Fetcher
    Fetcher -->|"Writes latest 250 articles"| JSON["public/data/news.json"]
    GHA["GitHub Actions (cron */20)"] -->|"Commits & pushes"| Repo["GitHub main branch"]
    Repo -->|"Auto-deploy"| CF["Cloudflare Pages (public/)"]
    CF -->|"HTTPS + SW Cache"| Browser["Client Browser (RTL Arabic UI)"]
    Browser <-->|"localStorage"| Local["otaku_bookmarks_v1 / otaku_watchlist_v1"]
    Browser <-->|"Google Auth + Firestore"| FB["Firebase (otaku-news-data)"]
```

---

## 2. Directory & File Inventory

| Path | Size | Role | Status |
| :--- | :--- | :--- | :--- |
| `public/index.html` | 16.4 KB | RTL Arabic shell, SEO/OG/JSON-LD, modals, ad slots | Verified |
| `public/style.css` | 23.1 KB | Dark theme (`#0b1120`), glassmorphism, hero card, responsive grid | Verified |
| `public/app.js` | 46.1 KB | State, filtering, bookmarks, watchlist, Firebase sync, `popstate`, SW | Verified |
| `public/firebase-config.js` | 319 B | Public Firebase Web SDK config (`otaku-news-data`) | Verified |
| `public/manifest.json` | 690 B | PWA manifest (`standalone`, `rtl`, `ar`, `icon.png`) | Verified |
| `public/sw.js` | 1.9 KB | Service Worker (`nabd-otaku-v1`, Network-First for `news.json`) | Verified |
| `public/icon.png` | 3.24 MB | Official PNG app icon / OG image (oversized) | Verified |
| `public/icon.svg` | 984 B | Earlier vector icon (currently unreferenced) | Verified |
| `public/robots.txt` | 73 B | Allows all crawlers + points to `sitemap.xml` | Verified |
| `public/sitemap.xml` | 236 B | Single-URL sitemap (`https://otakunews.pages.dev/`) | Verified |
| `public/data/news.json` | 265.5 KB | 250 articles, updated every 20 min by GitHub Actions | Verified |
| `scraper/fetcher.py` | 33.6 KB | Concurrent RSS/AniList scraper + Groq batch translator | Verified |
| `scraper/requirements.txt` | 106 B | Python dependencies (`deep-translator` unused) | Verified |
| `.github/workflows/fetch_news.yml` | 1.2 KB | Scheduled cron (`*/20 * * * *`) + `workflow_dispatch` | Verified |
| `.gitignore` | 89 B | Ignores `.env`, `*.pem`, `*.key`, `__pycache__/`, etc. | Verified |

---

## 3. Data Flow & Storage

### 3.1 News Data (`public/data/news.json`)
- **Shape:** `{"last_updated": "<UTC ISO>", "articles": [...]}`
- **Article Schema:** `id` (MD5 of URL), `url`, `source`, `category` (`anime`|`manga`|`manhwa`), `published_at`, `image`, `title_original`, `summary_original`, `title_ar`, `summary_ar`, `youtube_id`, `genres` (`string[]`), `score` (`number|null`).
- **Cache Busting:** Client fetches `./data/news.json?t=${Date.now()}` with `{ cache: "no-store" }`; Service Worker uses Network-First with cache fallback.

### 3.2 Client Persistence (`localStorage` + Firestore)
- `anime_news_hub_read_ids_v1`: Array of read article IDs (capped at last 500).
- `otaku_bookmarks_v1`: Full article objects so saved items survive `news.json` rotation.
- `otaku_watchlist_v1`: Array of tracked keyword strings.
- **Firestore Sync:** On Google Sign-In, `users/{uid}` is read and merged with local `bookmarks` and `watchlist`, then written back via `setDoc(..., { merge: true })`.

---

## 4. Missing Architectural Components

| Component | Status | Impact |
| :--- | :--- | :--- |
| Cloudflare `_headers` / `wrangler.toml` | Not implemented | No CSP, security headers, or explicit cache TTLs |
| Firestore Rules (`firestore.rules`) in repo | Not implemented | Security rules cannot be audited from source control |
| Admin / Moderation Interface | Not implemented | No manual override, pinning, or translation editing |
| Automated Test Suite & Linting | Not implemented | No CI checks before deploying frontend or scraper changes |
