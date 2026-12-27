"""Structured multilingual event extraction and conservative pair decisions."""
from __future__ import annotations

import difflib
import hashlib
import re
from typing import Any

try:
    from rapidfuzz.fuzz import token_sort_ratio
except Exception:  # rapidfuzz is optional in local/minimal environments
    token_sort_ratio = None

_COMPATIBLE_BUNDLE = frozenset({"trailer", "release_date", "visual", "cast_staff"})
_PRIMARY_EVENTS = frozenset({"adaptation", "new_season", "release_date", "delay", "ending", "trailer", "license", "chapter_vol"})
_STOPWORDS = frozenset({
    "the", "a", "an", "of", "in", "on", "to", "for", "and", "or", "with", "is", "are",
    "was", "were", "by", "from", "at", "as", "its", "new", "announces", "announced",
    "reveals", "revealed", "anime", "manga", "official", "news", "update", "confirmed",
    "series", "決定", "発表", "公開", "新", "أنمي", "مانغا", "الموسم", "إعلان",
})
_EVENT_PATTERNS = {
    "adaptation": re.compile(r"anime adaptation|adapted into (?:a )?(?:tv )?anime|アニメ化|映像化|تحويل(?:ه)? لأنمي|اقتباس أنمي", re.I),
    "new_season": re.compile(r"\b(?:season\s*[2-9]|[2-9](?:nd|rd|th)\s+season|new season|second season|third season)\b|第[2-9０-９二三四五六七八九十]+期|第[2-9]シーズン|الموسم\s+(?:الثاني|الثالث|الرابع|الخامس|2|3|4|5)", re.I),
    "release_date": re.compile(r"release date|premiere date|broadcast date|premieres? on|airing starts?|放送開始|放送日|配信日|公開日|موعد العرض|تاريخ العرض|تاريخ الإصدار", re.I),
    "delay": re.compile(r"\b(?:delay(?:ed)?|postponed|延期|延期決定|تأجيل|تأجل)\b", re.I),
    "ending": re.compile(r"\b(?:final chapter|final episode|series ends?|ending announced|concludes?)\b|完結|最終回|最終章|النهاية|الفصل الأخير", re.I),
    "trailer": re.compile(r"\b(?:main trailer|official trailer|full trailer|teaser|trailers?|promotional video|pv\s*\d*)\b|予告|特報|新PV|PV第|عرض(?: دعائي| تشويقي)|المقطع الترويجي", re.I),
    "visual": re.compile(r"\b(?:key visual|new visual|character visual|poster revealed|visual revealed)\b|キービジュアル|新ビジュアル|ティザービジュアル|صورة ترويجية|ملصق", re.I),
    "cast_staff": re.compile(r"\b(?:cast|voice cast|voice actor|staff announcement|director joins|character voices?)\b|キャスト|声優|スタッフ|طاقم العمل|ممثل صوتي", re.I),
    "license": re.compile(r"\b(?:licensed|license[sd]?|acquires? the rights|publishing rights)\b|ライセンス|出版決定|ترخيص|حقوق النشر", re.I),
    "chapter_vol": re.compile(r"\b(?:chapter|ch\.?|volume|vol\.?|episode|ep\.?)\s*\d+\b|\d+\s*巻|\d+\s*話|第\s*\d+\s*(?:巻|話)|الفصل\s*\d+|المجلد\s*\d+|الحلقة\s*\d+", re.I),
    "merch": re.compile(r"\b(?:figure|nendoroid|perfume|cafe|pop[\s-]?up|lottery|merch(?:andise)?|goods|pre[\s-]?order)\b|フィギュア|一番くじ|香水|グッズ|コラボカフェ|مقهى|مجسم|عطر|منتجات", re.I),
    "review": re.compile(r"\b(?:review|reviews|impressions|reviewed)\b|レビュー|مراجعة", re.I),
    "ranking": re.compile(r"\b(?:ranking|rankings|top\s+\d+|sales ranking|poll results)\b|ランキング|売上|ترتيب|تصنيف", re.I),
}
_MEDIUM_PATTERNS = {
    "anime": re.compile(r"\b(?:anime|tv anime|ova|ona)\b|アニメ|أنمي|انمي", re.I),
    "manga": re.compile(r"\bmanga\b|漫画|マンガ|コミック|مانغا|مانجا", re.I),
    "light_novel": re.compile(r"\b(?:light novel|ranobe|ln)\b|ラノベ|ライトノベル|رواية خفيفة", re.I),
    "web_novel": re.compile(r"\bweb novel\b|web小説|ウェブ小説|رواية ويب", re.I),
    "manhwa": re.compile(r"\b(?:manhwa|webtoon)\b|웹툰|مانهوا|ويبتون", re.I),
    "donghua": re.compile(r"\b(?:donghua|chinese animation)\b|动画|動漫|دانغهوا", re.I),
    "live_action": re.compile(r"\b(?:live[\s-]?action|真人版)\b|تمثيل حي", re.I),
    "game": re.compile(r"\b(?:video game|mobile game|game adaptation|game)\b|ゲーム|لعبة|ألعاب", re.I),
}
_UPDATE_RE = re.compile(r"\b(?:update|delayed|postponed|confirmed|new|second|2nd|final|main trailer|full trailer|teaser|additional|added)\b|続報|延期|第2弾|新PV|最終|追加|تحديث|تأجيل|الثاني|نهائي", re.I)
_ALIAS_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u3040-\u30ff\u3400-\u9fff]+|[\u0600-\u06ff]+", re.I)
_YEAR_RE = re.compile(r"\b(20\d{2})\b")
_DIGIT_TRANSLATION = str.maketrans("٠١٢٣٤٥٦٧٨٩０１２３４５６７８９", "01234567890123456789")
_ORDINALS = {
    "first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3,
    "fourth": 4, "4th": 4, "fifth": 5, "5th": 5, "الثاني": 2, "الثانية": 2,
    "الثالث": 3, "الثالثة": 3, "الرابع": 4, "الرابعة": 4, "الخامس": 5, "الخامسة": 5,
}
_SEASON_NAME = {
    "spring": "spring", "春": "spring", "الربيع": "spring",
    "summer": "summer", "夏": "summer", "الصيف": "summer",
    "fall": "fall", "autumn": "fall", "秋": "fall", "الخريف": "fall",
    "winter": "winter", "冬": "winter", "الشتاء": "winter",
}

