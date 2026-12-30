#!/usr/bin/env python3
"""
Shared Gemini Interactions API & OpenAI-compatible LLM client plus SQLite AI result cache.
Zero external dependencies (Python 3.13 standard library).
"""

from __future__ import annotations

import base64
import json
import re
import sqlite3
import threading
import urllib.parse
from contextlib import contextmanager
from pathlib import Path
from typing import Any

try:
    from library_sync import (
        HttpCallable,
        SyncError,
        default_http_request,
        is_safe_public_url,
        now_ms,
        sanitize_http_url,
    )
except ImportError:
    from server.library_sync import (
        HttpCallable,
        SyncError,
        default_http_request,
        is_safe_public_url,
        now_ms,
        sanitize_http_url,
    )

GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200"
GEMINI_API_REVISION = "2026-05-20"
DEFAULT_GEMINI_MODEL = "gemini-helium"
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"
DEPRECATED_MODEL_RE = re.compile(r"^gemini-(?:1\.5|2\.0|2\.5)-", re.IGNORECASE)
NON_CHAT_GEMINI_MODEL_RE = re.compile(
    r"(?:embedding|aqa|imagen|veo|lyria|-tts\b|robotics|gecko|bison|learnlm|live|transcribe|genie|audio-dialog)",
    re.IGNORECASE,
)
NON_CHAT_OPENAI_MODEL_RE = re.compile(
    r"(?:whisper|tts-|-tts\b|dall-e|embedding|moderation|babbage|davinci-002|sora|audio-preview|realtime|transcribe|rerank|image-\d)",
    re.IGNORECASE,
)
ALLOWED_IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp"}


def extract_json_object(text: str) -> dict[str, Any]:
    s = (text or "").strip()
    if not s:
        return {}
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


def normalize_gemini_model(raw_model: str | None) -> str:
    m = (raw_model or "").strip()
    if not m or DEPRECATED_MODEL_RE.match(m):
        return DEFAULT_GEMINI_MODEL
    return m


def _extract_error_detail(raw: bytes) -> str:
    try:
        err_obj = json.loads(raw.decode("utf-8", errors="ignore"))
        err = err_obj.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or "")[:200]
        if isinstance(err, str):
            return err[:200]
    except Exception:
        pass
    return ""


