#!/usr/bin/env python3
"""
Multi-platform Game Library & Sync engine for Game Guides Hub.
Zero external dependencies (Python 3.13 standard library + SQLite).

Supports:
- Steam auto-sync via official Steam Web API (owned games, playtime, recent played, optional achievements).
- PS5 / PSN auto-sync via NPSSO -> OAuth access/refresh token + gamelist/v2 + trophy/v1 merge.
- Nintendo Switch / Switch 2 sync via Exophase public JSON relay (plus browser JSON paste fallback).
- Manual entry & editing for PS5, NS/NS2, and Steam (preserving manual edits across future auto-syncs).
- Background auto-sync scheduler with per-provider toggles and interval control.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable


PLATFORMS = ("steam", "ps5", "ns")
SOURCES = ("steam", "psn", "exophase", "manual")
OWNERSHIPS = ("digital", "physical", "subscription", "unknown")
STATUSES = ("playing", "backlog", "completed", "platinum", "dropped", "wishlist")

SAFE_LIB_ID_RE = re.compile(r"^[a-zA-Z0-9_.:-]{1,128}$")
SAFE_GUIDE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?$"
)

PSN_CLIENT_ID = "09515159-7237-4370-9b40-3806e67c0891"
PSN_BASIC_AUTH = "Basic MDk1MTUxNTktNzIzNy00MzcwLTliNDAtMzgwNmU2N2MwODkxOnVjUGprYTV0bnRCMktxc1A="
PSN_REDIRECT_URI = "com.scee.psxandroid.scecompcall://redirect"
PSN_SCOPE = "psn:mobile.v2.core psn:clientapp"
PSN_AUTHORIZE_URL = "https://ca.account.sony.com/api/authz/v3/oauth/authorize"
PSN_TOKEN_URL = "https://ca.account.sony.com/api/authz/v3/oauth/token"
PSN_GAMELIST_URL = "https://m.np.playstation.com/api/gamelist/v2/users/me/titles"
PSN_TROPHY_URL = "https://m.np.playstation.com/api/trophy/v1/users/me/trophyTitles"
PSN_TITLE_TROPHY_URL = "https://m.np.playstation.com/api/trophy/v1/users/me/titles/trophyTitles"
PSN_TROPHY_API_BASE = "https://m.np.playstation.com/api/trophy/v1"
AWARDS_CACHE_TTL_MS = 12 * 3600 * 1000  # 12 hours SQLite cache for game detail awards
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
KANA_OR_HANGUL_RE = re.compile(r"[\u3040-\u30ff\uac00-\ud7af]")


def needs_zh_title(title: str) -> bool:
    """True when a game title contains Japanese Kana / Korean Hangul or has no Chinese characters."""
    s = (title or "").strip()
    if not s:
        return False
    if KANA_OR_HANGUL_RE.search(s):
        return True
    return not CJK_RE.search(s)

STEAM_API_BASE = "https://api.steampowered.com"
STEAM_STORE_APPDETAILS_URL = "https://store.steampowered.com/api/appdetails"
EXOPHASE_PROFILE_BASE = "https://www.exophase.com/user"
EXOPHASE_API_BASE = "https://api.exophase.com/public/player"
COVER_MAX_BYTES = 10 * 1024 * 1024  # 10 MiB safety cap (handles 1080p lossless PNGs before cwebp resize)
COVER_MAX_WIDTH = 640
COVER_MISSING_TTL_SEC = 7 * 24 * 3600  # 7 days negative cache for delisted titles

STEAM_HASHED_COVER_RE = re.compile(r"/apps/\d+/[0-9a-f]{16,}/", re.IGNORECASE)
EXOPHASE_COVER_SIZE_RE = re.compile(
    r"^(https?://m\.exophase\.com/[^/]+/games/)(?:l|m|s|t)(/[^?#]+(?:\?.*)?)$",
    re.IGNORECASE,
)

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def now_ms() -> int:
    return int(time.time() * 1000)


def mask_secret(val: str) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}...{s[-4:]}"


def sanitize_http_url(url: str | None) -> str:
    if not isinstance(url, str):
        return ""
    cleaned = url.strip()
    if not cleaned:
        return ""
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return cleaned[:1024]


def compute_cover_hash(item_id: str, cover_url: str) -> str:
    if not item_id or not cover_url:
        return ""
    return hashlib.sha256(f"{item_id}|{cover_url}".encode("utf-8")).hexdigest()[:12]


def detect_image_format(data: bytes) -> tuple[str, str] | None:
    if len(data) < 12:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif", "image/gif"
    if data[4:8] == b"ftyp" and (b"avif" in data[8:24] or b"avis" in data[8:24]):
        return ".avif", "image/avif"
    return None


def probe_image_width(data: bytes, ext: str) -> int:
    """Best-effort pure-stdlib width parser so cwebp never upscales small icons."""
    try:
        if ext == ".png" and len(data) >= 24:
            return int(struct.unpack(">I", data[16:20])[0])
        if ext == ".jpg":
            pos = 2
            n = len(data)
            while pos + 9 < n:
                if data[pos] != 0xFF:
                    pos += 1
                    continue
                while pos < n and data[pos] == 0xFF:
                    pos += 1
                if pos >= n:
                    break
                marker = data[pos]
                pos += 1
                if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                    continue
                if pos + 2 > n:
                    break
                seg_len = struct.unpack(">H", data[pos : pos + 2])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    if pos + 7 <= n:
                        return int(struct.unpack(">H", data[pos + 5 : pos + 7])[0])
                    break
                if seg_len < 2:
                    break
                pos += seg_len
        if ext == ".webp" and len(data) >= 30:
            chunk = data[12:16]
            if chunk == b"VP8X" and len(data) >= 30:
                return int.from_bytes(data[24:27], "little") + 1
            if chunk == b"VP8 " and len(data) >= 30:
                return int(struct.unpack("<H", data[26:28])[0] & 0x3FFF)
            if chunk == b"VP8L" and len(data) >= 25:
                bits = struct.unpack("<I", data[21:25])[0]
                return int((bits & 0x3FFF) + 1)
    except Exception:
        return 0
    return 0


def is_safe_public_url(url: str) -> bool:
    """Blocks loopback/private/link-local targets (e.g. cloud metadata IPs) when fetching remote covers."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower().strip(".")
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        return False
    try:
        ip = ipaddress.ip_address(host)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved)
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        if not infos:
            return False
        for info in infos:
            addr = info[4][0]
            ip = ipaddress.ip_address(addr)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                return False
        return True
    except OSError:
        return False


def normalize_title(title: str) -> str:
    s = (title or "").lower()
    s = re.sub(r"[™®©]", "", s)
    s = re.sub(r"\b(ps5|ps4|playstation\s*5|playstation\s*4|nintendo\s*switch\s*2?|switch\s*2?)\b", " ", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+", "", s)
    return s


def parse_iso8601_duration_minutes(duration: str | None) -> int:
    if not isinstance(duration, str) or not duration.strip():
        return 0
    m = ISO_DURATION_RE.match(duration.strip())
    if not m:
        return 0
    days = int(m.group("days") or 0)
    hours = int(m.group("hours") or 0)
    minutes = int(m.group("minutes") or 0)
    seconds = float(m.group("seconds") or 0.0)
    total_sec = days * 86400 + hours * 3600 + minutes * 60 + seconds
    return int(round(total_sec / 60.0))


def parse_timestamp_ms(val: Any) -> int:
    if val is None or val == "":
        return 0
    if isinstance(val, (int, float)):
        num = int(val)
        if num <= 0:
            return 0
        # Heuristic: < 10^11 is Unix seconds; otherwise milliseconds
        return num * 1000 if num < 100_000_000_000 else num
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return 0
        if s.isdigit():
            return parse_timestamp_ms(int(s))
        try:
            iso = s[:-1] + "+00:00" if s.endswith("Z") else s
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return int(dt.timestamp() * 1000)
        except ValueError:
            return 0
    return 0


def parse_exophase_playtime_minutes(entry: dict[str, Any]) -> int:
    """Parse Exophase playtime from playtimeUnits, numeric playtime, or string durations."""
    units = entry.get("playtimeUnits")
    if isinstance(units, dict):
        try:
            h = float(units.get("hours") or 0)
            m = float(units.get("minutes") or 0)
            d = float(units.get("days") or 0)
            total = int(round(d * 1440 + h * 60 + m))
            if total > 0:
                return total
        except (TypeError, ValueError):
            pass

    for key in ("playtime_minutes", "minutes_played", "playtimeMinutes"):
        if entry.get(key) is not None:
            try:
                v = int(round(float(entry[key])))
                if v > 0:
                    return v
            except (TypeError, ValueError):
                pass

    for key in ("playtime", "hours_played", "playtimeHours"):
        raw = entry.get(key)
        if raw is None or raw == "":
            continue
        if isinstance(raw, (int, float)):
            val = float(raw)
            if val <= 0:
                continue
            # Exophase API `playtime` is typically decimal hours (e.g. 42.5)
            return int(round(val * 60))
        if isinstance(raw, str):
            s = raw.strip().lower()
            if not s or s in ("0", "0h", "0m", "n/a", "-"):
                continue
            hm = re.search(r"(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours|小时)", s)
            mm = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes|分钟)", s)
            if hm or mm:
                hours = float(hm.group(1)) if hm else 0.0
                mins = float(mm.group(1)) if mm else 0.0
                return int(round(hours * 60 + mins))
            try:
                return int(round(float(s) * 60))
            except ValueError:
                pass
    return 0


class SyncError(RuntimeError):
    """User-facing platform sync error."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def default_http_request(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 20.0,
    follow_redirects: bool = True,
) -> tuple[int, dict[str, str], bytes]:
    req_headers = {"User-Agent": DEFAULT_UA}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method.upper())
    opener = (
        urllib.request.build_opener()
        if follow_redirects
        else urllib.request.build_opener(_NoRedirectHandler())
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", resp.getcode())
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return int(status), resp_headers, resp.read()
    except urllib.error.HTTPError as e:
        resp_headers = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
        try:
            data = e.read()
        except Exception:
            data = b""
        return int(e.code), resp_headers, data
    except urllib.error.URLError as e:
        raise SyncError(f"网络请求失败：{e.reason}") from e
    except TimeoutError as e:
        raise SyncError("网络请求超时，请稍后重试。") from e


HttpCallable = Callable[
    [str, str, dict[str, str] | None, bytes | None, float, bool],
    tuple[int, dict[str, str], bytes],
]


AI_PROVIDERS = ("gemini", "openai")
AI_PROVIDER_DEFAULT_MODELS: dict[str, str] = {
    "gemini": "gemini-3.8-flash",
    "openai": "gpt-4o-mini",
}


def default_ai_provider_profile(provider: str) -> dict[str, str]:
    p = "openai" if provider == "openai" else "gemini"
    return {
        "api_key": "",
        "base_url": "",
        "model": AI_PROVIDER_DEFAULT_MODELS[p],
    }


def default_library_config() -> dict[str, Any]:
    return {
        "steam": {
            "enabled": False,
            "auto_sync": True,
            "api_key": "",
            "steam_id": "",
            "sync_achievements": True,
            "achievement_limit": 20,
        },
        "ps5": {
            "enabled": False,
            "auto_sync": True,
            "npsso": "",
            "access_token": "",
            "access_token_expires_at": 0,
            "refresh_token": "",
            "refresh_token_expires_at": 0,
            "include_ps4": True,
        },
        "ns": {
            "enabled": False,
            "auto_sync": False,
            "exophase_username": "",
            "exophase_player_id": "",
        },
        "auto_sync": {
            "enabled": True,
            "interval_hours": 6,
        },
        "ai_match": {
            "enabled": False,
            "auto_on_sync": True,
            "auto_translate": True,
            "provider": "gemini",
            "api_key": "",
            "base_url": "",
            "model": AI_PROVIDER_DEFAULT_MODELS["gemini"],
            "profiles": {
                "gemini": default_ai_provider_profile("gemini"),
                "openai": default_ai_provider_profile("openai"),
            },
        },
        "updated_at": 0,
    }


class LibraryConfigStore:
    """Stores platform sync credentials in data_dir/library_config.json (0600, never in Git)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] | None = None

    @staticmethod
    def _normalize_ai_section(raw_ai: Any) -> dict[str, Any]:
        base_ai = default_library_config()["ai_match"]
        if not isinstance(raw_ai, dict):
            return base_ai
        if isinstance(raw_ai.get("enabled"), bool):
            base_ai["enabled"] = raw_ai["enabled"]
        if isinstance(raw_ai.get("auto_on_sync"), bool):
            base_ai["auto_on_sync"] = raw_ai["auto_on_sync"]
        if isinstance(raw_ai.get("auto_translate"), bool):
            base_ai["auto_translate"] = raw_ai["auto_translate"]
        raw_prov = str(raw_ai.get("provider") or "gemini").strip().lower()
        active_prov = raw_prov if raw_prov in AI_PROVIDERS else "gemini"
        base_ai["provider"] = active_prov

        if isinstance(raw_ai.get("tts_model"), str) and raw_ai["tts_model"].strip():
            base_ai["tts_model"] = raw_ai["tts_model"].strip()[:100]

        profiles = base_ai["profiles"]
        raw_profiles = raw_ai.get("profiles")
        has_active_profile = isinstance(raw_profiles, dict) and isinstance(raw_profiles.get(active_prov), dict)
        if isinstance(raw_profiles, dict):
            for p in AI_PROVIDERS:
                rp = raw_profiles.get(p)
                if not isinstance(rp, dict):
                    continue
                if isinstance(rp.get("api_key"), str):
                    profiles[p]["api_key"] = rp["api_key"].strip()
                if isinstance(rp.get("base_url"), str):
                    bu = rp["base_url"].strip()
                    profiles[p]["base_url"] = sanitize_http_url(bu) if bu else ""
                if isinstance(rp.get("model"), str) and rp["model"].strip():
                    profiles[p]["model"] = rp["model"].strip()[:100]
        if not has_active_profile:
            # Smooth migration from legacy flat ai_match config: bind legacy fields strictly to active_prov
            target = profiles[active_prov]
            if isinstance(raw_ai.get("api_key"), str):
                target["api_key"] = raw_ai["api_key"].strip()
            if isinstance(raw_ai.get("base_url"), str):
                bu = raw_ai["base_url"].strip()
                target["base_url"] = sanitize_http_url(bu) if bu else ""
            if isinstance(raw_ai.get("model"), str) and raw_ai["model"].strip():
                target["model"] = raw_ai["model"].strip()[:100]

        active_prof = profiles[active_prov]
        base_ai["api_key"] = active_prof["api_key"]
        base_ai["base_url"] = active_prof["base_url"]
        base_ai["model"] = active_prof["model"]
        return base_ai

    def _merge_defaults(self, raw: dict[str, Any]) -> dict[str, Any]:
        base = default_library_config()
        if not isinstance(raw, dict):
            return base
        for section in ("steam", "ps5", "ns", "auto_sync"):
            if isinstance(raw.get(section), dict):
                base[section].update(raw[section])
        if isinstance(raw.get("ai_match"), dict):
            base["ai_match"] = self._normalize_ai_section(raw["ai_match"])
        if isinstance(raw.get("updated_at"), (int, float)):
            base["updated_at"] = int(raw["updated_at"])
        return base

    def load(self) -> dict[str, Any]:
        with self._lock:
            if self._data is not None:
                return json.loads(json.dumps(self._data))
            if self.path.is_file():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                except Exception:
                    raw = {}
                self._data = self._merge_defaults(raw)
            else:
                self._data = default_library_config()
            return json.loads(json.dumps(self._data))

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        merged = self._merge_defaults(data)
        merged["updated_at"] = now_ms()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        with self._lock:
            self._data = merged
            return json.loads(json.dumps(merged))

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        cfg = self.load()

        if isinstance(patch.get("steam"), dict):
            sp = patch["steam"]
            st = cfg["steam"]
            if isinstance(sp.get("enabled"), bool):
                st["enabled"] = sp["enabled"]
            if isinstance(sp.get("autoSync"), bool):
                st["auto_sync"] = sp["autoSync"]
            elif isinstance(sp.get("auto_sync"), bool):
                st["auto_sync"] = sp["auto_sync"]
            if sp.get("clearApiKey"):
                st["api_key"] = ""
            elif isinstance(sp.get("apiKey"), str) and sp["apiKey"].strip():
                st["api_key"] = sp["apiKey"].strip()
            if isinstance(sp.get("steamId"), str):
                st["steam_id"] = sp["steamId"].strip()
            if isinstance(sp.get("syncAchievements"), bool):
                st["sync_achievements"] = sp["syncAchievements"]
            if isinstance(sp.get("achievementLimit"), (int, float)):
                st["achievement_limit"] = max(0, min(100, int(sp["achievementLimit"])))
            # Auto-enable if both credentials are populated and enabled wasn't explicitly set False
            if "enabled" not in sp and st["api_key"] and st["steam_id"]:
                st["enabled"] = True

        if isinstance(patch.get("ps5"), dict):
            pp = patch["ps5"]
            ps = cfg["ps5"]
            if isinstance(pp.get("enabled"), bool):
                ps["enabled"] = pp["enabled"]
            if isinstance(pp.get("autoSync"), bool):
                ps["auto_sync"] = pp["autoSync"]
            elif isinstance(pp.get("auto_sync"), bool):
                ps["auto_sync"] = pp["auto_sync"]
            if pp.get("clearNpsso"):
                ps["npsso"] = ""
                ps["access_token"] = ""
                ps["access_token_expires_at"] = 0
                ps["refresh_token"] = ""
                ps["refresh_token_expires_at"] = 0
            elif isinstance(pp.get("npsso"), str) and pp["npsso"].strip():
                new_npsso = pp["npsso"].strip()
                if new_npsso != ps.get("npsso"):
                    ps["npsso"] = new_npsso
                    # New NPSSO invalidates old OAuth tokens
                    ps["access_token"] = ""
                    ps["access_token_expires_at"] = 0
                    ps["refresh_token"] = ""
                    ps["refresh_token_expires_at"] = 0
            if isinstance(pp.get("includePs4"), bool):
                ps["include_ps4"] = pp["includePs4"]
            if "enabled" not in pp and (ps["npsso"] or ps["refresh_token"]):
                ps["enabled"] = True

        if isinstance(patch.get("ns"), dict):
            np_ = patch["ns"]
            ns = cfg["ns"]
            if isinstance(np_.get("enabled"), bool):
                ns["enabled"] = np_.get("enabled")
            if isinstance(np_.get("autoSync"), bool):
                ns["auto_sync"] = np_["autoSync"]
            elif isinstance(np_.get("auto_sync"), bool):
                ns["auto_sync"] = np_["auto_sync"]
            if isinstance(np_.get("exophaseUsername"), str):
                uname = extract_exophase_username(np_["exophaseUsername"])
                if uname != ns.get("exophase_username") and not np_.get("exophasePlayerId"):
                    # Username changed: clear cached player_id so it re-resolves
                    ns["exophase_player_id"] = ""
                ns["exophase_username"] = uname
            if isinstance(np_.get("exophasePlayerId"), str):
                pid = re.sub(r"\D+", "", np_["exophasePlayerId"].strip())
                ns["exophase_player_id"] = pid
            if "enabled" not in np_ and (ns["exophase_username"] or ns["exophase_player_id"]):
                ns["enabled"] = True

        if isinstance(patch.get("autoSync"), dict):
            ap = patch["autoSync"]
            if isinstance(ap.get("enabled"), bool):
                cfg["auto_sync"]["enabled"] = ap["enabled"]
            if isinstance(ap.get("intervalHours"), (int, float)):
                cfg["auto_sync"]["interval_hours"] = max(1, min(168, int(ap["intervalHours"])))

        if isinstance(patch.get("aiMatch"), dict):
            am = patch["aiMatch"]
            ai = cfg["ai_match"]
            profiles = ai.setdefault(
                "profiles",
                {p: default_ai_provider_profile(p) for p in AI_PROVIDERS},
            )
            if isinstance(am.get("enabled"), bool):
                ai["enabled"] = am["enabled"]
            if isinstance(am.get("autoOnSync"), bool):
                ai["auto_on_sync"] = am["autoOnSync"]
            if isinstance(am.get("autoTranslate"), bool):
                ai["auto_translate"] = am["autoTranslate"]
            if isinstance(am.get("provider"), str):
                prov = am["provider"].strip().lower()
                if prov in AI_PROVIDERS:
                    ai["provider"] = prov
            active_prov = ai["provider"] if ai.get("provider") in AI_PROVIDERS else "gemini"
            ai["provider"] = active_prov

            def _apply_profile_patch(prof_key: str, pdata: dict[str, Any]) -> None:
                prof = profiles.setdefault(prof_key, default_ai_provider_profile(prof_key))
                if pdata.get("clearApiKey"):
                    prof["api_key"] = ""
                elif isinstance(pdata.get("apiKey"), str) and pdata["apiKey"].strip():
                    prof["api_key"] = pdata["apiKey"].strip()
                if isinstance(pdata.get("baseUrl"), str):
                    bu = pdata["baseUrl"].strip()
                    prof["base_url"] = sanitize_http_url(bu) if bu else ""
                if isinstance(pdata.get("model"), str):
                    m = pdata["model"].strip()[:100]
                    prof["model"] = m or AI_PROVIDER_DEFAULT_MODELS[prof_key]

            if isinstance(am.get("profiles"), dict):
                for p in AI_PROVIDERS:
                    pdata = am["profiles"].get(p)
                    if isinstance(pdata, dict):
                        _apply_profile_patch(p, pdata)
            else:
                # Backward-compatible flat patch targets only the active provider's profile
                _apply_profile_patch(active_prov, am)

            active_prof = profiles.setdefault(active_prov, default_ai_provider_profile(active_prov))
            ai["api_key"] = active_prof["api_key"]
            ai["base_url"] = active_prof["base_url"]
            ai["model"] = active_prof["model"]
            if "enabled" not in am and ai["api_key"]:
                ai["enabled"] = True

        return self.save(cfg)

    def public_summary(self) -> dict[str, Any]:
        """Returns masked, client-safe view of config (never raw keys or tokens)."""
        cfg = self.load()
        st = cfg["steam"]
        ps = cfg["ps5"]
        ns = cfg["ns"]
        au = cfg["auto_sync"]
        ai = cfg["ai_match"]
        active_prov = ai.get("provider") if ai.get("provider") in AI_PROVIDERS else "gemini"
        raw_profiles = ai.get("profiles") if isinstance(ai.get("profiles"), dict) else {}
        pub_profiles: dict[str, dict[str, Any]] = {}
        for p in AI_PROVIDERS:
            prof = raw_profiles.get(p) if isinstance(raw_profiles.get(p), dict) else default_ai_provider_profile(p)
            pkey = prof.get("api_key", "")
            pub_profiles[p] = {
                "configured": bool(pkey),
                "hasApiKey": bool(pkey),
                "apiKeyMasked": mask_secret(pkey),
                "baseUrl": prof.get("base_url", ""),
                "model": prof.get("model") or AI_PROVIDER_DEFAULT_MODELS[p],
            }
        return {
            "steam": {
                "enabled": bool(st.get("enabled")),
                "autoSync": bool(st.get("auto_sync", True)),
                "configured": bool(st.get("api_key") and st.get("steam_id")),
                "hasApiKey": bool(st.get("api_key")),
                "apiKeyMasked": mask_secret(st.get("api_key", "")),
                "steamId": st.get("steam_id", ""),
                "syncAchievements": bool(st.get("sync_achievements", True)),
                "achievementLimit": int(st.get("achievement_limit", 20)),
            },
            "ps5": {
                "enabled": bool(ps.get("enabled")),
                "autoSync": bool(ps.get("auto_sync", True)),
                "configured": bool(ps.get("npsso") or ps.get("refresh_token")),
                "hasNpsso": bool(ps.get("npsso")),
                "npssoMasked": mask_secret(ps.get("npsso", "")),
                "hasRefreshToken": bool(ps.get("refresh_token")),
                "refreshTokenExpiresAt": int(ps.get("refresh_token_expires_at") or 0),
                "includePs4": bool(ps.get("include_ps4", True)),
            },
            "ns": {
                "enabled": bool(ns.get("enabled")),
                "autoSync": bool(ns.get("auto_sync", False)),
                "configured": bool(ns.get("exophase_username") or ns.get("exophase_player_id")),
                "exophaseUsername": ns.get("exophase_username", ""),
                "exophasePlayerId": ns.get("exophase_player_id", ""),
            },
            "autoSync": {
                "enabled": bool(au.get("enabled", True)),
                "intervalHours": int(au.get("interval_hours", 6)),
            },
            "aiMatch": {
                "enabled": bool(ai.get("enabled", False)),
                "autoOnSync": bool(ai.get("auto_on_sync", True)),
                "autoTranslate": bool(ai.get("auto_translate", True)),
                "configured": bool(ai.get("api_key")),
                "provider": active_prov,
                "hasApiKey": bool(ai.get("api_key")),
                "apiKeyMasked": mask_secret(ai.get("api_key", "")),
                "baseUrl": ai.get("base_url", ""),
                "model": ai.get("model") or AI_PROVIDER_DEFAULT_MODELS[active_prov],
                "profiles": pub_profiles,
            },
            "updatedAt": int(cfg.get("updated_at") or 0),
        }