def _article_text(article: dict[str, Any]) -> str:
    return " ".join(str(article.get(k) or "") for k in (
        "title_original", "title", "title_ar", "summary_original", "summary", "summary_ar"
    ))

def _work_info(article: dict[str, Any]) -> dict[str, Any]:
    value = article.get("work_info")
    return value if isinstance(value, dict) else {}

def _work_id(article: dict[str, Any]) -> str | None:
    info = _work_info(article)
    if info.get("anilist_id"):
        return "al:" + str(info["anilist_id"])
    if info.get("mal_id"):
        return "mal:" + str(info["mal_id"])
    return str(article.get("work_id") or "").strip() or None

def _work_ids(article: dict[str, Any]) -> set[str]:
    info = _work_info(article)
    ids = set()
    if info.get("anilist_id"):
        ids.add("al:" + str(info["anilist_id"]))
    if info.get("mal_id"):
        ids.add("mal:" + str(info["mal_id"]))
    if article.get("work_id"):
        ids.add(str(article["work_id"]).strip())
    return ids

def _same_work(candidate: dict[str, Any], anchor: dict[str, Any]) -> bool:
    c_ids, a_ids = _work_ids(candidate), _work_ids(anchor)
    if c_ids and a_ids:
        return bool(c_ids.intersection(a_ids))
    return bool(_work_id(candidate) and _work_id(candidate) == _work_id(anchor))

def _aliases(article: dict[str, Any]) -> list[str]:
    info = _work_info(article)
    values = [
        info.get("title_en"), info.get("title_english"), info.get("title_romaji"),
        info.get("title_native"), info.get("title"), article.get("work_title"),
    ]
    synonyms = info.get("synonyms")
    if isinstance(synonyms, list):
        values.extend(synonyms)
    elif isinstance(synonyms, str):
        values.append(synonyms)
    return sorted({str(x).strip() for x in values if isinstance(x, str) and len(x.strip()) >= 3}, key=len, reverse=True)

