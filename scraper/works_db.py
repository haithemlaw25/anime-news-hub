import json
import os
import re
import time
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent / "works_db.json"
TTL_ONGOING = 7 * 86400
TTL_FINISHED = 30 * 86400
TTL_MISS = 72 * 3600
TTL_SUSPECT = 12 * 3600
MAX_MISSES = 10000

_STATE: dict[str, Any] | None = None
_DIRTY = False
_ALIAS_INDEX: dict[str, set[str]] | None = None


def _norm(text: str | None) -> str:
    if text is None:
        return ""
    s = re.sub(r"[^a-z0-9\u0600-\u06ff]+", " ", str(text).lower()).strip()
    return re.sub(r"\s+", " ", s)


def _legacy_norm(text: str | None) -> str:
    """Pre-change normalization kept read-only for dual-lookup of legacy alias keys."""
    if text is None:
        return ""
    s = re.sub(r"[a-z0-9\u0600-\u06ff]+", " ", str(text).lower()).strip()
    return re.sub(r"\s+", " ", s)


def _empty_db() -> dict[str, Any]:
    return {"version": 1, "works": {}, "aliases": {}, "misses": {}}


def _safe_timestamp(value: Any) -> float:
    try:
        timestamp = float(value)
        return timestamp if timestamp > 0 and timestamp < float("inf") else 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0


def load_db() -> dict[str, Any]:
    global _STATE
    if _STATE is not None:
        return _STATE
    if DB_PATH.exists():
        try:
            data = json.loads(DB_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("works"), dict):
                data["aliases"] = data.get("aliases") if isinstance(data.get("aliases"), dict) else {}
                data["misses"] = data.get("misses") if isinstance(data.get("misses"), dict) else {}
                _STATE = data
                return _STATE
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
            pass
    _STATE = _empty_db()
    return _STATE


def save_db() -> None:
    global _DIRTY
    if not _DIRTY or _STATE is None:
        return
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB_PATH.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(_STATE, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, DB_PATH)
        _DIRTY = False
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _is_fresh(entry: dict[str, Any]) -> bool:
    ts = _safe_timestamp(entry.get("updated_at"))
    if not ts:
        return False
    result = entry.get("result")
    if not isinstance(result, dict):
        return False
    wi = result.get("work_info")
    wi = wi if isinstance(wi, dict) else {}
    status = str(wi.get("status") or "").lower()
    ttl = TTL_FINISHED if any(k in status for k in ("finish", "complete")) else TTL_ONGOING
    age = time.time() - ts
    return 0 <= age < ttl


def get_by_id(endpoint: str, mal_id: int) -> dict[str, Any] | None:
    try:
        numeric_id = int(mal_id)
    except (TypeError, ValueError, OverflowError):
        return None
    if numeric_id <= 0:
        return None
    db = load_db()
    entry = db["works"].get(f"{endpoint}:{numeric_id}")
    if isinstance(entry, dict) and _is_fresh(entry):
        result = entry.get("result")
        return result if isinstance(result, dict) else None
    return None


def get_by_title(endpoint: str, search_title: str) -> tuple[str, dict[str, Any] | None]:
    nt = _norm(search_title)
    legacy_nt = _legacy_norm(search_title)
    if not nt and not legacy_nt:
        return "none", None
    db = load_db()
    if nt:
        key = f"{endpoint}:{nt}"
        miss_ts = _safe_timestamp(db["misses"].get(key))
        if miss_ts and 0 <= time.time() - miss_ts < TTL_MISS:
            return "miss", None
        work_key = db["aliases"].get(key)
        if isinstance(work_key, str):
            entry = db["works"].get(work_key)
            if isinstance(entry, dict) and _is_fresh(entry):
                result = entry.get("result")
                if isinstance(result, dict):
                    return "hit", result
    if legacy_nt and re.search(r"\w", legacy_nt):
        legacy_key = f"{endpoint}:{legacy_nt}"
        work_key = db["aliases"].get(legacy_key)
        if isinstance(work_key, str):
            entry = db["works"].get(work_key)
            if isinstance(entry, dict) and _is_fresh(entry):
                result = entry.get("result")
                if isinstance(result, dict):
                    return "hit", result
    return "none", None


def match_title_in_text(endpoint: str, headline: str) -> dict[str, Any] | None:
    global _ALIAS_INDEX
    normalized = _norm(headline)
    if len(normalized) < 4:
        return None
    db = load_db()
    if _ALIAS_INDEX is None:
        index: dict[str, set[str]] = {}
        for alias_key in db["aliases"]:
            if not isinstance(alias_key, str):
                continue
            ep, _, alias = alias_key.rpartition(":")
            if not alias:
                continue
            for token in set(alias.split()):
                index.setdefault(f"{ep}:{token}", set()).add(alias_key)
        _ALIAS_INDEX = index
    prefix = f"{endpoint}:"
    candidates: set[str] = set()
    for token in set(normalized.split()):
        candidates.update(_ALIAS_INDEX.get(prefix + token, set()))
    padded = f" {normalized} "
    best_key, best_len = None, 0
    for alias_key in candidates:
        alias = alias_key[len(prefix):]
        if len(alias) < 4 or f" {alias} " not in padded:
            continue
        work_key = db["aliases"].get(alias_key)
        entry = db["works"].get(work_key) if isinstance(work_key, str) else None
        if isinstance(entry, dict) and _is_fresh(entry) and isinstance(entry.get("result"), dict) and len(alias) > best_len:
            best_key, best_len = work_key, len(alias)
    return db["works"][best_key].get("result") if best_key else None


def put_work(endpoint: str, result: dict[str, Any], search_title: str | None = None) -> None:
    global _DIRTY, _ALIAS_INDEX
    if not isinstance(result, dict):
        return
    wi = result.get("work_info")
    if not isinstance(wi, dict):
        return
    official_id = wi.get("anilist_id") or wi.get("mal_id")
    try:
        numeric_id = int(official_id)
    except (TypeError, ValueError, OverflowError):
        return
    if numeric_id <= 0:
        return
    db = load_db()
    provider = "anilist" if wi.get("anilist_id") else endpoint
    work_key = f"{provider}:{numeric_id}"
    db["works"][work_key] = {
        "updated_at": int(time.time()),
        "result": result,
    }
    aliases = [
        search_title, wi.get("title"), wi.get("title_en"), wi.get("title_english"),
        wi.get("title_romaji"), wi.get("title_native"),
    ]
    synonyms = wi.get("synonyms")
    if isinstance(synonyms, list):
        aliases.extend(synonyms)
    for value in aliases:
        nt = _norm(value)
        if nt:
            db["aliases"][f"{endpoint}:{nt}"] = work_key
            db["misses"].pop(f"{endpoint}:{nt}", None)
    _DIRTY = True
    _ALIAS_INDEX = None


def put_miss(endpoint: str, search_title: str) -> None:
    global _DIRTY
    nt = _norm(search_title)
    if not nt:
        return
    db = load_db()
    now = int(time.time())
    db["misses"][f"{endpoint}:{nt}"] = now
    if len(db["misses"]) > MAX_MISSES:
        valid = {
            key: _safe_timestamp(value)
            for key, value in db["misses"].items()
        }
        valid = {key: ts for key, ts in valid.items() if ts and now - ts < TTL_MISS}
        newest = sorted(valid.items(), key=lambda item: item[1], reverse=True)[:MAX_MISSES]
        db["misses"] = {key: int(ts) for key, ts in newest}
    _DIRTY = True
