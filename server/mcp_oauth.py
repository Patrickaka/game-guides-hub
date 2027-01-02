#!/usr/bin/env python3
"""
Zero-dependency OAuth 2.1 Authorization Server + Static Bearer Token Manager
for Game Guides Hub MCP integration (ChatGPT Connectors / Developer Mode / API).

Implements:
- RFC 9728 Protected Resource Metadata (/.well-known/oauth-protected-resource[/mcp])
- RFC 8414 Authorization Server Metadata (/.well-known/oauth-authorization-server)
- RFC 7591 Dynamic Client Registration (POST /oauth/register) with sliding-window rate limits
- Client ID Metadata Documents (CIMD) discovery with DNS-pinning anti-SSRF direct TLS connect
- RFC 9207 Authorization Server Issuer Identification (`iss` query param on callbacks)
- RFC 8707 Resource Indicators (`resource` binding to /mcp)
- OAuth 2.1 mandatory PKCE (S256), single-transaction atomic code/refresh rotation with
  exact family-level replay revocation, and RFC 7009 token revocation.
- Optional CLI-managed static Bearer tokens (stored strictly as SHA-256 hashes).
"""

from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import html as html_lib
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import sqlite3
import ssl
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable


SUPPORTED_SCOPES = ("guides:read", "guides:write", "offline_access")
DEFAULT_SCOPES = ("guides:read", "guides:write", "offline_access")
SCOPE_DESCRIPTIONS = {
    "guides:read": "读取全部游戏攻略、终极档案、收集进度与个人游戏库",
    "guides:write": "勾选/取消收集清单项，更新游戏库游玩状态与备注",
    "offline_access": "自动续期访问令牌，避免在 ChatGPT 中频繁重新授权",
}

AUTH_CODE_TTL_SECONDS = 300  # 5 minutes validity
AUTH_CODE_RETENTION_SECONDS = 3600  # keep burned codes 1 hour for exact replay detection
ACCESS_TOKEN_TTL_SECONDS = 3600  # 1 hour
REFRESH_TOKEN_TTL_SECONDS = 90 * 24 * 3600  # 90 days
OAUTH_CSRF_TTL_SECONDS = 600  # 10 minutes
CIMD_CACHE_TTL_SECONDS = 3600  # 1 hour
CIMD_MAX_BYTES = 64 * 1024
MAX_DCR_CLIENTS = 200
MAX_CIMD_CLIENTS = 100
STATIC_TOKEN_TOUCH_INTERVAL = 60

SAFE_HOST_RE = re.compile(
    r"^(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*|\[[0-9a-fA-F:]+\])(?::\d{1,5})?$"
)
PKCE_CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43,128}$")
PKCE_VERIFIER_RE = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")
LOCALHOST_HOSTS = {"localhost", "127.0.0.1", "::1"}
CGNAT_V4_NET = ipaddress.ip_network("100.64.0.0/10")


class SlidingWindowLimiter:
    """Thread-safe per-IP + global sliding-window limiter with periodic bucket pruning."""

    def __init__(
        self,
        *,
        per_ip_limit: int,
        global_limit: int,
        window_seconds: int,
        max_buckets: int = 2048,
    ) -> None:
        self.per_ip_limit = per_ip_limit
        self.global_limit = global_limit
        self.window_seconds = window_seconds
        self.max_buckets = max_buckets
        self._lock = threading.Lock()
        self._per_ip: dict[str, list[float]] = {}
        self._global: list[float] = []
        self._last_prune: float = 0.0

    def allow(self, key: str) -> tuple[bool, int]:
        """Consume one slot if permitted; return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            self._global = [t for t in self._global if t > cutoff]
            if len(self._global) >= self.global_limit:
                retry = max(1, int(self._global[0] + self.window_seconds - now) + 1)
                return False, retry

            if now - self._last_prune >= 60.0 or len(self._per_ip) > self.max_buckets:
                stale = [k for k, arr in self._per_ip.items() if not arr or arr[-1] <= cutoff]
                for k in stale:
                    self._per_ip.pop(k, None)
                if len(self._per_ip) > self.max_buckets:
                    oldest = sorted(self._per_ip.items(), key=lambda kv: kv[1][-1])
                    for k, _ in oldest[: len(self._per_ip) - self.max_buckets]:
                        self._per_ip.pop(k, None)
                self._last_prune = now

            arr = [t for t in self._per_ip.get(key, []) if t > cutoff]
            if len(arr) >= self.per_ip_limit:
                self._per_ip[key] = arr
                retry = max(1, int(arr[0] + self.window_seconds - now) + 1)
                return False, retry

            arr.append(now)
            self._per_ip[key] = arr
            self._global.append(now)
            return True, 0


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _pkce_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _normalize_netloc(scheme: str, raw_netloc: str) -> str:
    parsed = urllib.parse.urlsplit(f"{scheme}://{raw_netloc}")
    host = (parsed.hostname or "").lower()
    if not host:
        return ""
    try:
        port = parsed.port
    except ValueError:
        return ""
    if ":" in host and not host.startswith("["):
        host_fmt = f"[{host}]"
    else:
        host_fmt = host
    if port is None or (scheme == "https" and port == 443) or (scheme == "http" and port == 80):
        return host_fmt
    return f"{host_fmt}:{port}"


def normalize_resource(url: str | None) -> str:
    if not url or not isinstance(url, str):
        return ""
    s = url.strip()
    if not s:
        return ""
    parsed = urllib.parse.urlsplit(s)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https") or not parsed.netloc:
        return ""
    netloc = _normalize_netloc(scheme, parsed.netloc)
    if not netloc:
        return ""
    path = parsed.path.rstrip("/")
    return urllib.parse.urlunsplit((scheme, netloc, path, "", ""))


def resource_matches(candidate: str | None, expected_mcp_resource: str) -> bool:
    """Accept exact /mcp match (ignoring trailing slash & default ports) or bare origin."""
    if not candidate:
        return True
    norm_cand = normalize_resource(candidate)
    norm_exp = normalize_resource(expected_mcp_resource)
    if not norm_cand or not norm_exp:
        return False
    if norm_cand == norm_exp:
        return True
    exp_parts = urllib.parse.urlsplit(norm_exp)
    bare_origin = f"{exp_parts.scheme}://{exp_parts.netloc}"
    return norm_cand == bare_origin


def is_valid_redirect_uri(uri: str) -> bool:
    if not isinstance(uri, str) or not uri or len(uri) > 1024:
        return False
    if "#" in uri:
        return False
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in uri):
        return False
    parsed = urllib.parse.urlsplit(uri)
    if parsed.username is not None or parsed.password is not None:
        return False
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    try:
        _ = parsed.port
    except ValueError:
        return False
    if scheme == "https":
        return True
    if scheme == "http" and host in LOCALHOST_HOSTS:
        return True
    return False


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if isinstance(ip, ipaddress.IPv4Address) and ip in CGNAT_V4_NET:
        return False
    return bool(
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def _resolve_verified_public_cimd_target(url: str) -> tuple[str, str, str] | None:
    """
    Validate CIMD URL syntax, resolve DNS once, verify EVERY resolved IP is strictly public,
    and return (hostname, pinned_ip_str, request_path_with_query) for direct TLS connection.
    """
    if not isinstance(url, str) or len(url) > 1024:
        return None
    if "#" in url or any(ord(c) < 0x20 or ord(c) == 0x7F for c in url):
        return None
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port not in (None, 443):
        return None
    host = parsed.hostname.lower()
    if host in LOCALHOST_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        return None
    if not parsed.path or parsed.path == "/":
        # CIMD spec requires a non-root path component
        return None

    req_path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    try:
        ip = ipaddress.ip_address(host)
        if not _is_public_ip(ip):
            return None
        return host, str(ip), req_path
    except ValueError:
        pass

    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return None
    if not infos:
        return None

    pinned_ip = ""
    for _, _, _, _, sockaddr in infos:
        try:
            ip = ipaddress.ip_address(sockaddr[0])
        except ValueError:
            return None
        if not _is_public_ip(ip):
            return None
        if not pinned_ip:
            pinned_ip = str(ip)
    if not pinned_ip:
        return None
    return host, pinned_ip, req_path


def is_public_https_url(url: str) -> bool:
    """Validate that a CIMD client_id URL is HTTPS:443 and resolves strictly to global public IPs."""
    return _resolve_verified_public_cimd_target(url) is not None


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect directly to a pre-validated IP while verifying TLS SNI & cert against the real hostname."""

    def __init__(
        self,
        *,
        pinned_ip: str,
        server_hostname: str,
        port: int = 443,
        timeout: float = 5.0,
        context: ssl.SSLContext | None = None,
    ) -> None:
        super().__init__(pinned_ip, port=port, timeout=timeout, context=context)
        self._server_hostname = server_hostname

    def connect(self) -> None:
        sock = socket.create_connection((self.host, self.port), self.timeout, self.source_address)
        self.sock = self._context.wrap_socket(sock, server_hostname=self._server_hostname)


