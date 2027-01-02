#!/usr/bin/env python3
"""
Game Guides Hub - Zero-dependency Python 3.13 + SQLite personal walkthrough server.
Features:
- Full-site private access via PBKDF2-SHA256 passcode + HMAC-signed HttpOnly cookies.
- Per-IP login rate limiting against brute-force attempts.
- Cross-device progress sync backed by SQLite (WAL mode) with incremental polling.
- Content/progress decoupling: reads declarative game/stage JSON files from content/ with mtime caching.
"""

from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from email.utils import formatdate, parsedate_to_datetime
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, unquote, urlparse

try:
    from ai_assistant import AIAssistantService
    from gemini_client import GeminiClient
    from library_sync import LibrarySyncManager, PLATFORMS as LIBRARY_PLATFORMS, SyncError, default_http_request
    from mcp_oauth import MCPOAuthManager, OAUTH_CSRF_TTL_SECONDS, SlidingWindowLimiter, resolve_public_origin
    from mcp_server import GuideMCPServer, InsufficientScopeError
except ImportError:
    from server.ai_assistant import AIAssistantService
    from server.gemini_client import GeminiClient
    from server.library_sync import LibrarySyncManager, PLATFORMS as LIBRARY_PLATFORMS, SyncError, default_http_request
    from server.mcp_oauth import MCPOAuthManager, OAUTH_CSRF_TTL_SECONDS, SlidingWindowLimiter, resolve_public_origin
    from server.mcp_server import GuideMCPServer, InsufficientScopeError

mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/avif", ".avif")
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("application/manifest+json", ".webmanifest")

SAFE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
SAFE_STAGE_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")
SAFE_ITEM_RE = re.compile(r"^[a-zA-Z0-9_.:-]{1,96}$")
SAFE_DEVICE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{8,64}$")
MOBILE_OFFLINE_META_KEY = "mobile_offline_state"
MAX_MOBILE_OFFLINE_DEVICES = 16

SESSION_TTL_SECONDS = 30 * 24 * 3600  # 30 days persistent login
PBKDF2_ITERATIONS = 260_000
MAX_BODY_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_AI_BODY_BYTES = 6 * 1024 * 1024  # 6 MiB (for multimodal screenshot Q&A)

RATE_LIMIT_WINDOW = 600  # 10 minutes
RATE_LIMIT_MAX_FAILS = 10
RATE_LIMIT_LOCKOUT = 900  # 15 minutes
MAX_MCP_BODY_BYTES = 1024 * 1024  # 1 MiB
MCP_CORS_PATHS = frozenset(
    {
        "/.well-known/oauth-protected-resource",
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-protected-resource/mcp/",
        "/.well-known/oauth-authorization-server",
        "/.well-known/openid-configuration",
        "/oauth/register",
        "/oauth/token",
        "/oauth/revoke",
        "/mcp",
        "/mcp/",
    }
)
OAUTH_AUTHORIZE_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; "
    "form-action 'self' https: http://localhost:* http://127.0.0.1:* http://[::1]:*; "
    "frame-ancestors 'none'"
)


def now_ms() -> int:
    return int(time.time() * 1000)


def hash_passcode(passcode: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", passcode.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return salt.hex(), dk.hex()


class RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._fails: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}

    def check_blocked(self, key: str) -> int:
        now = time.time()
        with self._lock:
            until = self._locked_until.get(key, 0.0)
            if until > now:
                return int(until - now) + 1
            if until:
                self._locked_until.pop(key, None)
            return 0

    def record_failure(self, key: str) -> None:
        now = time.time()
        with self._lock:
            arr = [t for t in self._fails.get(key, []) if now - t < RATE_LIMIT_WINDOW]
            arr.append(now)
            self._fails[key] = arr
            if len(arr) >= RATE_LIMIT_MAX_FAILS:
                self._locked_until[key] = now + RATE_LIMIT_LOCKOUT
                self._fails.pop(key, None)

    def record_success(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)
            self._locked_until.pop(key, None)


class SecretStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {}
        self._mtime: float = 0.0

    def ensure_initialized(self, initial_passcode: str | None = None) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self._reload_if_needed()
            return
        if not initial_passcode:
            raise RuntimeError(
                f"Secrets file {self.path} does not exist. "
                "Initialize it with --set-passcode or GUIDE_PASSCODE environment variable."
            )
        self.set_passcode(initial_passcode)

    def set_passcode(self, passcode: str) -> None:
        if len(passcode) < 6:
            raise ValueError("Passcode must be at least 6 characters long.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        salt_hex, hash_hex = hash_passcode(passcode)
        signing_key = secrets.token_hex(32)
        if self.path.exists():
            try:
                existing = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(existing.get("signing_key"), str) and len(existing["signing_key"]) >= 32:
                    signing_key = existing["signing_key"]
            except Exception:
                pass
        payload = {
            "passcode_salt": salt_hex,
            "passcode_hash": hash_hex,
            "signing_key": signing_key,
            "updated_at": now_ms(),
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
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
            self._data = payload
            self._mtime = self.path.stat().st_mtime

    def _reload_if_needed(self) -> dict[str, Any]:
        with self._lock:
            st = self.path.stat()
            if st.st_mtime != self._mtime or not self._data:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
                self._mtime = st.st_mtime
            return self._data

    def verify_passcode(self, candidate: str) -> bool:
        data = self._reload_if_needed()
        _, cand_hash = hash_passcode(candidate, data["passcode_salt"])
        return hmac.compare_digest(cand_hash, data["passcode_hash"])

    def sign_session(self) -> str:
        data = self._reload_if_needed()
        exp = int(time.time()) + SESSION_TTL_SECONDS
        nonce = secrets.token_urlsafe(12)
        payload = f"v1.{exp}.{nonce}".encode("ascii")
        sig = hmac.new(bytes.fromhex(data["signing_key"]), payload, hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
        return f"v1.{exp}.{nonce}.{sig_b64}"

    def verify_session(self, token: str | None) -> bool:
        if not token or not isinstance(token, str):
            return False
        parts = token.split(".")
        if len(parts) != 4 or parts[0] != "v1":
            return False
        _, exp_str, nonce, sig_b64 = parts
        try:
            exp = int(exp_str)
        except ValueError:
            return False
        if exp < int(time.time()):
            return False
        data = self._reload_if_needed()
        payload = f"v1.{exp_str}.{nonce}".encode("ascii")
        expected = hmac.new(bytes.fromhex(data["signing_key"]), payload, hashlib.sha256).digest()
        expected_b64 = base64.urlsafe_b64encode(expected).decode("ascii").rstrip("=")
        return hmac.compare_digest(sig_b64, expected_b64)


class ProgressDB:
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
                CREATE TABLE IF NOT EXISTS checklist_state (
                    game_id TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    checked INTEGER NOT NULL DEFAULT 0,
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (game_id, item_id)
                );
                CREATE INDEX IF NOT EXISTS idx_checklist_game_updated
                    ON checklist_state (game_id, updated_at);
                CREATE TABLE IF NOT EXISTS user_meta (
                    meta_key TEXT PRIMARY KEY,
                    meta_value TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                """
            )

    def get_game_progress(self, game_id: str) -> tuple[dict[str, bool], int]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT item_id, checked, updated_at FROM checklist_state WHERE game_id = ?",
                (game_id,),
            ).fetchall()
            checked: dict[str, bool] = {}
            max_ts = 0
            for r in rows:
                if r["checked"]:
                    checked[r["item_id"]] = True
                if r["updated_at"] > max_ts:
                    max_ts = r["updated_at"]
            meta_row = conn.execute(
                "SELECT updated_at FROM user_meta WHERE meta_key = ?",
                (f"last_stage:{game_id}",),
            ).fetchone()
            if meta_row and meta_row["updated_at"] > max_ts:
                max_ts = meta_row["updated_at"]
            return checked, max_ts

    def get_all_progress(self) -> dict[str, dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT game_id, item_id, checked, updated_at FROM checklist_state"
            ).fetchall()
            out: dict[str, dict[str, Any]] = {}
            for r in rows:
                g = out.setdefault(r["game_id"], {"checked": {}, "lastUpdated": 0})
                if r["checked"]:
                    g["checked"][r["item_id"]] = True
                if r["updated_at"] > g["lastUpdated"]:
                    g["lastUpdated"] = r["updated_at"]
            meta_rows = conn.execute(
                "SELECT meta_key, meta_value, updated_at FROM user_meta"
            ).fetchall()
            for r in meta_rows:
                k = r["meta_key"]
                if k.startswith("last_stage:"):
                    gid = k.split(":", 1)[1]
                    g = out.setdefault(gid, {"checked": {}, "lastUpdated": 0})
                    g["lastStage"] = r["meta_value"]
                    if r["updated_at"] > g["lastUpdated"]:
                        g["lastUpdated"] = r["updated_at"]
            return out

    def get_last_stage(self, game_id: str) -> str | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT meta_value FROM user_meta WHERE meta_key = ?",
                (f"last_stage:{game_id}",),
            ).fetchone()
            return row["meta_value"] if row else None

    @staticmethod
    def _summarize_mobile_offline_devices(devices: dict[str, Any]) -> dict[str, Any]:
        game_ids: set[str] = set()
        max_ts = 0
        valid_count = 0
        for entry in devices.values():
            if not isinstance(entry, dict):
                continue
            valid_count += 1
            raw_ids = entry.get("gameIds")
            if isinstance(raw_ids, list):
                for gid in raw_ids:
                    if isinstance(gid, str) and SAFE_SLUG_RE.match(gid):
                        game_ids.add(gid)
            ts = entry.get("updatedAt")
            if isinstance(ts, int) and ts > max_ts:
                max_ts = ts
        return {
            "hasDownloaded": valid_count > 0,
            "deviceCount": valid_count,
            "gameIds": sorted(game_ids),
            "updatedAt": max_ts,
        }

    @staticmethod
    def _parse_mobile_offline_devices(raw_value: str | None) -> dict[str, dict[str, Any]]:
        if not raw_value:
            return {}
        try:
            parsed = json.loads(raw_value)
        except Exception:
            return {}
        raw_devices = parsed.get("devices") if isinstance(parsed, dict) else None
        if not isinstance(raw_devices, dict):
            return {}
        devices: dict[str, dict[str, Any]] = {}
        for dev_id, entry in raw_devices.items():
            if not isinstance(dev_id, str) or not SAFE_DEVICE_ID_RE.match(dev_id):
                continue
            if not isinstance(entry, dict):
                continue
            raw_ids = entry.get("gameIds")
            clean_ids = sorted(
                {gid for gid in raw_ids if isinstance(gid, str) and SAFE_SLUG_RE.match(gid)}
            ) if isinstance(raw_ids, list) else []
            ts = entry.get("updatedAt")
            devices[dev_id] = {
                "gameIds": clean_ids,
                "updatedAt": int(ts) if isinstance(ts, int) else 0,
            }
        return devices

    def get_mobile_offline_state(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT meta_value FROM user_meta WHERE meta_key = ?",
                (MOBILE_OFFLINE_META_KEY,),
            ).fetchone()
            devices = self._parse_mobile_offline_devices(row["meta_value"] if row else None)
            return self._summarize_mobile_offline_devices(devices)

    def update_mobile_offline_device(
        self,
        device_id: str,
        has_pack: bool,
        game_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        ts = now_ms()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT meta_value FROM user_meta WHERE meta_key = ?",
                (MOBILE_OFFLINE_META_KEY,),
            ).fetchone()
            devices = self._parse_mobile_offline_devices(row["meta_value"] if row else None)
            if has_pack:
                clean_ids = sorted(
                    {gid for gid in (game_ids or []) if isinstance(gid, str) and SAFE_SLUG_RE.match(gid)}
                )
                devices[device_id] = {"gameIds": clean_ids, "updatedAt": ts}
                if len(devices) > MAX_MOBILE_OFFLINE_DEVICES:
                    ranked = sorted(
                        devices.items(),
                        key=lambda kv: kv[1].get("updatedAt", 0),
                        reverse=True,
                    )[:MAX_MOBILE_OFFLINE_DEVICES]
                    devices = dict(ranked)
            else:
                if device_id not in devices:
                    return self._summarize_mobile_offline_devices(devices)
                devices.pop(device_id, None)
            conn.execute(
                """
                INSERT INTO user_meta (meta_key, meta_value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(meta_key) DO UPDATE SET
                    meta_value = excluded.meta_value,
                    updated_at = excluded.updated_at
                """,
                (
                    MOBILE_OFFLINE_META_KEY,
                    json.dumps({"devices": devices}, ensure_ascii=False),
                    ts,
                ),
            )
            return self._summarize_mobile_offline_devices(devices)

    def update_items(
        self,
        game_id: str,
        items: list[tuple[str, bool]],
        last_stage: str | None = None,
    ) -> int:
        ts = now_ms()
        with self._lock, self._connect() as conn:
            if items:
                conn.executemany(
                    """
                    INSERT INTO checklist_state (game_id, item_id, checked, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(game_id, item_id) DO UPDATE SET
                        checked = excluded.checked,
                        updated_at = excluded.updated_at
                    """,
                    [(game_id, item_id, 1 if val else 0, ts) for item_id, val in items],
                )
            if last_stage is not None:
                conn.execute(
                    """
                    INSERT INTO user_meta (meta_key, meta_value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(meta_key) DO UPDATE SET
                        meta_value = excluded.meta_value,
                        updated_at = excluded.updated_at
                    """,
                    (f"last_stage:{game_id}", last_stage, ts),
                )
            conn.commit()
        return ts

    def export_all(self) -> dict[str, Any]:
        return {
            "version": 1,
            "exportedAt": now_ms(),
            "games": self.get_all_progress(),
        }

    def import_all(self, payload: dict[str, Any]) -> int:
        games = payload.get("games")
        if not isinstance(games, dict):
            raise ValueError("Invalid backup format: missing 'games' object.")
        ts = now_ms()
        count = 0
        with self._lock, self._connect() as conn:
            for gid, gdata in games.items():
                if not isinstance(gid, str) or not SAFE_SLUG_RE.match(gid):
                    continue
                if not isinstance(gdata, dict):
                    continue
                checked_map = gdata.get("checked", {})
                if isinstance(checked_map, dict):
                    rows = []
                    for iid, val in checked_map.items():
                        if isinstance(iid, str) and SAFE_ITEM_RE.match(iid):
                            rows.append((gid, iid, 1 if val else 0, ts))
                            count += 1
                    if rows:
                        conn.executemany(
                            """
                            INSERT INTO checklist_state (game_id, item_id, checked, updated_at)
                            VALUES (?, ?, ?, ?)
                            ON CONFLICT(game_id, item_id) DO UPDATE SET
                                checked = excluded.checked,
                                updated_at = excluded.updated_at
                            """,
                            rows,
                        )
                ls = gdata.get("lastStage")
                if isinstance(ls, str) and SAFE_STAGE_RE.match(ls):
                    conn.execute(
                        """
                        INSERT INTO user_meta (meta_key, meta_value, updated_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(meta_key) DO UPDATE SET
                            meta_value = excluded.meta_value,
                            updated_at = excluded.updated_at
                        """,
                        (f"last_stage:{gid}", ls, ts),
                    )
            conn.commit()
        return count


class FileFingerprintCache:
    """Thread-safe mtime+size keyed SHA-256 fingerprint cache for static & map assets."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: dict[Path, tuple[int, int, str, int]] = {}

    def get(self, path: Path) -> tuple[str, int]:
        st = path.stat()
        mtime_ns = st.st_mtime_ns
        size = st.st_size
        with self._lock:
            hit = self._cache.get(path)
            if hit and hit[0] == mtime_ns and hit[1] == size:
                return hit[2], hit[3]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
        mtime_sec = int(st.st_mtime)
        with self._lock:
            self._cache[path] = (mtime_ns, size, digest, mtime_sec)
        return digest, mtime_sec


class ContentRepository:
    def __init__(self, content_dir: Path, fingerprints: FileFingerprintCache | None = None) -> None:
        self.content_dir = content_dir
        self.fingerprints = fingerprints or FileFingerprintCache()
        self._lock = threading.Lock()
        self._json_cache: dict[Path, tuple[float, Any]] = {}

    def _read_json(self, path: Path) -> Any:
        st = path.stat()
        with self._lock:
            cached = self._json_cache.get(path)
            if cached and cached[0] == st.st_mtime:
                return cached[1]
        data = json.loads(path.read_text(encoding="utf-8"))
        with self._lock:
            self._json_cache[path] = (st.st_mtime, data)
        return data

    def asset_hash(self, game_id: str, rel_name: str) -> str | None:
        asset_path = self.resolve_asset(game_id, rel_name)
        if not asset_path:
            return None
        digest, _ = self.fingerprints.get(asset_path)
        return digest

    def media_hash(self, game_id: str, rel_name: str) -> str | None:
        media_path = self.resolve_media(game_id, rel_name)
        if not media_path:
            return None
        digest, _ = self.fingerprints.get(media_path)
        return digest

    def _enrich_floor_maps(self, game_id: str, maps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        enriched: list[dict[str, Any]] = []
        for m in maps:
            item = dict(m)
            fname = item.get("file")
            if isinstance(fname, str):
                h = self.media_hash(game_id, fname)
                if h:
                    item["hash"] = h
            enriched.append(item)
        return enriched

    def _enrich_maps(self, game_id: str, maps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        enriched: list[dict[str, Any]] = []
        for m in maps:
            item = dict(m)
            fname = item.get("file")
            if isinstance(fname, str):
                h = self.asset_hash(game_id, fname)
                if h:
                    item["hash"] = h
            vname = item.get("video")
            if isinstance(vname, str) and vname:
                vh = self.asset_hash(game_id, vname)
                if vh:
                    item["videoHash"] = vh
                else:
                    item.pop("video", None)
            enriched.append(item)
        return enriched

    def _resolve_dossier_path(self, game_id: str, meta: dict[str, Any] | None = None) -> Path | None:
        if not SAFE_SLUG_RE.match(game_id):
            return None
        game_dir = (self.content_dir / "games" / game_id).resolve()
        if not game_dir.is_dir():
            return None
        if meta is None:
            meta_file = game_dir / "game.json"
            if not meta_file.is_file():
                return None
            meta = self._read_json(meta_file)
        dossier_meta = meta.get("dossier")
        if not isinstance(dossier_meta, dict):
            return None
        rel_name = dossier_meta.get("file") or "dossier.json"
        if not isinstance(rel_name, str) or "/" in rel_name or "\\" in rel_name or ".." in rel_name or not rel_name:
            return None
        candidate = (game_dir / rel_name).resolve()
        if candidate.parent != game_dir or not candidate.is_file():
            return None
        return candidate

    def list_games(self) -> list[dict[str, Any]]:
        games_root = self.content_dir / "games"
        if not games_root.is_dir():
            return []
        result = []
        for entry in sorted(games_root.iterdir()):
            if not entry.is_dir() or not SAFE_SLUG_RE.match(entry.name):
                continue
            meta_file = entry / "game.json"
            if not meta_file.is_file():
                continue
            meta = self._read_json(meta_file)
            stages_dir = entry / "stages"
            published_stages = []
            all_checklist_items = []
            if stages_dir.is_dir():
                for sf in sorted(stages_dir.glob("*.json")):
                    sdata = self._read_json(sf)
                    items = sdata.get("checklist", [])
                    all_checklist_items.extend(items)
                    stage_maps = []
                    for m in sdata.get("maps", []):
                        fname = m.get("file")
                        if isinstance(fname, str):
                            h = self.asset_hash(entry.name, fname)
                            stage_maps.append({"file": fname, **({"hash": h} if h else {})})
                    stage_floor_maps = []
                    for fm in sdata.get("floorMaps", []):
                        fname = fm.get("file")
                        if isinstance(fname, str):
                            h = self.media_hash(entry.name, fname)
                            stage_floor_maps.append({"file": fname, **({"hash": h} if h else {})})
                    stage_summary = {
                        "id": sdata["id"],
                        "number": sdata.get("number", sdata["id"]),
                        "version": sdata.get("version", ""),
                        "badge": sdata.get("badge", ""),
                        "title": sdata["title"],
                        "subtitle": sdata.get("subtitle", ""),
                        "estimatedTime": sdata.get("estimatedTime", ""),
                        "checklistCount": len(items),
                        "itemIds": [it["id"] for it in items],
                        "updatedAt": sdata.get("updatedAt", ""),
                        "maps": stage_maps,
                    }
                    if stage_floor_maps:
                        stage_summary["floorMaps"] = stage_floor_maps
                    published_stages.append(stage_summary)
            cover_info = None
            cover_file = meta.get("cover")
            if isinstance(cover_file, str) and cover_file:
                ch = self.asset_hash(entry.name, cover_file)
                if ch:
                    cover_info = {"file": cover_file, "hash": ch}
            cover_video_info = None
            cv_file = meta.get("coverVideo")
            if not (isinstance(cv_file, str) and cv_file):
                cv_file = "cover.mp4"
            cvh = self.asset_hash(entry.name, cv_file)
            if cvh:
                cover_video_info = {"file": cv_file, "hash": cvh}
            dossier_info = None
            dpath = self._resolve_dossier_path(entry.name, meta)
            if dpath:
                d_hash, _ = self.fingerprints.get(dpath)
                d_raw = self._read_json(dpath)
                d_media = []
                seen_media: set[str] = set()
                for ch in d_raw.get("characters", []):
                    pf = ch.get("portrait")
                    if isinstance(pf, str) and pf and pf not in seen_media:
                        seen_media.add(pf)
                        mh = self.media_hash(entry.name, pf)
                        if mh:
                            d_media.append({"file": pf, "hash": mh})
                for ts in d_raw.get("twilightSheets", []):
                    tf = ts.get("file")
                    if isinstance(tf, str) and tf and tf not in seen_media:
                        seen_media.add(tf)
                        mh = self.media_hash(entry.name, tf)
                        if mh:
                            d_media.append({"file": tf, "hash": mh})
                for hm in d_raw.get("hubMaps", []):
                    hf = hm.get("file")
                    if isinstance(hf, str) and hf and hf not in seen_media:
                        seen_media.add(hf)
                        mh = self.media_hash(entry.name, hf)
                        if mh:
                            d_media.append({"file": hf, "hash": mh})
                dossier_info = {"hash": d_hash, "media": d_media}
            game_entry = {
                "id": entry.name,
                "meta": meta,
                "cover": cover_info,
                "coverVideo": cover_video_info,
                "publishedStages": published_stages,
                "allChecklist": [
                    {
                        "id": it["id"],
                        "metric": it.get("metric"),
                        "metricValue": it.get("metricValue", 1),
                    }
                    for it in all_checklist_items
                ],
            }
            if dossier_info:
                game_entry["dossierInfo"] = dossier_info
            result.append(game_entry)
        return result

    def get_game(self, game_id: str) -> dict[str, Any] | None:
        if not SAFE_SLUG_RE.match(game_id):
            return None
        for g in self.list_games():
            if g["id"] == game_id:
                return g
        return None

    def get_stage(self, game_id: str, stage_id: str) -> dict[str, Any] | None:
        if not SAFE_SLUG_RE.match(game_id) or not SAFE_STAGE_RE.match(stage_id):
            return None
        stage_file = self.content_dir / "games" / game_id / "stages" / f"{stage_id}.json"
        if not stage_file.is_file():
            return None
        raw = self._read_json(stage_file)
        out = dict(raw)
        if isinstance(raw.get("maps"), list):
            out["maps"] = self._enrich_maps(game_id, raw["maps"])
        if isinstance(raw.get("floorMaps"), list):
            out["floorMaps"] = self._enrich_floor_maps(game_id, raw["floorMaps"])
        cel_vid = raw.get("celebrationVideo")
        if isinstance(cel_vid, dict) and isinstance(cel_vid.get("file"), str):
            vh = self.asset_hash(game_id, cel_vid["file"])
            if vh:
                cmeta = dict(cel_vid)
                cmeta["hash"] = vh
                pfile = cmeta.get("poster")
                if isinstance(pfile, str) and pfile:
                    ph = self.asset_hash(game_id, pfile)
                    if ph:
                        cmeta["posterHash"] = ph
                out["celebrationVideo"] = cmeta
            else:
                out.pop("celebrationVideo", None)
        return out

    def get_dossier(self, game_id: str) -> dict[str, Any] | None:
        dossier_file = self._resolve_dossier_path(game_id)
        if not dossier_file:
            return None
        raw = self._read_json(dossier_file)
        out = dict(raw)
        if isinstance(raw.get("characters"), list):
            chars = []
            for ch in raw["characters"]:
                item = dict(ch)
                pf = item.get("portrait")
                if isinstance(pf, str) and pf:
                    ph = self.media_hash(game_id, pf)
                    if ph:
                        item["portraitHash"] = ph
                chars.append(item)
            out["characters"] = chars
        if isinstance(raw.get("twilightSheets"), list):
            sheets = []
            for ts in raw["twilightSheets"]:
                item = dict(ts)
                tf = item.get("file")
                if isinstance(tf, str) and tf:
                    th = self.media_hash(game_id, tf)
                    if th:
                        item["hash"] = th
                sheets.append(item)
            out["twilightSheets"] = sheets
        if isinstance(raw.get("hubMaps"), list):
            hmaps = []
            for hm in raw["hubMaps"]:
                item = dict(hm)
                hf = item.get("file")
                if isinstance(hf, str) and hf:
                    hh = self.media_hash(game_id, hf)
                    if hh:
                        item["hash"] = hh
                hmaps.append(item)
            out["hubMaps"] = hmaps
        return out

    def resolve_asset(self, game_id: str, rel_name: str) -> Path | None:
        if not SAFE_SLUG_RE.match(game_id):
            return None
        if "/" in rel_name or "\\" in rel_name or ".." in rel_name or not rel_name:
            return None
        base = (self.content_dir / "games" / game_id / "assets").resolve()
        candidate = (base / rel_name).resolve()
        if candidate.parent != base or not candidate.is_file():
            return None
        return candidate

    def resolve_media(self, game_id: str, rel_name: str) -> Path | None:
        if not SAFE_SLUG_RE.match(game_id):
            return None
        if "/" in rel_name or "\\" in rel_name or ".." in rel_name or not rel_name:
            return None
        base = (self.content_dir / "games" / game_id / "media").resolve()
        candidate = (base / rel_name).resolve()
        if candidate.parent != base or not candidate.is_file():
            return None
        return candidate


class GuideApp:
    def __init__(
        self,
        root_dir: Path,
        data_dir: Path,
        secure_cookie: bool = True,
        initial_passcode: str | None = None,
        http_req=None,
        start_library_scheduler: bool = False,
        cimd_fetcher=None,
        allow_insecure_cimd_for_test: bool = False,
    ) -> None:
        self.root_dir = root_dir.resolve()
        self.web_dir = self.root_dir / "web"
        self.fingerprints = FileFingerprintCache()
        self.content = ContentRepository(self.root_dir / "content", fingerprints=self.fingerprints)
        self.data_dir = data_dir.resolve()
        self.secrets = SecretStore(self.data_dir / "secrets.json")
        self.secrets.ensure_initialized(initial_passcode)
        self.db = ProgressDB(self.data_dir / "progress.db")
        shared_http = http_req or default_http_request
        self.library = LibrarySyncManager(
            data_dir=self.data_dir,
            db_path=self.db.db_path,
            http_req=shared_http,
            start_scheduler=start_library_scheduler,
            guides_provider=self.content.list_games,
        )
        self.ai = AIAssistantService(
            db_path=self.db.db_path,
            client=GeminiClient(http_req=shared_http),
        )
        self.mcp_oauth = MCPOAuthManager(
            db_path=self.db.db_path,
            secrets_store=self.secrets,
            cimd_fetcher=cimd_fetcher,
            allow_insecure_cimd_for_test=allow_insecure_cimd_for_test,
        )
        self.mcp = GuideMCPServer(self)
        self.limiter = RateLimiter()
        self.dcr_limiter = SlidingWindowLimiter(
            per_ip_limit=15,
            global_limit=60,
            window_seconds=3600,
        )
        self.secure_cookie = secure_cookie
        self.cookie_name = "__Host-guide_session" if secure_cookie else "guide_session"
        self.oauth_csrf_cookie_name = "__Host-guide_oauth_csrf" if secure_cookie else "guide_oauth_csrf"

    def get_ai_config(self) -> dict[str, Any]:
        return (self.library.config_store.load().get("ai_match") or {})

    def is_ai_configured(self) -> bool:
        return self.ai.client.is_configured(self.get_ai_config())
        self.secure_cookie = secure_cookie
        self.cookie_name = "__Host-guide_session" if secure_cookie else "guide_session"

    def close(self) -> None:
        self.library.stop_scheduler()


def make_handler(app: GuideApp):
    class GuideRequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stderr.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {self.client_address[0]} - {fmt % args}\n")

        def _client_ip(self) -> str:
            xff = self.headers.get("X-Forwarded-For", "")
            if xff:
                return xff.split(",")[0].strip()
            return self.client_address[0]

        def _get_cookie(self, name: str) -> str | None:
            raw = self.headers.get("Cookie")
            if not raw:
                return None
            c = cookies.SimpleCookie()
            try:
                c.load(raw)
            except cookies.CookieError:
                return None
            morsel = c.get(name)
            return morsel.value if morsel else None

        def _is_authenticated(self) -> bool:
            token = self._get_cookie(app.cookie_name)
            return app.secrets.verify_session(token)

        def _send_bytes(
            self,
            status: int,
            body: bytes,
            content_type: str,
            extra_headers: list[tuple[str, str]] | None = None,
            cache_control: str = "no-store",
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache_control)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "same-origin")
            has_conn_hdr = False
            if extra_headers:
                for k, v in extra_headers:
                    if k.lower() == "connection":
                        has_conn_hdr = True
                    self.send_header(k, v)
            if self.close_connection and not has_conn_hdr:
                self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _send_json(
            self,
            status: int,
            obj: Any,
            extra_headers: list[tuple[str, str]] | None = None,
        ) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, body, "application/json; charset=utf-8", extra_headers=extra_headers)

        def _send_unauthorized(self) -> None:
            self.close_connection = True
            self._send_json(401, {"error": "unauthorized"}, extra_headers=[("Connection", "close")])

        def _send_redirect(self, location: str, extra_headers: list[tuple[str, str]] | None = None) -> None:
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers:
                    self.send_header(k, v)
            self.end_headers()

        def _read_json_body(self, max_bytes: int = MAX_BODY_BYTES) -> dict[str, Any] | None:
            raw = self._read_raw_body(max_bytes=max_bytes)
            if not raw:
                return None
            try:
                parsed = json.loads(raw.decode("utf-8"))
                return parsed if isinstance(parsed, dict) else None
            except Exception:
                return None

        def _etag_matches(self, etag: str) -> bool:
            inm = self.headers.get("If-None-Match")
            if not inm:
                return False
            for raw_tag in inm.split(","):
                tag = raw_tag.strip()
                if tag == "*":
                    return True
                if tag.startswith("W/"):
                    tag = tag[2:].strip()
                if tag == etag:
                    return True
            return False

        def _not_modified_since(self, mtime_sec: int) -> bool:
            ims = self.headers.get("If-Modified-Since")
            if not ims:
                return False
            try:
                dt = parsedate_to_datetime(ims)
                if dt.tzinfo is None:
                    return False
                return mtime_sec <= int(dt.timestamp())
            except Exception:
                return False

        def _send_not_modified(self, cache_control: str, etag: str, last_mod: str) -> None:
            self.send_response(304)
            self.send_header("Cache-Control", cache_control)
            self.send_header("ETag", etag)
            self.send_header("Last-Modified", last_mod)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "same-origin")
            self.end_headers()

        def _parse_byte_range(self, range_header: str, total_size: int) -> tuple[int, int] | None:
            m = re.match(r"^bytes=(\d*)-(\d*)$", range_header.strip())
            if not m or total_size <= 0:
                return None
            start_s, end_s = m.group(1), m.group(2)
            if not start_s and not end_s:
                return None
            if start_s == "":
                suffix = int(end_s)
                if suffix <= 0:
                    return None
                return max(0, total_size - suffix), total_size - 1
            start = int(start_s)
            end = int(end_s) if end_s else total_size - 1
            if start >= total_size or end < start:
                return None
            return start, min(end, total_size - 1)

        def _send_file(
            self,
            path: Path,
            cache_control: str = "no-store",
            use_etag: bool = False,
            extra_headers: list[tuple[str, str]] | None = None,
        ) -> None:
            ctype, _ = mimetypes.guess_type(str(path))
            if not ctype:
                ctype = "application/octet-stream"
            if ctype.startswith("text/") or ctype in (
                "application/javascript",
                "application/manifest+json",
                "image/svg+xml",
            ):
                if "charset=" not in ctype:
                    ctype += "; charset=utf-8"
            headers_out: list[tuple[str, str]] = list(extra_headers or [])
            if use_etag:
                fhash, mtime_sec = app.fingerprints.get(path)
                etag = f'"{fhash}"'
                last_mod = formatdate(mtime_sec, usegmt=True)
                if self._etag_matches(etag) or (not self.headers.get("If-None-Match") and self._not_modified_since(mtime_sec)):
                    self._send_not_modified(cache_control, etag, last_mod)
                    return
                headers_out.extend([("ETag", etag), ("Last-Modified", last_mod)])
            is_media = ctype.startswith("video/")
            if is_media:
                headers_out.append(("Accept-Ranges", "bytes"))
            data = path.read_bytes()
            total = len(data)
            range_hdr = self.headers.get("Range") if is_media else None
            if range_hdr:
                br = self._parse_byte_range(range_hdr, total)
                if br is None:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start, end = br
                chunk = data[start:end + 1]
                self.send_response(206)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(chunk)))
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                self.send_header("Cache-Control", cache_control)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Referrer-Policy", "same-origin")
                for k, v in headers_out:
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(chunk)
                return
            self._send_bytes(
                200,
                data,
                ctype,
                extra_headers=headers_out or None,
                cache_control=cache_control,
            )

        def _send_cached_file(self, path: Path, query_v: str | None) -> None:
            fhash, _ = app.fingerprints.get(path)
            if query_v and query_v == fhash:
                cc = "private, max-age=31536000, immutable"
            else:
                cc = "private, no-cache"
            self._send_file(path, cache_control=cc, use_etag=True)

        def _send_index_html(self) -> None:
            html = (app.web_dir / "index.html").read_text(encoding="utf-8")
            for asset in ("styles.css", "ai.css", "app.js", "ai.js", "dossier.js", "home-hero.webp", "home-hero.mp4", "icon-180.png"):
                p = app.web_dir / asset
                if p.is_file():
                    h, _ = app.fingerprints.get(p)
                    html = html.replace(f'"/static/{asset}"', f'"/static/{asset}?v={h}"')
            self._send_bytes(200, html.encode("utf-8"), "text/html; charset=utf-8", cache_control="no-store")

        def _session_cookie_header(self, token: str, max_age: int) -> tuple[str, str]:
            parts = [
                f"{app.cookie_name}={token}",
                "Path=/",
                f"Max-Age={max_age}",
                "HttpOnly",
                "SameSite=Lax",
            ]
            if app.secure_cookie:
                parts.append("Secure")
            return ("Set-Cookie", "; ".join(parts))

        def _oauth_csrf_cookie_header(self, nonce: str, max_age: int) -> tuple[str, str]:
            parts = [
                f"{app.oauth_csrf_cookie_name}={nonce}",
                "Path=/",
                f"Max-Age={max_age}",
                "HttpOnly",
                "SameSite=Lax",
            ]
            if app.secure_cookie:
                parts.append("Secure")
            return ("Set-Cookie", "; ".join(parts))

        def _public_origin(self) -> str:
            return resolve_public_origin(self.headers, app.secure_cookie)

        @staticmethod
        def _mcp_cors_headers() -> list[tuple[str, str]]:
            return [
                ("Access-Control-Allow-Origin", "*"),
                ("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS"),
                (
                    "Access-Control-Allow-Headers",
                    "Authorization, Content-Type, Accept, Mcp-Protocol-Version, Mcp-Session-Id",
                ),
                ("Access-Control-Expose-Headers", "Mcp-Session-Id, WWW-Authenticate"),
                ("Access-Control-Max-Age", "600"),
            ]

        def _send_empty(
            self,
            status: int,
            extra_headers: list[tuple[str, str]] | None = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "same-origin")
            if extra_headers:
                for k, v in extra_headers:
                    self.send_header(k, v)
            self.end_headers()

        def _send_oauth_redirect(
            self,
            location: str,
            extra_headers: list[tuple[str, str]] | None = None,
        ) -> None:
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if extra_headers:
                for k, v in extra_headers:
                    self.send_header(k, v)
            self.end_headers()

        def _read_chunked_body(self, max_bytes: int) -> bytes | None:
            chunks: list[bytes] = []
            total = 0
            while True:
                size_line = self.rfile.readline(1024)
                if not size_line or not size_line.endswith(b"\n"):
                    self.close_connection = True
                    return None
                size_str = size_line.strip().split(b";", 1)[0].strip()
                try:
                    chunk_size = int(size_str, 16)
                except ValueError:
                    self.close_connection = True
                    return None
                if chunk_size < 0 or total + chunk_size > max_bytes:
                    self.close_connection = True
                    return None
                if chunk_size == 0:
                    while True:
                        trailer = self.rfile.readline(4096)
                        if not trailer:
                            self.close_connection = True
                            return None
                        if trailer in (b"\r\n", b"\n"):
                            break
                    return b"".join(chunks)
                data = self.rfile.read(chunk_size)
                if len(data) != chunk_size:
                    self.close_connection = True
                    return None
                crlf = self.rfile.read(2)
                if crlf != b"\r\n":
                    self.close_connection = True
                    return None
                chunks.append(data)
                total += chunk_size

        def _read_raw_body(self, max_bytes: int = MAX_BODY_BYTES) -> bytes | None:
            te = (self.headers.get("Transfer-Encoding") or "").lower()
            if "chunked" in te:
                return self._read_chunked_body(max_bytes)
            cl_raw = self.headers.get("Content-Length")
            if cl_raw is None:
                return b""
            try:
                length = int(cl_raw)
            except ValueError:
                self.close_connection = True
                return None
            if length < 0 or length > max_bytes:
                self.close_connection = True
                return None
            if length == 0:
                return b""
            data = self.rfile.read(length)
            if len(data) != length:
                self.close_connection = True
                return None
            return data

        def _read_form_or_json_params(self, max_bytes: int = 64 * 1024) -> dict[str, str] | None:
            raw = self._read_raw_body(max_bytes=max_bytes)
            if raw is None:
                return None
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            text = raw.decode("utf-8", errors="replace")
            if ctype == "application/json":
                try:
                    parsed = json.loads(text) if text.strip() else {}
                except Exception:
                    return None
                if not isinstance(parsed, dict):
                    return None
                return {str(k): "" if v is None else str(v) for k, v in parsed.items()}
            # Default: application/x-www-form-urlencoded (OAuth 2.1 standard)
            if not text.strip():
                return {}
            return {k: v for k, v in parse_qsl(text, keep_blank_values=True)}

        def _send_mcp_unauthorized(self, origin: str, error: str | None = None) -> None:
            if self.headers.get("Content-Length") or self.headers.get("Transfer-Encoding"):
                self.close_connection = True
            hdrs = list(self._mcp_cors_headers())
            hdrs.append(
                (
                    "WWW-Authenticate",
                    app.mcp_oauth.www_authenticate_header(origin, error=error),
                )
            )
            self._send_json(401, {"error": error or "unauthorized"}, extra_headers=hdrs)

        def _handle_mcp_get(self, origin: str) -> None:
            auth = app.mcp_oauth.authenticate_bearer(
                self.headers.get("Authorization"), f"{origin}/mcp"
            )
            if not auth:
                self._send_mcp_unauthorized(
                    origin,
                    error="invalid_token" if self.headers.get("Authorization") else None,
                )
                return
            hdrs = list(self._mcp_cors_headers())
            hdrs.append(("Allow", "POST, DELETE, OPTIONS"))
            self._send_json(
                405,
                {
                    "error": "method_not_allowed",
                    "message": "This MCP server runs in stateless Streamable HTTP mode; send JSON-RPC requests via POST /mcp.",
                },
                extra_headers=hdrs,
            )

        def _handle_mcp_post(self, origin: str) -> None:
            auth = app.mcp_oauth.authenticate_bearer(
                self.headers.get("Authorization"), f"{origin}/mcp"
            )
            if not auth:
                self._send_mcp_unauthorized(
                    origin,
                    error="invalid_token" if self.headers.get("Authorization") else None,
                )
                return
            raw = self._read_raw_body(max_bytes=MAX_MCP_BODY_BYTES)
            cors = self._mcp_cors_headers()
            if raw is None or not raw.strip():
                self._send_json(
                    400,
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error: empty or oversized body"}},
                    extra_headers=cors,
                )
                return
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json(
                    400,
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error: invalid JSON"}},
                    extra_headers=cors,
                )
                return
            try:
                status, result_obj = app.mcp.handle_jsonrpc(payload, auth, origin)
            except InsufficientScopeError as e:
                hdrs = list(cors)
                hdrs.append(
                    (
                        "WWW-Authenticate",
                        app.mcp_oauth.www_authenticate_header(
                            origin,
                            error="insufficient_scope",
                            error_description=str(e),
                            scope="guides:read guides:write offline_access",
                        ),
                    )
                )
                self._send_json(
                    403,
                    {"error": "insufficient_scope", "error_description": str(e)},
                    extra_headers=hdrs,
                )
                return
            if result_obj is None:
                self._send_empty(status, extra_headers=cors)
                return
            accept = (self.headers.get("Accept") or "").lower()
            if "text/event-stream" in accept and "application/json" not in accept and "*/*" not in accept:
                sse_body = f"event: message\ndata: {json.dumps(result_obj, ensure_ascii=False)}\n\n".encode("utf-8")
                self._send_bytes(
                    status,
                    sse_body,
                    "text/event-stream; charset=utf-8",
                    extra_headers=cors,
                    cache_control="no-store",
                )
                return
            self._send_json(status, result_obj, extra_headers=cors)

        def _handle_oauth_authorize_get(self, qs: dict[str, list[str]], origin: str) -> None:
            flat = {k: vals[0] for k, vals in qs.items() if vals}
            auth_req, redirect_err, fatal_err = app.mcp_oauth.validate_authorize_params(
                flat, origin, client_ip=self._client_ip()
            )
            if fatal_err:
                html_out = app.mcp_oauth.render_error_html(fatal_err).encode("utf-8")
                self._send_bytes(
                    400,
                    html_out,
                    "text/html; charset=utf-8",
                    extra_headers=[("Content-Security-Policy", OAUTH_AUTHORIZE_CSP)],
                    cache_control="no-store",
                )
                return
            if redirect_err:
                self._send_oauth_redirect(redirect_err)
                return
            assert auth_req is not None
            nonce, csrf_token = app.mcp_oauth.sign_csrf_bundle(auth_req)
            html_out = app.mcp_oauth.render_authorize_html(
                auth_req,
                csrf_token,
                is_logged_in=self._is_authenticated(),
            ).encode("utf-8")
            self._send_bytes(
                200,
                html_out,
                "text/html; charset=utf-8",
                extra_headers=[
                    ("Content-Security-Policy", OAUTH_AUTHORIZE_CSP),
                    self._oauth_csrf_cookie_header(nonce, OAUTH_CSRF_TTL_SECONDS),
                ],
                cache_control="no-store",
            )

        def _handle_oauth_authorize_post(self, origin: str) -> None:
            params = self._read_form_or_json_params()
            if not params:
                html_out = app.mcp_oauth.render_error_html("无效的授权表单提交。").encode("utf-8")
                self._send_bytes(
                    400,
                    html_out,
                    "text/html; charset=utf-8",
                    extra_headers=[("Content-Security-Policy", OAUTH_AUTHORIZE_CSP)],
                    cache_control="no-store",
                )
                return
            cookie_nonce = self._get_cookie(app.oauth_csrf_cookie_name)
            bundle = app.mcp_oauth.verify_csrf_bundle(cookie_nonce, params.get("csrf_token"))
            if not bundle:
                html_out = app.mcp_oauth.render_error_html(
                    "授权会话已过期或安全校验失败，请返回 ChatGPT 重新发起连接。"
                ).encode("utf-8")
                self._send_bytes(
                    400,
                    html_out,
                    "text/html; charset=utf-8",
                    extra_headers=[
                        ("Content-Security-Policy", OAUTH_AUTHORIZE_CSP),
                        self._oauth_csrf_cookie_header("", 0),
                    ],
                    cache_control="no-store",
                )
                return

            client = app.mcp_oauth.get_or_resolve_client(str(bundle["cid"]))
            redirect_uri = str(bundle["ru"])
            if not client or redirect_uri not in client["redirect_uris"]:
                html_out = app.mcp_oauth.render_error_html("客户端信息已失效，请重新发起授权。").encode("utf-8")
                self._send_bytes(
                    400,
                    html_out,
                    "text/html; charset=utf-8",
                    extra_headers=[
                        ("Content-Security-Policy", OAUTH_AUTHORIZE_CSP),
                        self._oauth_csrf_cookie_header("", 0),
                    ],
                    cache_control="no-store",
                )
                return

            state = str(bundle.get("st") or "")
            scope_str = str(bundle.get("sc") or "")
            auth_req = {
                "client": client,
                "client_id": client["client_id"],
                "redirect_uri": redirect_uri,
                "state": state,
                "code_challenge": str(bundle["cc"]),
                "code_challenge_method": "S256",
                "scope": scope_str,
                "scopes": [s for s in scope_str.split() if s],
                "resource": str(bundle.get("res") or f"{origin}/mcp"),
            }
            decision = (params.get("decision") or "").strip().lower()
            if decision != "approve":
                cb = app.mcp_oauth.build_callback_url(
                    redirect_uri,
                    origin,
                    error="access_denied",
                    error_description="The user denied the authorization request.",
                    state=state,
                )
                self._send_oauth_redirect(cb, extra_headers=[self._oauth_csrf_cookie_header("", 0)])
                return

            if not self._is_authenticated():
                ip = self._client_ip()
                blocked_secs = app.limiter.check_blocked(ip)
                if blocked_secs > 0:
                    new_nonce, new_csrf = app.mcp_oauth.sign_csrf_bundle(auth_req)
                    html_out = app.mcp_oauth.render_authorize_html(
                        auth_req,
                        new_csrf,
                        is_logged_in=False,
                        error_message=f"尝试次数过多，请 {blocked_secs} 秒后再试。",
                    ).encode("utf-8")
                    self._send_bytes(
                        429,
                        html_out,
                        "text/html; charset=utf-8",
                        extra_headers=[
                            ("Content-Security-Policy", OAUTH_AUTHORIZE_CSP),
                            self._oauth_csrf_cookie_header(new_nonce, OAUTH_CSRF_TTL_SECONDS),
                        ],
                        cache_control="no-store",
                    )
                    return
                passcode = params.get("passcode") or ""
                if not passcode or not app.secrets.verify_passcode(passcode):
                    app.limiter.record_failure(ip)
                    new_nonce, new_csrf = app.mcp_oauth.sign_csrf_bundle(auth_req)
                    html_out = app.mcp_oauth.render_authorize_html(
                        auth_req,
                        new_csrf,
                        is_logged_in=False,
                        error_message="专属口令不正确，请重新输入。",
                    ).encode("utf-8")
                    self._send_bytes(
                        401,
                        html_out,
                        "text/html; charset=utf-8",
                        extra_headers=[
                            ("Content-Security-Policy", OAUTH_AUTHORIZE_CSP),
                            self._oauth_csrf_cookie_header(new_nonce, OAUTH_CSRF_TTL_SECONDS),
                        ],
                        cache_control="no-store",
                    )
                    return
                app.limiter.record_success(ip)

            code = app.mcp_oauth.issue_authorization_code(
                client_id=auth_req["client_id"],
                redirect_uri=redirect_uri,
                scope=scope_str,
                resource=auth_req["resource"],
                code_challenge=auth_req["code_challenge"],
            )
            cb = app.mcp_oauth.build_callback_url(
                redirect_uri,
                origin,
                code=code,
                state=state,
            )
            self._send_oauth_redirect(cb, extra_headers=[self._oauth_csrf_cookie_header("", 0)])

        def do_OPTIONS(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if path in MCP_CORS_PATHS:
                self._send_empty(204, extra_headers=self._mcp_cors_headers())
                return
            self._send_empty(405)

        def do_HEAD(self) -> None:
            self.do_GET()

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            qs = parse_qs(parsed.query)

            if path == "/healthz":
                self._send_bytes(200, b"ok\n", "text/plain; charset=utf-8")
                return

            # Public OAuth 2.1 Discovery & MCP endpoints (protected via OAuth/Bearer rather than site cookies)
            if path in (
                "/.well-known/oauth-protected-resource",
                "/.well-known/oauth-protected-resource/mcp",
                "/.well-known/oauth-protected-resource/mcp/",
            ):
                origin = self._public_origin()
                self._send_json(
                    200,
                    app.mcp_oauth.protected_resource_metadata(origin),
                    extra_headers=self._mcp_cors_headers(),
                )
                return

            if path in ("/.well-known/oauth-authorization-server", "/.well-known/openid-configuration"):
                origin = self._public_origin()
                self._send_json(
                    200,
                    app.mcp_oauth.authorization_server_metadata(origin),
                    extra_headers=self._mcp_cors_headers(),
                )
                return

            if path == "/oauth/authorize":
                self._handle_oauth_authorize_get(qs, self._public_origin())
                return

            if path in ("/mcp", "/mcp/"):
                self._handle_mcp_get(self._public_origin())
                return

            if path == "/login":
                if self._is_authenticated():
                    self._send_redirect("/")
                    return
                html = (app.web_dir / "login.html").read_text(encoding="utf-8")
                for asset in ("login-bg.webp", "login-bg.mp4"):
                    p = app.web_dir / asset
                    if p.is_file():
                        h, _ = app.fingerprints.get(p)
                        html = html.replace(f'"/{asset}"', f'"/{asset}?v={h}"')
                self._send_bytes(200, html.encode("utf-8"), "text/html; charset=utf-8", cache_control="no-store")
                return

            # Narrow public allowlist strictly for decorative login-screen ambiance (no game/private data)
            if path in ("/login-bg.webp", "/login-bg.mp4"):
                target = (app.web_dir / path.lstrip("/")).resolve()
                if not target.is_file():
                    self._send_json(404, {"error": "not_found"})
                    return
                req_v = qs.get("v", [None])[0]
                self._send_cached_file(target, req_v)
                return

            # Full-site private auth gate
            if not self._is_authenticated():
                if path.startswith("/api/"):
                    self._send_json(401, {"error": "unauthorized"})
                else:
                    self._send_redirect("/login")
                return

            if path == "/" or path == "/index.html":
                self._send_index_html()
                return

            if path == "/sw.js":
                target = (app.web_dir / "sw.js").resolve()
                if not target.is_file():
                    self._send_json(404, {"error": "not_found"})
                    return
                self._send_file(
                    target,
                    cache_control="private, no-cache",
                    use_etag=True,
                    extra_headers=[("Service-Worker-Allowed", "/")],
                )
                return

            if path == "/manifest.webmanifest":
                target = (app.web_dir / "manifest.webmanifest").resolve()
                if not target.is_file():
                    self._send_json(404, {"error": "not_found"})
                    return
                self._send_file(target, cache_control="private, no-cache", use_etag=True)
                return

            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                if "/" in rel or "\\" in rel or ".." in rel or not rel:
                    self._send_json(404, {"error": "not_found"})
                    return
                target = (app.web_dir / rel).resolve()
                if target.parent != app.web_dir.resolve() or not target.is_file():
                    self._send_json(404, {"error": "not_found"})
                    return
                req_v = qs.get("v", [None])[0]
                self._send_cached_file(target, req_v)
                return

            m_asset = re.match(r"^/content/([a-z0-9_-]+)/assets/([^/]+)$", path)
            if m_asset:
                asset_path = app.content.resolve_asset(m_asset.group(1), m_asset.group(2))
                if not asset_path:
                    self._send_json(404, {"error": "not_found"})
                    return
                req_v = qs.get("v", [None])[0]
                self._send_cached_file(asset_path, req_v)
                return

            m_gmedia = re.match(r"^/content/([a-z0-9_-]+)/media/([^/]+)$", path)
            if m_gmedia:
                media_path = app.content.resolve_media(m_gmedia.group(1), m_gmedia.group(2))
                if not media_path:
                    self._send_json(404, {"error": "not_found"})
                    return
                req_v = qs.get("v", [None])[0]
                self._send_cached_file(media_path, req_v)
                return

            m_cover = re.match(r"^/library-covers/([^/]+)$", path)
            if m_cover:
                item_id = m_cover.group(1)
                game_rec = app.library.db.get_game(item_id)
                if not game_rec or not game_rec.get("coverUrl"):
                    self._send_json(404, {"error": "cover_not_found"})
                    return
                cover_path, actual_key = app.library.covers.get_cover(
                    game_rec, app.library.steam, app.library.db
                )
                if not cover_path or not cover_path.is_file():
                    self._send_json(404, {"error": "cover_unavailable"})
                    return
                req_v = qs.get("v", [None])[0]
                cc = (
                    "private, max-age=31536000, immutable"
                    if (req_v and req_v == actual_key)
                    else "private, no-cache"
                )
                self._send_file(cover_path, cache_control=cc, use_etag=True)
                return

            m_aw_icon = re.match(r"^/library-award-icons/([^/]+)/([^/]+)$", path)
            if m_aw_icon:
                icon_path, actual_key = app.library.get_award_icon(m_aw_icon.group(1), m_aw_icon.group(2))
                if not icon_path or not icon_path.is_file():
                    self._send_json(404, {"error": "icon_not_found"})
                    return
                req_v = qs.get("v", [None])[0]
                cc = (
                    "private, max-age=31536000, immutable"
                    if (req_v and req_v == actual_key)
                    else "private, no-cache"
                )
                self._send_file(icon_path, cache_control=cc, use_etag=True)
                return

            m_media = re.match(r"^/library-media/([^/]+)/(\d+)$", path)
            if m_media:
                size = "full" if qs.get("size", ["thumb"])[0] == "full" else "thumb"
                media_path, actual_key = app.library.get_dossier_media(m_media.group(1), m_media.group(2), size=size)
                if not media_path or not media_path.is_file():
                    self._send_json(404, {"error": "media_not_found"})
                    return
                req_v = qs.get("v", [None])[0]
                cc = (
                    "private, max-age=31536000, immutable"
                    if (req_v and req_v == actual_key)
                    else "private, no-cache"
                )
                self._send_file(media_path, cache_control=cc, use_etag=True)
                return

            m_ps_plus_cover = re.match(r"^/ps-plus-covers/([0-9]+)$", path)
            if m_ps_plus_cover:
                concept_id = m_ps_plus_cover.group(1)
                locale = qs.get("locale", [None])[0]
                cover_path, actual_key = app.library.ps_plus.get_cover(concept_id, locale=locale)
                if not cover_path or not cover_path.is_file():
                    self._send_json(404, {"error": "cover_unavailable"})
                    return
                req_v = qs.get("v", [None])[0]
                cc = (
                    "private, max-age=31536000, immutable"
                    if (req_v and req_v == actual_key)
                    else "private, no-cache"
                )
                self._send_file(cover_path, cache_control=cc, use_etag=True)
                return

            if path == "/api/bootstrap":
                games = app.content.list_games()
                all_prog = app.db.get_all_progress()
                out_games = []
                for g in games:
                    gid = g["id"]
                    p = all_prog.get(gid, {"checked": {}, "lastUpdated": 0})
                    out_games.append(
                        {
                            "id": gid,
                            "meta": g["meta"],
                            "cover": g.get("cover"),
                            "coverVideo": g.get("coverVideo"),
                            **({"dossierInfo": g["dossierInfo"]} if g.get("dossierInfo") else {}),
                            "publishedStages": g["publishedStages"],
                            "allChecklist": g["allChecklist"],
                            "checked": p.get("checked", {}),
                            "lastStage": p.get("lastStage"),
                            "lastUpdated": p.get("lastUpdated", 0),
                        }
                    )
                lib_snap = app.library.get_library_snapshot(include_hidden=False, include_languages=False)
                self._send_json(
                    200,
                    {
                        "games": out_games,
                        "librarySummary": {
                            "stats": lib_snap["stats"],
                            "syncState": lib_snap["syncState"],
                        },
                        "aiConfigured": app.is_ai_configured(),
                        "mobileOffline": app.db.get_mobile_offline_state(),
                        "serverTime": now_ms(),
                    },
                )
                return

            if path == "/api/ai/status":
                ai_cfg = app.get_ai_config()
                self._send_json(
                    200,
                    {
                        "configured": app.ai.client.is_configured(ai_cfg),
                        "provider": str(ai_cfg.get("provider") or "gemini").strip().lower(),
                    },
                )
                return

            if path == "/api/ai/awards/cache":
                game_id = str(qs.get("gameId", [""])[0] or "").strip()
                if not game_id:
                    self._send_json(400, {"error": "missing_game_id"})
                    return
                plan = app.ai.cache.get("award_plan", game_id)
                prefix = f"{game_id}:"
                raw_lookups = app.ai.cache.list_prefix("award_lookup", prefix)
                lookups = {k[len(prefix):]: v for k, v in raw_lookups.items()}
                raw_hints = app.ai.cache.list_prefix("award_hint", prefix)
                cached_hint_ids = [k[len(prefix):] for k in raw_hints.keys()]
                self._send_json(
                    200,
                    {
                        "plan": plan,
                        "lookups": lookups,
                        "cachedHintIds": cached_hint_ids,
                    },
                )
                return

            if path == "/api/library":
                include_hidden = qs.get("includeHidden", ["1"])[0] != "0"
                ps_locale = qs.get("psLocale", [None])[0]
                self._send_json(
                    200,
                    app.library.get_library_snapshot(
                        include_hidden=include_hidden, ps_locale=ps_locale
                    ),
                )
                return

            if path == "/api/library/ps-languages":
                locale = qs.get("locale", [None])[0]
                self._send_json(200, app.library.get_ps_library_languages(locale=locale))
                return

            if path == "/api/library/config":
                self._send_json(
                    200,
                    {
                        "config": app.library.config_store.public_summary(),
                        "syncState": app.library.db.get_sync_state(),
                    },
                )
                return

            if path == "/api/library/ps-plus":
                locale = qs.get("locale", [None])[0]
                force_refresh = qs.get("refresh", ["0"])[0] == "1"
                try:
                    data = app.library.ps_plus.get_catalog(locale=locale, force_refresh=force_refresh)
                except SyncError as e:
                    self._send_json(502, {"error": "ps_plus_fetch_failed", "message": str(e)})
                    return
                self._send_json(200, data)
                return

            if path == "/api/library/ps-plus/languages":
                locale = qs.get("locale", [None])[0]
                self._send_json(200, app.library.ps_plus.get_languages_snapshot(locale=locale))
                return

            m_lib_detail = re.match(r"^/api/library/games/([^/]+)/detail$", path)
            if m_lib_detail:
                force_refresh = qs.get("refresh", ["0"])[0] == "1"
                force_translate = qs.get("translate", ["0"])[0] == "1"
                ps_locale = qs.get("psLocale", [None])[0]
                detail = app.library.get_game_detail(
                    m_lib_detail.group(1),
                    force_refresh=force_refresh,
                    force_translate=force_translate,
                    ps_locale=ps_locale,
                )
                if not detail:
                    self._send_json(404, {"error": "library_game_not_found"})
                    return
                self._send_json(200, detail)
                return

            m_lib_dossier = re.match(r"^/api/library/games/([^/]+)/dossier$", path)
            if m_lib_dossier:
                force_refresh = qs.get("refresh", ["0"])[0] == "1"
                force_translate = qs.get("translate", ["0"])[0] == "1"
                dossier = app.library.get_game_dossier(
                    m_lib_dossier.group(1), force_refresh=force_refresh, force_translate=force_translate
                )
                if dossier is None:
                    self._send_json(404, {"error": "library_game_not_found"})
                    return
                self._send_json(200, {"dossier": dossier})
                return

            m_game = re.match(r"^/api/games/([a-z0-9_-]+)$", path)
            if m_game:
                gid = m_game.group(1)
                g = app.content.get_game(gid)
                if not g:
                    self._send_json(404, {"error": "game_not_found"})
                    return
                checked, last_ts = app.db.get_game_progress(gid)
                self._send_json(
                    200,
                    {
                        "id": gid,
                        "meta": g["meta"],
                        "cover": g.get("cover"),
                        "coverVideo": g.get("coverVideo"),
                        **({"dossierInfo": g["dossierInfo"]} if g.get("dossierInfo") else {}),
                        "publishedStages": g["publishedStages"],
                        "allChecklist": g["allChecklist"],
                        "checked": checked,
                        "lastStage": app.db.get_last_stage(gid),
                        "lastUpdated": last_ts,
                    },
                )
                return

            m_stage = re.match(r"^/api/games/([a-z0-9_-]+)/stages/([a-zA-Z0-9_-]+)$", path)
            if m_stage:
                gid, sid = m_stage.group(1), m_stage.group(2)
                sdata = app.content.get_stage(gid, sid)
                if not sdata:
                    self._send_json(404, {"error": "stage_not_found"})
                    return
                checked, last_ts = app.db.get_game_progress(gid)
                self._send_json(
                    200,
                    {
                        "stage": sdata,
                        "checked": checked,
                        "lastUpdated": last_ts,
                    },
                )
                return

            m_dossier = re.match(r"^/api/games/([a-z0-9_-]+)/dossier$", path)
            if m_dossier:
                gid = m_dossier.group(1)
                ddata = app.content.get_dossier(gid)
                if not ddata:
                    self._send_json(404, {"error": "dossier_not_found"})
                    return
                self._send_json(200, {"dossier": ddata})
                return

            m_prog = re.match(r"^/api/progress/([a-z0-9_-]+)$", path)
            if m_prog:
                gid = m_prog.group(1)
                if not app.content.get_game(gid):
                    self._send_json(404, {"error": "game_not_found"})
                    return
                since = 0
                if "since" in qs:
                    try:
                        since = int(qs["since"][0])
                    except ValueError:
                        since = 0
                checked, last_ts = app.db.get_game_progress(gid)
                if since > 0 and last_ts <= since:
                    self._send_json(200, {"changed": False, "lastUpdated": last_ts})
                else:
                    self._send_json(
                        200,
                        {
                            "changed": True,
                            "lastUpdated": last_ts,
                            "checked": checked,
                            "lastStage": app.db.get_last_stage(gid),
                        },
                    )
                return

            if path == "/api/export":
                exported = app.db.export_all()
                exported["version"] = 2
                exported["libraryGames"] = app.library.db.export_games()
                self._send_json(200, exported)
                return

            self._send_json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)

            if path == "/oauth/register":
                ip = self._client_ip()
                allowed, retry_after = app.dcr_limiter.allow(ip)
                if not allowed:
                    self.close_connection = True
                    hdrs = list(self._mcp_cors_headers())
                    hdrs.append(("Retry-After", str(retry_after)))
                    self._send_json(
                        429,
                        {"error": "too_many_requests", "error_description": f"Retry after {retry_after}s"},
                        extra_headers=hdrs,
                    )
                    return
                body = self._read_json_body(max_bytes=64 * 1024)
                if not isinstance(body, dict):
                    self._send_json(
                        400,
                        {"error": "invalid_client_metadata", "error_description": "Expected JSON object."},
                        extra_headers=self._mcp_cors_headers(),
                    )
                    return
                status, resp = app.mcp_oauth.register_client(body)
                self._send_json(status, resp, extra_headers=self._mcp_cors_headers())
                return

            if path == "/oauth/authorize":
                self._handle_oauth_authorize_post(self._public_origin())
                return

            if path == "/oauth/token":
                params = self._read_form_or_json_params()
                cors = list(self._mcp_cors_headers())
                cors.append(("Pragma", "no-cache"))
                if params is None:
                    self._send_json(
                        400,
                        {"error": "invalid_request", "error_description": "Malformed token request body."},
                        extra_headers=cors,
                    )
                    return
                status, resp = app.mcp_oauth.handle_token_request(
                    params,
                    self.headers.get("Authorization"),
                    self._public_origin(),
                    client_ip=self._client_ip(),
                )
                if status == 401:
                    cors.append(("WWW-Authenticate", 'Basic realm="game-guides-hub"'))
                self._send_json(status, resp, extra_headers=cors)
                return

            if path == "/oauth/revoke":
                params = self._read_form_or_json_params() or {}
                app.mcp_oauth.revoke_token(params.get("token") or "")
                self._send_json(200, {"ok": True}, extra_headers=self._mcp_cors_headers())
                return

            if path in ("/mcp", "/mcp/"):
                self._handle_mcp_post(self._public_origin())
                return

            if path == "/api/login":
                ip = self._client_ip()
                blocked_secs = app.limiter.check_blocked(ip)
                if blocked_secs > 0:
                    self._send_json(
                        429,
                        {"error": "too_many_attempts", "retryAfter": blocked_secs},
                    )
                    return
                body = self._read_json_body()
                passcode = body.get("passcode", "") if body else ""
                if not isinstance(passcode, str) or not passcode:
                    self._send_json(400, {"error": "missing_passcode"})
                    return
                if not app.secrets.verify_passcode(passcode):
                    app.limiter.record_failure(ip)
                    self._send_json(401, {"error": "invalid_passcode"})
                    return
                app.limiter.record_success(ip)
                token = app.secrets.sign_session()
                self._send_json(
                    200,
                    {"ok": True},
                    extra_headers=[self._session_cookie_header(token, SESSION_TTL_SECONDS)],
                )
                return

            if path == "/api/logout":
                self._send_json(
                    200,
                    {"ok": True},
                    extra_headers=[self._session_cookie_header("", 0)],
                )
                return

            if not self._is_authenticated():
                self._send_unauthorized()
                return

            if path == "/api/offline/mobile-status":
                body = self._read_json_body()
                if not isinstance(body, dict):
                    self._send_json(400, {"error": "invalid_json"})
                    return
                device_id = body.get("deviceId")
                has_pack = body.get("hasPack")
                if not isinstance(device_id, str) or not SAFE_DEVICE_ID_RE.match(device_id):
                    self._send_json(400, {"error": "invalid_device_id"})
                    return
                if not isinstance(has_pack, bool):
                    self._send_json(400, {"error": "invalid_has_pack"})
                    return
                raw_gids = body.get("gameIds", [])
                if not isinstance(raw_gids, list) or len(raw_gids) > 200:
                    self._send_json(400, {"error": "invalid_game_ids"})
                    return
                valid_gids = [
                    gid for gid in raw_gids
                    if isinstance(gid, str) and SAFE_SLUG_RE.match(gid) and app.content.get_game(gid)
                ]
                if has_pack and not valid_gids:
                    self._send_json(400, {"error": "empty_game_ids"})
                    return
                summary = app.db.update_mobile_offline_device(
                    device_id,
                    has_pack=has_pack,
                    game_ids=valid_gids if has_pack else [],
                )
                self._send_json(200, {"ok": True, "mobileOffline": summary})
                return

            m_prog = re.match(r"^/api/progress/([a-z0-9_-]+)$", path)
            if m_prog:
                gid = m_prog.group(1)
                if not app.content.get_game(gid):
                    self._send_json(404, {"error": "game_not_found"})
                    return
                body = self._read_json_body()
                if not body:
                    self._send_json(400, {"error": "invalid_json"})
                    return
                raw_items = body.get("items", [])
                if not isinstance(raw_items, list) or len(raw_items) > 500:
                    self._send_json(400, {"error": "invalid_items"})
                    return
                updates: list[tuple[str, bool]] = []
                for it in raw_items:
                    if not isinstance(it, dict):
                        continue
                    iid = it.get("id")
                    val = it.get("checked")
                    if isinstance(iid, str) and SAFE_ITEM_RE.match(iid) and isinstance(val, bool):
                        updates.append((iid, val))
                last_stage = body.get("lastStage")
                if last_stage is not None:
                    if not isinstance(last_stage, str) or not SAFE_STAGE_RE.match(last_stage):
                        self._send_json(400, {"error": "invalid_stage"})
                        return
                ts = app.db.update_items(gid, updates, last_stage=last_stage)
                self._send_json(200, {"ok": True, "lastUpdated": ts, "updated": len(updates)})
                return

            if path == "/api/import":
                body = self._read_json_body()
                if not body:
                    self._send_json(400, {"error": "invalid_json"})
                    return
                try:
                    count = app.db.import_all(body)
                except ValueError as e:
                    self._send_json(400, {"error": str(e)})
                    return
                lib_imported = 0
                if isinstance(body.get("libraryGames"), list):
                    lib_imported = app.library.db.import_games(body["libraryGames"])
                self._send_json(200, {"ok": True, "imported": count, "libraryImported": lib_imported})
                return

            if path == "/api/library/config":
                body = self._read_json_body()
                if not body:
                    self._send_json(400, {"error": "invalid_json"})
                    return
                app.library.config_store.update(body)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "config": app.library.config_store.public_summary(),
                        "syncState": app.library.db.get_sync_state(),
                    },
                )
                return

            if path == "/api/library/ai/models":
                body = self._read_json_body()
                if not isinstance(body, dict):
                    self._send_json(400, {"error": "invalid_json"})
                    return
                provider = str(body.get("provider") or "gemini").strip().lower()
                if provider not in ("gemini", "openai"):
                    self._send_json(400, {"error": "invalid_provider"})
                    return
                api_key = body.get("apiKey") if isinstance(body.get("apiKey"), str) else ""
                base_url = body.get("baseUrl") if isinstance(body.get("baseUrl"), str) else None
                try:
                    res = app.library.list_ai_models(
                        provider=provider, api_key=api_key, base_url=base_url
                    )
                except SyncError as e:
                    self._send_json(400, {"error": str(e)})
                    return
                self._send_json(200, {"ok": True, **res})
                return

            if path == "/api/library/sync":
                body = self._read_json_body() or {}
                raw_providers = body.get("providers")
                providers = None
                if isinstance(raw_providers, list):
                    providers = [p for p in raw_providers if isinstance(p, str) and p in LIBRARY_PLATFORMS]
                    if not providers:
                        self._send_json(400, {"error": "invalid_providers"})
                        return
                ps_locale = body.get("psLocale") if isinstance(body.get("psLocale"), str) else None
                results = app.library.sync_providers(providers)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "results": results,
                        "snapshot": app.library.get_library_snapshot(include_hidden=True, ps_locale=ps_locale),
                    },
                )
                return

            if path == "/api/library/auto-match":
                body = self._read_json_body() or {}
                raw_use_ai = body.get("useAi")
                use_ai = raw_use_ai if isinstance(raw_use_ai, bool) else None
                ps_locale = body.get("psLocale") if isinstance(body.get("psLocale"), str) else None
                result = app.library.auto_match_guides(use_ai=use_ai)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "result": result,
                        "snapshot": app.library.get_library_snapshot(include_hidden=True, ps_locale=ps_locale),
                    },
                )
                return

            if path == "/api/library/localize-titles":
                body = self._read_json_body() or {}
                platform = str(body.get("platform") or "all").strip().lower()
                force = bool(body.get("force", False))
                ps_locale = body.get("psLocale") if isinstance(body.get("psLocale"), str) else None
                try:
                    limit = int(body.get("limit") or 70)
                except (TypeError, ValueError):
                    limit = 70
                try:
                    result = app.library.localize_game_titles(
                        platform=platform, limit=limit, force=force
                    )
                except SyncError as e:
                    self._send_json(400, {"error": str(e)})
                    return
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "result": result,
                        "snapshot": app.library.get_library_snapshot(include_hidden=True, ps_locale=ps_locale),
                    },
                )
                return

            if path == "/api/library/import/exophase":
                body = self._read_json_body()
                if not body:
                    self._send_json(400, {"error": "invalid_json"})
                    return
                ps_locale = body.get("psLocale") if isinstance(body.get("psLocale"), str) else None
                payload = body.get("payload")
                if payload is None and isinstance(body.get("rawText"), str):
                    try:
                        payload = json.loads(body["rawText"])
                    except Exception:
                        self._send_json(400, {"error": "粘贴内容不是合法的 JSON 格式。"})
                        return
                if payload is None:
                    payload = body
                try:
                    result = app.library.import_exophase_json(payload)
                except SyncError as e:
                    self._send_json(400, {"error": str(e)})
                    return
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "result": result,
                        "snapshot": app.library.get_library_snapshot(include_hidden=True, ps_locale=ps_locale),
                    },
                )
                return

            if path == "/api/library/ps-plus/languages/sync":
                body = self._read_json_body() or {}
                locale = body.get("locale") if isinstance(body.get("locale"), str) else None
                force = bool(body.get("force", False))
                res = app.library.ps_plus.sync_languages(locale=locale, force=force, blocking=False)
                self._send_json(200, {"ok": True, **res})
                return

            if path == "/api/library/ps-languages/sync":
                body = self._read_json_body() or {}
                locale = body.get("locale") if isinstance(body.get("locale"), str) else None
                force = bool(body.get("force", False))
                raw_ids = body.get("gameIds")
                game_ids = None
                if isinstance(raw_ids, list):
                    game_ids = [str(x).strip() for x in raw_ids if isinstance(x, str) and x.strip()][:50]
                # Allow blocking wait strictly for small on-demand detail page refreshes (<=3 games)
                wait = bool(body.get("wait", False)) and bool(game_ids) and len(game_ids) <= 3
                res = app.library.sync_ps_library_languages(
                    locale=locale, game_ids=game_ids, force=force, blocking=wait
                )
                self._send_json(200, {"ok": True, **res})
                return

            if path == "/api/library/games":
                body = self._read_json_body()
                if not body:
                    self._send_json(400, {"error": "invalid_json"})
                    return
                guide_id = str(body.get("guideId") or "").strip()
                if guide_id and not app.content.get_game(guide_id):
                    self._send_json(400, {"error": "guide_not_found"})
                    return
                try:
                    created = app.library.db.create_manual_game(body)
                except ValueError as e:
                    self._send_json(400, {"error": str(e)})
                    return
                if not created.get("guideId"):
                    try:
                        app.library.auto_match_guides(use_ai=False)
                        created = app.library.db.get_game(created["id"]) or created
                    except Exception:
                        pass
                if created.get("platform") == "ps5":
                    ps_locale = body.get("psLocale") if isinstance(body.get("psLocale"), str) else None
                    app.library.ps_languages.attach_library_languages([created], locale=ps_locale)
                self._send_json(201, {"ok": True, "game": created})
                return

            m_lib_game = re.match(r"^/api/library/games/([^/]+)$", path)
            if m_lib_game:
                self._handle_update_library_game(m_lib_game.group(1))
                return

            if path.startswith("/api/ai/"):
                self._handle_ai_post(path)
                return

            self._send_json(404, {"error": "not_found"})

        def _handle_ai_post(self, path: str) -> None:
            max_bytes = MAX_AI_BODY_BYTES if path == "/api/ai/guide/ask" else MAX_BODY_BYTES
            body = self._read_json_body(max_bytes=max_bytes)
            if body is None:
                self._send_json(400, {"error": "请求内容无效或图片过大（单张不超过 3MB）。"})
                return
            ai_cfg = app.get_ai_config()

            try:
                if path == "/api/ai/guide/ask":
                    game_id = str(body.get("gameId") or "").strip()
                    stage_id = str(body.get("stageId") or "").strip()
                    game = app.content.get_game(game_id)
                    stage = app.content.get_stage(game_id, stage_id) if game else None
                    if not game or not stage:
                        self._send_json(404, {"error": "未找到对应攻略或阶段。"})
                        return
                    checked, _ = app.db.get_game_progress(game_id)
                    res = app.ai.guide_ask(
                        game,
                        stage,
                        checked,
                        str(body.get("question") or ""),
                        ai_cfg,
                        images=body.get("images"),
                        use_search=bool(body.get("useSearch", True)),
                    )
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/ai/guide/tts":
                    game_id = str(body.get("gameId") or "").strip()
                    stage_id = str(body.get("stageId") or "").strip()
                    game = app.content.get_game(game_id)
                    stage = app.content.get_stage(game_id, stage_id) if game else None
                    if not game or not stage:
                        self._send_json(404, {"error": "未找到对应攻略或阶段。"})
                        return
                    checked, _ = app.db.get_game_progress(game_id)
                    res = app.ai.guide_tts(game, stage, checked, ai_cfg)
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/ai/guide/audit-maps":
                    game_id = str(body.get("gameId") or "").strip()
                    stage_id = str(body.get("stageId") or "").strip()
                    game = app.content.get_game(game_id)
                    stage = app.content.get_stage(game_id, stage_id) if game else None
                    if not game or not stage:
                        self._send_json(404, {"error": "未找到对应攻略或阶段。"})
                        return
                    game_dir = app.content.content_dir / "games" / game_id
                    res = app.ai.audit_stage_maps(game, game_dir, stage, ai_cfg)
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/ai/guide/draft-version":
                    game_id = str(body.get("gameId") or "").strip()
                    game = app.content.get_game(game_id)
                    if not game:
                        self._send_json(404, {"error": "未找到对应攻略。"})
                        return
                    res = app.ai.draft_version_notes(
                        game,
                        ai_cfg,
                        version_hint=str(body.get("versionHint") or ""),
                        force=bool(body.get("force", False)),
                    )
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/ai/awards/lookup":
                    game_id = str(body.get("gameId") or "").strip()
                    award_id = str(body.get("awardId") or "").strip()
                    game = app.library.db.get_game(game_id)
                    awards_payload = app.library.db.get_cached_awards(game_id)
                    if not game or not awards_payload:
                        self._send_json(404, {"error": "未找到该游戏的奖杯/成就缓存，请先打开详情页加载。"})
                        return
                    award = next((x for x in (awards_payload.get("items") or []) if str(x.get("id")) == award_id), None)
                    if not award:
                        self._send_json(404, {"error": "未找到指定奖杯/成就。"})
                        return
                    res = app.ai.award_lookup(game, award, ai_cfg, force=bool(body.get("force", False)))
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/ai/awards/hint":
                    game_id = str(body.get("gameId") or "").strip()
                    award_id = str(body.get("awardId") or "").strip()
                    try:
                        level = int(body.get("level") or 1)
                    except (TypeError, ValueError):
                        level = 1
                    game = app.library.db.get_game(game_id)
                    awards_payload = app.library.db.get_cached_awards(game_id)
                    if not game or not awards_payload:
                        self._send_json(404, {"error": "未找到该游戏的奖杯/成就缓存。"})
                        return
                    award = next((x for x in (awards_payload.get("items") or []) if str(x.get("id")) == award_id), None)
                    if not award:
                        self._send_json(404, {"error": "未找到指定奖杯/成就。"})
                        return
                    res = app.ai.award_hint(game, award, level, ai_cfg, force=bool(body.get("force", False)))
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/ai/awards/plan":
                    game_id = str(body.get("gameId") or "").strip()
                    game = app.library.db.get_game(game_id)
                    awards_payload = app.library.db.get_cached_awards(game_id)
                    if not game or not awards_payload:
                        self._send_json(404, {"error": "未找到该游戏的奖杯/成就缓存。"})
                        return
                    dossier = app.library.db.get_cached_dossier(game_id)
                    res = app.ai.award_plan(
                        game,
                        awards_payload,
                        ai_cfg,
                        dossier=dossier,
                        force=bool(body.get("force", False)),
                    )
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/ai/library/recommend":
                    games = app.library.db.list_games(include_hidden=False)
                    dossiers = app.library.db.list_all_cached_dossiers()
                    res = app.ai.recommend_tonight(
                        games,
                        dossiers,
                        str(body.get("scenario") or "quick45"),
                        ai_cfg,
                        custom_query=str(body.get("query") or ""),
                    )
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/ai/library/semantic-filter":
                    games = app.library.db.list_games(include_hidden=False)
                    dossiers = app.library.db.list_all_cached_dossiers()
                    res = app.ai.semantic_filter(
                        games,
                        dossiers,
                        str(body.get("query") or ""),
                        ai_cfg,
                    )
                    self._send_json(200, {"ok": True, **res})
                    return

                if path == "/api/ai/library/report":
                    games = app.library.db.list_games(include_hidden=False)
                    awards_map = app.library.db.list_all_cached_awards()
                    res = app.ai.play_report(
                        games,
                        awards_map,
                        ai_cfg,
                        period=str(body.get("period") or "month"),
                        force=bool(body.get("force", False)),
                    )
                    self._send_json(200, {"ok": True, **res})
                    return

                self._send_json(404, {"error": "not_found"})
            except SyncError as e:
                self._send_json(400, {"error": str(e)})
                return
            except Exception as e:
                sys.stderr.write(f"[ai-assistant] error handling {path}: {e}\n")
                self._send_json(500, {"error": "AI 服务暂时不可用，请稍后重试。"})
                return

        def _handle_update_library_game(self, item_id: str) -> None:
            body = self._read_json_body()
            if not body:
                self._send_json(400, {"error": "invalid_json"})
                return
            guide_id = body.get("guideId")
            if isinstance(guide_id, str) and guide_id.strip() and not app.content.get_game(guide_id.strip()):
                self._send_json(400, {"error": "guide_not_found"})
                return
            try:
                updated = app.library.db.update_game(item_id, body)
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return
            if not updated:
                self._send_json(404, {"error": "library_game_not_found"})
                return
            if updated.get("platform") == "ps5":
                ps_locale = body.get("psLocale") if isinstance(body.get("psLocale"), str) else None
                app.library.ps_languages.attach_library_languages([updated], locale=ps_locale)
            self._send_json(200, {"ok": True, "game": updated})

        def do_PATCH(self) -> None:
            if not self._is_authenticated():
                self._send_unauthorized()
                return
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            m_lib_game = re.match(r"^/api/library/games/([^/]+)$", path)
            if m_lib_game:
                self._handle_update_library_game(m_lib_game.group(1))
                return
            self._send_json(404, {"error": "not_found"})

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if path in ("/mcp", "/mcp/"):
                origin = self._public_origin()
                auth = app.mcp_oauth.authenticate_bearer(
                    self.headers.get("Authorization"), f"{origin}/mcp"
                )
                if not auth:
                    self._send_mcp_unauthorized(
                        origin,
                        error="invalid_token" if self.headers.get("Authorization") else None,
                    )
                    return
                self._send_empty(204, extra_headers=self._mcp_cors_headers())
                return
            if not self._is_authenticated():
                self._send_unauthorized()
                return
            qs = parse_qs(parsed.query)
            m_lib_game = re.match(r"^/api/library/games/([^/]+)$", path)
            if m_lib_game:
                hard = qs.get("hard", ["0"])[0] == "1"
                ok, action = app.library.db.delete_game(m_lib_game.group(1), hard=hard)
                if not ok:
                    self._send_json(404, {"error": "library_game_not_found"})
                    return
                self._send_json(200, {"ok": True, "action": action})
                return
            self._send_json(404, {"error": "not_found"})

    return GuideRequestHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="Game Guides Hub server")
    parser.add_argument("--host", default=os.environ.get("GUIDE_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("GUIDE_PORT", "18080")))
    parser.add_argument(
        "--root",
        default=os.environ.get("GUIDE_ROOT", str(Path(__file__).resolve().parent.parent)),
    )
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("GUIDE_DATA_DIR", str(Path(__file__).resolve().parent.parent / ".data")),
    )
    parser.add_argument(
        "--insecure-cookie",
        action="store_true",
        default=os.environ.get("GUIDE_SECURE_COOKIE", "1") == "0",
        help="Disable Secure flag on cookies (local HTTP development only)",
    )
    parser.add_argument("--set-passcode", default=None, help="Set or update passcode and exit")
    parser.add_argument(
        "--create-mcp-token",
        default=None,
        metavar="NAME",
        help="Create a static MCP Bearer token (printed once) and exit",
    )
    parser.add_argument(
        "--mcp-token-scope",
        choices=("read", "readwrite"),
        default="readwrite",
        help="Scope for --create-mcp-token (default: readwrite)",
    )
    parser.add_argument(
        "--mcp-token-days",
        type=int,
        default=0,
        help="Expiry in days for --create-mcp-token (0 = never expires)",
    )
    parser.add_argument(
        "--list-mcp-tokens",
        action="store_true",
        help="List static MCP Bearer tokens and exit",
    )
    parser.add_argument(
        "--revoke-mcp-token",
        default=None,
        metavar="ID_OR_NAME",
        help="Revoke a static MCP Bearer token by ID or name and exit",
    )
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    if args.set_passcode is not None:
        store = SecretStore(data_dir / "secrets.json")
        store.set_passcode(args.set_passcode)
        print(f"Passcode updated in {store.path}")
        return

    if args.create_mcp_token is not None:
        mgr = MCPOAuthManager(data_dir / "progress.db", secrets_store=None)
        rec = mgr.create_static_token(
            args.create_mcp_token,
            scope_mode=args.mcp_token_scope,
            days=args.mcp_token_days,
        )
        print(f"Created static MCP token (save it now; plaintext will not be shown again):")
        print(f"  ID:      {rec['id']}")
        print(f"  Name:    {rec['name']}")
        print(f"  Scope:   {rec['scope']}")
        print(f"  Expires: {rec['expires_at'] or 'never'}")
        print(f"  Token:   {rec['token']}")
        return

    if args.list_mcp_tokens:
        mgr = MCPOAuthManager(data_dir / "progress.db", secrets_store=None)
        tokens = mgr.list_static_tokens()
        if not tokens:
            print("No static MCP tokens.")
            return
        for t in tokens:
            status = "revoked" if t["revoked"] else "active"
            print(
                f"{t['id']}  name={t['name']}  scope={t['scope']}  status={status}  "
                f"expires={t['expires_at'] or 'never'}  last_used={t['last_used_at'] or 0}"
            )
        return

    if args.revoke_mcp_token is not None:
        mgr = MCPOAuthManager(data_dir / "progress.db", secrets_store=None)
        cnt = mgr.revoke_static_token(args.revoke_mcp_token)
        print(f"Revoked {cnt} static MCP token(s).")
        return

    app = GuideApp(
        root_dir=Path(args.root),
        data_dir=data_dir,
        secure_cookie=not args.insecure_cookie,
        initial_passcode=os.environ.get("GUIDE_PASSCODE"),
        start_library_scheduler=True,
    )
    httpd = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    print(f"Game Guides Hub listening on http://{args.host}:{args.port} (root={app.root_dir}, data={app.data_dir})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.close()
        httpd.server_close()


if __name__ == "__main__":
    main()
