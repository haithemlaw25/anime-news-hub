"""Multi-provider dynamic model discovery, parallel translation, DeepL & Google Translate fallback, and persistent translation cache."""

import hashlib
import json
import logging
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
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
    "tts",
    "orpheus",
    "whisper",
    "audio",
    "speech",
    "transcribe",
    "embed",
    "embedding",
    "imagen",
    "veo",
    "moderation",
    "guard",
    "prompt-guard",
    "safeguard",
    "live",
    "realtime",
    "aqa",
)

GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"
DEEPL_FREE_API_URL = "https://api-free.deepl.com/v2/translate"
DEEPL_PRO_API_URL = "https://api.deepl.com/v2/translate"

GEMINI_FALLBACK_MODELS: list[str] = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
]
GROQ_FALLBACK_MODELS: list[str] = [
    "llama-3.3-70b-versatile",
    "qwen/qwen3-32b",
    "llama-3.1-8b-instant",
]
OPENROUTER_FALLBACK_MODELS: list[str] = [
    "qwen/qwen3-235b-a22b:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "google/gemini-2.0-flash-exp:free",
    "deepseek/deepseek-chat-v3-0324:free",
    "mistralai/mistral-small-3.1-24b-instruct:free",
]

COOLDOWN_SECONDS = 60.0
RATE_LIMIT_COOLDOWN_SECONDS = 600.0
TRANSLATION_REQUEST_TIMEOUT = min(15, GROQ_BATCH_TIMEOUT)
GEMINI_REQUEST_TIMEOUT = min(10, GROQ_BATCH_TIMEOUT)
TRANSLATION_CONNECT_TIMEOUT = 5
TRANSLATION_HTTP_TIMEOUT: tuple[float, float] = (TRANSLATION_CONNECT_TIMEOUT, TRANSLATION_REQUEST_TIMEOUT)
GEMINI_HTTP_TIMEOUT: tuple[float, float] = (4.0, GEMINI_REQUEST_TIMEOUT)
FALLBACK_REQUEST_TIMEOUT = min(10, REQUEST_TIMEOUT)
FALLBACK_HTTP_TIMEOUT: tuple[float, float] = (4.0, FALLBACK_REQUEST_TIMEOUT)
DISCOVERY_HTTP_TIMEOUT: tuple[float, float] = (4.0, min(10, REQUEST_TIMEOUT))
PER_BATCH_DEADLINE_SECONDS = 45.0
PROVIDER_PRIORITY = ("groq", "gemini")
model_cooldowns: dict[str, float] = {}
_provider_failures: dict[str, int] = {}
_provider_tripped: set[str] = set()
_discovered_providers_cache: dict[tuple[str, str], list[tuple[str, str, list[str]]]] = {}
_cooldown_lock = threading.Lock()

_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06ff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{3,}")
_GLOSSARY_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"المان[غج]ا\s+الخفيفة"), "الرواية الخفيفة"),
    (re.compile(r"مان[غج]ا\s+خفيفة"), "رواية خفيفة"),
    (re.compile(r"لايت\s+نوفل"), "الرواية الخفيفة"),
    (re.compile(r"ويب\s+نوفل"), "رواية الويب"),
)
_GENERIC_ANILIST_FILLER_RE = re.compile(
    r"(?:إصدار\s+جديد(?:\s+س[ُ]?\s*جل)?\s+على\s+AniList|"
    r"إعلان\s+(?:أنمي|مانغا|مانهوا|دونغهوا|رواية)\s+جديد\s+على\s+AniList|"
    r"New\s+.{1,40}\s+(?:release|announcement)\s+on\s+AniList)",
    re.IGNORECASE,
)


def apply_arabic_glossary(text: str) -> str:
    """Fast 0ms Arabic terminology post-processor for anime/manga/novel terms."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return ""
    for pattern, replacement in _GLOSSARY_RULES:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def is_generic_anilist_filler(text: str) -> bool:
    """Return True if text is only a generic AniList-only filler string."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return False
    return bool(_GENERIC_ANILIST_FILLER_RE.search(cleaned)) and len(cleaned) < 90


def is_untranslated_or_english(text_ar: str, text_orig: str = "") -> bool:
    """Return True if translated output is empty, identical to source, or lacks Arabic."""
    ar = str(text_ar or "").strip()
    orig = str(text_orig or "").strip()
    if not ar:
        return True
    if orig and ar.lower() == orig.lower():
        return True
    if not _ARABIC_CHAR_RE.search(ar) and _LATIN_WORD_RE.search(ar):
        return True
    return False