def _language(article: dict[str, Any]) -> str:
    text = _article_text(article)
    if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", text):
        return "ja"
    if re.search(r"[\u0600-\u06ff]", text):
        return "ar"
    return str(article.get("lang") or "en").lower()[:2]

def _number(value: str) -> int | None:
    try:
        return int(value.translate(_DIGIT_TRANSLATION))
    except (TypeError, ValueError):
        return None

def _slot(patterns: list[str], text: str) -> int | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            for group in match.groups():
                if group and group.isdigit():
                    return _number(group)
                if group and group.lower() in _ORDINALS:
                    return _ORDINALS[group.lower()]
    return None

def extract_event(article: dict[str, Any]) -> dict[str, Any]:
    """Extract a conservative, multilingual structured event signature."""
    text = _article_text(article)
    normalized_digits = text.translate(_DIGIT_TRANSLATION)
    events = {name for name, pattern in _EVENT_PATTERNS.items() if pattern.search(text)}
    slots: dict[str, Any] = {}
    patterns = {
        "season_num": [
            r"\bseason\s*(\d{1,2})\b", r"\b(\d{1,2})(?:st|nd|rd|th)\s+season\b",
            r"\bseason\s+(first|second|third|fourth|fifth)\b",
            r"第\s*([0-9０-９二三四五六七八九十]+)\s*(?:期|シーズン)",
            r"الموسم\s+(الثاني|الثالث|الرابع|الخامس|\d+)",
        ],
        "volume_num": [r"\b(?:volume|vol\.?)\s*#?\s*(\d{1,4})\b", r"第?\s*(\d{1,4})\s*巻", r"المجلد\s*(\d{1,4})"],
        "chapter_num": [r"\b(?:chapter|ch\.?)\s*#?\s*(\d{1,6})\b", r"第?\s*(\d{1,6})\s*話", r"الفصل\s*(\d{1,6})"],
        "episode_num": [r"\b(?:episode|ep\.?)\s*#?\s*(\d{1,4})\b", r"第\s*(\d{1,4})\s*話", r"الحلقة\s*(\d{1,4})"],
        "part_cour_num": [r"\b(?:part|cour)\s*(\d{1,2})\b", r"第\s*(\d{1,2})\s*クール", r"الجزء\s*(\d{1,2})"],
    }
    for key, slot_patterns in patterns.items():
        value = _slot(slot_patterns, normalized_digits)
        if value is not None:
            slots[key] = value
    pv = re.search(r"\bPV\s*[-#]?\s*(\d{1,2})\b|第\s*(\d{1,2})\s*弾", normalized_digits, re.I)
    if pv and (re.search(r"\bPV\s*\d|予告|trailer|teaser|promotional video", text, re.I)):
        slots["pv_num"] = _number(next((g for g in pv.groups() if g), ""))
    year = _YEAR_RE.search(normalized_digits)
    if year:
        slots["target_year"] = int(year.group(1))
    month_map = {
        "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
        "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    }
    month_day = re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2}),?\s+(20\d{2})\b", normalized_digits, re.I)
    jp_day = re.search(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日", normalized_digits)
    if month_day:
        slots["target_date"] = f"{int(month_day.group(3)):04d}-{month_map[month_day.group(1).lower()]:02d}-{int(month_day.group(2)):02d}"
    elif jp_day:
        slots["target_date"] = f"{int(jp_day.group(1)):04d}-{int(jp_day.group(2)):02d}-{int(jp_day.group(3)):02d}"
    season_match = re.search(r"\b(spring|summer|fall|autumn|winter)\b|春|夏|秋|冬|الربيع|الصيف|الخريف|الشتاء", text, re.I)
    if season_match:
        slots["target_season"] = _SEASON_NAME.get(season_match.group(0).lower(), _SEASON_NAME.get(season_match.group(0)))
    if slots.get("volume_num") is not None or slots.get("chapter_num") is not None:
        events.add("chapter_vol")
    media = {name for name, pattern in _MEDIUM_PATTERNS.items() if pattern.search(text)}
    if not media:
        fmt = str(_work_info(article).get("format") or "").upper()
        if fmt in {"TV", "TV_SHORT", "MOVIE", "OVA", "ONA", "SPECIAL"}:
            media.add("anime")
        elif fmt in {"MANGA", "ONE_SHOT"}:
            media.add("manga")
        elif fmt in {"NOVEL"}:
            media.add("light_novel")
    if not media and re.search(r"\bseason\s*\d+\b", text, re.I) and re.search(r"\b(?:trailer|teaser|pv)\b", text, re.I):
        media.add("anime")
    if "adaptation" in events and len(media) > 1:
        media.add("anime")
    content_kind = str(article.get("content_kind") or "").lower()
    if not content_kind:
        if "review" in events: content_kind = "review"
        elif "ranking" in events: content_kind = "ranking"
        elif "merch" in events: content_kind = "merch"
        else: content_kind = "news"
    return {
        "work_id": _work_id(article),
        "subject_medium": sorted(media),
        "event_types": sorted(events),
        "slots": slots,
        "update_markers": sorted(set(m.group(0).lower() for m in _UPDATE_RE.finditer(text))),
        "language": _language(article),
        "content_kind": content_kind,
        "aliases": _aliases(article),
    }

def mask_work_title(title: str, aliases: list[str]) -> str:
    masked = str(title or "")
    for alias in sorted((a for a in aliases if a), key=len, reverse=True):
        if re.search(r"[A-Za-z0-9]", alias):
            masked = re.sub(r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])", " ", masked, flags=re.I)
        else:
            masked = masked.replace(alias, " ")
    return re.sub(r"\s+", " ", masked).strip()

