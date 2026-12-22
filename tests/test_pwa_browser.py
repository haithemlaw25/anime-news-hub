"""Browser-level regression tests for the Otaku News PWA.

The test serves the static public/ directory on localhost so Chromium can exercise
real Service Worker and Cache Storage behavior without touching production.
"""
import os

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