def extract_exophase_username(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    m = re.search(r"exophase\.com/(?:[a-z0-9_-]+/)?user/([^/?#]+)", s, re.IGNORECASE)
    if m:
        return urllib.parse.unquote(m.group(1)).strip()
    return s.strip("/")


def extract_steam_vanity(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    m_id = re.search(r"steamcommunity\.com/profiles/(\d{17})", s, re.IGNORECASE)
    if m_id:
        return m_id.group(1)
    m_vanity = re.search(r"steamcommunity\.com/id/([^/?#]+)", s, re.IGNORECASE)
    if m_vanity:
        return urllib.parse.unquote(m_vanity.group(1)).strip()
    return s.strip("/")


class LibraryDB:
    """SQLite persistence for library_games & library_sync_state (shares progress.db)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS library_games (
                    id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    source TEXT NOT NULL,
                    external_id TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    sub_platform TEXT NOT NULL DEFAULT '',
                    ownership TEXT NOT NULL DEFAULT 'digital',
                    status TEXT NOT NULL DEFAULT 'backlog',
                    playtime_minutes INTEGER NOT NULL DEFAULT 0,
                    last_played_at INTEGER NOT NULL DEFAULT 0,
                    cover_url TEXT NOT NULL DEFAULT '',
                    achievements_earned INTEGER,
                    achievements_total INTEGER,
                    trophy_progress INTEGER,
                    trophies_json TEXT NOT NULL DEFAULT '',
                    guide_id TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    manual_overrides TEXT NOT NULL DEFAULT '{}',
                    hidden INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    synced_at INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_library_platform
                    ON library_games (platform, hidden);
                CREATE INDEX IF NOT EXISTS idx_library_source_ext
                    ON library_games (source, external_id);
                CREATE INDEX IF NOT EXISTS idx_library_last_played
                    ON library_games (last_played_at DESC);

                CREATE TABLE IF NOT EXISTS library_sync_state (
                    provider TEXT PRIMARY KEY,
                    last_sync_at INTEGER NOT NULL DEFAULT 0,
                    last_success_at INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'idle',
                    message TEXT NOT NULL DEFAULT '',
                    synced_count INTEGER NOT NULL DEFAULT 0,
                    added_count INTEGER NOT NULL DEFAULT 0,
                    updated_count INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS psn_title_trophy_map (
                    title_id TEXT PRIMARY KEY,
                    np_comm_id TEXT NOT NULL DEFAULT '',
                    updated_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS library_game_awards (
                    game_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    fetched_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS library_game_dossier (
                    game_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    fetched_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ps_plus_catalog_cache (
                    locale TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    fetched_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ps_store_language_cache (
                    locale TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    concept_id TEXT NOT NULL DEFAULT '',
                    title_id TEXT NOT NULL DEFAULT '',
                    screen_json TEXT NOT NULL DEFAULT '[]',
                    spoken_json TEXT NOT NULL DEFAULT '[]',
                    source TEXT NOT NULL DEFAULT '',
                    fetched_at INTEGER NOT NULL,
                    PRIMARY KEY (locale, product_id)
                );
                CREATE INDEX IF NOT EXISTS idx_ps_lang_locale_title
                    ON ps_store_language_cache (locale, title_id);
                CREATE INDEX IF NOT EXISTS idx_ps_lang_title
                    ON ps_store_language_cache (title_id);
                CREATE INDEX IF NOT EXISTS idx_ps_lang_locale_concept
                    ON ps_store_language_cache (locale, concept_id);

                CREATE TABLE IF NOT EXISTS library_game_languages (
                    game_id TEXT NOT NULL,
                    locale TEXT NOT NULL,
                    product_id TEXT NOT NULL DEFAULT '',
                    concept_id TEXT NOT NULL DEFAULT '',
                    title_id TEXT NOT NULL DEFAULT '',
                    screen_json TEXT NOT NULL DEFAULT '[]',
                    spoken_json TEXT NOT NULL DEFAULT '[]',
                    source TEXT NOT NULL DEFAULT '',
                    fetched_at INTEGER NOT NULL,
                    PRIMARY KEY (game_id, locale)
                );
                CREATE INDEX IF NOT EXISTS idx_lib_game_lang_locale
                    ON library_game_languages (locale);
                """
            )
            # Safe additive column migrations for existing DBs
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(library_games)").fetchall()}
            if "alt_title" not in cols:
                conn.execute("ALTER TABLE library_games ADD COLUMN alt_title TEXT NOT NULL DEFAULT ''")
            if "powerpyx_url" not in cols:
                conn.execute("ALTER TABLE library_games ADD COLUMN powerpyx_url TEXT NOT NULL DEFAULT ''")
            if "psn_concept_id" not in cols:
                conn.execute("ALTER TABLE library_games ADD COLUMN psn_concept_id TEXT NOT NULL DEFAULT ''")
            if "psn_product_id" not in cols:
                conn.execute("ALTER TABLE library_games ADD COLUMN psn_product_id TEXT NOT NULL DEFAULT ''")
            for provider in PLATFORMS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO library_sync_state (provider)
                    VALUES (?)
                    """,
                    (provider,),
                )

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        trophies = None
        if row["trophies_json"]:
            try:
                trophies = json.loads(row["trophies_json"])
            except Exception:
                trophies = None
        overrides: dict[str, bool] = {}
        if row["manual_overrides"]:
            try:
                parsed = json.loads(row["manual_overrides"])
                if isinstance(parsed, dict):
                    overrides = {str(k): bool(v) for k, v in parsed.items() if v}
            except Exception:
                overrides = {}
        cover_url = row["cover_url"] or ""
        cover_hash = compute_cover_hash(row["id"], cover_url) if cover_url else ""
        cover_proxy_url = (
            f"/library-covers/{urllib.parse.quote(row['id'], safe='')}?v={cover_hash}"
            if cover_hash
            else ""
        )
        return {
            "id": row["id"],
            "platform": row["platform"],
            "source": row["source"],
            "externalId": row["external_id"],
            "title": row["title"],
            "altTitle": row["alt_title"] if "alt_title" in row.keys() else "",
            "powerpyxUrl": row["powerpyx_url"] if "powerpyx_url" in row.keys() else "",
            "psnConceptId": row["psn_concept_id"] if "psn_concept_id" in row.keys() else "",
            "psnProductId": row["psn_product_id"] if "psn_product_id" in row.keys() else "",
            "subPlatform": row["sub_platform"],
            "ownership": row["ownership"],
            "status": row["status"],
            "playtimeMinutes": int(row["playtime_minutes"] or 0),
            "lastPlayedAt": int(row["last_played_at"] or 0),
            "coverUrl": cover_url,
            "coverHash": cover_hash,
            "coverProxyUrl": cover_proxy_url,
            "achievementsEarned": row["achievements_earned"],
            "achievementsTotal": row["achievements_total"],
            "trophyProgress": row["trophy_progress"],
            "trophies": trophies,
            "guideId": row["guide_id"] or "",
            "notes": row["notes"] or "",
            "manualOverrides": overrides,
            "hidden": bool(row["hidden"]),
            "createdAt": int(row["created_at"] or 0),
            "updatedAt": int(row["updated_at"] or 0),
            "syncedAt": int(row["synced_at"] or 0),
        }

    def list_games(self, include_hidden: bool = True) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            sql = "SELECT * FROM library_games"
            if not include_hidden:
                sql += " WHERE hidden = 0"
            sql += " ORDER BY last_played_at DESC, playtime_minutes DESC, updated_at DESC"
            rows = conn.execute(sql).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def get_game(self, item_id: str) -> dict[str, Any] | None:
        if not isinstance(item_id, str) or not SAFE_LIB_ID_RE.match(item_id):
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM library_games WHERE id = ?", (item_id,)).fetchone()
            return self._row_to_dict(row) if row else None

    def get_platform_cover_map(self, platform: str) -> dict[str, str]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, cover_url FROM library_games WHERE platform = ?",
                (platform,),
            ).fetchall()
            return {r["id"]: (r["cover_url"] or "") for r in rows}

    def update_cover_url(self, item_id: str, cover_url: str) -> None:
        """Updates synced cover_url without marking manual_overrides (e.g. Steam 404 self-heal)."""
        if not isinstance(item_id, str) or not SAFE_LIB_ID_RE.match(item_id):
            return
        cleaned = sanitize_http_url(cover_url)
        if not cleaned:
            return
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT manual_overrides FROM library_games WHERE id = ?", (item_id,)
            ).fetchone()
            if not row:
                return
            try:
                overrides = json.loads(row["manual_overrides"] or "{}")
            except Exception:
                overrides = {}
            if isinstance(overrides, dict) and overrides.get("cover_url"):
                return
            conn.execute(
                "UPDATE library_games SET cover_url = ?, updated_at = ? WHERE id = ?",
                (cleaned, now_ms(), item_id),
            )

    def get_psn_title_map(self, empty_ttl_ms: int = 30 * 24 * 3600 * 1000) -> dict[str, str]:
        """Returns cached PSN titleId -> npCommunicationId mapping."""
        cutoff = now_ms() - empty_ttl_ms
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT title_id, np_comm_id, updated_at FROM psn_title_trophy_map"
            ).fetchall()
            out: dict[str, str] = {}
            for r in rows:
                np_id = r["np_comm_id"] or ""
                if np_id or int(r["updated_at"] or 0) >= cutoff:
                    out[r["title_id"]] = np_id
            return out

    def save_psn_title_map(self, mapping: dict[str, str]) -> None:
        if not mapping:
            return
        ts = now_ms()
        with self._lock, self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO psn_title_trophy_map (title_id, np_comm_id, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(title_id) DO UPDATE SET
                    np_comm_id = excluded.np_comm_id,
                    updated_at = excluded.updated_at
                """,
                [(tid, np_id or "", ts) for tid, np_id in mapping.items() if tid],
            )

    def get_ps_plus_cache(self, locale: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT locale, payload_json, fetched_at FROM ps_plus_catalog_cache WHERE locale = ?",
                (locale,),
            ).fetchone()
            if not row:
                return None
            try:
                payload = json.loads(row["payload_json"])
                if not isinstance(payload, dict):
                    return None
            except Exception:
                return None
            return {
                "locale": row["locale"],
                "payload": payload,
                "fetchedAt": int(row["fetched_at"] or 0),
            }

    def save_ps_plus_cache(self, locale: str, payload: dict[str, Any]) -> None:
        ts = int(payload.get("fetchedAt") or now_ms())
        raw = json.dumps(payload, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ps_plus_catalog_cache (locale, payload_json, fetched_at)
                VALUES (?, ?, ?)
                ON CONFLICT(locale) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    fetched_at = excluded.fetched_at
                """,
                (locale, raw, ts),
            )

    def list_all_ps_plus_caches(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT locale, payload_json, fetched_at FROM ps_plus_catalog_cache ORDER BY fetched_at DESC"
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                try:
                    payload = json.loads(r["payload_json"])
                    if isinstance(payload, dict):
                        out.append(
                            {
                                "locale": r["locale"],
                                "payload": payload,
                                "fetchedAt": int(r["fetched_at"] or 0),
                            }
                        )
                except Exception:
                    continue
            return out

    @staticmethod
    def _decode_lang_row(row: sqlite3.Row) -> dict[str, Any]:
        try:
            screen = json.loads(row["screen_json"] or "[]")
            if not isinstance(screen, list):
                screen = []
        except Exception:
            screen = []
        try:
            spoken = json.loads(row["spoken_json"] or "[]")
            if not isinstance(spoken, list):
                spoken = []
        except Exception:
            spoken = []
        return {
            "locale": row["locale"],
            "productId": row["product_id"] or "",
            "conceptId": row["concept_id"] or "",
            "titleId": row["title_id"] or "",
            "screen": screen,
            "spoken": spoken,
            "source": row["source"] or "",
            "fetchedAt": int(row["fetched_at"] or 0),
        }

    def get_ps_store_languages_by_locale(
        self, locale: str
    ) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        """Returns (by_product_id, by_concept_id) cached store languages for a locale."""
        by_pid: dict[str, dict[str, Any]] = {}
        by_cid: dict[str, dict[str, Any]] = {}
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT locale, product_id, concept_id, title_id, screen_json, spoken_json, source, fetched_at
                FROM ps_store_language_cache
                WHERE locale = ?
                ORDER BY CASE WHEN screen_json != '[]' OR spoken_json != '[]' THEN 0 ELSE 1 END, fetched_at DESC
                """,
                (locale,),
            ).fetchall()
            for r in rows:
                item = self._decode_lang_row(r)
                pid = item["productId"]
                cid = item["conceptId"]
                if pid and pid not in by_pid:
                    by_pid[pid] = item
                if cid and cid not in by_cid:
                    by_cid[cid] = item
        return by_pid, by_cid

    def get_ps_store_languages_by_title_ids(
        self, title_ids: list[str], preferred_locale: str
    ) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        """Returns (matching_preferred_locale_by_tid, any_locale_by_tid) for exact titleId reuse."""
        clean_tids = sorted({str(t).strip().upper() for t in title_ids if t})
        if not clean_tids:
            return {}, {}
        by_local: dict[str, dict[str, Any]] = {}
        by_any: dict[str, dict[str, Any]] = {}
        with self._lock, self._connect() as conn:
            for start in range(0, len(clean_tids), 200):
                chunk = clean_tids[start : start + 200]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"""
                    SELECT locale, product_id, concept_id, title_id, screen_json, spoken_json, source, fetched_at
                    FROM ps_store_language_cache
                    WHERE title_id IN ({placeholders})
                    ORDER BY CASE WHEN screen_json != '[]' OR spoken_json != '[]' THEN 0 ELSE 1 END, fetched_at DESC
                    """,
                    chunk,
                ).fetchall()
                for r in rows:
                    item = self._decode_lang_row(r)
                    tid = item["titleId"].upper()
                    if not tid:
                        continue
                    if item["locale"] == preferred_locale and tid not in by_local:
                        by_local[tid] = item
                    if tid not in by_any:
                        by_any[tid] = item
        return by_local, by_any

    def upsert_ps_store_languages(self, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        ts = now_ms()
        params = []
        for r in rows:
            loc = str(r.get("locale") or "").strip()
            pid = str(r.get("productId") or "").strip()
            if not loc or not pid:
                continue
            params.append(
                (
                    loc,
                    pid,
                    str(r.get("conceptId") or "").strip(),
                    str(r.get("titleId") or "").strip().upper(),
                    json.dumps(r.get("screen") or [], ensure_ascii=False),
                    json.dumps(r.get("spoken") or [], ensure_ascii=False),
                    str(r.get("source") or "").strip()[:32],
                    int(r.get("fetchedAt") or ts),
                )
            )
        if not params:
            return
        with self._lock, self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO ps_store_language_cache (
                    locale, product_id, concept_id, title_id, screen_json, spoken_json, source, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(locale, product_id) DO UPDATE SET
                    concept_id = CASE WHEN excluded.concept_id != '' THEN excluded.concept_id ELSE ps_store_language_cache.concept_id END,
                    title_id = CASE WHEN excluded.title_id != '' THEN excluded.title_id ELSE ps_store_language_cache.title_id END,
                    screen_json = CASE
                        WHEN excluded.screen_json = '[]' AND excluded.spoken_json = '[]'
                             AND (ps_store_language_cache.screen_json != '[]' OR ps_store_language_cache.spoken_json != '[]')
                        THEN ps_store_language_cache.screen_json
                        ELSE excluded.screen_json
                    END,
                    spoken_json = CASE
                        WHEN excluded.screen_json = '[]' AND excluded.spoken_json = '[]'
                             AND (ps_store_language_cache.screen_json != '[]' OR ps_store_language_cache.spoken_json != '[]')
                        THEN ps_store_language_cache.spoken_json
                        ELSE excluded.spoken_json
                    END,
                    source = CASE
                        WHEN excluded.screen_json = '[]' AND excluded.spoken_json = '[]'
                             AND (ps_store_language_cache.screen_json != '[]' OR ps_store_language_cache.spoken_json != '[]')
                        THEN ps_store_language_cache.source
                        ELSE excluded.source
                    END,
                    fetched_at = CASE
                        WHEN excluded.screen_json = '[]' AND excluded.spoken_json = '[]'
                             AND (ps_store_language_cache.screen_json != '[]' OR ps_store_language_cache.spoken_json != '[]')
                        THEN ps_store_language_cache.fetched_at
                        ELSE excluded.fetched_at
                    END
                """,
                params,
            )

    def get_library_game_languages(self, locale: str) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT game_id, locale, product_id, concept_id, title_id, screen_json, spoken_json, source, fetched_at
                FROM library_game_languages
                WHERE locale = ?
                """,
                (locale,),
            ).fetchall()
            for r in rows:
                item = self._decode_lang_row(r)
                out[str(r["game_id"])] = item
        return out

    def upsert_library_game_languages(self, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        ts = now_ms()
        params = []
        for r in rows:
            gid = str(r.get("gameId") or "").strip()
            loc = str(r.get("locale") or "").strip()
            if not gid or not loc or not SAFE_LIB_ID_RE.match(gid):
                continue
            params.append(
                (
                    gid,
                    loc,
                    str(r.get("productId") or "").strip(),
                    str(r.get("conceptId") or "").strip(),
                    str(r.get("titleId") or "").strip().upper(),
                    json.dumps(r.get("screen") or [], ensure_ascii=False),
                    json.dumps(r.get("spoken") or [], ensure_ascii=False),
                    str(r.get("source") or "").strip()[:32],
                    int(r.get("fetchedAt") or ts),
                )
            )
        if not params:
            return
        with self._lock, self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO library_game_languages (
                    game_id, locale, product_id, concept_id, title_id, screen_json, spoken_json, source, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(game_id, locale) DO UPDATE SET
                    product_id = CASE WHEN excluded.product_id != '' THEN excluded.product_id ELSE library_game_languages.product_id END,
                    concept_id = CASE WHEN excluded.concept_id != '' THEN excluded.concept_id ELSE library_game_languages.concept_id END,
                    title_id = CASE WHEN excluded.title_id != '' THEN excluded.title_id ELSE library_game_languages.title_id END,
                    screen_json = CASE
                        WHEN excluded.screen_json = '[]' AND excluded.spoken_json = '[]'
                             AND (library_game_languages.screen_json != '[]' OR library_game_languages.spoken_json != '[]')
                        THEN library_game_languages.screen_json
                        ELSE excluded.screen_json
                    END,
                    spoken_json = CASE
                        WHEN excluded.screen_json = '[]' AND excluded.spoken_json = '[]'
                             AND (library_game_languages.screen_json != '[]' OR library_game_languages.spoken_json != '[]')
                        THEN library_game_languages.spoken_json
                        ELSE excluded.spoken_json
                    END,
                    source = CASE
                        WHEN excluded.screen_json = '[]' AND excluded.spoken_json = '[]'
                             AND (library_game_languages.screen_json != '[]' OR library_game_languages.spoken_json != '[]')
                        THEN library_game_languages.source
                        ELSE excluded.source
                    END,
                    fetched_at = CASE
                        WHEN excluded.screen_json = '[]' AND excluded.spoken_json = '[]'
                             AND (library_game_languages.screen_json != '[]' OR library_game_languages.spoken_json != '[]')
                        THEN library_game_languages.fetched_at
                        ELSE excluded.fetched_at
                    END
                """,
                params,
            )

    def merge_duplicate_games(self, pairs: list[tuple[str, str]]) -> int:
        """Merges stale duplicate rows (old_id -> canonical_id), preserving user edits, then removes old_id."""
        if not pairs:
            return 0
        merged = 0
        ts = now_ms()
        with self._lock, self._connect() as conn:
            for old_id, canonical_id in pairs:
                if not old_id or not canonical_id or old_id == canonical_id:
                    continue
                old_row = conn.execute("SELECT * FROM library_games WHERE id = ?", (old_id,)).fetchone()
                if not old_row:
                    continue
                can_row = conn.execute("SELECT * FROM library_games WHERE id = ?", (canonical_id,)).fetchone()
                if not can_row:
                    continue

                try:
                    old_ov = json.loads(old_row["manual_overrides"] or "{}")
                    if not isinstance(old_ov, dict):
                        old_ov = {}
                except Exception:
                    old_ov = {}
                try:
                    can_ov = json.loads(can_row["manual_overrides"] or "{}")
                    if not isinstance(can_ov, dict):
                        can_ov = {}
                except Exception:
                    can_ov = {}

                title = can_row["title"]
                if old_ov.get("title") and not can_ov.get("title") and old_row["title"]:
                    title = old_row["title"]
                    can_ov["title"] = True

                status = can_row["status"]
                if old_ov.get("status") and not can_ov.get("status"):
                    status = old_row["status"]
                    can_ov["status"] = True

                ownership = can_row["ownership"]
                if old_ov.get("ownership") and not can_ov.get("ownership"):
                    ownership = old_row["ownership"]
                    can_ov["ownership"] = True

                guide_id = can_row["guide_id"] or old_row["guide_id"] or ""
                can_notes = (can_row["notes"] or "").strip()
                old_notes = (old_row["notes"] or "").strip()
                if old_notes and not can_notes:
                    notes = old_notes
                elif old_notes and can_notes and old_notes not in can_notes:
                    notes = f"{can_notes}\n{old_notes}"[:1000]
                else:
                    notes = can_notes

                conn.execute(
                    """
                    UPDATE library_games SET
                        title = ?,
                        status = ?,
                        ownership = ?,
                        guide_id = ?,
                        notes = ?,
                        manual_overrides = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        title,
                        status,
                        ownership,
                        guide_id,
                        notes,
                        json.dumps(can_ov, ensure_ascii=False),
                        ts,
                        canonical_id,
                    ),
                )
                conn.execute("DELETE FROM library_games WHERE id = ?", (old_id,))
                conn.execute("DELETE FROM library_game_awards WHERE game_id = ?", (old_id,))
                conn.execute("DELETE FROM library_game_dossier WHERE game_id = ?", (old_id,))
                conn.execute("DELETE FROM library_game_languages WHERE game_id = ?", (old_id,))
                merged += 1
        return merged

    def set_alt_title(self, game_id: str, alt_title: str) -> None:
        if not alt_title or not SAFE_LIB_ID_RE.match(game_id):
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE library_games SET alt_title = ? WHERE id = ? AND alt_title = ''",
                (alt_title.strip()[:200], game_id),
            )

    def get_cached_dossier(self, game_id: str) -> dict[str, Any] | None:
        if not isinstance(game_id, str) or not SAFE_LIB_ID_RE.match(game_id):
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, fetched_at FROM library_game_dossier WHERE game_id = ?",
                (game_id,),
            ).fetchone()
            if not row:
                return None
            try:
                parsed = json.loads(row["payload_json"])
                if isinstance(parsed, dict):
                    parsed["fetchedAt"] = int(row["fetched_at"] or 0)
                    return parsed
            except Exception:
                return None
            return None

    def list_all_cached_dossiers(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT game_id, payload_json, fetched_at FROM library_game_dossier"
            ).fetchall()
            for row in rows:
                try:
                    parsed = json.loads(row["payload_json"])
                    if isinstance(parsed, dict):
                        parsed["fetchedAt"] = int(row["fetched_at"] or 0)
                        out[str(row["game_id"])] = parsed
                except Exception:
                    continue
        return out

    def list_all_cached_awards(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT game_id, payload_json, fetched_at FROM library_game_awards"
            ).fetchall()
            for row in rows:
                try:
                    parsed = json.loads(row["payload_json"])
                    if isinstance(parsed, dict):
                        parsed["fetchedAt"] = int(row["fetched_at"] or 0)
                        out[str(row["game_id"])] = parsed
                except Exception:
                    continue
        return out

    def save_cached_dossier(self, game_id: str, payload: dict[str, Any]) -> int:
        ts = now_ms()
        to_store = dict(payload)
        to_store["fetchedAt"] = ts
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO library_game_dossier (game_id, payload_json, fetched_at)
                VALUES (?, ?, ?)
                ON CONFLICT(game_id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    fetched_at = excluded.fetched_at
                """,
                (game_id, json.dumps(to_store, ensure_ascii=False), ts),
            )
        return ts

    def get_cached_awards(self, game_id: str) -> dict[str, Any] | None:
        if not isinstance(game_id, str) or not SAFE_LIB_ID_RE.match(game_id):
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT kind, payload_json, fetched_at FROM library_game_awards WHERE game_id = ?",
                (game_id,),
            ).fetchone()
            if not row:
                return None
            try:
                payload = json.loads(row["payload_json"])
                if isinstance(payload, dict):
                    payload["fetchedAt"] = int(row["fetched_at"] or 0)
                    return payload
            except Exception:
                return None
            return None

    def save_cached_awards(self, game_id: str, kind: str, payload: dict[str, Any]) -> int:
        ts = now_ms()
        to_store = dict(payload)
        to_store["fetchedAt"] = ts
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO library_game_awards (game_id, kind, payload_json, fetched_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(game_id) DO UPDATE SET
                    kind = excluded.kind,
                    payload_json = excluded.payload_json,
                    fetched_at = excluded.fetched_at
                """,
                (game_id, kind, json.dumps(to_store, ensure_ascii=False), ts),
            )
            # Also sync summary counts back onto library_games row
            summary = to_store.get("summary") or {}
            total = summary.get("total")
            earned = summary.get("earned")
            prog = summary.get("progress")
            trophies = summary.get("trophies")
            if isinstance(total, int) and total > 0 and isinstance(earned, int):
                trophies_json = json.dumps(trophies, ensure_ascii=False) if isinstance(trophies, dict) else None
                if trophies_json is not None:
                    conn.execute(
                        """
                        UPDATE library_games SET
                            achievements_earned = ?,
                            achievements_total = ?,
                            trophy_progress = ?,
                            trophies_json = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (earned, total, prog, trophies_json, ts, game_id),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE library_games SET
                            achievements_earned = ?,
                            achievements_total = ?,
                            trophy_progress = ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (earned, total, prog, ts, game_id),
                    )
        return ts

    def get_sync_state(self) -> dict[str, dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM library_sync_state").fetchall()
            out: dict[str, dict[str, Any]] = {}
            for r in rows:
                out[r["provider"]] = {
                    "provider": r["provider"],
                    "lastSyncAt": int(r["last_sync_at"] or 0),
                    "lastSuccessAt": int(r["last_success_at"] or 0),
                    "status": r["status"],
                    "message": r["message"],
                    "syncedCount": int(r["synced_count"] or 0),
                    "addedCount": int(r["added_count"] or 0),
                    "updatedCount": int(r["updated_count"] or 0),
                }
            for p in PLATFORMS:
                out.setdefault(
                    p,
                    {
                        "provider": p,
                        "lastSyncAt": 0,
                        "lastSuccessAt": 0,
                        "status": "idle",
                        "message": "",
                        "syncedCount": 0,
                        "addedCount": 0,
                        "updatedCount": 0,
                    },
                )
            return out

    def set_sync_state(
        self,
        provider: str,
        status: str,
        message: str = "",
        synced_count: int | None = None,
        added_count: int | None = None,
        updated_count: int | None = None,
        mark_success: bool = False,
    ) -> None:
        ts = now_ms()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "SELECT * FROM library_sync_state WHERE provider = ?", (provider,)
            ).fetchone()
            last_success = ts if mark_success else (int(cur["last_success_at"]) if cur else 0)
            sc = synced_count if synced_count is not None else (int(cur["synced_count"]) if cur else 0)
            ac = added_count if added_count is not None else (int(cur["added_count"]) if cur else 0)
            uc = updated_count if updated_count is not None else (int(cur["updated_count"]) if cur else 0)
            conn.execute(
                """
                INSERT INTO library_sync_state (
                    provider, last_sync_at, last_success_at, status, message,
                    synced_count, added_count, updated_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider) DO UPDATE SET
                    last_sync_at = excluded.last_sync_at,
                    last_success_at = excluded.last_success_at,
                    status = excluded.status,
                    message = excluded.message,
                    synced_count = excluded.synced_count,
                    added_count = excluded.added_count,
                    updated_count = excluded.updated_count
                """,
                (provider, ts, last_success, status, message[:500], sc, ac, uc),
            )

    def create_manual_game(self, payload: dict[str, Any]) -> dict[str, Any]:
        platform = str(payload.get("platform") or "").strip().lower()
        if platform not in PLATFORMS:
            raise ValueError("platform must be one of steam, ps5, ns")
        title = str(payload.get("title") or "").strip()
        if not title or len(title) > 200:
            raise ValueError("title is required (1-200 chars)")

        default_sub = {"steam": "Steam", "ps5": "PS5", "ns": "Switch 2"}.get(platform, "")
        sub_platform = str(payload.get("subPlatform") or default_sub).strip()[:40]
        ownership = str(payload.get("ownership") or ("physical" if platform in ("ps5", "ns") else "digital")).strip().lower()
        if ownership not in OWNERSHIPS:
            ownership = "unknown"
        status = str(payload.get("status") or "backlog").strip().lower()
        if status not in STATUSES:
            status = "backlog"

        playtime_minutes = 0
        if payload.get("playtimeMinutes") is not None:
            try:
                playtime_minutes = max(0, min(6_000_000, int(payload["playtimeMinutes"])))
            except (TypeError, ValueError):
                playtime_minutes = 0
        elif payload.get("playtimeHours") is not None:
            try:
                playtime_minutes = max(0, min(6_000_000, int(round(float(payload["playtimeHours"]) * 60))))
            except (TypeError, ValueError):
                playtime_minutes = 0

        last_played_at = parse_timestamp_ms(payload.get("lastPlayedAt"))
        cover_url = sanitize_http_url(payload.get("coverUrl"))
        guide_id = str(payload.get("guideId") or "").strip()
        if guide_id and not SAFE_GUIDE_SLUG_RE.match(guide_id):
            raise ValueError("invalid guideId")
        notes = str(payload.get("notes") or "").strip()[:1000]
        raw_cid = str(payload.get("psnConceptId") or "").strip()
        psn_concept_id = raw_cid if re.fullmatch(r"[0-9]{1,20}", raw_cid) else ""
        raw_pid = str(payload.get("psnProductId") or "").strip()
        psn_product_id = raw_pid[:80] if re.fullmatch(r"[A-Za-z0-9_-]{8,80}", raw_pid) else ""

        ts = now_ms()
        item_id = f"manual:{platform}:{secrets.token_hex(6)}"
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO library_games (
                    id, platform, source, external_id, title, sub_platform, ownership,
                    status, playtime_minutes, last_played_at, cover_url,
                    achievements_earned, achievements_total, trophy_progress, trophies_json,
                    guide_id, notes, psn_concept_id, psn_product_id, manual_overrides, hidden, created_at, updated_at, synced_at
                ) VALUES (?, ?, 'manual', '', ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, '', ?, ?, ?, ?, '{}', 0, ?, ?, 0)
                """,
                (
                    item_id,
                    platform,
                    title,
                    sub_platform,
                    ownership,
                    status,
                    playtime_minutes,
                    last_played_at,
                    cover_url,
                    guide_id,
                    notes,
                    psn_concept_id,
                    psn_product_id,
                    ts,
                    ts,
                ),
            )
            row = conn.execute("SELECT * FROM library_games WHERE id = ?", (item_id,)).fetchone()
            return self._row_to_dict(row)

    def update_game(self, item_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(item_id, str) or not SAFE_LIB_ID_RE.match(item_id):
            return None
        ts = now_ms()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM library_games WHERE id = ?", (item_id,)).fetchone()
            if not row:
                return None

            is_manual = row["source"] == "manual"
            overrides: dict[str, bool] = {}
            if row["manual_overrides"]:
                try:
                    parsed = json.loads(row["manual_overrides"])
                    if isinstance(parsed, dict):
                        overrides = {str(k): bool(v) for k, v in parsed.items() if v}
                except Exception:
                    overrides = {}

            title = row["title"]
            platform = row["platform"]
            sub_platform = row["sub_platform"]
            ownership = row["ownership"]
            status = row["status"]
            playtime_minutes = int(row["playtime_minutes"] or 0)
            last_played_at = int(row["last_played_at"] or 0)
            cover_url = row["cover_url"] or ""
            guide_id = row["guide_id"] or ""
            notes = row["notes"] or ""
            powerpyx_url = row["powerpyx_url"] if "powerpyx_url" in row.keys() else ""
            alt_title = row["alt_title"] if "alt_title" in row.keys() else ""
            hidden = int(row["hidden"] or 0)
            dossier_dirty = False

            if is_manual and isinstance(patch.get("platform"), str):
                p = patch["platform"].strip().lower()
                if p not in PLATFORMS:
                    raise ValueError("invalid platform")
                platform = p

            if "title" in patch and isinstance(patch["title"], str):
                new_title = patch["title"].strip()
                if not new_title or len(new_title) > 200:
                    raise ValueError("title must be 1-200 chars")
                if new_title != title:
                    title = new_title
                    if not is_manual:
                        overrides["title"] = True
                        overrides.pop("ai_title", None)

            if "subPlatform" in patch and isinstance(patch["subPlatform"], str):
                new_sub = patch["subPlatform"].strip()[:40]
                if new_sub != sub_platform:
                    sub_platform = new_sub
                    if not is_manual:
                        overrides["sub_platform"] = True

            if "ownership" in patch and isinstance(patch["ownership"], str):
                ow = patch["ownership"].strip().lower()
                if ow not in OWNERSHIPS:
                    raise ValueError("invalid ownership")
                if ow != ownership:
                    ownership = ow
                    if not is_manual:
                        overrides["ownership"] = True

            if "status" in patch and isinstance(patch["status"], str):
                st = patch["status"].strip().lower()
                if st not in STATUSES:
                    raise ValueError("invalid status")
                status = st
                if not is_manual:
                    overrides["status"] = True

            if "playtimeMinutes" in patch and patch["playtimeMinutes"] is not None:
                try:
                    pm = max(0, min(6_000_000, int(patch["playtimeMinutes"])))
                except (TypeError, ValueError) as e:
                    raise ValueError("invalid playtimeMinutes") from e
                if pm != playtime_minutes:
                    playtime_minutes = pm
                    if not is_manual:
                        overrides["playtime_minutes"] = True
            elif "playtimeHours" in patch and patch["playtimeHours"] is not None:
                try:
                    pm = max(0, min(6_000_000, int(round(float(patch["playtimeHours"]) * 60))))
                except (TypeError, ValueError) as e:
                    raise ValueError("invalid playtimeHours") from e
                if pm != playtime_minutes:
                    playtime_minutes = pm
                    if not is_manual:
                        overrides["playtime_minutes"] = True

            if "lastPlayedAt" in patch:
                lp = parse_timestamp_ms(patch["lastPlayedAt"])
                if lp != last_played_at:
                    last_played_at = lp
                    if not is_manual:
                        overrides["last_played_at"] = True

            if "coverUrl" in patch and isinstance(patch["coverUrl"], str):
                cu = sanitize_http_url(patch["coverUrl"])
                if cu != cover_url:
                    cover_url = cu
                    if not is_manual:
                        overrides["cover_url"] = True

            if "guideId" in patch and isinstance(patch["guideId"], str):
                gid = patch["guideId"].strip()
                if gid and not SAFE_GUIDE_SLUG_RE.match(gid):
                    raise ValueError("invalid guideId")
                if gid != guide_id:
                    guide_id = gid
                    overrides["guide_id"] = True

            if "notes" in patch and isinstance(patch["notes"], str):
                notes = patch["notes"].strip()[:1000]

            if "powerpyxUrl" in patch and isinstance(patch["powerpyxUrl"], str):
                new_ppx = sanitize_http_url(patch["powerpyxUrl"]) if patch["powerpyxUrl"].strip() else ""
                if new_ppx != powerpyx_url:
                    powerpyx_url = new_ppx
                    dossier_dirty = True

            if "altTitle" in patch and isinstance(patch["altTitle"], str):
                alt_title = patch["altTitle"].strip()[:200]

            if "hidden" in patch and isinstance(patch["hidden"], bool):
                hidden = 1 if patch["hidden"] else 0

            if patch.get("resetOverrides"):
                overrides = {}

            conn.execute(
                """
                UPDATE library_games SET
                    platform = ?,
                    title = ?,
                    alt_title = ?,
                    powerpyx_url = ?,
                    sub_platform = ?,
                    ownership = ?,
                    status = ?,
                    playtime_minutes = ?,
                    last_played_at = ?,
                    cover_url = ?,
                    guide_id = ?,
                    notes = ?,
                    manual_overrides = ?,
                    hidden = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    platform,
                    title,
                    alt_title,
                    powerpyx_url,
                    sub_platform,
                    ownership,
                    status,
                    playtime_minutes,
                    last_played_at,
                    cover_url,
                    guide_id,
                    notes,
                    json.dumps(overrides, ensure_ascii=False),
                    hidden,
                    ts,
                    item_id,
                ),
            )
            if dossier_dirty:
                conn.execute("DELETE FROM library_game_dossier WHERE game_id = ?", (item_id,))
            if platform == "ps5" and (title != row["title"] or alt_title != (row["alt_title"] if "alt_title" in row.keys() else "")):
                conn.execute(
                    "DELETE FROM library_game_languages WHERE game_id = ? AND screen_json = '[]' AND spoken_json = '[]'",
                    (item_id,),
                )
            updated = conn.execute("SELECT * FROM library_games WHERE id = ?", (item_id,)).fetchone()
            return self._row_to_dict(updated)

    def delete_game(self, item_id: str, hard: bool = False) -> tuple[bool, str]:
        """Deletes manual entries permanently; hides synced entries unless hard=True."""
        if not isinstance(item_id, str) or not SAFE_LIB_ID_RE.match(item_id):
            return False, "not_found"
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT source FROM library_games WHERE id = ?", (item_id,)).fetchone()
            if not row:
                return False, "not_found"
            if row["source"] == "manual" or hard:
                conn.execute("DELETE FROM library_games WHERE id = ?", (item_id,))
                conn.execute("DELETE FROM library_game_languages WHERE game_id = ?", (item_id,))
                return True, "deleted"
            conn.execute(
                "UPDATE library_games SET hidden = 1, updated_at = ? WHERE id = ?",
                (now_ms(), item_id),
            )
            return True, "hidden"

    def upsert_synced_games(self, records: list[dict[str, Any]]) -> tuple[int, int]:
        """Upserts synced games while strictly preserving user edits & manual overrides."""
        ts = now_ms()
        added = 0
        updated = 0
        recent_cutoff = ts - 30 * 24 * 3600 * 1000

        with self._lock, self._connect() as conn:
            for rec in records:
                item_id = rec["id"]
                existing = conn.execute(
                    "SELECT * FROM library_games WHERE id = ?", (item_id,)
                ).fetchone()

                rec_title = str(rec.get("title") or "").strip()[:200]
                if not rec_title:
                    continue
                rec_alt_title = str(rec.get("alt_title") or "").strip()[:200]
                rec_platform = rec["platform"]
                rec_source = rec["source"]
                rec_ext = str(rec.get("external_id") or "")
                rec_sub = str(rec.get("sub_platform") or "")[:40]
                rec_ownership = rec.get("ownership") or "digital"
                rec_playtime = max(0, int(rec.get("playtime_minutes") or 0))
                rec_last_played = max(0, int(rec.get("last_played_at") or 0))
                rec_cover = sanitize_http_url(rec.get("cover_url"))
                rec_ach_earned = rec.get("achievements_earned")
                rec_ach_total = rec.get("achievements_total")
                rec_trophy_prog = rec.get("trophy_progress")
                rec_trophies_json = (
                    json.dumps(rec["trophies"], ensure_ascii=False)
                    if isinstance(rec.get("trophies"), dict)
                    else ""
                )
                raw_cid = str(rec.get("psn_concept_id") or "").strip()
                rec_psn_cid = raw_cid if re.fullmatch(r"[0-9]{1,20}", raw_cid) else ""
                raw_pid = str(rec.get("psn_product_id") or "").strip()
                rec_psn_pid = raw_pid[:80] if re.fullmatch(r"[A-Za-z0-9_-]{8,80}", raw_pid) else ""

                if existing is None:
                    # Smart initial status inference for freshly synced titles
                    init_status = "backlog"
                    if rec_trophy_prog == 100 and (
                        (isinstance(rec.get("trophies"), dict) and rec["trophies"].get("platinum", 0) > 0)
                        or (rec_ach_total and rec_ach_total > 0 and rec_ach_earned == rec_ach_total)
                    ):
                        init_status = "platinum"
                    elif rec_last_played >= recent_cutoff and rec_playtime >= 10:
                        init_status = "playing"

                    conn.execute(
                        """
                        INSERT INTO library_games (
                            id, platform, source, external_id, title, alt_title, sub_platform, ownership,
                            status, playtime_minutes, last_played_at, cover_url,
                            achievements_earned, achievements_total, trophy_progress, trophies_json,
                            guide_id, notes, psn_concept_id, psn_product_id, manual_overrides, hidden, created_at, updated_at, synced_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', '', ?, ?, '{}', 0, ?, ?, ?)
                        """,
                        (
                            item_id,
                            rec_platform,
                            rec_source,
                            rec_ext,
                            rec_title,
                            rec_alt_title,
                            rec_sub,
                            rec_ownership,
                            init_status,
                            rec_playtime,
                            rec_last_played,
                            rec_cover,
                            rec_ach_earned,
                            rec_ach_total,
                            rec_trophy_prog,
                            rec_trophies_json,
                            rec_psn_cid,
                            rec_psn_pid,
                            ts,
                            ts,
                            ts,
                        ),
                    )
                    added += 1
                    continue

                overrides: dict[str, bool] = {}
                if existing["manual_overrides"]:
                    try:
                        parsed = json.loads(existing["manual_overrides"])
                        if isinstance(parsed, dict):
                            overrides = parsed
                    except Exception:
                        overrides = {}

                title = (
                    existing["title"]
                    if (overrides.get("title") or overrides.get("ai_title"))
                    else rec_title
                )
                existing_alt = existing["alt_title"] if "alt_title" in existing.keys() else ""
                alt_title = rec_alt_title or existing_alt
                if not alt_title and rec_title != title and not CJK_RE.search(rec_title) and not KANA_OR_HANGUL_RE.search(rec_title):
                    alt_title = rec_title
                sub_platform = (
                    existing["sub_platform"]
                    if overrides.get("sub_platform") or not rec_sub
                    else rec_sub
                )
                ownership = existing["ownership"] if overrides.get("ownership") else (existing["ownership"] or rec_ownership)
                playtime = (
                    int(existing["playtime_minutes"] or 0)
                    if overrides.get("playtime_minutes")
                    else max(int(existing["playtime_minutes"] or 0), rec_playtime)
                )
                last_played = (
                    int(existing["last_played_at"] or 0)
                    if overrides.get("last_played_at")
                    else max(int(existing["last_played_at"] or 0), rec_last_played)
                )
                cover = (
                    existing["cover_url"]
                    if overrides.get("cover_url") or not rec_cover
                    else rec_cover
                )
                ach_earned = rec_ach_earned if rec_ach_earned is not None else existing["achievements_earned"]
                ach_total = rec_ach_total if rec_ach_total is not None else existing["achievements_total"]
                trophy_prog = rec_trophy_prog if rec_trophy_prog is not None else existing["trophy_progress"]
                trophies_json = rec_trophies_json if rec_trophies_json else existing["trophies_json"]
                existing_psn_cid = existing["psn_concept_id"] if "psn_concept_id" in existing.keys() else ""
                existing_psn_pid = existing["psn_product_id"] if "psn_product_id" in existing.keys() else ""
                psn_cid = rec_psn_cid or existing_psn_cid
                psn_pid = rec_psn_pid or existing_psn_pid

                conn.execute(
                    """
                    UPDATE library_games SET
                        title = ?,
                        alt_title = ?,
                        sub_platform = ?,
                        ownership = ?,
                        playtime_minutes = ?,
                        last_played_at = ?,
                        cover_url = ?,
                        achievements_earned = ?,
                        achievements_total = ?,
                        trophy_progress = ?,
                        trophies_json = ?,
                        psn_concept_id = ?,
                        psn_product_id = ?,
                        updated_at = ?,
                        synced_at = ?
                    WHERE id = ?
                    """,
                    (
                        title,
                        alt_title,
                        sub_platform,
                        ownership,
                        playtime,
                        last_played,
                        cover,
                        ach_earned,
                        ach_total,
                        trophy_prog,
                        trophies_json,
                        psn_cid,
                        psn_pid,
                        ts,
                        ts,
                        item_id,
                    ),
                )
                updated += 1
        return added, updated

    def apply_auto_guide_matches(self, matches: list[tuple[str, str]]) -> int:
        """Applies automatic guide_id links strictly to games not manually overridden."""
        if not matches:
            return 0
        ts = now_ms()
        applied = 0
        with self._lock, self._connect() as conn:
            for game_id, guide_id in matches:
                if not SAFE_LIB_ID_RE.match(game_id) or not SAFE_GUIDE_SLUG_RE.match(guide_id):
                    continue
                row = conn.execute(
                    "SELECT guide_id, manual_overrides FROM library_games WHERE id = ?",
                    (game_id,),
                ).fetchone()
                if not row or row["guide_id"]:
                    continue
                try:
                    ov = json.loads(row["manual_overrides"] or "{}")
                except Exception:
                    ov = {}
                if isinstance(ov, dict) and ov.get("guide_id"):
                    continue
                conn.execute(
                    "UPDATE library_games SET guide_id = ?, updated_at = ? WHERE id = ?",
                    (guide_id, ts, game_id),
                )
                applied += 1
        return applied

    def apply_ai_localized_titles(self, updates: list[tuple[str, str, str]]) -> int:
        """Applies AI-normalized Chinese titles, preserving foreign originals in alt_title & never overwriting manual edits."""
        if not updates:
            return 0
        ts = now_ms()
        applied = 0
        with self._lock, self._connect() as conn:
            for game_id, zh_title, english_title in updates:
                if not game_id or not SAFE_LIB_ID_RE.match(game_id):
                    continue
                zh_clean = (zh_title or "").strip()[:200]
                en_clean = (english_title or "").strip()[:200]
                if not zh_clean:
                    continue
                row = conn.execute(
                    "SELECT title, alt_title, manual_overrides FROM library_games WHERE id = ?",
                    (game_id,),
                ).fetchone()
                if not row:
                    continue
                try:
                    overrides = json.loads(row["manual_overrides"] or "{}")
                    if not isinstance(overrides, dict):
                        overrides = {}
                except Exception:
                    overrides = {}
                # Never overwrite a title the user manually edited
                if overrides.get("title"):
                    continue

                orig_title = (row["title"] or "").strip()
                existing_alt = (row["alt_title"] or "").strip()
                if en_clean and not CJK_RE.search(en_clean) and not KANA_OR_HANGUL_RE.search(en_clean):
                    new_alt = en_clean
                elif existing_alt:
                    new_alt = existing_alt
                elif orig_title and orig_title != zh_clean:
                    new_alt = orig_title
                else:
                    new_alt = ""

                overrides["ai_title"] = True
                changed = zh_clean != orig_title
                conn.execute(
                    """
                    UPDATE library_games SET
                        title = ?,
                        alt_title = ?,
                        manual_overrides = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (zh_clean, new_alt, json.dumps(overrides, ensure_ascii=False), ts, game_id),
                )
                if changed:
                    applied += 1
        return applied

    def export_games(self) -> list[dict[str, Any]]:
        return self.list_games(include_hidden=True)

    def import_games(self, items: list[dict[str, Any]]) -> int:
        if not isinstance(items, list):
            return 0
        ts = now_ms()
        count = 0
        with self._lock, self._connect() as conn:
            for it in items:
                if not isinstance(it, dict):
                    continue
                item_id = str(it.get("id") or "").strip()
                platform = str(it.get("platform") or "").strip().lower()
                source = str(it.get("source") or "manual").strip().lower()
                title = str(it.get("title") or "").strip()[:200]
                if not item_id or not SAFE_LIB_ID_RE.match(item_id):
                    continue
                if platform not in PLATFORMS or source not in SOURCES or not title:
                    continue
                ownership = str(it.get("ownership") or "digital").strip().lower()
                if ownership not in OWNERSHIPS:
                    ownership = "unknown"
                status = str(it.get("status") or "backlog").strip().lower()
                if status not in STATUSES:
                    status = "backlog"
                guide_id = str(it.get("guideId") or "").strip()
                if guide_id and not SAFE_GUIDE_SLUG_RE.match(guide_id):
                    guide_id = ""
                trophies = it.get("trophies")
                trophies_json = json.dumps(trophies, ensure_ascii=False) if isinstance(trophies, dict) else ""
                overrides = it.get("manualOverrides")
                overrides_json = json.dumps(overrides, ensure_ascii=False) if isinstance(overrides, dict) else "{}"
                conn.execute(
                    """
                    INSERT INTO library_games (
                        id, platform, source, external_id, title, sub_platform, ownership,
                        status, playtime_minutes, last_played_at, cover_url,
                        achievements_earned, achievements_total, trophy_progress, trophies_json,
                        guide_id, notes, manual_overrides, hidden, created_at, updated_at, synced_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        title = excluded.title,
                        sub_platform = excluded.sub_platform,
                        ownership = excluded.ownership,
                        status = excluded.status,
                        playtime_minutes = excluded.playtime_minutes,
                        last_played_at = excluded.last_played_at,
                        cover_url = excluded.cover_url,
                        achievements_earned = excluded.achievements_earned,
                        achievements_total = excluded.achievements_total,
                        trophy_progress = excluded.trophy_progress,
                        trophies_json = excluded.trophies_json,
                        guide_id = excluded.guide_id,
                        notes = excluded.notes,
                        manual_overrides = excluded.manual_overrides,
                        hidden = excluded.hidden,
                        updated_at = excluded.updated_at,
                        synced_at = excluded.synced_at
                    """,
                    (
                        item_id,
                        platform,
                        source,
                        str(it.get("externalId") or ""),
                        title,
                        str(it.get("subPlatform") or "")[:40],
                        ownership,
                        status,
                        max(0, int(it.get("playtimeMinutes") or 0)),
                        max(0, int(it.get("lastPlayedAt") or 0)),
                        sanitize_http_url(it.get("coverUrl")),
                        it.get("achievementsEarned"),
                        it.get("achievementsTotal"),
                        it.get("trophyProgress"),
                        trophies_json,
                        guide_id,
                        str(it.get("notes") or "")[:1000],
                        overrides_json,
                        1 if it.get("hidden") else 0,
                        int(it.get("createdAt") or ts),
                        int(it.get("updatedAt") or ts),
                        int(it.get("syncedAt") or 0),
                    ),
                )
                count += 1
        return count


class SteamSyncClient:
    """Official Steam Web API sync client."""

    def __init__(self, http_req: HttpCallable = default_http_request) -> None:
        self.http_req = http_req

    def _get_json(self, url: str) -> dict[str, Any]:
        status, _, raw = self.http_req("GET", url, None, None, 20.0, True)
        if status == 401 or status == 403:
            raise SyncError("Steam Web API Key 无效或无权限，请检查 Key 配置。")
        if status == 429:
            raise SyncError("Steam API 请求过于频繁，请稍后再试。")
        if status < 200 or status >= 300:
            raise SyncError(f"Steam API 返回异常状态码 HTTP {status}。")
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception as e:
            raise SyncError("Steam API 响应解析失败。") from e

    def resolve_steam_id(self, api_key: str, raw_id: str) -> str:
        candidate = extract_steam_vanity(raw_id)
        if not candidate:
            raise SyncError("请填写 SteamID64 或 Steam 自定义个人主页名。")
        if re.fullmatch(r"\d{17}", candidate):
            return candidate
        qs = urllib.parse.urlencode({"key": api_key, "vanityurl": candidate})
        data = self._get_json(f"{STEAM_API_BASE}/ISteamUser/ResolveVanityURL/v1/?{qs}")
        resp = data.get("response") or {}
        if resp.get("success") == 1 and resp.get("steamid"):
            return str(resp["steamid"])
        raise SyncError(
            f"无法解析 Steam ID「{candidate}」，请直接填写 17 位数字 SteamID64。"
        )

    def resolve_store_header_image(self, appid: str) -> str:
        """Fetches official hashed header_image from Steam Store API for newer titles."""
        qs = urllib.parse.urlencode({"appids": str(appid), "filters": "basic"})
        url = f"{STEAM_STORE_APPDETAILS_URL}?{qs}"
        try:
            status, _, raw = self.http_req("GET", url, None, None, 10.0, True)
        except SyncError:
            return ""
        if status != 200:
            return ""
        try:
            data = json.loads(raw.decode("utf-8"))
            entry = data.get(str(appid))
            if not isinstance(entry, dict) or not entry.get("success"):
                return ""
            info = entry.get("data") or {}
            return sanitize_http_url(info.get("header_image"))
        except Exception:
            return ""

    def _repair_missing_covers(
        self,
        records: list[dict[str, Any]],
        existing_covers: dict[str, str],
        cached_checker: Callable[[str, str], bool] | None = None,
    ) -> None:
        """Resolves hashed Steam store headers for new apps whose legacy header.jpg returns 404."""
        to_check: list[dict[str, Any]] = []
        for rec in records:
            prev_url = existing_covers.get(rec["id"], "")
            if prev_url and STEAM_HASHED_COVER_RE.search(prev_url):
                rec["cover_url"] = prev_url
                continue
            if cached_checker and cached_checker(rec["id"], rec["cover_url"]):
                continue
            to_check.append(rec)

        if not to_check:
            return

        def _probe_one(rec: dict[str, Any]) -> tuple[dict[str, Any], int]:
            try:
                status, _, _ = self.http_req("HEAD", rec["cover_url"], None, None, 8.0, True)
                return rec, status
            except SyncError:
                return rec, 0

        missing: list[dict[str, Any]] = []
        workers = min(12, max(1, len(to_check)))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for rec, status in ex.map(_probe_one, to_check):
                if status == 404:
                    missing.append(rec)

        for rec in missing[:40]:
            resolved = self.resolve_store_header_image(rec["external_id"])
            if resolved:
                rec["cover_url"] = resolved

    def fetch_games(
        self,
        api_key: str,
        steam_id: str,
        sync_achievements: bool = True,
        achievement_limit: int = 20,
        existing_covers: dict[str, str] | None = None,
        cached_checker: Callable[[str, str], bool] | None = None,
    ) -> tuple[list[dict[str, Any]], str]:
        resolved_id = self.resolve_steam_id(api_key, steam_id)
        qs = urllib.parse.urlencode(
            {
                "key": api_key,
                "steamid": resolved_id,
                "include_appinfo": 1,
                "include_played_free_games": 1,
                "skip_unvetted_apps": 0,
                "format": "json",
            }
        )
        owned_data = self._get_json(f"{STEAM_API_BASE}/IPlayerService/GetOwnedGames/v1/?{qs}")
        resp = owned_data.get("response") or {}
        raw_games = resp.get("games")
        if not isinstance(raw_games, list):
            raise SyncError(
                "未获取到 Steam 游戏列表，请确认 Steam 隐私设置中的「游戏详情」已设为公开。"
            )

        by_appid: dict[int, dict[str, Any]] = {}
        for g in raw_games:
            if not isinstance(g, dict) or not g.get("appid"):
                continue
            appid = int(g["appid"])
            title = str(g.get("name") or f"Steam App {appid}").strip()
            playtime_min = int(g.get("playtime_forever") or 0)
            last_played = parse_timestamp_ms(g.get("rtime_last_played") or 0)
            cover_url = f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg"
            by_appid[appid] = {
                "id": f"steam:{appid}",
                "platform": "steam",
                "source": "steam",
                "external_id": str(appid),
                "title": title,
                "sub_platform": "Steam",
                "ownership": "digital",
                "playtime_minutes": playtime_min,
                "last_played_at": last_played,
                "cover_url": cover_url,
                "achievements_earned": None,
                "achievements_total": None,
                "trophy_progress": None,
                "trophies": None,
            }

        # Supplement with recently played games (catches free/family-shared games)
        try:
            rqs = urllib.parse.urlencode({"key": api_key, "steamid": resolved_id, "count": 50, "format": "json"})
            recent_data = self._get_json(f"{STEAM_API_BASE}/IPlayerService/GetRecentlyPlayedGames/v1/?{rqs}")
            for g in (recent_data.get("response") or {}).get("games") or []:
                if not isinstance(g, dict) or not g.get("appid"):
                    continue
                appid = int(g["appid"])
                if appid not in by_appid:
                    by_appid[appid] = {
                        "id": f"steam:{appid}",
                        "platform": "steam",
                        "source": "steam",
                        "external_id": str(appid),
                        "title": str(g.get("name") or f"Steam App {appid}").strip(),
                        "sub_platform": "Steam",
                        "ownership": "digital",
                        "playtime_minutes": int(g.get("playtime_forever") or 0),
                        "last_played_at": now_ms(),
                        "cover_url": f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg",
                        "achievements_earned": None,
                        "achievements_total": None,
                        "trophy_progress": None,
                        "trophies": None,
                    }
        except SyncError:
            pass

        records = list(by_appid.values())
        self._repair_missing_covers(records, existing_covers or {}, cached_checker=cached_checker)

        # Fetch achievement summaries for top N recently played / played titles
        if sync_achievements and achievement_limit > 0 and records:
            candidates = sorted(
                [r for r in records if r["playtime_minutes"] > 0],
                key=lambda x: (x["last_played_at"], x["playtime_minutes"]),
                reverse=True,
            )[:achievement_limit]
            for rec in candidates:
                appid = rec["external_id"]
                aqs = urllib.parse.urlencode(
                    {"key": api_key, "steamid": resolved_id, "appid": appid, "l": "schinese"}
                )
                url = f"{STEAM_API_BASE}/ISteamUserStats/GetPlayerAchievements/v1/?{aqs}"
                status, _, raw = self.http_req("GET", url, None, None, 12.0, True)
                if status != 200:
                    continue
                try:
                    adata = json.loads(raw.decode("utf-8"))
                    achs = (adata.get("playerstats") or {}).get("achievements")
                    if isinstance(achs, list) and achs:
                        total = len(achs)
                        earned = sum(1 for a in achs if int(a.get("achieved") or 0) == 1)
                        rec["achievements_earned"] = earned
                        rec["achievements_total"] = total
                        rec["trophy_progress"] = int(round((earned / total) * 100))
                except Exception:
                    continue

        return records, resolved_id

    def fetch_game_achievements(
        self, api_key: str, steam_id: str, appid: str
    ) -> dict[str, Any]:
        """Fetches full localized Steam achievements (including hidden descriptions) & unlock status."""
        resolved_id = self.resolve_steam_id(api_key, steam_id)

        # 1. Prefer modern IPlayerService/GetGameAchievements/v1 (includes localized hidden descriptions + rarity!)
        modern_items: list[dict[str, Any]] = []
        m_qs = urllib.parse.urlencode({"key": api_key, "appid": appid, "language": "schinese"})
        m_status, _, m_raw = self.http_req(
            "GET", f"{STEAM_API_BASE}/IPlayerService/GetGameAchievements/v1/?{m_qs}", None, None, 15.0, True
        )
        if m_status == 200:
            try:
                m_data = json.loads(m_raw.decode("utf-8"))
                raw_arr = (m_data.get("response") or {}).get("achievements") or []
                if isinstance(raw_arr, list):
                    modern_items = [x for x in raw_arr if isinstance(x, dict) and x.get("internal_name")]
            except Exception:
                modern_items = []

        # Fallback schema + global percentages if GetGameAchievements returned empty
        schema_items: list[dict[str, Any]] = []
        rarity_map: dict[str, float] = {}
        if not modern_items:
            schema_qs = urllib.parse.urlencode({"key": api_key, "appid": appid, "l": "schinese"})
            s_status, _, s_raw = self.http_req(
                "GET", f"{STEAM_API_BASE}/ISteamUserStats/GetSchemaForGame/v2/?{schema_qs}", None, None, 15.0, True
            )
            if s_status == 200:
                try:
                    s_data = json.loads(s_raw.decode("utf-8"))
                    schema_items = (
                        ((s_data.get("game") or {}).get("availableGameStats") or {}).get("achievements") or []
                    )
                except Exception:
                    schema_items = []

            g_qs = urllib.parse.urlencode({"gameid": appid})
            try:
                g_status, _, g_raw = self.http_req(
                    "GET",
                    f"{STEAM_API_BASE}/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/?{g_qs}",
                    None,
                    None,
                    12.0,
                    True,
                )
                if g_status == 200:
                    g_data = json.loads(g_raw.decode("utf-8"))
                    for entry in (g_data.get("achievementpercentages") or {}).get("achievements") or []:
                        if isinstance(entry, dict) and entry.get("name") is not None:
                            try:
                                rarity_map[str(entry["name"])] = round(float(entry.get("percent") or 0.0), 1)
                            except (TypeError, ValueError):
                                pass
            except Exception:
                pass

        # 2. Player achievement unlock status & unlocktime
        p_qs = urllib.parse.urlencode({"key": api_key, "steamid": resolved_id, "appid": appid, "l": "schinese"})
        p_status, _, p_raw = self.http_req(
            "GET", f"{STEAM_API_BASE}/ISteamUserStats/GetPlayerAchievements/v1/?{p_qs}", None, None, 15.0, True
        )
        player_map: dict[str, dict[str, Any]] = {}
        if p_status == 200:
            try:
                p_data = json.loads(p_raw.decode("utf-8"))
                for a in (p_data.get("playerstats") or {}).get("achievements") or []:
                    if isinstance(a, dict) and a.get("apiname"):
                        player_map[str(a["apiname"])] = a
            except Exception:
                pass
        elif p_status in (401, 403):
            raise SyncError("无法读取 Steam 成就详情，请确认 API Key 有效且 Steam 隐私「游戏详情」为公开。")

        items: list[dict[str, Any]] = []
        seen_names: set[str] = set()

        for mod in modern_items:
            apiname = str(mod["internal_name"])
            seen_names.add(apiname)
            pl = player_map.get(apiname) or {}
            earned = int(pl.get("achieved") or 0) == 1
            earned_at = parse_timestamp_ms(pl.get("unlocktime") or 0) if earned else 0
            rarity_pct = None
            raw_pct = mod.get("player_percent_unlocked")
            if raw_pct is not None and str(raw_pct).strip() != "":
                try:
                    rarity_pct = round(float(raw_pct), 1)
                except (TypeError, ValueError):
                    rarity_pct = None
            raw_icon = str(mod.get("icon") or "").strip()
            icon_url = (
                sanitize_http_url(raw_icon)
                if raw_icon.startswith(("http://", "https://"))
                else (
                    f"https://shared.fastly.steamstatic.com/community_assets/images/apps/{appid}/{raw_icon}"
                    if raw_icon
                    else ""
                )
            )
            items.append(
                {
                    "id": apiname,
                    "name": str(mod.get("localized_name") or pl.get("name") or apiname).strip(),
                    "description": str(mod.get("localized_desc") or pl.get("description") or "").strip(),
                    "type": "achievement",
                    "groupId": "default",
                    "hidden": bool(mod.get("hidden")),
                    "earned": earned,
                    "earnedAt": earned_at,
                    "rarityPct": rarity_pct,
                    "iconUrl": icon_url,
                }
            )

        for sch in schema_items:
            if not isinstance(sch, dict) or not sch.get("name"):
                continue
            apiname = str(sch["name"])
            if apiname in seen_names:
                continue
            seen_names.add(apiname)
            pl = player_map.get(apiname) or {}
            earned = int(pl.get("achieved") or 0) == 1
            earned_at = parse_timestamp_ms(pl.get("unlocktime") or 0) if earned else 0
            hidden = int(sch.get("hidden") or 0) == 1
            desc = str(sch.get("description") or pl.get("description") or "").strip()
            items.append(
                {
                    "id": apiname,
                    "name": str(sch.get("displayName") or pl.get("name") or apiname).strip(),
                    "description": desc,
                    "type": "achievement",
                    "groupId": "default",
                    "hidden": hidden,
                    "earned": earned,
                    "earnedAt": earned_at,
                    "rarityPct": rarity_map.get(apiname),
                    "iconUrl": sanitize_http_url(sch.get("icon")),
                }
            )

        # Fallback if both modern & schema were empty but GetPlayerAchievements returned entries
        for apiname, pl in player_map.items():
            if apiname in seen_names:
                continue
            earned = int(pl.get("achieved") or 0) == 1
            items.append(
                {
                    "id": apiname,
                    "name": str(pl.get("name") or apiname).strip(),
                    "description": str(pl.get("description") or "").strip(),
                    "type": "achievement",
                    "groupId": "default",
                    "hidden": False,
                    "earned": earned,
                    "earnedAt": parse_timestamp_ms(pl.get("unlocktime") or 0) if earned else 0,
                    "rarityPct": rarity_map.get(apiname),
                }
            )

        total = len(items)
        earned_cnt = sum(1 for x in items if x["earned"])
        prog = int(round((earned_cnt / total) * 100)) if total else 0
        return {
            "supported": True,
            "kind": "steam",
            "groups": [{"id": "default", "name": "Steam 成就"}],
            "summary": {
                "earned": earned_cnt,
                "total": total,
                "progress": prog,
            },
            "items": items,
            "message": "" if total else "该 Steam 游戏暂无成就系统或未公开成就列表。",
        }


class PSNSyncClient:
    """PS5 / PlayStation Network sync client using NPSSO -> OAuth + gamelist/v2 + trophy/v1."""

    def __init__(self, http_req: HttpCallable = default_http_request) -> None:
        self.http_req = http_req

    def _exchange_refresh_token(self, refresh_token: str) -> dict[str, Any]:
        form = urllib.parse.urlencode(
            {
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "token_format": "jwt",
                "scope": PSN_SCOPE,
            }
        ).encode("utf-8")
        headers = {
            "Authorization": PSN_BASIC_AUTH,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        status, _, raw = self.http_req("POST", PSN_TOKEN_URL, headers, form, 20.0, True)
        if status != 200:
            raise SyncError(f"PSN Refresh Token 刷新失败 (HTTP {status})。")
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as e:
            raise SyncError("PSN Token 响应解析失败。") from e
        if not data.get("access_token"):
            raise SyncError("PSN Refresh Token 已失效。")
        return data

    def _exchange_npsso(self, npsso: str) -> dict[str, Any]:
        qs = urllib.parse.urlencode(
            {
                "access_type": "offline",
                "client_id": PSN_CLIENT_ID,
                "response_type": "code",
                "scope": PSN_SCOPE,
                "redirect_uri": PSN_REDIRECT_URI,
            }
        )
        auth_url = f"{PSN_AUTHORIZE_URL}?{qs}"
        status, resp_headers, _ = self.http_req(
            "GET",
            auth_url,
            {"Cookie": f"npsso={npsso}"},
            None,
            20.0,
            False,
        )
        location = resp_headers.get("location", "")
        if status not in (301, 302, 303, 307, 308) or not location:
            raise SyncError(
                "PSN NPSSO 鉴权失败，请确认 64 位 NPSSO 是否复制完整或已过期。"
            )
        parsed = urllib.parse.urlparse(location)
        q = urllib.parse.parse_qs(parsed.query)
        code = (q.get("code") or [""])[0]
        if not code:
            err = (q.get("error") or ["invalid_npsso"])[0]
            raise SyncError(
                f"PSN NPSSO 已过期或无效（{err}），请重新登录 playstation.com 并访问 ca.account.sony.com/api/v1/ssocookie 获取最新 NPSSO。"
            )

        form = urllib.parse.urlencode(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": PSN_REDIRECT_URI,
                "token_format": "jwt",
            }
        ).encode("utf-8")
        headers = {
            "Authorization": PSN_BASIC_AUTH,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        t_status, _, raw = self.http_req("POST", PSN_TOKEN_URL, headers, form, 20.0, True)
        if t_status != 200:
            raise SyncError(f"PSN 换取 Access Token 失败 (HTTP {t_status})。")
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as e:
            raise SyncError("PSN Token 响应解析失败。") from e
        if not data.get("access_token"):
            raise SyncError("PSN 未返回有效 Access Token。")
        return data

    def ensure_access_token(self, ps5_cfg: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """Returns valid access_token and updated token fields to persist."""
        now_s = int(time.time())
        updates: dict[str, Any] = {}

        cached_at = ps5_cfg.get("access_token", "")
        cached_at_exp = int(ps5_cfg.get("access_token_expires_at") or 0)
        if cached_at and cached_at_exp > now_s + 60:
            return cached_at, updates

        refresh_tok = ps5_cfg.get("refresh_token", "")
        refresh_exp = int(ps5_cfg.get("refresh_token_expires_at") or 0)
        token_data: dict[str, Any] | None = None

        if refresh_tok and (refresh_exp == 0 or refresh_exp > now_s + 60):
            try:
                token_data = self._exchange_refresh_token(refresh_tok)
            except SyncError:
                token_data = None

        if token_data is None:
            npsso = (ps5_cfg.get("npsso") or "").strip()
            if not npsso:
                raise SyncError("尚未配置 PSN NPSSO，请在同步设置中填写后重试。")
            token_data = self._exchange_npsso(npsso)

        access_token = str(token_data["access_token"])
        expires_in = int(token_data.get("expires_in") or 3600)
        updates["access_token"] = access_token
        updates["access_token_expires_at"] = now_s + expires_in
        if token_data.get("refresh_token"):
            updates["refresh_token"] = str(token_data["refresh_token"])
            rt_exp_in = int(token_data.get("refresh_token_expires_in") or 5184000)
            updates["refresh_token_expires_at"] = now_s + rt_exp_in
        return access_token, updates

    def _authed_get_json(self, access_token: str, url: str) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
            "Accept-Language": "zh-Hans-CN,zh-CN;q=0.9,en;q=0.8",
        }
        status, _, raw = self.http_req("GET", url, headers, None, 20.0, True)
        if status == 401:
            raise SyncError("PSN 会话已失效，请重新同步或更新 NPSSO。")
        if status == 429:
            raise SyncError("PSN 接口触发限流，请稍后再试。")
        if status < 200 or status >= 300:
            raise SyncError(f"PSN 接口返回异常状态码 HTTP {status}。")
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception as e:
            raise SyncError("PSN 接口响应解析失败。") from e

    def _resolve_title_trophy_map(
        self,
        access_token: str,
        gamelist_items: list[dict[str, Any]],
        cached_map: dict[str, str],
    ) -> dict[str, str]:
        """Batch-queries Sony titles/trophyTitles (5 per request) for uncached titleIds."""
        missing_ids: list[str] = []
        seen: set[str] = set()
        for g in gamelist_items:
            tid = str(g.get("titleId") or "").strip()
            if tid and tid not in cached_map and tid not in seen:
                seen.add(tid)
                missing_ids.append(tid)

        discovered: dict[str, str] = {}
        if not missing_ids:
            return discovered

        for i in range(0, len(missing_ids), 5):
            batch = missing_ids[i : i + 5]
            qs = urllib.parse.urlencode({"npTitleIds": ",".join(batch)})
            try:
                data = self._authed_get_json(access_token, f"{PSN_TITLE_TROPHY_URL}?{qs}")
            except SyncError:
                break
            returned_ids: set[str] = set()
            for item in data.get("titles") or []:
                if not isinstance(item, dict):
                    continue
                np_tid = str(item.get("npTitleId") or "").strip()
                if not np_tid:
                    continue
                returned_ids.add(np_tid)
                tts = [x for x in (item.get("trophyTitles") or []) if isinstance(x, dict)]
                if len(tts) == 1 and tts[0].get("npCommunicationId"):
                    discovered[np_tid] = str(tts[0]["npCommunicationId"]).strip()
                elif len(tts) > 1:
                    # Multi-game collection disc: only pick if exactly one matches, otherwise keep sub-lists separate
                    discovered[np_tid] = ""
                else:
                    discovered[np_tid] = ""
            for tid in batch:
                if tid not in returned_ids:
                    discovered.setdefault(tid, "")
        return discovered

    def fetch_games(
        self,
        ps5_cfg: dict[str, Any],
        cached_title_map: dict[str, str] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, str], list[tuple[str, str]]]:
        access_token, token_updates = self.ensure_access_token(ps5_cfg)
        include_ps4 = bool(ps5_cfg.get("include_ps4", True))
        categories = "ps5_native_game,ps4_game" if include_ps4 else "ps5_native_game"

        # 1. Fetch gamelist/v2 (exact playtime & last played), retrying once if cached token was revoked early
        gamelist_items: list[dict[str, Any]] = []
        offset: int | None = 0
        pages = 0
        retried_auth = False
        while offset is not None and pages < 20:
            qs = urllib.parse.urlencode({"categories": categories, "limit": 200, "offset": offset})
            try:
                data = self._authed_get_json(access_token, f"{PSN_GAMELIST_URL}?{qs}")
            except SyncError as e:
                if not retried_auth and not token_updates and "PSN 会话已失效" in str(e):
                    retried_auth = True
                    fresh_cfg = dict(ps5_cfg)
                    fresh_cfg["access_token"] = ""
                    fresh_cfg["access_token_expires_at"] = 0
                    access_token, token_updates = self.ensure_access_token(fresh_cfg)
                    data = self._authed_get_json(access_token, f"{PSN_GAMELIST_URL}?{qs}")
                else:
                    raise
            titles = data.get("titles") or []
            if isinstance(titles, list):
                gamelist_items.extend([t for t in titles if isinstance(t, dict)])
            next_offset = data.get("nextOffset")
            offset = int(next_offset) if isinstance(next_offset, int) and next_offset > offset else None
            pages += 1

        # 2. Fetch trophyTitles (trophies & completion progress)
        trophy_items: list[dict[str, Any]] = []
        t_offset: int | None = 0
        t_pages = 0
        try:
            while t_offset is not None and t_pages < 20:
                qs = urllib.parse.urlencode({"limit": 800, "offset": t_offset})
                tdata = self._authed_get_json(access_token, f"{PSN_TROPHY_URL}?{qs}")
                ttitles = tdata.get("trophyTitles") or []
                if isinstance(ttitles, list):
                    trophy_items.extend([t for t in ttitles if isinstance(t, dict)])
                next_off = tdata.get("nextOffset")
                t_offset = int(next_off) if isinstance(next_off, int) and next_off > t_offset else None
                t_pages += 1
        except SyncError:
            # Trophy endpoint failure shouldn't break gamelist sync
            pass

        # 3. Resolve exact official npTitleId -> npCommunicationId mapping (cached in SQLite)
        base_map = dict(cached_title_map or {})
        new_title_map = self._resolve_title_trophy_map(access_token, gamelist_items, base_map) if trophy_items else {}
        full_title_map = {**base_map, **new_title_map}

        # Index trophy titles by exact npCommunicationId and fallback normalized name + platform
        trophy_by_np_id: dict[str, dict[str, Any]] = {}
        trophy_by_key: dict[tuple[str, str], dict[str, Any]] = {}
        trophy_by_norm: dict[str, list[dict[str, Any]]] = {}
        used_np_ids: set[str] = set()
        merged_pairs: list[tuple[str, str]] = []

        for tt in trophy_items:
            np_id = str(tt.get("npCommunicationId") or "").strip()
            if np_id:
                trophy_by_np_id[np_id] = tt
            tname = str(tt.get("trophyTitleName") or "").strip()
            tplat = str(tt.get("trophyTitlePlatform") or "").upper()
            norm = normalize_title(tname)
            if not norm:
                continue
            for p_tag in ("PS5", "PS4", "PS3", "PSVITA"):
                if p_tag in tplat:
                    trophy_by_key.setdefault((norm, p_tag), tt)
            trophy_by_norm.setdefault(norm, []).append(tt)

        records: list[dict[str, Any]] = []
        for g in gamelist_items:
            title_id = str(g.get("titleId") or "").strip()
            raw_name = str(g.get("localizedName") or g.get("name") or "").strip()
            if not title_id or not raw_name:
                continue
            cat = str(g.get("category") or "").lower()
            sub_plat = "PS5" if "ps5" in cat else ("PS4" if "ps4" in cat else "PlayStation")
            playtime_min = parse_iso8601_duration_minutes(g.get("playDuration"))
            last_played = parse_timestamp_ms(g.get("lastPlayedDateTime"))
            cover = sanitize_http_url(g.get("imageUrl") or g.get("localizedImageUrl"))

            matched_trophy = None
            mapped_np_id = full_title_map.get(title_id, "")
            if mapped_np_id and mapped_np_id in trophy_by_np_id:
                matched_trophy = trophy_by_np_id[mapped_np_id]
            else:
                norm = normalize_title(raw_name)
                matched_trophy = trophy_by_key.get((norm, sub_plat))
                if matched_trophy is None and norm in trophy_by_norm:
                    candidates = [c for c in trophy_by_norm[norm] if c.get("npCommunicationId") not in used_np_ids]
                    matched_trophy = candidates[0] if candidates else trophy_by_norm[norm][0]

            display_name = raw_name
            ach_earned = None
            ach_total = None
            trophy_prog = None
            trophies_dict = None

            if matched_trophy:
                np_id = str(matched_trophy.get("npCommunicationId") or "").strip()
                if np_id:
                    used_np_ids.add(np_id)
                    merged_pairs.append((f"ps5:np:{np_id}", f"ps5:{title_id}"))
                # Prefer Chinese trophy title when gamelist only returned an English name
                tname = str(matched_trophy.get("trophyTitleName") or "").strip()
                if tname and CJK_RE.search(tname) and not CJK_RE.search(display_name):
                    display_name = tname
                earned = matched_trophy.get("earnedTrophies") or {}
                defined = matched_trophy.get("definedTrophies") or {}
                if isinstance(earned, dict):
                    trophies_dict = {
                        "platinum": int(earned.get("platinum") or 0),
                        "gold": int(earned.get("gold") or 0),
                        "silver": int(earned.get("silver") or 0),
                        "bronze": int(earned.get("bronze") or 0),
                    }
                    ach_earned = sum(trophies_dict.values())
                if isinstance(defined, dict):
                    ach_total = sum(
                        int(defined.get(k) or 0) for k in ("platinum", "gold", "silver", "bronze")
                    )
                if matched_trophy.get("progress") is not None:
                    trophy_prog = max(0, min(100, int(matched_trophy["progress"])))
                if not cover:
                    cover = sanitize_http_url(matched_trophy.get("trophyTitleIconUrl"))
                trophy_ts = parse_timestamp_ms(matched_trophy.get("lastUpdatedDateTime"))
                if trophy_ts > last_played:
                    last_played = trophy_ts

            orig_en_name = str(g.get("name") or "").strip()
            alt_title = orig_en_name if (orig_en_name and not CJK_RE.search(orig_en_name) and orig_en_name != display_name) else ""
            concept_obj = g.get("concept") if isinstance(g.get("concept"), dict) else {}
            raw_cid = concept_obj.get("conceptId") if concept_obj.get("conceptId") is not None else concept_obj.get("id")
            psn_concept_id = str(raw_cid).strip() if raw_cid is not None else ""
            if not re.fullmatch(r"[0-9]{1,20}", psn_concept_id):
                psn_concept_id = ""
            records.append(
                {
                    "id": f"ps5:{title_id}",
                    "platform": "ps5",
                    "source": "psn",
                    "external_id": title_id,
                    "title": display_name,
                    "alt_title": alt_title,
                    "psn_concept_id": psn_concept_id,
                    "sub_platform": sub_plat,
                    "ownership": "digital",
                    "playtime_minutes": playtime_min,
                    "last_played_at": last_played,
                    "cover_url": cover,
                    "achievements_earned": ach_earned,
                    "achievements_total": ach_total,
                    "trophy_progress": trophy_prog,
                    "trophies": trophies_dict,
                }
            )

        # Include any unmatched trophy titles (e.g. PS4/PS5 games missing from gamelist)
        for tt in trophy_items:
            np_id = str(tt.get("npCommunicationId") or "").strip()
            if not np_id or np_id in used_np_ids:
                continue
            tplat = str(tt.get("trophyTitlePlatform") or "").upper()
            if not include_ps4 and "PS5" not in tplat:
                continue
            if "PS5" not in tplat and "PS4" not in tplat and not include_ps4:
                continue
            tname = str(tt.get("trophyTitleName") or "").strip()
            if not tname:
                continue
            sub_plat = "PS5" if "PS5" in tplat else ("PS4" if "PS4" in tplat else (tplat or "PlayStation"))
            earned = tt.get("earnedTrophies") or {}
            defined = tt.get("definedTrophies") or {}
            trophies_dict = None
            ach_earned = None
            ach_total = None
            if isinstance(earned, dict):
                trophies_dict = {
                    "platinum": int(earned.get("platinum") or 0),
                    "gold": int(earned.get("gold") or 0),
                    "silver": int(earned.get("silver") or 0),
                    "bronze": int(earned.get("bronze") or 0),
                }
                ach_earned = sum(trophies_dict.values())
            if isinstance(defined, dict):
                ach_total = sum(
                    int(defined.get(k) or 0) for k in ("platinum", "gold", "silver", "bronze")
                )
            trophy_prog = (
                max(0, min(100, int(tt["progress"]))) if tt.get("progress") is not None else None
            )
            records.append(
                {
                    "id": f"ps5:np:{np_id}",
                    "platform": "ps5",
                    "source": "psn",
                    "external_id": np_id,
                    "title": tname,
                    "sub_platform": sub_plat,
                    "ownership": "digital",
                    "playtime_minutes": 0,
                    "last_played_at": parse_timestamp_ms(tt.get("lastUpdatedDateTime")),
                    "cover_url": sanitize_http_url(tt.get("trophyTitleIconUrl")),
                    "achievements_earned": ach_earned,
                    "achievements_total": ach_total,
                    "trophy_progress": trophy_prog,
                    "trophies": trophies_dict,
                }
            )

        return records, token_updates, new_title_map, merged_pairs

    def fetch_game_trophies(
        self,
        ps5_cfg: dict[str, Any],
        game: dict[str, Any],
        cached_title_map: dict[str, str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
        """Fetches full PS5/PS4 trophy definitions, DLC groups, unlock times, and global earn rates."""
        access_token, token_updates = self.ensure_access_token(ps5_cfg)
        new_map: dict[str, str] = {}
        item_id = game["id"]
        ext_id = str(game.get("externalId") or "").strip()

        np_comm_id = ""
        if item_id.startswith("ps5:np:") and ext_id:
            np_comm_id = ext_id
        elif ext_id:
            np_comm_id = (cached_title_map or {}).get(ext_id, "")
            if not np_comm_id:
                discovered = self._resolve_title_trophy_map(access_token, [{"titleId": ext_id}], {})
                new_map.update(discovered)
                np_comm_id = discovered.get(ext_id, "")

        if not np_comm_id:
            return (
                {
                    "supported": True,
                    "kind": "psn",
                    "groups": [],
                    "summary": {"earned": 0, "total": 0, "progress": 0},
                    "items": [],
                    "message": "该 PlayStation 游戏暂无对应奖杯列表（如试玩版、多媒体应用或合集盘）。",
                },
                token_updates,
                new_map,
            )

        sub_plat = str(game.get("subPlatform") or "").upper()
        prefer_legacy = sub_plat != "PS5" and not ext_id.startswith("PPSA")
        service_modes = ["trophy", ""] if prefer_legacy else ["", "trophy"]

        def _get_with_service(path_suffix: str, svc: str) -> dict[str, Any]:
            url = f"{PSN_TROPHY_API_BASE}/{path_suffix}"
            if svc:
                sep = "&" if "?" in url else "?"
                url = f"{url}{sep}npServiceName={svc}"
            return self._authed_get_json(access_token, url)

        defs_data: dict[str, Any] | None = None
        earned_data: dict[str, Any] | None = None
        groups_data: dict[str, Any] = {}
        active_svc = service_modes[0]

        last_err: SyncError | None = None
        for svc in service_modes:
            try:
                defs_data = _get_with_service(f"npCommunicationIds/{np_comm_id}/trophyGroups/all/trophies", svc)
                earned_data = _get_with_service(f"users/me/npCommunicationIds/{np_comm_id}/trophyGroups/all/trophies", svc)
                active_svc = svc
                break
            except SyncError as e:
                last_err = e
                continue

        if defs_data is None or earned_data is None:
            raise last_err or SyncError("拉取 PSN 奖杯详情失败，请稍后重试。")

        try:
            groups_data = _get_with_service(f"npCommunicationIds/{np_comm_id}/trophyGroups", active_svc)
        except SyncError:
            groups_data = {}

        groups: list[dict[str, str]] = []
        for grp in groups_data.get("trophyGroups") or []:
            if isinstance(grp, dict) and grp.get("trophyGroupId") is not None:
                gid = str(grp["trophyGroupId"])
                gname = str(grp.get("trophyGroupName") or ("本体奖杯" if gid == "default" else f"扩展组 {gid}")).strip()
                groups.append({"id": gid, "name": gname})
        if not groups:
            groups = [{"id": "default", "name": "本体奖杯"}]

        earned_by_id: dict[int, dict[str, Any]] = {}
        for e in earned_data.get("trophies") or []:
            if isinstance(e, dict) and e.get("trophyId") is not None:
                earned_by_id[int(e["trophyId"])] = e

        items: list[dict[str, Any]] = []
        earned_counts = {"platinum": 0, "gold": 0, "silver": 0, "bronze": 0}
        defined_counts = {"platinum": 0, "gold": 0, "silver": 0, "bronze": 0}

        for d in defs_data.get("trophies") or []:
            if not isinstance(d, dict) or d.get("trophyId") is None:
                continue
            tid = int(d["trophyId"])
            ev = earned_by_id.get(tid) or {}
            ttype = str(d.get("trophyType") or ev.get("trophyType") or "bronze").lower()
            if ttype not in defined_counts:
                ttype = "bronze"
            defined_counts[ttype] += 1
            is_earned = bool(ev.get("earned"))
            if is_earned:
                earned_counts[ttype] += 1
            rarity_pct = None
            raw_rate = ev.get("trophyEarnedRate")
            if raw_rate is not None and str(raw_rate).strip() != "":
                try:
                    rarity_pct = round(float(raw_rate), 1)
                except (TypeError, ValueError):
                    rarity_pct = None
            items.append(
                {
                    "id": str(tid),
                    "name": str(d.get("trophyName") or f"奖杯 #{tid}").strip(),
                    "description": str(d.get("trophyDetail") or "").strip(),
                    "type": ttype,
                    "groupId": str(d.get("trophyGroupId") or "default"),
                    "hidden": bool(d.get("trophyHidden")),
                    "earned": is_earned,
                    "earnedAt": parse_timestamp_ms(ev.get("earnedDateTime")) if is_earned else 0,
                    "rarityPct": rarity_pct,
                    "iconUrl": sanitize_http_url(d.get("trophyIconUrl")),
                }
            )

        total = len(items)
        earned_total = sum(earned_counts.values())
        # PSN official weighted progress (bronze=15, silver=30, gold=90; platinum excluded from weight)
        def_pts = defined_counts["bronze"] * 15 + defined_counts["silver"] * 30 + defined_counts["gold"] * 90
        ear_pts = earned_counts["bronze"] * 15 + earned_counts["silver"] * 30 + earned_counts["gold"] * 90
        prog = int((ear_pts * 100) // def_pts) if def_pts > 0 else (int(round((earned_total / total) * 100)) if total else 0)

        return (
            {
                "supported": True,
                "kind": "psn",
                "npCommunicationId": np_comm_id,
                "groups": groups,
                "summary": {
                    "earned": earned_total,
                    "total": total,
                    "progress": prog,
                    "trophies": earned_counts,
                    "definedTrophies": defined_counts,
                },
                "items": items,
                "message": "",
            },
            token_updates,
            new_map,
        )


class ExophaseSyncClient:
    """Nintendo Switch / Switch 2 sync client via Exophase public profile relay."""

    def __init__(self, http_req: HttpCallable = default_http_request) -> None:
        self.http_req = http_req

    def resolve_player_id(self, username: str) -> str:
        uname = extract_exophase_username(username)
        if not uname:
            raise SyncError("请填写 Exophase 用户名或个人主页链接，或直接填写 Player ID。")
        url = f"{EXOPHASE_PROFILE_BASE}/{urllib.parse.quote(uname)}/"
        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        status, _, raw = self.http_req("GET", url, headers, None, 20.0, True)
        if status in (403, 503):
            raise SyncError(
                "Exophase 网页对当前服务器 IP 开启了人机校验，无法自动解析 Player ID。"
                "请直接填写数字 Player ID，或在下方使用「粘贴 Exophase JSON 导入」。"
            )
        if status == 404:
            raise SyncError(f"未找到 Exophase 用户「{uname}」，请检查用户名是否正确且主页已设为公开。")
        if status < 200 or status >= 300:
            raise SyncError(f"访问 Exophase 主页失败 (HTTP {status})。")
        html = raw.decode("utf-8", errors="ignore")
        for pat in (
            r"window\.playerProfileId\s*=\s*['\"]?(\d+)['\"]?",
            r"playerProfileId['\"]?\s*[:=]\s*['\"]?(\d+)['\"]?",
            r"/public/player/(\d+)/games",
        ):
            m = re.search(pat, html)
            if m:
                return m.group(1)
        raise SyncError(
            "未能从 Exophase 主页解析出 Player ID（请确认主页公开，或手动填写 Player ID）。"
        )

    @staticmethod
    def _extract_games_and_pages(payload: Any) -> tuple[list[dict[str, Any]], int, bool]:
        items: list[dict[str, Any]] = []
        total_pages = 1
        has_explicit_pages = False

        def _parse_int_page(val: Any) -> int:
            try:
                return max(1, int(float(val)))
            except (TypeError, ValueError):
                return 1

        if isinstance(payload, list):
            items = [x for x in payload if isinstance(x, dict)]
            return items, 1, True

        if not isinstance(payload, dict):
            return [], 1, True

        for pk in ("totalPages", "total_pages", "pages", "numPages"):
            if payload.get(pk) is not None:
                has_explicit_pages = True
                total_pages = max(total_pages, _parse_int_page(payload[pk]))

        if isinstance(payload.get("pagination"), dict):
            pg = payload["pagination"]
            for pk in ("totalPages", "total_pages", "pages"):
                if pg.get(pk) is not None:
                    has_explicit_pages = True
                    total_pages = max(total_pages, _parse_int_page(pg[pk]))

        games_node = payload.get("games")
        if isinstance(games_node, list):
            items = [x for x in games_node if isinstance(x, dict)]
        elif isinstance(games_node, dict):
            for pk in ("totalPages", "total_pages", "pages"):
                if games_node.get(pk) is not None:
                    has_explicit_pages = True
                    total_pages = max(total_pages, _parse_int_page(games_node[pk]))
            for lk in ("list", "games", "items", "data"):
                if isinstance(games_node.get(lk), list):
                    items = [x for x in games_node[lk] if isinstance(x, dict)]
                    break
        elif isinstance(payload.get("list"), list):
            items = [x for x in payload["list"] if isinstance(x, dict)]
        elif isinstance(payload.get("data"), list):
            items = [x for x in payload["data"] if isinstance(x, dict)]

        return items, total_pages, has_explicit_pages

    @staticmethod
    def _is_nintendo_entry(entry: dict[str, Any], force_nintendo: bool = False) -> bool:
        meta = entry.get("meta") if isinstance(entry.get("meta"), dict) else {}
        env_candidates: list[str] = []
        for src in (entry, meta):
            for key in ("environment", "service", "platform", "environment_slug", "console"):
                val = src.get(key)
                if isinstance(val, str):
                    env_candidates.append(val.lower())
                elif isinstance(val, dict):
                    for subk in ("name", "slug", "id"):
                        if isinstance(val.get(subk), str):
                            env_candidates.append(val[subk].lower())
            plats = src.get("platforms")
            if isinstance(plats, list):
                for p in plats:
                    if isinstance(p, str):
                        env_candidates.append(p.lower())
                    elif isinstance(p, dict):
                        for subk in ("name", "slug", "short_name"):
                            if isinstance(p.get(subk), str):
                                env_candidates.append(p[subk].lower())

        if not env_candidates:
            return force_nintendo
        joined = " ".join(env_candidates)
        return any(tok in joined for tok in ("nintendo", "switch", "ns2"))

    @staticmethod
    def _detect_ns_subplatform(entry: dict[str, Any]) -> str:
        meta = entry.get("meta") if isinstance(entry.get("meta"), dict) else {}
        texts: list[str] = []
        for src in (entry, meta):
            for k in ("platform", "platforms", "title", "environment"):
                v = src.get(k)
                if isinstance(v, str):
                    texts.append(v)
                elif isinstance(v, list):
                    for item in v:
                        if isinstance(item, str):
                            texts.append(item)
                        elif isinstance(item, dict):
                            texts.append(str(item.get("name") or item.get("slug") or ""))
        joined = " ".join(texts).lower()
        if "switch 2" in joined or "switch2" in joined or "ns2" in joined:
            return "Switch 2"
        return "Switch"

    @staticmethod
    def _upgrade_cover_url(url: str) -> str:
        """Upgrades Exophase small/medium thumbnails (/games/m/ 127x70) to original HD (/games/o/)."""
        if not url:
            return ""
        m = EXOPHASE_COVER_SIZE_RE.match(url)
        if m:
            return f"{m.group(1)}o{m.group(2)}"
        return url

    @staticmethod
    def _extract_cover_url(entry: dict[str, Any]) -> str:
        meta = entry.get("meta") if isinstance(entry.get("meta"), dict) else {}
        for src in (meta, entry):
            imgs = src.get("images")
            if isinstance(imgs, dict):
                for size_key in ("o", "l", "m", "banner", "cover", "s"):
                    u = sanitize_http_url(imgs.get(size_key))
                    if u:
                        return ExophaseSyncClient._upgrade_cover_url(u)
            for key in (
                "resource_large",
                "resource_standard",
                "resource_tile",
                "resource_small",
                "cover_url",
                "cover",
                "boxart",
                "icon",
                "image",
                "imageUrl",
            ):
                u = sanitize_http_url(src.get(key))
                if u:
                    return ExophaseSyncClient._upgrade_cover_url(u)
        return ""

    def _parse_page(
        self, payload: Any, force_nintendo: bool = False
    ) -> tuple[list[dict[str, Any]], int, int, bool]:
        raw_items, total_pages, has_explicit_pages = self._extract_games_and_pages(payload)
        records: list[dict[str, Any]] = []
        seen: set[str] = set()
        for entry in raw_items:
            if not self._is_nintendo_entry(entry, force_nintendo=force_nintendo):
                continue
            meta = entry.get("meta") if isinstance(entry.get("meta"), dict) else {}
            title = str(
                meta.get("title")
                or entry.get("title")
                or entry.get("name")
                or (entry.get("game") or {}).get("title")
                or ""
            ).strip()
            if not title:
                continue

            ext_raw = (
                entry.get("master_id")
                or meta.get("master_id")
                or entry.get("game_id")
                or entry.get("id")
                or meta.get("id")
                or meta.get("slug")
                or entry.get("slug")
            )
            if ext_raw is not None and str(ext_raw).strip():
                ext_id = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(ext_raw).strip())[:64]
            else:
                ext_id = normalize_title(title)[:48] or secrets.token_hex(6)

            lib_id = f"ns:exo:{ext_id}"
            if lib_id in seen:
                continue
            seen.add(lib_id)

            playtime_min = parse_exophase_playtime_minutes(entry)
            if playtime_min == 0 and meta:
                playtime_min = parse_exophase_playtime_minutes(meta)

            last_played = 0
            for lk in ("lastplayed", "last_played", "lastPlayed", "last_played_at", "timestamp"):
                if entry.get(lk):
                    last_played = parse_timestamp_ms(entry[lk])
                    if last_played:
                        break

            records.append(
                {
                    "id": lib_id,
                    "platform": "ns",
                    "source": "exophase",
                    "external_id": ext_id,
                    "title": title,
                    "sub_platform": self._detect_ns_subplatform(entry),
                    "ownership": "unknown",
                    "playtime_minutes": playtime_min,
                    "last_played_at": last_played,
                    "cover_url": self._extract_cover_url(entry),
                    "achievements_earned": None,
                    "achievements_total": None,
                    "trophy_progress": None,
                    "trophies": None,
                }
            )
        return records, len(raw_items), total_pages, has_explicit_pages

    def parse_payload(self, payload: Any, force_nintendo: bool = False) -> tuple[list[dict[str, Any]], int]:
        records, _, total_pages, _ = self._parse_page(payload, force_nintendo=force_nintendo)
        return records, total_pages

    def fetch_games(
        self,
        username: str = "",
        player_id: str = "",
    ) -> tuple[list[dict[str, Any]], str]:
        pid = re.sub(r"\D+", "", (player_id or "").strip())
        if not pid:
            pid = self.resolve_player_id(username)

        def _fetch_all_pages(env_param: str | None) -> list[dict[str, Any]]:
            collected: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            page = 1
            total_pages = 1
            while page <= 30:
                params: dict[str, Any] = {"page": page}
                if env_param:
                    params["environment"] = env_param
                qs = urllib.parse.urlencode(params)
                url = f"{EXOPHASE_API_BASE}/{pid}/games?{qs}"
                headers = {
                    "Accept": "application/json, text/plain, */*",
                    "Origin": "https://www.exophase.com",
                    "Referer": "https://www.exophase.com/",
                }
                status, _, raw = self.http_req("GET", url, headers, None, 20.0, True)
                if status in (403, 503):
                    raise SyncError(
                        "Exophase 接口对当前服务器 IP 触发校验 (HTTP "
                        f"{status})。你可以在本机浏览器打开 {url} 复制 JSON 后使用「粘贴 Exophase JSON 导入」。"
                    )
                if status == 404:
                    raise SyncError(f"Exophase Player ID ({pid}) 不存在或未公开游戏记录。")
                if status < 200 or status >= 300:
                    raise SyncError(f"Exophase 接口返回异常状态码 HTTP {status}。")
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception as e:
                    raise SyncError("Exophase 返回了非 JSON 内容（可能触发了站点校验）。") from e

                if isinstance(payload, dict) and payload.get("success") is False and page > 1:
                    break

                page_records, raw_count, tp, has_explicit_pages = self._parse_page(
                    payload, force_nintendo=bool(env_param)
                )
                if has_explicit_pages:
                    total_pages = max(total_pages, min(30, tp))
                added_this_page = 0
                for r in page_records:
                    if r["id"] not in seen_ids:
                        seen_ids.add(r["id"])
                        collected.append(r)
                        added_this_page += 1

                if has_explicit_pages:
                    if page >= total_pages:
                        break
                else:
                    # Live Exophase public API omits totalPages and returns 20 items/page,
                    # terminating with {"success": false, "games": []} past the last page.
                    if raw_count < 20 or (raw_count > 0 and added_this_page == 0 and bool(env_param)):
                        break
                page += 1
            return collected

        records = _fetch_all_pages("nintendo")
        if not records:
            # Fallback without environment query filter (in case Exophase uses unfiltered list)
            records = _fetch_all_pages(None)
        return records, pid


class LibraryCoverCache:
    """Caches external game covers locally (converting to compact WebP when cwebp is available)."""

    def __init__(
        self,
        cache_dir: Path,
        http_req: HttpCallable = default_http_request,
        enforce_public_ip: bool = True,
    ) -> None:
        self.cache_dir = cache_dir.resolve()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.http_req = http_req
        self.enforce_public_ip = enforce_public_ip
        self.cwebp_bin = self._find_cwebp()
        self._locks_guard = threading.Lock()
        self._key_locks: dict[str, threading.Lock] = {}

    @staticmethod
    def _find_cwebp() -> str | None:
        found = shutil.which("cwebp")
        if found:
            return found
        for candidate in ("/usr/bin/cwebp", "/usr/local/bin/cwebp"):
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
        return None

    def _get_lock(self, key: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._key_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._key_locks[key] = lock
            return lock

    def _find_cached_file(self, key: str) -> Path | None:
        for ext in (".webp", ".jpg", ".png", ".gif", ".avif"):
            p = self.cache_dir / f"{key}{ext}"
            if p.is_file() and p.stat().st_size > 0:
                return p
        return None

    def has_cached(self, item_id: str, cover_url: str) -> bool:
        key = compute_cover_hash(item_id, cover_url)
        if not key:
            return False
        if self._find_cached_file(key):
            return True
        missing = self.cache_dir / f"{key}.missing"
        if missing.is_file() and (time.time() - missing.stat().st_mtime) < COVER_MISSING_TTL_SEC:
            return True
        return False

    def _compress_and_store(self, key: str, raw: bytes, ext: str, max_width: int = COVER_MAX_WIDTH) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        if self.cwebp_bin and ext in (".jpg", ".png", ".webp"):
            width = probe_image_width(raw, ext)
            nonce = secrets.token_hex(6)
            tmp_in = self.cache_dir / f".in-{key}-{nonce}{ext}"
            tmp_out = self.cache_dir / f".out-{key}-{nonce}.webp"
            try:
                tmp_in.write_bytes(raw)
                cmd = [self.cwebp_bin, "-quiet", "-q", "82", "-m", "4"]
                if width > max_width:
                    cmd.extend(["-resize", str(max_width), "0"])
                cmd.extend([str(tmp_in), "-o", str(tmp_out)])
                res = subprocess.run(cmd, capture_output=True, timeout=15)
                if res.returncode == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 0:
                    webp_size = tmp_out.stat().st_size
                    if ext != ".webp" or webp_size < len(raw):
                        final = self.cache_dir / f"{key}.webp"
                        tmp_out.replace(final)
                        return final
            except Exception:
                pass
            finally:
                for p in (tmp_in, tmp_out):
                    try:
                        if p.exists():
                            p.unlink()
                    except OSError:
                        pass

        final = self.cache_dir / f"{key}{ext}"
        tmp = self.cache_dir / f".tmp-{key}-{secrets.token_hex(6)}{ext}"
        tmp.write_bytes(raw)
        tmp.replace(final)
        return final

    def get_by_url(self, key: str, url: str, max_width: int = 96) -> tuple[Path | None, str]:
        """Caches an arbitrary server-trusted image URL (e.g. Steam/PSN award icon) resized to max_width."""
        if not key or not url:
            return None, ""
        cached = self._find_cached_file(key)
        if cached:
            return cached, key
        missing_marker = self.cache_dir / f"{key}.missing"
        if missing_marker.is_file() and (time.time() - missing_marker.stat().st_mtime) < COVER_MISSING_TTL_SEC:
            return None, key
        lock = self._get_lock(key)
        with lock:
            cached = self._find_cached_file(key)
            if cached:
                return cached, key
            status, raw = self._download_image(url)
            if status == 200 and raw and len(raw) <= COVER_MAX_BYTES:
                detected = detect_image_format(raw)
                if detected:
                    ext, _ = detected
                    try:
                        if missing_marker.exists():
                            missing_marker.unlink()
                    except OSError:
                        pass
                    return self._compress_and_store(key, raw, ext, max_width=max_width), key
            if status in (404, 410):
                try:
                    missing_marker.write_text(str(now_ms()), encoding="utf-8")
                except OSError:
                    pass
            return None, key

    def _download_image(self, url: str) -> tuple[int, bytes]:
        cleaned = sanitize_http_url(url)
        if not cleaned:
            return 400, b""
        if self.enforce_public_ip and not is_safe_public_url(cleaned):
            return 403, b""
        try:
            status, _, raw = self.http_req(
                "GET",
                cleaned,
                {"Accept": "image/webp,image/jpeg,image/png,image/*;q=0.8"},
                None,
                15.0,
                True,
            )
            return status, raw
        except SyncError:
            return 502, b""

    def get_cover(
        self,
        game: dict[str, Any],
        steam_client: SteamSyncClient,
        db: LibraryDB,
    ) -> tuple[Path | None, str]:
        item_id = game["id"]
        cover_url = game.get("coverUrl") or ""
        if not cover_url:
            return None, ""
        key = compute_cover_hash(item_id, cover_url)
        cached = self._find_cached_file(key)
        if cached:
            return cached, key

        missing_marker = self.cache_dir / f"{key}.missing"
        if missing_marker.is_file() and (time.time() - missing_marker.stat().st_mtime) < COVER_MISSING_TTL_SEC:
            return None, key

        lock = self._get_lock(key)
        with lock:
            cached = self._find_cached_file(key)
            if cached:
                return cached, key

            status, raw = self._download_image(cover_url)
            target_key = key

            # Self-heal Steam 404 legacy cover URLs via Store API hashed header_image
            if status == 404 and game.get("platform") == "steam" and game.get("externalId"):
                resolved = steam_client.resolve_store_header_image(str(game["externalId"]))
                if resolved and resolved != cover_url:
                    db.update_cover_url(item_id, resolved)
                    new_key = compute_cover_hash(item_id, resolved)
                    existing_new = self._find_cached_file(new_key)
                    if existing_new:
                        return existing_new, new_key
                    status, raw = self._download_image(resolved)
                    target_key = new_key

            # Fallback Exophase /games/o/ -> /games/l/ -> /games/m/ when original size is unavailable
            if status == 404 and game.get("platform") == "ns" and "/games/o/" in cover_url:
                for fallback_seg in ("l", "m"):
                    cand_url = cover_url.replace("/games/o/", f"/games/{fallback_seg}/", 1)
                    st_fb, raw_fb = self._download_image(cand_url)
                    if st_fb == 200 and raw_fb:
                        db.update_cover_url(item_id, cand_url)
                        status, raw = st_fb, raw_fb
                        target_key = compute_cover_hash(item_id, cand_url)
                        break

            if status == 200 and raw and len(raw) <= COVER_MAX_BYTES:
                detected = detect_image_format(raw)
                if detected:
                    ext, _ = detected
                    try:
                        if missing_marker.exists():
                            missing_marker.unlink()
                    except OSError:
                        pass
                    stored = self._compress_and_store(target_key, raw, ext)
                    return stored, target_key

            if status in (404, 410):
                try:
                    missing_marker.write_text(str(now_ms()), encoding="utf-8")
                except OSError:
                    pass
            return None, target_key


class GuideAutoMatcher:
    """Two-tier guide matcher: zero-cost local ID/alias rules + optional Gemini/OpenAI semantic matching."""

    def __init__(self, http_req: HttpCallable = default_http_request) -> None:
        self.http_req = http_req

    @staticmethod
    def _guide_platform_compatible(guide_platform_str: str, game_platform: str) -> bool:
        p = (guide_platform_str or "").lower()
        if not p:
            return True
        tokens: set[str] = set()
        if any(k in p for k in ("switch", "ns")):
            tokens.add("ns")
        if any(k in p for k in ("ps5", "ps4", "playstation", "psn")):
            tokens.add("ps5")
        if any(k in p for k in ("pc", "steam", "windows")):
            tokens.add("steam")
        return not tokens or (game_platform in tokens)

    @staticmethod
    def _extract_guide_aliases(guide: dict[str, Any]) -> tuple[set[str], set[str], set[str]]:
        meta = guide.get("meta") if isinstance(guide.get("meta"), dict) else {}
        steam_ids = {str(x).strip() for x in (meta.get("steamAppIds") or []) if str(x).strip()}
        psn_ids = {str(x).strip().upper() for x in (meta.get("psnTitleIds") or []) if str(x).strip()}

        raw_names: list[str] = []
        title = str(meta.get("title") or "").strip()
        if title:
            raw_names.append(title)
            m = re.search(r"《([^》]+)》", title)
            if m:
                raw_names.append(m.group(1).strip())
        for alias in meta.get("aliases") or []:
            if isinstance(alias, str) and alias.strip():
                raw_names.append(alias.strip())

        norm_names = {normalize_title(n) for n in raw_names if normalize_title(n)}
        return steam_ids, psn_ids, norm_names

    def match_local(
        self, games: list[dict[str, Any]], guides: list[dict[str, Any]]
    ) -> list[dict[str, str]]:
        if not games or not guides:
            return []
        guide_specs = []
        for gd in guides:
            gid = str(gd.get("id") or "")
            meta = gd.get("meta") if isinstance(gd.get("meta"), dict) else {}
            if not gid:
                continue
            s_ids, p_ids, norms = self._extract_guide_aliases(gd)
            guide_specs.append(
                {
                    "id": gid,
                    "title": str(meta.get("title") or gid),
                    "platform": str(meta.get("platform") or ""),
                    "steam_ids": s_ids,
                    "psn_ids": p_ids,
                    "norms": norms,
                }
            )

        matched: list[dict[str, str]] = []
        for g in games:
            if g.get("guideId") or (g.get("manualOverrides") or {}).get("guide_id"):
                continue
            g_plat = g.get("platform", "")
            g_ext = str(g.get("externalId") or "").strip()
            g_norm = normalize_title(g.get("title") or "")

            best: tuple[int, dict[str, Any], str] | None = None
            for spec in guide_specs:
                # 1. Exact official external ID match
                if g_plat == "steam" and g_ext and g_ext in spec["steam_ids"]:
                    best = (100, spec, "Steam AppID 精确匹配")
                    break
                if g_plat == "ps5" and g_ext and g_ext.upper() in spec["psn_ids"]:
                    best = (100, spec, "PSN TitleID 精确匹配")
                    break

                if not g_norm or not self._guide_platform_compatible(spec["platform"], g_plat):
                    continue

                # 2. Exact normalized title / alias match
                if g_norm in spec["norms"]:
                    cand = (95, spec, "标题/别名精确匹配")
                    if best is None or cand[0] > best[0]:
                        best = cand
                    continue

                # 3. High-confidence substring match (guard against short generic words)
                for gn in spec["norms"]:
                    is_cjk = bool(CJK_RE.search(gn))
                    min_len = 3 if is_cjk else 7
                    if len(gn) >= min_len and (gn in g_norm or (len(g_norm) >= min_len and g_norm in gn)):
                        score = 80 + min(10, len(gn))
                        cand = (score, spec, "标题关键词智能匹配")
                        if best is None or cand[0] > best[0]:
                            best = cand
                        break

            if best:
                _, spec, reason = best
                matched.append(
                    {
                        "gameId": g["id"],
                        "gameTitle": g["title"],
                        "guideId": spec["id"],
                        "guideTitle": spec["title"],
                        "method": "local",
                        "reason": reason,
                    }
                )
        return matched

    @staticmethod
    def _extract_json_object(text: str) -> dict[str, Any]:
        s = (text or "").strip()
        if not s:
            return {}
        # Strip markdown code fences if present
        m = re.search(r"```(?:json)?\s*([\s\S]*?)```", s, re.IGNORECASE)
        if m:
            s = m.group(1).strip()
        try:
            parsed = json.loads(s)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            pass
        start = s.find("{")
        end = s.rfind("}")
        if start >= 0 and end > start:
            try:
                parsed = json.loads(s[start : end + 1])
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}
        return {}

    def match_with_ai(
        self,
        unmatched_games: list[dict[str, Any]],
        guides: list[dict[str, Any]],
        ai_cfg: dict[str, Any],
    ) -> list[dict[str, str]]:
        api_key = (ai_cfg.get("api_key") or "").strip()
        if not api_key or not unmatched_games or not guides:
            return []

        provider = (ai_cfg.get("provider") or "gemini").strip().lower()
        model = (ai_cfg.get("model") or ("gemini-3.8-flash" if provider == "gemini" else "gpt-4o-mini")).strip()
        base_url = (ai_cfg.get("base_url") or "").strip().rstrip("/")

        guide_index = {str(gd["id"]): gd for gd in guides if gd.get("id")}
        game_index = {str(g["id"]): g for g in unmatched_games if g.get("id")}

        compact_guides = [
            {
                "guideId": gd["id"],
                "title": (gd.get("meta") or {}).get("title", ""),
                "platform": (gd.get("meta") or {}).get("platform", ""),
                "aliases": (gd.get("meta") or {}).get("aliases") or [],
            }
            for gd in guides
            if gd.get("id")
        ]
        # Cap to 500 games per prompt so token cost stays tiny
        compact_games = [
            {"gameId": g["id"], "platform": g["platform"], "title": g["title"]}
            for g in unmatched_games[:500]
            if g.get("id")
        ]

        prompt = (
            "你是游戏资料库匹配专家。请将下方游戏库条目(games)与攻略库条目(guides)进行精准关联。\n"
            "规则：\n"
            "1. 仅当两者确定是同一款游戏（含中/英/日译名、重制版、副标题差异，如 Infinity Nikki 与 无限暖暖、Phantom Blade Zero 与 影之刃零）时才匹配；\n"
            "2. 严禁把同系列不同代作品错误关联（例如 Persona 3 与 Persona 5 不能关联）；\n"
            "3. 没有对应攻略的游戏不要出现在结果中。\n"
            '仅返回合法 JSON：{"matches":[{"gameId":"...","guideId":"...","reason":"简短中文原因"}]}\n\n'
            f"guides = {json.dumps(compact_guides, ensure_ascii=False)}\n"
            f"games = {json.dumps(compact_games, ensure_ascii=False)}"
        )

        text_out = ""
        if provider == "gemini":
            endpoint = f"{base_url}/v1beta/interactions" if base_url else "https://generativelanguage.googleapis.com/v1beta/interactions"
            req_body = {
                "model": model,
                "input": prompt,
                "response_format": {
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": {
                        "type": "object",
                        "properties": {
                            "matches": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "gameId": {"type": "string"},
                                        "guideId": {"type": "string"},
                                        "reason": {"type": "string"},
                                    },
                                    "required": ["gameId", "guideId"],
                                },
                            }
                        },
                        "required": ["matches"],
                    },
                },
            }
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
                "Api-Revision": "2026-05-20",
            }
            status, _, raw = self.http_req(
                "POST", endpoint, headers, json.dumps(req_body).encode("utf-8"), 30.0, True
            )
            if status in (401, 403):
                raise SyncError("Gemini API Key 无效或无权限，请检查 AI 自动关联配置。")
            if status < 200 or status >= 300:
                raise SyncError(f"Gemini AI 关联接口返回异常 HTTP {status}。")
            data = json.loads(raw.decode("utf-8"))
            # Extract text from Interactions API response (outputs or steps)
            for node_key in ("outputs", "steps"):
                arr = data.get(node_key)
                if not isinstance(arr, list):
                    continue
                for item in arr:
                    if not isinstance(item, dict):
                        continue
                    if isinstance(item.get("text"), str) and item["text"].strip():
                        text_out = item["text"]
                    content = item.get("content")
                    if isinstance(content, list):
                        for part in content:
                            if isinstance(part, dict) and isinstance(part.get("text"), str):
                                text_out = part["text"]
            if not text_out and isinstance(data.get("candidates"), list):
                try:
                    text_out = data["candidates"][0]["content"]["parts"][0]["text"]
                except Exception:
                    pass
        else:
            # OpenAI-compatible /chat/completions
            if base_url:
                endpoint = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
            else:
                endpoint = "https://api.openai.com/v1/chat/completions"
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            }
            req_body: dict[str, Any] = {
                "model": model,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": "You output strict JSON only."},
                    {"role": "user", "content": prompt},
                ],
            }
            status, _, raw = self.http_req(
                "POST", endpoint, headers, json.dumps(req_body).encode("utf-8"), 30.0, True
            )
            if status == 400:
                status, _, raw = self.http_req(
                    "POST",
                    endpoint,
                    headers,
                    json.dumps({"model": model, "messages": req_body["messages"]}).encode("utf-8"),
                    30.0,
                    True,
                )
            if status in (401, 403):
                raise SyncError("AI API Key 无效或无权限，请检查 AI 自动关联配置。")
            if status < 200 or status >= 300:
                detail = ""
                try:
                    err_obj = json.loads(raw.decode("utf-8", errors="ignore"))
                    detail = str(((err_obj.get("error") or {}).get("message")) or "")[:180]
                except Exception:
                    detail = ""
                raise SyncError(f"AI 关联接口返回异常 HTTP {status}" + (f"：{detail}" if detail else "。"))
            data = json.loads(raw.decode("utf-8"))
            try:
                text_out = data["choices"][0]["message"]["content"]
            except Exception:
                text_out = ""

        parsed = self._extract_json_object(text_out)
        raw_matches = parsed.get("matches")
        if not isinstance(raw_matches, list):
            return []

        valid: list[dict[str, str]] = []
        seen_games: set[str] = set()
        for item in raw_matches:
            if not isinstance(item, dict):
                continue
            gid = str(item.get("gameId") or "").strip()
            guide_id = str(item.get("guideId") or "").strip()
            if gid in seen_games or gid not in game_index or guide_id not in guide_index:
                continue
            seen_games.add(gid)
            valid.append(
                {
                    "gameId": gid,
                    "gameTitle": game_index[gid]["title"],
                    "guideId": guide_id,
                    "guideTitle": (guide_index[guide_id].get("meta") or {}).get("title", guide_id),
                    "method": "ai",
                    "reason": str(item.get("reason") or "AI 语义匹配").strip()[:120],
                }
            )
        return valid


