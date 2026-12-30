#!/usr/bin/env python3
"""
PlayStation Plus Monthly Games & Membership Catalog service.
Zero external dependencies (Python 3.13 standard library + SQLite).

Data source: PlayStation official game-finder JSON endpoint
  https://www.playstation.com/bin/imagic/gameslist?locale={locale}&categoryList={category}
Categories:
  - plus-monthly-games-list : Essential Monthly Games (本月会免)
  - plus-games-list         : Extra Game Catalog (二档游戏目录)
  - plus-classics-list      : Deluxe/Premium Classics Catalog (三档经典目录)
  - ubisoft-classics-list   : Ubisoft+ Classics (育碧经典，二档/三档均含)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timedelta, timezone
import io
import json
import re
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Callable

try:
    from library_sync import (
        CJK_RE,
        GuideAutoMatcher,
        HttpCallable,
        LibraryCoverCache,
        LibraryDB,
        SyncError,
        compute_cover_hash,
        default_http_request,
        normalize_title,
        now_ms,
        sanitize_http_url,
    )
except ImportError:
    from server.library_sync import (
        CJK_RE,
        GuideAutoMatcher,
        HttpCallable,
        LibraryCoverCache,
        LibraryDB,
        SyncError,
        compute_cover_hash,
        default_http_request,
        normalize_title,
        now_ms,
        sanitize_http_url,
    )


PS_PLUS_GAMESLIST_URL = "https://www.playstation.com/bin/imagic/gameslist"
PS_PLUS_ADDED_DATES_URL = "https://raw.githubusercontent.com/misterhundoah-code/Psplusorganizer/main/data/added.json"
PS_PLUS_ORGANIZER_GAMES_URL = "https://raw.githubusercontent.com/misterhundoah-code/Psplusorganizer/main/data/games.json"
PS_PLUS_MASTER_SHEET_CSV_URL = "https://docs.google.com/spreadsheets/d/19RorxFhWc2lHocg4c9zrVssSwZq1u2nPcpTsAvzdJQw/export?format=csv"
PS_PLUS_CACHE_TTL_MS = 12 * 3600 * 1000  # 12 hours
PS_PLUS_ADDED_CACHE_TTL_MS = 24 * 3600 * 1000  # 24 hours
PS_PLUS_ADDED_CACHE_KEY = "__added_dates__"
PS_PLUS_COVER_MAX_WIDTH = 480

PS_PLUS_LOCALES: tuple[dict[str, str], ...] = (
    {"code": "zh-hans-hk", "label": "港服（简中）", "short": "港服"},
    {"code": "zh-hant-tw", "label": "台服（繁中）", "short": "台服"},
    {"code": "ja-jp", "label": "日服", "short": "日服"},
    {"code": "en-us", "label": "美服", "short": "美服"},
)
VALID_PS_PLUS_LOCALES = {item["code"] for item in PS_PLUS_LOCALES}
LOCALE_META_BY_CODE = {item["code"]: item for item in PS_PLUS_LOCALES}
DEFAULT_PS_PLUS_LOCALE = "zh-hans-hk"

PS_PLUS_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("plus-monthly-games-list", "essential"),
    ("plus-games-list", "extra"),
    ("plus-classics-list", "deluxe"),
    ("ubisoft-classics-list", "ubisoft"),
)

TIER_LABELS: dict[str, str] = {
    "essential": "本月会免",
    "extra": "二档 · 游戏目录",
    "deluxe": "三档 · 经典目录",
    "ubisoft": "Ubisoft+ 经典",
}

GENRE_ZH_MAP: dict[str, str] = {
    "ACTION": "动作",
    "ADVENTURE": "冒险",
    "ARCADE": "街机",
    "BRAIN_TRAINING": "益智脑力",
    "CASUAL": "休闲",
    "FAMILY": "合家欢",
    "FIGHTING": "格斗",
    "HORROR": "恐怖",
    "MUSIC/RHYTHM": "音乐节奏",
    "PARTY": "派对",
    "PUZZLE": "解谜",
    "RACING": "竞速",
    "ROLE_PLAYING_GAMES": "角色扮演",
    "SHOOTER": "射击",
    "SIMULATION": "模拟",
    "SIMULATOR": "模拟经营",
    "SPORTS": "体育",
    "STRATEGY": "策略",
    "UNIQUE": "独特创意",
}

TITLE_ID_RE = re.compile(r"(?<![0-9A-Za-z])((?:PPSA|CUSA|NPUB|NPEB|NPJB|PCSE|PCSH|PCSD|PCSB|PCSA|PCSG)\d{5})(?![0-9A-Za-z])", re.IGNORECASE)
CONCEPT_ID_RE = re.compile(r"^[0-9]{1,20}$")
ISO_ADDED_DATE_RE = re.compile(r"^(\d{4}-\d{2}(?:-\d{2})?)")
MONTH_YEAR_RE = re.compile(
    r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*[\s,-]+(\d{4})$",
    re.IGNORECASE,
)
MONTH_NAME_TO_NUM: dict[str, str] = {
    "jan": "01", "feb": "02", "mar": "03", "apr": "04",
    "may": "05", "jun": "06", "jul": "07", "aug": "08",
    "sep": "09", "sept": "09", "oct": "10", "nov": "11", "dec": "12",
}
LOOSE_SUFFIX_RE = re.compile(
    r"\b(?:standard|deluxe|ultimate|complete|definitive|goty|director'?s\s+cut|"
    r"enhanced|cross[- ]?gen|digital|game\s+of\s+the\s+year|edition|bundle)\b",
    re.IGNORECASE,
)


def parse_added_date(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    m_iso = ISO_ADDED_DATE_RE.match(s)
    if m_iso:
        return m_iso.group(1)
    m_my = MONTH_YEAR_RE.match(s)
    if m_my:
        mon = MONTH_NAME_TO_NUM.get(m_my.group(1).lower()[:3], "")
        if mon:
            return f"{m_my.group(2)}-{mon}"
    return ""


def normalize_loose_title(title: str) -> str:
    s = LOOSE_SUFFIX_RE.sub(" ", str(title or ""))
    return normalize_title(s)


def sanitize_ps_plus_locale(raw: str | None) -> str:
    code = (raw or "").strip().lower()
    return code if code in VALID_PS_PLUS_LOCALES else DEFAULT_PS_PLUS_LOCALE


def extract_title_id(product_id: str | None) -> str:
    if not isinstance(product_id, str) or not product_id.strip():
        return ""
    m = TITLE_ID_RE.search(product_id.strip())
    return m.group(1).upper() if m else ""


def strip_title_id_suffix(external_id: str | None) -> str:
    if not isinstance(external_id, str) or not external_id.strip():
        return ""
    raw = external_id.strip().upper()
    m = TITLE_ID_RE.search(raw)
    return m.group(1).upper() if m else raw.split("_", 1)[0]


def format_month_label(ts_ms: int) -> str:
    tz_cn = timezone(timedelta(hours=8))
    dt = datetime.fromtimestamp(max(0, ts_ms) / 1000.0, tz=tz_cn)
    return f"{dt.year}年{dt.month}月"


def _normalize_devices(raw_devices: Any) -> list[str]:
    if not isinstance(raw_devices, list):
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for d in raw_devices:
        s = str(d or "").strip().upper()
        if s and s not in seen:
            seen.add(s)
            cleaned.append(s)
    order = {"PS5": 0, "PS4": 1, "PS3": 2, "PS2": 3, "PS1": 4, "PSP": 5}
    cleaned.sort(key=lambda x: (order.get(x, 99), x))
    return cleaned


def _normalize_genres(raw_genres: Any) -> tuple[list[str], list[str]]:
    if not isinstance(raw_genres, list):
        return [], []
    codes: list[str] = []
    labels: list[str] = []
    seen: set[str] = set()
    for g in raw_genres:
        code = str(g or "").strip().upper()
        if not code or code in seen:
            continue
        seen.add(code)
        codes.append(code)
        labels.append(GENRE_ZH_MAP.get(code, code.replace("_", " ").title()))
    return codes, labels


def _normalize_release_date(raw_date: Any) -> str:
    s = str(raw_date or "").strip()
    if len(s) >= 10 and re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    return ""


def _parse_raw_game(entry: dict[str, Any], locale: str, tier: str) -> dict[str, Any] | None:
    if not isinstance(entry, dict):
        return None
    cid_raw = entry.get("conceptId")
    concept_id = str(cid_raw).strip() if cid_raw is not None else ""
    if not concept_id or not CONCEPT_ID_RE.match(concept_id):
        return None
    name = str(entry.get("name") or entry.get("nameEn") or "").strip()
    if not name:
        return None
    name_en = str(entry.get("nameEn") or "").strip()
    if name_en == name:
        name_en = ""
    product_id = str(entry.get("productId") or "").strip()
    title_id = extract_title_id(product_id)
    store_url = sanitize_http_url(entry.get("conceptUrl"))
    if not store_url:
        store_url = f"https://store.playstation.com/{locale}/concept/{concept_id}"
    image_url = sanitize_http_url(entry.get("imageUrl"))
    if image_url:
        parsed_img = urllib.parse.urlparse(image_url)
        if (parsed_img.hostname or "").lower() == "image.api.playstation.com":
            q_pairs = urllib.parse.parse_qsl(parsed_img.query, keep_blank_values=True)
            if not any(k.lower() == "w" for k, _ in q_pairs):
                q_pairs.append(("w", "440"))
                image_url = urllib.parse.urlunparse(
                    parsed_img._replace(query=urllib.parse.urlencode(q_pairs))
                )
    cover_hash = compute_cover_hash(f"psplus:{concept_id}", image_url) if image_url else ""
    cover_proxy_url = (
        f"/ps-plus-covers/{concept_id}?v={cover_hash}&locale={urllib.parse.quote(locale, safe='')}"
        if cover_hash
        else ""
    )
    devices = _normalize_devices(entry.get("device"))
    genres, genre_labels = _normalize_genres(entry.get("genre"))
    release_date = _normalize_release_date(entry.get("releaseDate"))
    return {
        "conceptId": concept_id,
        "productId": product_id,
        "titleId": title_id,
        "name": name,
        "nameEn": name_en,
        "storeUrl": store_url,
        "imageUrl": image_url,
        "coverHash": cover_hash,
        "coverProxyUrl": cover_proxy_url,
        "devices": devices,
        "genres": genres,
        "genreLabels": genre_labels,
        "releaseDate": release_date,
        "tiers": [tier],
        "isMonthly": tier == "essential",
        "isUbisoft": tier == "ubisoft",
    }


def _primary_tier(tiers: list[str]) -> str:
    if "essential" in tiers:
        return "essential"
    if "extra" in tiers:
        return "extra"
    if "deluxe" in tiers:
        return "deluxe"
    if "ubisoft" in tiers:
        return "ubisoft"
    return tiers[0] if tiers else "extra"


class PSPlusCatalogService:
    """Fetches, caches, enriches, and serves official PlayStation Plus Monthly & Catalog lists."""

    def __init__(
        self,
        db: LibraryDB,
        cover_cache: LibraryCoverCache,
        http_req: HttpCallable = default_http_request,
        guides_provider: Callable[[], list[dict[str, Any]]] | None = None,
        lang_service: Any = None,
    ) -> None:
        self.db = db
        self.cover_cache = cover_cache
        self.http_req = http_req
        self.guides_provider = guides_provider
        self.lang_service = lang_service
        self._locale_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._added_lock = threading.Lock()
        self._cover_index: dict[str, dict[str, str]] = {}
        self._cover_index_lock = threading.Lock()

    def _get_locale_lock(self, locale: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._locale_locks.get(locale)
            if lock is None:
                lock = threading.Lock()
                self._locale_locks[locale] = lock
            return lock

    def _fetch_category(self, locale: str, category_slug: str) -> list[dict[str, Any]]:
        qs = urllib.parse.urlencode({"locale": locale, "categoryList": category_slug})
        url = f"{PS_PLUS_GAMESLIST_URL}?{qs}"
        headers = {
            "Accept": "application/json",
            "Accept-Language": f"{locale},zh-CN;q=0.9,en;q=0.7",
        }
        status, _, raw = self.http_req("GET", url, headers, None, 20.0, True)
        if status != 200 or not raw:
            raise SyncError(f"PlayStation 官方目录接口返回异常（HTTP {status}）。")
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as e:
            raise SyncError("PlayStation 官方目录响应解析失败。") from e
        if not isinstance(data, list):
            raise SyncError("PlayStation 官方目录返回格式异常。")
        flat: list[dict[str, Any]] = []
        for bucket in data:
            if not isinstance(bucket, dict):
                continue
            games = bucket.get("games")
            if isinstance(games, list):
                flat.extend(g for g in games if isinstance(g, dict))
        return flat

    def _fetch_remote_catalog(self, locale: str) -> dict[str, Any]:
        raw_by_tier: dict[str, list[dict[str, Any]]] = {}
        errors: dict[str, str] = {}

        def _worker(slug: str, tier: str) -> tuple[str, list[dict[str, Any]] | None, str]:
            try:
                return tier, self._fetch_category(locale, slug), ""
            except Exception as exc:
                return tier, None, str(exc)

        with ThreadPoolExecutor(max_workers=len(PS_PLUS_CATEGORIES)) as pool:
            futs = [pool.submit(_worker, slug, tier) for slug, tier in PS_PLUS_CATEGORIES]
            for fut in futs:
                tier, items, err = fut.result()
                if items is not None:
                    raw_by_tier[tier] = items
                else:
                    errors[tier] = err

        if not raw_by_tier:
            first_err = next(iter(errors.values()), "无法连接 PlayStation 官方目录。")
            raise SyncError(first_err)

        # Build monthly list (Essential)
        monthly: list[dict[str, Any]] = []
        monthly_ids: set[str] = set()
        for entry in raw_by_tier.get("essential") or []:
            parsed = _parse_raw_game(entry, locale, "essential")
            if not parsed or parsed["conceptId"] in monthly_ids:
                continue
            monthly_ids.add(parsed["conceptId"])
            parsed["primaryTier"] = "essential"
            parsed["tierLabel"] = TIER_LABELS["essential"]
            monthly.append(parsed)
        monthly.sort(key=lambda g: (-(1 if "PS5" in g["devices"] else 0), g["name"].lower()))

        # Build deduplicated membership catalog (Extra + Deluxe + Ubisoft+ Classics)
        catalog_map: dict[str, dict[str, Any]] = {}
        for tier in ("extra", "deluxe", "ubisoft"):
            for entry in raw_by_tier.get(tier) or []:
                parsed = _parse_raw_game(entry, locale, tier)
                if not parsed:
                    continue
                cid = parsed["conceptId"]
                existing = catalog_map.get(cid)
                if existing is None:
                    if cid in monthly_ids:
                        parsed["isMonthly"] = True
                    catalog_map[cid] = parsed
                else:
                    if tier not in existing["tiers"]:
                        existing["tiers"].append(tier)
                    if tier == "ubisoft":
                        existing["isUbisoft"] = True
                    if cid in monthly_ids:
                        existing["isMonthly"] = True
                    # Merge devices, genres & fallback fields if the second source carries extra tags
                    if parsed["devices"]:
                        existing["devices"] = _normalize_devices(existing["devices"] + parsed["devices"])
                    if parsed["genres"]:
                        merged_codes, merged_labels = _normalize_genres(existing["genres"] + parsed["genres"])
                        existing["genres"] = merged_codes
                        existing["genreLabels"] = merged_labels
                    if not existing["nameEn"] and parsed["nameEn"]:
                        existing["nameEn"] = parsed["nameEn"]
                    if not existing["imageUrl"] and parsed["imageUrl"]:
                        existing["imageUrl"] = parsed["imageUrl"]
                        existing["coverHash"] = parsed["coverHash"]
                        existing["coverProxyUrl"] = parsed["coverProxyUrl"]
                    if not existing["releaseDate"] and parsed["releaseDate"]:
                        existing["releaseDate"] = parsed["releaseDate"]
                    if not existing["titleId"] and parsed["titleId"]:
                        existing["titleId"] = parsed["titleId"]

        tier_order = {"essential": 0, "extra": 1, "deluxe": 2, "ubisoft": 3}
        catalog: list[dict[str, Any]] = []
        for item in catalog_map.values():
            item["tiers"] = sorted(set(item["tiers"]), key=lambda t: tier_order.get(t, 99))
            pt = _primary_tier(item["tiers"])
            item["primaryTier"] = pt
            item["tierLabel"] = TIER_LABELS.get(pt, pt)
            catalog.append(item)

        # Clean stable multi-key sort: releaseDate desc, PS5 first, name asc
        catalog.sort(key=lambda g: g["name"].lower())
        catalog.sort(key=lambda g: 0 if "PS5" in g["devices"] else 1)
        catalog.sort(key=lambda g: g["releaseDate"] or "", reverse=True)

        fetched_at = now_ms()
        return {
            "locale": locale,
            "fetchedAt": fetched_at,
            "partialErrors": errors,
            "monthly": monthly,
            "catalog": catalog,
        }

    def _fetch_added_dates_index(self) -> dict[str, Any]:
        """Fetches optional community PS Plus catalog added-date indexes (best-effort, never fails main flow)."""
        by_cid: dict[str, str] = {}
        by_title: dict[str, str] = {}
        by_loose: dict[str, str] = {}

        def _get_text(url: str) -> str:
            try:
                st, _, raw = self.http_req("GET", url, {"Accept": "*/*"}, None, 12.0, True)
                if st == 200 and raw:
                    return raw.decode("utf-8", "ignore")
            except Exception:
                return ""
            return ""

        with ThreadPoolExecutor(max_workers=3) as pool:
            f_added = pool.submit(_get_text, PS_PLUS_ADDED_DATES_URL)
            f_games = pool.submit(_get_text, PS_PLUS_ORGANIZER_GAMES_URL)
            f_sheet = pool.submit(_get_text, PS_PLUS_MASTER_SHEET_CSV_URL)
            raw_added = f_added.result()
            raw_games = f_games.result()
            raw_sheet = f_sheet.result()

        # 1. Primary source: Psplusorganizer added.json + games.json (exact YYYY-MM-DD)
        d_map: dict[str, str] = {}
        titles_map: dict[str, str] = {}
        if raw_added:
            try:
                parsed_added = json.loads(raw_added)
                if isinstance(parsed_added, dict):
                    raw_d = parsed_added.get("d")
                    if isinstance(raw_d, dict):
                        for slug, val in raw_d.items():
                            dt = parse_added_date(val)
                            if dt:
                                d_map[str(slug)] = dt
                    raw_t = parsed_added.get("titles")
                    if isinstance(raw_t, dict):
                        titles_map = {str(k): str(v) for k, v in raw_t.items() if v}
            except Exception:
                pass

        for slug, dt in d_map.items():
            for cand in (slug.replace("-", " "), titles_map.get(slug, "")):
                nt = normalize_title(cand)
                if nt and (nt not in by_title or len(dt) > len(by_title[nt])):
                    by_title[nt] = dt
                lt = normalize_loose_title(cand)
                if lt and (lt not in by_loose or len(dt) > len(by_loose[lt])):
                    by_loose[lt] = dt

        if raw_games and d_map:
            try:
                parsed_games = json.loads(raw_games)
                if isinstance(parsed_games, list):
                    for entry in parsed_games:
                        if not isinstance(entry, dict):
                            continue
                        slug = str(entry.get("id") or "")
                        dt = d_map.get(slug)
                        if not dt:
                            continue
                        u = str(entry.get("u") or "")
                        m = re.search(r"/concept/(\d+)", u)
                        if m:
                            cid = m.group(1)
                            if cid not in by_cid or len(dt) > len(by_cid[cid]):
                                by_cid[cid] = dt
                        title = str(entry.get("t") or "")
                        nt = normalize_title(title)
                        if nt and (nt not in by_title or len(dt) > len(by_title[nt])):
                            by_title[nt] = dt
                        lt = normalize_loose_title(title)
                        if lt and (lt not in by_loose or len(dt) > len(by_loose[lt])):
                            by_loose[lt] = dt
            except Exception:
                pass

        # 2. Secondary source: r/PlayStationPlus Master List CSV (YYYY-MM coverage back to 2022)
        if raw_sheet:
            try:
                rows = list(csv.reader(io.StringIO(raw_sheet)))
                for row in rows[2:]:
                    if len(row) < 5:
                        continue
                    game_name = row[0].strip()
                    added_dt = parse_added_date(row[4])
                    if not game_name or not added_dt:
                        continue
                    nt = normalize_title(game_name)
                    if nt and nt not in by_title:
                        by_title[nt] = added_dt
                    lt = normalize_loose_title(game_name)
                    if lt and lt not in by_loose:
                        by_loose[lt] = added_dt
            except Exception:
                pass

        return {
            "fetchedAt": now_ms(),
            "byConceptId": by_cid,
            "byTitle": by_title,
            "byLooseTitle": by_loose,
        }

    def _get_added_dates_index(self, force_refresh: bool = False) -> dict[str, Any]:
        cached = self.db.get_ps_plus_cache(PS_PLUS_ADDED_CACHE_KEY)
        now = now_ms()
        if (
            not force_refresh
            and cached
            and (now - int(cached.get("fetchedAt") or 0)) < PS_PLUS_ADDED_CACHE_TTL_MS
        ):
            return cached["payload"]

        with self._added_lock:
            if not force_refresh:
                cached2 = self.db.get_ps_plus_cache(PS_PLUS_ADDED_CACHE_KEY)
                if cached2 and (now_ms() - int(cached2.get("fetchedAt") or 0)) < PS_PLUS_ADDED_CACHE_TTL_MS:
                    return cached2["payload"]
                cached = cached2 or cached

            fresh = self._fetch_added_dates_index()
            if fresh.get("byConceptId") or fresh.get("byTitle"):
                self.db.save_ps_plus_cache(PS_PLUS_ADDED_CACHE_KEY, fresh)
                return fresh
            if cached and isinstance(cached.get("payload"), dict):
                return cached["payload"]
            return fresh

    def _enrich_with_library_and_guides(
        self,
        payload: dict[str, Any],
        locale: str,
        from_cache: bool,
        stale: bool,
        stale_reason: str,
        added_index: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        idx = added_index if isinstance(added_index, dict) else {}
        added_by_cid = idx.get("byConceptId") if isinstance(idx.get("byConceptId"), dict) else {}
        added_by_title = idx.get("byTitle") if isinstance(idx.get("byTitle"), dict) else {}
        added_by_loose = idx.get("byLooseTitle") if isinstance(idx.get("byLooseTitle"), dict) else {}

        def _lookup_added_date(item: dict[str, Any]) -> str:
            cid = str(item.get("conceptId") or "")
            if cid and cid in added_by_cid:
                return str(added_by_cid[cid])
            for raw_t in (item.get("nameEn"), item.get("name")):
                nt = normalize_title(raw_t or "")
                if nt and nt in added_by_title:
                    return str(added_by_title[nt])
            for raw_t in (item.get("nameEn"), item.get("name")):
                lt = normalize_loose_title(raw_t or "")
                if lt and lt in added_by_loose:
                    return str(added_by_loose[lt])
            return ""
        # Index user's PS5/PS4 library games for instant "In My Library" badges
        ps_games = [
            g for g in self.db.list_games(include_hidden=False) if g.get("platform") == "ps5"
        ]
        owned_by_title_id: dict[str, dict[str, Any]] = {}
        owned_by_norm: dict[str, dict[str, Any]] = {}
        for g in ps_games:
            tid = strip_title_id_suffix(g.get("externalId"))
            if tid and tid not in owned_by_title_id:
                owned_by_title_id[tid] = g
            for raw_t in (g.get("title"), g.get("altTitle")):
                nt = normalize_title(raw_t or "")
                if nt and nt not in owned_by_norm:
                    owned_by_norm[nt] = g

        # Index site walkthrough guides compatible with PlayStation
        guide_specs: list[dict[str, Any]] = []
        guides = self.guides_provider() if self.guides_provider else []
        for gd in guides:
            gid = str(gd.get("id") or "")
            meta = gd.get("meta") if isinstance(gd.get("meta"), dict) else {}
            if not gid:
                continue
            if not GuideAutoMatcher._guide_platform_compatible(str(meta.get("platform") or ""), "ps5"):
                continue
            _, psn_ids, norms = GuideAutoMatcher._extract_guide_aliases(gd)
            guide_specs.append({"id": gid, "psn_ids": psn_ids, "norms": norms})

        def _match_guide(title_id: str, name: str, name_en: str) -> str:
            if not guide_specs:
                return ""
            tid_up = title_id.upper() if title_id else ""
            norms = [n for n in (normalize_title(name), normalize_title(name_en)) if n]
            for spec in guide_specs:
                if tid_up and any(strip_title_id_suffix(pid) == tid_up for pid in spec["psn_ids"]):
                    return spec["id"]
                for n in norms:
                    if n in spec["norms"]:
                        return spec["id"]
            for spec in guide_specs:
                for gn in spec["norms"]:
                    min_len = 3 if CJK_RE.search(gn) else 7
                    if len(gn) < min_len:
                        continue
                    for n in norms:
                        if gn in n or (len(n) >= min_len and n in gn):
                            return spec["id"]
            return ""

        def _decorate(item: dict[str, Any]) -> dict[str, Any]:
            out = dict(item)
            out["addedDate"] = _lookup_added_date(out) or str(out.get("addedDate") or "")
            tid = str(out.get("titleId") or "")
            matched_owned = None
            if tid and tid in owned_by_title_id:
                matched_owned = owned_by_title_id[tid]
            else:
                for cand in (out.get("name"), out.get("nameEn")):
                    nt = normalize_title(cand or "")
                    if nt and nt in owned_by_norm:
                        matched_owned = owned_by_norm[nt]
                        break
            if matched_owned:
                out["ownedGameId"] = matched_owned["id"]
                out["ownedStatus"] = matched_owned.get("status") or ""
                out["ownedPlaytimeMinutes"] = int(matched_owned.get("playtimeMinutes") or 0)
                out["ownedTrophyProgress"] = matched_owned.get("trophyProgress")
                out["guideId"] = matched_owned.get("guideId") or _match_guide(
                    tid, str(out.get("name") or ""), str(out.get("nameEn") or "")
                )
            else:
                out["ownedGameId"] = ""
                out["ownedStatus"] = ""
                out["ownedPlaytimeMinutes"] = 0
                out["ownedTrophyProgress"] = None
                out["guideId"] = _match_guide(
                    tid, str(out.get("name") or ""), str(out.get("nameEn") or "")
                )
            return out

        monthly = [_decorate(g) for g in (payload.get("monthly") or [])]
        catalog = [_decorate(g) for g in (payload.get("catalog") or [])]

        lang_sync = (
            self.lang_service.attach_ps_plus_languages(locale, monthly, catalog)
            if self.lang_service is not None
            else {"locale": locale, "cached": 0, "total": len(catalog), "running": False}
        )

        # Genre counts across catalog
        genre_counts: dict[str, int] = {}
        extra_cnt = 0
        deluxe_cnt = 0
        ubisoft_cnt = 0
        owned_cnt = 0
        with_added_cnt = 0
        for g in catalog:
            tiers = g.get("tiers") or []
            if "extra" in tiers:
                extra_cnt += 1
            if "deluxe" in tiers:
                deluxe_cnt += 1
            if "ubisoft" in tiers or g.get("isUbisoft"):
                ubisoft_cnt += 1
            if g.get("ownedGameId"):
                owned_cnt += 1
            if g.get("addedDate"):
                with_added_cnt += 1
            for code in g.get("genres") or []:
                genre_counts[code] = genre_counts.get(code, 0) + 1

        # Default backend ordering: newest catalog addedDate first, then releaseDate, PS5, name
        catalog.sort(key=lambda g: str(g.get("name") or "").lower())
        catalog.sort(key=lambda g: 0 if "PS5" in (g.get("devices") or []) else 1)
        catalog.sort(key=lambda g: str(g.get("releaseDate") or ""), reverse=True)
        catalog.sort(key=lambda g: str(g.get("addedDate") or ""), reverse=True)

        genres_summary = [
            {"key": code, "label": GENRE_ZH_MAP.get(code, code.replace("_", " ").title()), "count": cnt}
            for code, cnt in sorted(genre_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

        fetched_at = int(payload.get("fetchedAt") or now_ms())
        loc_meta = LOCALE_META_BY_CODE.get(locale, PS_PLUS_LOCALES[0])
        return {
            "locale": locale,
            "localeLabel": loc_meta["label"],
            "supportedLocales": list(PS_PLUS_LOCALES),
            "monthLabel": format_month_label(fetched_at),
            "fetchedAt": fetched_at,
            "fromCache": from_cache,
            "stale": stale,
            "staleReason": stale_reason,
            "counts": {
                "monthly": len(monthly),
                "catalogTotal": len(catalog),
                "extra": extra_cnt,
                "deluxe": deluxe_cnt,
                "ubisoft": ubisoft_cnt,
                "ownedInCatalog": owned_cnt,
                "withAddedDate": with_added_cnt,
            },
            "languageSync": lang_sync,
            "genres": genres_summary,
            "monthly": monthly,
            "catalog": catalog,
        }

    def _update_cover_index(self, locale: str, payload: dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            return
        mapping: dict[str, str] = {}
        for section in ("monthly", "catalog"):
            for item in payload.get(section) or []:
                cid = str(item.get("conceptId") or "").strip()
                url = sanitize_http_url(item.get("imageUrl"))
                if cid and url and cid not in mapping:
                    mapping[cid] = url
        with self._cover_index_lock:
            self._cover_index[locale] = mapping

    @staticmethod
    def _merge_partial_with_cached(
        fresh: dict[str, Any], cached_payload: dict[str, Any] | None
    ) -> dict[str, Any]:
        """Backfills failed categories from previous full cache without silently dropping tiers."""
        errors = fresh.get("partialErrors") or {}
        if not errors or not isinstance(cached_payload, dict):
            return fresh

        merged = json.loads(json.dumps(fresh))
        if "essential" in errors and not merged.get("monthly"):
            merged["monthly"] = list(cached_payload.get("monthly") or [])

        failed_catalog_tiers = {t for t in ("extra", "deluxe", "ubisoft") if t in errors}
        if failed_catalog_tiers:
            by_cid = {
                str(item.get("conceptId") or ""): item
                for item in (merged.get("catalog") or [])
                if item.get("conceptId")
            }
            tier_order = {"essential": 0, "extra": 1, "deluxe": 2, "ubisoft": 3}
            for old_item in cached_payload.get("catalog") or []:
                old_tiers = [t for t in (old_item.get("tiers") or []) if t in failed_catalog_tiers]
                if not old_tiers:
                    continue
                cid = str(old_item.get("conceptId") or "")
                if not cid:
                    continue
                if cid not in by_cid:
                    cloned = dict(old_item)
                    cloned["tiers"] = sorted(set(old_tiers), key=lambda t: tier_order.get(t, 99))
                    pt = _primary_tier(cloned["tiers"])
                    cloned["primaryTier"] = pt
                    cloned["tierLabel"] = TIER_LABELS.get(pt, pt)
                    cloned["isUbisoft"] = "ubisoft" in cloned["tiers"]
                    by_cid[cid] = cloned
                else:
                    ex = by_cid[cid]
                    ex["tiers"] = sorted(set(list(ex.get("tiers") or []) + old_tiers), key=lambda t: tier_order.get(t, 99))
                    pt = _primary_tier(ex["tiers"])
                    ex["primaryTier"] = pt
                    ex["tierLabel"] = TIER_LABELS.get(pt, pt)
                    if "ubisoft" in ex["tiers"]:
                        ex["isUbisoft"] = True
            cat_list = list(by_cid.values())
            cat_list.sort(key=lambda g: str(g.get("name") or "").lower())
            cat_list.sort(key=lambda g: 0 if "PS5" in (g.get("devices") or []) else 1)
            cat_list.sort(key=lambda g: str(g.get("releaseDate") or ""), reverse=True)
            merged["catalog"] = cat_list
        return merged

    def get_catalog(self, locale: str | None = None, force_refresh: bool = False) -> dict[str, Any]:
        loc = sanitize_ps_plus_locale(locale)
        cached = self.db.get_ps_plus_cache(loc)
        now = now_ms()
        if (
            not force_refresh
            and cached
            and (now - int(cached.get("fetchedAt") or 0)) < PS_PLUS_CACHE_TTL_MS
        ):
            self._update_cover_index(loc, cached["payload"])
            added_index = self._get_added_dates_index(force_refresh=False)
            return self._enrich_with_library_and_guides(
                cached["payload"],
                loc,
                from_cache=True,
                stale=False,
                stale_reason="",
                added_index=added_index,
            )

        lock = self._get_locale_lock(loc)
        with lock:
            # Double-check after acquiring per-locale lock
            if not force_refresh:
                cached2 = self.db.get_ps_plus_cache(loc)
                if cached2 and (now_ms() - int(cached2.get("fetchedAt") or 0)) < PS_PLUS_CACHE_TTL_MS:
                    self._update_cover_index(loc, cached2["payload"])
                    added_index = self._get_added_dates_index(force_refresh=False)
                    return self._enrich_with_library_and_guides(
                        cached2["payload"],
                        loc,
                        from_cache=True,
                        stale=False,
                        stale_reason="",
                        added_index=added_index,
                    )
                cached = cached2 or cached

            try:
                fresh = self._fetch_remote_catalog(loc)
                added_index = self._get_added_dates_index(force_refresh=force_refresh)
                partial_errors = fresh.get("partialErrors") or {}
                if partial_errors:
                    failed_names = "、".join(TIER_LABELS.get(t, t) for t in partial_errors.keys())
                    if cached and isinstance(cached.get("payload"), dict):
                        merged = self._merge_partial_with_cached(fresh, cached["payload"])
                        self._update_cover_index(loc, merged)
                        return self._enrich_with_library_and_guides(
                            merged,
                            loc,
                            from_cache=False,
                            stale=True,
                            stale_reason=f"部分分类（{failed_names}）拉取失败，已使用缓存回填并保留完整旧缓存",
                            added_index=added_index,
                        )
                    # Do NOT persist incomplete response for 12h when no full cache exists
                    self._update_cover_index(loc, fresh)
                    return self._enrich_with_library_and_guides(
                        fresh,
                        loc,
                        from_cache=False,
                        stale=True,
                        stale_reason=f"部分分类（{failed_names}）暂不可用，稍后刷新将自动重试",
                        added_index=added_index,
                    )

                self.db.save_ps_plus_cache(loc, fresh)
                self._update_cover_index(loc, fresh)
                return self._enrich_with_library_and_guides(
                    fresh,
                    loc,
                    from_cache=False,
                    stale=False,
                    stale_reason="",
                    added_index=added_index,
                )
            except Exception as exc:
                if cached and isinstance(cached.get("payload"), dict):
                    self._update_cover_index(loc, cached["payload"])
                    added_index = self._get_added_dates_index(force_refresh=False)
                    return self._enrich_with_library_and_guides(
                        cached["payload"],
                        loc,
                        from_cache=True,
                        stale=True,
                        stale_reason=f"官方目录刷新暂不可用，已展示缓存数据（{exc}）",
                        added_index=added_index,
                    )
                raise SyncError(str(exc)) from exc

    def _find_image_url(self, concept_id: str, locale: str) -> str:
        # 1. Fast O(1) in-memory lookup (zero SQLite lock contention under concurrent image requests)
        with self._cover_index_lock:
            loc_map = self._cover_index.get(locale)
            if loc_map is not None:
                hit = loc_map.get(concept_id)
                if hit:
                    return hit
            for other_loc, other_map in self._cover_index.items():
                if other_loc != locale:
                    hit = other_map.get(concept_id)
                    if hit:
                        return hit

        # 2. Cold start fallback: load target locale first before scanning other locales
        primary = self.db.get_ps_plus_cache(locale)
        if primary:
            self._update_cover_index(locale, primary["payload"])
            with self._cover_index_lock:
                hit = (self._cover_index.get(locale) or {}).get(concept_id)
                if hit:
                    return hit

        for row in self.db.list_all_ps_plus_caches():
            rloc = row["locale"]
            if rloc == locale or rloc == PS_PLUS_ADDED_CACHE_KEY:
                continue
            self._update_cover_index(rloc, row["payload"])
            with self._cover_index_lock:
                hit = (self._cover_index.get(rloc) or {}).get(concept_id)
                if hit:
                    return hit
        return ""

    def get_languages_snapshot(self, locale: str | None = None) -> dict[str, Any]:
        loc = sanitize_ps_plus_locale(locale)
        cached = self.db.get_ps_plus_cache(loc)
        payload = cached["payload"] if (cached and isinstance(cached.get("payload"), dict)) else {}
        monthly = list(payload.get("monthly") or [])
        catalog = list(payload.get("catalog") or [])
        if self.lang_service is None:
            return {"locale": loc, "cached": 0, "total": len(catalog), "running": False, "languages": {}}
        return self.lang_service.get_ps_plus_languages_snapshot(loc, monthly, catalog)

    def sync_languages(
        self,
        locale: str | None = None,
        *,
        force: bool = False,
        blocking: bool = False,
    ) -> dict[str, Any]:
        loc = sanitize_ps_plus_locale(locale)
        cached = self.db.get_ps_plus_cache(loc)
        payload = cached["payload"] if (cached and isinstance(cached.get("payload"), dict)) else {}
        monthly = list(payload.get("monthly") or [])
        catalog = list(payload.get("catalog") or [])
        if self.lang_service is None:
            return {"locale": loc, "cached": 0, "total": len(catalog), "running": False, "started": False}
        return self.lang_service.sync_ps_plus_languages(
            loc, monthly, catalog, force=force, blocking=blocking
        )

    def get_cover(self, concept_id: str, locale: str | None = None) -> tuple[Path | None, str]:
        cid = (concept_id or "").strip()
        if not cid or not CONCEPT_ID_RE.match(cid):
            return None, ""
        loc = sanitize_ps_plus_locale(locale)
        image_url = self._find_image_url(cid, loc)
        if not image_url:
            return None, ""
        key = compute_cover_hash(f"psplus:{cid}", image_url)
        return self.cover_cache.get_by_url(key, image_url, max_width=PS_PLUS_COVER_MAX_WIDTH)
