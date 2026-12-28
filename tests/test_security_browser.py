"""Browser security regression tests for URL handling, script loading, and CSP."""
import os

from playwright.sync_api import sync_playwright


BASE_URL = os.environ.get("PWA_BASE_URL", "http://127.0.0.1:4173")


def _stub_firebase_sdk(page):
    page.route(
        "https://www.gstatic.com/firebasejs/**",
        lambda route: route.fulfill(
            status=200,
            content_type="application/javascript",
            body="window.__firebaseScriptLoaded = true;",
        ),
    )


def test_sanitize_url_rejects_unsafe_schemes_and_enforces_domains():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.add_init_script("window.__OTAKU_SECURITY_TEST_MODE__ = true;")
        _stub_firebase_sdk(page)
        page.goto(BASE_URL, wait_until="domcontentloaded")
        result = page.evaluate("""() => {
          const sanitize = window.__OTAKU_SECURITY_TEST_API__.sanitizeUrl;
          return {
            https: sanitize('https://example.com/a'),
            http: sanitize('http://example.com/a'),
            javascript: sanitize('javascript:alert(1)'),
            file: sanitize('file:///etc/passwd'),
            data: sanitize('data:image/png;base64,AAAA'),
            protocolRelative: sanitize('//evil.example/path'),
            relativeDenied: sanitize('/data/feed.json'),
            relativeAllowed: sanitize('/data/feed.json', { allowRelative: true }),
            relativeProtocolRelative: sanitize('//evil.example/path', { allowRelative: true }),
            anilist: sanitize('https://anilist.co/anime/1', { allowedDomain: 'anilist.co' }),
            anilistSubdomain: sanitize('https://www.anilist.co/anime/1', { allowedDomain: 'anilist.co' }),
            anilistLookalike: sanitize('https://anilist.co.evil.example/anime/1', { allowedDomain: 'anilist.co' }),
            malLookalike: sanitize('https://myanimelist.net.evil.example/anime/1', { allowedDomain: 'myanimelist.net' })
          };
        }""")
        assert result["https"] == "https://example.com/a"
        assert result["http"] == "http://example.com/a"
        for key in ("javascript", "file", "data", "protocolRelative", "relativeDenied",
                    "relativeProtocolRelative", "anilistLookalike", "malLookalike"):
            assert result[key] == "", (key, result)
        assert result["relativeAllowed"] == "/data/feed.json"
        assert result["anilist"].startswith("https://anilist.co/")
        assert result["anilistSubdomain"].startswith("https://www.anilist.co/")
        browser.close()


def test_load_external_script_enforces_firebase_gstatic_allowlist():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.add_init_script("window.__OTAKU_SECURITY_TEST_MODE__ = true;")
        _stub_firebase_sdk(page)
        page.goto(BASE_URL, wait_until="domcontentloaded")
        result = page.evaluate("""async () => {
          const loader = window.__OTAKU_SECURITY_TEST_API__.loadExternalScript;
          const attempts = [];
          for (const url of [
            'https://evil.example/firebasejs/10.14.1/firebase-app-compat.js',
            'http://www.gstatic.com/firebasejs/10.14.1/firebase-app-compat.js',
            'https://www.gstatic.com:444/firebasejs/10.14.1/firebase-app-compat.js',
            'https://www.gstatic.com/firebasejs/10.14.1/firebase-app-compat.js?redirect=https://evil.example',
            'https://www.gstatic.com/other/firebase-app-compat.js',
            'https://www.gstatic.com/firebasejs/10.14.1/firebase-evil-compat.js'
          ]) {
            try { await loader(url); attempts.push(false); }
            catch (_) { attempts.push(true); }
          }
          await loader('https://www.gstatic.com/firebasejs/10.14.1/firebase-app-compat.js');
          return {
            rejected: attempts,
            loaded: window.__firebaseScriptLoaded === true,
            scriptCount: document.querySelectorAll('script[src*="firebase-app-compat.js"]').length
          };
        }""")
        assert result["rejected"] == [True, True, True, True, True, True], result
        assert result["loaded"], result
        assert result["scriptCount"] == 1, result
        browser.close()


def test_pages_csp_and_hsts_headers_have_no_browser_csp_violations():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        violations = []
        _stub_firebase_sdk(page)
        page.on("console", lambda message: violations.append(message.text)
                if "content security policy" in message.text.lower() else None)
        page.on("requestfailed", lambda request: violations.append(request.failure or "request failed")
                if "blocked:csp" in (request.failure or "").lower() else None)

        response = page.goto(BASE_URL, wait_until="domcontentloaded")
        assert response is not None and response.ok
        headers = response.headers
        csp = headers.get("content-security-policy", "")
        assert csp, "Content-Security-Policy response header is missing"
        for directive in (
            "object-src 'none'", "base-uri 'self'", "form-action 'self'",
            "frame-ancestors 'none'", "img-src 'self' https: data:",
            "style-src 'self' 'unsafe-inline'",
            "https://www.gstatic.com", "https://apis.google.com",
            "https://www.youtube.com", "https://*.firebaseapp.com",
            "https://firestore.googleapis.com",
        ):
            assert directive in csp, (directive, csp)
        assert headers.get("strict-transport-security") == "max-age=31536000"

        page.wait_for_function(
            "() => document.querySelectorAll('#home-sections .news-card').length === 20",
            timeout=20_000,
        )
        page.wait_for_timeout(500)
        assert not violations, violations
        browser.close()
