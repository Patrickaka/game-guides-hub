#!/usr/bin/env python3
"""
Zero-dependency Model Context Protocol (MCP) Streamable HTTP server for Game Guides Hub.

Designed for ChatGPT Connectors / Developer Mode, ChatGPT Deep Research (search/fetch),
and general MCP 2025-03-26 / 2025-06-18 / 2025-11-25 clients.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any
from urllib.parse import quote

try:
    from library_sync import OWNERSHIPS, PLATFORMS as LIBRARY_PLATFORMS, STATUSES
    from mcp_oauth import AuthContext
except ImportError:
    from server.library_sync import OWNERSHIPS, PLATFORMS as LIBRARY_PLATFORMS, STATUSES
    from server.mcp_oauth import AuthContext


SUPPORTED_PROTOCOL_VERSIONS = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
LATEST_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]

SERVER_INFO = {
    "name": "game-guides-hub",
    "title": "Patrick 的冒险手札",
    "version": "1.0.0",
}

SERVER_INSTRUCTIONS = (
    "这是 Patrick 的私密游戏全收集攻略库与个人游戏库 MCP 服务。"
    "查阅攻略时建议先调用 list_guides 获取准确的 game_id，再用 get_guide_overview、"
    "get_stage_guide、search_guides 或 search_dossier 检索流程、地图说明、收集清单与终极档案。"
    "查询未收集条目请用 get_progress；用户明确要求记录/勾选或取消勾选进度时调用 update_checklist，"
    "且务必传入从攻略或进度中查到的真实 item_id。"
    "查询或更新 PS5 / Steam / Switch 个人游戏库使用 list_library_games、"
    "get_library_game_detail 与 update_library_game。"
)

# Non-entity UI configuration arrays in dossier.json that shouldn't pollute entity search
DOSSIER_UI_META_KEYS = frozenset(
    {
        "galaxyFilters",
        "coopCategories",
        "trophyCategories",
    }
)

HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$", re.MULTILINE)
CHECK_MARKER_RE = re.compile(r"\[\[check:([a-zA-Z0-9_.:-]+)\]\]")
MAX_JSONRPC_BATCH_SIZE = 20


class InsufficientScopeError(Exception):
    def __init__(self, required_scope: str, message: str = "") -> None:
        super().__init__(message or f"Insufficient scope: requires {required_scope}")
        self.required_scope = required_scope


class ToolExecutionError(Exception):
    """Expected user/input error surfaced cleanly as MCP isError=true."""


def _arg_str(args: dict[str, Any], key: str, default: str = "") -> str:
    val = args.get(key)
    if val is None:
        return default
    if not isinstance(val, str):
        raise ToolExecutionError(f"参数 {key} 必须为字符串。")
    return val.strip()


def _arg_bool(args: dict[str, Any], key: str, default: bool) -> bool:
    val = args.get(key)
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    raise ToolExecutionError(f"参数 {key} 必须为布尔值（true/false）。")


def _arg_int(args: dict[str, Any], key: str, default: int, *, min_val: int, max_val: int) -> int:
    val = args.get(key)
    if val is None:
        return default
    if isinstance(val, bool) or not isinstance(val, int):
        raise ToolExecutionError(f"参数 {key} 必须为整数（范围 {min_val}-{max_val}）。")
    if val < min_val or val > max_val:
        raise ToolExecutionError(f"参数 {key} 超出允许范围（{min_val}-{max_val}）。")
    return val


def _tokenize_query(query: str) -> list[str]:
    return [t.lower() for t in re.split(r"\s+", (query or "").strip()) if t]


def _matches_all_tokens(haystack: str, tokens: list[str]) -> bool:
    if not tokens:
        return True
    low = haystack.lower()
    return all(tok in low for tok in tokens)


def _extract_snippet(text: str, tokens: list[str], radius: int = 110) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return ""
    if not tokens:
        return clean[: radius * 2] + ("..." if len(clean) > radius * 2 else "")
    low = clean.lower()
    pos = -1
    for tok in tokens:
        idx = low.find(tok)
        if idx >= 0 and (pos == -1 or idx < pos):
            pos = idx
    if pos < 0:
        return clean[: radius * 2] + ("..." if len(clean) > radius * 2 else "")
    start = max(0, pos - radius)
    end = min(len(clean), pos + radius + len(tokens[0]))
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(clean) else ""
    return f"{prefix}{clean[start:end].strip()}{suffix}"


def _flatten_json_text(obj: Any) -> str:
    parts: list[str] = []

    def _walk(v: Any) -> None:
        if isinstance(v, str):
            s = v.strip()
            if s:
                parts.append(s)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            parts.append(str(v))
        elif isinstance(v, list):
            for x in v:
                _walk(x)
        elif isinstance(v, dict):
            for k, val in v.items():
                if k.endswith("Hash") or k in ("portrait", "file"):
                    continue
                _walk(val)

    _walk(obj)
    return " ".join(parts)


def _clean_dossier_item(item: Any, checked_map: dict[str, bool]) -> Any:
    if not isinstance(item, dict):
        return item
    out: dict[str, Any] = {}
    for k, v in item.items():
        if k.endswith("Hash"):
            continue
        out[k] = v
    cid = out.get("checkId")
    if isinstance(cid, str) and cid:
        out["checked"] = bool(checked_map.get(cid))
    ucid = out.get("unlockCheckId")
    if isinstance(ucid, str) and ucid:
        out["unlockChecked"] = bool(checked_map.get(ucid))
    mcid = out.get("maxCheckId")
    if isinstance(mcid, str) and mcid:
        out["maxChecked"] = bool(checked_map.get(mcid))
    return out


def _dossier_item_title(section: str, item: Any, index: int) -> str:
    if isinstance(item, dict):
        for key in ("title", "name", "label", "question", "date", "month", "galaxy", "arcana", "key"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                if key == "arcana" and isinstance(item.get("name"), str):
                    return f"{val} · {item['name']}"
                return val.strip()
        if isinstance(item.get("roman"), str) and isinstance(item.get("name"), str):
            return f"{item['roman']} {item['name']}"
    return f"{section} #{index + 1}"


def _split_markdown_sections(md: str) -> list[dict[str, Any]]:
    matches = list(HEADING_RE.finditer(md or ""))
    if not matches:
        return [{"level": 1, "heading": "正文", "text": md or "", "full_text": md or ""}]
    sections: list[dict[str, Any]] = []
    if matches[0].start() > 0:
        intro = (md[: matches[0].start()]).strip()
        if intro:
            sections.append({"level": 1, "heading": "前言与说明", "text": intro, "full_text": intro})
    for i, m in enumerate(matches):
        level = len(m.group(1))
        start = m.start()
        next_any = matches[i + 1].start() if i + 1 < len(matches) else len(md)
        # For level-2 headings (##), full_text spans through all nested ### subsections
        full_end = next_any
        if level == 2:
            full_end = len(md)
            for j in range(i + 1, len(matches)):
                if len(matches[j].group(1)) <= 2:
                    full_end = matches[j].start()
                    break
        sections.append(
            {
                "level": level,
                "heading": m.group(2).strip(),
                "text": md[start:next_any].strip(),
                "full_text": md[start:full_end].strip(),
            }
        )
    return sections


def _compute_metrics(game: dict[str, Any], checked: dict[str, bool]) -> list[dict[str, Any]]:
    meta_metrics = [m for m in (game.get("meta", {}).get("metrics") or []) if isinstance(m, dict) and m.get("key")]
    if not meta_metrics:
        return []
    all_items = game.get("allChecklist") or []
    counts: dict[str, int] = {m["key"]: int(m.get("base", 0) or 0) for m in meta_metrics}
    has_scoped = any(bool(m.get("version")) for m in meta_metrics)
    item_ver_map: dict[str, str] = {}
    if has_scoped:
        for st in game.get("publishedStages") or []:
            ver = str(st.get("version") or "")
            for iid in st.get("itemIds") or []:
                item_ver_map[iid] = ver
    def_by_key = {m["key"]: m for m in meta_metrics}
    for it in all_items:
        mkey = it.get("metric")
        if not mkey or not checked.get(it["id"]):
            continue
        mdef = def_by_key.get(mkey)
        if not mdef:
            continue
        if mdef.get("version") and item_ver_map.get(it["id"]) != mdef["version"]:
            continue
        counts[mkey] = counts.get(mkey, 0) + int(it.get("metricValue", 1) or 1)
    out = []
    for m in meta_metrics:
        key = m["key"]
        current = counts.get(key, 0)
        if m.get("compute") == "maxHearts":
            containers = counts.get("bossHearts", 0)
            pieces = counts.get("heartPieces", 0)
            current = int(m.get("base", 3) or 3) + containers + (pieces // 4)
        entry: dict[str, Any] = {
            "key": key,
            "label": m.get("label", key),
            "current": current,
            "total": int(m["total"]) if m.get("total") is not None else None,
        }
        if m.get("version"):
            entry["version"] = m["version"]
        out.append(entry)
    return out


class GuideMCPServer:
    """Stateless Streamable HTTP MCP handler backed directly by GuideApp."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self._tool_defs = self._build_tool_definitions()

    def _build_tool_definitions(self) -> list[dict[str, Any]]:
        ro_ann = {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        }
        rw_ann = {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        }
        return [
            {
                "name": "list_guides",
                "title": "列出攻略游戏",
                "description": (
                    "列出攻略站内全部已收录游戏（支持按平台或关键词筛选），返回每款游戏的 game_id、"
                    "标题、平台、攻略模式（walkthrough 分段 / versioned 版本制）、阶段数、是否包含终极档案、"
                    "上次停留阶段与总体收集完成度。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "platform": {
                            "type": "string",
                            "description": "可选平台关键词过滤，如 PS5、Switch、PC、Xbox、移动端。",
                        },
                        "query": {
                            "type": "string",
                            "description": "可选关键词过滤（匹配标题、别名、题材或标签）。",
                        },
                    },
                    "additionalProperties": False,
                },
                "annotations": ro_ann,
            },
            {
                "name": "get_guide_overview",
                "title": "查看单游戏攻略总览",
                "description": (
                    "获取指定游戏的完整阶段目录、收集指标统计（如欲石/社群/心之容器/奖杯进度）、"
                    "各阶段已勾选与未完成数量，以及终极档案包含的分区清单。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "game_id": {
                            "type": "string",
                            "description": "游戏 slug（如 p5r、p3r、astro-bot、dq7r、nioh3、yk3、oot-switch2、infinity-nikki）或游戏中文/英文别名。",
                        },
                    },
                    "required": ["game_id"],
                    "additionalProperties": False,
                },
                "annotations": ro_ann,
            },
            {
                "name": "get_stage_guide",
                "title": "读取阶段攻略正文",
                "description": (
                    "读取指定游戏某一阶段的攻略正文 Markdown、阶段概览、终点提示、配套路线图说明及清单勾选状态。"
                    "支持通过 section_query 只提取匹配小节，或用 offset/max_chars 分页读取超长攻略。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "game_id": {
                            "type": "string",
                            "description": "游戏 slug 或别名。",
                        },
                        "stage_id": {
                            "type": "string",
                            "description": "阶段 ID（如 01、02，或版本制游戏的版本 stage id）。",
                        },
                        "section_query": {
                            "type": "string",
                            "description": "可选，按小节标题或关键词只返回匹配章节，减少无关内容。",
                        },
                        "include_checklist": {
                            "type": "boolean",
                            "description": "是否附带本阶段收集清单与勾选状态，默认 true。",
                            "default": True,
                        },
                        "offset": {
                            "type": "integer",
                            "description": "正文字符偏移量（用于分页续读），默认 0。",
                            "minimum": 0,
                            "default": 0,
                        },
                        "max_chars": {
                            "type": "integer",
                            "description": "单次返回的最大正文字符数，默认 16000，上限 40000。",
                            "minimum": 500,
                            "maximum": 40000,
                            "default": 16000,
                        },
                    },
                    "required": ["game_id", "stage_id"],
                    "additionalProperties": False,
                },
                "annotations": ro_ann,
            },
            {
                "name": "search_guides",
                "title": "全文搜索攻略与档案",
                "description": (
                    "跨游戏或在指定游戏内全文检索攻略阶段正文、收集清单与终极档案（dossier），"
                    "支持空格分隔多关键词 AND 匹配，返回带上下文摘要与定位 ID 的结果。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "搜索关键词（多个词用空格分隔，例如 '鸭志田 红欲石' 或 '4/25 课堂'）。",
                        },
                        "game_id": {
                            "type": "string",
                            "description": "可选，限定搜索某款游戏（slug 或别名）。",
                        },
                        "scope": {
                            "type": "string",
                            "enum": ["all", "markdown", "checklist", "dossier"],
                            "description": "检索范围，默认 all。",
                            "default": "all",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "最多返回条数，默认 15，上限 40。",
                            "minimum": 1,
                            "maximum": 40,
                            "default": 15,
                        },
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
                "annotations": ro_ann,
            },
            {
                "name": "search_dossier",
                "title": "查询终极档案",
                "description": (
                    "检索带终极档案（dossier.json）游戏的结构化数据，包括社群/COOP 对话选项、课堂与填字题库、"
                    "石板/小徽章、奖杯列表、关卡收集、武器技能与支线等，并自动附带关联清单勾选状态。"
                    "不传 section 和 query 时返回该游戏档案的全部可用分区目录。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "game_id": {
                            "type": "string",
                            "description": "游戏 slug 或别名（如 p5r、p3r、astro-bot、dq7r、nioh3、yk3）。",
                        },
                        "section": {
                            "type": "string",
                            "description": "可选分区名（如 socialLinks、quizzes、trophies、tablets、medals、weapons、substories、levels 等）。",
                        },
                        "query": {
                            "type": "string",
                            "description": "可选关键词过滤（支持空格多词 AND 匹配）。",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "最多返回条目数，默认 20，上限 50。",
                            "minimum": 1,
                            "maximum": 50,
                            "default": 20,
                        },
                    },
                    "required": ["game_id"],
                    "additionalProperties": False,
                },
                "annotations": ro_ann,
            },
            {
                "name": "get_progress",
                "title": "查询收集勾选进度",
                "description": (
                    "查询指定游戏或阶段的收集清单明细及实时勾选状态，支持按未勾选/已勾选、分组名或关键词筛选。"
                    "执行 update_checklist 前可先调用本工具获取精确的 item_id。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "game_id": {
                            "type": "string",
                            "description": "游戏 slug 或别名。",
                        },
                        "stage_id": {
                            "type": "string",
                            "description": "可选，只看指定阶段（如 01）。",
                        },
                        "status": {
                            "type": "string",
                            "enum": ["all", "unchecked", "checked"],
                            "description": "勾选状态过滤，默认 all。",
                            "default": "all",
                        },
                        "group": {
                            "type": "string",
                            "description": "可选，按清单分组名称模糊筛选。",
                        },
                        "query": {
                            "type": "string",
                            "description": "可选，按条目文案或 ID 关键词筛选。",
                        },
                    },
                    "required": ["game_id"],
                    "additionalProperties": False,
                },
                "annotations": ro_ann,
            },
            {
                "name": "update_checklist",
                "title": "更新收集勾选进度",
                "description": (
                    "批量勾选或取消勾选指定游戏的收集清单条目，并可选更新上次停留阶段（last_stage）。"
                    "改动会实时写入攻略站 SQLite 并同步到网页与手机端。写入前会严格校验所有 item_id 均合法存在。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "game_id": {
                            "type": "string",
                            "description": "游戏 slug 或别名。",
                        },
                        "items": {
                            "type": "array",
                            "description": "要更新的收集项列表（最多 100 项）。",
                            "maxItems": 100,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {
                                        "type": "string",
                                        "description": "清单条目的精确 id（如 p5r_s1_red）。",
                                    },
                                    "checked": {
                                        "type": "boolean",
                                        "description": "true 为已收集勾选，false 为取消勾选。",
                                    },
                                },
                                "required": ["id", "checked"],
                                "additionalProperties": False,
                            },
                        },
                        "last_stage": {
                            "type": "string",
                            "description": "可选，同步更新当前推进到的阶段 ID（如 02）。",
                        },
                    },
                    "required": ["game_id"],
                    "additionalProperties": False,
                },
                "annotations": rw_ann,
            },
            {
                "name": "list_library_games",
                "title": "检索个人游戏库",
                "description": (
                    "查询「我的游戏库」（同步自 PS5 / Steam / Switch 以及手动收录），支持按平台、游玩状态、"
                    "关键词或是否已关联本站攻略进行筛选，返回统计汇总与游戏列表。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "platform": {
                            "type": "string",
                            "enum": list(LIBRARY_PLATFORMS),
                            "description": "可选平台筛选：steam、ps5 或 ns。",
                        },
                        "status": {
                            "type": "string",
                            "enum": list(STATUSES),
                            "description": "可选游玩状态筛选：playing、backlog、completed、platinum、dropped、wishlist。",
                        },
                        "query": {
                            "type": "string",
                            "description": "可选游戏名或备注关键词筛选。",
                        },
                        "has_guide": {
                            "type": "boolean",
                            "description": "可选，true 仅返回已关联本站攻略的游戏，false 仅返回未关联的。",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "最多返回条数，默认 30，上限 100。",
                            "minimum": 1,
                            "maximum": 100,
                            "default": 30,
                        },
                    },
                    "additionalProperties": False,
                },
                "annotations": ro_ann,
            },
            {
                "name": "get_library_game_detail",
                "title": "查看库内游戏详情与奖杯",
                "description": (
                    "读取个人游戏库中某款游戏的完整记录、本地已缓存的奖杯/成就列表（默认优先返回未解锁奖杯）"
                    "与关联档案。不触发耗时外网抓取。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "library_game_id": {
                            "type": "string",
                            "description": "库内游戏 ID（可通过 list_library_games 获取，也支持传游戏标题自动匹配）。",
                        },
                        "award_filter": {
                            "type": "string",
                            "enum": ["unearned", "earned", "all"],
                            "description": "奖杯/成就筛选模式，默认 unearned（未解锁优先）。",
                            "default": "unearned",
                        },
                        "award_limit": {
                            "type": "integer",
                            "description": "最多返回奖杯/成就条数，默认 50，上限 150。",
                            "minimum": 1,
                            "maximum": 150,
                            "default": 50,
                        },
                        "include_dossier": {
                            "type": "boolean",
                            "description": "是否附带已缓存的外部白金/通关档案摘要，默认 true。",
                            "default": True,
                        },
                    },
                    "required": ["library_game_id"],
                    "additionalProperties": False,
                },
                "annotations": ro_ann,
            },
            {
                "name": "update_library_game",
                "title": "更新个人游戏库条目",
                "description": (
                    "更新个人游戏库中某款游戏的游玩状态（status）、个人备注（notes）、拥有方式（ownership）、"
                    "游玩时长（playtime_hours）或关联攻略（guide_id）。不支持删除游戏或修改同步凭据。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "library_game_id": {
                            "type": "string",
                            "description": "库内游戏精确 ID（可先通过 list_library_games 获取）。",
                        },
                        "status": {
                            "type": "string",
                            "enum": list(STATUSES),
                            "description": "新的游玩状态。",
                        },
                        "notes": {
                            "type": "string",
                            "description": "个人备注文本（最多 1000 字符）。",
                            "maxLength": 1000,
                        },
                        "ownership": {
                            "type": "string",
                            "enum": list(OWNERSHIPS),
                            "description": "拥有方式：digital、physical、subscription、unknown。",
                        },
                        "playtime_hours": {
                            "type": "number",
                            "description": "游玩时长（小时，非负数）。",
                            "minimum": 0,
                            "maximum": 100000,
                        },
                        "guide_id": {
                            "type": "string",
                            "description": "关联的本站攻略 game_id，传空字符串可取消关联。",
                        },
                    },
                    "required": ["library_game_id"],
                    "additionalProperties": False,
                },
                "annotations": rw_ann,
            },
            # ChatGPT Deep Research / Connectors standard search + fetch pair
            {
                "name": "search",
                "title": "搜索手札与游戏库（Deep Research 兼容）",
                "description": (
                    "Search across walkthrough stages, game dossiers, and the personal game library. "
                    "Returns matching document IDs, titles, and URLs suitable for follow-up with fetch."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Search query keywords.",
                        },
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
                "annotations": ro_ann,
            },
            {
                "name": "fetch",
                "title": "获取单条手札或游戏库文档（Deep Research 兼容）",
                "description": (
                    "Fetch the full text content and metadata for a document ID returned by the search tool "
                    "(stage:<game_id>:<stage_id>, dossier:<game_id>:<section>:<index>, or library:<id>)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "id": {
                            "type": "string",
                            "description": "Document identifier returned by search.",
                        },
                    },
                    "required": ["id"],
                    "additionalProperties": False,
                },
                "annotations": ro_ann,
            },
        ]

    # ---- JSON-RPC Dispatch ----

    def handle_jsonrpc(
        self,
        payload: Any,
        auth: AuthContext,
        origin: str,
    ) -> tuple[int, Any | None]:
        """
        Process a parsed JSON-RPC 2.0 request or batch.
        Returns (http_status, response_body_or_None).
        Notifications yield (202, None).
        """
        if isinstance(payload, list):
            if not payload:
                return 400, self._rpc_error(None, -32600, "Invalid Request: empty batch")
            if len(payload) > MAX_JSONRPC_BATCH_SIZE:
                return 400, self._rpc_error(
                    None,
                    -32600,
                    f"Invalid Request: batch size exceeds maximum ({MAX_JSONRPC_BATCH_SIZE})",
                )
            responses = []
            for item in payload:
                resp = self._handle_single_message(item, auth, origin)
                if resp is not None:
                    responses.append(resp)
            if not responses:
                return 202, None
            return 200, responses

        if not isinstance(payload, dict):
            return 400, self._rpc_error(None, -32600, "Invalid Request: expected JSON object")

        resp = self._handle_single_message(payload, auth, origin)
        if resp is None:
            return 202, None
        return 200, resp

    def _handle_single_message(
        self,
        msg: Any,
        auth: AuthContext,
        origin: str,
    ) -> dict[str, Any] | None:
        if not isinstance(msg, dict):
            return self._rpc_error(None, -32600, "Invalid Request")
        if msg.get("jsonrpc") != "2.0":
            return self._rpc_error(msg.get("id"), -32600, "Invalid Request: jsonrpc must be '2.0'")
        method = msg.get("method")
        if not isinstance(method, str) or not method:
            return self._rpc_error(msg.get("id"), -32600, "Invalid Request: missing method")

        has_id = "id" in msg and msg["id"] is not None
        req_id = msg.get("id")
        params = msg.get("params")
        if params is None:
            params = {}
        elif not isinstance(params, dict):
            if not has_id:
                return None
            return self._rpc_error(req_id, -32602, "Invalid params: expected object")

        # Notifications (no id) never return a JSON-RPC response
        if not has_id or method.startswith("notifications/"):
            return None

        if method == "initialize":
            req_ver = str(params.get("protocolVersion") or "").strip()
            negotiated = req_ver if req_ver in SUPPORTED_PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION
            return self._rpc_result(
                req_id,
                {
                    "protocolVersion": negotiated,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": SERVER_INFO,
                    "instructions": SERVER_INSTRUCTIONS,
                },
            )

        if method == "ping":
            return self._rpc_result(req_id, {})

        if method == "tools/list":
            return self._rpc_result(req_id, {"tools": self._tool_defs})

        if method == "tools/call":
            return self._handle_tools_call(req_id, params, auth, origin)

        if method == "resources/list":
            if not auth.has_scope("guides:read"):
                raise InsufficientScopeError("guides:read")
            return self._rpc_result(req_id, {"resources": self._list_resources()})

        if method == "resources/templates/list":
            if not auth.has_scope("guides:read"):
                raise InsufficientScopeError("guides:read")
            return self._rpc_result(
                req_id,
                {
                    "resourceTemplates": [
                        {
                            "uriTemplate": "guide://games/{game_id}/stages/{stage_id}",
                            "name": "阶段攻略正文",
                            "description": "按 game_id 和 stage_id 读取某阶段的攻略 Markdown。",
                            "mimeType": "text/markdown",
                        }
                    ]
                },
            )

        if method == "resources/read":
            uri = str(params.get("uri") or "").strip()
            if not uri:
                return self._rpc_error(req_id, -32602, "Missing resource uri")
            if not auth.has_scope("guides:read"):
                raise InsufficientScopeError("guides:read")
            try:
                content = self._read_resource(uri)
            except ToolExecutionError as e:
                return self._rpc_error(req_id, -32002, str(e))
            return self._rpc_result(req_id, {"contents": [content]})

        if method == "prompts/list":
            return self._rpc_result(req_id, {"prompts": []})

        return self._rpc_error(req_id, -32601, f"Method not found: {method}")

    def _handle_tools_call(
        self,
        req_id: Any,
        params: dict[str, Any],
        auth: AuthContext,
        origin: str,
    ) -> dict[str, Any]:
        tool_name = params.get("name")
        arguments = params.get("arguments")
        if not isinstance(tool_name, str) or not tool_name:
            return self._rpc_error(req_id, -32602, "Invalid params: missing tool name")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return self._rpc_error(req_id, -32602, "Invalid params: arguments must be an object")

        write_tools = {"update_checklist", "update_library_game"}
        required_scope = "guides:write" if tool_name in write_tools else "guides:read"
        if not auth.has_scope(required_scope):
            raise InsufficientScopeError(required_scope)

        handlers = {
            "list_guides": lambda a: self._tool_list_guides(a),
            "get_guide_overview": lambda a: self._tool_get_guide_overview(a),
            "get_stage_guide": lambda a: self._tool_get_stage_guide(a),
            "search_guides": lambda a: self._tool_search_guides(a),
            "search_dossier": lambda a: self._tool_search_dossier(a),
            "get_progress": lambda a: self._tool_get_progress(a),
            "update_checklist": lambda a: self._tool_update_checklist(a),
            "list_library_games": lambda a: self._tool_list_library_games(a),
            "get_library_game_detail": lambda a: self._tool_get_library_game_detail(a),
            "update_library_game": lambda a: self._tool_update_library_game(a),
            "search": lambda a: self._tool_deep_search(a, origin),
            "fetch": lambda a: self._tool_deep_fetch(a, origin),
        }
        fn = handlers.get(tool_name)
        if not fn:
            return self._rpc_error(req_id, -32602, f"Unknown tool: {tool_name}")

        try:
            result_obj = fn(arguments)
        except ToolExecutionError as e:
            return self._rpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": str(e)}],
                    "isError": True,
                },
            )
        except Exception as e:
            return self._rpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": f"工具执行失败：{e}"}],
                    "isError": True,
                },
            )

        text_payload = (
            result_obj
            if isinstance(result_obj, str)
            else json.dumps(result_obj, ensure_ascii=False, indent=2)
        )
        return self._rpc_result(
            req_id,
            {
                "content": [{"type": "text", "text": text_payload}],
                "isError": False,
            },
        )

    @staticmethod
    def _rpc_result(req_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    # ---- Helpers ----

    def _resolve_game(self, game_ref: str) -> dict[str, Any]:
        ref = (game_ref or "").strip()
        games = self.app.content.list_games()
        if not ref:
            avail = ", ".join(f"{g['id']} ({g['meta'].get('title', g['id'])})" for g in games)
            raise ToolExecutionError(f"缺少 game_id。当前可用攻略：{avail}")
        low = ref.lower()
        # 1) Exact slug match
        for g in games:
            if g["id"].lower() == low:
                return g
        # 2) Exact alias or title match
        for g in games:
            meta = g.get("meta", {})
            if str(meta.get("title", "")).strip().lower() == low:
                return g
            for alias in meta.get("aliases") or []:
                if isinstance(alias, str) and alias.strip().lower() == low:
                    return g
        # 3) Unique substring match
        matches = []
        for g in games:
            meta = g.get("meta", {})
            hay = " ".join(
                [
                    g["id"],
                    str(meta.get("title", "")),
                    " ".join(a for a in (meta.get("aliases") or []) if isinstance(a, str)),
                ]
            ).lower()
            if low in hay:
                matches.append(g)
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            opts = ", ".join(f"{g['id']} ({g['meta'].get('title', g['id'])})" for g in matches)
            raise ToolExecutionError(f"game_id '{ref}' 匹配到多款游戏，请指定精确 slug：{opts}")
        avail = ", ".join(f"{g['id']} ({g['meta'].get('title', g['id'])})" for g in games)
        raise ToolExecutionError(f"未找到攻略 '{ref}'。当前可用攻略：{avail}")

    def _resolve_library_game(self, ref: str, *, allow_fuzzy: bool = True) -> dict[str, Any]:
        clean = (ref or "").strip()
        if not clean:
            raise ToolExecutionError("缺少 library_game_id。")
        exact = self.app.library.db.get_game(clean)
        if exact:
            return exact
        if not allow_fuzzy:
            raise ToolExecutionError(f"未找到库内游戏 ID '{clean}'，请先调用 list_library_games 获取精确 ID。")
        low = clean.lower()
        all_games = self.app.library.db.list_games(include_hidden=False)
        hits = [
            g
            for g in all_games
            if low in f"{g.get('title', '')} {g.get('altTitle', '')}".lower()
        ]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            preview = ", ".join(f"{g['id']} ({g['title']} / {g['platform']})" for g in hits[:8])
            raise ToolExecutionError(f"'{clean}' 匹配到多款库内游戏，请改传精确 library_game_id：{preview}")
        raise ToolExecutionError(f"未找到库内游戏 '{clean}'，请先调用 list_library_games 查看列表。")

    @staticmethod
    def _dossier_entity_sections(dossier: dict[str, Any]) -> dict[str, list[Any]]:
        sections: dict[str, list[Any]] = {}
        for k, v in dossier.items():
            if k in DOSSIER_UI_META_KEYS:
                continue
            if isinstance(v, list) and v:
                sections[k] = v
            elif k == "systems" and isinstance(v, dict):
                sys_entries = []
                for sk, sv in v.items():
                    if sk == "kind" or not sv:
                        continue
                    sys_entries.append({"key": sk, "content": sv})
                if sys_entries:
                    sections["systems"] = sys_entries
        return sections

    # ---- MCP Resources ----

    def _list_resources(self) -> list[dict[str, Any]]:
        out = [
            {
                "uri": "guide://games",
                "name": "全部攻略游戏目录",
                "description": "站内所有游戏攻略与总体进度汇总（JSON）。",
                "mimeType": "application/json",
            }
        ]
        for g in self.app.content.list_games():
            gid = g["id"]
            title = g["meta"].get("title", gid)
            for st in g.get("publishedStages", []):
                sid = st["id"]
                out.append(
                    {
                        "uri": f"guide://games/{gid}/stages/{sid}",
                        "name": f"{title} · 阶段 {st.get('number', sid)} {st.get('title', '')}",
                        "mimeType": "text/markdown",
                    }
                )
        return out

    def _read_resource(self, uri: str) -> dict[str, Any]:
        if uri == "guide://games":
            data = self._tool_list_guides({})
            return {
                "uri": uri,
                "mimeType": "application/json",
                "text": json.dumps(data, ensure_ascii=False, indent=2),
            }
        m = re.match(r"^guide://games/([a-z0-9_-]+)/stages/([a-zA-Z0-9_-]+)$", uri)
        if m:
            gid, sid = m.group(1), m.group(2)
            stage = self.app.content.get_stage(gid, sid)
            if not stage:
                raise ToolExecutionError(f"Resource not found: {uri}")
            return {
                "uri": uri,
                "mimeType": "text/markdown",
                "text": stage.get("markdown", ""),
            }
        raise ToolExecutionError(f"Unknown resource URI: {uri}")

    # ---- Tool Implementations ----

    def _tool_list_guides(self, args: dict[str, Any]) -> dict[str, Any]:
        plat_q = _arg_str(args, "platform").lower()
        tokens = _tokenize_query(_arg_str(args, "query"))
        all_prog = self.app.db.get_all_progress()
        items = []
        for g in self.app.content.list_games():
            gid = g["id"]
            meta = g["meta"]
            platform = str(meta.get("platform") or "")
            if plat_q and plat_q not in platform.lower():
                continue
            hay = " ".join(
                [
                    gid,
                    str(meta.get("title") or ""),
                    str(meta.get("subtitle") or ""),
                    platform,
                    str(meta.get("genre") or ""),
                    " ".join(str(x) for x in (meta.get("tags") or [])),
                    " ".join(str(x) for x in (meta.get("aliases") or [])),
                ]
            )
            if tokens and not _matches_all_tokens(hay, tokens):
                continue

            prog = all_prog.get(gid, {"checked": {}, "lastUpdated": 0})
            checked = prog.get("checked", {})
            all_ids = [it["id"] for it in g.get("allChecklist", [])]
            total = len(all_ids)
            done = sum(1 for iid in all_ids if checked.get(iid))
            pct = round((done / total) * 100, 1) if total > 0 else 0.0
            items.append(
                {
                    "game_id": gid,
                    "title": meta.get("title", gid),
                    "subtitle": meta.get("subtitle", ""),
                    "platform": platform,
                    "genre": meta.get("genre", ""),
                    "tags": meta.get("tags", []),
                    "mode": meta.get("mode", "walkthrough"),
                    "stage_count": len(g.get("publishedStages", [])),
                    "has_dossier": bool(g.get("dossierInfo")),
                    "last_stage": prog.get("lastStage"),
                    "progress": {
                        "checked": done,
                        "total": total,
                        "percent": pct,
                    },
                    "metrics": _compute_metrics(g, checked),
                }
            )
        return {"total": len(items), "guides": items}

    def _tool_get_guide_overview(self, args: dict[str, Any]) -> dict[str, Any]:
        g = self._resolve_game(_arg_str(args, "game_id"))
        gid = g["id"]
        meta = g["meta"]
        checked, last_ts = self.app.db.get_game_progress(gid)
        last_stage = self.app.db.get_last_stage(gid)

        stages_out = []
        total_items = 0
        total_done = 0
        for st in g.get("publishedStages", []):
            iids = st.get("itemIds") or []
            st_total = len(iids)
            st_done = sum(1 for iid in iids if checked.get(iid))
            total_items += st_total
            total_done += st_done
            stages_out.append(
                {
                    "stage_id": st["id"],
                    "number": st.get("number", st["id"]),
                    "version": st.get("version", ""),
                    "badge": st.get("badge", ""),
                    "title": st.get("title", ""),
                    "subtitle": st.get("subtitle", ""),
                    "estimated_time": st.get("estimatedTime", ""),
                    "updated_at": st.get("updatedAt", ""),
                    "checked_count": st_done,
                    "total_count": st_total,
                    "remaining_count": st_total - st_done,
                }
            )

        dossier_sections: dict[str, int] = {}
        dossier = self.app.content.get_dossier(gid)
        if dossier:
            for k, arr in self._dossier_entity_sections(dossier).items():
                dossier_sections[k] = len(arr)

        return {
            "game_id": gid,
            "title": meta.get("title", gid),
            "subtitle": meta.get("subtitle", ""),
            "platform": meta.get("platform", ""),
            "version": meta.get("version", ""),
            "genre": meta.get("genre", ""),
            "mode": meta.get("mode", "walkthrough"),
            "last_stage": last_stage,
            "last_updated": last_ts,
            "progress": {
                "checked": total_done,
                "total": total_items,
                "percent": round((total_done / total_items) * 100, 1) if total_items else 0.0,
            },
            "metrics": _compute_metrics(g, checked),
            "dossier_sections": dossier_sections,
            "stages": stages_out,
        }

    def _tool_get_stage_guide(self, args: dict[str, Any]) -> dict[str, Any]:
        g = self._resolve_game(_arg_str(args, "game_id"))
        gid = g["id"]
        raw_sid = _arg_str(args, "stage_id")
        stage = self.app.content.get_stage(gid, raw_sid)
        if not stage and raw_sid.isdigit():
            # Convenience: allow "1" -> "01"
            padded = raw_sid.zfill(2)
            stage = self.app.content.get_stage(gid, padded)
            if stage:
                raw_sid = padded
        if not stage:
            avail = ", ".join(f"{s['id']} ({s['title']})" for s in g.get("publishedStages", []))
            raise ToolExecutionError(f"游戏 '{gid}' 下未找到阶段 '{raw_sid}'。可用阶段：{avail}")

        checked, last_ts = self.app.db.get_game_progress(gid)
        full_md = str(stage.get("markdown") or "")
        sections = _split_markdown_sections(full_md)
        headings = [s["heading"] for s in sections]

        section_query = _arg_str(args, "section_query")
        if section_query:
            tokens = _tokenize_query(section_query)
            matched_secs: list[str] = []
            # Track covered level-2 ranges so child ### sections are not duplicated
            skip_until_next_h2 = False
            for s in sections:
                if s["level"] <= 2:
                    skip_until_next_h2 = False
                elif skip_until_next_h2:
                    continue
                if s["level"] == 2 and _matches_all_tokens(s["heading"], tokens):
                    matched_secs.append(s["full_text"])
                    skip_until_next_h2 = True
                elif _matches_all_tokens(s["heading"], tokens) or _matches_all_tokens(s["text"], tokens):
                    matched_secs.append(s["text"])
            selected_md = "\n\n---\n\n".join(matched_secs) if matched_secs else ""
        else:
            selected_md = full_md

        offset = _arg_int(args, "offset", 0, min_val=0, max_val=10_000_000)
        max_chars = _arg_int(args, "max_chars", 16000, min_val=500, max_val=40000)

        total_chars = len(selected_md)
        chunk = selected_md[offset : offset + max_chars]
        has_more = (offset + len(chunk)) < total_chars

        include_checklist = _arg_bool(args, "include_checklist", True)
        raw_cl = stage.get("checklist") or []
        cl_done = sum(1 for it in raw_cl if checked.get(it["id"]))

        out: dict[str, Any] = {
            "game_id": gid,
            "game_title": g["meta"].get("title", gid),
            "stage_id": stage["id"],
            "number": stage.get("number", stage["id"]),
            "title": stage.get("title", ""),
            "subtitle": stage.get("subtitle", ""),
            "estimated_time": stage.get("estimatedTime", ""),
            "updated_at": stage.get("updatedAt", ""),
            "overview": stage.get("overview", []),
            "end_point": stage.get("endPoint", ""),
            "maps": [
                {"title": m.get("title", ""), "caption": m.get("caption", "")}
                for m in (stage.get("maps") or [])
            ],
            "headings": headings,
            "section_query": section_query or None,
            "markdown": chunk,
            "pagination": {
                "offset": offset,
                "returned_chars": len(chunk),
                "total_chars": total_chars,
                "has_more": has_more,
                "next_offset": (offset + len(chunk)) if has_more else None,
            },
            "checklist_summary": {
                "checked": cl_done,
                "total": len(raw_cl),
                "remaining": len(raw_cl) - cl_done,
                "last_updated": last_ts,
            },
        }
        if include_checklist:
            out["checklist"] = [
                {
                    "id": it["id"],
                    "group": it.get("group", ""),
                    "label": it.get("label", ""),
                    "metric": it.get("metric"),
                    "checked": bool(checked.get(it["id"])),
                }
                for it in raw_cl
            ]
        return out

    def _tool_search_guides(self, args: dict[str, Any]) -> dict[str, Any]:
        query = _arg_str(args, "query")
        tokens = _tokenize_query(query)
        if not tokens:
            raise ToolExecutionError("请输入搜索关键词 query。")
        scope = _arg_str(args, "scope", "all").lower()
        if scope not in ("all", "markdown", "checklist", "dossier"):
            raise ToolExecutionError("scope 必须为 all、markdown、checklist 或 dossier。")
        limit = _arg_int(args, "limit", 15, min_val=1, max_val=40)

        game_ref = _arg_str(args, "game_id")
        target_games = [self._resolve_game(game_ref)] if game_ref else self.app.content.list_games()
        all_prog = self.app.db.get_all_progress()

        hits: list[tuple[int, dict[str, Any]]] = []
        for g in target_games:
            gid = g["id"]
            gtitle = g["meta"].get("title", gid)
            checked = all_prog.get(gid, {}).get("checked", {})

            if scope in ("all", "markdown", "checklist"):
                for st_meta in g.get("publishedStages", []):
                    sid = st_meta["id"]
                    stage = self.app.content.get_stage(gid, sid)
                    if not stage:
                        continue
                    st_title = stage.get("title", sid)

                    if scope in ("all", "checklist"):
                        for it in stage.get("checklist") or []:
                            hay = f"{gtitle} {st_title} {it.get('group', '')} {it.get('label', '')} {it.get('id', '')}"
                            if _matches_all_tokens(hay, tokens):
                                score = 90 if _matches_all_tokens(it.get("label", ""), tokens) else 75
                                hits.append(
                                    (
                                        score,
                                        {
                                            "source_type": "checklist",
                                            "game_id": gid,
                                            "game_title": gtitle,
                                            "stage_id": sid,
                                            "stage_title": st_title,
                                            "item_id": it["id"],
                                            "group": it.get("group", ""),
                                            "checked": bool(checked.get(it["id"])),
                                            "snippet": it.get("label", ""),
                                        },
                                    )
                                )

                    if scope in ("all", "markdown"):
                        md = str(stage.get("markdown") or "")
                        for sec in _split_markdown_sections(md):
                            sec_hay = f"{gtitle} {st_title} {sec['heading']} {sec['text']}"
                            if _matches_all_tokens(sec_hay, tokens):
                                score = 85 if _matches_all_tokens(sec["heading"], tokens) else 65
                                hits.append(
                                    (
                                        score,
                                        {
                                            "source_type": "stage_markdown",
                                            "game_id": gid,
                                            "game_title": gtitle,
                                            "stage_id": sid,
                                            "stage_title": st_title,
                                            "heading": sec["heading"],
                                            "snippet": _extract_snippet(sec["text"], tokens),
                                        },
                                    )
                                )

            if scope in ("all", "dossier"):
                dossier = self.app.content.get_dossier(gid)
                if dossier:
                    for sec_name, arr in self._dossier_entity_sections(dossier).items():
                        for idx, item in enumerate(arr):
                            flat = f"{gtitle} {sec_name} {_flatten_json_text(item)}"
                            if _matches_all_tokens(flat, tokens):
                                title = _dossier_item_title(sec_name, item, idx)
                                score = 82 if _matches_all_tokens(title, tokens) else 70
                                hits.append(
                                    (
                                        score,
                                        {
                                            "source_type": "dossier",
                                            "game_id": gid,
                                            "game_title": gtitle,
                                            "section": sec_name,
                                            "index": idx,
                                            "title": title,
                                            "snippet": _extract_snippet(_flatten_json_text(item), tokens),
                                        },
                                    )
                                )

        hits.sort(key=lambda pair: pair[0], reverse=True)
        top = [h[1] for h in hits[:limit]]
        return {
            "query": query,
            "total_matched": len(hits),
            "returned": len(top),
            "results": top,
        }

    def _tool_search_dossier(self, args: dict[str, Any]) -> dict[str, Any]:
        g = self._resolve_game(_arg_str(args, "game_id"))
        gid = g["id"]
        dossier = self.app.content.get_dossier(gid)
        if not dossier:
            raise ToolExecutionError(f"游戏 '{gid}'（{g['meta'].get('title', gid)}）暂无终极档案（dossier.json）。")

        sections = self._dossier_entity_sections(dossier)
        req_section = _arg_str(args, "section")
        query = _arg_str(args, "query")
        tokens = _tokenize_query(query)
        limit = _arg_int(args, "limit", 20, min_val=1, max_val=50)

        # If neither section nor query supplied, return dossier table of contents
        if not req_section and not tokens:
            toc = {}
            for k, arr in sections.items():
                toc[k] = {
                    "count": len(arr),
                    "sample_titles": [_dossier_item_title(k, x, i) for i, x in enumerate(arr[:5])],
                }
            return {
                "game_id": gid,
                "title": dossier.get("title", ""),
                "subtitle": dossier.get("subtitle", ""),
                "trophy_summary": dossier.get("trophySummary"),
                "sections": toc,
            }

        target_sections: dict[str, list[Any]] = {}
        if req_section:
            matched_key = next((k for k in sections if k.lower() == req_section.lower()), None)
            if not matched_key:
                avail = ", ".join(sorted(sections.keys()))
                raise ToolExecutionError(f"游戏 '{gid}' 档案中不存在分区 '{req_section}'。可用分区：{avail}")
            target_sections[matched_key] = sections[matched_key]
        else:
            target_sections = sections

        checked, _ = self.app.db.get_game_progress(gid)
        matched_items = []
        total_matched = 0
        for sec_name, arr in target_sections.items():
            for idx, item in enumerate(arr):
                if tokens and not _matches_all_tokens(_flatten_json_text(item), tokens):
                    continue
                total_matched += 1
                if len(matched_items) < limit:
                    matched_items.append(
                        {
                            "section": sec_name,
                            "index": idx,
                            "title": _dossier_item_title(sec_name, item, idx),
                            "data": _clean_dossier_item(item, checked),
                        }
                    )

        return {
            "game_id": gid,
            "dossier_title": dossier.get("title", ""),
            "section": req_section or "all",
            "query": query or None,
            "total_matched": total_matched,
            "returned": len(matched_items),
            "items": matched_items,
        }

    def _tool_get_progress(self, args: dict[str, Any]) -> dict[str, Any]:
        g = self._resolve_game(_arg_str(args, "game_id"))
        gid = g["id"]
        checked, last_ts = self.app.db.get_game_progress(gid)
        last_stage = self.app.db.get_last_stage(gid)

        req_sid = _arg_str(args, "stage_id")
        status_filter = _arg_str(args, "status", "all").lower()
        if status_filter not in ("all", "checked", "unchecked"):
            raise ToolExecutionError("status 必须为 all、checked 或 unchecked。")
        group_q = _arg_str(args, "group").lower()
        tokens = _tokenize_query(_arg_str(args, "query"))

        stages_meta = g.get("publishedStages", [])
        if req_sid:
            picked = [s for s in stages_meta if s["id"] == req_sid or (req_sid.isdigit() and s["id"] == req_sid.zfill(2))]
            if not picked:
                avail = ", ".join(s["id"] for s in stages_meta)
                raise ToolExecutionError(f"游戏 '{gid}' 下未找到阶段 '{req_sid}'。可用阶段：{avail}")
            stages_meta = picked

        items_out = []
        total_in_scope = 0
        done_in_scope = 0
        for st_meta in stages_meta:
            sid = st_meta["id"]
            stage = self.app.content.get_stage(gid, sid)
            if not stage:
                continue
            for it in stage.get("checklist") or []:
                is_done = bool(checked.get(it["id"]))
                total_in_scope += 1
                if is_done:
                    done_in_scope += 1
                if status_filter == "checked" and not is_done:
                    continue
                if status_filter == "unchecked" and is_done:
                    continue
                grp = str(it.get("group") or "")
                if group_q and group_q not in grp.lower():
                    continue
                if tokens and not _matches_all_tokens(f"{it['id']} {grp} {it.get('label', '')}", tokens):
                    continue
                items_out.append(
                    {
                        "id": it["id"],
                        "stage_id": sid,
                        "group": grp,
                        "label": it.get("label", ""),
                        "metric": it.get("metric"),
                        "checked": is_done,
                    }
                )

        return {
            "game_id": gid,
            "title": g["meta"].get("title", gid),
            "stage_id": req_sid or "all",
            "last_stage": last_stage,
            "last_updated": last_ts,
            "summary": {
                "checked": done_in_scope,
                "total": total_in_scope,
                "remaining": total_in_scope - done_in_scope,
                "percent": round((done_in_scope / total_in_scope) * 100, 1) if total_in_scope else 0.0,
            },
            "matched_count": len(items_out),
            "items": items_out,
        }

    def _tool_update_checklist(self, args: dict[str, Any]) -> dict[str, Any]:
        g = self._resolve_game(_arg_str(args, "game_id"))
        gid = g["id"]

        raw_items = args.get("items")
        raw_last_stage = args.get("last_stage")
        if raw_items is None and raw_last_stage is None:
            raise ToolExecutionError("至少需要提供 items 或 last_stage 参数之一。")

        valid_ids = {it["id"] for it in g.get("allChecklist", [])}
        valid_stages = {s["id"] for s in g.get("publishedStages", [])}

        updates: list[tuple[str, bool]] = []
        if raw_items is not None:
            if not isinstance(raw_items, list) or len(raw_items) > 100:
                raise ToolExecutionError("items 必须是数组且每次最多更新 100 项。")
            invalid_ids: list[str] = []
            for idx, entry in enumerate(raw_items):
                if not isinstance(entry, dict):
                    raise ToolExecutionError(f"items[{idx}] 必须是包含 id 和 checked 的对象。")
                iid = entry.get("id")
                val = entry.get("checked")
                if not isinstance(iid, str) or not isinstance(val, bool):
                    raise ToolExecutionError(f"items[{idx}] 的 id 必须为字符串、checked 必须为布尔值。")
                if iid not in valid_ids:
                    invalid_ids.append(iid)
                else:
                    updates.append((iid, val))
            if invalid_ids:
                raise ToolExecutionError(
                    f"拒绝写入：以下 item_id 不属于游戏 '{gid}' 的合法收集项：{', '.join(invalid_ids)}。"
                    "请先调用 get_progress 或 get_stage_guide 获取准确 id。"
                )

        last_stage: str | None = None
        if raw_last_stage is not None:
            if not isinstance(raw_last_stage, str):
                raise ToolExecutionError("参数 last_stage 必须为字符串。")
            ls = raw_last_stage.strip()
            if ls not in valid_stages and ls.isdigit() and ls.zfill(2) in valid_stages:
                ls = ls.zfill(2)
            if ls not in valid_stages:
                raise ToolExecutionError(
                    f"last_stage '{raw_last_stage}' 不是游戏 '{gid}' 的有效阶段。可用阶段：{', '.join(sorted(valid_stages))}"
                )
            last_stage = ls

        if not updates and last_stage is None:
            raise ToolExecutionError("没有可写入的有效更新项。")

        ts = self.app.db.update_items(gid, updates, last_stage=last_stage)
        checked, _ = self.app.db.get_game_progress(gid)
        total = len(valid_ids)
        done = sum(1 for iid in valid_ids if checked.get(iid))
        return {
            "ok": True,
            "game_id": gid,
            "title": g["meta"].get("title", gid),
            "updated_count": len(updates),
            "updated_items": [{"id": iid, "checked": val} for iid, val in updates],
            "last_stage": self.app.db.get_last_stage(gid),
            "last_updated": ts,
            "progress": {
                "checked": done,
                "total": total,
                "percent": round((done / total) * 100, 1) if total else 0.0,
            },
            "metrics": _compute_metrics(g, checked),
        }

    def _tool_list_library_games(self, args: dict[str, Any]) -> dict[str, Any]:
        plat = _arg_str(args, "platform").lower()
        if plat and plat not in LIBRARY_PLATFORMS:
            raise ToolExecutionError(f"platform 必须为 {', '.join(LIBRARY_PLATFORMS)}。")
        status = _arg_str(args, "status").lower()
        if status and status not in STATUSES:
            raise ToolExecutionError(f"status 必须为 {', '.join(STATUSES)}。")
        tokens = _tokenize_query(_arg_str(args, "query"))
        has_guide = args.get("has_guide")
        if has_guide is not None and not isinstance(has_guide, bool):
            raise ToolExecutionError("has_guide 必须是布尔值。")
        limit = _arg_int(args, "limit", 30, min_val=1, max_val=100)

        snap = self.app.library.get_library_snapshot(include_hidden=False, include_languages=False)
        filtered = []
        for g in snap.get("games", []):
            if plat and g.get("platform") != plat:
                continue
            if status and g.get("status") != status:
                continue
            if has_guide is True and not g.get("guideId"):
                continue
            if has_guide is False and g.get("guideId"):
                continue
            hay = " ".join(
                [
                    str(g.get("id") or ""),
                    str(g.get("title") or ""),
                    str(g.get("altTitle") or ""),
                    str(g.get("subPlatform") or ""),
                    str(g.get("notes") or ""),
                    str(g.get("guideId") or ""),
                ]
            )
            if tokens and not _matches_all_tokens(hay, tokens):
                continue
            filtered.append(
                {
                    "id": g["id"],
                    "title": g.get("title", ""),
                    "alt_title": g.get("altTitle", ""),
                    "platform": g.get("platform", ""),
                    "sub_platform": g.get("subPlatform", ""),
                    "status": g.get("status", ""),
                    "ownership": g.get("ownership", ""),
                    "playtime_hours": round(int(g.get("playtimeMinutes") or 0) / 60.0, 1),
                    "trophy_progress": g.get("trophyProgress"),
                    "trophies_earned": g.get("trophiesEarned"),
                    "trophies_total": g.get("trophiesTotal"),
                    "has_platinum": bool(g.get("hasPlatinum")),
                    "guide_id": g.get("guideId") or None,
                    "notes": g.get("notes") or "",
                    "last_played_at": g.get("lastPlayedAt") or 0,
                }
            )

        return {
            "stats": snap.get("stats", {}),
            "total_matched": len(filtered),
            "returned": min(len(filtered), limit),
            "games": filtered[:limit],
        }

    def _tool_get_library_game_detail(
        self,
        args: dict[str, Any],
        *,
        allow_fuzzy: bool = True,
    ) -> dict[str, Any]:
        g = self._resolve_library_game(_arg_str(args, "library_game_id"), allow_fuzzy=allow_fuzzy)
        gid = g["id"]
        award_filter = _arg_str(args, "award_filter", "unearned").lower()
        if award_filter not in ("unearned", "earned", "all"):
            raise ToolExecutionError("award_filter 必须为 unearned、earned 或 all。")
        award_limit = _arg_int(args, "award_limit", 50, min_val=1, max_val=150)
        include_dossier = _arg_bool(args, "include_dossier", True)

        cached_awards = self.app.library.db.get_cached_awards(gid)
        awards_out: dict[str, Any]
        if cached_awards:
            raw_items = cached_awards.get("items") or []
            filtered_items = []
            for a in raw_items:
                if not isinstance(a, dict):
                    continue
                earned = bool(a.get("earned"))
                if award_filter == "unearned" and earned:
                    continue
                if award_filter == "earned" and not earned:
                    continue
                filtered_items.append(
                    {
                        "id": a.get("id"),
                        "name": a.get("name", ""),
                        "description": a.get("description", ""),
                        "type": a.get("type", ""),
                        "earned": earned,
                        "earned_at": a.get("earnedAt") or 0,
                        "rarity": a.get("rarity"),
                        "hidden": bool(a.get("hidden")),
                        "group": a.get("groupName") or a.get("groupId") or "",
                    }
                )
            awards_out = {
                "cached": True,
                "kind": cached_awards.get("kind", ""),
                "summary": cached_awards.get("summary", {}),
                "filter": award_filter,
                "matched_count": len(filtered_items),
                "returned": min(len(filtered_items), award_limit),
                "items": filtered_items[:award_limit],
            }
        else:
            awards_out = {
                "cached": False,
                "message": "该游戏暂无本地奖杯/成就缓存，可在攻略站网页打开其详情页刷新后再查。",
            }

        out: dict[str, Any] = {
            "game": {
                "id": g["id"],
                "title": g.get("title", ""),
                "alt_title": g.get("altTitle", ""),
                "platform": g.get("platform", ""),
                "sub_platform": g.get("subPlatform", ""),
                "source": g.get("source", ""),
                "status": g.get("status", ""),
                "ownership": g.get("ownership", ""),
                "playtime_hours": round(int(g.get("playtimeMinutes") or 0) / 60.0, 1),
                "trophy_progress": g.get("trophyProgress"),
                "trophies_earned": g.get("trophiesEarned"),
                "trophies_total": g.get("trophiesTotal"),
                "has_platinum": bool(g.get("hasPlatinum")),
                "guide_id": g.get("guideId") or None,
                "notes": g.get("notes") or "",
                "last_played_at": g.get("lastPlayedAt") or 0,
            },
            "awards": awards_out,
        }
        if include_dossier:
            cached_dossier = self.app.library.db.get_cached_dossier(gid)
            if isinstance(cached_dossier, dict):
                # Strip verbose internal image arrays for compact LLM consumption
                slim_dossier = {
                    k: v
                    for k, v in cached_dossier.items()
                    if k not in ("media", "screenshots", "rawHtml")
                }
                out["dossier"] = slim_dossier
            else:
                out["dossier"] = None
        return out

    def _tool_update_library_game(self, args: dict[str, Any]) -> dict[str, Any]:
        g = self._resolve_library_game(_arg_str(args, "library_game_id"), allow_fuzzy=False)
        gid = g["id"]

        patch: dict[str, Any] = {}
        if "status" in args and args["status"] is not None:
            st = _arg_str(args, "status").lower()
            if st not in STATUSES:
                raise ToolExecutionError(f"status 无效，必须为 {', '.join(STATUSES)}。")
            patch["status"] = st
        if "notes" in args and args["notes"] is not None:
            if not isinstance(args["notes"], str):
                raise ToolExecutionError("notes 必须是字符串。")
            patch["notes"] = args["notes"].strip()[:1000]
        if "ownership" in args and args["ownership"] is not None:
            ow = _arg_str(args, "ownership").lower()
            if ow not in OWNERSHIPS:
                raise ToolExecutionError(f"ownership 无效，必须为 {', '.join(OWNERSHIPS)}。")
            patch["ownership"] = ow
        if "playtime_hours" in args and args["playtime_hours"] is not None:
            raw_hours = args["playtime_hours"]
            if isinstance(raw_hours, bool) or not isinstance(raw_hours, (int, float)):
                raise ToolExecutionError("playtime_hours 必须是有限数字。")
            hours = float(raw_hours)
            if not math.isfinite(hours) or hours < 0 or hours > 100000:
                raise ToolExecutionError("playtime_hours 必须是 0 到 100000 之间的有限数字。")
            patch["playtimeHours"] = hours
        if "guide_id" in args and args["guide_id"] is not None:
            guide_slug = _arg_str(args, "guide_id")
            if guide_slug and not self.app.content.get_game(guide_slug):
                raise ToolExecutionError(f"关联攻略 '{guide_slug}' 不存在，请先调用 list_guides 核对 game_id。")
            patch["guideId"] = guide_slug

        if not patch:
            raise ToolExecutionError("请至少提供一个待更新字段：status、notes、ownership、playtime_hours 或 guide_id。")

        try:
            updated = self.app.library.db.update_game(gid, patch)
        except ValueError as e:
            raise ToolExecutionError(str(e)) from e
        if not updated:
            raise ToolExecutionError(f"未找到库内游戏 '{gid}'。")
        return {
            "ok": True,
            "game": {
                "id": updated["id"],
                "title": updated.get("title", ""),
                "platform": updated.get("platform", ""),
                "status": updated.get("status", ""),
                "ownership": updated.get("ownership", ""),
                "playtime_hours": round(int(updated.get("playtimeMinutes") or 0) / 60.0, 1),
                "guide_id": updated.get("guideId") or None,
                "notes": updated.get("notes") or "",
            },
        }

    # ---- ChatGPT Deep Research Standard search & fetch ----

    def _tool_deep_search(self, args: dict[str, Any], origin: str) -> dict[str, Any]:
        query = _arg_str(args, "query")
        tokens = _tokenize_query(query)
        if not tokens:
            return {"results": []}

        scored: list[tuple[int, dict[str, str]]] = []
        seen_ids: set[str] = set()

        def _add(score: int, doc_id: str, title: str, url: str) -> None:
            if doc_id in seen_ids:
                return
            seen_ids.add(doc_id)
            scored.append((score, {"id": doc_id, "title": title, "url": url}))

        for g in self.app.content.list_games():
            gid = g["id"]
            gtitle = g["meta"].get("title", gid)
            for st_meta in g.get("publishedStages", []):
                sid = st_meta["id"]
                stage = self.app.content.get_stage(gid, sid)
                if not stage:
                    continue
                st_title = stage.get("title", sid)
                checklist_text = " ".join(
                    f"{it.get('group', '')} {it.get('label', '')}" for it in (stage.get("checklist") or [])
                )
                hay = f"{gid} {gtitle} {st_title} {stage.get('subtitle', '')} {checklist_text} {stage.get('markdown', '')}"
                if _matches_all_tokens(hay, tokens):
                    score = 95 if _matches_all_tokens(f"{gtitle} {st_title}", tokens) else 75
                    _add(
                        score,
                        f"stage:{gid}:{sid}",
                        f"{gtitle} - 阶段 {stage.get('number', sid)}: {st_title}",
                        f"{origin}/#/{quote(gid, safe='')}/{quote(sid, safe='')}",
                    )

            dossier = self.app.content.get_dossier(gid)
            if dossier:
                for sec_name, arr in self._dossier_entity_sections(dossier).items():
                    for idx, item in enumerate(arr):
                        flat = f"{gid} {gtitle} {sec_name} {_flatten_json_text(item)}"
                        if _matches_all_tokens(flat, tokens):
                            it_title = _dossier_item_title(sec_name, item, idx)
                            score = 88 if _matches_all_tokens(f"{gtitle} {it_title}", tokens) else 70
                            _add(
                                score,
                                f"dossier:{gid}:{sec_name}:{idx}",
                                f"{gtitle} 档案 [{sec_name}] - {it_title}",
                                f"{origin}/#/{quote(gid, safe='')}/dossier",
                            )

        for lg in self.app.library.db.list_games(include_hidden=False):
            hay = f"{lg.get('title', '')} {lg.get('altTitle', '')} {lg.get('platform', '')} {lg.get('notes', '')}"
            if _matches_all_tokens(hay, tokens):
                _add(
                    65,
                    f"library:{lg['id']}",
                    f"游戏库 [{lg.get('platform', '').upper()}] - {lg.get('title', '')}",
                    f"{origin}/#/library/{quote(lg['id'], safe='')}",
                )

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return {"results": [item for _, item in scored[:20]]}

    def _tool_deep_fetch(self, args: dict[str, Any], origin: str) -> dict[str, Any]:
        doc_id = _arg_str(args, "id")
        if not doc_id:
            raise ToolExecutionError("Missing required parameter: id")

        if doc_id.startswith("stage:"):
            parts = doc_id.split(":", 2)
            if len(parts) != 3:
                raise ToolExecutionError(f"Invalid stage document id: {doc_id}")
            gid, sid = parts[1], parts[2]
            g = self.app.content.get_game(gid)
            stage = self.app.content.get_stage(gid, sid) if g else None
            if not g or not stage:
                raise ToolExecutionError(f"Document not found: {doc_id}")
            checked, _ = self.app.db.get_game_progress(gid)
            cl_lines = [
                f"- [{'x' if checked.get(it['id']) else ' '}] `{it['id']}` ({it.get('group', '')}) {it.get('label', '')}"
                for it in (stage.get("checklist") or [])
            ]
            text = (
                f"# {g['meta'].get('title', gid)} · 阶段 {stage.get('number', sid)}：{stage.get('title', '')}\n\n"
                f"{stage.get('subtitle', '')}\n\n"
                f"{stage.get('markdown', '')}\n\n"
                f"## 本阶段收集清单\n" + "\n".join(cl_lines)
            )
            return {
                "id": doc_id,
                "title": f"{g['meta'].get('title', gid)} - 阶段 {stage.get('number', sid)}: {stage.get('title', '')}",
                "text": text,
                "url": f"{origin}/#/{quote(gid, safe='')}/{quote(sid, safe='')}",
                "metadata": {
                    "type": "stage",
                    "game_id": gid,
                    "stage_id": sid,
                    "updated_at": stage.get("updatedAt", ""),
                },
            }

        if doc_id.startswith("dossier:"):
            parts = doc_id.split(":", 3)
            if len(parts) != 4:
                raise ToolExecutionError(f"Invalid dossier document id: {doc_id}")
            gid, sec_name, idx_str = parts[1], parts[2], parts[3]
            try:
                idx = int(idx_str)
            except ValueError as e:
                raise ToolExecutionError(f"Invalid dossier index in id: {doc_id}") from e
            g = self.app.content.get_game(gid)
            dossier = self.app.content.get_dossier(gid) if g else None
            sections = self._dossier_entity_sections(dossier) if dossier else {}
            arr = sections.get(sec_name)
            if not g or not arr or idx < 0 or idx >= len(arr):
                raise ToolExecutionError(f"Document not found: {doc_id}")
            checked, _ = self.app.db.get_game_progress(gid)
            item = _clean_dossier_item(arr[idx], checked)
            it_title = _dossier_item_title(sec_name, item, idx)
            return {
                "id": doc_id,
                "title": f"{g['meta'].get('title', gid)} 档案 [{sec_name}] - {it_title}",
                "text": json.dumps(item, ensure_ascii=False, indent=2),
                "url": f"{origin}/#/{quote(gid, safe='')}/dossier",
                "metadata": {
                    "type": "dossier",
                    "game_id": gid,
                    "section": sec_name,
                    "index": idx,
                },
            }

        if doc_id.startswith("library:"):
            lib_id = doc_id[len("library:") :]
            detail = self._tool_get_library_game_detail(
                {"library_game_id": lib_id, "award_filter": "all", "award_limit": 100},
                allow_fuzzy=False,
            )
            game = detail["game"]
            return {
                "id": doc_id,
                "title": f"游戏库 [{game.get('platform', '').upper()}] - {game.get('title', '')}",
                "text": json.dumps(detail, ensure_ascii=False, indent=2),
                "url": f"{origin}/#/library/{quote(lib_id, safe='')}",
                "metadata": {
                    "type": "library",
                    "library_game_id": lib_id,
                    "platform": game.get("platform", ""),
                    "status": game.get("status", ""),
                },
            }

        raise ToolExecutionError(f"Unsupported document id format: {doc_id}")