def _extract_gemini_interaction_details(data: dict[str, Any]) -> dict[str, Any]:
    """Extracts text, deduped citation sources, audio block, and search grounding metadata."""
    text_out = ""
    sources: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    search_queries: list[str] = []
    seen_queries: set[str] = set()
    saw_search_step = False
    audio_block: dict[str, Any] | None = None

    def _add_source(raw_url: Any, raw_title: Any = "") -> None:
        u = sanitize_http_url(raw_url or "")
        if u and u not in seen_urls:
            seen_urls.add(u)
            title = str(raw_title or "").strip()[:120] or u
            sources.append({"title": title, "url": u})

    def _add_queries(raw_queries: Any) -> bool:
        added = False
        if not isinstance(raw_queries, list):
            return False
        for q in raw_queries:
            qs = str(q or "").strip()[:160]
            if qs and qs not in seen_queries:
                seen_queries.add(qs)
                search_queries.append(qs)
                added = True
        return added

    def _collect_search_result(res_obj: Any) -> None:
        if isinstance(res_obj, dict):
            _add_source(res_obj.get("url"), res_obj.get("title"))
        elif isinstance(res_obj, list):
            for entry in res_obj:
                if isinstance(entry, dict):
                    _add_source(entry.get("url"), entry.get("title"))

    def _collect_annotations(annos: Any) -> None:
        if not isinstance(annos, list):
            return
        for a in annos:
            if not isinstance(a, dict):
                continue
            atype = a.get("type")
            if atype not in ("url_citation", None) and not a.get("source"):
                continue
            _add_source(a.get("url") or a.get("source"), a.get("title"))

    for node_key in ("outputs", "steps"):
        arr = data.get(node_key)
        if not isinstance(arr, list):
            continue
        for item in arr:
            if not isinstance(item, dict):
                continue
            itype = item.get("type")
            if itype == "google_search_call":
                saw_search_step = True
                args = item.get("arguments")
                if isinstance(args, dict):
                    _add_queries(args.get("queries"))
                continue
            if itype == "google_search_result":
                saw_search_step = True
                _collect_search_result(item.get("result"))
                continue
            if node_key == "steps" and itype not in (None, "model_output"):
                continue
            if isinstance(item.get("text"), str) and item["text"].strip():
                text_out = item["text"]
            _collect_annotations(item.get("annotations"))

            content = item.get("content")
            if not isinstance(content, list):
                continue
            text_parts: list[str] = []
            for part in content:
                if not isinstance(part, dict):
                    continue
                ptype = part.get("type")
                if ptype == "google_search_call":
                    saw_search_step = True
                    args = part.get("arguments")
                    if isinstance(args, dict):
                        _add_queries(args.get("queries"))
                    continue
                if ptype == "google_search_result":
                    saw_search_step = True
                    _collect_search_result(part.get("result"))
                    continue
                if ptype == "audio" and isinstance(part.get("data"), str) and part["data"]:
                    audio_block = part
                if isinstance(part.get("text"), str) and part["text"]:
                    text_parts.append(part["text"])
                _collect_annotations(part.get("annotations"))
            if text_parts:
                joined = "\n".join(text_parts).strip()
                if joined:
                    text_out = joined

    if isinstance(data.get("candidates"), list) and data["candidates"]:
        cand0 = data["candidates"][0] if isinstance(data["candidates"][0], dict) else {}
        if not text_out:
            try:
                text_out = cand0["content"]["parts"][0]["text"]
            except Exception:
                pass
        gm = cand0.get("groundingMetadata")
        if isinstance(gm, dict):
            if _add_queries(gm.get("webSearchQueries")):
                saw_search_step = True
            chunks = gm.get("groundingChunks")
            if isinstance(chunks, list):
                for ch in chunks:
                    web = ch.get("web") if isinstance(ch, dict) else None
                    if isinstance(web, dict) and web.get("uri"):
                        saw_search_step = True
                        _add_source(web.get("uri"), web.get("title"))

    return {
        "text": text_out.strip(),
        "sources": sources[:12],
        "audio": audio_block,
        "searchQueries": search_queries[:6],
        "sawSearchStep": saw_search_step or bool(sources),
    }


def _parse_gemini_interaction(data: dict[str, Any]) -> tuple[str, list[dict[str, str]], dict[str, Any] | None]:
    """Extracts (text, deduped url_citation sources, last audio content block) from an Interaction response."""
    details = _extract_gemini_interaction_details(data)
    return details["text"], details["sources"], details["audio"]


