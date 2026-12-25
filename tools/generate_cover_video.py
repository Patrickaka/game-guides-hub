#!/usr/bin/env python3
"""Generate a seamless-loop cover.mp4 from content/games/<slug>/assets/cover.webp via gflow-cli.

Usage:
  uv run --python 3.13 --with pillow python tools/generate_cover_video.py <game-slug> --prompt "..."
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROJECT_ID = "a4c995d9-3fe3-4b1c-8908-1607d8782b69"
DEFAULT_PROMPT = (
    "Delicate hand-painted illustration animation, strictly locked-off static camera with no pan and no zoom, "
    "preserving the exact original painting style, colors, and composition for a seamless loop. "
    "Subtle gentle breeze animates foliage, fabric, petals, water sparkles, and ambient floating light motes. "
    "Peaceful, atmospheric, no text, no new characters, no camera shake."
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Create seamless cover.mp4 using gflow video i2v (veo-lite).")
    parser.add_argument("game_slug", help="Folder name under content/games/<slug>")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help="Motion prompt matching cover artwork")
    parser.add_argument("--project", default=DEFAULT_PROJECT_ID, help="Google Flow project ID")
    parser.add_argument("--model", default="veo-lite", choices=["veo-lite", "veo-lite-lp", "omni-1.2-flash", "omni-1.2"])
    parser.add_argument("--out-name", default="cover.mp4", help="Output filename under assets/")
    args = parser.parse_args()

    assets_dir = ROOT / "content" / "games" / args.game_slug / "assets"
    cover_webp = assets_dir / "cover.webp"
    if not cover_webp.is_file():
        raise SystemExit(f"Missing cover artwork: {cover_webp}")

    gflow = Path.home() / ".local" / "bin" / ("gflow.exe" if os.name == "nt" else "gflow")
    if not gflow.is_file():
        raise SystemExit(f"gflow binary not found at {gflow}")

    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        frame_png = tdir / "frame.png"
        out_mp4 = tdir / "out.mp4"
        Image.open(cover_webp).convert("RGB").save(frame_png, format="PNG")

        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["GFLOW_CLI_OUTPUT_DIR"] = str(tdir)
        env["GFLOW_CLI_AGENT_CENTRIC_COMPOSER"] = "1"

        cmd = [
            str(gflow), "video", "i2v",
            "--initial-frame", str(frame_png),
            "--end-frame", str(frame_png),
            args.prompt,
            "--project", args.project,
            "--aspect", "16:9",
            "--model", args.model,
            "--no-max-credits",
            "--out-file", str(out_mp4),
            "--json",
        ]
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            sys.stderr.write(proc.stdout + "\n" + proc.stderr)
            raise SystemExit(proc.returncode)

        data = json.loads(proc.stdout)
        src = Path(data["local_path"])
        dest = assets_dir / args.out_name
        dest.write_bytes(src.read_bytes())
        print(f"[OK] Saved {dest} ({dest.stat().st_size // 1024} KB)")

    game_json = ROOT / "content" / "games" / args.game_slug / "game.json"
    if game_json.is_file() and args.out_name == "cover.mp4":
        meta = json.loads(game_json.read_text(encoding="utf-8"))
        if meta.get("coverVideo") != "cover.mp4":
            meta["coverVideo"] = "cover.mp4"
            game_json.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"[OK] Updated {game_json.name}: coverVideo='cover.mp4'")


if __name__ == "__main__":
    main()
