#!/usr/bin/env python3
"""
CLI helper for content authors using Gemini with Game Guides Hub:
  1. Visual cross-check of stage route maps (.webp) against stage JSON checklist & text.
  2. Grounded draft generator for versioned live-service game updates (review before publishing!).

Usage:
  uv run --python 3.13 python tools/ai_content_assistant.py check-map oot-switch2 01
  uv run --python 3.13 python tools/ai_content_assistant.py draft-version infinity-nikki --version 3.1
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from server.ai_assistant import AIAssistantService  # noqa: E402
from server.gemini_client import GeminiClient  # noqa: E402


def load_ai_config(data_dir: Path) -> dict:
    cfg: dict = {}
    cfg_file = data_dir / "library_config.json"
    if cfg_file.is_file():
        try:
            raw = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("ai_match"), dict):
                cfg = dict(raw["ai_match"])
        except Exception:
            pass
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        cfg["api_key"] = env_key
        cfg.setdefault("provider", "gemini")
    env_model = os.environ.get("GEMINI_MODEL", "").strip()
    if env_model:
        cfg["model"] = env_model
    return cfg


def load_game_and_stage(slug: str, stage_id: str | None = None) -> tuple[dict, Path, dict | None]:
    game_dir = ROOT_DIR / "content" / "games" / slug
    meta_file = game_dir / "game.json"
    if not meta_file.is_file():
        raise SystemExit(f"Game not found: {meta_file}")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    game = {"id": slug, "meta": meta}
    stage = None
    if stage_id:
        stage_file = game_dir / "stages" / f"{stage_id}.json"
        if not stage_file.is_file():
            raise SystemExit(f"Stage not found: {stage_file}")
        stage = json.loads(stage_file.read_text(encoding="utf-8"))
    return game, game_dir, stage


def main() -> None:
    parser = argparse.ArgumentParser(description="Game Guides Hub Gemini content assistant CLI")
    parser.add_argument("--data-dir", default=str(ROOT_DIR / ".data"), help="Directory containing progress.db & library_config.json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_map = sub.add_parser("check-map", help="Cross-check stage route maps against stage JSON using Gemini vision")
    p_map.add_argument("game_slug")
    p_map.add_argument("stage_id")

    p_ver = sub.add_parser("draft-version", help="Generate a grounded draft for a versioned game update")
    p_ver.add_argument("game_slug")
    p_ver.add_argument("--version", default="", help="Target version label, e.g. 3.1")
    p_ver.add_argument("--force", action="store_true", help="Bypass SQLite cache")

    args = parser.parse_args()
    data_dir = Path(args.data_dir)
    ai_cfg = load_ai_config(data_dir)
    svc = AIAssistantService(db_path=data_dir / "progress.db", client=GeminiClient())

    if args.cmd == "check-map":
        game, game_dir, stage = load_game_and_stage(args.game_slug, args.stage_id)
        result = svc.audit_stage_maps(game, game_dir, stage or {}, ai_cfg)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.cmd == "draft-version":
        game, _, _ = load_game_and_stage(args.game_slug)
        result = svc.draft_version_notes(game, ai_cfg, version_hint=args.version, force=args.force)
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
