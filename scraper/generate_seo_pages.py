#!/usr/bin/env python3
"""Generate deterministic, standalone SEO pages for the active news feed."""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
SITE_URL = "https://otakunews.pages.dev"
MAX_PAGES = 200
NEWS_DIR = Path("public/news")
FEED_PATH = Path("public/data/feed.json")
SITEMAP_PATH = Path("public/sitemap.xml")


def escape(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def safe_http_url(value: object) -> str:
    candidate = str(value or "").strip()
    try:
        parsed = urlsplit(candidate)
        if parsed.scheme.lower() not in {"http", "https"}:
            return ""
        if not parsed.hostname or not parsed.netloc or parsed.username or parsed.password:
            return ""
        return candidate
    except (TypeError, ValueError):
        return ""


def parse_published_at(value: object) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def short_id(article_id: object) -> str:
    value = re.sub(r"[^a-zA-Z0-9]", "", str(article_id or "")).lower()
    return value[:8] or "unknown"


def make_slug(title: object, article_id: object) -> str:
    short = short_id(article_id)
    base = re.sub(r"[^a-z0-9]+", "-", str(title or "").lower()).strip("-")
    base = re.sub(r"-{2,}", "-", base)[:64].strip("-")
    if not base:
        base = f"news-{short}"
    return f"{base}-{short}"


def is_adult(article: dict) -> bool:
    info = article.get("work_info") if isinstance(article.get("work_info"), dict) else {}
    if article.get("is_adult") is True or info.get("is_adult") is True:
        return True
    genres = list(article.get("genres") or []) + list(info.get("genres") or [])
    return any(str(genre).strip().lower() in {"ecchi", "hentai", "erotica"} for genre in genres)


def json_for_script(value: object) -> str:
    # JSON-LD is data, not executable JavaScript. Escape HTML-significant
    # characters so untrusted strings cannot terminate the script element.
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def choose_articles(feed: dict) -> list[dict]:
    raw = feed.get("articles")
    if not isinstance(raw, list):
        raise ValueError("feed.json must contain an articles array")

    valid: list[tuple[datetime, str, dict]] = []
    seen_ids: set[str] = set()
    for article in raw:
        if not isinstance(article, dict) or is_adult(article):
            continue
        article_id = str(article.get("id") or "").strip()
        title = str(article.get("title") or "").strip()
        published = parse_published_at(article.get("published_at"))
        source_url = safe_http_url(article.get("url"))
        if not article_id or not title or not published or not source_url:
            continue
        if article_id in seen_ids:
            continue
        seen_ids.add(article_id)
        valid.append((published, article_id, article))

    valid.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [row[2] for row in valid[:MAX_PAGES]]


def render_page(article: dict, slug: str) -> str:
    title_en = str(article.get("title") or "").strip()
    title_ar = str(article.get("title_ar") or title_en).strip()
    summary_ar = str(article.get("summary_ar") or article.get("summary") or "").strip()
    summary_en = str(article.get("summary") or article.get("summary_ar") or "").strip()
    source = str(article.get("source") or "مصدر الخبر").strip()
    category = str(article.get("category") or "anime").strip()
    published = parse_published_at(article["published_at"])
    if published is None:
        raise ValueError(f"Invalid published_at for article {article.get('id')!r}")
    published_iso = iso_utc(published)
    published_date = published.date().isoformat()
    canonical = f"{SITE_URL}/news/{slug}/"
    source_url = safe_http_url(article.get("url"))
    image_url = safe_http_url(article.get("image"))
    image_markup = (
        f'<img class="news-hero-image" src="{escape(image_url)}" alt="{escape(title_ar)}" '
        'loading="eager" decoding="async">'
        if image_url else ""
    )
    og_image = f'<meta property="og:image" content="{escape(image_url)}">' if image_url else ""
    twitter_image = f'<meta name="twitter:image" content="{escape(image_url)}">' if image_url else ""
    jsonld = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": title_ar,
        "description": summary_ar or title_ar,
        "datePublished": published_iso,
        "dateModified": published_iso,
        "inLanguage": "ar",
        "articleSection": category,
        "mainEntityOfPage": {"@type": "WebPage", "@id": canonical},
        "publisher": {
            "@type": "Organization",
            "name": "Otaku Zone",
            "logo": {"@type": "ImageObject", "url": f"{SITE_URL}/assets/icon-512.png"},
        },
        "isBasedOn": source_url,
    }
    if image_url:
        jsonld["image"] = [image_url]

    return f"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title_ar)} | Otaku Zone</title>
  <meta name="description" content="{escape(summary_ar or title_ar)}">
  <meta name="robots" content="index,follow">
  <link rel="canonical" href="{escape(canonical)}">
  <link rel="icon" href="/assets/favicon-64.png">
  <link rel="stylesheet" href="/css/news-page.css">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="Otaku Zone">
  <meta property="og:title" content="{escape(title_ar)}">
  <meta property="og:description" content="{escape(summary_ar or title_ar)}">
  <meta property="og:url" content="{escape(canonical)}">
  <meta property="og:locale" content="ar_DZ">
  {og_image}
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{escape(title_ar)}">
  <meta name="twitter:description" content="{escape(summary_ar or title_ar)}">
  <meta name="twitter:url" content="{escape(canonical)}">
  {twitter_image}
  <script type="application/ld+json">{json_for_script(jsonld)}</script>
