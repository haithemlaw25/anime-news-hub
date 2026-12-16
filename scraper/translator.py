"""Groq dynamic model discovery, Google Translate fallback, and persistent translation cache."""

import hashlib
import json
import logging
import re
import time
from typing import Any

import requests

try:
    from deep_translator import GoogleTranslator
except ImportError:
    GoogleTranslator = None

try:
    from scraper.classifier import detect_nsfw, extract_genres
    from scraper.config import (
        BATCH_SIZE,
        CANONICAL_GENRES,
        CIRCUIT_BREAKER_THRESHOLD,
        GROQ_API_URL,
        GROQ_BATCH_DELAY,
        GROQ_BATCH_TIMEOUT,
        GROQ_MAX_RETRIES,
        GROQ_MODEL_PRIORITY,
        GROQ_MODELS_URL,
        GROQ_TEMPERATURE,
        HEADERS,
        MAX_DELTA_TRANSLATIONS,
        REQUEST_TIMEOUT,
        TRANSLATION_CACHE_MAX_ENTRIES,
        TRANSLATION_CACHE_PATH,
    )
except ImportError:
    from classifier import detect_nsfw, extract_genres
    from config import (
        BATCH_SIZE,
        CANONICAL_GENRES,
        CIRCUIT_BREAKER_THRESHOLD,
        GROQ_API_URL,
        GROQ_BATCH_DELAY,
        GROQ_BATCH_TIMEOUT,
        GROQ_MAX_RETRIES,
        GROQ_MODEL_PRIORITY,
        GROQ_MODELS_URL,
        GROQ_TEMPERATURE,
        HEADERS,
        MAX_DELTA_TRANSLATIONS,
        REQUEST_TIMEOUT,
        TRANSLATION_CACHE_MAX_ENTRIES,
        TRANSLATION_CACHE_PATH,
    )

logger = logging.getLogger("anime_news_fetcher")

_NON_CHAT_MODEL_TOKENS = (
    "whisper",
    "guard",
    "prompt-guard",
    "safeguard",
    "tts",
    "embed",
    "moderation",
)


def compute_translation_cache_key(url_or_id: str) -> str:
    """Return a deterministic MD5 key for a URL (or pass through an existing MD5 hash)."""
    cleaned = (url_or_id or "").strip()
    if re.fullmatch(r"[0-9a-f]{32}", cleaned):
        return cleaned
    return hashlib.md5(cleaned.encode("utf-8")).hexdigest()


def load_translation_cache() -> dict[str, dict[str, str]]:
    """Load the persistent JSON translation cache from disk."""
    if not TRANSLATION_CACHE_PATH.exists():
        return {}
    try:
        with TRANSLATION_CACHE_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {}
        return {
            str(k): v
            for k, v in data.items()
            if isinstance(v, dict) and (v.get("title_ar") or v.get("summary_ar"))
        }
    except Exception as exc:
        logger.warning("Failed to load translation cache (%s); starting empty.", exc)
        return {}


