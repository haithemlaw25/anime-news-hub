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

_STATE: dict[str, Any] | None = None
_DIRTY = False
_ALIAS_INDEX: dict[str, set[str]] | None = None


def _norm(text: str | None) -> str:
    if not text:
        return ""
    s = re.sub(r"[^a-z0-9\u0600-\u06ff]+", " ", text.lower()).strip()
    return re.sub(r"\s+", " ", s)


def _empty_db() -> dict[str, Any]:
    return {"version": 1, "works": {}, "aliases": {}, "misses": {}}


def load_db() -> dict[str, Any]:
    global _STATE
    if _STATE is not None:
        return _STATE
    if DB_PATH.exists():
        try:
            data = json.loads(DB_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "works" in data:
                data.setdefault("aliases", {})
                data.setdefault("misses", {})
                _STATE = data
                return _STATE
        except Exception:
            pass
    _STATE = _empty_db()
    return _STATE


def save_db() -> None:
    global _DIRTY
    if not _DIRTY or _STATE is None:
        return
    tmp = DB_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(_STATE, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, DB_PATH)
    _DIRTY = False


def _is_fresh(entry: dict[str, Any]) -> bool:
    ts = float(entry.get("updated_at") or 0)
    if ts <= 0:
        return False
    wi = (entry.get("result") or {}).get("work_info") or {}
    status = str(wi.get("status") or "").lower()
    ttl = TTL_FINISHED if any(k in status for k in ("finish", "complete")) else TTL_ONGOING
    return (time.time() - ts) < ttl


def get_by_id(endpoint: str, mal_id: int) -> dict[str, Any] | None:
    if not mal_id:
        return None
    db = load_db()
    entry = db["works"].get(f"{endpoint}:{int(mal_id)}")
    if isinstance(entry, dict) and _is_fresh(entry):
        return entry.get("result")
    return None


def get_by_title(endpoint: str, search_title: str) -> tuple[str, dict[str, Any] | None]:
    nt = _norm(search_title)
    if not nt:
        return "none", None
    key = f"{endpoint}:{nt}"
    db = load_db()
    miss_ts = db["misses"].get(key)
    if miss_ts and (time.time() - float(miss_ts)) < TTL_MISS:
        return "miss", None
    work_key = db["aliases"].get(key)
    if work_key:
        entry = db["works"].get(work_key)
        if isinstance(entry, dict) and _is_fresh(entry):
            return "hit", entry.get("result")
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
        entry = db["works"].get(work_key)
        if isinstance(entry, dict) and isinstance(entry.get("result"), dict) and len(alias) > best_len:
            best_key, best_len = work_key, len(alias)
    return db["works"][best_key].get("result") if best_key else None


def put_work(endpoint: str, result: dict[str, Any], search_title: str | None = None) -> None:
    global _DIRTY, _ALIAS_INDEX
    if not isinstance(result, dict):
        return
    wi = result.get("work_info") or {}
    official_id = wi.get("anilist_id") or wi.get("mal_id")
    if not official_id:
        return
    db = load_db()
    provider = "anilist" if wi.get("anilist_id") else endpoint
    work_key = f"{provider}:{int(official_id)}"
    db["works"][work_key] = {
        "updated_at": int(time.time()),
        "result": result,
    }
    aliases = [search_title, wi.get("title"), wi.get("title_en"), wi.get("title_english"), wi.get("title_romaji"), wi.get("title_native")]
    aliases.extend(wi.get("synonyms") or [])
    for t in aliases:
        nt = _norm(t)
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
    db["misses"][f"{endpoint}:{nt}"] = int(time.time())
    _DIRTY = True
