#!/usr/bin/env python3
"""
Game Dossier, PowerPyx Platinum Roadmap, Steam Store Metadata, and AI Translation engine.
Zero external dependencies (Python 3.13 standard library).
"""

from __future__ import annotations

import html as html_lib
import json
import re
import urllib.parse
from typing import Any

try:
    from library_sync import (
        CJK_RE,
        STEAM_STORE_APPDETAILS_URL,
        HttpCallable,
        SyncError,
        default_http_request,
        now_ms,
        sanitize_http_url,
    )
except ImportError:
    from server.library_sync import (
        CJK_RE,
        STEAM_STORE_APPDETAILS_URL,
        HttpCallable,
        SyncError,
        default_http_request,
        now_ms,
        sanitize_http_url,
    )


POWERPYX_WP_API = "https://www.powerpyx.com/wp-json/wp/v2/posts"
DOSSIER_CACHE_TTL_MS = 7 * 24 * 3600 * 1000  # 7 days
POWERPYX_PARSER_VERSION = 2

EDITION_SUFFIX_RE = re.compile(
    r"\b(?:enhanced|remastered|remake|director'?s\s+cut|complete\s+edition|"
    r"definitive\s+edition|deluxe\s+edition|ultimate\s+edition|goty|"
    r"game\s+of\s+the\s+year(?:\s+edition)?|digital\s+deluxe|ps5|ps4|"
    r"standard\s+edition|collector'?s\s+edition)\b",
    re.IGNORECASE,
)


