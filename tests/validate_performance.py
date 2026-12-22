#!/usr/bin/env python3
"""Regression checks for efficient, fresh JSON feed requests."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / "public" / "js" / "app.js").read_text(encoding="utf-8")
HEADERS = (ROOT / "public" / "_headers").read_text(encoding="utf-8")


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)
    print(f"  OK {message}")


def main() -> None:
    check("cache: 'no-cache'" in APP,
          "feed and archive-index requests revalidate instead of bypassing the HTTP cache")
    check("cache: 'no-store'" not in APP,
          "application JSON requests do not disable HTTP cache storage")
    check("data/latest.json?t=" not in APP and "data/feed.json?t=" not in APP,
          "timestamp query strings are not used to defeat conditional requests")

    for path in ("/data/latest.json", "/data/feed.json", "/data/archive-index.json"):
        section = HEADERS.split(path, 1)
        check(len(section) == 2 and "Cache-Control: no-cache, must-revalidate" in section[1].split("\n\n", 1)[0],
              f"{path} retains mandatory revalidation for freshness")


if __name__ == "__main__":
    main()