def is_provider_tripped(provider: str) -> bool:
    """Return True if provider's per-run circuit breaker has tripped."""
    with _cooldown_lock:
        return provider in _provider_tripped


def record_provider_failure(provider: str) -> None:
    """Increment provider failure counter and trip circuit breaker at threshold."""
    with _cooldown_lock:
        count = _provider_failures.get(provider, 0) + 1
        _provider_failures[provider] = count
        if count >= CIRCUIT_BREAKER_THRESHOLD and provider not in _provider_tripped:
            _provider_tripped.add(provider)
            logger.warning("Provider circuit breaker OPEN for %s for the rest of this run", provider)


def record_provider_success(provider: str) -> None:
    """Reset consecutive failure count for provider."""
    with _cooldown_lock:
        _provider_failures[provider] = 0


def reset_provider_circuit_breakers() -> None:
    """Reset per-run provider circuit breakers, cooldowns, and model discovery cache."""
    with _cooldown_lock:
        _provider_failures.clear()
        _provider_tripped.clear()
        model_cooldowns.clear()
        _discovered_providers_cache.clear()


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
            if isinstance(v, dict) and (v.get("title_ar") or v.get("summary_ar") or v.get("description_ar"))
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


def _version_tuple(model_id: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", model_id)[:4])


def discover_gemini_models(api_key: str) -> list[str]:
    """Query Gemini's /models endpoint, filter generateContent flash models, and rank newest first."""
    if not api_key:
        return []
    excluded = _NON_CHAT_MODEL_TOKENS + ("pro", "ultra")
    try:
        resp = requests.get(
            GEMINI_MODELS_URL,
            params={"key": api_key},
            headers={"Accept": "application/json"},
            timeout=DISCOVERY_HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        models = resp.json().get("models") or []
        candidates: list[str] = []
        for m in models:
            if not isinstance(m, dict):
                continue
            methods = m.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            raw_name = str(m.get("name") or "")
            model_id = raw_name.removeprefix("models/").strip()
            mid_l = model_id.lower()
            if not model_id or any(tok in mid_l for tok in excluded):
                continue
            candidates.append(model_id)

        candidates.sort(
            key=lambda mid: (
                1 if "flash" in mid.lower() else 0,
                _version_tuple(mid),
                1 if "flash-lite" not in mid.lower() else 0,
                1 if "exp" not in mid.lower() and "preview" not in mid.lower() else 0,
            ),
            reverse=True,
        )
        if candidates:
            logger.info("Discovered Gemini models: %s", candidates[:5])
            return candidates
    except Exception as exc:
        logger.warning("Gemini model discovery failed (%s); using fallback list.", exc)
    return list(GEMINI_FALLBACK_MODELS)


def discover_groq_models(api_key: str) -> list[str]:
    """Query Groq's /models endpoint, exclude non-chat/120b models, and rank preferred models first."""
    if not api_key:
        return []
    excluded = _NON_CHAT_MODEL_TOKENS + ("120b", "allam")
    try:
        resp = requests.get(
            GROQ_MODELS_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
            },
            timeout=DISCOVERY_HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        models = resp.json().get("data") or []
        active_chat_models = [
            str(m.get("id"))
            for m in models
            if isinstance(m, dict)
            and m.get("active") is not False
            and m.get("id")
            and not any(tok in str(m.get("id")).lower() for tok in excluded)
        ]

        def _groq_rank(mid: str) -> tuple[int, tuple[int, ...]]:
            mid_l = mid.lower()
            if "llama-3.3-70b" in mid_l:
                tier = 4
            elif "qwen" in mid_l:
                tier = 3
            elif "llama-3.1-8b" in mid_l:
                tier = 2
            elif any(p in mid_l for p in GROQ_MODEL_PRIORITY):
                tier = 1
            else:
                tier = 0
            return (tier, _version_tuple(mid))

        active_chat_models.sort(key=_groq_rank, reverse=True)
        if active_chat_models:
            logger.info("Discovered active Groq models: %s", active_chat_models[:5])
            return active_chat_models
    except Exception as exc:
        logger.warning("Groq model discovery failed (%s); using fallback list.", exc)
    return list(GROQ_FALLBACK_MODELS)


def discover_groq_model(api_key: str) -> str | None:
    """Query Groq's /models endpoint and pick the top-ranked active chat model."""
    models = discover_groq_models(api_key)
    return models[0] if models else None


def discover_openrouter_models(api_key: str) -> list[str]:
    """Query OpenRouter's /models endpoint, filter active :free chat models, and rank multilingual models."""
    if not api_key:
        return []
    priority_tokens = ("qwen", "llama-3.3-70b", "gemini", "deepseek", "mistral")
    try:
        resp = requests.get(
            OPENROUTER_MODELS_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
            },
            timeout=DISCOVERY_HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        models = resp.json().get("data") or []
        free_models: list[str] = []
        for m in models:
            if not isinstance(m, dict):
                continue
            mid = str(m.get("id") or "").strip()
            mid_l = mid.lower()
            if not mid or ":free" not in mid_l:
                continue
            if any(tok in mid_l for tok in _NON_CHAT_MODEL_TOKENS):
                continue
            free_models.append(mid)

        def _or_rank(mid: str) -> tuple[int, tuple[int, ...]]:
            mid_l = mid.lower()
            tier = 0
            for idx, tok in enumerate(priority_tokens):
                if tok in mid_l:
                    tier = len(priority_tokens) - idx
                    break
            return (tier, _version_tuple(mid))

        free_models.sort(key=_or_rank, reverse=True)
        if free_models:
            logger.info("Discovered OpenRouter :free models: %s", free_models[:5])
            return free_models
    except Exception as exc:
        logger.warning("OpenRouter model discovery failed (%s); using fallback list.", exc)
    return list(OPENROUTER_FALLBACK_MODELS)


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
                timeout=TRANSLATION_HTTP_TIMEOUT,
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


def is_model_in_cooldown(provider: str, model_id: str) -> bool:
    """Return True if provider:model_id is currently in cooldown."""
    key = f"{provider}:{model_id}"
    with _cooldown_lock:
        expiry = model_cooldowns.get(key, 0.0)
        if expiry > time.time():
            return True
        if key in model_cooldowns:
            model_cooldowns.pop(key, None)
        return False


def mark_model_cooldown(provider: str, model_id: str, duration: float = COOLDOWN_SECONDS) -> None:
    """Place provider:model_id in cooldown for `duration` seconds."""
    key = f"{provider}:{model_id}"
    with _cooldown_lock:
        model_cooldowns[key] = time.time() + duration
    logger.warning("Placed %s in cooldown for %.0fs", key, duration)


def _call_gemini_batch(api_key: str, model_id: str, prompt: str) -> str:
    url = f"{GEMINI_MODELS_URL}/{model_id}:generateContent"
    resp = requests.post(
        url,
        params={"key": api_key},
        headers={"Content-Type": "application/json"},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": GROQ_TEMPERATURE,
                "maxOutputTokens": 4096,
                "responseMimeType": "application/json",
            },
        },
        timeout=GEMINI_HTTP_TIMEOUT,
    )
    if resp.status_code == 429 or 500 <= resp.status_code < 600:
        raise requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
    resp.raise_for_status()
    data = resp.json()
    return str(data["candidates"][0]["content"]["parts"][0]["text"])


