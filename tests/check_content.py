#!/usr/bin/env python3
"""Validate all games, stage JSONs, inline check references, assets, and pure-ASCII scripts."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INLINE_CHECK_RE = re.compile(r"\[\[check:([^\]]+)\]\]")
RAW_HTML_TAG_RE = re.compile(r"</?(?:br|div|span|p|table|tr|td|th|ul|ol|li|strong|em|a|img|script|iframe|style)\b", re.I)


def main() -> None:
    # 1. Ensure deploy/publish.ps1 remains pure ASCII for Windows PowerShell 5.1 safety
    ps1 = (ROOT / "deploy" / "publish.ps1").read_text(encoding="utf-8")
    for idx, ch in enumerate(ps1):
        if ord(ch) > 127:
            raise SystemExit(f"deploy/publish.ps1 contains non-ASCII char at index {idx}: {ch!r}")

    # 2. Validate every game & stage under content/games/
    games_dir = ROOT / "content" / "games"
    game_dirs = sorted(p for p in games_dir.iterdir() if p.is_dir())
    if not game_dirs:
        raise SystemExit("No games found under content/games/")

    total_stages = 0
    total_items = 0
    for gdir in game_dirs:
        meta = json.loads((gdir / "game.json").read_text(encoding="utf-8"))
        assert meta.get("title"), f"{gdir.name}: missing title"
        cover_file = meta.get("cover")
        if cover_file:
            cover_path = gdir / "assets" / cover_file
            if not cover_path.is_file():
                raise SystemExit(f"{gdir.name}/game.json: missing cover asset {cover_file}")
        cover_video = meta.get("coverVideo")
        if cover_video:
            cv_path = gdir / "assets" / cover_video
            if not cv_path.is_file():
                raise SystemExit(f"{gdir.name}/game.json: missing coverVideo asset {cover_video}")
        seen_ids: set[str] = set()
        seen_stages: set[str] = set()
        valid_metric_keys = {m["key"] for m in meta.get("metrics", []) if isinstance(m, dict) and m.get("key")}
        for sf in sorted((gdir / "stages").glob("*.json")):
            stage = json.loads(sf.read_text(encoding="utf-8"))
            total_stages += 1
            seen_stages.add(str(stage["id"]))
            md_text = stage.get("markdown", "")
            raw_html_hit = RAW_HTML_TAG_RE.search(md_text)
            if raw_html_hit:
                raise SystemExit(f"{gdir.name}/{sf.name}: raw HTML tag {raw_html_hit.group(0)!r} found in markdown")
            local_ids: set[str] = set()
            for it in stage.get("checklist", []):
                iid = it["id"]
                if iid in seen_ids:
                    raise SystemExit(f"{gdir.name}/{sf.name}: duplicate checklist id {iid}")
                mkey = it.get("metric")
                if mkey and valid_metric_keys and mkey not in valid_metric_keys:
                    raise SystemExit(f"{gdir.name}/{sf.name}: unknown metric key {mkey!r} on {iid}")
                seen_ids.add(iid)
                local_ids.add(iid)
                total_items += 1
            for ref in INLINE_CHECK_RE.findall(md_text):
                if ref not in local_ids:
                    raise SystemExit(f"{gdir.name}/{sf.name}: broken inline check ref [[check:{ref}]]")
            for m in stage.get("maps", []):
                asset = gdir / "assets" / m["file"]
                if not asset.is_file():
                    raise SystemExit(f"{gdir.name}/{sf.name}: missing map asset {m['file']}")
                if m.get("video"):
                    vasset = gdir / "assets" / m["video"]
                    if not vasset.is_file():
                        raise SystemExit(f"{gdir.name}/{sf.name}: missing map video asset {m['video']}")
            for fm in stage.get("floorMaps", []):
                fasset = gdir / "media" / fm["file"]
                if not fasset.is_file():
                    raise SystemExit(f"{gdir.name}/{sf.name}: missing floorMap media {fm['file']}")
            cel = stage.get("celebrationVideo")
            if isinstance(cel, dict) and cel.get("file"):
                casset = gdir / "assets" / cel["file"]
                if not casset.is_file():
                    raise SystemExit(f"{gdir.name}/{sf.name}: missing celebrationVideo asset {cel['file']}")
            print(f"[OK] {gdir.name}/stages/{sf.name}: {len(local_ids)} checklist items, {len(stage.get('maps', []))} maps")

        comp = meta.get("companion")
        if isinstance(comp, dict):
            for sl in comp.get("socialLinks", []):
                for k in ("unlockCheckId", "maxCheckId"):
                    cid = sl.get(k)
                    if cid and cid not in seen_ids:
                        raise SystemExit(f"{gdir.name}/game.json: broken companion socialLinks.{k}={cid}")
                for sk in ("unlockStage", "maxStage"):
                    sid = sl.get(sk)
                    if sid and str(sid) not in seen_stages:
                        raise SystemExit(f"{gdir.name}/game.json: broken companion socialLinks.{sk}={sid}")
            for le in comp.get("linkedEpisodes", []):
                cid = le.get("doneCheckId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion linkedEpisodes.doneCheckId={cid}")
                sid = le.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion linkedEpisodes.stage={sid}")
            for blk in comp.get("tartarusBlocks", []):
                cid = blk.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion tartarusBlocks.checkId={cid}")
                sid = blk.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion tartarusBlocks.stage={sid}")
            for tf in comp.get("twilightFragments", []):
                cid = tf.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion twilightFragments.checkId={cid}")
            for w in comp.get("warps", []):
                cid = w.get("checkId")
                if not cid or cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: missing or broken companion warps.checkId={cid!r}")
                for sk in ("stage", "targetStage"):
                    sid = w.get(sk)
                    if sid and str(sid) not in seen_stages:
                        raise SystemExit(f"{gdir.name}/game.json: broken companion warps.{sk}={sid}")
            for gal in comp.get("galaxies", []):
                cid = gal.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion galaxies.checkId={cid}")
                sid = gal.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion galaxies.stage={sid}")
            valid_grades = {"platinum", "gold", "silver", "bronze"}
            for tr in comp.get("trophies", []):
                cid = tr.get("checkId")
                if not cid or cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: missing or broken companion trophies.checkId={cid!r}")
                grade = tr.get("grade")
                if grade not in valid_grades:
                    raise SystemExit(f"{gdir.name}/game.json: invalid companion trophies.grade={grade!r}")
                sid = tr.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion trophies.stage={sid}")
            for ch in comp.get("challenges", []):
                sid = ch.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion challenges.stage={sid}")
            for tb in comp.get("tablets", []):
                cid = tb.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion tablets.checkId={cid}")
                sid = tb.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion tablets.stage={sid}")
            for md in comp.get("medals", []):
                cid = md.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion medals.checkId={cid}")
                sid = md.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion medals.stage={sid}")
            for pz in comp.get("puzzles", []):
                sid = pz.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion puzzles.stage={sid}")
            for sub in comp.get("substories", []):
                cid = sub.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion substories.checkId={cid}")
                sid = sub.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion substories.stage={sid}")
            for lk in comp.get("lockers", []):
                cid = lk.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion lockers.checkId={cid}")
                sid = lk.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion lockers.stage={sid}")
            for bs in comp.get("bosses", []):
                sid = bs.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion bosses.stage={sid}")
            for my in comp.get("myths", []):
                cid = my.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion myths.checkId={cid}")
                sid = my.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/game.json: broken companion myths.stage={sid}")

        dossier_meta = meta.get("dossier")
        if isinstance(dossier_meta, dict):
            dfile = gdir / str(dossier_meta.get("file") or "dossier.json")
            if not dfile.is_file():
                raise SystemExit(f"{gdir.name}/game.json: missing dossier file {dfile.name}")
            ddata = json.loads(dfile.read_text(encoding="utf-8"))
            for sl in ddata.get("socialLinks", []):
                for k in ("unlockCheckId", "maxCheckId"):
                    cid = sl.get(k)
                    if cid and cid not in seen_ids:
                        raise SystemExit(f"{gdir.name}/dossier.json: broken socialLinks.{k}={cid}")
                for sk in ("unlockStage", "maxStage"):
                    sid = sl.get(sk)
                    if sid and str(sid) not in seen_stages:
                        raise SystemExit(f"{gdir.name}/dossier.json: broken socialLinks.{sk}={sid}")
            for ch in ddata.get("characters", []):
                pf = ch.get("portrait")
                if pf and not (gdir / "media" / pf).is_file():
                    raise SystemExit(f"{gdir.name}/dossier.json: missing character portrait {pf}")
            for ts in ddata.get("twilightSheets", []):
                tf = ts.get("file")
                if tf and not (gdir / "media" / tf).is_file():
                    raise SystemExit(f"{gdir.name}/dossier.json: missing twilight sheet {tf}")
            for hm in ddata.get("hubMaps", []):
                hf = hm.get("file")
                if hf and not (gdir / "media" / hf).is_file():
                    raise SystemExit(f"{gdir.name}/dossier.json: missing hub map media {hf}")
                sid = hm.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken hubMaps.stage={sid}")
            for lv in ddata.get("levels", []):
                cid = lv.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken levels.checkId={cid}")
                wcid = lv.get("warpCheckId")
                if wcid and wcid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken levels.warpCheckId={wcid}")
                sid = lv.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken levels.stage={sid}")
            for m in ddata.get("calendarMonths", []):
                sid = m.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken calendarMonths.stage={sid}")
            for q in ddata.get("quizzes", []):
                sid = q.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken quizzes.stage={sid}")
            for le in ddata.get("linkedEpisodes", []):
                sid = le.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken linkedEpisodes.stage={sid}")
            sys_obj = ddata.get("systems")
            if isinstance(sys_obj, dict):
                for b in sys_obj.get("bosses", []):
                    sid = b.get("stage")
                    if sid and str(sid) not in seen_stages:
                        raise SystemExit(f"{gdir.name}/dossier.json: broken systems.bosses.stage={sid}")
            for tr in ddata.get("trophies", []):
                cid = tr.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken trophies.checkId={cid}")
                sid = tr.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken trophies.stage={sid}")
            for tb in ddata.get("tablets", []):
                cid = tb.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken tablets.checkId={cid}")
                sid = tb.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken tablets.stage={sid}")
            for md in ddata.get("medals", []):
                cid = md.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken medals.checkId={cid}")
                sid = md.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken medals.stage={sid}")
            for sub in ddata.get("substories", []):
                cid = sub.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken substories.checkId={cid}")
                sid = sub.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken substories.stage={sid}")
            for lk in ddata.get("lockers", []):
                cid = lk.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken lockers.checkId={cid}")
                sid = lk.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken lockers.stage={sid}")
            for my in ddata.get("myths", []):
                cid = my.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken myths.checkId={cid}")
                sid = my.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken myths.stage={sid}")
            for rg in ddata.get("regions", []):
                cid = rg.get("checkId")
                if cid and cid not in seen_ids:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken regions.checkId={cid}")
                sid = rg.get("stage")
                if sid and str(sid) not in seen_stages:
                    raise SystemExit(f"{gdir.name}/dossier.json: broken regions.stage={sid}")
            tsum = ddata.get("trophySummary")
            if isinstance(tsum, dict) and ddata.get("trophies"):
                counts = {"platinum": 0, "gold": 0, "silver": 0, "bronze": 0}
                for tr in ddata["trophies"]:
                    g = tr.get("grade")
                    if g in counts:
                        counts[g] += 1
                for g, actual in counts.items():
                    if g in tsum and tsum[g] != actual:
                        raise SystemExit(
                            f"{gdir.name}/dossier.json: trophySummary.{g}={tsum[g]} != actual {actual}"
                        )

    print(f"Content validation passed: {len(game_dirs)} game(s), {total_stages} stage(s), {total_items} checklist item(s).")


if __name__ == "__main__":
    main()
