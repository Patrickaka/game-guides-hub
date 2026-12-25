#!/usr/bin/env python3
"""Composite AI-animated diorama video clips (including live 4K/1080p camera crops +
3D cutaway shots) into a seamless looping cinema tour MP4 with crisp parchment Chinese
step HUD, pulsing waypoint rings, animated route beacons, progress bar, and crossfades.

Usage:
  uv run --python 3.13 --with pillow --with numpy --with imageio-ffmpeg python tools/make_cinema_tour.py <config.json>
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES_BOLD = [
    r"C:\Windows\Fonts\SourceHanSansCN-Bold.otf",
    r"C:\Windows\Fonts\msyhbd.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]
FONT_CANDIDATES_MED = [
    r"C:\Windows\Fonts\SourceHanSansCN-Medium.otf",
    r"C:\Windows\Fonts\msyh.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]


def pick_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont:
    for p in candidates:
        if Path(p).is_file():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - pow(1 - t, 3)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def probe_video_size_and_dur(ffmpeg: str, video_path: Path) -> tuple[int, int, float]:
    """Read native width, height, and duration using ffmpeg stderr output (no ffprobe needed)."""
    proc = subprocess.run(
        [ffmpeg, "-i", str(video_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    txt = proc.stderr
    import re
    m_res = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", txt)
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", txt)
    if not m_res:
        raise RuntimeError(f"Could not detect resolution for {video_path}:\n{txt[-600:]}")
    vw, vh = int(m_res.group(1)), int(m_res.group(2))
    dur = 0.0
    if m_dur:
        dur = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
    return vw, vh, dur


def decode_full_clip(
    ffmpeg: str,
    video_path: Path,
    fps: int,
    target_w: int,
    target_h: int,
) -> list[np.ndarray]:
    """Decode entire clip once into RGB uint8 frames scaled to (target_w, target_h) preserving 16:9."""
    vf = f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},fps={fps}"
    cmd = [
        ffmpeg,
        "-i", str(video_path),
        "-vf", vf,
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    raw, err = proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg decode failed for {video_path}: {err.decode('utf-8', 'replace')[-600:]}")
    frame_bytes = target_w * target_h * 3
    got = len(raw) // frame_bytes
    if got == 0:
        raise RuntimeError(f"No frames decoded from {video_path}")
    arr = np.frombuffer(raw[: got * frame_bytes], dtype=np.uint8).reshape((got, target_h, target_w, 3))
    return [arr[i].copy() for i in range(got)]


def crop_frame(
    frame_rgb: np.ndarray,
    cx_norm: float,
    cy_norm: float,
    zoom: float,
    out_w: int,
    out_h: int,
) -> tuple[Image.Image, float, float, float, float]:
    """Crop source frame around normalized center (cx_norm, cy_norm) at zoom, resizing with BICUBIC."""
    sh, sw, _ = frame_rgb.shape
    zoom = max(1.0, float(zoom))
    cw = sw / zoom
    ch = sh / zoom
    x0 = max(0.0, min(sw - cw, cx_norm * sw - cw / 2.0))
    y0 = max(0.0, min(sh - ch, cy_norm * sh - ch / 2.0))
    im = Image.fromarray(frame_rgb, mode="RGB")
    if zoom <= 1.001 and sw == out_w and sh == out_h:
        return im, 0.0, 0.0, float(sw), float(sh)
    cropped = im.crop((x0, y0, x0 + cw, y0 + ch)).resize((out_w, out_h), Image.BICUBIC)
    return cropped, x0, y0, cw, ch


def norm_to_screen(
    nx: float, ny: float,
    sw: int, sh: int,
    x0: float, y0: float, cw: float, ch: float,
    out_w: int, out_h: int,
) -> tuple[float, float]:
    wx = nx * sw
    wy = ny * sh
    return (wx - x0) / cw * out_w, (wy - y0) / ch * out_h


def draw_watermark_pill(ov: Image.Image, text: str, f_small: ImageFont.FreeTypeFont, alpha: float) -> None:
    if alpha <= 0.02 or not text:
        return
    a = int(235 * max(0.0, min(1.0, alpha)))
    d = ImageDraw.Draw(ov)
    tb = d.textbbox((0, 0), text, font=f_small)
    tw = tb[2] - tb[0] + 28
    th = 32
    x0, y0 = 24, 22
    d.rounded_rectangle(
        [x0, y0, x0 + tw, y0 + th],
        radius=999,
        fill=(30, 22, 14, int(a * 0.68)),
        outline=(232, 198, 128, int(a * 0.85)),
        width=1,
    )
    d.text((x0 + 14 - tb[0], y0 + (th - (tb[3] - tb[1])) // 2 - tb[1] - 1), text, font=f_small, fill=(252, 244, 224, a))


def draw_intro_title_hud(
    ov: Image.Image, w: int, h: int,
    title: str, subtitle: str,
    u: float, cur_t: float,
    beacons: list[dict],
    f_hero: ImageFont.FreeTypeFont, f_sub: ImageFont.FreeTypeFont, f_pin: ImageFont.FreeTypeFont,
) -> None:
    d = ImageDraw.Draw(ov)
    fade = ease_out_cubic(min(1.0, u * 3.5)) * (1.0 - max(0.0, (u - 0.80) / 0.20))
    a = int(245 * max(0.0, min(1.0, fade)))

    if beacons:
        seq_prog = u * (len(beacons) + 0.8)
        for i, b in enumerate(beacons):
            bx = float(b["x"]) * w if float(b["x"]) <= 1.0 else float(b["x"])
            by = float(b["y"]) * h if float(b["y"]) <= 1.0 else float(b["y"])
            appear = max(0.0, min(1.0, (seq_prog - i * 0.80) * 1.9)) * (1.0 - max(0.0, (u - 0.86) / 0.14))
            if appear <= 0.02:
                continue
            ba = int(255 * appear)
            pulse = (cur_t * 1.55 + i * 0.20) % 1.0
            r_outer = 18 + 22 * pulse
            d.ellipse([bx - r_outer, by - r_outer, bx + r_outer, by + r_outer], outline=(255, 228, 128, int(ba * (1.0 - pulse) * 0.92)), width=3)
            r = 16
            d.ellipse([bx - r - 2, by - r - 2, bx + r + 2, by + r + 2], fill=(249, 240, 218, ba), outline=(92, 62, 34, ba), width=2)
            d.ellipse([bx - r + 2, by - r + 2, bx + r - 2, by + r - 2], fill=(176, 69, 62, ba))
            label = str(b.get("num", i + 1))
            nb = d.textbbox((0, 0), label, font=f_pin)
            d.text((bx - (nb[2] - nb[0]) / 2 - nb[0], by - (nb[3] - nb[1]) / 2 - nb[1] - 1), label, font=f_pin, fill=(255, 250, 240, ba))

    if a <= 8:
        return
    tb1 = d.textbbox((0, 0), title, font=f_hero)
    tb2 = d.textbbox((0, 0), subtitle, font=f_sub)
    cw = max(tb1[2] - tb1[0], tb2[2] - tb2[0]) + 80
    ch = 82
    x0 = (w - cw) // 2
    y0 = h - ch - 26 + int((1.0 - ease_out_cubic(min(1.0, u * 3.5))) * 14)

    d.rounded_rectangle([x0 + 2, y0 + 4, x0 + cw + 2, y0 + ch + 4], radius=16, fill=(18, 12, 8, int(a * 0.45)))
    d.rounded_rectangle([x0, y0, x0 + cw, y0 + ch], radius=16, fill=(32, 24, 16, int(a * 0.80)), outline=(232, 198, 128, int(a * 0.95)), width=2)
    d.line([(x0 + 28, y0 + 1), (x0 + cw - 28, y0 + 1)], fill=(252, 232, 174, a), width=2)

    tx1 = x0 + (cw - (tb1[2] - tb1[0])) // 2 - tb1[0]
    tx2 = x0 + (cw - (tb2[2] - tb2[0])) // 2 - tb2[0]
    d.text((tx1, y0 + 12 - tb1[1]), title, font=f_hero, fill=(255, 248, 232, a))
    d.text((tx2, y0 + 48 - tb2[1]), subtitle, font=f_sub, fill=(232, 206, 152, a))


def draw_scene_card(
    ov: Image.Image, w: int, h: int,
    scene: dict, scene_idx: int, total_scenes: int, u: float,
    f_title: ImageFont.FreeTypeFont, f_sub: ImageFont.FreeTypeFont,
    f_badge: ImageFont.FreeTypeFont, f_small: ImageFont.FreeTypeFont,
) -> None:
    d = ImageDraw.Draw(ov)
    fade_in = ease_out_cubic(min(1.0, u / 0.16))
    fade_out = 1.0 - ease_in_out_cubic(max(0.0, (u - 0.86) / 0.14))
    vis = max(0.0, min(1.0, fade_in * fade_out))
    if vis <= 0.02:
        return
    a = int(244 * vis)
    lift = int((1.0 - fade_in) * 16)

    cw, ch = 780, 78
    x0 = (w - cw) // 2
    y0 = h - ch - 24 + lift

    d.rounded_rectangle([x0 + 3, y0 + 4, x0 + cw + 3, y0 + ch + 4], radius=16, fill=(20, 14, 8, int(a * 0.45)))
    d.rounded_rectangle([x0, y0, x0 + cw, y0 + ch], radius=16, fill=(249, 242, 224, int(a * 0.96)), outline=(146, 112, 64, a), width=2)

    bar_x0, bar_x1 = x0 + 18, x0 + cw - 18
    bar_y = y0 + ch - 7
    d.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 3], radius=2, fill=(214, 198, 168, int(a * 0.8)))
    bar_fill_x = bar_x0 + int((bar_x1 - bar_x0) * max(0.0, min(1.0, u)))
    if bar_fill_x > bar_x0:
        d.rounded_rectangle([bar_x0, bar_y, bar_fill_x, bar_y + 3], radius=2, fill=(176, 69, 62, a))

    nx, ny = x0 + 42, y0 + (ch - 6) // 2
    d.ellipse([nx - 22, ny - 22, nx + 22, ny + 22], fill=(176, 69, 62, a), outline=(249, 242, 224, a), width=2)
    num_str = str(scene["num"])
    nb = d.textbbox((0, 0), num_str, font=f_badge)
    d.text((nx - (nb[2] - nb[0]) / 2 - nb[0], ny - (nb[3] - nb[1]) / 2 - nb[1] - 1), num_str, font=f_badge, fill=(255, 250, 240, a))

    d.text((x0 + 80, y0 + 10), scene["title"], font=f_title, fill=(52, 34, 18, a))
    d.text((x0 + 80, y0 + 42), scene["subtitle"], font=f_sub, fill=(104, 78, 48, a))

    # Optional subtle mode tag (e.g. "3D 实景镜头") right above dots
    mode_tag = scene.get("tag", "")
    step_txt = f"0{scene_idx + 1} / 0{total_scenes}" if total_scenes < 10 else f"{scene_idx + 1}/{total_scenes}"
    right_txt = f"{mode_tag} · {step_txt}" if mode_tag else step_txt
    sb = d.textbbox((0, 0), right_txt, font=f_small)
    d.text((x0 + cw - 24 - (sb[2] - sb[0]) - sb[0], y0 + 14 - sb[1]), right_txt, font=f_small, fill=(128, 96, 56, a))

    dx_end = x0 + cw - 28
    for k in range(total_scenes):
        px = dx_end - (total_scenes - 1 - k) * 16
        py = y0 + 47
        if k < scene_idx:
            d.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(44, 110, 73, a))
        elif k == scene_idx:
            d.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(176, 69, 62, a))
        else:
            d.ellipse([px - 3, py - 3, px + 3, py + 3], fill=(208, 194, 166, a))


def draw_outro_pill(ov: Image.Image, w: int, h: int, label: str, u: float, f_sub: ImageFont.FreeTypeFont) -> None:
    if not label:
        return
    fade = ease_out_cubic(min(1.0, u / 0.25)) * (1.0 - max(0.0, (u - 0.72) / 0.28))
    a = int(235 * max(0.0, min(1.0, fade)))
    if a <= 8:
        return
    d = ImageDraw.Draw(ov)
    tb = d.textbbox((0, 0), label, font=f_sub)
    tw = tb[2] - tb[0] + 44
    th = 40
    x0 = (w - tw) // 2
    y0 = h - th - 26
    d.rounded_rectangle([x0, y0, x0 + tw, y0 + th], radius=999, fill=(32, 24, 16, int(a * 0.78)), outline=(232, 200, 134, a), width=1)
    d.text((x0 + 22 - tb[0], y0 + (th - (tb[3] - tb[1])) // 2 - tb[1] - 1), label, font=f_sub, fill=(255, 248, 232, a))


def render_cinema_tour(cfg: dict) -> None:
    w = int(cfg.get("width", 1280))
    h = int(cfg.get("height", 720))
    fps = int(cfg.get("fps", 24))
    crf = int(cfg.get("crf", 27))
    fade_sec = float(cfg.get("crossfadeSec", 0.45))
    fade_n = max(1, int(round(fade_sec * fps)))
    out_path = Path(cfg["outputVideo"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    watermark = cfg.get("watermark", "")
    # Max decode width to keep sharp headroom when zooming into 4K source (e.g. 2560x1440 uses 1/4 RAM of 4K!)
    max_decode_w = int(cfg.get("maxDecodeWidth", 2560))

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    f_hero = pick_font(FONT_CANDIDATES_BOLD, 30)
    f_title = pick_font(FONT_CANDIDATES_BOLD, 25)
    f_sub = pick_font(FONT_CANDIDATES_MED, 19)
    f_badge = pick_font(FONT_CANDIDATES_BOLD, 21)
    f_pin = pick_font(FONT_CANDIDATES_BOLD, 17)
    f_small = pick_font(FONT_CANDIDATES_MED, 15)

    segments = [("intro", cfg["intro"], -1)]
    scenes = cfg["scenes"]
    for i, sc in enumerate(scenes):
        segments.append(("scene", sc, i))
    if cfg.get("outro"):
        segments.append(("outro", cfg["outro"], -1))

    # Cache decoded source videos so 4K overview is decoded only once!
    clip_cache: dict[str, tuple[list[np.ndarray], int, int]] = {}
    for _, spec, _ in segments:
        cpath_str = str(Path(spec["clip"]).resolve())
        if cpath_str in clip_cache:
            continue
        vw, vh, vdur = probe_video_size_and_dur(ffmpeg, Path(cpath_str))
        dec_w = min(vw, max_decode_w)
        dec_h = int(round(dec_w * h / w))
        print(f"Decoding source {Path(cpath_str).name} ({vw}x{vh}, {vdur:.1f}s) -> buffer {dec_w}x{dec_h} @ {fps}fps...", flush=True)
        frames = decode_full_clip(ffmpeg, Path(cpath_str), fps, dec_w, dec_h)
        print(f"  loaded {len(frames)} frames", flush=True)
        clip_cache[cpath_str] = (frames, dec_w, dec_h)

    rendered_segments: list[list[np.ndarray]] = []
    for kind, spec, idx in segments:
        cpath_str = str(Path(spec["clip"]).resolve())
        src_frames, sw, sh = clip_cache[cpath_str]
        n_src = len(src_frames)
        start_f = int(round(float(spec.get("startSec", 0.0)) * fps))
        dur = float(spec["duration"])
        n_frames = max(fade_n + 2, int(round(dur * fps)))
        cam_from = spec.get("camFrom", [0.5, 0.5, 1.0])
        cam_to = spec.get("camTo", cam_from)
        focus_ring = spec.get("focusRing")  # [nx, ny] in source normalized coords
        loop_clip = bool(spec.get("loopClip", True))

        print(f"Rendering {kind} {idx if idx >= 0 else ''} ({Path(cpath_str).name}, {dur:.1f}s -> {n_frames}f, zoom {cam_from[2]:.2f}->{cam_to[2]:.2f})...", flush=True)
        seg_out: list[np.ndarray] = []
        for fi in range(n_frames):
            u = fi / max(1, n_frames - 1)
            eu = ease_in_out_cubic(u)
            cur_t = fi / fps
            src_idx = (start_f + fi) % n_src if loop_clip else min(n_src - 1, start_f + fi)
            cx = lerp(float(cam_from[0]), float(cam_to[0]), eu)
            cy = lerp(float(cam_from[1]), float(cam_to[1]), eu)
            zm = lerp(float(cam_from[2]), float(cam_to[2]), eu)
            base_im, x0, y0, cw, ch = crop_frame(src_frames[src_idx], cx, cy, zm, w, h)

            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            if kind == "intro":
                draw_intro_title_hud(
                    ov, w, h, spec.get("title", ""), spec.get("subtitle", ""),
                    u, cur_t, spec.get("beacons", []), f_hero, f_sub, f_pin,
                )
            elif kind == "scene":
                if focus_ring:
                    fx, fy = norm_to_screen(float(focus_ring[0]), float(focus_ring[1]), sw, sh, x0, y0, cw, ch, w, h)
                    od = ImageDraw.Draw(ov)
                    pulse = (cur_t * 1.45) % 1.0
                    vis = ease_out_cubic(min(1.0, u / 0.16)) * (1.0 - ease_in_out_cubic(max(0.0, (u - 0.86) / 0.14)))
                    ra = int(235 * vis)
                    if ra > 8:
                        r0 = 26 + 34 * pulse
                        od.ellipse([fx - r0, fy - r0, fx + r0, fy + r0], outline=(255, 224, 118, int(ra * (1.0 - pulse))), width=4)
                        od.ellipse([fx - 26, fy - 26, fx + 26, fy + 26], outline=(255, 245, 200, int(ra * 0.88)), width=3)
                draw_watermark_pill(ov, watermark, f_small, min(1.0, u / 0.15) * (1.0 - max(0.0, (u - 0.88) / 0.12)))
                draw_scene_card(ov, w, h, spec, idx, len(scenes), u, f_title, f_sub, f_badge, f_small)
            else:
                draw_outro_pill(ov, w, h, spec.get("label", ""), u, f_sub)
            comp = Image.alpha_composite(base_im.convert("RGBA"), ov).convert("RGB")
            seg_out.append(np.asarray(comp, dtype=np.uint8))
        rendered_segments.append(seg_out)

    cmd = [
        ffmpeg, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{w}x{h}", "-pix_fmt", "rgb24", "-r", str(fps),
        "-i", "-",
        "-an",
        "-c:v", "libx264", "-preset", "slow", "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    total_written = 0
    for si, seg in enumerate(rendered_segments):
        if si == 0:
            body_end = len(seg) - fade_n if len(rendered_segments) > 1 else len(seg)
            for f in seg[:body_end]:
                proc.stdin.write(f.tobytes())
                total_written += 1
        else:
            prev = rendered_segments[si - 1]
            for k in range(fade_n):
                t = ease_in_out_cubic((k + 1) / (fade_n + 1))
                blended = (prev[-fade_n + k].astype(np.float32) * (1.0 - t) + seg[k].astype(np.float32) * t).astype(np.uint8)
                proc.stdin.write(blended.tobytes())
                total_written += 1
            body_end = len(seg) - fade_n if si < len(rendered_segments) - 1 else len(seg)
            for f in seg[fade_n:body_end]:
                proc.stdin.write(f.tobytes())
                total_written += 1

    proc.stdin.close()
    _, err = proc.communicate()
    if proc.returncode != 0:
        sys.stderr.write(err.decode("utf-8", errors="replace"))
        raise SystemExit(proc.returncode)
    print(f"[OK] Rendered {out_path} ({out_path.stat().st_size // 1024} KB, {total_written} frames, {total_written / fps:.1f}s)")


if __name__ == "__main__":
    cfg_path = Path(sys.argv[1])
    render_cinema_tour(json.loads(cfg_path.read_text(encoding="utf-8")))