class LibrarySyncManager:
    """Coordinates config, DB, cover cache, platform sync clients, AI guide matcher, and background auto-sync."""

    def __init__(
        self,
        data_dir: Path,
        db_path: Path | None = None,
        http_req: HttpCallable = default_http_request,
        start_scheduler: bool = True,
        guides_provider: Callable[[], list[dict[str, Any]]] | None = None,
    ) -> None:
        self.data_dir = data_dir.resolve()
        self.config_store = LibraryConfigStore(self.data_dir / "library_config.json")
        self.db = LibraryDB(db_path or (self.data_dir / "progress.db"))
        self.steam = SteamSyncClient(http_req=http_req)
        self.ps5 = PSNSyncClient(http_req=http_req)
        self.exophase = ExophaseSyncClient(http_req=http_req)
        self.matcher = GuideAutoMatcher(http_req=http_req)
        self.guides_provider = guides_provider
        self.covers = LibraryCoverCache(
            self.data_dir / "cover_cache",
            http_req=http_req,
            enforce_public_ip=(http_req is default_http_request),
        )
        self.award_icons = LibraryCoverCache(
            self.data_dir / "award_icon_cache",
            http_req=http_req,
            enforce_public_ip=(http_req is default_http_request),
        )
        self.media_cache = LibraryCoverCache(
            self.data_dir / "media_cache",
            http_req=http_req,
            enforce_public_ip=(http_req is default_http_request),
        )
        self.ps_plus_covers = LibraryCoverCache(
            self.data_dir / "ps_plus_cover_cache",
            http_req=http_req,
            enforce_public_ip=(http_req is default_http_request),
        )
        self._provider_locks = {p: threading.Lock() for p in PLATFORMS}
        self._stop_event = threading.Event()
        self._scheduler_thread: threading.Thread | None = None
        try:
            from ps_store_languages import PSStoreLanguageService
        except ImportError:
            from server.ps_store_languages import PSStoreLanguageService
        self.ps_languages = PSStoreLanguageService(
            db=self.db,
            http_req=http_req,
            stop_event=self._stop_event,
        )
        try:
            from ps_plus_catalog import PSPlusCatalogService
        except ImportError:
            from server.ps_plus_catalog import PSPlusCatalogService
        self.ps_plus = PSPlusCatalogService(
            db=self.db,
            cover_cache=self.ps_plus_covers,
            http_req=http_req,
            guides_provider=guides_provider,
            lang_service=self.ps_languages,
        )
        try:
            from library_dossier import AITranslator, PowerPyxClient, SteamStoreDossierClient
        except ImportError:
            from server.library_dossier import AITranslator, PowerPyxClient, SteamStoreDossierClient
        self.powerpyx = PowerPyxClient(http_req=http_req)
        self.steam_store = SteamStoreDossierClient(http_req=http_req)
        self.translator = AITranslator(http_req=http_req)
        if start_scheduler:
            self.start_scheduler()

    def start_scheduler(self) -> None:
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            return
        self._stop_event.clear()
        self._scheduler_thread = threading.Thread(
            target=self._scheduler_loop,
            name="library-auto-sync",
            daemon=True,
        )
        self._scheduler_thread.start()

    def stop_scheduler(self) -> None:
        self._stop_event.set()
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            self._scheduler_thread.join(timeout=2.0)

    def _scheduler_loop(self) -> None:
        # Small initial delay after server boot
        if self._stop_event.wait(15.0):
            return
        while not self._stop_event.is_set():
            try:
                self.run_due_auto_syncs()
            except Exception as e:
                sys.stderr.write(f"[library-sync] scheduler tick error: {e}\n")
            if self._stop_event.wait(60.0):
                break

    def run_due_auto_syncs(self) -> dict[str, Any]:
        cfg = self.config_store.load()
        auto_cfg = cfg.get("auto_sync") or {}
        if not auto_cfg.get("enabled", True):
            return {}
        interval_ms = max(1, int(auto_cfg.get("interval_hours", 6))) * 3600 * 1000
        states = self.db.get_sync_state()
        now = now_ms()
        results: dict[str, Any] = {}

        for provider in PLATFORMS:
            pcfg = cfg.get(provider) or {}
            if not pcfg.get("enabled") or not pcfg.get("auto_sync"):
                continue
            if not self._is_provider_configured(provider, pcfg):
                continue
            last_attempt = int((states.get(provider) or {}).get("lastSyncAt") or 0)
            if last_attempt > 0 and (now - last_attempt) < interval_ms:
                continue
            results[provider] = self.sync_provider(provider)
        return results

    @staticmethod
    def _is_provider_configured(provider: str, pcfg: dict[str, Any]) -> bool:
        if provider == "steam":
            return bool(pcfg.get("api_key") and pcfg.get("steam_id"))
        if provider == "ps5":
            return bool(pcfg.get("npsso") or pcfg.get("refresh_token"))
        if provider == "ns":
            return bool(pcfg.get("exophase_username") or pcfg.get("exophase_player_id"))
        return False

    def sync_provider(self, provider: str) -> dict[str, Any]:
        if provider not in PLATFORMS:
            raise ValueError(f"Unsupported provider: {provider}")
        lock = self._provider_locks[provider]
        if not lock.acquire(blocking=False):
            return {
                "provider": provider,
                "ok": False,
                "error": "该平台正在同步中，请稍候。",
            }
        try:
            cfg = self.config_store.load()
            pcfg = cfg.get(provider) or {}
            if not self._is_provider_configured(provider, pcfg):
                msg = "尚未配置同步凭证，请先在同步设置中填写。"
                self.db.set_sync_state(provider, "error", msg)
                return {"provider": provider, "ok": False, "error": msg}

            self.db.set_sync_state(provider, "syncing", "正在同步...")

            merged_dups = 0
            if provider == "steam":
                existing_covers = self.db.get_platform_cover_map("steam")
                records, resolved_id = self.steam.fetch_games(
                    api_key=pcfg["api_key"],
                    steam_id=pcfg["steam_id"],
                    sync_achievements=bool(pcfg.get("sync_achievements", True)),
                    achievement_limit=int(pcfg.get("achievement_limit", 20)),
                    existing_covers=existing_covers,
                    cached_checker=self.covers.has_cached,
                )
                if resolved_id and resolved_id != pcfg.get("steam_id"):
                    cfg["steam"]["steam_id"] = resolved_id
                    self.config_store.save(cfg)
            elif provider == "ps5":
                cached_map = self.db.get_psn_title_map()
                records, token_updates, new_title_map, merged_pairs = self.ps5.fetch_games(
                    pcfg, cached_title_map=cached_map
                )
                if token_updates:
                    cfg["ps5"].update(token_updates)
                    self.config_store.save(cfg)
                if new_title_map:
                    self.db.save_psn_title_map(new_title_map)
            elif provider == "ns":
                records, resolved_pid = self.exophase.fetch_games(
                    username=pcfg.get("exophase_username", ""),
                    player_id=pcfg.get("exophase_player_id", ""),
                )
                if resolved_pid and resolved_pid != pcfg.get("exophase_player_id"):
                    cfg["ns"]["exophase_player_id"] = resolved_pid
                    self.config_store.save(cfg)
            else:
                records = []

            added, updated = self.db.upsert_synced_games(records)
            if provider == "ps5" and merged_pairs:
                merged_dups = self.db.merge_duplicate_games(merged_pairs)
            ai_cfg = cfg.get("ai_match") or {}
            ai_localized = 0
            if (
                ai_cfg.get("enabled")
                and ai_cfg.get("auto_translate", True)
                and ai_cfg.get("api_key")
                and (provider == "ns" or added > 0)
            ):
                try:
                    loc_res = self.localize_game_titles(platform=provider, limit=35)
                    ai_localized = int(loc_res.get("updated") or 0)
                except Exception:
                    ai_localized = 0
            auto_linked = 0
            if self.guides_provider:
                try:
                    use_ai = bool(ai_cfg.get("enabled") and ai_cfg.get("auto_on_sync") and ai_cfg.get("api_key"))
                    m_res = self.auto_match_guides(use_ai=use_ai)
                    auto_linked = int(m_res.get("applied") or 0)
                except Exception:
                    auto_linked = 0
            total = len(records)
            merge_note = f"，合并重复 {merged_dups}" if merged_dups else ""
            loc_note = f"，中文译名 {ai_localized}" if ai_localized else ""
            link_note = f"，自动关联攻略 {auto_linked}" if auto_linked else ""
            msg = f"同步成功：共 {total} 款（新增 {added}，更新 {updated}{merge_note}{loc_note}{link_note}）"
            self.db.set_sync_state(
                provider,
                "ok",
                msg,
                synced_count=total,
                added_count=added,
                updated_count=updated,
                mark_success=True,
            )
            return {
                "provider": provider,
                "ok": True,
                "synced": total,
                "added": added,
                "updated": updated,
                "message": msg,
            }
        except SyncError as e:
            err = str(e)
            self.db.set_sync_state(provider, "error", err)
            return {"provider": provider, "ok": False, "error": err}
        except Exception as e:
            err = f"同步异常：{type(e).__name__}"
            sys.stderr.write(f"[library-sync] unexpected error syncing {provider}: {e}\n")
            self.db.set_sync_state(provider, "error", err)
            return {"provider": provider, "ok": False, "error": err}
        finally:
            lock.release()

    def sync_providers(self, providers: list[str] | None = None) -> dict[str, Any]:
        cfg = self.config_store.load()
        targets: list[str]
        if providers:
            targets = [p for p in providers if p in PLATFORMS]
        else:
            targets = [
                p
                for p in PLATFORMS
                if (cfg.get(p) or {}).get("enabled")
                and self._is_provider_configured(p, cfg.get(p) or {})
            ]
        results: dict[str, Any] = {}
        for p in targets:
            results[p] = self.sync_provider(p)
        return results

    def import_exophase_json(self, payload: Any) -> dict[str, Any]:
        records, _ = self.exophase.parse_payload(payload, force_nintendo=True)
        if not records:
            raise SyncError("未在提交的 JSON 中识别到 Nintendo Switch 游戏记录。")
        added, updated = self.db.upsert_synced_games(records)
        if self.guides_provider:
            try:
                self.auto_match_guides(use_ai=False)
            except Exception:
                pass
        total = len(records)
        msg = f"JSON 导入成功：共 {total} 款（新增 {added}，更新 {updated}）"
        self.db.set_sync_state(
            "ns",
            "ok",
            msg,
            synced_count=total,
            added_count=added,
            updated_count=updated,
            mark_success=True,
        )
        return {
            "provider": "ns",
            "ok": True,
            "synced": total,
            "added": added,
            "updated": updated,
            "message": msg,
        }

    def auto_match_guides(
        self, guides: list[dict[str, Any]] | None = None, use_ai: bool | None = None
    ) -> dict[str, Any]:
        """Auto-links unassociated library games to walkthrough guides (local rules + optional AI)."""
        guide_list = guides if guides is not None else (self.guides_provider() if self.guides_provider else [])
        if not guide_list:
            return {"applied": 0, "localCount": 0, "aiCount": 0, "aiUsed": False, "matches": [], "message": "站内暂无已发布攻略。"}

        all_games = [g for g in self.db.list_games(include_hidden=False) if not g.get("guideId") and not (g.get("manualOverrides") or {}).get("guide_id")]
        if not all_games:
            return {"applied": 0, "localCount": 0, "aiCount": 0, "aiUsed": False, "matches": [], "message": "所有游戏已检查完毕，暂无新的可关联攻略。"}

        local_matches = self.matcher.match_local(all_games, guide_list)
        local_ids = {m["gameId"] for m in local_matches}

        ai_cfg = (self.config_store.load().get("ai_match") or {})
        should_use_ai = (
            bool(ai_cfg.get("enabled") and ai_cfg.get("api_key"))
            if use_ai is None
            else (bool(use_ai) and bool(ai_cfg.get("api_key")))
        )
        ai_matches: list[dict[str, str]] = []
        ai_error = ""
        ai_used = False

        remaining_games = [g for g in all_games if g["id"] not in local_ids]
        if should_use_ai and remaining_games:
            ai_used = True
            try:
                ai_matches = self.matcher.match_with_ai(remaining_games, guide_list, ai_cfg)
            except SyncError as e:
                ai_error = str(e)

        combined = local_matches + ai_matches
        applied = self.db.apply_auto_guide_matches([(m["gameId"], m["guideId"]) for m in combined])
        if applied > 0:
            parts = []
            if local_matches:
                parts.append(f"规则匹配 {len(local_matches)}")
            if ai_matches:
                parts.append(f"AI 匹配 {len(ai_matches)}")
            msg = f"自动关联完成：新增关联 {applied} 款游戏（{'，'.join(parts)}）"
        else:
            msg = "未发现新的可关联游戏（当前站内攻略已全部匹配或库中无对应作品）。"
        if ai_error:
            msg += f" ｜ AI 提示：{ai_error}"
        return {
            "applied": applied,
            "localCount": len(local_matches),
            "aiCount": len(ai_matches),
            "aiUsed": ai_used,
            "aiError": ai_error,
            "matches": combined,
            "message": msg,
        }

    def localize_game_titles(
        self, platform: str = "all", limit: int = 70, force: bool = False
    ) -> dict[str, Any]:
        """Normalizes foreign (Korean/Japanese/English) library titles into official Chinese via configured AI."""
        plat = (platform or "all").strip().lower()
        if plat not in ("all", *PLATFORMS):
            plat = "all"
        cap = max(1, min(140, int(limit or 70)))

        cfg = self.config_store.load()
        ai_cfg = cfg.get("ai_match") or {}
        if not (ai_cfg.get("api_key") or "").strip():
            raise SyncError("尚未配置 AI API Key，请先在「同步设置 → AI 助手」填写后使用中文译名规范。")

        all_games = self.db.list_games(include_hidden=False)
        candidates: list[dict[str, Any]] = []
        for g in all_games:
            if plat != "all" and g.get("platform") != plat:
                continue
            ov = g.get("manualOverrides") or {}
            if ov.get("title"):
                continue
            if not force and ov.get("ai_title"):
                continue
            if not needs_zh_title(g.get("title") or ""):
                continue
            candidates.append(g)

        plat_label = {"all": "全部平台", "ns": "NS", "ps5": "PS5", "steam": "Steam"}.get(plat, plat)
        if not candidates:
            return {
                "updated": 0,
                "processed": 0,
                "remaining": 0,
                "platform": plat,
                "message": f"{plat_label} 暂无需要规范的外语游戏名（均已为中文或已处理）。",
            }

        # Prioritize NS (mixed KR/JP/EN), then recently played / highest playtime
        candidates.sort(
            key=lambda g: (
                0 if g.get("platform") == "ns" else 1,
                -int(g.get("lastPlayedAt") or 0),
                -int(g.get("playtimeMinutes") or 0),
            )
        )
        batch = candidates[:cap]
        remaining = max(0, len(candidates) - len(batch))

        tr_map = self.translator.localize_game_titles(
            [{"id": g["id"], "platform": g["platform"], "title": g["title"]} for g in batch],
            ai_cfg,
        )
        updates: list[tuple[str, str, str]] = []
        for g in batch:
            item = tr_map.get(g["id"])
            if item and item.get("zhTitle"):
                updates.append((g["id"], item["zhTitle"], item.get("englishTitle") or ""))

        applied = self.db.apply_ai_localized_titles(updates)
        if applied > 0 and self.guides_provider:
            try:
                self.auto_match_guides(use_ai=False)
            except Exception:
                pass

        rem_note = f"（{plat_label}还有 {remaining} 款待处理，可再次点击继续）" if remaining > 0 else ""
        if applied > 0:
            msg = f"AI 中文译名完成：已规范 {applied} 款 {plat_label} 游戏名，原外语名已保留以便检索攻略{rem_note}。"
        else:
            msg = f"已核查 {len(batch)} 款 {plat_label} 游戏，均保持原名最合适{rem_note}。"
        return {
            "updated": applied,
            "processed": len(batch),
            "remaining": remaining,
            "platform": plat,
            "message": msg,
        }

    def get_library_snapshot(
        self,
        include_hidden: bool = True,
        ps_locale: str | None = None,
        include_languages: bool = True,
    ) -> dict[str, Any]:
        games = self.db.list_games(include_hidden=include_hidden)
        ps_lang_sync = (
            self.ps_languages.attach_library_languages(games, locale=ps_locale)
            if include_languages
            else None
        )
        visible = [g for g in games if not g["hidden"]]
        by_platform = {p: 0 for p in PLATFORMS}
        by_status = {s: 0 for s in STATUSES}
        total_minutes = 0
        manual_count = 0
        for g in visible:
            by_platform[g["platform"]] = by_platform.get(g["platform"], 0) + 1
            by_status[g["status"]] = by_status.get(g["status"], 0) + 1
            total_minutes += int(g.get("playtimeMinutes") or 0)
            if g["source"] == "manual":
                manual_count += 1
        return {
            "games": games,
            "syncState": self.db.get_sync_state(),
            "config": self.config_store.public_summary(),
            "psLanguageSync": ps_lang_sync,
            "stats": {
                "total": len(visible),
                "hidden": len(games) - len(visible),
                "manual": manual_count,
                "totalMinutes": total_minutes,
                "byPlatform": by_platform,
                "byStatus": by_status,
            },
            "serverTime": now_ms(),
        }

    def get_ps_library_languages(self, locale: str | None = None) -> dict[str, Any]:
        games = self.db.list_games(include_hidden=True)
        return self.ps_languages.get_library_languages_snapshot(games, locale=locale)

    def list_ai_models(
        self,
        provider: str,
        *,
        api_key: str = "",
        base_url: str | None = None,
    ) -> dict[str, Any]:
        prov = "openai" if str(provider or "").strip().lower() == "openai" else "gemini"
        ai_cfg = (self.config_store.load().get("ai_match") or {})
        profiles = ai_cfg.get("profiles") if isinstance(ai_cfg.get("profiles"), dict) else {}
        prof = profiles.get(prov) if isinstance(profiles.get(prov), dict) else default_ai_provider_profile(prov)

        eff_key = (api_key or "").strip() or str(prof.get("api_key") or "").strip()
        if base_url is None:
            eff_base = str(prof.get("base_url") or "").strip()
        else:
            eff_base = str(base_url).strip()

        try:
            from gemini_client import GeminiClient
        except ImportError:
            from server.gemini_client import GeminiClient
        client = GeminiClient(http_req=self.steam.http_req)
        models = client.list_models(
            {
                "provider": prov,
                "api_key": eff_key,
                "base_url": eff_base,
            }
        )
        return {
            "provider": prov,
            "models": models,
            "total": len(models),
        }

    def sync_ps_library_languages(
        self,
        locale: str | None = None,
        *,
        game_ids: list[str] | None = None,
        force: bool = False,
        blocking: bool = False,
    ) -> dict[str, Any]:
        games = self.db.list_games(include_hidden=True)
        return self.ps_languages.sync_library_languages(
            games,
            locale=locale,
            game_ids=game_ids,
            force=force,
            blocking=blocking,
        )

    @staticmethod
    def _attach_award_icon_urls(game_id: str, awards: dict[str, Any]) -> dict[str, Any]:
        out = dict(awards)
        enc_gid = urllib.parse.quote(game_id, safe="")
        enriched: list[dict[str, Any]] = []
        for it in awards.get("items") or []:
            if not isinstance(it, dict):
                continue
            copy_it = dict(it)
            icon_url = sanitize_http_url(copy_it.get("iconUrl"))
            if icon_url:
                aid = str(copy_it.get("id") or "")
                ihash = compute_cover_hash(f"{game_id}:{aid}", icon_url)
                copy_it["iconHash"] = ihash
                copy_it["iconProxyUrl"] = f"/library-award-icons/{enc_gid}/{urllib.parse.quote(aid, safe='')}?v={ihash}"
            enriched.append(copy_it)
        out["items"] = enriched
        return out

    def get_award_icon(self, game_id: str, award_id: str) -> tuple[Path | None, str]:
        cached = self.db.get_cached_awards(game_id)
        if not cached:
            return None, ""
        target_url = ""
        for it in cached.get("items") or []:
            if isinstance(it, dict) and str(it.get("id") or "") == award_id:
                target_url = sanitize_http_url(it.get("iconUrl"))
                break
        if not target_url:
            return None, ""
        key = compute_cover_hash(f"{game_id}:{award_id}", target_url)
        return self.award_icons.get_by_url(key, target_url, max_width=96)

    def get_game_detail(
        self,
        item_id: str,
        force_refresh: bool = False,
        force_translate: bool = False,
        ps_locale: str | None = None,
    ) -> dict[str, Any] | None:
        game = self.db.get_game(item_id)
        if not game:
            return None
        if game.get("platform") == "ps5":
            self.ps_languages.attach_library_languages([game], locale=ps_locale)

        platform = game["platform"]
        source = game["source"]
        ext_id = game.get("externalId") or ""

        if platform not in ("steam", "ps5") or source == "manual" or not ext_id:
            reason = (
                "Nintendo Switch / Switch 2 无官方奖杯成就系统。"
                if platform == "ns"
                else "手动补录条目暂无在线奖杯/成就数据源，可关联本站全收集攻略追踪进度。"
            )
            return {
                "game": game,
                "awards": {
                    "supported": False,
                    "kind": "none",
                    "groups": [],
                    "summary": {"earned": 0, "total": 0, "progress": 0},
                    "items": [],
                    "message": reason,
                },
            }

        try:
            from library_dossier import is_mostly_chinese
        except ImportError:
            from server.library_dossier import is_mostly_chinese

        cfg = self.config_store.load()
        ai_cfg = cfg.get("ai_match") or {}
        ai_configured = bool(ai_cfg.get("api_key"))
        auto_translate = bool(ai_cfg.get("enabled") and ai_cfg.get("auto_translate", True) and ai_configured)

        def _finalize_awards(raw_awards: dict[str, Any], was_cached: bool) -> dict[str, Any]:
            items_arr = raw_awards.get("items") or []
            has_en = any(
                isinstance(x, dict)
                and f"{x.get('name', '')} {x.get('description', '')}".strip()
                and not is_mostly_chinese(f"{x.get('name', '')} {x.get('description', '')}")
                for x in items_arr
            )
            tr_error = ""
            if has_en and (force_translate or auto_translate):
                try:
                    translated, changed = self.translator.translate_awards(raw_awards, game["title"], ai_cfg)
                    if changed:
                        ts_tr = self.db.save_cached_awards(item_id, translated.get("kind") or raw_awards["kind"], translated)
                        translated["fetchedAt"] = ts_tr
                        raw_awards = translated
                        was_cached = False
                        has_en = False
                except SyncError as e:
                    tr_error = str(e)

            out_awards = self._attach_award_icon_urls(item_id, raw_awards)
            out_awards["cached"] = was_cached
            out_awards["hasEnglish"] = has_en
            out_awards["aiConfigured"] = ai_configured
            if tr_error:
                out_awards["translateError"] = tr_error
            return out_awards

        cached = self.db.get_cached_awards(item_id)
        has_legacy_no_icons = bool(
            cached
            and (cached.get("items") or [])
            and not any(isinstance(x, dict) and x.get("iconUrl") for x in cached.get("items") or [])
        )
        if (
            not force_refresh
            and cached
            and not has_legacy_no_icons
            and (now_ms() - int(cached.get("fetchedAt") or 0)) < AWARDS_CACHE_TTL_MS
        ):
            return {"game": game, "awards": _finalize_awards(cached, True)}

        try:
            if platform == "steam":
                scfg = cfg.get("steam") or {}
                if not (scfg.get("api_key") and scfg.get("steam_id")):
                    raise SyncError("尚未配置 Steam API Key 与 SteamID，无法拉取成就详情。")
                payload = self.steam.fetch_game_achievements(
                    scfg["api_key"], scfg["steam_id"], ext_id
                )
            else:
                pcfg = cfg.get("ps5") or {}
                if not (pcfg.get("npsso") or pcfg.get("refresh_token")):
                    raise SyncError("尚未配置 PSN 凭证，无法拉取奖杯详情。")
                cached_map = self.db.get_psn_title_map()
                payload, token_updates, new_map = self.ps5.fetch_game_trophies(
                    pcfg, game, cached_title_map=cached_map
                )
                if token_updates:
                    cfg["ps5"].update(token_updates)
                    self.config_store.save(cfg)
                if new_map:
                    self.db.save_psn_title_map(new_map)

            ts = self.db.save_cached_awards(item_id, payload["kind"], payload)
            payload["fetchedAt"] = ts
            refreshed_game = self.db.get_game(item_id) or game
            if refreshed_game.get("platform") == "ps5":
                self.ps_languages.attach_library_languages([refreshed_game], locale=ps_locale)
            return {"game": refreshed_game, "awards": _finalize_awards(payload, False)}
        except SyncError as e:
            if cached:
                out_awards = _finalize_awards(cached, True)
                out_awards["error"] = str(e)
                return {"game": game, "awards": out_awards}
            return {
                "game": game,
                "awards": {
                    "supported": True,
                    "kind": "psn" if platform == "ps5" else "steam",
                    "groups": [],
                    "summary": {"earned": 0, "total": 0, "progress": 0},
                    "items": [],
                    "error": str(e),
                    "message": str(e),
                },
            }

    @staticmethod
    def _attach_dossier_media_urls(game_id: str, dossier: dict[str, Any]) -> dict[str, Any]:
        out = json.loads(json.dumps(dossier))
        store = out.get("store")
        if isinstance(store, dict) and isinstance(store.get("screenshots"), list):
            enc_gid = urllib.parse.quote(game_id, safe="")
            for idx, sc in enumerate(store["screenshots"]):
                if not isinstance(sc, dict):
                    continue
                t_url = sanitize_http_url(sc.get("thumbUrl"))
                f_url = sanitize_http_url(sc.get("fullUrl")) or t_url
                if t_url:
                    th = compute_cover_hash(f"{game_id}:media:{idx}:thumb", t_url)
                    sc["thumbProxyUrl"] = f"/library-media/{enc_gid}/{idx}?size=thumb&v={th}"
                if f_url:
                    fh = compute_cover_hash(f"{game_id}:media:{idx}:full", f_url)
                    sc["fullProxyUrl"] = f"/library-media/{enc_gid}/{idx}?size=full&v={fh}"
        return out

    def get_dossier_media(self, game_id: str, idx_str: str, size: str = "thumb") -> tuple[Path | None, str]:
        try:
            idx = int(idx_str)
        except ValueError:
            return None, ""
        if idx < 0 or idx > 10:
            return None, ""
        cached = self.db.get_cached_dossier(game_id)
        if not cached:
            return None, ""
        screenshots = ((cached.get("store") or {}).get("screenshots")) or []
        if idx >= len(screenshots) or not isinstance(screenshots[idx], dict):
            return None, ""
        sc = screenshots[idx]
        is_full = size == "full"
        url = sanitize_http_url(sc.get("fullUrl") if is_full else sc.get("thumbUrl")) or sanitize_http_url(sc.get("thumbUrl"))
        if not url:
            return None, ""
        tag = "full" if is_full else "thumb"
        key = compute_cover_hash(f"{game_id}:media:{idx}:{tag}", url)
        return self.media_cache.get_by_url(key, url, max_width=(1280 if is_full else 640))

    def get_game_dossier(
        self, item_id: str, force_refresh: bool = False, force_translate: bool = False
    ) -> dict[str, Any] | None:
        game = self.db.get_game(item_id)
        if not game:
            return None

        try:
            from library_dossier import DOSSIER_CACHE_TTL_MS, POWERPYX_PARSER_VERSION, is_mostly_chinese
        except ImportError:
            from server.library_dossier import DOSSIER_CACHE_TTL_MS, POWERPYX_PARSER_VERSION, is_mostly_chinese

        cfg = self.config_store.load()
        ai_cfg = cfg.get("ai_match") or {}
        ai_configured = bool(ai_cfg.get("api_key"))
        auto_translate = bool(ai_cfg.get("enabled") and ai_cfg.get("auto_translate", True) and ai_configured)

        cached = self.db.get_cached_dossier(item_id)
        dossier: dict[str, Any] | None = None
        was_cached = False

        def _is_stale_parser(d: dict[str, Any]) -> bool:
            px = d.get("powerpyx")
            return (
                isinstance(px, dict)
                and bool(px.get("found"))
                and int(px.get("parserVersion") or 0) < POWERPYX_PARSER_VERSION
            )

        if (
            not force_refresh
            and cached
            and (now_ms() - int(cached.get("fetchedAt") or 0)) < DOSSIER_CACHE_TTL_MS
            and not _is_stale_parser(cached)
        ):
            dossier = cached
            was_cached = True
        else:
            store_info = None
            if game["platform"] == "steam" and game.get("externalId") and game["source"] != "manual":
                store_info = self.steam_store.fetch_store_info(str(game["externalId"]))

            # Build English candidate titles for PowerPyx lookup
            candidates: list[str] = []
            if game.get("altTitle"):
                candidates.append(game["altTitle"])
            if game.get("title") and game["title"] not in candidates:
                candidates.append(game["title"])
            # If only Chinese title exists and AI is configured, resolve official English title once
            if not any(not CJK_RE.search(c) for c in candidates) and ai_configured:
                en_title = self.translator.resolve_english_title(game["title"], ai_cfg)
                if en_title:
                    self.db.set_alt_title(item_id, en_title)
                    candidates.insert(0, en_title)

            ppx_info = self.powerpyx.find_roadmap(
                candidates, custom_url=game.get("powerpyxUrl") or ""
            )
            dossier = {
                "store": store_info,
                "powerpyx": ppx_info,
                "translatedZh": False,
            }
            ts = self.db.save_cached_dossier(item_id, dossier)
            dossier["fetchedAt"] = ts

        def _needs_zh(d: dict[str, Any]) -> bool:
            st = d.get("store")
            if isinstance(st, dict) and st.get("shortDescription") and not is_mostly_chinese(st["shortDescription"]):
                return True
            px = d.get("powerpyx")
            if isinstance(px, dict) and px.get("found") and not px.get("translatedZh"):
                return True
            return False

        needs_translation = _needs_zh(dossier)
        translate_error = ""
        if needs_translation and (force_translate or auto_translate):
            try:
                translated, changed = self.translator.translate_dossier(dossier, ai_cfg)
                if changed:
                    ts = self.db.save_cached_dossier(item_id, translated)
                    translated["fetchedAt"] = ts
                    dossier = translated
                    was_cached = False
                    needs_translation = _needs_zh(dossier)
            except SyncError as e:
                translate_error = str(e)

        out = self._attach_dossier_media_urls(item_id, dossier)
        out["cached"] = was_cached
        out["needsTranslation"] = needs_translation
        out["aiConfigured"] = ai_configured
        if translate_error:
            out["translateError"] = translate_error
        return out
