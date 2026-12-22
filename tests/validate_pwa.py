#!/usr/bin/env python3
"""Static regression checks for the service-worker/PWA implementation."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SW = (ROOT / "public" / "sw.js").read_text(encoding="utf-8")
APP = (ROOT / "public" / "js" / "app.js").read_text(encoding="utf-8")
HTML = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
MANIFEST = (ROOT / "public" / "manifest.json").read_text(encoding="utf-8")


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)
    print(f"  OK {message}")


def main() -> None:
    check("const CACHE_PREFIX = 'otaku-zone-';" in SW, "project-scoped cache prefix exists")
    check("key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME" in SW,
          "activation only removes older project caches")
    check("'/firebase-config.js'" in SW, "Firebase configuration is included in the app shell")
    check("Promise.allSettled(" in SW and "cache.add(url)" in SW,
          "optional shell assets do not make installation fail as a group")
    check("await cache.put(cacheKey, response.clone())" in SW,
          "network-first cache writes use a normalized key and are awaited")
    check("url.searchParams.delete('t')" in SW,
          "feed timestamp parameters do not create duplicate cache entries")
    check("event.waitUntil(networkPromise.then" in SW,
          "stale-while-revalidate refresh is kept alive")
    check("const networkPromise = fetch(request)" in SW,
          "network fetch is independent of Cache Storage availability")
    check("return offlineResponse();" in SW and "status: 503" in SW,
          "offline misses return a valid HTTP response")
    check("navigator.serviceWorker.register('/sw.js').catch((error)" in APP,
          "registration failures are reported without blocking the app")
    check("navigator.serviceWorker" not in HTML,
          "service-worker registration remains outside inline HTML scripts")
    check('"start_url": "/"' in MANIFEST and '"display": "standalone"' in MANIFEST,
          "existing install manifest settings remain present")


if __name__ == "__main__":
    main()
