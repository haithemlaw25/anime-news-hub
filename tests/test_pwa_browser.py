"""Browser-level regression tests for the Otaku News PWA.

The test serves the static public/ directory on localhost so Chromium can exercise
real Service Worker and Cache Storage behavior without touching production.
"""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


BASE_URL = os.environ.get("PWA_BASE_URL", "http://127.0.0.1:4173")


def test_pwa_install_cache_scope_and_offline_fallback():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(service_workers="allow")
        page = context.new_page()

        # Seed an unrelated cache before the first Service Worker activation.
        page.add_init_script(
            """window.__seedOtherCache = caches.open('third-party-app-cache')
              .then(cache => cache.put('/third-party-marker',
                new Response('keep-me')));"""
        )

        response = page.goto(BASE_URL, wait_until="domcontentloaded")
        assert response is not None and response.ok
        page.evaluate("() => window.__seedOtherCache")
        page.wait_for_function(
            "() => 'serviceWorker' in navigator && "
            "navigator.serviceWorker.controller !== null",
            timeout=20_000,
        )
        page.evaluate("() => navigator.serviceWorker.ready")

        shell_state = page.evaluate(
            """async () => {
              const cache = await caches.open('otaku-zone-v2');
              const keys = (await cache.keys()).map(request => new URL(request.url).pathname);
              return {
                keys,
                unrelatedCachePreserved: await caches.has('third-party-app-cache'),
                firebaseConfigCached: keys.includes('/firebase-config.js'),
                appScriptCached: keys.includes('/js/app.js'),
                stylesheetCached: keys.includes('/css/style.css'),
                manifestLinked: !!document.querySelector('link[rel="manifest"]')
              };
            }"""
        )
        assert shell_state["unrelatedCachePreserved"], shell_state
        assert shell_state["firebaseConfigCached"], shell_state
        assert shell_state["appScriptCached"], shell_state
        assert shell_state["stylesheetCached"], shell_state
        assert shell_state["manifestLinked"], shell_state

        # The app uses timestamp query strings to refresh JSON. They must not
        # create unbounded cache entries or prevent a later offline cache hit.
        page.evaluate(
            """async () => {
              await fetch('/data/latest.json?t=pwa-check-1', { cache: 'no-store' });
              await fetch('/data/latest.json?t=pwa-check-2', { cache: 'no-store' });
            }"""
        )
        latest_cache_entries = page.evaluate(
            """async () => {
              const cache = await caches.open('otaku-zone-v2');
              return (await cache.keys()).filter(request =>
                new URL(request.url).pathname === '/data/latest.json'
              ).map(request => new URL(request.url).search);
            }"""
        )
        assert len(latest_cache_entries) == 1, latest_cache_entries

        context.set_offline(True)
        offline_data = page.evaluate(
            """async () => {
              const response = await fetch('/data/latest.json?t=pwa-check-offline');
              return { status: response.status, ok: response.ok };
            }"""
        )
        assert offline_data["ok"], offline_data

        offline_page = page.reload(wait_until="domcontentloaded")
        assert offline_page is not None and offline_page.ok
        assert page.locator("#main-content").count() == 1

        context.close()
        browser.close()



def test_core_feed_search_filters_and_bookmarks():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(service_workers="allow")
        page = context.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")

        page.wait_for_function(
            "() => document.querySelectorAll('#news-grid .news-card').length >= 24",
            timeout=20_000,
        )
        page.wait_for_function(
            """() => {
              const status = document.getElementById('feed-sync-state');
              return status && (status.textContent.includes('محدث') ||
                status.textContent.toLowerCase().includes('synced'));
            }""",
            timeout=20_000,
        )

        first_title = page.locator("#news-grid .card-title").first.inner_text()
        query = first_title[:12].strip()
        assert query
        page.locator("#oz-search-toggle").uncheck()
        page.locator("#oz-search-input").fill(query)
        page.wait_for_function(
            "() => document.querySelectorAll('#news-grid .news-card').length > 0",
            timeout=10_000,
        )

        page.locator("#oz-search-input").fill("")
        page.locator("#oz-search-toggle").check()
        page.wait_for_function(
            "() => document.querySelectorAll('#news-grid .news-card').length >= 24",
            timeout=10_000,
        )

        page.locator('button[aria-controls="otakuSubCategories"]').click()
        page.locator('[data-sb-category="anime"]').click()
        page.wait_for_function(
            "() => document.querySelectorAll('#news-grid .news-card').length > 0",
            timeout=10_000,
        )
        page.locator('[data-sb-category="all"]').click()
        page.wait_for_function(
            "() => document.querySelectorAll('#news-grid .news-card').length >= 24",
            timeout=10_000,
        )

        page.locator("#load-more-btn").click()
        page.wait_for_function(
            "() => document.querySelectorAll('#news-grid .news-card').length > 24",
            timeout=10_000,
        )

        bookmark = page.locator("#news-grid .card-bookmark-btn").first
        bookmark.click()
        saved_count = page.evaluate(
            "() => JSON.parse(localStorage.getItem('otaku_bookmarks_v1') || '[]').length"
        )
        assert saved_count == 1, saved_count

        page.locator("#open-saved-page-btn").click()
        assert page.locator("#saved-view").is_visible()
        page.wait_for_function(
            "() => document.querySelectorAll('#saved-grid .news-card').length === 1",
            timeout=10_000,
        )
        assert page.locator("#saved-grid .card-title").first.inner_text() == first_title

        page.locator("#saved-back-btn").click()
        assert page.locator("#feed-view").is_visible()
        page.locator("#news-grid .card-bookmark-btn").first.click()
        saved_count = page.evaluate(
            "() => JSON.parse(localStorage.getItem('otaku_bookmarks_v1') || '[]').length"
        )
        assert saved_count == 0, saved_count

        context.close()
        browser.close()



