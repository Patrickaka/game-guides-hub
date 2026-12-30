#!/usr/bin/env python3
"""
PlayStation Store official language metadata fetcher & progressive cache service.
Zero external dependencies (Python 3.13 standard library + SQLite).

Supports:
- PS Plus Monthly Games & Membership Catalog (exact lookup via productId)
- Personal PS5/PS4 PSN Library (strict per-locale 4-tier lookup:
  local SQLite cache -> same-locale PS Plus catalog -> conceptId store page ->
  Chihiro PlayStation Store search + metGetProductById GraphQL)
- Automatic HTML fallback if Sony rotates the persisted GraphQL query hash or omits top-level arrays.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import html as html_lib
import json
import re
import threading
import urllib.parse
from typing import Any

try:
    from library_sync import (
        CJK_RE,
        HttpCallable,
        LibraryDB,
        default_http_request,
        normalize_title,
        now_ms,
    )
except ImportError:
    from server.library_sync import (
        CJK_RE,
        HttpCallable,
        LibraryDB,
        default_http_request,
        normalize_title,
        now_ms,
    )


PS_GQL_ENDPOINT = "https://web.np.playstation.com/api/graphql/v1/op"
PS_GQL_PRODUCT_OP = "metGetProductById"
PS_GQL_PRODUCT_HASH = "a128042177bd93dd831164103d53b73ef790d56f51dae647064cb8f9d9fc9d1a"
PS_CHIHIRO_SEARCH_BASE = "https://store.playstation.com/store/api/chihiro/00_09_000/tumbler"

PS_LANG_CACHE_TTL_MS = 30 * 24 * 3600 * 1000  # 30 days for valid language entries
PS_LANG_EMPTY_TTL_MS = 3 * 24 * 3600 * 1000  # 3 days negative cache when definitively unlisted
PS_LANG_SYNC_WORKERS = 6
PS_LANG_FLUSH_BATCH = 12

PS_LOCALE_TO_GQL: dict[str, str] = {
    "zh-hans-hk": "zh-Hans-HK",
    "zh-hant-tw": "zh-Hant-TW",
    "ja-jp": "ja-JP",
    "en-us": "en-US",
}

PS_LOCALE_TO_CHIHIRO: dict[str, tuple[tuple[str, str], ...]] = {
    "zh-hans-hk": (("HK", "zh"), ("HK", "en")),
    "zh-hant-tw": (("TW", "zh"), ("TW", "en")),
    "ja-jp": (("JP", "ja"), ("JP", "en")),
    "en-us": (("US", "en"),),
}

TITLE_ID_RE = re.compile(
    r"(?<![0-9A-Za-z])((?:PPSA|CUSA|NPUB|NPEB|NPJB|PCSE|PCSH|PCSD|PCSB|PCSA|PCSG)\d{5})(?![0-9A-Za-z])",
    re.IGNORECASE,
)
PRODUCT_ID_RE = re.compile(r"^[A-Z0-9]{6}-[A-Z0-9]{9}_\d{2}-[A-Z0-9_-]{1,32}$", re.IGNORECASE)
CONCEPT_ID_RE = re.compile(r"^[0-9]{1,20}$")
EDITION_NOISE_RE = re.compile(
    r"\b(?:ps5|ps4|playstation\s*5|playstation\s*4|standard|deluxe|ultimate|complete|"
    r"definitive|digital|edition|bundle|goty|game\s+of\s+the\s+year|remastered|remake|"
    r"director'?s\s+cut|enhanced|cross[- ]?gen)\b",
    re.IGNORECASE,
)
NON_GAME_CONTENT_RE = re.compile(
    r"(?:add[- ]?on|dlc|avatar|theme|soundtrack|music\s+track|virtual\s+currency|"
    r"season\s+pass|level|costume|weapon|item|cosmetic|expansion|pack\b|"
    r"追加|造型|主题|虚拟货币|原声|音乐|角色|道具|服装|季票|扩展|通行证|皮肤|特典)",
    re.IGNORECASE,
)

# Verified against live PlayStation Store HK/US product pages:
# - 'zh' renders as 简体中文 (Simplified Chinese)
# - 'ch' renders as 繁体中文 (Traditional Chinese)
# - 'in' is Sony's legacy code for Indonesian
# All canonicalized with lowercase + underscore to match _canonical_code()
ZH_HANS_CODES = frozenset({"zh", "zh_hans", "zh_cn", "cn_s", "zhs", "cmn_hans"})
ZH_HANT_CODES = frozenset({"ch", "zh_hant", "zh_tw", "zh_hk", "cn_t", "zht", "cmn_hant"})
ZH_VOICE_EXTRA_CODES = frozenset({"cmn", "yue", "zh_cmn", "zh_yue"})

LANG_LABEL_MAP: dict[str, str] = {
    "zh": "简体中文",
    "zh_hans": "简体中文",
    "zh_cn": "简体中文",
    "cn_s": "简体中文",
    "zhs": "简体中文",
    "cmn_hans": "简体中文",
    "ch": "繁体中文",
    "zh_hant": "繁体中文",
    "zh_tw": "繁体中文",
    "zh_hk": "繁体中文",
    "cn_t": "繁体中文",
    "zht": "繁体中文",
    "cmn_hant": "繁体中文",
    "cmn": "中文（普通话）",
    "zh_cmn": "中文（普通话）",
    "yue": "中文（粤语）",
    "zh_yue": "中文（粤语）",
    "ja": "日语",
    "en": "英语",
    "ko": "韩语",
    "fr": "法语",
    "de": "德语",
    "es": "西班牙语",
    "it": "意大利语",
    "pt": "葡萄牙语",
    "ru": "俄语",
    "pl": "波兰语",
    "nl": "荷兰语",
    "ar": "阿拉伯语",
    "tr": "土耳其语",
    "th": "泰语",
    "id": "印尼语",
    "in": "印尼语",
    "vi": "越南语",
    "cs": "捷克语",
    "da": "丹麦语",
    "el": "希腊语",
    "fi": "芬兰语",
    "hu": "匈牙利语",
    "no": "挪威语",
    "nb": "挪威语",
    "sv": "瑞典语",
    "uk": "乌克兰语",
    "ro": "罗马尼亚语",
    "hr": "克罗地亚语",
    "sk": "斯洛伐克语",
    "bg": "保加利亚语",
    "he": "希伯来语",
    "iw": "希伯来语",
    "ms": "马来语",
    "hi": "印地语",
    "ca": "加泰罗尼亚语",
    "eu": "巴斯克语",
    "gl": "加利西亚语",
}

TEXT_TO_CODE_HINTS: tuple[tuple[str, str], ...] = (
    ("简体中文", "zh"),
    ("簡體中文", "zh"),
    ("中文 (简体)", "zh"),
    ("中文（简体）", "zh"),
    ("中文 (簡體)", "zh"),
    ("中文（簡體）", "zh"),
    ("中国語 (簡体字)", "zh"),
    ("中国語（簡体字）", "zh"),
    ("chinese (simplified)", "zh"),
    ("繁体中文", "ch"),
    ("繁體中文", "ch"),
    ("中文 (繁体)", "ch"),
    ("中文（繁体）", "ch"),
    ("中文 (繁體)", "ch"),
    ("中文（繁體）", "ch"),
    ("中国語 (繁体字)", "ch"),
    ("中国語（繁体字）", "ch"),
    ("chinese (traditional)", "ch"),
    ("中文", "zh"),
    ("日语", "ja"),
    ("日語", "ja"),
    ("日本語", "ja"),
    ("japanese", "ja"),
    ("英语", "en"),
    ("英語", "en"),
    ("english", "en"),
    ("韩语", "ko"),
    ("韓語", "ko"),
    ("한국어", "ko"),
    ("韓国語", "ko"),
    ("korean", "ko"),
    ("法语", "fr"),
    ("法語", "fr"),
    ("フランス語", "fr"),
    ("french", "fr"),
    ("德语", "de"),
    ("德語", "de"),
    ("ドイツ語", "de"),
    ("german", "de"),
    ("西班牙语", "es"),
    ("西班牙語", "es"),
    ("スペイン語", "es"),
    ("spanish", "es"),
    ("意大利语", "it"),
    ("義大利語", "it"),
    ("イタリア語", "it"),
    ("italian", "it"),
    ("葡萄牙语", "pt"),
    ("葡萄牙語", "pt"),
    ("ポルトガル語", "pt"),
    ("portuguese", "pt"),
    ("俄语", "ru"),
    ("俄語", "ru"),
    ("ロシア語", "ru"),
    ("russian", "ru"),
    ("波兰语", "pl"),
    ("polish", "pl"),
    ("荷兰语", "nl"),
    ("dutch", "nl"),
    ("阿拉伯语", "ar"),
    ("arabic", "ar"),
    ("土耳其语", "tr"),
    ("turkish", "tr"),
    ("泰语", "th"),
    ("thai", "th"),
)

LABEL_SORT_PRIORITY: dict[str, int] = {
    "简体中文": 0,
    "繁体中文": 1,
    "中文（普通话）": 2,
    "中文（粤语）": 3,
    "日语": 4,
    "英语": 5,
    "韩语": 6,
}


def sanitize_store_locale(raw: str | None) -> str:
    code = (raw or "").strip().lower()
    return code if code in PS_LOCALE_TO_GQL else "zh-hans-hk"


def extract_ps_title_id(raw: str | None) -> str:
    if not isinstance(raw, str) or not raw.strip():
        return ""
    m = TITLE_ID_RE.search(raw.strip())
    return m.group(1).upper() if m else ""


def _canonical_code(raw_code: Any) -> str:
    s = str(raw_code or "").strip()
    if not s:
        return ""
    return s.replace("-", "_").lower()


def _code_to_label(raw_code: str) -> str:
    c = _canonical_code(raw_code)
    if not c:
        return ""
    if c in LANG_LABEL_MAP:
        return LANG_LABEL_MAP[c]
    base = c.split("_", 1)[0]
    if base in LANG_LABEL_MAP:
        return LANG_LABEL_MAP[base]
    return raw_code.strip()


def _dedupe_codes(codes: Any) -> list[str]:
    if not isinstance(codes, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in codes:
        s = str(raw or "").strip()
        if not s:
            continue
        key = s.lower()
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def _codes_to_labels(codes: list[str]) -> list[str]:
    labels: list[str] = []
    seen: set[str] = set()
    for code in codes:
        lbl = _code_to_label(code)
        if lbl and lbl not in seen:
            seen.add(lbl)
            labels.append(lbl)
    labels.sort(key=lambda x: (LABEL_SORT_PRIORITY.get(x, 99), x))
    return labels


def normalize_ps_languages(
    screen_codes: list[str] | None,
    spoken_codes: list[str] | None,
    *,
    locale: str = "",
    product_id: str = "",
    concept_id: str = "",
    source: str = "",
) -> dict[str, Any]:
    """Builds the unified frontend/backend language summary payload."""
    screen = _dedupe_codes(screen_codes or [])
    spoken = _dedupe_codes(spoken_codes or [])
    screen_norm = {_canonical_code(c) for c in screen}
    spoken_norm = {_canonical_code(c) for c in spoken}

    has_zh_hans = bool(screen_norm & ZH_HANS_CODES)
    has_zh_hant = bool(screen_norm & ZH_HANT_CODES)
    has_chinese = has_zh_hans or has_zh_hant
    has_chinese_voice = bool(
        spoken_norm & (ZH_HANS_CODES | ZH_HANT_CODES | ZH_VOICE_EXTRA_CODES)
    )

    if has_zh_hans and has_zh_hant:
        badge = "简/繁中"
    elif has_zh_hans:
        badge = "简体中文"
    elif has_zh_hant:
        badge = "繁体中文"
    elif screen:
        badge = "无中文"
    else:
        badge = ""

    voice_badge = "中配" if has_chinese_voice else ""
    screen_labels = _codes_to_labels(screen)
    spoken_labels = _codes_to_labels(spoken)

    return {
        "screen": screen,
        "spoken": spoken,
        "screenLabels": screen_labels,
        "spokenLabels": spoken_labels,
        "hasZhHans": has_zh_hans,
        "hasZhHant": has_zh_hant,
        "hasChinese": has_chinese,
        "hasChineseVoice": has_chinese_voice,
        "known": bool(screen or spoken),
        "badge": badge,
        "voiceBadge": voice_badge,
        "locale": locale,
        "productId": product_id,
        "conceptId": concept_id,
        "source": source,
    }


def _parse_rendered_language_text(text: str) -> list[str]:
    clean = html_lib.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()
    if not clean:
        return []
    parts = re.split(r"[,，、/;|]+", clean)
    codes: list[str] = []
    seen: set[str] = set()
    for part in parts:
        p = part.strip().lower()
        if not p:
            continue
        matched = ""
        for hint, code in TEXT_TO_CODE_HINTS:
            if hint in p:
                matched = code
                break
        if matched and matched not in seen:
            seen.add(matched)
            codes.append(matched)
    return codes


def _extract_languages_from_store_html(
    html: str,
    preferred_product_id: str = "",
    preferred_title_id: str = "",
) -> dict[str, Any] | None:
    """Extracts productId, screenLanguages & spokenLanguages from PS Store product/concept HTML."""
    if not html:
        return None
    pref_pid = (preferred_product_id or "").strip().upper()
    pref_tid = (preferred_title_id or "").strip().upper()

    candidates: list[dict[str, Any]] = []
    for m in re.finditer(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', html, re.S):
        txt = m.group(1)
        if "screenLanguages" not in txt and "spokenLanguages" not in txt:
            continue
        try:
            obj = json.loads(txt)
        except Exception:
            continue
        cache = obj.get("cache") if isinstance(obj, dict) else None
        if not isinstance(cache, dict):
            continue
        for key, val in cache.items():
            if not isinstance(val, dict):
                continue
            if "screenLanguages" not in val and "spokenLanguages" not in val:
                continue
            pid = str(val.get("id") or "").strip()
            if not pid and isinstance(key, str) and key.startswith("Product:"):
                pid = key.split(":", 1)[1].strip()
            scr = _dedupe_codes(val.get("screenLanguages") or [])
            spk = _dedupe_codes(val.get("spokenLanguages") or [])
            if not scr and isinstance(val.get("screenLanguagesByPlatform"), list):
                merged_scr: list[str] = []
                for elem in val["screenLanguagesByPlatform"]:
                    if isinstance(elem, dict) and isinstance(elem.get("screenLanguages"), list):
                        merged_scr.extend(elem["screenLanguages"])
                scr = _dedupe_codes(merged_scr)
            if not spk and isinstance(val.get("spokenLanguagesByPlatform"), list):
                merged_spk: list[str] = []
                for elem in val["spokenLanguagesByPlatform"]:
                    if isinstance(elem, dict) and isinstance(elem.get("spokenLanguages"), list):
                        merged_spk.extend(elem["spokenLanguages"])
                spk = _dedupe_codes(merged_spk)

            raw_plats = val.get("platforms")
            plats = [str(p).upper() for p in raw_plats if p] if isinstance(raw_plats, list) else []
            score = 0
            if pref_pid and pid.upper() == pref_pid:
                score += 100
            if pref_tid and pref_tid in pid.upper():
                score += 80
            if scr:
                score += 10
            if spk:
                score += 2
            if "PS5" in plats:
                score += 3
            candidates.append(
                {
                    "score": score,
                    "productId": pid,
                    "titleId": extract_ps_title_id(pid),
                    "screen": scr,
                    "spoken": spk,
                }
            )

    if candidates:
        candidates.sort(key=lambda c: c["score"], reverse=True)
        best = candidates[0]
        return {
            "found": True,
            "transient": False,
            "productId": best["productId"],
            "titleId": best["titleId"],
            "screen": best["screen"],
            "spoken": best["spoken"],
            "source": "store_html",
        }

    # Final regex fallback against rendered <dd> text
    m_sub = re.search(
        r'data-qa="gameInfo#releaseInformation#subtitles-value"[^>]*>(.*?)</dd>',
        html,
        re.S,
    )
    m_voice = re.search(
        r'data-qa="gameInfo#releaseInformation#voice-value"[^>]*>(.*?)</dd>',
        html,
        re.S,
    )
    if m_sub or m_voice:
        scr = _parse_rendered_language_text(m_sub.group(1) if m_sub else "")
        spk = _parse_rendered_language_text(m_voice.group(1) if m_voice else "")
        return {
            "found": True,
            "transient": False,
            "productId": preferred_product_id,
            "titleId": extract_ps_title_id(preferred_product_id),
            "screen": scr,
            "spoken": spk,
            "source": "store_dom",
        }
    return None


def _clean_search_title(title: str) -> str:
    s = html_lib.unescape(str(title or ""))
    s = re.sub(r"[™®©]", "", s)
    s = re.sub(r"\([^)]*(?:ps4|ps5|中文|日语|韩语|英语|体验版|demo)[^)]*\)", " ", s, flags=re.IGNORECASE)
    s = EDITION_NOISE_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip(" -–—:：")
    return s


def _latin_tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) >= 2 or w.isdigit()}


def _title_match_score(candidate_name: str, target_titles: list[str]) -> float:
    cand_norm = normalize_title(candidate_name)
    cand_clean = normalize_title(_clean_search_title(candidate_name))
    if not cand_norm:
        return 0.0
    best = 0.0
    for target in target_titles:
        t_norm = normalize_title(target)
        t_clean = normalize_title(_clean_search_title(target))
        if not t_norm:
            continue
        if cand_norm == t_norm or (cand_clean and t_clean and cand_clean == t_clean):
            return 1.0
        for a, b in ((cand_norm, t_norm), (cand_clean, t_clean)):
            if not a or not b:
                continue
            shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
            min_len = 2 if CJK_RE.search(shorter) else 5
            if len(shorter) >= min_len and shorter in longer:
                ratio = len(shorter) / max(len(longer), 1)
                best = max(best, 0.65 + 0.30 * ratio)
        # Word-level Jaccard for Latin titles (preserving single-digit sequel numbers)
        ta = _latin_tokens(candidate_name)
        tb = _latin_tokens(target)
        if ta and tb:
            inter = len(ta & tb)
            union = len(ta | tb)
            if inter >= 2 or (inter == 1 and len(tb) == 1):
                best = max(best, 0.85 * (inter / union))
    return best


class PSStoreLanguageClient:
    """Fetches official screen/spoken languages from PlayStation Store GraphQL / HTML / Chihiro."""

    def __init__(self, http_req: HttpCallable = default_http_request) -> None:
        self.http_req = http_req

    def fetch_by_product_id(
        self,
        locale: str,
        product_id: str,
        *,
        allow_html_fallback: bool = True,
    ) -> dict[str, Any]:
        loc = sanitize_store_locale(locale)
        pid = (product_id or "").strip()
        if not pid:
            return {
                "found": False,
                "transient": False,
                "productId": "",
                "conceptId": "",
                "titleId": "",
                "screen": [],
                "spoken": [],
                "source": "miss",
            }

        gql_loc = PS_LOCALE_TO_GQL[loc]
        qs = urllib.parse.urlencode(
            {
                "operationName": PS_GQL_PRODUCT_OP,
                "variables": json.dumps({"productId": pid}, separators=(",", ":")),
                "extensions": json.dumps(
                    {"persistedQuery": {"version": 1, "sha256Hash": PS_GQL_PRODUCT_HASH}},
                    separators=(",", ":"),
                ),
            }
        )
        url = f"{PS_GQL_ENDPOINT}?{qs}"
        headers = {
            "x-psn-store-locale-override": gql_loc,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        gql_empty_hit: dict[str, Any] | None = None
        saw_transient = False

        try:
            st, _, raw = self.http_req("GET", url, headers, None, 14.0, True)
            if st == 429 or st >= 500:
                saw_transient = True
            elif st == 200 and raw:
                data = json.loads(raw.decode("utf-8"))
                pr = ((data.get("data") or {}).get("productRetrieve")) if isinstance(data, dict) else None
                if isinstance(pr, dict) and (pr.get("id") or "screenLanguages" in pr or "spokenLanguages" in pr):
                    scr = _dedupe_codes(pr.get("screenLanguages") or [])
                    spk = _dedupe_codes(pr.get("spokenLanguages") or [])
                    concept_obj = pr.get("concept") if isinstance(pr.get("concept"), dict) else {}
                    cid = str(concept_obj.get("id") or "").strip()
                    actual_pid = str(pr.get("id") or pid).strip()
                    np_tid = extract_ps_title_id(str(pr.get("npTitleId") or "")) or extract_ps_title_id(actual_pid)
                    result = {
                        "found": True,
                        "transient": False,
                        "productId": actual_pid,
                        "conceptId": cid if CONCEPT_ID_RE.match(cid) else "",
                        "titleId": np_tid,
                        "screen": scr,
                        "spoken": spk,
                        "source": "graphql",
                    }
                    if scr or spk:
                        return result
                    gql_empty_hit = result
        except Exception:
            saw_transient = True

        if allow_html_fallback:
            html_res, html_transient = self._fetch_store_page_languages(
                f"https://store.playstation.com/{loc}/product/{urllib.parse.quote(pid, safe='')}",
                loc,
                preferred_product_id=pid,
            )
            if html_res and ((html_res.get("screen") or html_res.get("spoken")) or gql_empty_hit is None):
                if gql_empty_hit and not html_res.get("conceptId"):
                    html_res["conceptId"] = gql_empty_hit.get("conceptId") or ""
                return html_res
            if html_transient:
                saw_transient = True

        if gql_empty_hit is not None:
            return gql_empty_hit

        return {
            "found": False,
            "transient": saw_transient,
            "productId": pid,
            "conceptId": "",
            "titleId": extract_ps_title_id(pid),
            "screen": [],
            "spoken": [],
            "source": "error" if saw_transient else "miss",
        }

    def fetch_by_concept_id(
        self,
        locale: str,
        concept_id: str,
        *,
        preferred_title_id: str = "",
    ) -> dict[str, Any]:
        loc = sanitize_store_locale(locale)
        cid = str(concept_id or "").strip()
        if not cid or not CONCEPT_ID_RE.match(cid):
            return {
                "found": False,
                "transient": False,
                "productId": "",
                "conceptId": "",
                "titleId": "",
                "screen": [],
                "spoken": [],
                "source": "miss",
            }
        url = f"https://store.playstation.com/{loc}/concept/{cid}"
        res, transient = self._fetch_store_page_languages(url, loc, preferred_title_id=preferred_title_id)
        if res:
            res["conceptId"] = cid
            return res
        return {
            "found": False,
            "transient": transient,
            "productId": "",
            "conceptId": cid,
            "titleId": extract_ps_title_id(preferred_title_id),
            "screen": [],
            "spoken": [],
            "source": "error" if transient else "miss",
        }

    def _fetch_store_page_languages(
        self,
        url: str,
        locale: str,
        *,
        preferred_product_id: str = "",
        preferred_title_id: str = "",
    ) -> tuple[dict[str, Any] | None, bool]:
        gql_loc = PS_LOCALE_TO_GQL.get(locale, "zh-Hans-HK")
        headers = {
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": f"{gql_loc},{locale};q=0.9,en;q=0.7",
        }
        try:
            st, _, raw = self.http_req("GET", url, headers, None, 16.0, True)
            if st == 429 or st >= 500:
                return None, True
            if st != 200 or not raw:
                return None, False
            html = raw.decode("utf-8", "ignore")
        except Exception:
            return None, True
        parsed = _extract_languages_from_store_html(
            html,
            preferred_product_id=preferred_product_id,
            preferred_title_id=preferred_title_id,
        )
        if not parsed:
            return None, False
        parsed.setdefault("conceptId", "")
        return parsed, False

    def search_product_id(
        self,
        locale: str,
        titles: list[str],
        *,
        title_id: str = "",
        sub_platform: str = "",
    ) -> tuple[str, bool]:
        """Resolves a PS Store productId for a personal library game via Sony Chihiro search.

        Returns (product_id, had_transient_error).
        """
        loc = sanitize_store_locale(locale)
        tid = extract_ps_title_id(title_id)
        sub_up = (sub_platform or "").strip().upper()
        clean_titles: list[str] = []
        seen_q: set[str] = set()
        for raw_t in titles:
            for cand in (str(raw_t or "").strip(), _clean_search_title(str(raw_t or ""))):
                if cand and len(cand) >= 2 and cand.lower() not in seen_q:
                    seen_q.add(cand.lower())
                    clean_titles.append(cand)
        if not clean_titles:
            return "", False

        region_pairs = PS_LOCALE_TO_CHIHIRO.get(loc, (("HK", "zh"), ("HK", "en")))
        best_pid = ""
        best_score = 0.0
        saw_transient = False

        queries: list[tuple[str, str, str]] = []
        for region, lang in region_pairs:
            for q in clean_titles:
                is_cjk = bool(CJK_RE.search(q))
                if lang == "en" and is_cjk:
                    continue
                if lang == "zh" and not is_cjk and len(queries) >= 2:
                    continue
                queries.append((region, lang, q))
                if len(queries) >= 3:
                    break
            if len(queries) >= 3:
                break
        if not queries:
            r0, l0 = region_pairs[0]
            queries.append((r0, l0, clean_titles[0]))

        for region, lang, q in queries:
            url = (
                f"{PS_CHIHIRO_SEARCH_BASE}/{region}/{lang}/999/"
                f"{urllib.parse.quote(q, safe='')}?suggested_size=8&mode=game"
            )
            try:
                st, _, raw = self.http_req("GET", url, {"Accept": "application/json"}, None, 12.0, True)
                if st == 429 or st >= 500:
                    saw_transient = True
                    continue
                if st != 200 or not raw:
                    continue
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                saw_transient = True
                continue
            links = data.get("links") if isinstance(data, dict) else None
            if not isinstance(links, list):
                continue

            for item in links:
                if not isinstance(item, dict):
                    continue
                pid = str(item.get("id") or "").strip()
                if not pid or not PRODUCT_ID_RE.match(pid):
                    continue
                cname = str(item.get("name") or "").strip()
                ctype = str(item.get("game_contentType") or item.get("content_type") or "").strip()
                top_cat = str(item.get("top_category") or "").strip().lower()
                raw_plats = item.get("playable_platform")
                plats = [str(p).upper() for p in raw_plats if p] if isinstance(raw_plats, list) else []

                # Filter out add-ons / DLC / avatars / virtual currency BEFORE titleId matching
                if top_cat and top_cat not in ("downloadable_game", "game", "bundle"):
                    continue
                if ctype and NON_GAME_CONTENT_RE.search(ctype):
                    continue

                # Exact titleId embedded in PlayStation full-game productId is a definitive match
                if tid and extract_ps_title_id(pid) == tid:
                    return pid, False

                sim = _title_match_score(cname, clean_titles)
                if sim < 0.72:
                    continue
                score = sim
                if any(k in ctype.lower() for k in ("full game", "制品版", "完整版", "遊戲本體", "ゲーム本編")):
                    score += 0.12
                if sub_up and sub_up in plats:
                    score += 0.05
                if score > best_score:
                    best_score = score
                    best_pid = pid
            if best_score >= 0.95:
                break

        if best_score >= 0.72:
            return best_pid, False
        return "", saw_transient


class PSStoreLanguageService:
    """Manages SQLite caching & non-blocking background enrichment for PS Plus & Personal PS5 libraries."""

    def __init__(
        self,
        db: LibraryDB,
        http_req: HttpCallable = default_http_request,
        stop_event: threading.Event | None = None,
    ) -> None:
        self.db = db
        self.client = PSStoreLanguageClient(http_req=http_req)
        self._stop_event = stop_event or threading.Event()
        self._guard = threading.Lock()
        self._ps_plus_running: set[str] = set()
        self._lib_running: set[str] = set()

    @staticmethod
    def _is_fresh(row: dict[str, Any], now: int) -> bool:
        fetched = int(row.get("fetchedAt") or 0)
        if fetched <= 0:
            return False
        has_any = bool((row.get("screen") or []) or (row.get("spoken") or []))
        ttl = PS_LANG_CACHE_TTL_MS if has_any else PS_LANG_EMPTY_TTL_MS
        return (now - fetched) < ttl

    def _row_to_lang_obj(self, row: dict[str, Any], locale: str) -> dict[str, Any]:
        return normalize_ps_languages(
            row.get("screen") or [],
            row.get("spoken") or [],
            locale=row.get("locale") or locale,
            product_id=row.get("productId") or "",
            concept_id=row.get("conceptId") or "",
            source=row.get("source") or "",
        )

    def _collect_ps_plus_items(
        self, monthly: list[dict[str, Any]], catalog: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        seen: set[str] = set()
        out: list[dict[str, Any]] = []
        for item in list(monthly or []) + list(catalog or []):
            cid = str(item.get("conceptId") or "").strip()
            if not cid or cid in seen:
                continue
            seen.add(cid)
            out.append(item)
        return out

    def attach_ps_plus_languages(
        self,
        locale: str,
        monthly: list[dict[str, Any]],
        catalog: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Pure SQLite read: attaches cached `languages` to monthly & catalog items without network I/O."""
        loc = sanitize_store_locale(locale)
        cached_by_pid, cached_by_cid = self.db.get_ps_store_languages_by_locale(loc)
        now = now_ms()
        unique_items = self._collect_ps_plus_items(monthly, catalog)

        lang_by_cid: dict[str, dict[str, Any]] = {}
        cached_count = 0
        matched_count = 0
        for item in unique_items:
            cid = str(item.get("conceptId") or "").strip()
            pid = str(item.get("productId") or "").strip()
            row = (cached_by_pid.get(pid) if pid else None) or (cached_by_cid.get(cid) if cid else None)
            if row and self._is_fresh(row, now):
                cached_count += 1
                lang_obj = self._row_to_lang_obj(row, loc)
                lang_by_cid[cid] = lang_obj
                if lang_obj["known"]:
                    matched_count += 1

        for section in (monthly, catalog):
            for item in section:
                cid = str(item.get("conceptId") or "").strip()
                item["languages"] = lang_by_cid.get(cid)

        with self._guard:
            running = loc in self._ps_plus_running
        return {
            "locale": loc,
            "cached": cached_count,
            "matched": matched_count,
            "total": len(unique_items),
            "running": running,
        }

    def get_ps_plus_languages_snapshot(
        self,
        locale: str,
        monthly: list[dict[str, Any]],
        catalog: list[dict[str, Any]],
    ) -> dict[str, Any]:
        loc = sanitize_store_locale(locale)
        cached_by_pid, cached_by_cid = self.db.get_ps_store_languages_by_locale(loc)
        now = now_ms()
        unique_items = self._collect_ps_plus_items(monthly, catalog)
        languages_map: dict[str, dict[str, Any]] = {}
        matched_count = 0
        for item in unique_items:
            cid = str(item.get("conceptId") or "").strip()
            pid = str(item.get("productId") or "").strip()
            row = (cached_by_pid.get(pid) if pid else None) or (cached_by_cid.get(cid) if cid else None)
            if row and self._is_fresh(row, now):
                lang_obj = self._row_to_lang_obj(row, loc)
                languages_map[cid] = lang_obj
                if lang_obj["known"]:
                    matched_count += 1
        with self._guard:
            running = loc in self._ps_plus_running
        return {
            "locale": loc,
            "cached": len(languages_map),
            "matched": matched_count,
            "total": len(unique_items),
            "running": running,
            "languages": languages_map,
        }

    def sync_ps_plus_languages(
        self,
        locale: str,
        monthly: list[dict[str, Any]],
        catalog: list[dict[str, Any]],
        *,
        force: bool = False,
        blocking: bool = False,
    ) -> dict[str, Any]:
        """Enriches missing/expired PS Plus items in background (or synchronously when blocking=True)."""
        loc = sanitize_store_locale(locale)
        unique_items = self._collect_ps_plus_items(monthly, catalog)
        if not unique_items:
            return {"locale": loc, "cached": 0, "matched": 0, "total": 0, "running": False, "started": False}

        cached_by_pid, cached_by_cid = self.db.get_ps_store_languages_by_locale(loc)
        now = now_ms()
        pending: list[dict[str, Any]] = []
        cached_count = 0
        matched_count = 0
        for item in unique_items:
            cid = str(item.get("conceptId") or "").strip()
            pid = str(item.get("productId") or "").strip()
            row = (cached_by_pid.get(pid) if pid else None) or (cached_by_cid.get(cid) if cid else None)
            if not force and row and self._is_fresh(row, now):
                cached_count += 1
                if (row.get("screen") or []) or (row.get("spoken") or []):
                    matched_count += 1
            else:
                pending.append(item)

        if not pending:
            with self._guard:
                running = loc in self._ps_plus_running
            return {
                "locale": loc,
                "cached": cached_count,
                "matched": matched_count,
                "total": len(unique_items),
                "running": running,
                "started": False,
            }

        already_running = False
        with self._guard:
            if loc in self._ps_plus_running:
                already_running = True
            else:
                self._ps_plus_running.add(loc)

        if already_running:
            return {
                "locale": loc,
                "cached": cached_count,
                "matched": matched_count,
                "total": len(unique_items),
                "running": True,
                "started": False,
            }

        def _worker() -> None:
            try:
                self._run_ps_plus_worker(loc, pending)
            finally:
                with self._guard:
                    self._ps_plus_running.discard(loc)

        if blocking:
            _worker()
            snap = self.get_ps_plus_languages_snapshot(loc, monthly, catalog)
            snap["started"] = True
            return snap

        t = threading.Thread(target=_worker, name=f"ps-plus-lang-{loc}", daemon=True)
        t.start()
        return {
            "locale": loc,
            "cached": cached_count,
            "matched": matched_count,
            "total": len(unique_items),
            "running": True,
            "started": True,
        }

    def _run_ps_plus_worker(self, locale: str, items: list[dict[str, Any]]) -> None:
        def _fetch_one(item: dict[str, Any]) -> dict[str, Any] | None:
            if self._stop_event.is_set():
                return None
            cid = str(item.get("conceptId") or "").strip()
            pid = str(item.get("productId") or "").strip()
            tid = str(item.get("titleId") or "").strip() or extract_ps_title_id(pid)
            res: dict[str, Any]
            if pid:
                res = self.client.fetch_by_product_id(locale, pid)
                if (not res.get("found") or (not res.get("screen") and not res.get("spoken"))) and cid and not res.get("transient"):
                    c_res = self.client.fetch_by_concept_id(locale, cid, preferred_title_id=tid)
                    if c_res.get("found") and (c_res.get("screen") or c_res.get("spoken") or not res.get("found")):
                        res = c_res
            elif cid:
                res = self.client.fetch_by_concept_id(locale, cid, preferred_title_id=tid)
            else:
                return None
            # Do NOT persist transient network/429/5xx failures into cache
            if res.get("transient"):
                return None
            final_pid = str(res.get("productId") or pid or f"concept:{cid}").strip()
            return {
                "locale": locale,
                "productId": final_pid,
                "conceptId": str(res.get("conceptId") or cid).strip(),
                "titleId": str(res.get("titleId") or tid).strip(),
                "screen": res.get("screen") or [],
                "spoken": res.get("spoken") or [],
                "source": str(res.get("source") or "graphql"),
            }

        batch_rows: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=PS_LANG_SYNC_WORKERS) as pool:
            futs = [pool.submit(_fetch_one, item) for item in items]
            for fut in as_completed(futs):
                try:
                    row = fut.result()
                except Exception:
                    row = None
                if row is not None:
                    batch_rows.append(row)
                if len(batch_rows) >= PS_LANG_FLUSH_BATCH:
                    self.db.upsert_ps_store_languages(batch_rows)
                    batch_rows.clear()
                if self._stop_event.is_set():
                    break
        if batch_rows:
            self.db.upsert_ps_store_languages(batch_rows)

    # ------------------------------------------------------------------
    # Personal PS5/PS4 Library Languages (strict per-locale isolation)
    # ------------------------------------------------------------------

    def _find_cached_store_lang_for_game(
        self,
        game: dict[str, Any],
        store_by_pid: dict[str, dict[str, Any]],
        store_by_cid: dict[str, dict[str, Any]],
        store_by_tid_local: dict[str, dict[str, Any]],
        now: int,
    ) -> dict[str, Any] | None:
        """Strictly matches cached store languages within the requested locale only."""
        pid = str(game.get("psnProductId") or "").strip()
        if pid and pid in store_by_pid and self._is_fresh(store_by_pid[pid], now):
            return store_by_pid[pid]
        tid = extract_ps_title_id(game.get("externalId"))
        if tid and tid in store_by_tid_local and self._is_fresh(store_by_tid_local[tid], now):
            return store_by_tid_local[tid]
        cid = str(game.get("psnConceptId") or "").strip()
        if cid and cid in store_by_cid and self._is_fresh(store_by_cid[cid], now):
            return store_by_cid[cid]
        return None

    def attach_library_languages(
        self,
        games: list[dict[str, Any]],
        locale: str | None = None,
    ) -> dict[str, Any]:
        """Pure SQLite read: attaches cached `languages` to personal PS5/PS4 games for `locale`."""
        loc = sanitize_store_locale(locale)
        ps_games = [g for g in games if g.get("platform") == "ps5" and not g.get("hidden")]
        all_ps = [g for g in games if g.get("platform") == "ps5"]
        if not all_ps:
            with self._guard:
                running = loc in self._lib_running
            return {"locale": loc, "cached": 0, "matched": 0, "total": 0, "running": running}

        lib_map = self.db.get_library_game_languages(loc)
        store_by_pid, store_by_cid = self.db.get_ps_store_languages_by_locale(loc)
        tids = [extract_ps_title_id(g.get("externalId")) for g in all_ps]
        tids = [t for t in tids if t]
        store_by_tid_local, _ = self.db.get_ps_store_languages_by_title_ids(tids, loc)
        now = now_ms()

        cached_visible = 0
        matched_visible = 0
        for g in all_ps:
            gid = g["id"]
            row = lib_map.get(gid)
            if not (row and self._is_fresh(row, now)):
                row = self._find_cached_store_lang_for_game(
                    g, store_by_pid, store_by_cid, store_by_tid_local, now
                )
            if row and self._is_fresh(row, now):
                lang_obj = self._row_to_lang_obj(row, loc)
                g["languages"] = lang_obj
                if not g.get("hidden"):
                    cached_visible += 1
                    if lang_obj["known"]:
                        matched_visible += 1
            else:
                g["languages"] = None

        with self._guard:
            running = loc in self._lib_running
        return {
            "locale": loc,
            "cached": cached_visible,
            "matched": matched_visible,
            "total": len(ps_games),
            "running": running,
        }

    def get_library_languages_snapshot(
        self,
        games: list[dict[str, Any]],
        locale: str | None = None,
    ) -> dict[str, Any]:
        loc = sanitize_store_locale(locale)
        cloned = [dict(g) for g in games if g.get("platform") == "ps5"]
        summary = self.attach_library_languages(cloned, loc)
        languages_map = {
            g["id"]: g["languages"]
            for g in cloned
            if g.get("languages") is not None
        }
        summary["languages"] = languages_map
        return summary

    def _build_ps_plus_lookup_index(
        self, locale: str
    ) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]], dict[str, dict[str, str]], dict[str, str]]:
        """Indexes same-locale PS Plus entries plus cross-locale conceptId hints (never cross-locale productIds)."""
        by_tid: dict[str, dict[str, str]] = {}
        by_cid: dict[str, dict[str, str]] = {}
        by_norm: dict[str, dict[str, str]] = {}
        concept_hint_by_tid: dict[str, str] = {}

        caches = self.db.list_all_ps_plus_caches()
        caches.sort(key=lambda r: 0 if r.get("locale") == locale else 1)
        for row in caches:
            rloc = str(row.get("locale") or "")
            if rloc == "__added_dates__" or rloc not in PS_LOCALE_TO_GQL:
                continue
            payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
            for section in ("monthly", "catalog"):
                for item in payload.get(section) or []:
                    if not isinstance(item, dict):
                        continue
                    pid = str(item.get("productId") or "").strip()
                    cid = str(item.get("conceptId") or "").strip()
                    tid = str(item.get("titleId") or "").strip() or extract_ps_title_id(pid)
                    if rloc == locale:
                        if not pid and not cid:
                            continue
                        entry = {"productId": pid, "conceptId": cid, "titleId": tid}
                        if tid and tid not in by_tid:
                            by_tid[tid] = entry
                        if cid and cid not in by_cid:
                            by_cid[cid] = entry
                        for raw_t in (item.get("name"), item.get("nameEn")):
                            nt = normalize_title(raw_t or "")
                            if nt and nt not in by_norm:
                                by_norm[nt] = entry
                    else:
                        if tid and cid and tid not in concept_hint_by_tid:
                            concept_hint_by_tid[tid] = cid
        return by_tid, by_cid, by_norm, concept_hint_by_tid

    def _resolve_single_library_game(
        self,
        game: dict[str, Any],
        locale: str,
        ps_plus_idx: tuple[
            dict[str, dict[str, str]],
            dict[str, dict[str, str]],
            dict[str, dict[str, str]],
            dict[str, str],
        ],
        store_by_pid: dict[str, dict[str, Any]],
        store_by_cid: dict[str, dict[str, Any]],
        store_by_tid_local: dict[str, dict[str, Any]],
        *,
        force: bool = False,
    ) -> dict[str, Any] | None:
        now = now_ms()
        gid = game["id"]
        tid = extract_ps_title_id(game.get("externalId"))
        cid = str(game.get("psnConceptId") or "").strip()
        pid = str(game.get("psnProductId") or "").strip()

        # Tier 1: Zero-network reuse of same-locale store language cache
        if not force:
            hit = self._find_cached_store_lang_for_game(
                game, store_by_pid, store_by_cid, store_by_tid_local, now
            )
            if hit and self._is_fresh(hit, now):
                return {
                    "gameId": gid,
                    "locale": locale,
                    "productId": hit.get("productId") or pid,
                    "conceptId": hit.get("conceptId") or cid,
                    "titleId": hit.get("titleId") or tid,
                    "screen": hit.get("screen") or [],
                    "spoken": hit.get("spoken") or [],
                    "source": hit.get("source") or "cache",
                }

        # Tier 2: Check same-locale PS Plus index for productId / conceptId
        plus_by_tid, plus_by_cid, plus_by_norm, concept_hint_by_tid = ps_plus_idx
        matched_plus = None
        if tid and tid in plus_by_tid:
            matched_plus = plus_by_tid[tid]
        elif cid and cid in plus_by_cid:
            matched_plus = plus_by_cid[cid]
        else:
            for cand_t in (game.get("title"), game.get("altTitle")):
                nt = normalize_title(cand_t or "")
                if nt and nt in plus_by_norm:
                    matched_plus = plus_by_norm[nt]
                    break

        # Only reuse game's psnProductId if it belongs to same locale or matched same-locale PS Plus
        # (region prefix check avoids querying HK HPxxxx productId when user explicitly switched to US/JP)
        region_prefixes = {
            "zh-hans-hk": ("HP", "EP", "UP", "JP", "KP", "CP"),
            "zh-hant-tw": ("HP", "EP", "UP", "JP", "KP", "CP"),
            "ja-jp": ("JP", "EP", "UP", "HP"),
            "en-us": ("UP", "EP"),
        }
        pid_ok_for_locale = bool(pid) and (
            (locale == "zh-hans-hk" and pid.upper().startswith(("HP", "EP", "UP")))
            or (locale == "zh-hant-tw" and pid.upper().startswith(("HP", "EP", "UP")))
            or (locale == "ja-jp" and pid.upper().startswith("JP"))
            or (locale == "en-us" and pid.upper().startswith(("UP", "EP")))
        )
        _ = region_prefixes  # keep intent documented
        target_pid = (matched_plus.get("productId") if matched_plus else "") or (pid if pid_ok_for_locale else "")
        target_cid = (
            cid
            or (matched_plus.get("conceptId") if matched_plus else "")
            or (concept_hint_by_tid.get(tid, "") if tid else "")
        )

        saw_transient = False
        res: dict[str, Any] | None = None
        if target_pid:
            res = self.client.fetch_by_product_id(locale, target_pid)
            if res.get("transient"):
                saw_transient = True
        if (not res or not res.get("found") or (not res.get("screen") and not res.get("spoken"))) and target_cid:
            c_res = self.client.fetch_by_concept_id(locale, target_cid, preferred_title_id=tid)
            if c_res.get("transient"):
                saw_transient = True
            if c_res.get("found") and (c_res.get("screen") or c_res.get("spoken") or not res or not res.get("found")):
                res = c_res

        # Tier 4: Chihiro PlayStation Store search -> metGetProductById (strictly in target locale)
        if not res or not res.get("found"):
            search_titles = [
                t for t in (game.get("title"), game.get("altTitle"))
                if isinstance(t, str) and t.strip()
            ]
            found_pid, search_transient = self.client.search_product_id(
                locale,
                search_titles,
                title_id=tid,
                sub_platform=str(game.get("subPlatform") or ""),
            )
            if search_transient:
                saw_transient = True
            if found_pid:
                p_res = self.client.fetch_by_product_id(locale, found_pid)
                if p_res.get("transient"):
                    saw_transient = True
                if p_res.get("found"):
                    res = p_res

        if res and res.get("found"):
            final_pid = str(res.get("productId") or target_pid).strip()
            final_cid = str(res.get("conceptId") or target_cid).strip()
            final_tid = str(res.get("titleId") or tid).strip()
            # Always write to shared store cache under the exact locale queried
            if final_pid:
                self.db.upsert_ps_store_languages(
                    [
                        {
                            "locale": locale,
                            "productId": final_pid,
                            "conceptId": final_cid,
                            "titleId": final_tid,
                            "screen": res.get("screen") or [],
                            "spoken": res.get("spoken") or [],
                            "source": str(res.get("source") or "graphql"),
                        }
                    ]
                )
            return {
                "gameId": gid,
                "locale": locale,
                "productId": final_pid,
                "conceptId": final_cid,
                "titleId": final_tid,
                "screen": res.get("screen") or [],
                "spoken": res.get("spoken") or [],
                "source": str(res.get("source") or "graphql"),
            }

        # Do NOT write miss cache when transient errors occurred; keep existing cache untouched
        if saw_transient:
            return None

        return {
            "gameId": gid,
            "locale": locale,
            "productId": target_pid,
            "conceptId": target_cid,
            "titleId": tid,
            "screen": [],
            "spoken": [],
            "source": "miss",
        }

    def sync_library_languages(
        self,
        games: list[dict[str, Any]],
        locale: str | None = None,
        *,
        game_ids: list[str] | None = None,
        force: bool = False,
        blocking: bool = False,
    ) -> dict[str, Any]:
        """Enriches personal PS5/PS4 library games with official PS Store languages."""
        loc = sanitize_store_locale(locale)
        ps_games = [g for g in games if g.get("platform") == "ps5" and not g.get("hidden")]
        if game_ids:
            wanted = {str(x) for x in game_ids if x}
            targets = [g for g in games if g.get("platform") == "ps5" and g.get("id") in wanted]
        else:
            targets = ps_games

        if not targets:
            return {"locale": loc, "cached": 0, "matched": 0, "total": len(ps_games), "running": False, "started": False}

        lib_map = self.db.get_library_game_languages(loc)
        store_by_pid, store_by_cid = self.db.get_ps_store_languages_by_locale(loc)
        all_tids = [extract_ps_title_id(g.get("externalId")) for g in targets]
        all_tids = [t for t in all_tids if t]
        store_by_tid_local, _ = self.db.get_ps_store_languages_by_title_ids(all_tids, loc)
        now = now_ms()

        pending: list[dict[str, Any]] = []
        instant_rows: list[dict[str, Any]] = []
        for g in targets:
            gid = g["id"]
            existing = lib_map.get(gid)
            if not force and existing and self._is_fresh(existing, now):
                continue
            if not force:
                hit = self._find_cached_store_lang_for_game(
                    g, store_by_pid, store_by_cid, store_by_tid_local, now
                )
                if hit and self._is_fresh(hit, now):
                    instant_rows.append(
                        {
                            "gameId": gid,
                            "locale": loc,
                            "productId": hit.get("productId") or str(g.get("psnProductId") or ""),
                            "conceptId": hit.get("conceptId") or str(g.get("psnConceptId") or ""),
                            "titleId": hit.get("titleId") or extract_ps_title_id(g.get("externalId")),
                            "screen": hit.get("screen") or [],
                            "spoken": hit.get("spoken") or [],
                            "source": hit.get("source") or "cache",
                        }
                    )
                    continue
            pending.append(g)

        if instant_rows:
            self.db.upsert_library_game_languages(instant_rows)

        # Synchronous single/few game fetch (e.g. Detail Page on-demand refresh)
        if blocking:
            if pending:
                self._run_library_worker(loc, pending, force=force)
            snap = self.get_library_languages_snapshot(games, loc)
            snap["started"] = bool(pending)
            return snap

        if not pending:
            snap = self.get_library_languages_snapshot(games, loc)
            snap["started"] = False
            return snap

        already_running = False
        with self._guard:
            if loc in self._lib_running:
                already_running = True
            else:
                self._lib_running.add(loc)

        if already_running:
            snap = self.get_library_languages_snapshot(games, loc)
            snap["running"] = True
            snap["started"] = False
            return snap

        def _worker() -> None:
            try:
                self._run_library_worker(loc, pending, force=force)
            finally:
                with self._guard:
                    self._lib_running.discard(loc)

        t = threading.Thread(target=_worker, name=f"ps-lib-lang-{loc}", daemon=True)
        t.start()
        snap = self.get_library_languages_snapshot(games, loc)
        snap["running"] = True
        snap["started"] = True
        return snap

    def _run_library_worker(
        self, locale: str, targets: list[dict[str, Any]], *, force: bool = False
    ) -> None:
        ps_plus_idx = self._build_ps_plus_lookup_index(locale)
        store_by_pid, store_by_cid = self.db.get_ps_store_languages_by_locale(locale)
        all_tids = [extract_ps_title_id(g.get("externalId")) for g in targets]
        all_tids = [t for t in all_tids if t]
        store_by_tid_local, _ = self.db.get_ps_store_languages_by_title_ids(all_tids, locale)

        def _work(g: dict[str, Any]) -> dict[str, Any] | None:
            if self._stop_event.is_set():
                return None
            return self._resolve_single_library_game(
                g,
                locale,
                ps_plus_idx,
                store_by_pid,
                store_by_cid,
                store_by_tid_local,
                force=force,
            )

        batch_rows: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=min(PS_LANG_SYNC_WORKERS, max(1, len(targets)))) as pool:
            futs = [pool.submit(_work, g) for g in targets]
            for fut in as_completed(futs):
                try:
                    row = fut.result()
                except Exception:
                    row = None
                if row is not None:
                    batch_rows.append(row)
                if len(batch_rows) >= PS_LANG_FLUSH_BATCH:
                    self.db.upsert_library_game_languages(batch_rows)
                    batch_rows.clear()
                if self._stop_event.is_set():
                    break
        if batch_rows:
            self.db.upsert_library_game_languages(batch_rows)