def _call_openai_compat_batch(
    url: str,
    api_key: str,
    model_id: str,
    prompt: str,
    extra_headers: dict[str, str] | None = None,
) -> str:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)
    resp = requests.post(
        url,
        headers=headers,
        json={
            "model": model_id,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": GROQ_TEMPERATURE,
            "max_tokens": 4096,
        },
        timeout=TRANSLATION_HTTP_TIMEOUT,
    )
    if resp.status_code == 429 or 500 <= resp.status_code < 600:
        raise requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
    resp.raise_for_status()
    data = resp.json()
    return str(data["choices"][0]["message"]["content"])


def _has_valid_arabic_batch(
    parsed: dict[int, dict[str, Any]],
    batch_payload: list[dict[str, Any]],
) -> bool:
    """Quality gate: ensure at least one item has non-empty, non-English Arabic output."""
    if not parsed:
        return False
    for idx, res in parsed.items():
        orig = batch_payload[idx].get("title", "") if 0 <= idx < len(batch_payload) else ""
        t_ar = res.get("title_ar", "")
        if not is_untranslated_or_english(t_ar, orig):
            return True
    return False


def _translate_batch_with_failover(
    chunk_idx: int,
    batch_payload: list[dict[str, Any]],
    active_providers: list[tuple[str, str, list[str]]],
) -> dict[int, dict[str, Any]]:
    """Translate one batch in quality/speed priority order with per-run circuit breaker & cooldown failover."""
    if chunk_idx > 0:
        time.sleep(2.5)
    else:
        time.sleep(random.uniform(0.05, 0.25))
    prompt = build_translation_prompt(batch_payload)
    deadline = time.monotonic() + PER_BATCH_DEADLINE_SECONDS

    for provider, api_key, models in active_providers:
        if time.monotonic() >= deadline:
            logger.warning("Batch %d hit per-batch deadline (%.1fs); stopping failover", chunk_idx, PER_BATCH_DEADLINE_SECONDS)
            return {}
        if is_provider_tripped(provider):
            continue
        for model_id in models:
            if time.monotonic() >= deadline:
                logger.warning("Batch %d hit per-batch deadline (%.1fs); stopping failover", chunk_idx, PER_BATCH_DEADLINE_SECONDS)
                return {}
            if is_provider_tripped(provider):
                break
            if is_model_in_cooldown(provider, model_id):
                continue
            try:
                logger.info("Batch %d failover attempt -> %s:%s", chunk_idx, provider, model_id)
                if provider == "gemini":
                    content = _call_gemini_batch(api_key, model_id, prompt)
                elif provider == "groq":
                    content = _call_openai_compat_batch(GROQ_API_URL, api_key, model_id, prompt)
                elif provider == "openrouter":
                    content = _call_openai_compat_batch(
                        OPENROUTER_API_URL,
                        api_key,
                        model_id,
                        prompt,
                        extra_headers={
                            "HTTP-Referer": "https://github.com/anime-news-hub",
                            "X-Title": "anime-news-hub",
                        },
                    )
                else:
                    continue

                parsed = parse_translation_response(content, batch_payload)
                if _has_valid_arabic_batch(parsed, batch_payload):
                    record_provider_success(provider)
                    logger.info("Batch %d succeeded via %s:%s (%d items)", chunk_idx, provider, model_id, len(parsed))
                    return parsed
                mark_model_cooldown(provider, model_id)
                record_provider_failure(provider)
                logger.warning("Empty/untranslated response from %s:%s; failing over", provider, model_id)
            except requests.Timeout as exc:
                mark_model_cooldown(provider, model_id)
                record_provider_failure(provider)
                logger.warning("Timeout on %s:%s (%s); failing over", provider, model_id, exc)
            except requests.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else None
                if status in (400, 404):
                    mark_model_cooldown(provider, model_id, duration=COOLDOWN_SECONDS * 5)
                    logger.warning("Model-specific HTTP %s on %s:%s; skipping model only", status, provider, model_id)
                elif status == 429:
                    mark_model_cooldown(provider, model_id, duration=RATE_LIMIT_COOLDOWN_SECONDS)
                    record_provider_failure(provider)
                    logger.warning("HTTP error on %s:%s (%s); failing over", provider, model_id, exc)
                elif status is not None and 500 <= status < 600:
                    mark_model_cooldown(provider, model_id)
                    record_provider_failure(provider)
                    logger.warning("HTTP error on %s:%s (%s); failing over", provider, model_id, exc)
                else:
                    mark_model_cooldown(provider, model_id)
                    record_provider_failure(provider)
                    logger.warning("HTTP error on %s:%s (%s); failing over", provider, model_id, exc)
            except Exception as exc:
                mark_model_cooldown(provider, model_id)
                record_provider_failure(provider)
                logger.warning("Provider %s:%s failed (%s); failing over", provider, model_id, exc)
    logger.warning("Batch %d exhausted all providers without valid translation", chunk_idx)
    return {}