def strip_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    s = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.IGNORECASE)
    s = re.sub(r"</(?:p|li|h[1-6]|div)>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"<[^>]+>", "", s)
    s = html_lib.unescape(s)
    s = s.replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def is_mostly_chinese(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return True
    cjk_count = len(CJK_RE.findall(s))
    latin_count = len(re.findall(r"[A-Za-z]", s))
    if cjk_count >= 4 and cjk_count * 2 >= latin_count:
        return True
    return cjk_count > 0 and latin_count < 8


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


def extract_powerpyx_slug(url_or_slug: str) -> str:
    s = (url_or_slug or "").strip()
    if not s:
        return ""
    m = re.search(r"powerpyx\.com/([a-z0-9-]+)/?", s, re.IGNORECASE)
    if m:
        return m.group(1).lower()
    if re.fullmatch(r"[a-z0-9-]+", s.lower()):
        return s.lower()
    return ""


def title_to_powerpyx_slugs(title: str) -> list[str]:
    clean = html_lib.unescape(title or "")
    clean = re.sub(r"[™®©]", "", clean).strip()
    if not clean or CJK_RE.search(clean):
        return []

    variants = [clean]
    stripped = EDITION_SUFFIX_RE.sub("", clean).strip(" -–—:")
    if stripped and stripped.lower() != clean.lower():
        variants.append(stripped)

    # Known franchise shorthand expansions (e.g. Grand Theft Auto VI -> gta-6)
    low = clean.lower()
    if "grand theft auto vi" in low or "grand theft auto 6" in low:
        variants.extend(["gta-6-grand-theft-auto-vi", "gta-6"])
    elif "grand theft auto v" in low or "grand theft auto 5" in low:
        variants.extend(["gta-5-grand-theft-auto-v", "gta-5"])
    elif "final fantasy vii" in low:
        variants.append(re.sub(r"final fantasy vii", "final fantasy 7", low))

    slugs: list[str] = []
    seen: set[str] = set()
    for v in variants:
        base = re.sub(r"['’]", "", v.lower())
        base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
        if not base or len(base) < 2:
            continue
        for suffix in ("-trophy-guide-roadmap", "-trophy-guide"):
            cand = f"{base}{suffix}"
            if cand not in seen:
                seen.add(cand)
                slugs.append(cand)
    return slugs


class PowerPyxClient:
    """Fetches & parses official PowerPyx Trophy Guide & Roadmap via WordPress REST API."""

    def __init__(self, http_req: HttpCallable = default_http_request) -> None:
        self.http_req = http_req

    def _wp_query(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        qs = urllib.parse.urlencode(params)
        url = f"{POWERPYX_WP_API}?{qs}"
        try:
            st, _, raw = self.http_req(
                "GET", url, {"Accept": "application/json"}, None, 14.0, True
            )
        except SyncError:
            return []
        if st != 200 or not raw:
            return []
        try:
            data = json.loads(raw.decode("utf-8"))
            return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
        except Exception:
            return []

    @staticmethod
    def _post_matches_title(post: dict[str, Any], target_title: str) -> bool:
        slug = str(post.get("slug") or "").lower()
        if "trophy-guide" not in slug and "achievement-guide" not in slug:
            return False
        ptitle = strip_html((post.get("title") or {}).get("rendered") or "").lower()
        norm_target = re.sub(r"[^a-z0-9]+", " ", target_title.lower()).strip()
        norm_stripped = re.sub(r"[^a-z0-9]+", " ", EDITION_SUFFIX_RE.sub("", target_title).lower()).strip()
        stop = {"the", "of", "and", "in", "a", "an", "to", "for", "edition", "game", "trophy", "guide", "roadmap"}

        for cand in (norm_target, norm_stripped):
            if not cand:
                continue
            if cand in ptitle:
                return True
            tokens = [t for t in cand.split() if t and t not in stop]
            if not tokens:
                continue
            hit = sum(1 for t in tokens if re.search(rf"\b{re.escape(t)}\b", ptitle) or t in slug)
            if len(tokens) == 1 and hit == 1 and len(tokens[0]) >= 4:
                return True
            if len(tokens) >= 2 and (hit / len(tokens)) >= 0.75:
                return True
        return False

    def find_roadmap(
        self, candidate_titles: list[str], custom_url: str = ""
    ) -> dict[str, Any] | None:
        post: dict[str, Any] | None = None
        matched_title = ""

        # 1. Explicit user-bound PowerPyx URL
        if custom_url:
            custom_slug = extract_powerpyx_slug(custom_url)
            if custom_slug:
                posts = self._wp_query(
                    {"slug": custom_slug, "_fields": "id,slug,link,title,date,content"}
                )
                if posts:
                    post = posts[0]
                    matched_title = candidate_titles[0] if candidate_titles else custom_slug

        # 2. Direct exact slug waterfall (fastest & 100% accurate)
        clean_candidates = [t.strip() for t in candidate_titles if isinstance(t, str) and t.strip() and not CJK_RE.search(t)]
        if post is None:
            for t in clean_candidates:
                for slug in title_to_powerpyx_slugs(t):
                    posts = self._wp_query(
                        {"slug": slug, "_fields": "id,slug,link,title,date,content"}
                    )
                    if posts:
                        post = posts[0]
                        matched_title = t
                        break
                if post is not None:
                    break

        # 3. Search fallback with strict title/slug verification
        if post is None:
            for t in clean_candidates[:2]:
                search_q = EDITION_SUFFIX_RE.sub("", re.sub(r"[™®©]", "", t)).strip() or t
                posts = self._wp_query(
                    {
                        "search": f"{search_q} Trophy Guide",
                        "per_page": 8,
                        "_fields": "id,slug,link,title,date,content",
                    }
                )
                for p in posts:
                    if self._post_matches_title(p, t):
                        post = p
                        matched_title = t
                        break
                if post is not None:
                    break

        if post is None:
            return None

        # Fetch companion PowerPyx guides (e.g., All Collectibles, All Side Quests)
        slug = str(post.get("slug") or "")
        prefix = re.sub(r"-trophy-guide(?:-roadmap)?$", "", slug)
        related: list[dict[str, str]] = []
        if prefix and len(prefix) >= 3:
            rel_posts = self._wp_query(
                {
                    "search": matched_title or prefix.replace("-", " "),
                    "per_page": 25,
                    "_fields": "slug,link,title",
                }
            )
            seen_urls: set[str] = {str(post.get("link") or "")}
            for rp in rel_posts:
                rslug = str(rp.get("slug") or "")
                rlink = sanitize_http_url(rp.get("link"))
                if not rlink or rlink in seen_urls or rslug == slug:
                    continue
                if not rslug.startswith(prefix + "-"):
                    continue
                if "trophy-list" in rslug:
                    continue
                seen_urls.add(rlink)
                rtitle = strip_html((rp.get("title") or {}).get("rendered") or "")
                if rtitle:
                    related.append({"title": rtitle, "url": rlink})
                if len(related) >= 12:
                    break

        return self.parse_roadmap_post(post, related)

    @staticmethod
    def parse_roadmap_post(
        post: dict[str, Any], related_guides: list[dict[str, str]] | None = None
    ) -> dict[str, Any]:
        title = strip_html((post.get("title") or {}).get("rendered") or "")
        url = sanitize_http_url(post.get("link"))
        content = (post.get("content") or {}).get("rendered") or ""

        # Slice out only the Roadmap portion (before the full per-trophy guide section)
        cutoff_m = re.search(
            r"<h2[^>]*>(?:(?!</h2>).)*(?:Trophy\s+Guide|Achievement\s+Guide|Trophy\s+Descriptions)(?:(?!</h2>).)*</h2>",
            content,
            re.IGNORECASE | re.DOTALL,
        )
        roadmap_html = content[: cutoff_m.start()] if cutoff_m else content[:120000]

        # Extract overview bullets strictly before Introduction / Step headings (no blind 7k cutoff)
        first_section_m = re.search(
            r"<h3[^>]*>(?:(?!</h3>).)*(?:introduction|step\s*\d+)(?:(?!</h3>).)*</h3>",
            roadmap_html,
            re.IGNORECASE | re.DOTALL,
        )
        overview_html = roadmap_html[: first_section_m.start()] if first_section_m else roadmap_html

        overview_raw: dict[str, str] = {}
        for li in re.findall(r"<li[^>]*>(.*?)</li>", overview_html, re.IGNORECASE | re.DOTALL):
            txt = strip_html(li).replace("\n", " ").strip()
            if not txt or ":" not in txt:
                continue
            k, v = txt.split(":", 1)
            k_low = k.strip().lower().rstrip("?")
            v_clean = v.strip().lstrip("?:").strip()
            if not v_clean:
                continue
            if "difficulty" in k_low and "affect" not in k_low and "difficulty" not in overview_raw:
                overview_raw["difficulty"] = v_clean
            elif ("amount of time" in k_low or "time to platinum" in k_low or "time to 100%" in k_low) and "timeToPlatinum" not in overview_raw:
                overview_raw["timeToPlatinum"] = v_clean
            elif "offline trophies" in k_low and "offlineTrophies" not in overview_raw:
                overview_raw["offlineTrophies"] = v_clean
            elif "online trophies" in k_low and "onlineTrophies" not in overview_raw:
                overview_raw["onlineTrophies"] = v_clean
            elif "missable" in k_low and "missableTrophies" not in overview_raw:
                overview_raw["missableTrophies"] = v_clean
            elif "glitched" in k_low and "glitchedTrophies" not in overview_raw:
                overview_raw["glitchedTrophies"] = v_clean
            elif "difficulty affect" in k_low and "difficultyAffects" not in overview_raw:
                overview_raw["difficultyAffects"] = v_clean
            elif "hardest trophy" in k_low and "hardestTrophy" not in overview_raw:
                overview_raw["hardestTrophy"] = v_clean
            elif "minimum playthrough" in k_low and "minPlaythroughs" not in overview_raw:
                overview_raw["minPlaythroughs"] = v_clean
            elif ("free-roam" in k_low or "level select" in k_low or "chapter select" in k_low) and "freeRoam" not in overview_raw:
                overview_raw["freeRoam"] = v_clean
            elif "new game+" in k_low and "newGamePlus" not in overview_raw:
                overview_raw["newGamePlus"] = v_clean
            elif "autopop" in k_low and "autopop" not in overview_raw:
                overview_raw["autopop"] = v_clean

        # Parse numeric missable count
        missable_count: int | None = None
        miss_str = overview_raw.get("missableTrophies", "")
        if miss_str:
            mm = re.match(r"^\s*(\d+)", miss_str)
            if mm:
                missable_count = int(mm.group(1))
            elif miss_str.lower().startswith("none") or "nothing is missable" in miss_str.lower():
                missable_count = 0

        # Extract Introduction & all Roadmap Steps via <h3> headings without truncation
        headings = list(re.finditer(r"<h3[^>]*>(.*?)</h3>", roadmap_html, re.IGNORECASE | re.DOTALL))
        introduction = ""
        steps: list[dict[str, str]] = []
        for idx, hm in enumerate(headings):
            h_text = strip_html(hm.group(1)).strip()
            body_start = hm.end()
            body_end = headings[idx + 1].start() if idx + 1 < len(headings) else len(roadmap_html)
            body_txt = strip_html(roadmap_html[body_start:body_end]).strip()
            if not body_txt:
                continue
            if h_text.lower().startswith("introduction") and not introduction:
                introduction = body_txt
            elif re.match(r"^step\s*\d+", h_text, re.IGNORECASE):
                steps.append({"title": h_text, "body": body_txt})

        return {
            "found": True,
            "parserVersion": POWERPYX_PARSER_VERSION,
            "title": title,
            "url": url,
            "slug": str(post.get("slug") or ""),
            "updatedAt": str(post.get("date") or "")[:10],
            "overview": overview_raw,
            "missableCount": missable_count,
            "introduction": introduction,
            "steps": steps,
            "relatedGuides": related_guides or [],
            "translatedZh": False,
        }


class SteamStoreDossierClient:
    """Fetches Steam Store description, metadata, Metacritic score, and official screenshots."""

    def __init__(self, http_req: HttpCallable = default_http_request) -> None:
        self.http_req = http_req

    def fetch_store_info(self, appid: str) -> dict[str, Any] | None:
        qs = urllib.parse.urlencode({"appids": str(appid), "l": "schinese"})
        url = f"{STEAM_STORE_APPDETAILS_URL}?{qs}"
        try:
            st, _, raw = self.http_req("GET", url, {"Accept": "application/json"}, None, 12.0, True)
        except SyncError:
            return None
        if st != 200 or not raw:
            return None
        try:
            data = json.loads(raw.decode("utf-8"))
            node = data.get(str(appid))
            if not isinstance(node, dict) or not node.get("success"):
                return None
            info = node.get("data")
            if not isinstance(info, dict):
                return None
        except Exception:
            return None

        short_desc = strip_html(str(info.get("short_description") or ""))[:600]
        developers = [str(x).strip() for x in (info.get("developers") or []) if str(x).strip()][:3]
        publishers = [str(x).strip() for x in (info.get("publishers") or []) if str(x).strip()][:3]
        rel_date = str((info.get("release_date") or {}).get("date") or "").strip()
        genres = [
            str(g.get("description") or "").strip()
            for g in (info.get("genres") or [])
            if isinstance(g, dict) and g.get("description")
        ][:5]
        wanted_cats = {"单人", "在线合作", "多人", "完全支持控制器", "部分支持控制器", "Steam 云", "Steam 成就", "家庭共享"}
        categories = [
            str(c.get("description") or "").strip()
            for c in (info.get("categories") or [])
            if isinstance(c, dict) and str(c.get("description") or "").strip() in wanted_cats
        ][:5]

        meta_obj = info.get("metacritic") if isinstance(info.get("metacritic"), dict) else {}
        metacritic_score = int(meta_obj["score"]) if isinstance(meta_obj.get("score"), (int, float)) else None
        metacritic_url = sanitize_http_url(meta_obj.get("url"))
        recs_obj = info.get("recommendations") if isinstance(info.get("recommendations"), dict) else {}
        recommendations = int(recs_obj["total"]) if isinstance(recs_obj.get("total"), (int, float)) else None

        screenshots: list[dict[str, str]] = []
        for idx, sc in enumerate((info.get("screenshots") or [])[:4]):
            if not isinstance(sc, dict):
                continue
            thumb = sanitize_http_url(sc.get("path_thumbnail"))
            full = sanitize_http_url(sc.get("path_full"))
            if thumb or full:
                screenshots.append(
                    {
                        "id": str(sc.get("id") if sc.get("id") is not None else idx),
                        "thumbUrl": thumb or full,
                        "fullUrl": full or thumb,
                    }
                )

        return {
            "found": True,
            "appid": str(appid),
            "shortDescription": short_desc,
            "developers": developers,
            "publishers": publishers,
            "releaseDate": rel_date,
            "genres": genres,
            "categories": categories,
            "metacriticScore": metacritic_score,
            "metacriticUrl": metacritic_url,
            "recommendations": recommendations,
            "screenshots": screenshots,
            "translatedZh": is_mostly_chinese(short_desc),
        }


class AITranslator:
    """Translates English PowerPyx roadmaps, store descriptions, and award lists into natural Chinese."""

    def __init__(self, http_req: HttpCallable = default_http_request) -> None:
        self.http_req = http_req

    def _call_json_llm(self, prompt: str, ai_cfg: dict[str, Any], timeout: float = 35.0) -> dict[str, Any]:
        api_key = (ai_cfg.get("api_key") or "").strip()
        if not api_key:
            raise SyncError("尚未配置 AI API Key，请前往「同步设置 → AI 助手」填写后使用自动翻译。")

        provider = (ai_cfg.get("provider") or "gemini").strip().lower()
        model = (ai_cfg.get("model") or ("gemini-3.8-flash" if provider == "gemini" else "gpt-4o-mini")).strip()
        base_url = (ai_cfg.get("base_url") or "").strip().rstrip("/")

        text_out = ""
        if provider == "gemini":
            endpoint = f"{base_url}/v1beta/interactions" if base_url else "https://generativelanguage.googleapis.com/v1beta/interactions"
            req_body = {
                "model": model,
                "input": prompt,
                "response_format": {
                    "type": "text",
                    "mime_type": "application/json",
                },
            }
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
                "Api-Revision": "2026-05-20",
            }
            status, _, raw = self.http_req(
                "POST", endpoint, headers, json.dumps(req_body).encode("utf-8"), timeout, True
            )
            if status in (401, 403):
                raise SyncError("Gemini API Key 无效或无权限。")
            if status < 200 or status >= 300:
                raise SyncError(f"Gemini AI 翻译返回异常 HTTP {status}。")
            data = json.loads(raw.decode("utf-8"))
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
                    {"role": "system", "content": "You are a professional Chinese video game translator. Output strict JSON only."},
                    {"role": "user", "content": prompt},
                ],
            }
            status, _, raw = self.http_req(
                "POST", endpoint, headers, json.dumps(req_body).encode("utf-8"), timeout, True
            )
            # Retry once without response_format if the model/relay rejects json_object mode
            if status == 400:
                fallback_body = {
                    "model": model,
                    "messages": req_body["messages"],
                }
                status, _, raw = self.http_req(
                    "POST", endpoint, headers, json.dumps(fallback_body).encode("utf-8"), timeout, True
                )
            if status in (401, 403):
                raise SyncError("AI API Key 无效或无权限。")
            if status < 200 or status >= 300:
                detail = ""
                try:
                    err_obj = json.loads(raw.decode("utf-8", errors="ignore"))
                    detail = str(((err_obj.get("error") or {}).get("message")) or "")[:180]
                except Exception:
                    detail = ""
                raise SyncError(f"AI 翻译接口返回异常 HTTP {status}" + (f"：{detail}" if detail else "。"))
            data = json.loads(raw.decode("utf-8"))
            try:
                text_out = data["choices"][0]["message"]["content"]
            except Exception:
                text_out = ""

        parsed = extract_json_object(text_out)
        if not parsed:
            raise SyncError("AI 翻译未返回有效 JSON。")
        return parsed

    def resolve_english_title(self, chinese_title: str, ai_cfg: dict[str, Any]) -> str:
        if not chinese_title or not CJK_RE.search(chinese_title) or not (ai_cfg.get("api_key") or "").strip():
            return ""
        prompt = (
            f"请给出以下主机/PC游戏的官方英文标题（仅输出合法 JSON，不要解释）：\n"
            f'游戏名：{chinese_title}\n'
            '格式：{"englishTitle": "Official English Title"}'
        )
        try:
            res = self._call_json_llm(prompt, ai_cfg, timeout=15.0)
            en = str(res.get("englishTitle") or "").strip()
            return en if en and not CJK_RE.search(en) else ""
        except Exception:
            return ""

    def translate_dossier(self, dossier: dict[str, Any], ai_cfg: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Translates English PowerPyx roadmap and/or English Steam description into natural Chinese."""
        to_translate: dict[str, Any] = {}
        store = dossier.get("store") if isinstance(dossier.get("store"), dict) else None
        ppx = dossier.get("powerpyx") if isinstance(dossier.get("powerpyx"), dict) else None

        if store and store.get("shortDescription") and not is_mostly_chinese(store["shortDescription"]):
            to_translate["storeDescription"] = store["shortDescription"]

        if ppx and ppx.get("found") and not ppx.get("translatedZh"):
            ppx_pack: dict[str, Any] = {}
            ov = ppx.get("overview") if isinstance(ppx.get("overview"), dict) else {}
            ov_need = {k: v for k, v in ov.items() if isinstance(v, str) and v.strip() and not is_mostly_chinese(v)}
            if ov_need:
                ppx_pack["overview"] = ov_need
            if ppx.get("introduction") and not is_mostly_chinese(ppx["introduction"]):
                ppx_pack["introduction"] = ppx["introduction"]
            if ppx.get("steps"):
                ppx_pack["steps"] = [
                    {"title": s.get("title", ""), "body": s.get("body", "")}
                    for s in ppx["steps"]
                    if isinstance(s, dict)
                ]
            if ppx.get("relatedGuides"):
                ppx_pack["relatedTitles"] = [r.get("title", "") for r in ppx["relatedGuides"] if isinstance(r, dict)]
            if ppx_pack:
                to_translate["powerpyx"] = ppx_pack

        if not to_translate:
            return dossier, False

        payload_json = json.dumps(to_translate, ensure_ascii=False)
        prompt = (
            "你是资深主机与单机游戏攻略汉化编辑。请将下方 JSON 中的英文游戏资料与 PowerPyx 白金攻略字段翻译为自然、地道、简练的简体中文。\n"
            "要求：\n"
            "1. 保持 JSON 结构与所有键名完全一致，数组长度一致；\n"
            "2. 保留数字评分与时长数值（如 `4/10`、`30-40 小时`、`1 周目`）；\n"
            "3. 奖杯名或专有名词可译成中文并在必要时括号保留英文原名；\n"
            "4. 完整翻译每个字段的全部内容，不得省略、概括或截断；\n"
            "5. 仅输出合法 JSON，不要输出任何额外解释。\n\n"
            f"{payload_json}"
        )
        timeout_s = max(60.0, min(150.0, 45.0 + len(payload_json) / 200.0))
        translated = self._call_json_llm(prompt, ai_cfg, timeout=timeout_s)
        out = json.loads(json.dumps(dossier))
        changed = False

        if isinstance(translated.get("storeDescription"), str) and translated["storeDescription"].strip() and out.get("store"):
            out["store"]["shortDescription"] = translated["storeDescription"].strip()
            out["store"]["translatedZh"] = True
            changed = True

        tp = translated.get("powerpyx")
        if isinstance(tp, dict) and out.get("powerpyx"):
            if isinstance(tp.get("overview"), dict):
                out["powerpyx"].setdefault("overview", {})
                for k, v in tp["overview"].items():
                    if isinstance(v, str) and v.strip():
                        out["powerpyx"]["overview"][k] = v.strip()
            if isinstance(tp.get("introduction"), str) and tp["introduction"].strip():
                out["powerpyx"]["introduction"] = tp["introduction"].strip()
            if isinstance(tp.get("steps"), list) and len(tp["steps"]) == len(out["powerpyx"].get("steps") or []):
                new_steps = []
                for orig_s, new_s in zip(out["powerpyx"]["steps"], tp["steps"]):
                    if isinstance(new_s, dict):
                        new_steps.append(
                            {
                                "title": str(new_s.get("title") or orig_s.get("title") or "").strip(),
                                "body": str(new_s.get("body") or orig_s.get("body") or "").strip(),
                            }
                        )
                    else:
                        new_steps.append(orig_s)
                out["powerpyx"]["steps"] = new_steps
            if isinstance(tp.get("relatedTitles"), list) and len(tp["relatedTitles"]) == len(out["powerpyx"].get("relatedGuides") or []):
                for orig_r, new_t in zip(out["powerpyx"]["relatedGuides"], tp["relatedTitles"]):
                    if isinstance(new_t, str) and new_t.strip():
                        orig_r["title"] = new_t.strip()
            out["powerpyx"]["translatedZh"] = True
            changed = True

        if changed:
            out["translatedZh"] = True
            out["translatedAt"] = now_ms()
        return out, changed

    def translate_awards(self, awards: dict[str, Any], game_title: str, ai_cfg: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Translates English-only trophy/achievement names & descriptions in chunks."""
        items = awards.get("items") or []
        need_indices: list[int] = []
        for idx, it in enumerate(items):
            if not isinstance(it, dict):
                continue
            sample = f"{it.get('name', '')} {it.get('description', '')}".strip()
            if sample and not is_mostly_chinese(sample):
                need_indices.append(idx)

        if not need_indices:
            return awards, False

        out = json.loads(json.dumps(awards))
        out_items = out["items"]
        changed = False

        # Translate in batches of 45 items to stay fast & reliable
        for start in range(0, len(need_indices), 45):
            chunk_idx = need_indices[start : start + 45]
            batch = [
                {
                    "id": str(out_items[i].get("id") or ""),
                    "name": str(out_items[i].get("name") or ""),
                    "description": str(out_items[i].get("description") or ""),
                }
                for i in chunk_idx
            ]
            prompt = (
                f"你是主机与 Steam 游戏奖杯/成就汉化专家。请将游戏《{game_title}》的以下英文奖杯/成就名称与解锁条件翻译为自然地道的简体中文。\n"
                '仅返回合法 JSON：{"items":[{"id":"原id","name":"中文名","description":"中文解锁条件"}]}\n\n'
                f"{json.dumps(batch, ensure_ascii=False)}"
            )
            res = self._call_json_llm(prompt, ai_cfg, timeout=45.0)
            by_id = {}
            for r in res.get("items") or []:
                if isinstance(r, dict) and r.get("id") is not None:
                    by_id[str(r["id"])] = r
            for i in chunk_idx:
                aid = str(out_items[i].get("id") or "")
                tr = by_id.get(aid)
                if not tr:
                    continue
                if isinstance(tr.get("name"), str) and tr["name"].strip():
                    out_items[i]["origName"] = out_items[i].get("origName") or out_items[i]["name"]
                    out_items[i]["name"] = tr["name"].strip()
                    changed = True
                if isinstance(tr.get("description"), str) and tr["description"].strip():
                    out_items[i]["description"] = tr["description"].strip()
                    changed = True

        if changed:
            out["translatedZh"] = True
        return out, changed

    def localize_game_titles(
        self, games: list[dict[str, str]], ai_cfg: dict[str, Any]
    ) -> dict[str, dict[str, str]]:
        """Translates foreign (Korean/Japanese/English) game titles into official Chinese titles in batches."""
        if not games:
            return {}
        results: dict[str, dict[str, str]] = {}
        for start in range(0, len(games), 35):
            chunk = games[start : start + 35]
            valid_ids = {str(g["id"]) for g in chunk if g.get("id")}
            batch_in = [
                {
                    "id": str(g["id"]),
                    "platform": str(g.get("platform") or ""),
                    "title": str(g.get("title") or ""),
                }
                for g in chunk
                if g.get("id") and g.get("title")
            ]
            if not batch_in:
                continue
            prompt = (
                "你是资深主机与单机游戏本地化编辑。请将下方游戏列表中的韩文、日文或英文游戏标题规范为**中国玩家最通用的官方简体中文译名**。\n"
                "规则：\n"
                "1. 优先使用官方中文译名或玩家圈公认译名（例如："
                "`유니콘 오버로드` → `圣兽之王`，"
                "`드래곤 퀘스트 VII Reimagined` → `勇者斗恶龙 VII Reimagined`，"
                "`모험가 엘리엇의 천 년 이야기` → `冒险家艾略特的千年物语`，"
                "`옥토패스 트래블러 0 (OCTOPATH TRAVELER 0) Prologue Demo` → `八方旅人 0 序章试玩版`，"
                "`Fire Emblem Engage` → `火焰纹章 Engage`，"
                "`The Legend of Zelda: Ocarina of Time` → `塞尔达传说：时之笛`，"
                "`Super Smash Bros. Ultimate` → `任天堂明星大乱斗 特别版`，"
                "`ニンテンドー ゲームキューブ Nintendo Classics` → `任天堂 GameCube 经典游戏合集`）；\n"
                "2. 保留版本/试玩版/数字代号等后缀信息（如 Demo/体验版/Prologue/Switch Online/Classics）；\n"
                "3. 若某款作品在中文圈通常直接沿用英文名（无公认译名），可保留原英文名；切勿胡乱音译；\n"
                "4. 同时返回 `englishTitle`（该游戏的官方英文名；若原标题已是英文则填原标题；若原标题是韩文/日文请给出对应官方英文名以便检索攻略）；\n"
                '5. 仅输出合法 JSON：{"items":[{"id":"原id","zhTitle":"官方中文名","englishTitle":"Official English Title"}]}\n\n'
                f"{json.dumps(batch_in, ensure_ascii=False)}"
            )
            res = self._call_json_llm(prompt, ai_cfg, timeout=50.0)
            for item in res.get("items") or []:
                if not isinstance(item, dict):
                    continue
                gid = str(item.get("id") or "").strip()
                if gid not in valid_ids:
                    continue
                zh = str(item.get("zhTitle") or "").strip()[:200]
                en = str(item.get("englishTitle") or "").strip()[:200]
                if zh:
                    results[gid] = {"zhTitle": zh, "englishTitle": en}
        return results
