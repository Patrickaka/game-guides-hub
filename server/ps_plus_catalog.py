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
from datetime import datetime, timedelta, timezone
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
PS_PLUS_CACHE_TTL_MS = 12 * 3600 * 1000  # 12 hours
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
    ) -> None:
        self.db = db
        self.cover_cache = cover_cache
        self.http_req = http_req
        self.guides_provider = guides_provider
        self._locale_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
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

    def _enrich_with_library_and_guides(
        self, payload: dict[str, Any], locale: str, from_cache: bool, stale: bool, stale_reason: str
    ) -> dict[str, Any]:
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

        # Genre counts across catalog
        genre_counts: dict[str, int] = {}
        extra_cnt = 0
        deluxe_cnt = 0
        ubisoft_cnt = 0
        owned_cnt = 0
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
            for code in g.get("genres") or []:
                genre_counts[code] = genre_counts.get(code, 0) + 1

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
            },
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
            return self._enrich_with_library_and_guides(
                cached["payload"], loc, from_cache=True, stale=False, stale_reason=""
            )

        lock = self._get_locale_lock(loc)
        with lock:
            # Double-check after acquiring per-locale lock
            if not force_refresh:
                cached2 = self.db.get_ps_plus_cache(loc)
                if cached2 and (now_ms() - int(cached2.get("fetchedAt") or 0)) < PS_PLUS_CACHE_TTL_MS:
                    self._update_cover_index(loc, cached2["payload"])
                    return self._enrich_with_library_and_guides(
                        cached2["payload"], loc, from_cache=True, stale=False, stale_reason=""
                    )
                cached = cached2 or cached

            try:
                fresh = self._fetch_remote_catalog(loc)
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
                        )
                    # Do NOT persist incomplete response for 12h when no full cache exists
                    self._update_cover_index(loc, fresh)
                    return self._enrich_with_library_and_guides(
                        fresh,
                        loc,
                        from_cache=False,
                        stale=True,
                        stale_reason=f"部分分类（{failed_names}）暂不可用，稍后刷新将自动重试",
                    )

                self.db.save_ps_plus_cache(loc, fresh)
                self._update_cover_index(loc, fresh)
                return self._enrich_with_library_and_guides(
                    fresh, loc, from_cache=False, stale=False, stale_reason=""
                )
            except Exception as exc:
                if cached and isinstance(cached.get("payload"), dict):
                    self._update_cover_index(loc, cached["payload"])
                    return self._enrich_with_library_and_guides(
                        cached["payload"],
                        loc,
                        from_cache=True,
                        stale=True,
                        stale_reason=f"官方目录刷新暂不可用，已展示缓存数据（{exc}）",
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
            if rloc == locale:
                continue
            self._update_cover_index(rloc, row["payload"])
            with self._cover_index_lock:
                hit = (self._cover_index.get(rloc) or {}).get(concept_id)
                if hit:
                    return hit
        return ""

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
