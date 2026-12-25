#!/usr/bin/env python3
"""Export a short-video storyboard JSON + SRT captions from any walkthrough stage JSON.

Zero third-party dependencies. Pairs cleanly with `gflow video assemble` & `gflow video captions`.

Usage:
  uv run --python 3.13 python tools/make_short_script.py oot-switch2 17 --out-dir ./out_short
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def fmt_srt_time(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def clean_text(raw: str) -> str:
    s = re.sub(r"\[\[(check|copy):[^\]]+\]\]", "", raw)
    s = re.sub(r"[*`#>]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def build_storyboard(game_meta: dict, stage: dict, stage_dir: Path) -> tuple[list[dict], str]:
    scenes: list[dict] = []
    t = 0.0

    # Opening hook (5s)
    cover = stage_dir / "assets" / (game_meta.get("cover") or "")
    scenes.append({
        "index": 1,
        "startSec": round(t, 2),
        "durationSec": 5.0,
        "visual": str(cover) if cover.is_file() else "",
        "narration": f"{game_meta.get('title', '')}，第 {stage.get('id')} 阶段：{stage.get('title')}。",
    })
    t += 5.0

    # Map walkthrough slides (8s each)
    for m in stage.get("maps", []):
        img_path = stage_dir / "assets" / m["file"]
        vid_path = stage_dir / "assets" / m["video"] if m.get("video") else None
        scenes.append({
            "index": len(scenes) + 1,
            "startSec": round(t, 2),
            "durationSec": 8.0,
            "visual": str(vid_path if (vid_path and vid_path.is_file()) else img_path),
            "narration": clean_text(m.get("caption") or m.get("title") or ""),
        })
        t += 8.0

    # Highlight checklist summary (6s)
    highlights = [clean_text(it["label"]) for it in (stage.get("checklist") or [])[:3]]
    if highlights:
        scenes.append({
            "index": len(scenes) + 1,
            "startSec": round(t, 2),
            "durationSec": 6.0,
            "visual": str(cover) if cover.is_file() else "",
            "narration": "本阶段重点：" + "；".join(highlights) + "。",
        })
        t += 6.0

    # Closing CTA (4s)
    scenes.append({
        "index": len(scenes) + 1,
        "startSec": round(t, 2),
        "durationSec": 4.0,
        "visual": str(cover) if cover.is_file() else "",
        "narration": clean_text(stage.get("endPoint") or "关注手札，轻松达成全收集。"),
    })

    srt_lines = []
    for sc in scenes:
        srt_lines.append(str(sc["index"]))
        srt_lines.append(f"{fmt_srt_time(sc['startSec'])} --> {fmt_srt_time(sc['startSec'] + sc['durationSec'])}")
        srt_lines.append(sc["narration"])
        srt_lines.append("")
    return scenes, "\n".join(srt_lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build short-video storyboard JSON and SRT from a walkthrough stage.")
    parser.add_argument("game_slug")
    parser.add_argument("stage_id")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    gdir = ROOT / "content" / "games" / args.game_slug
    game_meta = json.loads((gdir / "game.json").read_text(encoding="utf-8"))
    stage = json.loads((gdir / "stages" / f"{args.stage_id}.json").read_text(encoding="utf-8"))
    scenes, srt_text = build_storyboard(game_meta, stage, gdir)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sb_path = out_dir / f"{args.game_slug}-s{args.stage_id}-storyboard.json"
    srt_path = out_dir / f"{args.game_slug}-s{args.stage_id}.srt"
    sb_path.write_text(json.dumps({"game": args.game_slug, "stage": args.stage_id, "scenes": scenes}, ensure_ascii=False, indent=2), encoding="utf-8")
    srt_path.write_text(srt_text, encoding="utf-8")
    print(f"[OK] Wrote {sb_path} ({len(scenes)} scenes) and {srt_path}")


if __name__ == "__main__":
    main()