class GeminiClient:
    """Unified REST client for Gemini Interactions API (plus OpenAI-compatible fallback)."""

    def __init__(self, http_req: HttpCallable = default_http_request) -> None:
        self.http_req = http_req

    @staticmethod
    def is_configured(ai_cfg: dict[str, Any] | None) -> bool:
        return bool(ai_cfg and str(ai_cfg.get("api_key") or "").strip())

    def _build_gemini_endpoint(self, base_url: str) -> str:
        clean = (base_url or "").strip()
        if not clean:
            return GEMINI_INTERACTIONS_URL
        parts = urllib.parse.urlsplit(clean)
        path = (parts.path or "").rstrip("/")
        if path.lower().endswith("/models"):
            path = path[: -len("/models")]
        if path.lower().endswith("/interactions"):
            new_path = path
        elif re.search(r"/v1(?:beta)?$", path, re.IGNORECASE):
            new_path = f"{path}/interactions"
        else:
            new_path = f"{path}/v1beta/interactions"
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc, new_path, parts.query, ""))

    def _call_raw_with_meta(
        self,
        prompt: str,
        ai_cfg: dict[str, Any],
        *,
        system: str = "",
        images: list[dict[str, str]] | None = None,
        use_search: bool = False,
        expect_json: bool = False,
        json_schema: dict[str, Any] | None = None,
        timeout: float = 45.0,
        missing_key_msg: str = "尚未配置 AI API Key，请前往「同步设置 → AI 助手」填写后使用。",
    ) -> tuple[str, list[dict[str, str]], dict[str, Any]]:
        api_key = str((ai_cfg or {}).get("api_key") or "").strip()
        if not api_key:
            raise SyncError(missing_key_msg)

        provider = str((ai_cfg or {}).get("provider") or "gemini").strip().lower()
        base_url = str((ai_cfg or {}).get("base_url") or "").strip().rstrip("/")
        safe_images = [
            im for im in (images or [])
            if isinstance(im, dict)
            and im.get("mimeType") in ALLOWED_IMAGE_MIMES
            and isinstance(im.get("dataB64"), str)
            and im["dataB64"].strip()
        ][:3]

        if provider == "gemini":
            model = normalize_gemini_model((ai_cfg or {}).get("model"))
            endpoint = self._build_gemini_endpoint(base_url)
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
                "Api-Revision": GEMINI_API_REVISION,
            }

            if safe_images:
                input_payload: Any = [{"type": "text", "text": prompt}]
                for im in safe_images:
                    input_payload.append(
                        {
                            "type": "image",
                            "data": im["dataB64"].strip(),
                            "mime_type": im["mimeType"],
                        }
                    )
            else:
                input_payload = prompt

            req_body: dict[str, Any] = {
                "model": model,
                "input": input_payload,
            }
            if system.strip():
                req_body["system_instruction"] = system.strip()
            if use_search:
                req_body["tools"] = [{"type": "google_search"}]
            if expect_json:
                rf: dict[str, Any] = {
                    "type": "text",
                    "mime_type": "application/json",
                }
                if isinstance(json_schema, dict) and json_schema:
                    rf["schema"] = json_schema
                req_body["response_format"] = rf

            sent_body = dict(req_body)
            status, _, raw = self.http_req(
                "POST", endpoint, headers, json.dumps(sent_body).encode("utf-8"), timeout, True
            )
            # Retry without response_format first so google_search is preserved if JSON enforcement caused 400
            if status == 400 and expect_json and "response_format" in sent_body:
                no_rf = dict(req_body)
                no_rf.pop("response_format", None)
                sent_body = no_rf
                status, _, raw = self.http_req(
                    "POST", endpoint, headers, json.dumps(sent_body).encode("utf-8"), timeout, True
                )
            # Retry without google_search only if a third-party relay rejects the tool schema
            if status == 400 and use_search and "tools" in req_body and base_url:
                no_tools = dict(req_body)
                no_tools.pop("tools", None)
                sent_body = no_tools
                status, _, raw = self.http_req(
                    "POST", endpoint, headers, json.dumps(sent_body).encode("utf-8"), timeout, True
                )
                if status == 400 and expect_json and "response_format" in sent_body:
                    no_both = dict(sent_body)
                    no_both.pop("response_format", None)
                    sent_body = no_both
                    status, _, raw = self.http_req(
                        "POST", endpoint, headers, json.dumps(sent_body).encode("utf-8"), timeout, True
                    )

            if status in (401, 403):
                raise SyncError("Gemini API Key 无效或无权限。")
            if status < 200 or status >= 300:
                detail = _extract_error_detail(raw)
                raise SyncError(f"Gemini AI 返回异常 HTTP {status}" + (f"：{detail}" if detail else "。"))

            data = json.loads(raw.decode("utf-8"))
            details = _extract_gemini_interaction_details(data)
            relay_fallback = bool(use_search and "tools" not in sent_body)
            search_executed = bool(
                use_search and not relay_fallback and (details["sawSearchStep"] or details["searchQueries"])
            )
            if not use_search:
                search_status = "off"
            elif relay_fallback:
                search_status = "relay_fallback"
            elif search_executed:
                search_status = "grounded"
            else:
                search_status = "not_triggered"

            meta = {
                "provider": provider,
                "searchRequested": bool(use_search),
                "searchExecuted": search_executed,
                "searchQueries": details["searchQueries"] if search_executed else [],
                "searchStatus": search_status,
            }
            out_sources = details["sources"] if (use_search and not relay_fallback) else []
            return details["text"], out_sources, meta

        # OpenAI-compatible fallback
        model = str((ai_cfg or {}).get("model") or "gpt-4o-mini").strip()
        if base_url:
            endpoint = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        else:
            endpoint = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        user_content: Any
        if safe_images:
            parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
            for im in safe_images:
                parts.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{im['mimeType']};base64,{im['dataB64'].strip()}"},
                    }
                )
            user_content = parts
        else:
            user_content = prompt

        sys_msg = system.strip() or (
            "You are a helpful Chinese video game guide assistant. Output strict JSON only."
            if expect_json
            else "You are a helpful Chinese video game guide assistant."
        )
        req_body = {
            "model": model,
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": user_content},
            ],
        }
        if expect_json:
            req_body["response_format"] = {"type": "json_object"}

        status, _, raw = self.http_req(
            "POST", endpoint, headers, json.dumps(req_body).encode("utf-8"), timeout, True
        )
        if status == 400 and expect_json:
            fallback_body = {"model": model, "messages": req_body["messages"]}
            status, _, raw = self.http_req(
                "POST", endpoint, headers, json.dumps(fallback_body).encode("utf-8"), timeout, True
            )
        if status in (401, 403):
            raise SyncError("AI API Key 无效或无权限。")
        if status < 200 or status >= 300:
            detail = _extract_error_detail(raw)
            raise SyncError(f"AI 接口返回异常 HTTP {status}" + (f"：{detail}" if detail else "。"))

        data = json.loads(raw.decode("utf-8"))
        try:
            text_out = str(data["choices"][0]["message"]["content"] or "").strip()
        except Exception:
            text_out = ""
        meta = {
            "provider": provider,
            "searchRequested": bool(use_search),
            "searchExecuted": False,
            "searchQueries": [],
            "searchStatus": "provider_unsupported" if use_search else "off",
        }
        return text_out, [], meta

    def _call_raw(
        self,
        prompt: str,
        ai_cfg: dict[str, Any],
        *,
        system: str = "",
        images: list[dict[str, str]] | None = None,
        use_search: bool = False,
        expect_json: bool = False,
        json_schema: dict[str, Any] | None = None,
        timeout: float = 45.0,
        missing_key_msg: str = "尚未配置 AI API Key，请前往「同步设置 → AI 助手」填写后使用。",
    ) -> tuple[str, list[dict[str, str]]]:
        text_out, sources, _ = self._call_raw_with_meta(
            prompt,
            ai_cfg,
            system=system,
            images=images,
            use_search=use_search,
            expect_json=expect_json,
            json_schema=json_schema,
            timeout=timeout,
            missing_key_msg=missing_key_msg,
        )
        return text_out, sources

    def generate_json_with_meta(
        self,
        prompt: str,
        ai_cfg: dict[str, Any],
        *,
        system: str = "",
        images: list[dict[str, str]] | None = None,
        use_search: bool = False,
        json_schema: dict[str, Any] | None = None,
        timeout: float = 45.0,
        error_prefix: str = "AI 未返回有效 JSON。",
    ) -> tuple[dict[str, Any], list[dict[str, str]], dict[str, Any]]:
        text_out, sources, meta = self._call_raw_with_meta(
            prompt,
            ai_cfg,
            system=system,
            images=images,
            use_search=use_search,
            expect_json=True,
            json_schema=json_schema,
            timeout=timeout,
        )
        parsed = extract_json_object(text_out)
        if not parsed:
            raise SyncError(error_prefix)
        return parsed, sources, meta

    def generate_json(
        self,
        prompt: str,
        ai_cfg: dict[str, Any],
        *,
        system: str = "",
        images: list[dict[str, str]] | None = None,
        use_search: bool = False,
        json_schema: dict[str, Any] | None = None,
        timeout: float = 45.0,
        error_prefix: str = "AI 未返回有效 JSON。",
    ) -> tuple[dict[str, Any], list[dict[str, str]]]:
        parsed, sources, _ = self.generate_json_with_meta(
            prompt,
            ai_cfg,
            system=system,
            images=images,
            use_search=use_search,
            json_schema=json_schema,
            timeout=timeout,
            error_prefix=error_prefix,
        )
        return parsed, sources

    def generate_text(
        self,
        prompt: str,
        ai_cfg: dict[str, Any],
        *,
        system: str = "",
        images: list[dict[str, str]] | None = None,
        use_search: bool = False,
        timeout: float = 45.0,
    ) -> tuple[str, list[dict[str, str]]]:
        text_out, sources = self._call_raw(
            prompt,
            ai_cfg,
            system=system,
            images=images,
            use_search=use_search,
            expect_json=False,
            timeout=timeout,
        )
        if not text_out:
            raise SyncError("AI 未返回有效内容。")
        return text_out, sources

    def synthesize_speech(
        self,
        text: str,
        ai_cfg: dict[str, Any],
        *,
        voice: str = "Kore",
        style: str = "清晰友好、语速适中、像游戏搭档一样自然简洁",
        timeout: float = 35.0,
    ) -> tuple[bytes, str]:
        api_key = str((ai_cfg or {}).get("api_key") or "").strip()
        if not api_key:
            raise SyncError("尚未配置 Gemini API Key。")

        provider = str((ai_cfg or {}).get("provider") or "gemini").strip().lower()
        if provider != "gemini":
            raise SyncError("当前 AI 提供商不支持 Gemini TTS，已自动改用本机语音。")

        clean_text = (text or "").strip()[:1200]
        if not clean_text:
            raise SyncError("播报文本为空。")

        base_url = str((ai_cfg or {}).get("base_url") or "").strip().rstrip("/")
        tts_model = str((ai_cfg or {}).get("tts_model") or DEFAULT_TTS_MODEL).strip() or DEFAULT_TTS_MODEL
        endpoint = self._build_gemini_endpoint(base_url)
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "Api-Revision": GEMINI_API_REVISION,
        }
        req_body = {
            "model": tts_model,
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": clean_text,
                            "annotations": [
                                {
                                    "type": "speech_metadata",
                                    "style": style,
                                }
                            ],
                        }
                    ],
                }
            ],
            "response_format": {"type": "audio"},
            "generation_config": {
                "speech_config": [{"voice": voice}],
            },
        }
        status, _, raw = self.http_req(
            "POST", endpoint, headers, json.dumps(req_body).encode("utf-8"), timeout, True
        )
        if status in (401, 403):
            raise SyncError("Gemini API Key 无效或无 TTS 权限。")
        if status < 200 or status >= 300:
            detail = _extract_error_detail(raw)
            raise SyncError(f"Gemini TTS 返回异常 HTTP {status}" + (f"：{detail}" if detail else "。"))

        data = json.loads(raw.decode("utf-8"))
        _, _, audio_block = _parse_gemini_interaction(data)
        if not audio_block or not audio_block.get("data"):
            raise SyncError("Gemini TTS 未返回音频数据。")

        mime_type = str(audio_block.get("mime_type") or "audio/wav").strip().lower()
        if not mime_type.startswith("audio/"):
            mime_type = "audio/wav"
        try:
            audio_bytes = base64.b64decode(audio_block["data"])
        except Exception:
            raise SyncError("Gemini TTS 返回音频解码失败。")
        return audio_bytes, mime_type

    @staticmethod
    def _build_gemini_models_url(base_url: str) -> str:
        clean = (base_url or "").strip()
        if not clean:
            return GEMINI_MODELS_URL
        parts = urllib.parse.urlsplit(clean)
        path = (parts.path or "").rstrip("/")
        if path.lower().endswith("/interactions"):
            path = path[: -len("/interactions")]
        if path.lower().endswith("/models"):
            new_path = path
        elif re.search(r"/v1(?:beta)?$", path, re.IGNORECASE):
            new_path = f"{path}/models"
        else:
            new_path = f"{path}/v1beta/models"
        q_pairs = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        if not any(k.lower() == "pagesize" for k, _ in q_pairs):
            q_pairs.append(("pageSize", "200"))
        return urllib.parse.urlunsplit(
            (parts.scheme, parts.netloc, new_path, urllib.parse.urlencode(q_pairs), "")
        )

    @staticmethod
    def _build_openai_models_url(base_url: str) -> str:
        clean = (base_url or "").strip()
        if not clean:
            return "https://api.openai.com/v1/models"
        parts = urllib.parse.urlsplit(clean)
        path = (parts.path or "").rstrip("/")
        if path.lower().endswith("/chat/completions"):
            path = path[: -len("/chat/completions")]
        new_path = path if path.lower().endswith("/models") else f"{path}/models"
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc, new_path, parts.query, ""))

    @staticmethod
    def _sort_gemini_models(models: list[dict[str, str]]) -> list[dict[str, str]]:
        def _rank(item: dict[str, str]) -> tuple[int, str]:
            mid = item["id"].lower()
            if mid == "gemini-3.8-flash":
                return (0, mid)
            if mid.startswith("gemini-3.8"):
                return (1, mid)
            if mid.startswith(("gemini-4", "gemini-helium", "gemini-neon", "gemini-carbon")):
                return (2, mid)
            if mid.startswith(("gemini-3.7", "gemini-3.6", "gemini-3.5", "gemini-3")):
                return (3, mid)
            if mid.startswith("gemini-"):
                return (4, mid)
            return (5, mid)

        return sorted(models, key=_rank)

    @staticmethod
    def _sort_openai_models(models: list[dict[str, str]]) -> list[dict[str, str]]:
        def _rank(item: dict[str, str]) -> tuple[int, str]:
            mid = item["id"].lower()
            if any(k in mid for k in ("gpt-5", "gpt-6", "gpt-4o", "o3", "o4")):
                return (0, mid)
            if any(k in mid for k in ("deepseek", "claude", "gemini", "doubao", "qwen")):
                return (1, mid)
            if mid.startswith("gpt-"):
                return (2, mid)
            return (3, mid)

        return sorted(models, key=_rank)

    def list_models(
        self,
        ai_cfg: dict[str, Any],
        *,
        timeout: float = 15.0,
    ) -> list[dict[str, str]]:
        """Fetches available chat/text model IDs for Gemini or OpenAI-compatible APIs."""
        api_key = str((ai_cfg or {}).get("api_key") or "").strip()
        if not api_key:
            raise SyncError("请先填写或保存当前接口的 API Key 后再拉取模型列表。")

        provider = str((ai_cfg or {}).get("provider") or "gemini").strip().lower()
        raw_base = str((ai_cfg or {}).get("base_url") or "").strip()
        base_url = sanitize_http_url(raw_base) if raw_base else ""
        if raw_base and not base_url:
            raise SyncError("自定义 Base URL 格式无效，请填写以 http:// 或 https:// 开头的地址。")

        if provider == "gemini":
            endpoint = self._build_gemini_models_url(base_url)
            if self.http_req is default_http_request and base_url and not is_safe_public_url(endpoint):
                raise SyncError("自定义 Base URL 不允许指向内网或本机地址。")
            headers = {
                "Accept": "application/json",
                "x-goog-api-key": api_key,
            }
            # Disable auto-redirects to prevent 30x SSRF bypass & cross-origin header leakage
            status, _, raw = self.http_req("GET", endpoint, headers, None, timeout, False)
            if status in (401, 403):
                raise SyncError("Gemini API Key 无效或无权限，无法拉取模型列表。")
            if status < 200 or status >= 300:
                detail = _extract_error_detail(raw)
                raise SyncError(f"拉取 Gemini 模型列表失败（HTTP {status}）" + (f"：{detail}" if detail else "。"))
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception as e:
                raise SyncError("Gemini 模型列表响应解析失败。") from e

            raw_items = data.get("models") if isinstance(data, dict) else (data if isinstance(data, list) else [])
            if not isinstance(raw_items, list):
                raw_items = []

            preferred: list[dict[str, str]] = []
            fallback_all: list[dict[str, str]] = []
            seen: set[str] = set()
            for item in raw_items:
                if not isinstance(item, dict):
                    continue
                raw_name = str(item.get("name") or item.get("id") or "").strip()
                if not raw_name:
                    continue
                mid = raw_name[7:] if raw_name.startswith("models/") else raw_name
                if not mid or mid in seen:
                    continue
                methods = item.get("supportedGenerationMethods")
                if isinstance(methods, list) and methods:
                    m_low = {str(x).lower() for x in methods}
                    if not (m_low & {"generatecontent", "createinteraction", "interact"}):
                        continue
                seen.add(mid)
                label = str(item.get("displayName") or "").strip() or mid
                rec = {"id": mid, "label": label}
                fallback_all.append(rec)
                if not NON_CHAT_GEMINI_MODEL_RE.search(mid) and not DEPRECATED_MODEL_RE.match(mid):
                    preferred.append(rec)
            chosen = preferred if preferred else fallback_all
            return self._sort_gemini_models(chosen)[:200]

        # OpenAI-compatible provider
        endpoint = self._build_openai_models_url(base_url)
        if self.http_req is default_http_request and base_url and not is_safe_public_url(endpoint):
            raise SyncError("自定义 Base URL 不允许指向内网或本机地址。")
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        status, _, raw = self.http_req("GET", endpoint, headers, None, timeout, False)
        if status in (401, 403):
            raise SyncError("OpenAI 兼容 API Key 无效或无权限，无法拉取模型列表。")
        if status < 200 or status >= 300:
            detail = _extract_error_detail(raw)
            raise SyncError(f"拉取模型列表失败（HTTP {status}）" + (f"：{detail}" if detail else "（部分中转/方舟网关可能未开放 /models，可直接手填模型名）。"))
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as e:
            raise SyncError("模型列表响应解析失败。") from e

        raw_items = []
        if isinstance(data, dict):
            for key in ("data", "models"):
                if isinstance(data.get(key), list):
                    raw_items = data[key]
                    break
        elif isinstance(data, list):
            raw_items = data

        preferred = []
        fallback_all = []
        seen = set()
        for item in raw_items:
            if isinstance(item, str):
                mid = item.strip()
                label = mid
            elif isinstance(item, dict):
                mid = str(item.get("id") or item.get("name") or "").strip()
                if mid.startswith("models/"):
                    mid = mid[7:]
                label = str(item.get("displayName") or item.get("name") or "").strip() or mid
            else:
                continue
            if not mid or mid in seen:
                continue
            seen.add(mid)
            rec = {"id": mid, "label": label}
            fallback_all.append(rec)
            if not NON_CHAT_OPENAI_MODEL_RE.search(mid):
                preferred.append(rec)
        chosen = preferred if preferred else fallback_all
        return self._sort_openai_models(chosen)[:300]