def _default_cimd_fetch(url: str) -> tuple[int, bytes]:
    target = _resolve_verified_public_cimd_target(url)
    if target is None:
        raise ValueError("CIMD URL failed public HTTPS validation")
    hostname, pinned_ip, req_path = target
    ctx = ssl.create_default_context()
    conn = _PinnedHTTPSConnection(
        pinned_ip=pinned_ip,
        server_hostname=hostname,
        port=443,
        timeout=5.0,
        context=ctx,
    )
    try:
        conn.request(
            "GET",
            req_path,
            headers={
                "Host": hostname,
                "Accept": "application/json",
                "User-Agent": "GameGuidesHub-MCP-OAuth/1.0",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        # Disallow redirects completely (prevents redirect-to-internal SSRF)
        if resp.status != 200:
            return resp.status, b""
        raw = resp.read(CIMD_MAX_BYTES + 1)
        if len(raw) > CIMD_MAX_BYTES:
            raise ValueError("CIMD document exceeds maximum allowed size")
        return resp.status, raw
    finally:
        conn.close()


def resolve_public_origin(headers: Any, secure_cookie: bool) -> str:
    env_origin = (os.environ.get("GUIDE_PUBLIC_ORIGIN") or "").strip().rstrip("/")
    if env_origin:
        parsed = urllib.parse.urlsplit(env_origin)
        scheme = parsed.scheme.lower()
        if scheme in ("http", "https") and parsed.netloc:
            netloc = _normalize_netloc(scheme, parsed.netloc)
            if netloc:
                return f"{scheme}://{netloc}"

    # Use rightmost value for X-Forwarded-* headers appended by our reverse proxy (Caddy)
    raw_proto_hdr = headers.get("X-Forwarded-Proto") or ""
    proto_parts = [p.strip().lower() for p in raw_proto_hdr.split(",") if p.strip()]
    raw_proto = proto_parts[-1] if proto_parts else ""
    if raw_proto not in ("http", "https"):
        raw_proto = "https" if secure_cookie else "http"

    raw_host_hdr = headers.get("X-Forwarded-Host") or headers.get("Host") or ""
    host_parts = [h.strip() for h in raw_host_hdr.split(",") if h.strip()]
    raw_host = host_parts[-1] if host_parts else ""
    if not raw_host or not SAFE_HOST_RE.match(raw_host):
        raw_host = "127.0.0.1:18080"
    norm_host = _normalize_netloc(raw_proto, raw_host) or "127.0.0.1:18080"
    return f"{raw_proto}://{norm_host}"


def parse_scopes(raw_scope: str | None) -> list[str]:
    """Filter requested scopes to supported set; default to read+write+offline when empty."""
    if raw_scope is None or not str(raw_scope).strip():
        return list(DEFAULT_SCOPES)
    seen: list[str] = []
    for tok in str(raw_scope).split():
        if tok in SUPPORTED_SCOPES and tok not in seen:
            seen.append(tok)
    if not seen:
        return list(DEFAULT_SCOPES)
    # Write implies read capability for smoother tool workflows
    if "guides:write" in seen and "guides:read" not in seen:
        seen.insert(0, "guides:read")
    return seen


@dataclass(frozen=True)
class AuthContext:
    kind: str  # "oauth" | "static"
    subject: str
    scopes: frozenset[str]
    resource: str = ""
    token_id: str = ""

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes


class MCPOAuthManager:
    """SQLite-backed OAuth 2.1 + Static Bearer Token store & protocol engine."""

    def __init__(
        self,
        db_path: Path,
        secrets_store: Any,
        cimd_fetcher: Callable[[str], tuple[int, bytes]] | None = None,
        allow_insecure_cimd_for_test: bool = False,
        cimd_limiter: SlidingWindowLimiter | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.secrets = secrets_store
        self._cimd_fetcher = cimd_fetcher or _default_cimd_fetch
        self._allow_insecure_cimd_for_test = allow_insecure_cimd_for_test
        self._cimd_limiter = cimd_limiter or SlidingWindowLimiter(
            per_ip_limit=15,
            global_limit=60,
            window_seconds=600,
        )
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
                CREATE TABLE IF NOT EXISTS mcp_oauth_clients (
                    client_id TEXT PRIMARY KEY,
                    client_name TEXT NOT NULL,
                    redirect_uris TEXT NOT NULL,
                    token_endpoint_auth_method TEXT NOT NULL DEFAULT 'none',
                    client_secret_hash TEXT NOT NULL DEFAULT '',
                    client_type TEXT NOT NULL DEFAULT 'dcr',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS mcp_oauth_codes (
                    code_hash TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL,
                    redirect_uri TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    resource TEXT NOT NULL,
                    code_challenge TEXT NOT NULL,
                    code_challenge_method TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0,
                    family_id TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS mcp_oauth_tokens (
                    token_hash TEXT PRIMARY KEY,
                    token_type TEXT NOT NULL,
                    family_id TEXT NOT NULL,
                    client_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    resource TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_mcp_tokens_family
                    ON mcp_oauth_tokens (family_id);
                CREATE INDEX IF NOT EXISTS idx_mcp_tokens_expires
                    ON mcp_oauth_tokens (expires_at);
                CREATE TABLE IF NOT EXISTS mcp_static_tokens (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    scope TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    last_used_at INTEGER NOT NULL DEFAULT 0,
                    expires_at INTEGER NOT NULL DEFAULT 0,
                    revoked INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            # Forward-compatible migration for existing DBs created before family_id column
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(mcp_oauth_codes)").fetchall()}
            if "family_id" not in cols:
                conn.execute("ALTER TABLE mcp_oauth_codes ADD COLUMN family_id TEXT NOT NULL DEFAULT ''")

    def _signing_key_bytes(self) -> bytes:
        data = self.secrets._reload_if_needed()
        return bytes.fromhex(data["signing_key"])

    # ---- Discovery metadata ----

    def protected_resource_metadata(self, origin: str) -> dict[str, Any]:
        return {
            "resource": f"{origin}/mcp",
            "authorization_servers": [origin],
            "scopes_supported": list(SUPPORTED_SCOPES),
            "bearer_methods_supported": ["header"],
            "resource_name": "Patrick 的冒险手札 MCP",
        }

    def authorization_server_metadata(self, origin: str) -> dict[str, Any]:
        return {
            "issuer": origin,
            "authorization_endpoint": f"{origin}/oauth/authorize",
            "token_endpoint": f"{origin}/oauth/token",
            "registration_endpoint": f"{origin}/oauth/register",
            "revocation_endpoint": f"{origin}/oauth/revoke",
            "revocation_endpoint_auth_methods_supported": [
                "none",
                "client_secret_post",
                "client_secret_basic",
            ],
            "response_types_supported": ["code"],
            "response_modes_supported": ["query"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": [
                "none",
                "client_secret_post",
                "client_secret_basic",
            ],
            "code_challenge_methods_supported": ["S256"],
            "scopes_supported": list(SUPPORTED_SCOPES),
            "authorization_response_iss_parameter_supported": True,
            "client_id_metadata_document_supported": True,
        }

    def www_authenticate_header(
        self,
        origin: str,
        error: str | None = None,
        error_description: str | None = None,
        scope: str = "guides:read guides:write offline_access",
    ) -> str:
        parts = [
            'realm="game-guides-hub"',
            f'resource_metadata="{origin}/.well-known/oauth-protected-resource/mcp"',
        ]
        if scope:
            parts.append(f'scope="{scope}"')
        if error:
            parts.append(f'error="{error}"')
        if error_description:
            safe_desc = error_description.replace('"', "'")
            parts.append(f'error_description="{safe_desc}"')
        return "Bearer " + ", ".join(parts)

    # ---- Client Registration (DCR + CIMD) ----

    @staticmethod
    def _prune_inactive_clients(conn: sqlite3.Connection, client_type: str, cap: int, now: int) -> None:
        """Prune stale clients beyond cap while never evicting clients with active tokens."""
        conn.execute(
            """
            DELETE FROM mcp_oauth_clients
            WHERE client_type = ?
              AND client_id NOT IN (
                  SELECT DISTINCT client_id FROM mcp_oauth_tokens
                  WHERE revoked = 0 AND expires_at > ?
              )
              AND client_id NOT IN (
                  SELECT client_id FROM mcp_oauth_clients
                  WHERE client_type = ?
                  ORDER BY updated_at DESC
                  LIMIT ?
              )
            """,
            (client_type, now, client_type, cap),
        )

    def register_client(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        raw_uris = payload.get("redirect_uris")
        if not isinstance(raw_uris, list) or not raw_uris or len(raw_uris) > 20:
            return 400, {
                "error": "invalid_redirect_uri",
                "error_description": "redirect_uris must be a non-empty list of valid URIs.",
            }
        clean_uris: list[str] = []
        for u in raw_uris:
            if not isinstance(u, str) or not is_valid_redirect_uri(u):
                return 400, {
                    "error": "invalid_redirect_uri",
                    "error_description": f"Invalid redirect_uri: {u!r}",
                }
            if u not in clean_uris:
                clean_uris.append(u)

        auth_method = str(payload.get("token_endpoint_auth_method") or "none").strip()
        if auth_method not in ("none", "client_secret_post", "client_secret_basic"):
            return 400, {
                "error": "invalid_client_metadata",
                "error_description": "Unsupported token_endpoint_auth_method.",
            }

        client_name = str(payload.get("client_name") or "MCP Client").strip()[:120] or "MCP Client"
        client_id = f"ggh_cli_{secrets.token_urlsafe(18)}"
        client_secret = ""
        client_secret_hash = ""
        if auth_method != "none":
            client_secret = f"ggh_sec_{secrets.token_urlsafe(24)}"
            client_secret_hash = _sha256_hex(client_secret)

        now = int(time.time())
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO mcp_oauth_clients (
                    client_id, client_name, redirect_uris,
                    token_endpoint_auth_method, client_secret_hash,
                    client_type, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'dcr', ?, ?)
                """,
                (
                    client_id,
                    client_name,
                    json.dumps(clean_uris, ensure_ascii=False),
                    auth_method,
                    client_secret_hash,
                    now,
                    now,
                ),
            )
            self._prune_inactive_clients(conn, "dcr", MAX_DCR_CLIENTS, now)

        resp: dict[str, Any] = {
            "client_id": client_id,
            "client_name": client_name,
            "redirect_uris": clean_uris,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": auth_method,
            "client_id_issued_at": now,
        }
        if client_secret:
            resp["client_secret"] = client_secret
            resp["client_secret_expires_at"] = 0
        return 201, resp

    def get_or_resolve_client(self, client_id: str, *, client_ip: str = "internal") -> dict[str, Any] | None:
        if not isinstance(client_id, str) or not client_id.strip():
            return None
        cid = client_id.strip()
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM mcp_oauth_clients WHERE client_id = ?",
                (cid,),
            ).fetchone()
            if row:
                rec = self._client_row_to_dict(row)
                if rec["client_type"] != "cimd" or (now - rec["updated_at"]) < CIMD_CACHE_TTL_SECONDS:
                    return rec

        # Support Client ID Metadata Documents (CIMD) for HTTPS URL client_ids
        if cid.startswith("https://") or (self._allow_insecure_cimd_for_test and cid.startswith("http://")):
            allowed, _ = self._cimd_limiter.allow(client_ip)
            if not allowed:
                return None
            return self._fetch_and_cache_cimd(cid)
        return None

    def _fetch_and_cache_cimd(self, client_id_url: str) -> dict[str, Any] | None:
        if not self._allow_insecure_cimd_for_test and not is_public_https_url(client_id_url):
            return None
        try:
            status, raw = self._cimd_fetcher(client_id_url)
        except Exception:
            return None
        if status != 200 or not raw or len(raw) > CIMD_MAX_BYTES:
            return None
        try:
            doc = json.loads(raw.decode("utf-8"))
        except Exception:
            return None
        if not isinstance(doc, dict):
            return None
        if doc.get("client_id") != client_id_url:
            return None
        raw_uris = doc.get("redirect_uris")
        if not isinstance(raw_uris, list) or not raw_uris or len(raw_uris) > 20:
            return None
        clean_uris = [u for u in raw_uris if isinstance(u, str) and is_valid_redirect_uri(u)]
        if len(clean_uris) != len(raw_uris):
            return None
        auth_method = str(doc.get("token_endpoint_auth_method") or "none").strip()
        raw_supported = doc.get("token_endpoint_auth_methods_supported")
        supported_methods = (
            [str(m).strip() for m in raw_supported if isinstance(m, str)]
            if isinstance(raw_supported, list)
            else []
        )
        if auth_method != "none" and "none" not in supported_methods:
            return None
        parsed_cid = urllib.parse.urlsplit(client_id_url)
        fallback_name = parsed_cid.hostname or "MCP Client"
        client_name = str(doc.get("client_name") or fallback_name).strip()[:120] or fallback_name
        now = int(time.time())
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO mcp_oauth_clients (
                    client_id, client_name, redirect_uris,
                    token_endpoint_auth_method, client_secret_hash,
                    client_type, created_at, updated_at
                ) VALUES (?, ?, ?, 'none', '', 'cimd', ?, ?)
                ON CONFLICT(client_id) DO UPDATE SET
                    client_name = excluded.client_name,
                    redirect_uris = excluded.redirect_uris,
                    updated_at = excluded.updated_at
                """,
                (client_id_url, client_name, json.dumps(clean_uris, ensure_ascii=False), now, now),
            )
            self._prune_inactive_clients(conn, "cimd", MAX_CIMD_CLIENTS, now)
            row = conn.execute(
                "SELECT * FROM mcp_oauth_clients WHERE client_id = ?",
                (client_id_url,),
            ).fetchone()
            return self._client_row_to_dict(row) if row else None

    @staticmethod
    def _client_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        try:
            uris = json.loads(row["redirect_uris"])
            if not isinstance(uris, list):
                uris = []
        except Exception:
            uris = []
        return {
            "client_id": row["client_id"],
            "client_name": row["client_name"],
            "redirect_uris": uris,
            "token_endpoint_auth_method": row["token_endpoint_auth_method"],
            "client_secret_hash": row["client_secret_hash"],
            "client_type": row["client_type"],
            "created_at": int(row["created_at"]),
            "updated_at": int(row["updated_at"]),
        }

    # ---- Authorize CSRF & Request Validation ----

    def validate_authorize_params(
        self,
        params: dict[str, str],
        origin: str,
        *,
        client_ip: str = "internal",
    ) -> tuple[dict[str, Any] | None, str | None, str | None]:
        """
        Validate OAuth 2.1 authorization request parameters.
        Returns (validated_request, redirect_error_url, fatal_error_message).
        When client_id or redirect_uri is invalid, NEVER returns a redirect URL (prevents open redirect).
        """
        client_id = (params.get("client_id") or "").strip()
        redirect_uri = (params.get("redirect_uri") or "").strip()
        state = params.get("state") or ""

        if not client_id:
            return None, None, "缺少必要参数 client_id。"
        client = self.get_or_resolve_client(client_id, client_ip=client_ip)
        if not client:
            return None, None, "未识别的 OAuth 客户端（请先通过动态注册或有效元数据 URL 接入）。"
        if not redirect_uri or redirect_uri not in client["redirect_uris"]:
            return None, None, "回调地址 redirect_uri 与客户端注册记录不匹配。"

        def _err_redirect(code: str, desc: str) -> str:
            q: dict[str, str] = {
                "error": code,
                "error_description": desc,
                "iss": origin,
            }
            if state:
                q["state"] = state
            return _append_query_params(redirect_uri, q)

        response_type = (params.get("response_type") or "").strip()
        if response_type != "code":
            return None, _err_redirect("unsupported_response_type", "Only response_type=code is supported."), None

        code_challenge = (params.get("code_challenge") or "").strip()
        code_challenge_method = (params.get("code_challenge_method") or "").strip()
        if not code_challenge or not PKCE_CHALLENGE_RE.match(code_challenge):
            return None, _err_redirect("invalid_request", "Missing or invalid PKCE code_challenge."), None
        if code_challenge_method != "S256":
            return None, _err_redirect("invalid_request", "PKCE code_challenge_method must be S256."), None

        expected_resource = f"{origin}/mcp"
        req_resource = (params.get("resource") or "").strip()
        if req_resource and not resource_matches(req_resource, expected_resource):
            return None, _err_redirect("invalid_target", "Requested resource does not match this MCP server."), None
        bound_resource = normalize_resource(req_resource) if req_resource else normalize_resource(expected_resource)

        scopes = parse_scopes(params.get("scope"))
        return (
            {
                "client": client,
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "state": state,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
                "scope": " ".join(scopes),
                "scopes": scopes,
                "resource": bound_resource,
            },
            None,
            None,
        )

    def sign_csrf_bundle(self, auth_req: dict[str, Any]) -> tuple[str, str]:
        """Return (cookie_nonce, signed_form_token) bound to the exact OAuth request."""
        nonce = secrets.token_urlsafe(18)
        payload = {
            "n": nonce,
            "exp": int(time.time()) + OAUTH_CSRF_TTL_SECONDS,
            "cid": auth_req["client_id"],
            "ru": auth_req["redirect_uri"],
            "st": auth_req["state"],
            "cc": auth_req["code_challenge"],
            "sc": auth_req["scope"],
            "res": auth_req["resource"],
        }
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig = hmac.new(self._signing_key_bytes(), b64.encode("ascii"), hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
        return nonce, f"{b64}.{sig_b64}"

    def verify_csrf_bundle(self, cookie_nonce: str | None, form_token: str | None) -> dict[str, Any] | None:
        if not cookie_nonce or not form_token or "." not in form_token:
            return None
        b64, sig_b64 = form_token.split(".", 1)
        expected = hmac.new(self._signing_key_bytes(), b64.encode("ascii"), hashlib.sha256).digest()
        expected_b64 = base64.urlsafe_b64encode(expected).decode("ascii").rstrip("=")
        if not hmac.compare_digest(sig_b64, expected_b64):
            return None
        pad = "=" * (-len(b64) % 4)
        try:
            payload = json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        if not hmac.compare_digest(str(payload.get("n") or ""), cookie_nonce):
            return None
        if int(payload.get("exp") or 0) < int(time.time()):
            return None
        return payload

    def issue_authorization_code(
        self,
        client_id: str,
        redirect_uri: str,
        scope: str,
        resource: str,
        code_challenge: str,
    ) -> str:
        code = f"ggh_code_{secrets.token_urlsafe(32)}"
        now = int(time.time())
        with self._lock, self._connect() as conn:
            conn.execute(
                "DELETE FROM mcp_oauth_codes WHERE expires_at < ?",
                (now - AUTH_CODE_RETENTION_SECONDS,),
            )
            conn.execute(
                """
                INSERT INTO mcp_oauth_codes (
                    code_hash, client_id, redirect_uri, scope, resource,
                    code_challenge, code_challenge_method, expires_at, used, family_id
                ) VALUES (?, ?, ?, ?, ?, ?, 'S256', ?, 0, '')
                """,
                (
                    _sha256_hex(code),
                    client_id,
                    redirect_uri,
                    scope,
                    resource,
                    code_challenge,
                    now + AUTH_CODE_TTL_SECONDS,
                ),
            )
        return code

    def build_callback_url(
        self,
        redirect_uri: str,
        origin: str,
        *,
        code: str | None = None,
        error: str | None = None,
        error_description: str | None = None,
        state: str = "",
    ) -> str:
        q: dict[str, str] = {"iss": origin}
        if code:
            q["code"] = code
        if error:
            q["error"] = error
        if error_description:
            q["error_description"] = error_description
        if state:
            q["state"] = state
        return _append_query_params(redirect_uri, q)

    # ---- Token Exchange & Refresh ----

    def handle_token_request(
        self,
        params: dict[str, str],
        auth_header: str | None,
        origin: str,
        *,
        client_ip: str = "internal",
    ) -> tuple[int, dict[str, Any]]:
        grant_type = (params.get("grant_type") or "").strip()
        if grant_type == "authorization_code":
            return self._exchange_authorization_code(params, auth_header, origin, client_ip=client_ip)
        if grant_type == "refresh_token":
            return self._exchange_refresh_token(params, auth_header, origin, client_ip=client_ip)
        return 400, {
            "error": "unsupported_grant_type",
            "error_description": "Supported grant_types: authorization_code, refresh_token.",
        }

    def _authenticate_client(
        self,
        params: dict[str, str],
        auth_header: str | None,
        expected_client_id: str | None = None,
        *,
        client_ip: str = "internal",
    ) -> tuple[dict[str, Any] | None, tuple[int, dict[str, Any]] | None]:
        basic_cid = ""
        basic_secret = ""
        if auth_header and auth_header.lower().startswith("basic "):
            b64_part = auth_header[6:].strip()
            try:
                decoded = base64.b64decode(b64_part).decode("utf-8")
            except Exception:
                return None, (401, {"error": "invalid_client", "error_description": "Malformed Basic auth header."})
            if ":" not in decoded:
                return None, (401, {"error": "invalid_client", "error_description": "Malformed Basic auth header."})
            raw_id, raw_sec = decoded.split(":", 1)
            basic_cid = urllib.parse.unquote_plus(raw_id)
            basic_secret = urllib.parse.unquote_plus(raw_sec)

        form_cid = (params.get("client_id") or "").strip()
        form_secret = params.get("client_secret") or ""

        if basic_cid and form_cid and basic_cid != form_cid:
            return None, (400, {"error": "invalid_request", "error_description": "Conflicting client_id values."})

        client_id = basic_cid or form_cid or (expected_client_id or "")
        if not client_id:
            return None, (400, {"error": "invalid_request", "error_description": "Missing client_id."})

        client = self.get_or_resolve_client(client_id, client_ip=client_ip)
        if not client:
            return None, (401, {"error": "invalid_client", "error_description": "Unknown client_id."})

        method = client["token_endpoint_auth_method"]
        if method == "none":
            return client, None

        supplied_secret = basic_secret if method == "client_secret_basic" else form_secret
        if not supplied_secret:
            supplied_secret = basic_secret or form_secret
        if not supplied_secret or not hmac.compare_digest(_sha256_hex(supplied_secret), client["client_secret_hash"]):
            return None, (401, {"error": "invalid_client", "error_description": "Client authentication failed."})
        return client, None

    def _issue_token_pair_in_conn(
        self,
        conn: sqlite3.Connection,
        *,
        client_id: str,
        scope: str,
        resource: str,
        family_id: str,
        now: int,
    ) -> dict[str, Any]:
        access_token = f"ggh_at_{secrets.token_urlsafe(32)}"
        refresh_token = f"ggh_rt_{secrets.token_urlsafe(36)}"
        conn.execute(
            "DELETE FROM mcp_oauth_tokens WHERE expires_at < ?",
            (now - 7 * 24 * 3600,),
        )
        conn.execute(
            """
            INSERT INTO mcp_oauth_tokens (
                token_hash, token_type, family_id, client_id,
                scope, resource, expires_at, revoked, created_at
            ) VALUES (?, 'access', ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                _sha256_hex(access_token),
                family_id,
                client_id,
                scope,
                resource,
                now + ACCESS_TOKEN_TTL_SECONDS,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO mcp_oauth_tokens (
                token_hash, token_type, family_id, client_id,
                scope, resource, expires_at, revoked, created_at
            ) VALUES (?, 'refresh', ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                _sha256_hex(refresh_token),
                family_id,
                client_id,
                scope,
                resource,
                now + REFRESH_TOKEN_TTL_SECONDS,
                now,
            ),
        )
        conn.execute(
            "UPDATE mcp_oauth_clients SET updated_at = ? WHERE client_id = ?",
            (now, client_id),
        )
        return {
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
            "refresh_token": refresh_token,
            "scope": scope,
        }

    def _exchange_authorization_code(
        self,
        params: dict[str, str],
        auth_header: str | None,
        origin: str,
        *,
        client_ip: str = "internal",
    ) -> tuple[int, dict[str, Any]]:
        code = (params.get("code") or "").strip()
        redirect_uri = (params.get("redirect_uri") or "").strip()
        code_verifier = (params.get("code_verifier") or "").strip()
        req_resource = (params.get("resource") or "").strip()

        if not code:
            return 400, {"error": "invalid_request", "error_description": "Missing authorization code."}
        if not code_verifier or not PKCE_VERIFIER_RE.match(code_verifier):
            return 400, {"error": "invalid_request", "error_description": "Missing or invalid PKCE code_verifier."}

        code_hash = _sha256_hex(code)
        now = int(time.time())

        # Quick lookup to resolve & authenticate client before atomic consume+issue transaction
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM mcp_oauth_codes WHERE code_hash = ?",
                (code_hash,),
            ).fetchone()
            if not row:
                return 400, {"error": "invalid_grant", "error_description": "Invalid authorization code."}
            stored_client_id = row["client_id"]

        client, err = self._authenticate_client(
            params, auth_header, expected_client_id=stored_client_id, client_ip=client_ip
        )
        if err:
            return err
        assert client is not None
        if client["client_id"] != stored_client_id:
            return 400, {"error": "invalid_grant", "error_description": "client_id mismatch."}

        # Single atomic transaction: verify + CAS burn code + record family_id + issue token pair
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM mcp_oauth_codes WHERE code_hash = ?",
                (code_hash,),
            ).fetchone()
            if not row:
                return 400, {"error": "invalid_grant", "error_description": "Invalid authorization code."}
            if int(row["used"]):
                fid = row["family_id"]
                if fid:
                    conn.execute(
                        "UPDATE mcp_oauth_tokens SET revoked = 1 WHERE family_id = ?",
                        (fid,),
                    )
                return 400, {"error": "invalid_grant", "error_description": "Authorization code already used."}
            if int(row["expires_at"]) < now:
                return 400, {"error": "invalid_grant", "error_description": "Authorization code expired."}
            if redirect_uri != row["redirect_uri"]:
                return 400, {"error": "invalid_grant", "error_description": "redirect_uri mismatch."}
            if not hmac.compare_digest(_pkce_s256(code_verifier), row["code_challenge"]):
                return 400, {"error": "invalid_grant", "error_description": "PKCE verification failed."}
            if req_resource and not resource_matches(req_resource, f"{origin}/mcp"):
                return 400, {"error": "invalid_target", "error_description": "Requested resource mismatch."}

            family_id = secrets.token_urlsafe(16)
            cur = conn.execute(
                "UPDATE mcp_oauth_codes SET used = 1, family_id = ? WHERE code_hash = ? AND used = 0",
                (family_id, code_hash),
            )
            if cur.rowcount != 1:
                return 400, {"error": "invalid_grant", "error_description": "Authorization code already used."}

            token_pair = self._issue_token_pair_in_conn(
                conn,
                client_id=stored_client_id,
                scope=row["scope"],
                resource=row["resource"] or normalize_resource(f"{origin}/mcp"),
                family_id=family_id,
                now=now,
            )
        return 200, token_pair

    def _exchange_refresh_token(
        self,
        params: dict[str, str],
        auth_header: str | None,
        origin: str,
        *,
        client_ip: str = "internal",
    ) -> tuple[int, dict[str, Any]]:
        refresh_tok = (params.get("refresh_token") or "").strip()
        if not refresh_tok:
            return 400, {"error": "invalid_request", "error_description": "Missing refresh_token."}
        tok_hash = _sha256_hex(refresh_tok)
        now = int(time.time())

        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT client_id FROM mcp_oauth_tokens WHERE token_hash = ? AND token_type = 'refresh'",
                (tok_hash,),
            ).fetchone()
            if not row:
                return 400, {"error": "invalid_grant", "error_description": "Invalid refresh_token."}
            stored_client_id = row["client_id"]

        client, err = self._authenticate_client(
            params, auth_header, expected_client_id=stored_client_id, client_ip=client_ip
        )
        if err:
            return err
        assert client is not None
        if client["client_id"] != stored_client_id:
            return 400, {"error": "invalid_grant", "error_description": "client_id mismatch."}

        req_resource = (params.get("resource") or "").strip()
        if req_resource and not resource_matches(req_resource, f"{origin}/mcp"):
            return 400, {"error": "invalid_target", "error_description": "Requested resource mismatch."}

        # Single atomic transaction: verify + CAS rotate refresh token + issue replacement pair
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM mcp_oauth_tokens WHERE token_hash = ? AND token_type = 'refresh'",
                (tok_hash,),
            ).fetchone()
            if not row:
                return 400, {"error": "invalid_grant", "error_description": "Invalid refresh_token."}
            family_id = row["family_id"]
            if int(row["revoked"]):
                # Refresh token replay detected -> revoke entire token family atomically
                conn.execute(
                    "UPDATE mcp_oauth_tokens SET revoked = 1 WHERE family_id = ?",
                    (family_id,),
                )
                return 400, {"error": "invalid_grant", "error_description": "Refresh token has been revoked."}
            if int(row["expires_at"]) < now:
                return 400, {"error": "invalid_grant", "error_description": "Refresh token expired."}

            stored_scope = row["scope"]
            req_scope = (params.get("scope") or "").strip()
            final_scope = stored_scope
            if req_scope:
                orig_set = set(stored_scope.split())
                req_tokens: list[str] = []
                for s in req_scope.split():
                    if s not in SUPPORTED_SCOPES or s not in orig_set:
                        return 400, {
                            "error": "invalid_scope",
                            "error_description": "Requested scope exceeds original grant.",
                        }
                    if s not in req_tokens:
                        req_tokens.append(s)
                if not req_tokens:
                    return 400, {"error": "invalid_scope", "error_description": "Invalid scope."}
                if "guides:write" in req_tokens and "guides:read" in orig_set and "guides:read" not in req_tokens:
                    req_tokens.insert(0, "guides:read")
                final_scope = " ".join(req_tokens)

            cur = conn.execute(
                "UPDATE mcp_oauth_tokens SET revoked = 1 WHERE token_hash = ? AND revoked = 0",
                (tok_hash,),
            )
            if cur.rowcount != 1:
                conn.execute(
                    "UPDATE mcp_oauth_tokens SET revoked = 1 WHERE family_id = ?",
                    (family_id,),
                )
                return 400, {"error": "invalid_grant", "error_description": "Refresh token already rotated."}

            token_pair = self._issue_token_pair_in_conn(
                conn,
                client_id=stored_client_id,
                scope=final_scope,
                resource=row["resource"] or normalize_resource(f"{origin}/mcp"),
                family_id=family_id,
                now=now,
            )
        return 200, token_pair

    def revoke_token(self, token: str) -> None:
        if not token or not isinstance(token, str):
            return
        tok_hash = _sha256_hex(token.strip())
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT token_type, family_id FROM mcp_oauth_tokens WHERE token_hash = ?",
                (tok_hash,),
            ).fetchone()
            if not row:
                return
            if row["token_type"] == "refresh":
                conn.execute(
                    "UPDATE mcp_oauth_tokens SET revoked = 1 WHERE family_id = ?",
                    (row["family_id"],),
                )
            else:
                conn.execute(
                    "UPDATE mcp_oauth_tokens SET revoked = 1 WHERE token_hash = ?",
                    (tok_hash,),
                )

    # ---- Bearer Authentication (OAuth + Static CLI Tokens) ----

    def authenticate_bearer(
        self,
        auth_header: str | None,
        expected_resource: str,
    ) -> AuthContext | None:
        if not auth_header or not isinstance(auth_header, str):
            return None
        parts = auth_header.strip().split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None
        token = parts[1].strip()
        if not token:
            return None
        tok_hash = _sha256_hex(token)
        now = int(time.time())

        with self._lock, self._connect() as conn:
            # 1) OAuth 2.1 access token
            row = conn.execute(
                """
                SELECT client_id, scope, resource, expires_at, revoked
                FROM mcp_oauth_tokens
                WHERE token_hash = ? AND token_type = 'access'
                """,
                (tok_hash,),
            ).fetchone()
            if row:
                if int(row["revoked"]) or int(row["expires_at"]) <= now:
                    return None
                if row["resource"] and not resource_matches(row["resource"], expected_resource):
                    return None
                scopes = frozenset(s for s in str(row["scope"]).split() if s)
                return AuthContext(
                    kind="oauth",
                    subject=row["client_id"],
                    scopes=scopes,
                    resource=row["resource"],
                )

            # 2) Optional CLI-issued static Bearer token (empty by default)
            srow = conn.execute(
                """
                SELECT id, name, scope, expires_at, last_used_at, revoked
                FROM mcp_static_tokens
                WHERE token_hash = ?
                """,
                (tok_hash,),
            ).fetchone()
            if srow:
                if int(srow["revoked"]):
                    return None
                exp = int(srow["expires_at"] or 0)
                if exp > 0 and exp <= now:
                    return None
                if now - int(srow["last_used_at"] or 0) >= STATIC_TOKEN_TOUCH_INTERVAL:
                    conn.execute(
                        "UPDATE mcp_static_tokens SET last_used_at = ? WHERE id = ?",
                        (now, srow["id"]),
                    )
                scopes = frozenset(s for s in str(srow["scope"]).split() if s)
                return AuthContext(
                    kind="static",
                    subject=srow["name"],
                    scopes=scopes,
                    token_id=srow["id"],
                )
        return None

    # ---- CLI Static Bearer Token Management ----

    def create_static_token(
        self,
        name: str,
        *,
        scope_mode: str = "readwrite",
        days: int = 0,
    ) -> dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name or len(clean_name) > 80:
            raise ValueError("Token name must be 1-80 characters.")
        mode = (scope_mode or "readwrite").strip().lower()
        if mode == "read":
            scope = "guides:read"
        elif mode == "readwrite":
            scope = "guides:read guides:write"
        else:
            raise ValueError("scope_mode must be 'read' or 'readwrite'.")
        if days < 0 or days > 3650:
            raise ValueError("days must be between 0 (never expires) and 3650.")

        now = int(time.time())
        expires_at = (now + days * 86400) if days > 0 else 0
        token_id = f"tok_{secrets.token_hex(4)}"
        plaintext = f"ggh_sk_{secrets.token_urlsafe(32)}"
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO mcp_static_tokens (
                    id, name, token_hash, scope, created_at, last_used_at, expires_at, revoked
                ) VALUES (?, ?, ?, ?, ?, 0, ?, 0)
                """,
                (token_id, clean_name, _sha256_hex(plaintext), scope, now, expires_at),
            )
        return {
            "id": token_id,
            "name": clean_name,
            "token": plaintext,
            "scope": scope,
            "created_at": now,
            "expires_at": expires_at,
        }

    def list_static_tokens(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, scope, created_at, last_used_at, expires_at, revoked
                FROM mcp_static_tokens
                ORDER BY created_at DESC
                """
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "scope": r["scope"],
                    "created_at": int(r["created_at"]),
                    "last_used_at": int(r["last_used_at"]),
                    "expires_at": int(r["expires_at"]),
                    "revoked": bool(r["revoked"]),
                }
                for r in rows
            ]

    def revoke_static_token(self, identifier: str) -> int:
        ident = (identifier or "").strip()
        if not ident:
            return 0
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE mcp_static_tokens SET revoked = 1 WHERE (id = ? OR name = ?) AND revoked = 0",
                (ident, ident),
            )
            return int(cur.rowcount)

    # ---- Authorization Consent Page Renderer ----

    def render_authorize_html(
        self,
        auth_req: dict[str, Any],
        csrf_token: str,
        *,
        is_logged_in: bool,
        error_message: str = "",
    ) -> str:
        client = auth_req["client"]
        client_name = html_lib.escape(str(client["client_name"]), quote=True)
        client_id_disp = html_lib.escape(str(client["client_id"]), quote=True)
        parsed_ru = urllib.parse.urlsplit(auth_req["redirect_uri"])
        redirect_host = html_lib.escape(parsed_ru.hostname or auth_req["redirect_uri"], quote=True)
        scopes_html = "".join(
            f'<li><span class="scope-tag">{html_lib.escape(s)}</span>'
            f'<span>{html_lib.escape(SCOPE_DESCRIPTIONS.get(s, s))}</span></li>'
            for s in auth_req["scopes"]
        )
        err_block = (
            f'<div class="err" role="alert">{html_lib.escape(error_message)}</div>'
            if error_message
            else ""
        )
        if is_logged_in:
            auth_input_block = (
                '<div class="session-pill">已检测到当前浏览器主站登录会话，确认后即可直接授权。</div>'
            )
        else:
            auth_input_block = (
                '<label for="passcode">专属访问口令</label>'
                '<input id="passcode" name="passcode" type="password" '
                'autocomplete="current-password" placeholder="请输入攻略站专属口令" required autofocus />'
            )

        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <title>授权接入 · Patrick 的冒险手札 MCP</title>
  <style>
    :root {{
      --bg: #f4efe4;
      --card: #fbf8f1;
      --border: #dfd3bc;
      --text: #2a2117;
      --muted: #6e5e4b;
      --accent: #2c6e49;
      --accent-hover: #215738;
      --gold-soft: rgba(196, 165, 108, 0.16);
      --danger: #b83227;
      --shadow: 0 18px 40px rgba(42, 33, 23, 0.12);
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #151412;
        --card: #1f1d1a;
        --border: #36312a;
        --text: #efe9dd;
        --muted: #a69a88;
        --accent: #4c9a6e;
        --accent-hover: #5db080;
        --gold-soft: rgba(201, 162, 75, 0.16);
        --danger: #e06c60;
        --shadow: 0 18px 40px rgba(0, 0, 0, 0.48);
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100dvh;
      display: grid;
      place-items: center;
      padding: 20px;
      background: radial-gradient(circle at top, var(--gold-soft), transparent 58%), var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    }}
    .card {{
      width: 100%;
      max-width: 440px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 26px 24px 22px;
      box-shadow: var(--shadow);
    }}
    .crest {{
      width: 44px;
      height: 44px;
      border-radius: 12px;
      background: linear-gradient(135deg, #c9a24b, #926d27);
      color: #fff;
      display: grid;
      place-items: center;
      font-size: 20px;
      margin-bottom: 14px;
    }}
    h1 {{ margin: 0 0 6px; font-size: 20px; font-weight: 700; }}
    .sub {{ margin: 0 0 16px; font-size: 13px; color: var(--muted); line-height: 1.55; }}
    .client-box {{
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 14px;
      margin-bottom: 16px;
      font-size: 13px;
    }}
    .client-name {{ font-weight: 700; font-size: 15px; margin-bottom: 4px; }}
    .client-meta {{ color: var(--muted); word-break: break-all; font-size: 12px; line-height: 1.45; }}
    .scopes {{
      list-style: none;
      margin: 0 0 18px;
      padding: 0;
      display: grid;
      gap: 8px;
    }}
    .scopes li {{
      display: flex;
      gap: 8px;
      align-items: baseline;
      font-size: 13px;
      line-height: 1.45;
    }}
    .scope-tag {{
      flex: none;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11px;
      padding: 2px 7px;
      border-radius: 999px;
      background: var(--gold-soft);
      border: 1px solid var(--border);
      color: var(--text);
    }}
    .session-pill {{
      background: rgba(44, 110, 73, 0.12);
      border: 1px solid rgba(44, 110, 73, 0.35);
      border-radius: 10px;
      padding: 10px 12px;
      font-size: 13px;
      margin-bottom: 12px;
      line-height: 1.45;
    }}
    label {{ display: block; font-size: 13px; font-weight: 600; margin-bottom: 8px; }}
    input[type="password"] {{
      width: 100%;
      padding: 11px 13px;
      font-size: 15px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--bg);
      color: var(--text);
      outline: none;
    }}
    input[type="password"]:focus {{ border-color: var(--accent); }}
    .actions {{
      display: grid;
      grid-template-columns: 1fr 1.6fr;
      gap: 10px;
      margin-top: 14px;
    }}
    button {{
      padding: 11px 14px;
      font-size: 14px;
      font-weight: 600;
      border-radius: 10px;
      cursor: pointer;
      border: 1px solid var(--border);
      transition: background .15s, opacity .15s;
    }}
    .btn-deny {{
      background: transparent;
      color: var(--text);
    }}
    .btn-deny:hover {{ background: var(--bg); }}
    .btn-allow {{
      border: none;
      background: var(--accent);
      color: #fff;
    }}
    .btn-allow:hover {{ background: var(--accent-hover); }}
    .err {{
      margin-top: 12px;
      font-size: 13px;
      color: var(--danger);
      line-height: 1.45;
    }}
    .foot {{
      margin-top: 16px;
      padding-top: 12px;
      border-top: 1px solid var(--border);
      font-size: 12px;
      color: var(--muted);
      line-height: 1.5;
    }}
  </style>
</head>
<body>
  <main class="card">
    <div class="crest" aria-hidden="true">✦</div>
    <h1>授权外部应用访问手札</h1>
    <p class="sub">以下 MCP 客户端请求连接你的「Patrick 的冒险手札」攻略库与游戏进度，请确认来源与权限：</p>
    <div class="client-box">
      <div class="client-name">{client_name}</div>
      <div class="client-meta">回调域名：{redirect_host}</div>
      <div class="client-meta">客户端标识：{client_id_disp}</div>
    </div>
    <ul class="scopes">{scopes_html}</ul>
    <form method="POST" action="/oauth/authorize">
      <input type="hidden" name="csrf_token" value="{html_lib.escape(csrf_token, quote=True)}" />
      {auth_input_block}
      <div class="actions">
        <button class="btn-deny" type="submit" name="decision" value="deny" formnovalidate>拒绝</button>
        <button class="btn-allow" type="submit" name="decision" value="approve">同意并授权</button>
      </div>
      {err_block}
    </form>
    <div class="foot">采用 OAuth 2.1 + PKCE (S256) 保护，不会向外部泄露站点口令或第三方平台密钥。</div>
  </main>
</body>
</html>"""

    @staticmethod
    def render_error_html(message: str) -> str:
        safe_msg = html_lib.escape(message)
        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>授权请求无效 · Patrick 的冒险手札</title>
  <style>
    body {{
      margin: 0; min-height: 100dvh; display: grid; place-items: center; padding: 20px;
      background: #f4efe4; color: #2a2117;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", sans-serif;
    }}
    @media (prefers-color-scheme: dark) {{
      body {{ background: #151412; color: #efe9dd; }}
      .box {{ background: #1f1d1a; border-color: #36312a; }}
    }}
    .box {{
      max-width: 420px; width: 100%; background: #fbf8f1; border: 1px solid #dfd3bc;
      border-radius: 16px; padding: 24px;
    }}
    h1 {{ margin: 0 0 10px; font-size: 18px; }}
    p {{ margin: 0; font-size: 14px; line-height: 1.6; opacity: 0.85; }}
  </style>
</head>
<body>
  <main class="box">
    <h1>无法完成 OAuth 授权</h1>
    <p>{safe_msg}</p>
  </main>
</body>
</html>"""


def _append_query_params(url: str, extra: dict[str, str]) -> str:
    parts = urllib.parse.urlsplit(url)
    existing = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    existing.extend(extra.items())
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(existing), parts.fragment)
    )