def meaningful_tokens(text: str) -> list[str]:
    tokens = [t.lower() for t in _ALIAS_TOKEN_RE.findall(str(text or ""))]
    return [t for t in tokens if len(t) > 1 and t not in _STOPWORDS and not t.isdigit()]

def _masked_titles(candidate: dict[str, Any], anchor: dict[str, Any]) -> tuple[list[str], list[str]]:
    aliases = list(dict.fromkeys(_aliases(candidate) + _aliases(anchor)))
    c_title = str(candidate.get("title_original") or candidate.get("title") or "")
    a_title = str(anchor.get("title_original") or anchor.get("title") or "")
    return meaningful_tokens(mask_work_title(c_title, aliases)), meaningful_tokens(mask_work_title(a_title, aliases))

def _simhash(text: str) -> int | None:
    if len(text.strip()) < 120:
        return None
    tokens = meaningful_tokens(text)
    if len(tokens) < 8:
        return None
    vector = [0] * 64
    for token in tokens:
        digest = int.from_bytes(hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest(), "big")
        for bit in range(64):
            vector[bit] += 1 if (digest >> bit) & 1 else -1
    value = 0
    for bit, weight in enumerate(vector):
        if weight >= 0:
            value |= 1 << bit
    return value

def _hamming(left: int, right: int) -> int:
    return (left ^ right).bit_count()

def _composite(candidate_tokens: list[str], anchor_tokens: list[str]) -> float:
    if len(candidate_tokens) < 2 or len(anchor_tokens) < 2:
        return 0.0
    left, right = " ".join(sorted(candidate_tokens)), " ".join(sorted(anchor_tokens))
    ratio = (token_sort_ratio(left, right) / 100.0) if token_sort_ratio else difflib.SequenceMatcher(None, left, right).ratio()
    a, b = set(candidate_tokens), set(anchor_tokens)
    jaccard = len(a & b) / len(a | b) if a | b else 0.0
    return 0.5 * ratio + 0.5 * jaccard

def _epoch(article: dict[str, Any]) -> int:
    value = article.get("published_epoch")
    try:
        if value:
            return int(float(value))
    except (TypeError, ValueError, OverflowError):
        pass
    raw = str(article.get("published_at") or "")
    try:
        from datetime import datetime
        return int(datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError, OverflowError):
        return 0