def save_translation_cache(cache: dict[str, dict[str, str]]) -> None:
    """Persist the translation cache, capped at TRANSLATION_CACHE_MAX_ENTRIES."""
    if len(cache) > TRANSLATION_CACHE_MAX_ENTRIES:
        excess = len(cache) - TRANSLATION_CACHE_MAX_ENTRIES
        for oldest_key in list(cache.keys())[:excess]:
            cache.pop(oldest_key, None)

    TRANSLATION_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with TRANSLATION_CACHE_PATH.open("w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, indent=2)


def _is_chat_model(model_obj: dict[str, Any]) -> bool:
    model_id = str(model_obj.get("id") or "").lower()
    if not model_id:
        return False
    if model_obj.get("active") is False:
        return False
    return not any(token in model_id for token in _NON_CHAT_MODEL_TOKENS)


def discover_groq_model(api_key: str) -> str | None:
    """Query Groq's /models endpoint and pick the first active gpt-oss or llama chat model."""
    if not api_key:
        return None
    try:
        resp = requests.get(
            GROQ_MODELS_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
            },
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        models = resp.json().get("data") or []
        active_chat_models = [
            str(m.get("id")) for m in models if isinstance(m, dict) and _is_chat_model(m)
        ]

        for prefix in GROQ_MODEL_PRIORITY:
            for model_id in active_chat_models:
                if prefix in model_id.lower():
                    logger.info("Discovered active Groq model: %s", model_id)
                    return model_id

        logger.warning("No active gpt-oss or llama chat models found in Groq response.")
    except Exception as exc:
        logger.warning("Groq model discovery failed: %s", exc)
    return None


def needs_translation(article: dict[str, Any]) -> bool:
    """Return True if an article still needs Arabic title or summary translation."""
    title_orig = (article.get("title_original") or "").strip()
    title_ar = (article.get("title_ar") or "").strip()
    if title_orig and (not title_ar or title_ar == title_orig):
        return True

    summary_orig = (article.get("summary_original") or "").strip()
    summary_ar = (article.get("summary_ar") or "").strip()
    if summary_orig and (not summary_ar or summary_ar == summary_orig):
        return True

    return False


class GroqCircuitBreaker:
    """Simple circuit breaker to trip after consecutive Groq API failures."""

    def __init__(self) -> None:
        self.failures = 0
        self.is_open = False

    def record_success(self) -> None:
        self.failures = 0
        self.is_open = False

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= CIRCUIT_BREAKER_THRESHOLD:
            self.is_open = True
            logger.warning("Groq circuit breaker OPEN - falling back to Google Translate")


def build_translation_prompt(batch_payload: list[dict[str, Any]]) -> str:
    """Build the JSON batch translation + entity/genre/18+ classification prompt for Groq."""
    items = [
        f"ID: {item['id']}\nTitle: {item['title']}\nSummary: {item['summary']}"
        for item in batch_payload
    ]
    joined = "\n---\n".join(items)
    allowed_genres = ", ".join(CANONICAL_GENRES)
    return (
        "Translate the following anime/manga/manhwa/donghua/novel news items to Arabic, "
        "extract the exact official series title if applicable, and classify each item's genres and 18+ status.\n"
        "Keep names, titles, and proper nouns in their original form when appropriate.\n"
        "Preserve up to 800 characters in summary_ar without premature '...' truncation.\n"
        "Set canonical_title to the exact official English or Romaji series title if the article is about a specific "
        "anime, manga, manhwa, donghua, or light novel (or \"\" if it is general industry news, studio news, or multi-series roundup).\n"
        f"Allowed genres (pick 1 to 3 most accurate; never default blindly to Sci-Fi): {allowed_genres}.\n"
        "Set is_adult to true ONLY if the work or news involves adult, hentai, ecchi, erotic, nudity, or explicit NSFW themes.\n"
        'Return a JSON array with objects: {"id": int, "title_ar": str, "summary_ar": str, "canonical_title": str, "genres": [str], "is_adult": bool}.\n\n'
        f"{joined}"
    )


def parse_translation_response(
    content: str,
    batch_payload: list[dict[str, Any]],
) -> dict[int, dict[str, Any]]:
    """Parse JSON array translation + classification output from Groq."""
    results: dict[int, dict[str, Any]] = {}
    try:
        json_match = re.search(r"\[.*\]", content, re.DOTALL)
        if not json_match:
            return results
        translations = json.loads(json_match.group())
        for item in translations:
            idx = item.get("id")
            if isinstance(idx, int) and 0 <= idx < len(batch_payload):
                title_ar = str(item.get("title_ar") or "").strip()
                summary_ar = str(item.get("summary_ar") or "").strip()
                canonical_title = str(item.get("canonical_title") or "").strip()
                raw_genres = item.get("genres")
                genres = [str(g).strip() for g in raw_genres] if isinstance(raw_genres, list) else []
                is_adult = bool(item.get("is_adult", False))
                if title_ar or summary_ar or genres or canonical_title:
                    results[idx] = {
                        "title_ar": title_ar,
                        "summary_ar": summary_ar,
                        "canonical_title": canonical_title,
                        "genres": genres,
                        "is_adult": is_adult,
                    }
    except Exception as exc:
        logger.debug("Failed to parse Groq translation response: %s", exc)
    return results


def translate_batch_with_groq(
    api_key: str,
    model: str,
    circuit_breaker: GroqCircuitBreaker,
    batch_payload: list[dict[str, Any]],
) -> dict[int, dict[str, Any]]:
    """Translate a batch of articles using Groq chat completions."""
    results: dict[int, dict[str, Any]] = {}
    for attempt in range(GROQ_MAX_RETRIES):
        try:
            prompt = build_translation_prompt(batch_payload)
            resp = requests.post(
                GROQ_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": GROQ_TEMPERATURE,
                    "max_tokens": 4096,
                },
                timeout=GROQ_BATCH_TIMEOUT,
            )
            if resp.status_code == 429:
                raise requests.RequestException("Rate limited (429)")
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            parsed = parse_translation_response(content, batch_payload)
            circuit_breaker.record_success()
            return parsed
        except Exception as exc:
            circuit_breaker.record_failure()
            logger.warning(
                "Groq translation attempt %d/%d failed: %s",
                attempt + 1,
                GROQ_MAX_RETRIES,
                exc,
            )
            if circuit_breaker.is_open:
                break
            time.sleep(2 ** attempt)
    return results


