"""Ranked source registry. Unverified feeds are discovered, never guessed."""
from __future__ import annotations

from typing import Any

PREFER_NATIVE_EN_COPY = False

SOURCE_REGISTRY: list[dict[str, Any]] = [
    {"name":"Comic Natalie","priority":100,"lang":"ja","content_kind":"news","categories":["anime","manga"],"fetch_mode":"discover_rss_or_scrape","url":"https://natalie.mu/comic","enabled":True},
    {"name":"LN-News","priority":98,"lang":"ja","content_kind":"news","categories":["light_novel"],"fetch_mode":"discover_rss_or_scrape","url":"https://ln-news.com","enabled":True},
    {"name":"Anime News Network - News","priority":96,"lang":"en","content_kind":"news","categories":["anime","manga","light_novel","manhwa"],"fetch_mode":"verified_rss","rss_url":"https://www.animenewsnetwork.com/news/rss.xml","enabled":True},
    {"name":"Anime! Anime!","priority":95,"lang":"ja","content_kind":"news","categories":["anime"],"fetch_mode":"discover_rss_or_scrape","url":"https://animeanime.jp","enabled":True},
    {"name":"PR Times","priority":94,"lang":"ja","content_kind":"news","categories":["anime","manga","light_novel"],"fetch_mode":"discover_rss_or_scrape","url":"https://prtimes.jp","enabled":True,"relevance_gate":True},
    {"name":"Crunchyroll News EN","priority":93,"lang":"en","content_kind":"news","categories":["anime","donghua"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.crunchyroll.com/news","enabled":True},
    {"name":"Crunchyroll News AR","priority":93,"lang":"ar","content_kind":"news","categories":["anime","donghua"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.crunchyroll.com/ar/news","enabled":True},
    {"name":"ANN - Press Releases","priority":93,"lang":"en","content_kind":"news","categories":["anime","manga","light_novel"],"fetch_mode":"verified_rss","rss_url":"https://www.animenewsnetwork.com/press-release/rss.xml","enabled":True},
    {"name":"Oricon News","priority":92,"lang":"ja","content_kind":"news","categories":["anime","manga"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.oricon.co.jp","enabled":True,"relevance_gate":True},
    {"name":"MANTANWEB","priority":91,"lang":"ja","content_kind":"news","categories":["anime","manga"],"fetch_mode":"discover_rss_or_scrape","url":"https://mantan-web.jp","enabled":True},
    {"name":"ANN - K-Comics","priority":91,"lang":"en","content_kind":"news","categories":["manhwa"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.animenewsnetwork.com/views/?topic=korean","enabled":True},
    {"name":"Anime Corner","priority":89,"lang":"en","content_kind":"news","categories":["anime","manga","donghua"],"fetch_mode":"verified_rss","rss_url":"https://animecorner.me/feed","enabled":True},
    {"name":"Anime Corner - Donghua","priority":88,"lang":"en","content_kind":"news","categories":["donghua"],"fetch_mode":"discover_rss_or_scrape","url":"https://animecorner.me/category/news/donghua-news","enabled":True},
    {"name":"MyAnimeList News","priority":87,"lang":"en","content_kind":"news","categories":["anime","manga"],"fetch_mode":"verified_rss","rss_url":"https://myanimelist.net/rss/news.xml","enabled":True},
    {"name":"Seven Seas Entertainment","priority":86,"lang":"en","content_kind":"news","categories":["manga","light_novel","novel"],"fetch_mode":"discover_rss_or_scrape","url":"https://sevenseasentertainment.com/news","enabled":True},
    {"name":"J-Novel Club","priority":85,"lang":"en","content_kind":"news","categories":["light_novel"],"fetch_mode":"discover_rss_or_scrape","url":"https://j-novel.club","enabled":True},
    {"name":"VIZ Media Blog","priority":84,"lang":"en","content_kind":"news","categories":["manga"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.viz.com/blog","enabled":True},
    {"name":"Kodansha","priority":84,"lang":"en","content_kind":"news","categories":["manga"],"fetch_mode":"discover_rss_or_scrape","url":"https://kodansha.us","enabled":True},
    {"name":"Yen Press","priority":83,"lang":"en","content_kind":"news","categories":["manga","light_novel"],"fetch_mode":"discover_rss_or_scrape","url":"https://yenpress.com","enabled":True},
    {"name":"Ize Press","priority":83,"lang":"en","content_kind":"news","categories":["manhwa","novel"],"fetch_mode":"discover_rss_or_scrape","url":"https://yenpress.com/imprint/ize","enabled":True},
    {"name":"My Donghua Review","priority":81,"lang":"en","content_kind":"news","categories":["donghua"],"fetch_mode":"discover_rss_or_scrape","url":"https://mydonghuareview.com","enabled":True},
    {"name":"ChapterBrief","priority":80,"lang":"en","content_kind":"news","categories":["manhwa"],"fetch_mode":"discover_rss_or_scrape","url":"https://chapterbrief.net","enabled":True},
    {"name":"ANN - Reviews","priority":78,"lang":"en","content_kind":"review","categories":["anime","manga","light_novel"],"fetch_mode":"verified_rss","rss_url":"https://www.animenewsnetwork.com/review/rss.xml","enabled":True},
    {"name":"LiveChart.me","priority":77,"lang":"en","content_kind":"schedule","categories":["anime"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.livechart.me","enabled":True},
    {"name":"WEBTOON","priority":76,"lang":"en","content_kind":"news","categories":["manhwa"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.webtoons.com","enabled":True},
    {"name":"NovelBrief","priority":75,"lang":"en","content_kind":"news","categories":["light_novel","novel"],"fetch_mode":"discover_rss_or_scrape","url":"https://novelbrief.com/blog/category/news","enabled":True},
    {"name":"Tokyo Otaku Mode","priority":74,"lang":"en","content_kind":"news","categories":["anime"],"fetch_mode":"verified_rss","rss_url":"https://otakumode.com/news/feed","enabled":True},
    {"name":"Anime UK News","priority":73,"lang":"en","content_kind":"news","categories":["anime","manga","light_novel"],"fetch_mode":"verified_rss","rss_url":"https://animeuknews.net/feed","enabled":True},
    {"name":"Tappytoon","priority":72,"lang":"en","content_kind":"news","categories":["manhwa"],"fetch_mode":"manual_verify","enabled":False},
    {"name":"Yu Alexius","priority":71,"lang":"en","content_kind":"news","categories":["donghua"],"fetch_mode":"discover_rss_or_scrape","url":"https://yualexius.com","enabled":True},
    {"name":"Wuxiaworld","priority":70,"lang":"en","content_kind":"news","categories":["novel"],"fetch_mode":"manual_verify","enabled":False},
    {"name":"Otaku USA Magazine","priority":68,"lang":"en","content_kind":"news","categories":["anime","manga"],"fetch_mode":"discover_rss_or_scrape","url":"https://otakuusamagazine.com","enabled":True},
    {"name":"IGN Middle East","priority":67,"lang":"ar","content_kind":"news","categories":["anime"],"fetch_mode":"discover_rss_or_scrape","url":"https://me.ign.com/ar/anime-2","enabled":True},
    {"name":"Animehunch","priority":66,"lang":"en","content_kind":"news","categories":["anime","manga"],"fetch_mode":"verified_rss","rss_url":"https://animehunch.com/feed","enabled":True},
    # Honey's Anime disabled temporarily: ssl_expired as of Dec 2026 (do not bypass TLS verification).
    {"name":"Honey's Anime","priority":63,"lang":"en","content_kind":"news","categories":["anime"],"fetch_mode":"verified_rss","rss_url":"https://honeysanime.com/feed","enabled":False},
    {"name":"Reddit r/Donghua","priority":62,"lang":"en","content_kind":"news","categories":["donghua"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.reddit.com/r/Donghua","enabled":True,"reddit":True},
    {"name":"Reddit r/LightNovels","priority":61,"lang":"en","content_kind":"news","categories":["light_novel"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.reddit.com/r/LightNovels","enabled":True,"reddit":True},
    {"name":"Anime Trending","priority":58,"lang":"en","content_kind":"news","categories":["anime"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.animetrending.com","enabled":True,"monitor_only":True},
    {"name":"MangaUpdates","priority":55,"lang":"en","content_kind":"tracker","categories":["manga","manhwa"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.mangaupdates.com","enabled":True},
    {"name":"Novel Updates","priority":54,"lang":"en","content_kind":"tracker","categories":["novel","light_novel"],"fetch_mode":"discover_rss_or_scrape","url":"https://www.novelupdates.com","enabled":True},
    {"name":"RanobeDB","priority":52,"lang":"en","content_kind":"tracker","categories":["light_novel"],"fetch_mode":"discover_rss_or_scrape","url":"https://ranobedb.org","enabled":True},
    {"name":"English Light Novels","priority":35,"lang":"en","content_kind":"news","categories":["light_novel"],"fetch_mode":"archive_only","url":"https://englishlightnovels.com","enabled":False},
    {"name":"TrueGaming Boards","priority":20,"lang":"ar","content_kind":"discussion","categories":[],"fetch_mode":"disabled","url":"https://www.true-gaming.net/boards","enabled":False},
    {"name":"Tapas","priority":0,"lang":"en","content_kind":"news","categories":["manhwa"],"fetch_mode":"disabled","url":"https://tapas.io","enabled":False},
]

_ALIASES = {
    "anime news network": "Anime News Network - News",
    "myanimelist": "MyAnimeList News",
    "crunchyroll news": "Crunchyroll News EN",
    "mal manga": "MyAnimeList News",
    "ann manga": "ANN - K-Comics",
    "viz media news": "VIZ Media Blog",
    "kodansha news": "Kodansha",
    "webtoon news": "WEBTOON",
    "light novel releases": "Reddit r/LightNovels",
    "manhwa community feed": "Reddit r/LightNovels",
    "donghua community feed": "Reddit r/Donghua",
}

def canonical_source_name(name: str) -> str:
    """Resolve legacy source aliases to their canonical registry name."""
    raw = str(name or "").strip()
    if not raw:
        return ""
    return _ALIASES.get(raw.lower(), raw)


def source_meta(name: str, url: str = "") -> dict[str, Any]:
    canonical = canonical_source_name(name).lower()
    for item in SOURCE_REGISTRY:
        if item["name"].lower() == canonical:
            return dict(item)
    host = str(url or "").strip().lower()
    if host:
        for item in SOURCE_REGISTRY:
            item_url = str(item.get("rss_url") or item.get("url") or "").strip().lower()
            if item_url and (item_url in host or host in item_url):
                return dict(item)
    return {"name": name or "Unknown source", "priority": 50, "lang": "en", "content_kind": "news", "categories": [], "fetch_mode": "legacy", "enabled": True}

def enabled_discovery_sources() -> list[dict[str, Any]]:
    return [dict(x) for x in SOURCE_REGISTRY if x.get("enabled") and x.get("fetch_mode") == "discover_rss_or_scrape"]

def enabled_verified_sources() -> list[dict[str, Any]]:
    return [dict(x) for x in SOURCE_REGISTRY if x.get("enabled") and x.get("fetch_mode") == "verified_rss"]