def _canonical(article_or_url: Any) -> str:
    if isinstance(article_or_url, dict):
        url = article_or_url.get("resolved_url") or article_or_url.get("url") or ""
    else:
        url = article_or_url or ""
    try:
        try:
            from scraper.publisher import canonicalize_url
        except ImportError:
            from publisher import canonicalize_url
        return canonicalize_url(str(url))
    except Exception:
        return str(url or "").split("#", 1)[0].rstrip("/")

def _prepare_article(article: dict[str, Any]) -> dict[str, Any]:
    """Precompute expensive regex/hash/URL fields once per article for fast dedup."""
    event = extract_event(article)
    summary = str(article.get("summary_original") or article.get("summary") or "")
    title = str(article.get("title_original") or article.get("title") or "")
    aliases = event.get("aliases") or []
    masked_self = mask_work_title(title, aliases) if aliases else title
    return {
        "event": event,
        "text_lower": _article_text(article).lower(),
        "epoch": _epoch(article),
        "work_ids": _work_ids(article),
        "canonical_url": _canonical(article),
        "simhash": _simhash(summary),
        "title": title,
        "aliases": aliases,
        "self_masked_tokens": meaningful_tokens(masked_self),
    }


def _hard_veto_prepared(
    candidate: dict[str, Any],
    anchor: dict[str, Any],
    pc: dict[str, Any],
    pa: dict[str, Any],
) -> list[str]:
    c, a = pc["event"], pa["event"]
    reasons: list[str] = []
    for key in set(c["slots"]) & set(a["slots"]):
        if c["slots"][key] != a["slots"][key]:
            reasons.append("slot_conflict:" + key)
    c_ids, a_ids = pc["work_ids"], pa["work_ids"]
    same_work = bool(c_ids and a_ids and c_ids.intersection(a_ids))
    if c_ids and a_ids and not same_work:
        reasons.append("work_id_conflict")
    cm, am = set(c["subject_medium"]), set(a["subject_medium"])
    bridge = "adaptation" in (set(c["event_types"]) | set(a["event_types"])) and (len(cm) > 1 or len(am) > 1)
    if cm and am and not cm.intersection(am) and not bridge:
        reasons.append("medium_conflict")
    ce, ae = set(c["event_types"]), set(a["event_types"])
    c_ep, a_ep = pc["epoch"], pa["epoch"]
    if ce and ae and not ce.intersection(ae):
        within_24h = bool(c_ep and a_ep and abs(c_ep - a_ep) <= 24 * 3600)
        no_slot_conflict = not any(x.startswith("slot_conflict:") for x in reasons)
        launch_bundle = ce | ae
        if not (within_24h and same_work and no_slot_conflict and launch_bundle.issubset(_COMPATIBLE_BUNDLE)):
            reasons.append("event_type_conflict")
    c_pv, a_pv = c["slots"].get("pv_num"), a["slots"].get("pv_num")
    delta = c_ep - a_ep
    c_text, a_text = pc["text_lower"], pa["text_lower"]
    if (("teaser" in c["update_markers"] and "main trailer" in a_text) or
            ("teaser" in a["update_markers"] and "main trailer" in c_text)):
        reasons.append("trailer_stage_conflict")
    if delta > 12 * 3600 and (c["update_markers"] or (c_pv is not None and a_pv is not None and c_pv > a_pv)):
        reasons.append("follow_up_after_12h")
    return reasons


def hard_veto(candidate: dict[str, Any], anchor: dict[str, Any]) -> list[str]:
    return _hard_veto_prepared(candidate, anchor, _prepare_article(candidate), _prepare_article(anchor))


