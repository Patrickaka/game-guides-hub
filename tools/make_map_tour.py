#!/usr/bin/env python3
"""Render a crisp, zero-credit, Ken Burns + glowing waypoint animated tour MP4 from a 2K map image.

Usage:
  uv run --python 3.13 --with pillow --with numpy --with imageio-ffmpeg python tools/make_map_tour.py <config.json>
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_BOLD = r"C:\Windows\Fonts\SourceHanSansCN-Bold.otf"
FONT_MED = r"C:\Windows\Fonts\SourceHanSansCN-Medium.otf"


def ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def render_tour(cfg: dict) -> None:
    src_path = Path(cfg["sourceImage"])
    out_path = Path(cfg["outputVideo"])
    out_w = int(cfg.get("width", 1280))
    out_h = int(cfg.get("height", 720))
    fps = int(cfg.get("fps", 30))
    stops = cfg["stops"]

    base = Image.open(src_path).convert("RGB")
    # Optional badge patch hook (for stage11-map2 adding badge #4 on raw 2K JPG)
    patch_fn = cfg.get("patchWaterTempleBadge4")
    if patch_fn:
        base = apply_water_temple_badge4(base)

    bw, bh = base.size

    # Pre-build translucent caption renderer resources
    f_title = ImageFont.truetype(FONT_BOLD, 28)
    f_sub = ImageFont.truetype(FONT_MED, 21)
    f_badge = ImageFont.truetype(FONT_BOLD, 22)

    # Timeline plan (seconds)
    intro_dur = 1.6
    move_dur = 0.75
    hold_dur = 1.65
    outro_dur = 2.0

    # Keyframes: (start_t, end_t, kind, idx)
    segments = [("intro", 0.0, intro_dur, -1)]
    t = intro_dur
    for i in range(len(stops)):
        segments.append(("move", t, t + move_dur, i))
        t += move_dur
        segments.append(("hold", t, t + hold_dur, i))
        t += hold_dur
    segments.append(("outro", t, t + outro_dur, -1))
    total_dur = t + outro_dur
    total_frames = int(round(total_dur * fps))

    # Full-view camera
    full_cam = (bw / 2.0, bh / 2.0, 1.0)

    def stop_cam(idx: int, extra_zoom: float = 0.0) -> tuple[float, float, float]:
        s = stops[idx]
        return (float(s["cam"][0]), float(s["cam"][1]), float(s.get("zoom", 1.55)) + extra_zoom)

    def crop_camera(cx: float, cy: float, zoom: float) -> tuple[Image.Image, float, float, float]:
        cw = bw / zoom
        ch = bh / zoom
        x0 = max(0.0, min(bw - cw, cx - cw / 2.0))
        y0 = max(0.0, min(bh - ch, cy - ch / 2.0))
        crop = base.crop((x0, y0, x0 + cw, y0 + ch)).resize((out_w, out_h), Image.BICUBIC)
        scale = out_w / cw
        return crop, x0, y0, scale

    def world_to_screen(wx: float, wy: float, x0: float, y0: float, scale: float) -> tuple[float, float]:
        return (wx - x0) * scale, (wy - y0) * scale

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{out_w}x{out_h}", "-pix_fmt", "rgb24", "-r", str(fps),
        "-i", "-",
        "-an",
        "-c:v", "libx264", "-preset", "medium", "-crf", str(cfg.get("crf", 27)),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    for fi in range(total_frames):
        cur_t = fi / fps
        seg_kind, s0, s1, idx = segments[-1]
        for sk, a, b, si in segments:
            if a <= cur_t < b:
                seg_kind, s0, s1, idx = sk, a, b, si
                break
        u = (cur_t - s0) / max(1e-6, (s1 - s0))
        eu = ease_in_out_cubic(u)

        # Compute camera
        if seg_kind == "intro":
            # Gentle push-in during intro
            cx, cy, zm = full_cam[0], full_cam[1], lerp(1.0, 1.04, eu)
        elif seg_kind == "move":
            prev_c = (full_cam[0], full_cam[1], 1.04) if idx == 0 else stop_cam(idx - 1, 0.03)
            nxt_c = stop_cam(idx, 0.0)
            cx = lerp(prev_c[0], nxt_c[0], eu)
            cy = lerp(prev_c[1], nxt_c[1], eu)
            zm = lerp(prev_c[2], nxt_c[2], eu)
        elif seg_kind == "hold":
            cx, cy, zm = stop_cam(idx, 0.03 * eu)
        else:
            prev_c = stop_cam(len(stops) - 1, 0.03)
            cx = lerp(prev_c[0], full_cam[0], eu)
            cy = lerp(prev_c[1], full_cam[1], eu)
            zm = lerp(prev_c[2], full_cam[2], eu)

        frame, x0, y0, scale = crop_camera(cx, cy, zm)
        ov = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)

        # Subtle vignette when zoomed in to focus eyes on current waypoint
        focus_alpha = 0.0
        if seg_kind == "move":
            focus_alpha = lerp(0.0 if idx == 0 else 0.24, 0.24, eu)
        elif seg_kind == "hold":
            focus_alpha = 0.24
        elif seg_kind == "outro":
            focus_alpha = lerp(0.24, 0.0, eu)

        # Animated golden pulsing ring around waypoints (clean, zero ugly crossing straight lines)
        pts_screen = [world_to_screen(s["badge"][0], s["badge"][1], x0, y0, scale) for s in stops]
        if seg_kind == "intro":
            seq_idx = min(len(stops) - 1, int(u * len(stops)))
            for k in range(seq_idx + 1):
                px, py = pts_screen[k]
                glow_a = 230 if k == seq_idx else 140
                rad = 26 if k == seq_idx else 20
                od.ellipse([px - rad, py - rad, px + rad, py + rad], outline=(255, 224, 118, glow_a), width=4)
        elif seg_kind in ("move", "hold") and idx >= 0:
            # Soft pulse ring around active waypoint badge
            bx, by = pts_screen[idx]
            pulse = (cur_t * 1.45) % 1.0
            r_base = 34 * (scale / 0.4706) * 0.50
            r_outer = r_base * (1.05 + 0.95 * pulse)
            a_outer = int(235 * (1.0 - pulse))
            ring_alpha = int(245 * (eu if seg_kind == "move" else 1.0))
            od.ellipse([bx - r_outer, by - r_outer, bx + r_outer, by + r_outer], outline=(255, 218, 96, a_outer), width=5)
            od.ellipse([bx - r_base - 6, by - r_base - 6, bx + r_base + 6, by + r_base + 6], outline=(255, 245, 200, ring_alpha), width=4)
        elif seg_kind == "outro":
            fade = int(200 * (1.0 - 0.5 * eu))
            pulse = (cur_t * 1.1) % 1.0
            for px, py in pts_screen:
                r1 = 18 + 10 * pulse
                od.ellipse([px - r1, py - r1, px + r1, py + r1], outline=(255, 232, 130, int(fade * (1.0 - 0.4 * pulse))), width=3)

        # Warm dark edge band behind bottom caption bar + progress pill strip
        if seg_kind in ("move", "hold") and idx >= 0:
            s = stops[idx]
            card_a = int(242 * (eu if seg_kind == "move" and u > 0.25 else (0.0 if seg_kind == "move" else 1.0)))
            if seg_kind == "hold" and u > 0.92:
                card_a = int(242 * (1.0 - (u - 0.92) / 0.08 * 0.25))
            if card_a > 8:
                # Parchment card centered at bottom
                cw_card, ch_card = 760, 82
                cx0 = (out_w - cw_card) // 2
                cy0 = out_h - ch_card - 26
                od.rounded_rectangle([cx0 + 3, cy0 + 4, cx0 + cw_card + 3, cy0 + ch_card + 4], radius=16, fill=(26, 18, 12, int(card_a * 0.45)))
                od.rounded_rectangle([cx0, cy0, cx0 + cw_card, cy0 + ch_card], radius=16, fill=(249, 242, 224, card_a), outline=(142, 108, 62, card_a), width=2)
                # Number crest
                nx, ny = cx0 + 44, cy0 + ch_card // 2
                od.ellipse([nx - 24, ny - 24, nx + 24, ny + 24], fill=(176, 69, 62, card_a), outline=(249, 242, 224, card_a), width=2)
                nb = od.textbbox((0, 0), str(s["num"]), font=f_badge)
                od.text((nx - (nb[2] - nb[0]) // 2 - nb[0], ny - (nb[3] - nb[1]) // 2 - nb[1] - 1), str(s["num"]), font=f_badge, fill=(255, 250, 240, card_a))
                # Title + sub
                od.text((cx0 + 84, cy0 + 13), s["title"], font=f_title, fill=(52, 34, 18, card_a))
                od.text((cx0 + 84, cy0 + 49), s["subtitle"], font=f_sub, fill=(104, 78, 48, card_a))

                # Step indicator dots inside right side of card
                dx_end = cx0 + cw_card - 28
                for k in range(len(stops)):
                    px = dx_end - (len(stops) - 1 - k) * 18
                    py = cy0 + 28
                    if k < idx:
                        od.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(44, 110, 73, card_a))
                    elif k == idx:
                        od.ellipse([px - 6, py - 6, px + 6, py + 6], fill=(176, 69, 62, card_a))
                    else:
                        od.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(208, 194, 166, card_a))

        elif seg_kind == "intro" or seg_kind == "outro":
            tag_text = cfg.get("introLabel", "路线动态巡礼 · 1 → 6 逐站导览") if seg_kind == "intro" else cfg.get("outroLabel", "全路线巡礼完成 · 点击「静态原图」可放大查字")
            tb = od.textbbox((0, 0), tag_text, font=f_sub)
            tw = tb[2] - tb[0] + 44
            th = 42
            tx0 = (out_w - tw) // 2
            ty0 = out_h - th - 26
            fade = ease_in_out_cubic(min(1.0, u * 3.0)) if seg_kind == "intro" else (1.0 - max(0.0, (u - 0.7) / 0.3))
            ta = int(235 * fade)
            if ta > 8:
                od.rounded_rectangle([tx0, ty0, tx0 + tw, ty0 + th], radius=999, fill=(32, 24, 16, int(ta * 0.78)), outline=(232, 200, 134, ta), width=1)
                od.text((tx0 + 22 - tb[0], ty0 + (th - (tb[3] - tb[1])) // 2 - tb[1]), tag_text, font=f_sub, fill=(255, 248, 232, ta))

        if focus_alpha > 0.01:
            # Tiny top subtle dark strip for contrast
            pass

        comp = Image.alpha_composite(frame.convert("RGBA"), ov).convert("RGB")
        proc.stdin.write(comp.tobytes())

    proc.stdin.close()
    _, err = proc.communicate()
    if proc.returncode != 0:
        sys.stderr.write(err.decode("utf-8", errors="replace"))
        raise SystemExit(proc.returncode)
    print(f"[OK] Rendered {out_path} ({out_path.stat().st_size // 1024} KB, {total_frames} frames, {total_dur:.1f}s)")


def apply_water_temple_badge4(m11: Image.Image) -> Image.Image:
    red_fill = (176, 69, 62)
    title_fill = (244, 223, 187)
    sub_fill = (249, 242, 221)
    border_rgb = (84, 58, 36)
    text_dark = (52, 34, 18)
    ox, oy, x2, y2 = 2135, 420, 2595, 580
    ow, oh = x2 - ox, y2 - oy
    S = 2
    ov = Image.new("RGBA", (ow * S, oh * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    def rrect(coords, radius, fill, outline, width):
        d.rounded_rectangle([c * S for c in coords], radius=radius * S, fill=fill, outline=outline, width=width * S)

    rrect((64, 80, 386, 134), 16, (80, 58, 36, 40), None, 0)
    rrect((46, 26, 362, 84), 22, (80, 58, 36, 45), None, 0)
    ov = ov.filter(ImageFilter.GaussianBlur(2))
    d = ImageDraw.Draw(ov)
    rrect((60, 78, 382, 132), 15, sub_fill + (255,), border_rgb + (255,), 3)
    rrect((42, 24, 358, 82), 20, title_fill + (255,), border_rgb + (255,), 3)
    cx, cy, cr = 48 * S, 54 * S, 33 * S
    d.ellipse([cx - cr - 2 * S, cy - cr - 2 * S, cx + cr + 2 * S, cy + cr + 2 * S], fill=title_fill + (255,), outline=border_rgb + (255,), width=3 * S)
    d.ellipse([cx - cr + 4 * S, cy - cr + 4 * S, cx + cr - 4 * S, cy + cr - 4 * S], fill=red_fill + (255,), outline=(120, 38, 30, 255), width=2 * S)
    f_num = ImageFont.truetype(FONT_BOLD, 42 * S)
    bb = d.textbbox((0, 0), "4", font=f_num)
    d.text((cx - (bb[2] - bb[0]) // 2 - bb[0], cy - (bb[3] - bb[1]) // 2 - bb[1] - 1 * S), "4", font=f_num, fill=(255, 250, 240, 255))
    f_t = ImageFont.truetype(FONT_BOLD, 34 * S)
    bb = d.textbbox((0, 0), "入手长钩索", font=f_t)
    d.text((96 * S - bb[0], 53 * S - (bb[3] - bb[1]) // 2 - bb[1]), "入手长钩索", font=f_t, fill=text_dark + (255,))
    f_s = ImageFont.truetype(FONT_MED, 25 * S)
    bb = d.textbbox((0, 0), "漩涡河道收#073", font=f_s)
    d.text((221 * S - (bb[2] - bb[0]) // 2 - bb[0], 105 * S - (bb[3] - bb[1]) // 2 - bb[1]), "漩涡河道收#073", font=f_s, fill=text_dark + (255,))
    rgba = m11.convert("RGBA")
    rgba.alpha_composite(ov.resize((ow, oh), Image.LANCZOS), (ox, oy))
    return rgba.convert("RGB")


if __name__ == "__main__":
    cfg_path = Path(sys.argv[1])
    render_tour(json.loads(cfg_path.read_text(encoding="utf-8")))