def _translate_single_google_http(text: str, target_lang: str) -> str:
    url = "https://translate.googleapis.com/translate_a/single"
    params = {
        "client": "gtx",
        "sl": "auto",
        "tl": target_lang,
        "dt": "t",
        "q": text,
    }
    resp = requests.get(url, params=params, headers=HEADERS, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()
    if data and data[0]:
        parts = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]]
        if parts:
            return "".join(parts)
    return text


def translate_batch_google(texts: list[str], target_lang: str = "ar") -> list[str]:
    """Translate a list of texts using deep-translator GoogleTranslator with HTTP fallback."""
    translated: list[str] = []
    translator = (
        GoogleTranslator(source="auto", target=target_lang)
        if GoogleTranslator is not None
        else None
    )

    for text in texts:
        if not text or not text.strip():
            translated.append("")
            continue
        result = None
        if translator is not None:
            try:
                result = translator.translate(text)
            except Exception as exc:
                logger.debug("deep-translator failed for '%s': %s", text[:50], exc)
                if "TooManyRequests" in type(exc).__name__ or "too many requests" in str(exc).lower():
                    translator = None
        if not result:
            try:
                result = _translate_single_google_http(text, target_lang)
            except Exception as exc:
                logger.debug("Google HTTP translate failed for '%s': %s", text[:50], exc)
        translated.append(result if result else text)
        time.sleep(0.25)
    return translated


def _cache_article_translation(
    cache: dict[str, dict[str, str]],
    article: dict[str, Any],
) -> None:
    key = compute_translation_cache_key(article.get("url") or article.get("id") or "")
    if not key:
        return
    # Refresh insertion order so recently used entries stay within the 2,000-entry cap.
    cache.pop(key, None)
    cache[key] = {
        "title_ar": article.get("title_ar") or "",
        "summary_ar": article.get("summary_ar") or "",
    }


def _apply_cached_translation(
    article: dict[str, Any],
    cache: dict[str, dict[str, str]],
) -> bool:
    key = compute_translation_cache_key(article.get("url") or article.get("id") or "")
    entry = cache.get(key)
    if not entry:
        return False

    applied = False
    cached_title = (entry.get("title_ar") or "").strip()
    cached_summary = (entry.get("summary_ar") or "").strip()
    if cached_title and cached_title != article.get("title_original"):
        article["title_ar"] = cached_title
        applied = True
    if cached_summary and cached_summary != article.get("summary_original"):
        article["summary_ar"] = cached_summary

    # Touch entry to keep it hot in LRU order.
    cache.pop(key, None)
    cache[key] = entry
    return applied