def classify_pair(
    candidate: dict[str, Any],
    anchor: dict[str, Any],
    *,
    prepared_candidate: dict[str, Any] | None = None,
    prepared_anchor: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify a candidate against one winning anchor only; never follows secondary links."""
    pc = prepared_candidate if prepared_candidate is not None else _prepare_article(candidate)
    pa = prepared_anchor if prepared_anchor is not None else _prepare_article(anchor)
    c, a = pc["event"], pa["event"]
    vetoes = _hard_veto_prepared(candidate, anchor, pc, pa)
    c_ep, a_ep = pc["epoch"], pa["epoch"]
    delta = abs(c_ep - a_ep) if c_ep and a_ep else 0
    c_ids, a_ids = pc["work_ids"], pa["work_ids"]
    same_work = bool(c_ids and a_ids and c_ids.intersection(a_ids))
    same_url = bool(pc["canonical_url"] and pc["canonical_url"] == pa["canonical_url"])
    if vetoes:
        return {"decision": "SEPARATE", "score": 0.0, "vetoes": vetoes, "masked_candidate": [], "masked_anchor": []}
    if same_url:
        return {"decision": "MERGE", "score": 1.0, "vetoes": [], "reason": "canonical_url", "masked_candidate": [], "masked_anchor": []}
    same_language = c["language"] == a["language"]
    if delta and delta > 72 * 3600:
        if same_work and delta <= 7 * 86400 and set(c["event_types"]) != set(a["event_types"]):
            return {"decision": "LINK_RELATED", "score": 0.0, "vetoes": [], "reason": "same_work_distinct_event", "masked_candidate": [], "masked_anchor": []}
        return {"decision": "SEPARATE", "score": 0.0, "vetoes": ["time_window"], "masked_candidate": [], "masked_anchor": []}
    if same_language and delta and delta > 48 * 3600:
        return {"decision": "SEPARATE", "score": 0.0, "vetoes": ["same_language_time_window"], "masked_candidate": [], "masked_anchor": []}
    if same_language:
        cs, ass = pc["simhash"], pa["simhash"]
        if cs is not None and ass is not None and _hamming(cs, ass) <= 3:
            return {"decision": "MERGE", "score": 1.0, "vetoes": [], "reason": "summary_simhash", "masked_candidate": [], "masked_anchor": []}
    if pc["aliases"] == pa["aliases"] or (not pa["aliases"] and not pc["aliases"]):
        ct, at = pc["self_masked_tokens"], pa["self_masked_tokens"]
    else:
        combined_aliases = list(dict.fromkeys(pc["aliases"] + pa["aliases"]))
        ct = meaningful_tokens(mask_work_title(pc["title"], combined_aliases))
        at = meaningful_tokens(mask_work_title(pa["title"], combined_aliases))
    score = _composite(ct, at)
    shared_events = set(c["event_types"]) & set(a["event_types"])
    shared_slots = {
        key for key in set(c["slots"]) & set(a["slots"])
        if c["slots"][key] == a["slots"][key]
    }
    cross_language_structured = (
        not same_language and same_work and bool(shared_events)
        and all(c["slots"].get(k) == a["slots"].get(k) for k in set(c["slots"]) & set(a["slots"]))
        and (bool(shared_slots) or set(c["event_types"]) == set(a["event_types"]))
    )
    if cross_language_structured and delta <= 72 * 3600:
        return {"decision": "MERGE", "score": max(score, 0.85), "vetoes": [], "reason": "cross_language_structured", "masked_candidate": ct, "masked_anchor": at}
    if same_work and delta <= 24 * 3600:
        union = set(c["event_types"]) | set(a["event_types"])
        if union and union.issubset(_COMPATIBLE_BUNDLE):
            return {"decision": "MERGE", "score": max(score, 0.85), "vetoes": [], "reason": "compatible_launch_bundle", "masked_candidate": ct, "masked_anchor": at}
    if len(ct) >= 2 and len(at) >= 2 and score >= 0.85:
        return {"decision": "MERGE", "score": score, "vetoes": [], "reason": "masked_title_similarity", "masked_candidate": ct, "masked_anchor": at}
    if (score >= 0.60) or (same_work and delta <= 7 * 86400 and set(c["event_types"]) != set(a["event_types"])):
        return {"decision": "LINK_RELATED", "score": score, "vetoes": [], "reason": "related_story", "masked_candidate": ct, "masked_anchor": at}
    return {"decision": "SEPARATE", "score": score, "vetoes": [], "reason": "below_similarity_threshold", "masked_candidate": ct, "masked_anchor": at}