def translate_batch_deepl(texts: list[str], api_key: str, target_lang: str = "AR") -> list[str]:
    """Translate a list of texts using DeepL v2 API (:fx free endpoint or pro endpoint)."""
    if not api_key or not texts:
        return list(texts)
    non_empty_indices = [i for i, t in enumerate(texts) if t and t.strip()]
    if not non_empty_indices:
        return list(texts)

    url = DEEPL_FREE_API_URL if api_key.strip().endswith(":fx") else DEEPL_PRO_API_URL
    results = list(texts)
    try:
        payload_texts = [texts[i] for i in non_empty_indices]
        resp = requests.post(
            url,
            headers={
                "Authorization": f"DeepL-Auth-Key {api_key.strip()}",
                "Content-Type": "application/json",
            },
            json={"text": payload_texts, "target_lang": target_lang},
            timeout=FALLBACK_HTTP_TIMEOUT,
        )
        if resp.status_code == 429 or 500 <= resp.status_code < 600:
            record_provider_failure("deepl")
            resp.raise_for_status()
        resp.raise_for_status()
        translations = resp.json().get("translations") or []
        for idx, tr in zip(non_empty_indices, translations):
            translated_text = apply_arabic_glossary(str(tr.get("text") or "").strip())
            if translated_text:
                results[idx] = translated_text
        record_provider_success("deepl")
    except Exception as exc:
        record_provider_failure("deepl")
        logger.warning("DeepL batch translation failed: %s", exc)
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
    resp = requests.get(url, params=params, headers=HEADERS, timeout=FALLBACK_HTTP_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()
    if data and data[0]:
        parts = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]]
        if parts:
            return "".join(parts)
    return text


