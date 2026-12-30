#!/usr/bin/env python3
"""
Gemini AI Assistant orchestration for Game Guides Hub.
Covers:
  1. Guide companion Q&A with real SQLite progress & multimodal screenshot input
  2. Next-step voice briefing via Gemini TTS (with browser SpeechSynthesis fallback script)
  3. Grounded single-award lookup (cached in SQLite)
  4. Spoiler-safe 3-level progressive hints for hidden trophies/achievements
  5. Full trophy/achievement missable audit & remaining roadmap planner
  6. Tonight's pick ("What should I play?") recommender
  7. Natural-language semantic library filter
  8. Accurate Python-computed play report + AI commentary
  9. Stage route map visual cross-check & versioned-game update draft generator

Zero external dependencies (Python 3.13 standard library).
"""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import re
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

try:
    from gemini_client import (
        ALLOWED_IMAGE_MIMES,
        AICacheStore,
        GeminiClient,
    )
    from library_sync import SyncError, now_ms
except ImportError:
    from server.gemini_client import (
        ALLOWED_IMAGE_MIMES,
        AICacheStore,
        GeminiClient,
    )
    from server.library_sync import SyncError, now_ms

MAX_UPLOAD_IMAGES = 2
MAX_SINGLE_IMAGE_BYTES = 3 * 1024 * 1024  # 3 MiB decoded
REPORT_CACHE_TTL_MS = 6 * 3600 * 1000  # 6 hours
CN_TZ = timezone(timedelta(hours=8))

ALLOWED_AWARD_CATEGORIES = {
    "missable": "易错过",
    "multi_playthrough": "需多周目",
    "online": "联机",
    "collectible": "收集",
    "difficulty": "难度",
    "story": "流程必得",
    "grind": "刷取",
}


def _strip_data_url(raw_b64: str, declared_mime: str) -> tuple[str, str]:
    s = (raw_b64 or "").strip()
    mime = (declared_mime or "").strip().lower()
    if s.startswith("data:") and ";base64," in s:
        head, tail = s.split(";base64,", 1)
        inferred = head[5:].strip().lower()
        if not mime:
            mime = inferred
        s = tail.strip()
    if mime == "image/jpg":
        mime = "image/jpeg"
    return s, mime


def validate_uploaded_images(raw_images: Any) -> list[dict[str, str]]:
    if not raw_images:
        return []
    if not isinstance(raw_images, list):
        raise SyncError("图片参数格式无效。")
    out: list[dict[str, str]] = []
    for item in raw_images[:MAX_UPLOAD_IMAGES]:
        if not isinstance(item, dict):
            continue
        b64, mime = _strip_data_url(
            str(item.get("dataB64") or item.get("data") or ""),
            str(item.get("mimeType") or item.get("mime_type") or ""),
        )
        if not b64:
            continue
        if mime not in ALLOWED_IMAGE_MIMES:
            raise SyncError("仅支持 PNG、JPEG 或 WebP 格式图片。")
        try:
            decoded = base64.b64decode(b64, validate=True)
        except Exception:
            raise SyncError("上传图片数据损坏，请重新选择。")
        if len(decoded) > MAX_SINGLE_IMAGE_BYTES:
            raise SyncError("单张图片不能超过 3MB，请压缩或裁剪后再传。")
        out.append({"mimeType": mime, "dataB64": base64.b64encode(decoded).decode("ascii")})
    return out


def _clean_str_list(raw: Any, limit: int = 8, item_max: int = 240) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for x in raw:
        s = str(x or "").strip()
        if s:
            out.append(s[:item_max])
        if len(out) >= limit:
            break
    return out


def _parse_iso_ms(raw: Any) -> int:
    if isinstance(raw, (int, float)) and raw > 0:
        v = int(raw)
        return v * 1000 if v < 10_000_000_000 else v
    s = str(raw or "").strip()
    if not s:
        return 0
    try:
        iso = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except Exception:
        return 0


def _build_locked_sig(locked_items: list[dict[str, Any]]) -> str:
    ids = sorted(str(x.get("id") or "") for x in locked_items)
    digest = hashlib.sha256("|".join(ids).encode("utf-8")).hexdigest()[:10]
    return f"{len(ids)}-{digest}"


def _format_award_label(game: dict[str, Any], award: dict[str, Any]) -> tuple[str, str, str]:
    title = str(game.get("title") or "").strip()
    alt = str(game.get("altTitle") or "").strip()
    game_label = f"{title}（{alt}）" if alt and alt != title else title

    name = str(award.get("name") or "").strip()
    orig = str(award.get("origName") or "").strip()
    award_label = f"{name}（{orig}）" if orig and orig != name else name

    noun = "奖杯" if str(game.get("platform") or "").lower() in ("ps5", "ps4", "psn") else "成就"
    return game_label, award_label, noun