def test_monthly_archive_search_loads_older_articles():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(service_workers="block")
        page = context.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")

        page.wait_for_function(
            "() => document.querySelectorAll('#news-grid .news-card').length >= 24",
            timeout=20_000,
        )
        page.locator("#oz-search-toggle").uncheck()
        page.locator("#oz-search-input").fill("Umineko When They Cry")

        page.wait_for_function(
            """() => {
              const banner = document.getElementById('archive-banner');
              const text = document.getElementById('archive-banner-text')?.textContent || '';
              const cards = [...document.querySelectorAll('#news-grid .card-title')];
              return banner && !banner.hidden &&
                text.includes('تم تحميل نتائج إضافية') &&
                cards.some(card => card.textContent.includes('Umineko'));
            }""",
            timeout=20_000,
        )
        assert page.locator("#news-grid .card-title").filter(
            has_text="Umineko"
        ).count() > 0

        context.close()
        browser.close()


def test_manual_refresh_fetches_latest_without_timestamp_query():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(service_workers="block")
        page = context.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")

        page.wait_for_function(
            """() => {
              const status = document.getElementById('feed-sync-state');
              return status && (status.textContent.includes('محدث') ||
                status.textContent.toLowerCase().includes('synced'));
            }""",
            timeout=20_000,
        )

        latest = page.evaluate(
            "() => fetch('/data/latest.json').then(response => response.json())"
        )
        fresh_article = dict(latest["articles"][0])
        fresh_article.update({
            "id": "manual-refresh-regression-20261222",
            "title": "Manual Refresh Regression Article",
            "title_ar": "اختبار وصول خبر جديد عبر التحديث اليدوي",
            "summary": "Synthetic browser-test article used only to verify manual refresh.",
            "summary_ar": "خبر تجريبي للتحقق من زر التحديث اليدوي.",
            "published_at": "2026-12-22T23:59:00Z",
        })
        refreshed_payload = dict(latest)
        refreshed_payload["last_updated"] = "2026-12-22T23:59:59Z"
        refreshed_payload["articles"] = [fresh_article] + latest["articles"]
        refreshed_payload["count"] = len(refreshed_payload["articles"])

        intercepted_urls = []

        def fulfill_latest(route):
            intercepted_urls.append(route.request.url)
            route.fulfill(
                status=200,
                content_type="application/json",
                body=__import__("json").dumps(refreshed_payload, ensure_ascii=False),
            )

        page.route("**/data/latest.json", fulfill_latest)
        page.locator('button[aria-controls="otakuSubSettings"]').click()
        page.locator("#refresh-feed-btn").click()

        page.wait_for_function(
            """() => [...document.querySelectorAll('#news-grid .card-title')]
              .some(card => card.textContent.includes('اختبار وصول خبر جديد'))""",
            timeout=15_000,
        )
        assert len(intercepted_urls) == 1, intercepted_urls
        assert all("?" not in url for url in intercepted_urls), intercepted_urls
        assert page.locator("#refresh-feed-btn").is_enabled()

        context.close()
        browser.close()



def test_generated_news_page_opens_directly_with_service_worker():
    public_dir = Path(__file__).resolve().parents[1] / "public"
    generated_pages = sorted((public_dir / "news").glob("*/index.html"))
    assert generated_pages, "SEO generator must create at least one news page"
    slug = generated_pages[0].parent.name
    route = f"/news/{slug}/"

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(service_workers="allow")
        page = context.new_page()

        home_response = page.goto(BASE_URL, wait_until="domcontentloaded")
        assert home_response is not None and home_response.ok
        page.wait_for_function(
            "() => navigator.serviceWorker.controller !== null",
            timeout=20_000,
        )

        response = page.goto(f"{BASE_URL}{route}", wait_until="domcontentloaded")
        assert response is not None and response.ok
        assert page.locator("h1").is_visible()
        assert page.locator("a.home-link").get_attribute("href") == "/"

        canonical = page.locator('link[rel="canonical"]').get_attribute("href")
        assert canonical is not None and canonical.endswith(route)

        structured_data = page.locator('script[type="application/ld+json"]').evaluate(
            "(node) => JSON.parse(node.textContent)"
        )
        assert structured_data["@type"] == "NewsArticle"
        assert structured_data["mainEntityOfPage"]["@id"] == canonical

        page.locator("a.home-link").click()
        page.wait_for_url(f"{BASE_URL}/")
        assert page.locator("#main-content").count() == 1

        context.close()
        browser.close()