def translate_batch_google(texts: list[str], target_lang: str = "ar") -> list[str]:
    """Translate a list of texts using strict-timeout Google Translate HTTP endpoint."""
    translated: list[str] = []

    for text in texts:
        if not text or not text.strip():
            translated.append("")
            continue
        result = None
        try:
            result = _translate_single_google_http(text, target_lang)
        except Exception as exc:
            logger.debug("Google HTTP translate failed for '%s': %s", text[:50], exc)
        translated.append(apply_arabic_glossary(result) if result else text)
        time.sleep(0.15)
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
    cached_title = apply_arabic_glossary((entry.get("title_ar") or "").strip())
    cached_summary = apply_arabic_glossary((entry.get("summary_ar") or "").strip())
    if cached_title and not is_untranslated_or_english(cached_title, article.get("title_original") or ""):
        article["title_ar"] = cached_title
        applied = True
    if (
        cached_summary
        and not is_untranslated_or_english(cached_summary, article.get("summary_original") or "")
        and not is_generic_anilist_filler(cached_summary)
    ):
        article["summary_ar"] = cached_summary

    # Touch entry to keep it hot in LRU order.
    cache.pop(key, None)
    cache[key] = entry
    return applied


def _apply_batch_results(
    chunk: list[dict[str, Any]],
    batch_results: dict[int, dict[str, Any]],
    cache: dict[str, dict[str, str]],
) -> int:
    translated_count = 0
    for idx, art in enumerate(chunk):
        if idx not in batch_results:
            continue
        res = batch_results[idx]
        t_ar = apply_arabic_glossary(res.get("title_ar", ""))
        s_ar = apply_arabic_glossary(res.get("summary_ar", ""))
        c_title = res.get("canonical_title", "")
        g_raw = res.get("genres") or []
        g_adult = bool(res.get("is_adult", False))
        if t_ar and not is_untranslated_or_english(t_ar, art.get("title_original") or ""):
            art["title_ar"] = t_ar
            translated_count += 1
        if (
            art.get("summary_original")
            and s_ar
            and not is_untranslated_or_english(s_ar, art.get("summary_original") or "")
            and not is_generic_anilist_filler(s_ar)
        ):
            art["summary_ar"] = s_ar
        elif is_generic_anilist_filler(s_ar):
            art["summary_ar"] = ""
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
    return translated_count


def _discover_active_providers(groq_api_key: str | None = None) -> list[tuple[str, str, list[str]]]:
    """Discover live models once per run (cached across all translation phases)."""
    gemini_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    groq_key = (groq_api_key or os.environ.get("GROQ_API_KEY") or "").strip()
    cache_key = (groq_key, gemini_key)
    with _cooldown_lock:
        cached = _discovered_providers_cache.get(cache_key)
        if cached is not None:
            return list(cached)

    providers: list[tuple[str, str, list[str]]] = []
    if groq_key and not is_provider_tripped("groq"):
        models = discover_groq_models(groq_key)
        if models:
            providers.append(("groq", groq_key, models))
    if gemini_key and not is_provider_tripped("gemini"):
        models = discover_gemini_models(gemini_key)
        if models:
            providers.append(("gemini", gemini_key, models))

    with _cooldown_lock:
        _discovered_providers_cache[cache_key] = list(providers)
    return providers