class AICacheStore:
    """Persistent SQLite cache for Gemini outputs inside progress.db."""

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
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ai_cache (
                    scope TEXT NOT NULL,
                    cache_key TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (scope, cache_key)
                )
                """
            )

    def get(self, scope: str, cache_key: str, max_age_ms: int | None = None) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, updated_at FROM ai_cache WHERE scope = ? AND cache_key = ?",
                (scope, cache_key),
            ).fetchone()
            if not row:
                return None
            updated_at = int(row["updated_at"] or 0)
            if max_age_ms is not None and now_ms() - updated_at > max_age_ms:
                return None
            try:
                parsed = json.loads(row["payload_json"])
            except Exception:
                return None
            if not isinstance(parsed, dict):
                return None
            parsed.setdefault("updatedAt", updated_at)
            return parsed

    def list_prefix(self, scope: str, prefix: str) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        plen = len(prefix)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT cache_key, payload_json, updated_at FROM ai_cache WHERE scope = ? AND substr(cache_key, 1, ?) = ?",
                (scope, plen, prefix),
            ).fetchall()
            for row in rows:
                try:
                    parsed = json.loads(row["payload_json"])
                    if isinstance(parsed, dict):
                        parsed.setdefault("updatedAt", int(row["updated_at"] or 0))
                        out[str(row["cache_key"])] = parsed
                except Exception:
                    continue
        return out

    def set(self, scope: str, cache_key: str, payload: dict[str, Any]) -> int:
        ts = now_ms()
        encoded = json.dumps(payload, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ai_cache (scope, cache_key, payload_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(scope, cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (scope, cache_key, encoded, ts),
            )
        return ts
