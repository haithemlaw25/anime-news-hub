"""Browser-level regression tests for the Otaku News PWA.

The test serves the static public/ directory on localhost so Chromium can exercise
real Service Worker and Cache Storage behavior without touching production.
"""
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright


BASE_URL = os.environ.get("PWA_BASE_URL", "http://127.0.0.1:4173")
PUBLIC_DIR = Path(__file__).resolve().parents[1] / "public"
HOME_SECTION_SLUGS = ("anime", "manhwa", "manga", "donghua", "novel")


def _read_sw_cache_name() -> str:
    sw_source = (PUBLIC_DIR / "sw.js").read_text(encoding="utf-8")
    match = re.search(r"const\s+CACHE_NAME\s*=\s*['\"]([^'\"]+)['\"]", sw_source)
    assert match, "CACHE_NAME constant not found in public/sw.js"
    return match.group(1)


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

        cache_name = _read_sw_cache_name()
        shell_state = page.evaluate(
            """async (cacheName) => {
              const cache = await caches.open(cacheName);
              const keys = (await cache.keys()).map(request => new URL(request.url).pathname);
              return {
                cacheName,
                keys,
                unrelatedCachePreserved: await caches.has('third-party-app-cache'),
                firebaseConfigCached: keys.includes('/firebase-config.js'),
                appScriptCached: keys.includes('/js/app.js'),
                stylesheetCached: keys.includes('/css/style.css'),
                manifestLinked: !!document.querySelector('link[rel="manifest"]')
              };
            }""",
            cache_name,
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
            """async (cacheName) => {
              const cache = await caches.open(cacheName);
              return (await cache.keys()).filter(request =>
                new URL(request.url).pathname === '/data/latest.json'
              ).map(request => new URL(request.url).search);
            }""",
            cache_name,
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
            "() => document.querySelectorAll('#home-sections .home-section').length === 5 && "
            "document.querySelectorAll('#home-sections .news-card').length === 20",
            timeout=20_000,
        )
        assert page.locator("#home-sections").is_visible()
        assert not page.locator("#news-grid").is_visible()
        section_counts = page.evaluate(
            """() => [...document.querySelectorAll('#home-sections .home-section')]
              .map(sec => [sec.dataset.homeCategory, sec.querySelectorAll('.news-card').length])"""
        )
        assert section_counts == [[slug, 4] for slug in HOME_SECTION_SLUGS], section_counts
        first_section_imgs = page.locator("#home-sections .home-section").first.locator(".news-card img")
        assert first_section_imgs.nth(0).get_attribute("loading") == "eager"
        assert first_section_imgs.nth(0).get_attribute("fetchpriority") == "high"
        assert first_section_imgs.nth(2).get_attribute("loading") == "lazy"
        page.wait_for_function(
            """() => {
              const status = document.getElementById('feed-sync-state');
              return status && (status.textContent.includes('محدث') ||
                status.textContent.toLowerCase().includes('synced'));
            }""",
            timeout=20_000,
        )

        first_title = page.locator("#home-sections .card-title").first.inner_text()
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
            "() => document.querySelectorAll('#home-sections .news-card').length === 20",
            timeout=10_000,
        )

        page.locator('button[aria-controls="otakuSubCategories"]').click()
        page.locator('[data-sb-category="anime"]').click()
        page.wait_for_function(
            "() => document.querySelectorAll('#news-grid .news-card').length >= 24",
            timeout=10_000,
        )
        page.locator("#load-more-btn").click()
        page.wait_for_function(
            "() => document.querySelectorAll('#news-grid .news-card').length > 24",
            timeout=10_000,
        )

        page.locator('[data-sb-category="all"]').click()
        page.wait_for_function(
            "() => document.querySelectorAll('#home-sections .news-card').length === 20",
            timeout=10_000,
        )

        bookmark = page.locator("#home-sections .card-bookmark-btn").first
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
        page.locator("#home-sections .card-bookmark-btn").first.click()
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
            "() => document.querySelectorAll('#home-sections .news-card').length === 20",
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
        target_category = latest["articles"][0].get("category")
        if target_category not in HOME_SECTION_SLUGS:
            target_category = "anime"
        fresh_article = dict(latest["articles"][0])
        fresh_article.update({
            "id": "manual-refresh-regression-20261222",
            "category": target_category,
            "content_kind": "news",
            "title": "Manual Refresh Regression Article",
            "title_ar": "اختبار وصول خبر جديد عبر التحديث اليدوي",
            "summary": "Synthetic browser-test article used only to verify manual refresh.",
            "summary_ar": "خبر تجريبي للتحقق من زر التحديث اليدوي.",
            "is_adult": False,
            "isNSFW": False,
            "genres": [],
            "work_info": None,
            "published_at": (datetime.fromisoformat(latest["articles"][0]["published_at"].replace("Z", "+00:00")) + timedelta(seconds=1)).isoformat().replace("+00:00", "Z"),
        })
        refreshed_payload = dict(latest)
        refreshed_payload["last_updated"] = fresh_article["published_at"]
        refreshed_payload["articles"] = [fresh_article] + latest["articles"]
        refreshed_payload["count"] = len(refreshed_payload["articles"])

        intercepted_urls = []

        def fulfill_latest(route):
            intercepted_urls.append(route.request.url)
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(refreshed_payload, ensure_ascii=False),
            )

        page.route("**/data/latest.json", fulfill_latest)
        page.locator('button[aria-controls="otakuSubSettings"]').click()
        page.locator("#refresh-feed-btn").click()

        page.wait_for_function(
            """(category) => [...document.querySelectorAll(
              `#home-sections [data-home-category="${category}"] .card-title`
            )].some(card => card.textContent.includes('اختبار وصول خبر جديد'))""",
            arg=target_category,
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



def test_theme_toggle_switches_and_persists_light_and_dark_modes():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(service_workers="block")
        page = context.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")

        toggle = page.locator("#oz-theme-toggle")
        page.evaluate("() => localStorage.removeItem('otaku_pulse_theme')")
        page.reload(wait_until="domcontentloaded")
        toggle = page.locator("#oz-theme-toggle")
        initial = page.locator("html").get_attribute("data-theme")
        assert initial in ("dark", "light")

        toggle.click()
        switched = "light" if initial == "dark" else "dark"
        assert page.locator("html").get_attribute("data-theme") == switched
        assert page.locator("#oz-theme-toggle").get_attribute("aria-checked") == str(switched == "light").lower()
        assert page.evaluate("() => localStorage.getItem('otaku_pulse_theme')") == switched

        page.reload(wait_until="domcontentloaded")
        assert page.locator("html").get_attribute("data-theme") == switched
        page.locator("#oz-theme-toggle").click()
        assert page.locator("html").get_attribute("data-theme") == initial

        context.close()
        browser.close()


def test_accessibility_keyboard_names_and_responsive_layout():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(
            service_workers="block", viewport={"width": 1280, "height": 900}
        )
        page = context.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded")
        page.wait_for_function(
            "() => document.querySelectorAll('#home-sections .news-card').length === 20",
            timeout=20_000,
        )
        assert page.locator('[data-sb-content-kind="review"]').count() == 1
        assert page.locator('[data-sb-content-kind="news"]').count() == 1
        page.evaluate("() => document.querySelector('[data-sb-content-kind=review]').click()")
        assert "is-active" in (page.locator('[data-sb-content-kind="review"]').get_attribute("class") or "")
        page.evaluate("() => document.querySelector('[data-sb-content-kind=news]').click()")
        assert "is-active" in (page.locator('[data-sb-content-kind="news"]').get_attribute("class") or "")

        audit = page.evaluate("""() => {
          const inputs = [...document.querySelectorAll('input:not([type="hidden"]), select, textarea')]
            .filter((el) => el.getClientRects().length);
          const unnamedInputs = inputs.filter((el) =>
            !(el.labels && el.labels.length) &&
            !el.getAttribute('aria-label') &&
            !el.getAttribute('aria-labelledby') &&
            !el.getAttribute('title')
          ).map((el) => el.id || el.outerHTML.slice(0, 100));
          const unnamedButtons = [...document.querySelectorAll('button')]
            .filter((el) => el.getClientRects().length)
            .filter((el) => !el.getAttribute('aria-label') &&
              !el.getAttribute('aria-labelledby') &&
              !el.getAttribute('title') &&
              !el.textContent.trim())
            .map((el) => el.id || el.outerHTML.slice(0, 100));
          return {
            unnamedInputs,
            unnamedButtons,
            emptyImageSources: [...document.querySelectorAll('img[src=""]')].map((el) => el.id || el.outerHTML)
          };
        }""")
        assert not audit["unnamedInputs"], audit
        assert not audit["unnamedButtons"], audit
        assert not audit["emptyImageSources"], audit

        # Keyboard users must see a focus indicator on custom-styled controls.
        page.keyboard.press("Tab")
        focus_state = page.evaluate("""() => ({
          className: document.activeElement.className,
          outlineStyle: getComputedStyle(document.activeElement).outlineStyle,
          outlineWidth: getComputedStyle(document.activeElement).outlineWidth
        })""")
        assert "skip-link" in focus_state["className"], focus_state
        assert focus_state["outlineStyle"] == "solid" and focus_state["outlineWidth"] == "2px", focus_state

        # Escape closes the compact search and returns focus to its toggle.
        page.locator("#oz-search-toggle").uncheck()
        page.locator("#oz-search-input").fill("keyboard test")
        page.keyboard.press("Escape")
        assert page.locator("#oz-search-toggle").is_checked()
        assert page.evaluate("() => document.activeElement.id") == "oz-search-toggle"

        # Escape closes the drawer and restores focus to its opener.
        page.set_viewport_size({"width": 768, "height": 900})
        page.locator("#otakuSidebarToggle").click()
        assert "is-open" in (page.locator("#otakuSidebar").get_attribute("class") or "")
        page.keyboard.press("Escape")
        assert "is-open" not in (page.locator("#otakuSidebar").get_attribute("class") or "")
        assert page.evaluate("() => document.activeElement.id") == "otakuSidebarToggle"
        page.wait_for_function("() => document.getElementById('otakuSidebarOverlay').hidden")

        # Restore the full feed after the quick-search Escape check.
        page.locator("#oz-search-toggle").uncheck()
        page.locator("#oz-search-input").fill("")
        page.locator("#oz-search-toggle").check()
        page.wait_for_function("() => document.querySelectorAll('#home-sections .news-card').length === 20")

        # Article reader opens from a feed card and closes with Escape.
        page.locator("#home-sections .card-read-btn").first.click()
        page.wait_for_function("() => document.getElementById('article-modal').open")
        page.keyboard.press("Escape")
        page.wait_for_function("() => !document.getElementById('article-modal').open")

        # No horizontal overflow or overlapping header controls at common breakpoints.
        for width in (360, 768, 1280, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            for theme in ("dark", "light"):
                page.locator("html").evaluate("(el, value) => el.setAttribute('data-theme', value)", theme)
                page.wait_for_timeout(80)
                dimensions = page.evaluate("""() => {
                  const header = document.querySelector('.header-actions');
                  const controls = [...header.children].filter((el) => el.getClientRects().length)
                    .map((el) => ({ id: el.id || el.className, rect: el.getBoundingClientRect().toJSON() }));
                  let overlap = false;
                  for (let i = 0; i < controls.length; i++) {
                    for (let j = i + 1; j < controls.length; j++) {
                      const a = controls[i].rect, b = controls[j].rect;
                      if (a.left < b.right - 1 && a.right > b.left + 1 &&
                          a.top < b.bottom - 1 && a.bottom > b.top + 1) overlap = true;
                    }
                  }
                  return {
                    viewport: innerWidth,
                    document: document.documentElement.scrollWidth,
                    body: document.body.scrollWidth,
                    overlap,
                    controls
                  };
                }""")
                assert dimensions["document"] <= width, dimensions
                assert dimensions["body"] <= width, dimensions
                assert not dimensions["overlap"], dimensions

        context.close()
        browser.close()
