"""Read-only live probe of a small sample of published image URLs."""

import json
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scraper.fetcher import is_valid_image_url, verify_image_url


def main() -> None:
    payload = json.loads(
        (ROOT / "public" / "data" / "latest.json").read_text(encoding="utf-8")
    )
    candidates = []
    seen = set()
    for article in payload.get("articles", []):
        image_url = str(article.get("image") or "").strip()
        if not image_url or image_url in seen or not is_valid_image_url(image_url):
            continue
        seen.add(image_url)
        candidates.append(image_url)
        if len(candidates) >= 5:
            break

    if not candidates:
        raise SystemExit("No remote image URLs available for the live image smoke test.")

    results = []
    for image_url in candidates:
        results.append({
            "host": urlparse(image_url).hostname,
            "reachable_raster": verify_image_url(image_url),
        })

    healthy = sum(1 for result in results if result["reachable_raster"])
    print("LIVE_IMAGE_SMOKE_RESULTS=" + json.dumps(results, ensure_ascii=False))
    print(f"LIVE_IMAGE_SMOKE_HEALTHY={healthy}/{len(results)}")
    if healthy == 0:
        raise SystemExit("None of the sampled published image URLs passed the live raster probe.")


if __name__ == "__main__":
    main()