class AIAssistantService:
    """High-level Gemini assistant actions backed by SQLite caching."""

    def __init__(self, db_path: Path, client: GeminiClient | None = None) -> None:
        self.client = client or GeminiClient()
        self.cache = AICacheStore(db_path)

    def _require_cfg(self, ai_cfg: dict[str, Any] | None) -> dict[str, Any]:
        cfg = ai_cfg or {}
        if not self.client.is_configured(cfg):
            raise SyncError("尚未配置 AI API Key，请前往「我的游戏库 → 同步设置 → AI 助手」填写后再试。")
        return cfg

    # ---------- 1 & 7. Guide Companion Q&A + Multimodal Screenshots ----------
    def guide_ask(
        self,
        game: dict[str, Any],
        stage: dict[str, Any],
        checked_map: dict[str, bool],
        question: str,
        ai_cfg: dict[str, Any],
        *,
        images: list[dict[str, str]] | None = None,
        use_search: bool = True,
    ) -> dict[str, Any]:
        cfg = self._require_cfg(ai_cfg)
        q = (question or "").strip()[:1200]
        valid_images = validate_uploaded_images(images)
        if not q and not valid_images:
            raise SyncError("请输入提问或上传一张卡关截图。")
        if not q and valid_images:
            q = "我在这个画面卡住了，请结合当前阶段攻略告诉我我现在大概在哪、下一步应该做什么。"

        meta = game.get("meta") or {}
        title = str(meta.get("title") or game.get("id") or "")
        platform = str(meta.get("platform") or "").strip()
        raw_aliases: list[str] = []
        seen_alias: set[str] = {title}
        for a in meta.get("aliases") or []:
            s = str(a).strip()
            if s and s not in seen_alias:
                seen_alias.add(s)
                raw_aliases.append(s)
        ascii_aliases = [a for a in raw_aliases if a.isascii()][:4]
        other_aliases = [a for a in raw_aliases if not a.isascii()][:4]
        aliases = (other_aliases + ascii_aliases)[:8]
        game_identity = f"《{title}》"
        if platform:
            game_identity += f"（平台：{platform}）"
        if aliases:
            game_identity += f"（别名：{' / '.join(aliases)}）"

        stage_title = str(stage.get("title") or stage.get("id") or "")
        checklist = stage.get("checklist") or []
        unchecked = [it for it in checklist if not checked_map.get(it.get("id"))]
        checked_count = len(checklist) - len(unchecked)

        checklist_lines = []
        for it in checklist[:60]:
            mark = "[已完成]" if checked_map.get(it.get("id")) else "[未完成]"
            area = f" ({it.get('area')})" if it.get("area") else ""
            checklist_lines.append(f"- {mark} {it.get('id')}{area}: {it.get('label', '')}")

        md_snippet = str(stage.get("markdown") or "")[:12000]
        if use_search:
            mode_guidance = (
                "你现在处于【联网核实模式】，必须先使用 Google 搜索检索外部权威攻略与社区实机资料"
                "（如 PowerPyx、IGN、Zelda Dungeon、Game8、Fextralife、PSNProfiles、巴哈姆特、游民星空等，"
                "注意结合游戏英文别名与当前平台/重制版本），对玩家提问做独立核验与扩展补充。\n"
                "请参考但绝不简单照抄或同义复述下方【当前阶段攻略正文】：\n"
                "1. 若下方正文已写明该收集品/步骤：重点通过联网核实确认准确性，并主动补充正文未展开的"
                "具体地标参照物、路线视角细节、易卡住的操作技巧、前置条件或版本差异（如重制版与原版改动），"
                "避免把下方列表换句话抄一遍；\n"
                "2. 若联网检索到的权威攻略与下方正文存在出入、疑似笔误或版本分歧：请明确标出「站内攻略写法 vs 联网核实结论」；\n"
                "3. 若下方正文未覆盖玩家询问的细节：以联网检索到的可靠信息为主给出清晰可执行的分步解答，"
                "仍有分歧时坦诚注明，绝不编造点位或数值；\n"
                "4. 同时严格对照【当前阶段清单状态】（区分 [已完成] 与 [未完成]），优先提醒顺路未勾选项；"
                "若上传了截图，结合画面线索辨认当前位置并给出不剧透后续剧情的下一步指引。"
            )
        else:
            mode_guidance = (
                "请优先依据下方真实攻略内容与玩家尚未勾选的待办回答，语气友好简洁、可执行；\n"
                "若玩家上传了截图，请仔细辨认界面线索（地标、机关、地图标号、任务提示）并给出不剧透后续剧情的下一步指引。\n"
                "若攻略文本未覆盖玩家询问的细节，请诚实说明并建议开启「联网核实」进一步检索，绝不编造点位或数值。"
            )

        prompt = (
            f"你是{game_identity}的贴身游戏伴游助手。玩家正在阅读阶段「{stage_title}」，"
            f"当前进度 {checked_count}/{len(checklist)} 项已完成。\n"
            f"{mode_guidance}\n\n"
            f"【当前阶段清单状态】\n" + "\n".join(checklist_lines) + "\n\n"
            f"【当前阶段攻略正文】\n{md_snippet}\n\n"
            f"【玩家提问】\n{q}\n\n"
            f"请输出严格 JSON：\n"
            '{"answer": "清晰的中文分步回答（可用换行和 1. 2. 列表，重要小节可用 **加粗**）", "suggestedIds": ["最多3个最相关的未完成清单 id"]}'
        )
        guide_ask_schema = {
            "type": "object",
            "properties": {
                "answer": {"type": "string"},
                "suggestedIds": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["answer", "suggestedIds"],
        }
        valid_ids = {str(it.get("id") or "") for it in unchecked}
        parsed, sources, search_meta = self.client.generate_json_with_meta(
            prompt,
            cfg,
            images=valid_images or None,
            use_search=bool(use_search),
            json_schema=guide_ask_schema,
            timeout=60.0 if use_search else 50.0,
            error_prefix="伴游助手暂未返回有效内容，请稍后再试。",
        )
        answer = str(parsed.get("answer") or "").strip()
        if not answer:
            raise SyncError("伴游助手未生成有效回答。")
        suggested = [sid for sid in _clean_str_list(parsed.get("suggestedIds"), limit=5, item_max=80) if sid in valid_ids]

        search_status = str(search_meta.get("searchStatus") or ("not_triggered" if use_search else "off"))
        search_note_map = {
            "not_triggered": "模型判断当前页或截图信息已足够，本次未额外发起外部搜索。",
            "provider_unsupported": "当前 AI 接口为 OpenAI 兼容模式，不支持 Google 联网核实（可在同步设置切换 Gemini API）。",
            "relay_fallback": "当前自定义中转接口不支持 google_search 工具，本次已自动降级为仅结合本页攻略回答。",
        }
        return {
            "answer": answer,
            "suggestedIds": suggested,
            "sources": sources,
            "checkedCount": checked_count,
            "totalCount": len(checklist),
            "searchRequested": bool(use_search),
            "searchExecuted": bool(search_meta.get("searchExecuted")),
            "searchQueries": list(search_meta.get("searchQueries") or []),
            "searchStatus": search_status,
            "searchNote": search_note_map.get(search_status, ""),
        }

    # ---------- 9. Next-Step TTS Voice Briefing ----------
    def build_tts_script(
        self,
        game: dict[str, Any],
        stage: dict[str, Any],
        checked_map: dict[str, bool],
    ) -> tuple[str, list[dict[str, str]]]:
        title = str((game.get("meta") or {}).get("title") or game.get("id") or "")
        stage_title = str(stage.get("title") or stage.get("id") or "")
        checklist = stage.get("checklist") or []
        unchecked = [it for it in checklist if not checked_map.get(it.get("id"))]
        if not unchecked:
            return (
                f"太棒啦！《{title}》的「{stage_title}」全部收集项都已经完成，可以安心推进下一阶段了。",
                [],
            )
        picked = unchecked[:3]
        lines = [f"《{title}》「{stage_title}」还剩 {len(unchecked)} 项。接下来先做这 {len(picked)} 项："]
        picked_out: list[dict[str, str]] = []
        for idx, it in enumerate(picked, start=1):
            label = str(it.get("label") or "").strip()
            area = str(it.get("area") or "").strip()
            clean_label = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", label)
            loc = f"，在{area}" if area and area not in clean_label else ""
            lines.append(f"第{idx}项：{clean_label}{loc}。")
            picked_out.append({"id": str(it.get("id") or ""), "label": clean_label})
        return " ".join(lines), picked_out

    def guide_tts(
        self,
        game: dict[str, Any],
        stage: dict[str, Any],
        checked_map: dict[str, bool],
        ai_cfg: dict[str, Any] | None,
    ) -> dict[str, Any]:
        script, items = self.build_tts_script(game, stage, checked_map)
        cfg = ai_cfg or {}
        if not self.client.is_configured(cfg):
            return {
                "mode": "browser_tts",
                "script": script,
                "items": items,
                "fallbackReason": "未配置 Gemini API Key，已改用本机语音播报。",
            }
        try:
            audio_bytes, mime_type = self.client.synthesize_speech(script, cfg)
            return {
                "mode": "gemini_tts",
                "script": script,
                "items": items,
                "audioB64": base64.b64encode(audio_bytes).decode("ascii"),
                "mimeType": mime_type,
            }
        except SyncError as e:
            return {
                "mode": "browser_tts",
                "script": script,
                "items": items,
                "fallbackReason": str(e),
            }

    # ---------- 4. Grounded Single-Award Lookup ----------
    def award_lookup(
        self,
        game: dict[str, Any],
        award: dict[str, Any],
        ai_cfg: dict[str, Any],
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        cache_key = f"{game['id']}:{award['id']}"
        if not force:
            cached = self.cache.get("award_lookup", cache_key)
            if cached:
                cached["cached"] = True
                return cached

        cfg = self._require_cfg(ai_cfg)
        game_label, award_label, noun = _format_award_label(game, award)
        desc = str(award.get("description") or "").strip()
        rarity = award.get("rarityPct")
        rarity_txt = f"，全球达成率 {float(rarity):.1f}%" if rarity is not None else ""

        prompt = (
            f"请使用 Google 搜索核实电子游戏《{game_label}》的{noun}「{award_label}」"
            f"（官方说明：{desc or '无'}{rarity_txt}）的准确解锁方法。\n"
            "严格要求：\n"
            "1. 忠实于当前权威攻略（如 PowerPyx、PSNProfiles、Steam 社区指南、游民星空等）；\n"
            "2. 若某项细节各源存在分歧或不确定，请在 tips 里明确标注，不要编造；\n"
            "3. 输出严格 JSON（不要 markdown 代码块外文字）：\n"
            '{\n'
            '  "missable": true,\n'
            '  "missableNote": "简短说明是否容易错过及截止时机",\n'
            '  "difficulty": "简单/中等/较难/极难",\n'
            '  "estimatedTime": "例如 10 分钟 / 随主线推进",\n'
            '  "prerequisites": ["前置条件1"],\n'
            '  "steps": ["步骤1", "步骤2"],\n'
            '  "tips": "额外注意点或分歧提示"\n'
            '}'
        )
        parsed, sources = self.client.generate_json(
            prompt,
            cfg,
            use_search=True,
            timeout=50.0,
            error_prefix="未能获取有效的解锁说明 JSON。",
        )
        result = {
            "awardId": str(award.get("id") or ""),
            "missable": bool(parsed.get("missable", False)),
            "missableNote": str(parsed.get("missableNote") or "").strip()[:260],
            "difficulty": str(parsed.get("difficulty") or "中等").strip()[:24],
            "estimatedTime": str(parsed.get("estimatedTime") or "").strip()[:60],
            "prerequisites": _clean_str_list(parsed.get("prerequisites"), limit=6, item_max=200),
            "steps": _clean_str_list(parsed.get("steps"), limit=8, item_max=280),
            "tips": str(parsed.get("tips") or "").strip()[:400],
            "sources": sources,
        }
        result["updatedAt"] = self.cache.set("award_lookup", cache_key, result)
        result["cached"] = False
        return result

    # ---------- 3. Spoiler-Safe 3-Level Hidden Award Hints ----------
    def award_hint(
        self,
        game: dict[str, Any],
        award: dict[str, Any],
        level: int,
        ai_cfg: dict[str, Any],
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        req_level = max(1, min(3, int(level or 1)))
        cache_key = f"{game['id']}:{award['id']}"
        cached = None if force else self.cache.get("award_hint", cache_key)
        if not cached:
            cfg = self._require_cfg(ai_cfg)
            game_label, award_label, noun = _format_award_label(game, award)
            desc = str(award.get("description") or "").strip()
            prompt = (
                f"请用 Google 搜索确认《{game_label}》的隐藏{noun}「{award_label}」（解锁条件：{desc or '未知'}）。\n"
                "现在请写 3 级渐进式防剧透提示：\n"
                "- level1：只提示大致章节/区域/游玩阶段，绝对禁止剧透剧情反转、Boss 名字或具体结局；\n"
                "- level2：提示涉及的玩法系统或大致触发方向，仍避免直接说出最终谜底；\n"
                "- level3：给出准确、可执行的完整解锁步骤。\n"
                "仅输出合法 JSON：\n"
                '{"level1": "...", "level2": "...", "level3": "..."}'
            )
            parsed, sources = self.client.generate_json(
                prompt,
                cfg,
                use_search=True,
                timeout=45.0,
                error_prefix="未能生成渐进提示，请稍后重试。",
            )
            cached = {
                "awardId": str(award.get("id") or ""),
                "level1": str(parsed.get("level1") or "").strip()[:300],
                "level2": str(parsed.get("level2") or "").strip()[:360],
                "level3": str(parsed.get("level3") or "").strip()[:600],
                "sources": sources,
            }
            cached["updatedAt"] = self.cache.set("award_hint", cache_key, cached)
            from_cache = False
        else:
            from_cache = True

        # Only reveal hints up to the requested level so spoiler text is never sent early
        revealed: dict[str, str] = {}
        for lv in range(1, req_level + 1):
            key = f"level{lv}"
            if cached.get(key):
                revealed[key] = str(cached[key])

        return {
            "awardId": str(award.get("id") or ""),
            "level": req_level,
            "hints": revealed,
            "sources": cached.get("sources") or [] if req_level >= 3 else [],
            "updatedAt": cached.get("updatedAt") or 0,
            "cached": from_cache,
        }

    # ---------- 2. Full Award Audit & Remaining Platinum Roadmap ----------
    def award_plan(
        self,
        game: dict[str, Any],
        awards_payload: dict[str, Any],
        ai_cfg: dict[str, Any],
        *,
        dossier: dict[str, Any] | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        items = awards_payload.get("items") or []
        locked = [x for x in items if not x.get("earned")]
        if not locked:
            return {
                "summary": "恭喜！本游戏所有奖杯/成就已全部解锁，无需补杯路线。",
                "estimatedRemainingHours": "",
                "tags": {},
                "roadmap": [],
                "sources": [],
                "cached": True,
                "lockedSignature": _build_locked_sig([]),
                "stale": False,
            }

        sig = _build_locked_sig(locked)
        cache_key = str(game["id"])
        if not force:
            cached = self.cache.get("award_plan", cache_key)
            if cached:
                cached["cached"] = True
                cached["stale"] = cached.get("lockedSignature") != sig
                return cached

        cfg = self._require_cfg(ai_cfg)
        title = str(game.get("title") or "")
        alt = str(game.get("altTitle") or "")
        game_label = f"{title}（{alt}）" if alt and alt != title else title
        noun = "奖杯" if str(game.get("platform") or "").lower() in ("ps5", "ps4", "psn") else "成就"

        compact_locked = [
            {
                "id": str(x.get("id") or ""),
                "name": str(x.get("name") or ""),
                "origName": str(x.get("origName") or ""),
                "desc": str(x.get("description") or "")[:140],
                "rarity": x.get("rarityPct"),
                "hidden": bool(x.get("hidden")),
                "type": str(x.get("type") or ""),
            }
            for x in locked[:120]
        ]
        ppx = (dossier or {}).get("powerpyx") or {}
        ppx_hint = ""
        if isinstance(ppx, dict) and ppx.get("found"):
            ppx_hint = (
                f"\n参考 PowerPyx 摘要：难度={ppx.get('difficulty', '')}，"
                f"预计耗时={ppx.get('hours', '')}，易错过={ppx.get('missables', '')}，"
                f"周目数={ppx.get('playthroughs', '')}。"
            )

        prompt = (
            f"请结合 Google 搜索，为游戏《{game_label}》剩余的 {len(locked)} 项未解锁{noun}做一次「补杯体检与剩余路线规划」。"
            f"{ppx_hint}\n"
            f"分类枚举仅限：missable(易错过), multi_playthrough(需多周目), online(联机), "
            f"collectible(收集), difficulty(难度), story(流程必得), grind(刷取)。\n"
            f"未解锁清单（仅使用以下真实 id）：\n{json.dumps(compact_locked, ensure_ascii=False)}\n\n"
            "请输出严格 JSON：\n"
            '{\n'
            '  "summary": "总体评估与优先策略（2-4句中文）",\n'
            '  "estimatedRemainingHours": "例如 8-12 小时",\n'
            '  "tags": {\n'
            '    "<award_id>": {"categories": ["missable", "collectible"], "note": "一句话风险或提示"}\n'
            '  },\n'
            '  "roadmap": [\n'
            '    {"phase": "第一阶段：优先防错过/随主线", "advice": "执行建议", "awardIds": ["id1", "id2"]}\n'
            '  ]\n'
            '}'
        )
        valid_ids = {str(x.get("id") or "") for x in locked}
        parsed, sources = self.client.generate_json(
            prompt,
            cfg,
            use_search=True,
            timeout=65.0,
            error_prefix="未能生成补杯体检报告，请稍后再试。",
        )

        clean_tags: dict[str, dict[str, Any]] = {}
        raw_tags = parsed.get("tags")
        if isinstance(raw_tags, dict):
            for aid, tinfo in raw_tags.items():
                aid_s = str(aid or "").strip()
                if aid_s not in valid_ids or not isinstance(tinfo, dict):
                    continue
                cats = [
                    c for c in _clean_str_list(tinfo.get("categories"), limit=4, item_max=30)
                    if c in ALLOWED_AWARD_CATEGORIES
                ]
                note = str(tinfo.get("note") or "").strip()[:140]
                if cats or note:
                    clean_tags[aid_s] = {"categories": cats, "note": note}

        clean_roadmap: list[dict[str, Any]] = []
        raw_rm = parsed.get("roadmap")
        if isinstance(raw_rm, list):
            for step in raw_rm[:8]:
                if not isinstance(step, dict):
                    continue
                aids = [
                    aid for aid in _clean_str_list(step.get("awardIds"), limit=40, item_max=80)
                    if aid in valid_ids
                ]
                phase = str(step.get("phase") or "").strip()[:100]
                advice = str(step.get("advice") or "").strip()[:400]
                if phase or advice:
                    clean_roadmap.append({"phase": phase, "advice": advice, "awardIds": aids})

        result = {
            "summary": str(parsed.get("summary") or "").strip()[:600],
            "estimatedRemainingHours": str(parsed.get("estimatedRemainingHours") or "").strip()[:50],
            "tags": clean_tags,
            "roadmap": clean_roadmap,
            "sources": sources,
            "lockedSignature": sig,
            "lockedCount": len(locked),
            "stale": False,
        }
        result["updatedAt"] = self.cache.set("award_plan", cache_key, result)
        result["cached"] = False
        return result

    # ---------- Helper: Compact Library Context ----------
    @staticmethod
    def _compact_game_row(g: dict[str, Any], dossier: dict[str, Any] | None = None) -> dict[str, Any]:
        ppx = (dossier or {}).get("powerpyx") or {}
        total_aw = int(g.get("achievementsTotal") or 0)
        earned_aw = int(g.get("achievementsUnlocked") or 0)
        row: dict[str, Any] = {
            "id": str(g.get("id") or ""),
            "title": str(g.get("title") or ""),
            "platform": str(g.get("platform") or ""),
            "status": str(g.get("status") or ""),
            "playtimeHours": round(float(g.get("playtimeMinutes") or 0) / 60.0, 1),
            "totalAwards": total_aw,
            "earnedAwards": earned_aw,
            "remainingAwards": max(0, total_aw - earned_aw) if total_aw > 0 else 0,
            "progressPct": round(earned_aw / total_aw * 100.0, 1) if total_aw > 0 else None,
            "hasGuide": bool(g.get("guideId")),
        }
        if g.get("altTitle") and g.get("altTitle") != g.get("title"):
            row["altTitle"] = str(g["altTitle"])[:80]
        if g.get("ownership") and g.get("ownership") != "unknown":
            row["ownership"] = str(g["ownership"])
        if g.get("lastPlayedAt"):
            row["lastPlayedDate"] = datetime.fromtimestamp(int(g["lastPlayedAt"]) / 1000.0, tz=CN_TZ).strftime("%Y-%m-%d")
        if g.get("notes"):
            row["notes"] = str(g["notes"])[:100]
        if isinstance(ppx, dict) and ppx.get("found"):
            if ppx.get("difficulty"):
                row["ppxDifficulty"] = str(ppx["difficulty"])[:40]
            if ppx.get("hours"):
                row["ppxHours"] = str(ppx["hours"])[:40]
        return row

    # ---------- 5. "What Should I Play Tonight?" Recommender ----------
    def recommend_tonight(
        self,
        library_games: list[dict[str, Any]],
        dossiers_map: dict[str, dict[str, Any]],
        scenario: str,
        ai_cfg: dict[str, Any],
        *,
        custom_query: str = "",
    ) -> dict[str, Any]:
        cfg = self._require_cfg(ai_cfg)
        candidates = [
            g for g in library_games
            if not g.get("hidden") and g.get("status") not in ("platinum", "wishlist")
        ]
        if not candidates:
            raise SyncError("当前游戏库里暂无可推荐的待玩/进行中作品。")

        # Prioritize active/progress-heavy/recent games so cap stays high-signal
        def sort_key(g: dict[str, Any]) -> tuple[int, int, int]:
            st = g.get("status") or ""
            total_aw = int(g.get("achievementsTotal") or 0)
            earned_aw = int(g.get("achievementsUnlocked") or 0)
            pct = int(earned_aw / total_aw * 100) if total_aw > 0 else 0
            st_rank = 3 if st == "playing" else (2 if st in ("completed", "dropped") else 1)
            return (st_rank, pct, int(g.get("lastPlayedAt") or 0))

        candidates.sort(key=sort_key, reverse=True)
        pool = candidates[:80]
        valid_ids = {str(g["id"]) for g in pool}
        compact = [self._compact_game_row(g, dossiers_map.get(g["id"])) for g in pool]

        scenario_map = {
            "quick45": "今晚只有约 45 分钟碎片时间，想玩上手快、有明确阶段正反馈或可以顺手推 1~2 个奖杯/成就的游戏。",
            "easy_plat": "想趁周末或近期轻松收一座白金/100% 全成就，优先考虑剩余成就少、难度亲民、进度已经靠前的作品。",
            "clear_backlog": "想把库里玩了一半但搁置/吃灰很久的坑重新捡起来清掉。",
        }
        goal_desc = scenario_map.get(scenario, "")
        if custom_query.strip():
            goal_desc = (goal_desc + "\n玩家补充要求：" if goal_desc else "玩家要求：") + custom_query.strip()[:300]
        if not goal_desc:
            goal_desc = scenario_map["quick45"]

        prompt = (
            "你是玩家的私人游戏策展人。请严格从下方真实库存中挑选 2~3 款最合适的作品推荐给玩家。\n"
            f"当前场景：{goal_desc}\n"
            f"玩家库存（只允许使用其中真实 id）：\n{json.dumps(compact, ensure_ascii=False)}\n\n"
            "输出严格 JSON：\n"
            '{\n'
            '  "headline": "一句带氛围感的中文推荐主题",\n'
            '  "picks": [\n'
            '    {"gameId": "真实id", "reason": "为什么现在玩它最合适（引用真实进度/时长）", "nextAction": "今晚打开后的第一件事", "estimatedSession": "例如 30-45 分钟"}\n'
            '  ]\n'
            '}'
        )
        parsed, _ = self.client.generate_json(
            prompt,
            cfg,
            timeout=40.0,
            error_prefix="未能生成推荐结果，请稍后重试。",
        )
        game_by_id = {str(g["id"]): g for g in pool}
        picks = []
        raw_picks = parsed.get("picks")
        if isinstance(raw_picks, list):
            for p in raw_picks[:3]:
                if not isinstance(p, dict):
                    continue
                gid = str(p.get("gameId") or "").strip()
                if gid not in valid_ids:
                    continue
                g_row = game_by_id[gid]
                picks.append(
                    {
                        "gameId": gid,
                        "title": g_row.get("title") or gid,
                        "platform": g_row.get("platform") or "",
                        "reason": str(p.get("reason") or "").strip()[:240],
                        "nextAction": str(p.get("nextAction") or "").strip()[:160],
                        "estimatedSession": str(p.get("estimatedSession") or "").strip()[:40],
                    }
                )
        if not picks:
            raise SyncError("AI 未能匹配到库内真实作品，请换个说法重试。")
        return {
            "headline": str(parsed.get("headline") or "为你挑选的今晚片单").strip()[:80],
            "scenario": scenario,
            "picks": picks,
        }

    # ---------- 6a. Semantic Library Filter ----------
    def semantic_filter(
        self,
        library_games: list[dict[str, Any]],
        dossiers_map: dict[str, dict[str, Any]],
        query: str,
        ai_cfg: dict[str, Any],
    ) -> dict[str, Any]:
        cfg = self._require_cfg(ai_cfg)
        q = (query or "").strip()[:300]
        if not q:
            raise SyncError("请输入你想筛选的条件，例如「PS5 上 20 小时内能白金的游戏」。")

        visible = [g for g in library_games if not g.get("hidden")]
        pool = visible[:250]
        valid_ids = {str(g["id"]) for g in pool}
        compact = [self._compact_game_row(g, dossiers_map.get(g["id"])) for g in pool]
        today = datetime.now(tz=CN_TZ).strftime("%Y-%m-%d")

        prompt = (
            f"今天是 {today}。请根据玩家的自然语言筛选要求，从下列游戏库 JSON 中挑出所有符合条件的 gameId。\n"
            f"筛选条件：{q}\n"
            f"你也可以利用自己对游戏类型（如 JRPG、动作、类魂、肉鸽、Galgame、休闲等）和常见白金时长的常识判断，但只能返回下列真实存在的 id。\n"
            f"游戏库：\n{json.dumps(compact, ensure_ascii=False)}\n\n"
            "输出严格 JSON：\n"
            '{"summary": "一句话解释匹配结果与依据", "gameIds": ["id1", "id2"]}'
        )
        parsed, _ = self.client.generate_json(
            prompt,
            cfg,
            timeout=40.0,
            error_prefix="语义筛选失败，请稍后重试。",
        )
        matched = [
            gid for gid in _clean_str_list(parsed.get("gameIds"), limit=250, item_max=120)
            if gid in valid_ids
        ]
        # Preserve order and dedupe
        deduped = list(dict.fromkeys(matched))
        return {
            "query": q,
            "summary": str(parsed.get("summary") or f"共匹配到 {len(deduped)} 款符合条件的作品。").strip()[:220],
            "gameIds": deduped,
        }

    # ---------- 6b. Exact Python Play Report + AI Commentary ----------
    def compute_report_stats(
        self,
        library_games: list[dict[str, Any]],
        awards_cache_map: dict[str, dict[str, Any]],
        period: str = "month",
    ) -> dict[str, Any]:
        now = now_ms()
        if period == "month":
            cutoff = now - 30 * 24 * 3600 * 1000
            label = "近 30 天"
        elif period == "quarter":
            cutoff = now - 90 * 24 * 3600 * 1000
            label = "近 90 天"
        else:
            cutoff = 0
            label = "全部记录"

        visible = [g for g in library_games if not g.get("hidden")]
        platform_counts: dict[str, int] = Counter(str(g.get("platform") or "other") for g in visible)
        status_counts: dict[str, int] = Counter(str(g.get("status") or "backlog") for g in visible)
        total_hours = round(sum(float(g.get("playtimeMinutes") or 0) for g in visible) / 60.0, 1)

        unlocked_events: list[dict[str, Any]] = []
        day_counts: Counter[str] = Counter()
        game_unlock_counts: Counter[str] = Counter()

        for g in visible:
            gid = str(g["id"])
            aw = awards_cache_map.get(gid) or {}
            for item in aw.get("items") or []:
                if not item.get("earned"):
                    continue
                ts = _parse_iso_ms(item.get("earnedAt"))
                if cutoff > 0 and (ts <= 0 or ts < cutoff):
                    continue
                rarity = item.get("rarityPct")
                unlocked_events.append(
                    {
                        "gameId": gid,
                        "gameTitle": str(g.get("title") or ""),
                        "platform": str(g.get("platform") or ""),
                        "awardName": str(item.get("name") or ""),
                        "type": str(item.get("type") or ""),
                        "rarityPct": float(rarity) if rarity is not None else None,
                        "earnedAt": ts,
                    }
                )
                if ts > 0:
                    day_str = datetime.fromtimestamp(ts / 1000.0, tz=CN_TZ).strftime("%Y-%m-%d")
                    day_counts[day_str] += 1
                game_unlock_counts[gid] += 1

        with_rarity = [e for e in unlocked_events if e["rarityPct"] is not None]
        with_rarity.sort(key=lambda x: x["rarityPct"])
        rarest = with_rarity[:3]

        peak_day = ""
        peak_day_count = 0
        if day_counts:
            peak_day, peak_day_count = day_counts.most_common(1)[0]

        platinums = [
            {
                "gameId": str(g["id"]),
                "title": str(g.get("title") or ""),
                "platform": str(g.get("platform") or ""),
            }
            for g in visible
            if g.get("status") == "platinum"
            or (int(g.get("achievementsTotal") or 0) > 0 and int(g.get("achievementsUnlocked") or 0) >= int(g.get("achievementsTotal") or 0))
        ][:12]

        stale_backlog = []
        for g in visible:
            total_aw = int(g.get("achievementsTotal") or 0)
            earned_aw = int(g.get("achievementsUnlocked") or 0)
            if g.get("status") == "platinum" or (total_aw > 0 and earned_aw >= total_aw):
                continue
            if earned_aw > 0 or float(g.get("playtimeMinutes") or 0) >= 120:
                stale_backlog.append(
                    {
                        "gameId": str(g["id"]),
                        "title": str(g.get("title") or ""),
                        "platform": str(g.get("platform") or ""),
                        "earned": earned_aw,
                        "total": total_aw,
                        "progressPct": round(earned_aw / total_aw * 100.0, 1) if total_aw > 0 else None,
                        "lastPlayedAt": int(g.get("lastPlayedAt") or 0),
                    }
                )
        stale_backlog.sort(key=lambda x: (x["lastPlayedAt"] or 0, -(x["progressPct"] or 0)))
        stale_backlog = stale_backlog[:5]

        return {
            "period": period,
            "periodLabel": label,
            "totalGames": len(visible),
            "totalHours": total_hours,
            "platformCounts": dict(platform_counts),
            "statusCounts": dict(status_counts),
            "unlockedCount": len(unlocked_events),
            "activeDays": len(day_counts),
            "peakDay": peak_day,
            "peakDayCount": peak_day_count,
            "rarestAwards": rarest,
            "platinumCount": len(platinums),
            "platinums": platinums,
            "staleBacklog": stale_backlog,
            "topGameCount": len(game_unlock_counts),
        }

    def play_report(
        self,
        library_games: list[dict[str, Any]],
        awards_cache_map: dict[str, dict[str, Any]],
        ai_cfg: dict[str, Any] | None,
        *,
        period: str = "month",
        force: bool = False,
    ) -> dict[str, Any]:
        norm_period = period if period in ("month", "quarter", "all") else "month"
        today_key = datetime.now(tz=CN_TZ).strftime("%Y-%m-%d")
        cache_key = f"{norm_period}:{today_key}"
        stats = self.compute_report_stats(library_games, awards_cache_map, period=norm_period)

        if not self.client.is_configured(ai_cfg):
            return {
                "stats": stats,
                "ai": None,
                "cached": False,
                "notice": "尚未配置 AI Key，当前展示精确统计数据。",
            }

        if not force:
            cached = self.cache.get("play_report", cache_key, max_age_ms=REPORT_CACHE_TTL_MS)
            if cached and isinstance(cached.get("ai"), dict):
                return {"stats": stats, "ai": cached["ai"], "cached": True}

        prompt = (
            "以下是系统从 SQLite 精确统计出的玩家游玩战报数据（严禁篡改任何数字！）。\n"
            "请以幽默、有温度、像资深游戏编辑一样的口吻生成一份战报评语和 3 个清坑小目标：\n"
            f"{json.dumps(stats, ensure_ascii=False)}\n\n"
            "输出严格 JSON：\n"
            '{\n'
            '  "title": "战报标题（如：沉稳的藏馆巡礼 / 狂飙的收杯周）",\n'
            '  "comment": "3-4句结合具体数字与最稀有奖杯的中文锐评",\n'
            '  "topGoals": ["可执行目标1", "可执行目标2", "可执行目标3"]\n'
            '}'
        )
        parsed, _ = self.client.generate_json(
            prompt,
            ai_cfg or {},
            timeout=35.0,
            error_prefix="未能生成战报评语。",
        )
        ai_block = {
            "title": str(parsed.get("title") or "藏馆游玩战报").strip()[:60],
            "comment": str(parsed.get("comment") or "").strip()[:500],
            "topGoals": _clean_str_list(parsed.get("topGoals"), limit=3, item_max=140),
        }
        self.cache.set("play_report", cache_key, {"ai": ai_block})
        return {"stats": stats, "ai": ai_block, "cached": False}

    # ---------- 8a. Stage Route Map Visual Cross-Check ----------
    def audit_stage_maps(
        self,
        game: dict[str, Any],
        game_dir: Path,
        stage: dict[str, Any],
        ai_cfg: dict[str, Any],
    ) -> dict[str, Any]:
        cfg = self._require_cfg(ai_cfg)
        assets_dir = (game_dir / "assets").resolve()
        raw_maps = stage.get("maps") or []
        images: list[dict[str, str]] = []
        map_names: list[str] = []

        for m in raw_maps[:4]:
            file_name = str(m.get("file") or "").strip()
            if not file_name:
                continue
            # Strictly keep file inside <game_dir>/assets to block path traversal
            rel = Path(file_name)
            if rel.is_absolute() or ".." in rel.parts:
                continue
            target = (assets_dir / rel.name).resolve()
            if not target.is_relative_to(assets_dir) or not target.is_file():
                continue
            data = target.read_bytes()
            if len(data) > MAX_SINGLE_IMAGE_BYTES:
                continue
            mime = mimetypes.guess_type(target.name)[0] or "image/webp"
            if mime not in ALLOWED_IMAGE_MIMES:
                mime = "image/webp"
            images.append({"mimeType": mime, "dataB64": base64.b64encode(data).decode("ascii")})
            map_names.append(target.name)

        if not images:
            raise SyncError("当前阶段没有可供核对的本地路线图。")

        title = str((game.get("meta") or {}).get("title") or game.get("id") or "")
        stage_title = str(stage.get("title") or stage.get("id") or "")
        checklist = [
            {"id": it.get("id"), "label": it.get("label"), "area": it.get("area", "")}
            for it in (stage.get("checklist") or [])[:80]
        ]
        md_snippet = str(stage.get("markdown") or "")[:9000]

        prompt = (
            f"你是游戏攻略路线图质检编辑。请仔细查看附带的 {len(images)} 张路线图（文件名依次为：{', '.join(map_names)}），"
            f"并与《{title}》「{stage_title}」的清单与正文交叉核对：\n"
            "1. 检查图中的序号/标号是否漏标、重复或跳号；\n"
            "2. 检查图上区域名称或关键地标是否与文字描述一致；\n"
            "3. 检查图上文字是否有明显错别字、重叠遮挡或难以辨认。\n"
            f"【清单】\n{json.dumps(checklist, ensure_ascii=False)}\n\n"
            f"【正文摘要】\n{md_snippet}\n\n"
            "请输出严格 JSON（severity 仅限 ok/warn/error）：\n"
            '{\n'
            '  "score": 90,\n'
            '  "summary": "整体质检结论（1-3句）",\n'
            '  "issues": [\n'
            '    {"mapFile": "xxx.webp", "severity": "warn", "summary": "问题描述", "suggestion": "修正建议"}\n'
            '  ]\n'
            '}'
        )
        parsed, _ = self.client.generate_json(
            prompt,
            cfg,
            images=images,
            timeout=65.0,
            error_prefix="路线图核对未能返回有效 JSON。",
        )
        try:
            score = max(0, min(100, int(parsed.get("score") or 0)))
        except (TypeError, ValueError):
            score = 0
        issues = []
        if isinstance(parsed.get("issues"), list):
            for it in parsed["issues"][:20]:
                if not isinstance(it, dict):
                    continue
                sev = str(it.get("severity") or "warn").lower()
                if sev not in ("ok", "warn", "error"):
                    sev = "warn"
                issues.append(
                    {
                        "mapFile": str(it.get("mapFile") or "").strip()[:80],
                        "severity": sev,
                        "summary": str(it.get("summary") or "").strip()[:260],
                        "suggestion": str(it.get("suggestion") or "").strip()[:260],
                    }
                )
        return {
            "mapsChecked": map_names,
            "score": score,
            "summary": str(parsed.get("summary") or "").strip()[:400],
            "issues": issues,
        }

    # ---------- 8b. Versioned Game Intelligence Draft Generator ----------
    def draft_version_notes(
        self,
        game: dict[str, Any],
        ai_cfg: dict[str, Any],
        *,
        version_hint: str = "",
        force: bool = False,
    ) -> dict[str, Any]:
        meta = game.get("meta") or {}
        title = str(meta.get("title") or game.get("id") or "")
        hint = (version_hint or str(meta.get("currentVersion") or "")).strip()[:40]
        cache_key = f"{game['id']}:{hint or 'latest'}"
        if not force:
            cached = self.cache.get("draft_version", cache_key, max_age_ms=REPORT_CACHE_TTL_MS)
            if cached:
                cached["cached"] = True
                return cached

        cfg = self._require_cfg(ai_cfg)
        today = datetime.now(tz=CN_TZ).strftime("%Y-%m-%d")
        prompt = (
            f"今天是 {today}。请使用 Google 搜索检索长线游戏《{title}》"
            + (f"版本 {hint}" if hint else "当前最新")
            + "的公开版本情报：限时活动与截止日期、有效兑换码、新增玩法/图纸/限定卡池重点。\n"
            "严格要求：\n"
            "1. 只能记录检索到的信息，若暂未查到官方实锤或存在分歧，请明确标注【待实机复核】，严禁编造兑换码或截止时间；\n"
            "2. 兑换码请使用 [[copy:兑换码]] 格式放在 markdown 中，待办清单请使用符合本站的 checklistDraft 结构；\n"
            "3. 输出严格 JSON：\n"
            '{\n'
            '  "versionLabel": "例如 3.1",\n'
            '  "title": "草稿标题",\n'
            '  "markdown": "完整 Markdown 草稿（待核实项标注【待复核】）",\n'
            '  "checklistDraft": [{"id": "prefix_v31_01", "label": "待办事项", "area": "分类或活动名"}]\n'
            '}'
        )
        parsed, sources = self.client.generate_json(
            prompt,
            cfg,
            use_search=True,
            timeout=65.0,
            error_prefix="未能生成新版本情报草稿。",
        )
        raw_cl = parsed.get("checklistDraft")
        clean_cl = []
        if isinstance(raw_cl, list):
            for idx, item in enumerate(raw_cl[:30], start=1):
                if not isinstance(item, dict):
                    continue
                lbl = str(item.get("label") or "").strip()[:180]
                if not lbl:
                    continue
                raw_id = re.sub(r"[^a-z0-9_]+", "_", str(item.get("id") or f"draft_{idx:02d}").lower()).strip("_")
                clean_cl.append(
                    {
                        "id": raw_id or f"draft_{idx:02d}",
                        "label": lbl,
                        "area": str(item.get("area") or "").strip()[:60],
                    }
                )
        result = {
            "versionLabel": str(parsed.get("versionLabel") or hint or "latest").strip()[:40],
            "title": str(parsed.get("title") or f"{title} 版本情报草稿").strip()[:120],
            "disclaimer": "以下内容由 Gemini 联网检索生成，仅为入库前草稿；兑换码、截止日期与点位请务必经实机或官方公告复核。",
            "markdown": str(parsed.get("markdown") or "").strip()[:12000],
            "checklistDraft": clean_cl,
            "sources": sources,
        }
        result["updatedAt"] = self.cache.set("draft_version", cache_key, result)
        result["cached"] = False
        return result