def translate_articles(
    articles: list[dict[str, Any]],
    groq_api_key: str | None = None,
    max_translations: int = MAX_DELTA_TRANSLATIONS,
) -> int:
    """Translate untranslated articles using cache -> parallel multi-provider AI -> DeepL -> Google Translate."""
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
        active_providers = _discover_active_providers(groq_api_key=groq_api_key)

        if active_providers:
            total_chunks = (len(translation_queue) + BATCH_SIZE - 1) // BATCH_SIZE
            chunks: list[tuple[int, list[dict[str, Any]], list[dict[str, Any]]]] = []
            for chunk_idx in range(total_chunks):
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
                chunks.append((chunk_idx, chunk, batch_payload))

            max_workers = 1
            logger.info(
                "Dispatching %d batches across %d providers (max_workers=%d)",
                total_chunks,
                len(active_providers),
                max_workers,
            )
            executor = ThreadPoolExecutor(max_workers=max_workers)
            pool_timeout = min(
                180.0,
                PER_BATCH_DEADLINE_SECONDS * max(1, (total_chunks + max_workers - 1) // max_workers) + 0.5,
            )
            completed_batches = 0
            try:
                future_to_chunk = {
                    executor.submit(
                        _translate_batch_with_failover,
                        chunk_idx,
                        batch_payload,
                        active_providers,
                    ): (chunk_idx, chunk)
                    for chunk_idx, chunk, batch_payload in chunks
                }
                for future in as_completed(future_to_chunk, timeout=pool_timeout):
                    chunk_idx, chunk = future_to_chunk[future]
                    try:
                        batch_results = future.result(timeout=1.0)
                    except Exception as exc:
                        logger.warning("Parallel translation batch %d failed: %s", chunk_idx, exc)
                        batch_results = {}
                    completed_batches += 1
                    applied_now = _apply_batch_results(chunk, batch_results, cache) if batch_results else 0
                    translated_count += applied_now
                    logger.info(
                        "Translation batch %d returned (%d results, %d applied, total=%d)",
                        chunk_idx,
                        len(batch_results),
                        applied_now,
                        translated_count,
                    )
            except TimeoutError:
                logger.warning(
                    "Translation batch pool hit hard deadline (%.1fs); %d/%d batches completed",
                    pool_timeout,
                    completed_batches,
                    total_chunks,
                )
            finally:
                executor.shutdown(wait=False, cancel_futures=True)
            logger.info(
                "AI translation phase complete (%d/%d batches completed, %d items translated)",
                completed_batches,
                total_chunks,
                translated_count,
            )

        remaining_untranslated = [art for art in translation_queue if needs_translation(art)]
        deepl_key = (os.environ.get("DEEPL_API_KEY") or "").strip()
        if remaining_untranslated and deepl_key and not is_provider_tripped("deepl"):
            logger.info(
                "Fallback translating %d articles via DeepL API",
                len(remaining_untranslated),
            )
            titles = [art.get("title_original", "") for art in remaining_untranslated]
            summaries = [art.get("summary_original", "") for art in remaining_untranslated]
            titles_ar = translate_batch_deepl(titles, deepl_key)
            summaries_ar = translate_batch_deepl(summaries, deepl_key)
            for art, t_ar, s_ar in zip(remaining_untranslated, titles_ar, summaries_ar):
                t_clean = apply_arabic_glossary(t_ar)
                s_clean = apply_arabic_glossary(s_ar)
                if t_clean and not is_untranslated_or_english(t_clean, art.get("title_original") or ""):
                    art["title_ar"] = t_clean
                    translated_count += 1
                if (
                    s_clean
                    and not is_untranslated_or_english(s_clean, art.get("summary_original") or "")
                    and not is_generic_anilist_filler(s_clean)
                ):
                    art["summary_ar"] = s_clean
                elif is_generic_anilist_filler(s_clean):
                    art["summary_ar"] = ""
                _cache_article_translation(cache, art)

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
                t_clean = apply_arabic_glossary(t_ar)
                s_clean = apply_arabic_glossary(s_ar)
                if t_clean and not is_untranslated_or_english(t_clean, art.get("title_original") or ""):
                    art["title_ar"] = t_clean
                    translated_count += 1
                if (
                    s_clean
                    and not is_untranslated_or_english(s_clean, art.get("summary_original") or "")
                    and not is_generic_anilist_filler(s_clean)
                ):
                    art["summary_ar"] = s_clean
                elif is_generic_anilist_filler(s_clean):
                    art["summary_ar"] = ""
                _cache_article_translation(cache, art)

    save_translation_cache(cache)
    return translated_count


_SPARSE_ANILIST_RE = re.compile(r"\bNew\s+.+\s+(?:release|announcement)\s+on\s+AniList\b", re.IGNORECASE)


def enrich_sparse_summary_ar(article: dict[str, Any]) -> bool:
    """Strict separation: never copy work_info['description_ar'] into summary_ar."""
    return False


def _build_description_prompt(batch_payload: list[dict[str, Any]]) -> str:
    items = [f"ID: {item['id']}\nSynopsis: {item['description']}" for item in batch_payload]
    joined = "\n---\n".join(items)
    return (
        "Translate each anime/manga/manhwa/novel synopsis below into natural, clean Arabic.\n"
        "Keep character names, proper nouns, and official titles accurate.\n"
        'Return a JSON array with objects: {"id": int, "description_ar": str}.\n\n'
        f"{joined}"
    )


def _parse_description_response(
    content: str,
    batch_payload: list[dict[str, Any]],
) -> dict[int, str]:
    results: dict[int, str] = {}
    try:
        json_match = re.search(r"\[.*\]", content, re.DOTALL)
        if not json_match:
            return results
        parsed = json.loads(json_match.group())
        for item in parsed:
            idx = item.get("id")
            desc_ar = str(item.get("description_ar") or "").strip()
            if isinstance(idx, int) and 0 <= idx < len(batch_payload) and desc_ar:
                results[idx] = desc_ar
    except Exception as exc:
        logger.debug("Failed to parse description translation response: %s", exc)
    return results


def _translate_desc_batch_with_failover(
    chunk_idx: int,
    batch_payload: list[dict[str, Any]],
    active_providers: list[tuple[str, str, list[str]]],
) -> dict[int, str]:
    if chunk_idx > 0:
        time.sleep(2.5)
    else:
        time.sleep(random.uniform(0.05, 0.25))
    prompt = _build_description_prompt(batch_payload)
    deadline = time.monotonic() + PER_BATCH_DEADLINE_SECONDS

    for provider, api_key, models in active_providers:
        if time.monotonic() >= deadline:
            logger.warning("Description batch %d hit per-batch deadline (%.1fs); stopping failover", chunk_idx, PER_BATCH_DEADLINE_SECONDS)
            return {}
        if is_provider_tripped(provider):
            continue
        for model_id in models:
            if time.monotonic() >= deadline:
                logger.warning("Description batch %d hit per-batch deadline (%.1fs); stopping failover", chunk_idx, PER_BATCH_DEADLINE_SECONDS)
                return {}
            if is_provider_tripped(provider):
                break
            if is_model_in_cooldown(provider, model_id):
                continue
            try:
                if provider == "gemini":
                    content = _call_gemini_batch(api_key, model_id, prompt)
                elif provider == "groq":
                    content = _call_openai_compat_batch(GROQ_API_URL, api_key, model_id, prompt)
                elif provider == "openrouter":
                    content = _call_openai_compat_batch(
                        OPENROUTER_API_URL,
                        api_key,
                        model_id,
                        prompt,
                        extra_headers={
                            "HTTP-Referer": "https://github.com/anime-news-hub",
                            "X-Title": "anime-news-hub",
                        },
                    )
                else:
                    continue
                parsed = _parse_description_response(content, batch_payload)
                valid_parsed = {
                    idx: apply_arabic_glossary(desc_ar)
                    for idx, desc_ar in parsed.items()
                    if not is_untranslated_or_english(
                        desc_ar,
                        batch_payload[idx].get("description", "") if 0 <= idx < len(batch_payload) else "",
                    )
                }
                if valid_parsed:
                    record_provider_success(provider)
                    return valid_parsed
                mark_model_cooldown(provider, model_id)
                record_provider_failure(provider)
            except requests.Timeout:
                mark_model_cooldown(provider, model_id)
                record_provider_failure(provider)
            except requests.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else None
                if status in (400, 404):
                    mark_model_cooldown(provider, model_id, duration=COOLDOWN_SECONDS * 5)
                    logger.warning("Model-specific HTTP %s on %s:%s (desc); skipping model only", status, provider, model_id)
                elif status == 429:
                    mark_model_cooldown(provider, model_id, duration=RATE_LIMIT_COOLDOWN_SECONDS)
                    record_provider_failure(provider)
                elif status is not None and 500 <= status < 600:
                    mark_model_cooldown(provider, model_id)
                    record_provider_failure(provider)
                else:
                    mark_model_cooldown(provider, model_id)
                    record_provider_failure(provider)
            except Exception as exc:
                mark_model_cooldown(provider, model_id)
                record_provider_failure(provider)
                logger.debug("Description batch failed on %s:%s (%s)", provider, model_id, exc)
    return {}


def translate_work_descriptions(
    articles: list[dict[str, Any]],
    groq_api_key: str | None = None,
) -> int:
    """Translate work_info['description'] into work_info['description_ar'] and enrich sparse summary_ar."""
    cache = load_translation_cache()
    cache_dirty = False
    pending_by_key: dict[str, str] = {}

    for art in articles:
        wi = art.get("work_info")
        if not isinstance(wi, dict):
            continue
        desc = str(wi.get("description") or "").strip()
        if not desc:
            continue
        desc_ar = str(wi.get("description_ar") or "").strip()
        key = compute_translation_cache_key("work_desc:" + desc)
        if desc_ar and not is_untranslated_or_english(desc_ar, desc):
            wi["description_ar"] = apply_arabic_glossary(desc_ar)
            if key not in cache:
                cache[key] = {"description_ar": wi["description_ar"]}
                cache_dirty = True
            continue
        cached_entry = cache.get(key)
        cached_ar = apply_arabic_glossary(str((cached_entry or {}).get("description_ar") or "").strip())
        if cached_ar and not is_untranslated_or_english(cached_ar, desc):
            wi["description_ar"] = cached_ar
            cache.pop(key, None)
            cache[key] = cached_entry  # type: ignore[assignment]
            cache_dirty = True
        else:
            pending_by_key[key] = desc

    translated_map: dict[str, str] = {}
    if pending_by_key:
        pending_items = list(pending_by_key.items())
        active_providers = _discover_active_providers(groq_api_key=groq_api_key)
        if active_providers:
            total_chunks = (len(pending_items) + BATCH_SIZE - 1) // BATCH_SIZE
            chunks: list[tuple[int, list[tuple[str, str]], list[dict[str, Any]]]] = []
            for chunk_idx in range(total_chunks):
                start = chunk_idx * BATCH_SIZE
                chunk = pending_items[start : start + BATCH_SIZE]
                payload = [{"id": idx, "description": desc} for idx, (_, desc) in enumerate(chunk)]
                chunks.append((chunk_idx, chunk, payload))

            max_workers = 1
            executor = ThreadPoolExecutor(max_workers=max_workers)
            pool_timeout = min(
                180.0,
                PER_BATCH_DEADLINE_SECONDS * max(1, (total_chunks + max_workers - 1) // max_workers) + 0.5,
            )
            try:
                future_to_chunk = {
                    executor.submit(
                        _translate_desc_batch_with_failover,
                        chunk_idx,
                        payload,
                        active_providers,
                    ): chunk
                    for chunk_idx, chunk, payload in chunks
                }
                for future in as_completed(future_to_chunk, timeout=pool_timeout):
                    chunk = future_to_chunk[future]
                    try:
                        res = future.result(timeout=1.0)
                    except Exception:
                        res = {}
                    for idx, desc_ar in res.items():
                        key, orig = chunk[idx]
                        if desc_ar and desc_ar != orig:
                            translated_map[key] = desc_ar
            except TimeoutError:
                logger.warning("Description translation pool hit hard deadline (%.1fs)", pool_timeout)
            finally:
                executor.shutdown(wait=False, cancel_futures=True)

        remaining = [(k, d) for k, d in pending_items if k not in translated_map]
        deepl_key = (os.environ.get("DEEPL_API_KEY") or "").strip()
        if remaining and deepl_key and not is_provider_tripped("deepl"):
            results = translate_batch_deepl([d for _, d in remaining], deepl_key)
            for (key, orig), desc_ar in zip(remaining, results):
                cleaned = apply_arabic_glossary(desc_ar)
                if cleaned and not is_untranslated_or_english(cleaned, orig):
                    translated_map[key] = cleaned

        remaining = [(k, d) for k, d in pending_items if k not in translated_map]
        if remaining:
            results = translate_batch_google([d for _, d in remaining])
            for (key, orig), desc_ar in zip(remaining, results):
                cleaned = apply_arabic_glossary(desc_ar)
                if cleaned and not is_untranslated_or_english(cleaned, orig):
                    translated_map[key] = cleaned

        for key, desc_ar in translated_map.items():
            cache.pop(key, None)
            cache[key] = {"description_ar": desc_ar}
            cache_dirty = True

    for art in articles:
        wi = art.get("work_info")
        if isinstance(wi, dict):
            desc = str(wi.get("description") or "").strip()
            if desc:
                key = compute_translation_cache_key("work_desc:" + desc)
                if key in translated_map:
                    wi["description_ar"] = translated_map[key]

    if cache_dirty:
        save_translation_cache(cache)

    return len(translated_map)