def translate_articles(
    articles: list[dict[str, Any]],
    groq_api_key: str | None = None,
    max_translations: int = MAX_DELTA_TRANSLATIONS,
) -> int:
    """Translate untranslated articles using cache -> Groq -> deep-translator fallback."""
    cache = load_translation_cache()
    cache_hits = 0

    for art in articles:
        if needs_translation(art):
            if _apply_cached_translation(art, cache):
                cache_hits += 1
        else:
            key = compute_translation_cache_key(art.get("url") or art.get("id") or "")
            if key and key not in cache:
                _cache_article_translation(cache, art)

    if cache_hits:
        logger.info("Applied %d translations from persistent cache", cache_hits)

    translation_queue = [art for art in articles if needs_translation(art)][:max_translations]
    translated_count = 0

    if translation_queue:
        api_key = (groq_api_key or "").strip()
        groq_model = discover_groq_model(api_key) if api_key else None

        if groq_model:
            circuit_breaker = GroqCircuitBreaker()
            total_chunks = (len(translation_queue) + BATCH_SIZE - 1) // BATCH_SIZE
            for chunk_idx in range(total_chunks):
                if circuit_breaker.is_open:
                    break
                start = chunk_idx * BATCH_SIZE
                chunk = translation_queue[start : start + BATCH_SIZE]
                batch_payload = [
                    {
                        "id": idx,
                        "title": (art.get("title_original") or "").strip(),
                        "summary": (art.get("summary_original") or "").strip(),
                    }
                    for idx, art in enumerate(chunk)
                ]
                logger.info(
                    "Translating batch %d/%d (%d articles) via Groq (%s)",
                    chunk_idx + 1,
                    total_chunks,
                    len(chunk),
                    groq_model,
                )
                batch_results = translate_batch_with_groq(
                    api_key,
                    groq_model,
                    circuit_breaker,
                    batch_payload,
                )
                for idx, art in enumerate(chunk):
                    if idx in batch_results:
                        res = batch_results[idx]
                        t_ar = res.get("title_ar", "")
                        s_ar = res.get("summary_ar", "")
                        c_title = res.get("canonical_title", "")
                        g_raw = res.get("genres") or []
                        g_adult = bool(res.get("is_adult", False))
                        if t_ar and t_ar != art.get("title_original"):
                            art["title_ar"] = t_ar
                            translated_count += 1
                        if art.get("summary_original") and s_ar and s_ar != art.get("summary_original"):
                            art["summary_ar"] = s_ar
                        if "canonical_title" in res:
                            art["canonical_title"] = c_title
                        if g_raw:
                            art["genres"] = extract_genres(
                                art.get("title_original", ""),
                                art.get("summary_original", ""),
                                anilist_genres=art.get("anilist_genres"),
                                category=art.get("category", "general"),
                                groq_genres=g_raw,
                            )
                        if g_adult or detect_nsfw(art.get("title_original", ""), art.get("summary_original", ""), raw_genres=g_raw):
                            art["isNSFW"] = True
                            art["is_adult"] = True
                        _cache_article_translation(cache, art)

                if chunk_idx < total_chunks - 1 and not circuit_breaker.is_open:
                    time.sleep(GROQ_BATCH_DELAY)

        remaining_untranslated = [art for art in translation_queue if needs_translation(art)]
        if remaining_untranslated:
            logger.info(
                "Fallback translating %d articles via Google Translate (deep-translator)",
                len(remaining_untranslated),
            )
            titles = [art.get("title_original", "") for art in remaining_untranslated]
            summaries = [art.get("summary_original", "") for art in remaining_untranslated]
            titles_ar = translate_batch_google(titles)
            summaries_ar = translate_batch_google(summaries)
            for art, t_ar, s_ar in zip(remaining_untranslated, titles_ar, summaries_ar):
                if t_ar and t_ar != art.get("title_original"):
                    art["title_ar"] = t_ar
                    translated_count += 1
                if s_ar and s_ar != art.get("summary_original"):
                    art["summary_ar"] = s_ar
                _cache_article_translation(cache, art)

    save_translation_cache(cache)
    return translated_count