</head>
<body>
  <header class="site-header">
    <a class="brand" href="/" aria-label="Otaku Zone - الصفحة الرئيسية">Otaku Zone</a>
    <a class="home-link" href="/">العودة إلى الصفحة الرئيسية</a>
  </header>
  <main class="article-page">
    <article>
      <div class="article-meta">
        <span>{escape(category)}</span>
        <span>{escape(source)}</span>
        <time datetime="{escape(published_iso)}">{escape(published_date)}</time>
      </div>
      <h1>{escape(title_ar)}</h1>
      {image_markup}
      <div class="article-summary"><p>{escape(summary_ar)}</p></div>
      <p class="source-line">المصدر: {escape(source)}</p>
      <a class="source-link" href="{escape(source_url)}" target="_blank" rel="noopener noreferrer">قراءة الخبر لدى المصدر الأصلي</a>
    </article>
    <a class="bottom-home-link" href="/">← العودة إلى الصفحة الرئيسية</a>
  </main>
  <footer class="site-footer">Otaku Zone · تغطية أخبار الأنمي والمانغا</footer>
</body>
</html>
"""


def write_if_changed(path: Path, content: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.read_text(encoding="utf-8") == content:
        return False
    path.write_text(content, encoding="utf-8", newline="\n")
    return True


def render_sitemap(slugs_and_dates: list[tuple[str, str]]) -> str:
    latest_date = max((date for _, date in slugs_and_dates), default="")
    entries = [
        f"  <url><loc>{escape(SITE_URL + '/')}</loc>"
        + (f"<lastmod>{latest_date}</lastmod>" if latest_date else "")
        + "</url>"
    ]
    for slug, date in sorted(slugs_and_dates):
        entries.append(
            f"  <url><loc>{escape(SITE_URL + '/news/' + slug + '/')}</loc>"
            f"<lastmod>{date}</lastmod></url>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(entries)
        + "\n</urlset>\n"
    )


def generate(root: Path = ROOT) -> dict:
    root = Path(root).resolve()
    feed_path = root / FEED_PATH
    public_dir = root / "public"
    news_dir = root / NEWS_DIR
    sitemap_path = root / SITEMAP_PATH
    feed = json.loads(feed_path.read_text(encoding="utf-8"))
    articles = choose_articles(feed)

    planned: list[tuple[dict, str, str]] = []
    seen_slugs: set[str] = set()
    for article in articles:
        slug = make_slug(article.get("title"), article.get("id"))
        if slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        published = parse_published_at(article["published_at"])
        assert published is not None
        planned.append((article, slug, published.date().isoformat()))

    news_dir.mkdir(parents=True, exist_ok=True)
    expected = {slug for _, slug, _ in planned}
    removed = 0
    for child in news_dir.iterdir():
        if child.name in expected:
            continue
        if child.is_symlink() or child.is_file():
            child.unlink()
        elif child.is_dir():
            shutil.rmtree(child)
        removed += 1

    changed_pages = 0
    sitemap_entries: list[tuple[str, str]] = []
    for article, slug, date in planned:
        page_path = news_dir / slug / "index.html"
        if page_path.parent.is_symlink():
            page_path.parent.unlink()
        changed_pages += int(write_if_changed(page_path, render_page(article, slug)))
        if page_path.is_file() and page_path.parent.is_dir():
            sitemap_entries.append((slug, date))

    actual_dirs = {
        child.name for child in news_dir.iterdir()
        if child.is_dir() and (child / "index.html").is_file()
    }
    sitemap_slugs = {slug for slug, _ in sitemap_entries}
    if actual_dirs != sitemap_slugs:
        raise RuntimeError(
            f"Generated page directories and sitemap entries differ: "
            f"directories={len(actual_dirs)}, sitemap={len(sitemap_slugs)}"
        )

    sitemap_changed = write_if_changed(sitemap_path, render_sitemap(sitemap_entries))
    return {
        "selected": len(planned),
        "generated_or_updated": changed_pages,
        "removed_stale_entries": removed,
        "sitemap_entries": len(sitemap_entries),
        "sitemap_changed": sitemap_changed,
        "news_directory": str(news_dir),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root (defaults to this script's repository)")
    args = parser.parse_args()
    result = generate(args.root)
    print(
        "SEO pages: "
        f"{result['selected']} selected, "
        f"{result['generated_or_updated']} changed, "
        f"{result['removed_stale_entries']} stale entries removed; "
        f"sitemap entries: {result['sitemap_entries']}."
    )


if __name__ == "__main__":
    main()
