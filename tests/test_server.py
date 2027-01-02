#!/usr/bin/env python3
"""End-to-end automated verification for Game Guides Hub."""

import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from app import GuideApp, ThreadingHTTPServer, make_handler  # noqa: E402


class TestGuideServer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name)
        self.app = GuideApp(
            root_dir=ROOT,
            data_dir=self.data_dir,
            secure_cookie=False,
            initial_passcode="test-secret-2026",
        )
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.app.close()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmpdir.cleanup()

    def request(
        self,
        method: str,
        path: str,
        body=None,
        cookie: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        if extra_headers:
            headers.update(extra_headers)
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, raw

    def login_cookie(self) -> str:
        status, headers, _ = self.request("POST", "/api/login", {"passcode": "test-secret-2026"})
        self.assertEqual(status, 200)
        sc = headers.get("Set-Cookie", "")
        self.assertIn("guide_session=", sc)
        return sc.split(";", 1)[0]

    def test_private_auth_and_cross_device_sync(self) -> None:
        # 1. Healthz works without auth
        st, _, raw = self.request("GET", "/healthz")
        self.assertEqual(st, 200)
        self.assertEqual(raw.strip(), b"ok")

        # 2. Unauthenticated requests blocked
        st, headers, _ = self.request("GET", "/")
        self.assertEqual(st, 303)
        self.assertEqual(headers.get("Location"), "/login")

        st, _, _ = self.request("GET", "/api/bootstrap")
        self.assertEqual(st, 401)

        st, _, _ = self.request("GET", "/content/oot-switch2/assets/stage02-map1.webp")
        self.assertEqual(st, 303)

        st, headers, _ = self.request("GET", "/sw.js")
        self.assertEqual(st, 303)
        self.assertEqual(headers.get("Location"), "/login")

        st, headers, _ = self.request("GET", "/manifest.webmanifest")
        self.assertEqual(st, 303)
        self.assertEqual(headers.get("Location"), "/login")

        # 3. Wrong passcode rejected
        st, _, _ = self.request("POST", "/api/login", {"passcode": "wrong-pass"})
        self.assertEqual(st, 401)

        # 4. Login on Device A & Device B
        cookie_a = self.login_cookie()
        cookie_b = self.login_cookie()

        # 5. Bootstrap returns oot-switch2, infinity-nikki, and p5r with published stages & map hashes
        st, _, raw = self.request("GET", "/api/bootstrap", cookie=cookie_a)
        self.assertEqual(st, 200)
        boot = json.loads(raw)
        games_by_id = {g["id"]: g for g in boot["games"]}
        self.assertIn("oot-switch2", games_by_id)
        self.assertIn("infinity-nikki", games_by_id)
        self.assertIn("p5r", games_by_id)
        self.assertIn("p3r", games_by_id)
        self.assertIn("astro-bot", games_by_id)
        self.assertIn("dq7r", games_by_id)
        self.assertIn("yk3", games_by_id)
        self.assertIn("nioh3", games_by_id)
        for gid in ("oot-switch2", "infinity-nikki", "p5r", "p3r", "astro-bot", "dq7r", "yk3", "nioh3"):
            self.assertTrue(games_by_id[gid]["meta"].get("genre"), f"{gid} missing genre")

        game = games_by_id["oot-switch2"]
        self.assertEqual([s["id"] for s in game["publishedStages"]], [f"{i:02d}" for i in range(1, 18)])
        self.assertEqual(len(game["allChecklist"]), 335)  # S01-S17 exact total
        self.assertEqual(len(game["publishedStages"][0]["maps"]), 2)
        self.assertEqual(len(game["publishedStages"][3]["maps"]), 3)
        self.assertTrue(game["publishedStages"][0]["maps"][0].get("hash"))
        self.assertEqual(game["cover"]["file"], "cover.webp")
        self.assertTrue(game["cover"].get("hash"))

        nikki = games_by_id["infinity-nikki"]
        self.assertEqual(nikki["meta"].get("mode"), "versioned")
        self.assertEqual([v["id"] for v in nikki["meta"].get("versions", [])], ["3.0"])
        self.assertEqual([s["id"] for s in nikki["publishedStages"]], ["v30-01", "v30-02", "v30-03"])
        self.assertTrue(all(s.get("version") == "3.0" for s in nikki["publishedStages"]))
        self.assertEqual(len(nikki["allChecklist"]), 38)  # 14 + 18 + 6
        self.assertEqual(nikki["cover"]["file"], "cover.webp")
        self.assertTrue(nikki["cover"].get("hash"))
        for stage_meta in nikki["publishedStages"]:
            self.assertEqual(len(stage_meta["maps"]), 1)
            self.assertTrue(stage_meta["maps"][0].get("hash"))

        p5r = games_by_id["p5r"]
        self.assertEqual(p5r["meta"].get("theme"), "crimson")
        self.assertEqual(
            [s["id"] for s in p5r["publishedStages"]],
            ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"],
        )
        p5r_expected_counts = [25, 26, 22, 13, 16, 20, 12, 17, 27, 6, 14, 8]
        p5r_expected_maps = [3, 3, 3, 2, 3, 3, 2, 3, 3, 2, 3, 2]
        self.assertEqual(len(p5r["allChecklist"]), sum(p5r_expected_counts))
        for idx, stage_meta in enumerate(p5r["publishedStages"]):
            self.assertEqual(len(stage_meta["maps"]), p5r_expected_maps[idx])
            for map_meta in stage_meta["maps"]:
                self.assertTrue(map_meta.get("hash"))
        self.assertEqual(p5r["cover"]["file"], "cover.webp")
        self.assertTrue(p5r["cover"].get("hash"))

        p3r = games_by_id["p3r"]
        self.assertEqual(p3r["meta"].get("theme"), "cobalt")
        self.assertEqual(
            [s["id"] for s in p3r["publishedStages"]],
            ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"],
        )
        p3r_expected_counts = [30, 17, 13, 12, 10, 11, 11, 12, 11, 19, 6, 7]
        p3r_expected_maps = [3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2]
        self.assertEqual(len(p3r["allChecklist"]), sum(p3r_expected_counts))
        for idx, stage_meta in enumerate(p3r["publishedStages"]):
            self.assertEqual(len(stage_meta["maps"]), p3r_expected_maps[idx])
            for map_meta in stage_meta["maps"]:
                self.assertTrue(map_meta.get("hash"))
        self.assertEqual(p3r["cover"]["file"], "cover.webp")
        self.assertTrue(p3r["cover"].get("hash"))
        p3r_comp = p3r["meta"].get("companion") or {}
        self.assertGreaterEqual(len(p3r_comp.get("quizzes", [])), 50)
        self.assertEqual(len(p3r_comp.get("socialLinks", [])), 22)
        self.assertEqual(len(p3r_comp.get("linkedEpisodes", [])), 6)
        self.assertEqual(len(p3r_comp.get("tartarusBlocks", [])), 6)
        self.assertEqual(len(p3r_comp.get("twilightFragments", [])), 17)

        astro = games_by_id["astro-bot"]
        self.assertEqual(astro["meta"].get("theme"), "cobalt")
        self.assertEqual(
            [s["id"] for s in astro["publishedStages"]],
            ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10"],
        )
        astro_expected_counts = [21, 19, 18, 18, 17, 7, 7, 9, 12, 8]
        self.assertEqual(len(astro["allChecklist"]), sum(astro_expected_counts))
        for stage_meta in astro["publishedStages"]:
            self.assertEqual(len(stage_meta["maps"]), 2)
            for map_meta in stage_meta["maps"]:
                self.assertTrue(map_meta.get("hash"))
        self.assertEqual(astro["cover"]["file"], "cover.webp")
        self.assertTrue(astro["cover"].get("hash"))
        astro_metrics = {m["key"]: m["total"] for m in astro["meta"].get("metrics", [])}
        self.assertEqual(
            astro_metrics,
            {"bots": 301, "puzzles": 120, "warps": 10, "shipParts": 6, "trophies": 44, "bonusBots": 31},
        )
        astro_comp = astro["meta"].get("companion") or {}
        self.assertEqual(astro_comp.get("type"), "astro-bot")
        self.assertEqual(len(astro_comp.get("warps", [])), 10)
        self.assertEqual(len(astro_comp.get("galaxies", [])), 9)
        self.assertEqual(len(astro_comp.get("trophies", [])), 47)
        self.assertEqual(len(astro_comp.get("challenges", [])), 10)

        dq7r = games_by_id["dq7r"]
        self.assertEqual(dq7r["meta"].get("theme"), "amber")
        self.assertEqual(
            [s["id"] for s in dq7r["publishedStages"]],
            ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10"],
        )
        dq7r_expected_counts = [17, 20, 20, 22, 14, 23, 19, 30, 63, 41]
        dq7r_expected_maps = [2, 1, 1, 1, 1, 1, 1, 1, 2, 1]
        self.assertEqual(len(dq7r["allChecklist"]), sum(dq7r_expected_counts))
        for idx, stage_meta in enumerate(dq7r["publishedStages"]):
            self.assertEqual(len(stage_meta["maps"]), dq7r_expected_maps[idx])
            for map_meta in stage_meta["maps"]:
                self.assertTrue(map_meta.get("hash"))
        self.assertEqual(dq7r["cover"]["file"], "cover.webp")
        self.assertTrue(dq7r["cover"].get("hash"))
        dq7r_metrics = {m["key"]: m["total"] for m in dq7r["meta"].get("metrics", [])}
        self.assertEqual(
            dq7r_metrics,
            {"tablets": 71, "medals": 100, "hearts": 41, "trophies": 61},
        )
        dq7r_comp = dq7r["meta"].get("companion") or {}
        self.assertEqual(dq7r_comp.get("type"), "dq7r")
        self.assertEqual(len(dq7r_comp.get("tablets", [])), 71)
        self.assertEqual(len(dq7r_comp.get("medals", [])), 96)
        self.assertEqual(len(dq7r_comp.get("vocations", [])), 26)
        self.assertGreaterEqual(len(dq7r_comp.get("puzzles", [])), 9)

        yk3 = games_by_id["yk3"]
        self.assertEqual(yk3["meta"].get("theme"), "violet")
        self.assertEqual(
            [s["id"] for s in yk3["publishedStages"]],
            ["01", "02", "03", "04", "05", "06"],
        )
        yk3_expected_counts = [27, 36, 29, 16, 16, 5]
        self.assertEqual(len(yk3["allChecklist"]), sum(yk3_expected_counts))
        for stage_meta in yk3["publishedStages"]:
            self.assertEqual(len(stage_meta["maps"]), 1)
            self.assertTrue(stage_meta["maps"][0].get("hash"))
        self.assertEqual(yk3["cover"]["file"], "cover.webp")
        self.assertTrue(yk3["cover"].get("hash"))
        yk3_metrics = {m["key"]: m["total"] for m in yk3["meta"].get("metrics", [])}
        self.assertEqual(
            yk3_metrics,
            {"chapters": 15, "substories": 32, "lockers": 100, "trophies": 62},
        )
        yk3_comp = yk3["meta"].get("companion") or {}
        self.assertEqual(yk3_comp.get("type"), "yk3")
        self.assertEqual(len(yk3_comp.get("substories", [])), 31)
        self.assertEqual(len(yk3_comp.get("lockers", [])), 100)
        self.assertEqual(len(yk3_comp.get("bosses", [])), 13)
        self.assertEqual(len(yk3_comp.get("trophies", [])), 62)

        nioh3 = games_by_id["nioh3"]
        self.assertEqual(nioh3["meta"].get("theme"), "crimson")
        self.assertEqual(nioh3["meta"].get("genre"), "动作 RPG")
        self.assertEqual(
            [s["id"] for s in nioh3["publishedStages"]],
            ["01", "02", "03", "04", "05", "06", "07", "08"],
        )
        nioh3_expected_counts = [26, 28, 17, 20, 15, 19, 5, 10]
        self.assertEqual(len(nioh3["allChecklist"]), sum(nioh3_expected_counts))
        for stage_meta in nioh3["publishedStages"]:
            self.assertEqual(len(stage_meta["maps"]), 1)
            self.assertTrue(stage_meta["maps"][0].get("hash"))
        self.assertEqual(nioh3["cover"]["file"], "cover.webp")
        self.assertTrue(nioh3["cover"].get("hash"))
        nioh3_metrics = {m["key"]: m["total"] for m in nioh3["meta"].get("metrics", [])}
        self.assertEqual(
            nioh3_metrics,
            {"mainStages": 21, "myths": 38, "regions": 30, "trophies": 51},
        )
        nioh3_comp = nioh3["meta"].get("companion") or {}
        self.assertEqual(nioh3_comp.get("type"), "nioh3")
        self.assertEqual(len(nioh3_comp.get("myths", [])), 38)
        self.assertEqual(len(nioh3_comp.get("skills", [])), 121)
        self.assertEqual(len(nioh3_comp.get("weapons", [])), 14)
        self.assertEqual(len(nioh3_comp.get("bosses", [])), 19)

        # 5b. Authenticated index.html injects versioned hashes on static CSS/JS/hero/icon & supports 304
        st, idx_headers, raw = self.request("GET", "/", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(idx_headers.get("Cache-Control"), "no-store")
        html_text = raw.decode("utf-8")
        self.assertIn("/static/styles.css?v=", html_text)
        self.assertIn("/static/app.js?v=", html_text)
        self.assertIn("/static/home-hero.webp?v=", html_text)
        self.assertIn("/static/icon-180.png?v=", html_text)
        self.assertIn('href="/manifest.webmanifest"', html_text)

        # 5b-2. Authenticated PWA Service Worker, Web Manifest & Apple Touch Icon
        st, headers, raw = self.request("GET", "/sw.js", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("javascript", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")
        self.assertEqual(headers.get("Service-Worker-Allowed"), "/")
        self.assertTrue(headers.get("ETag"))
        st, _, raw304 = self.request("GET", "/sw.js", cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        self.assertEqual(raw304, b"")

        st, headers, raw = self.request("GET", "/manifest.webmanifest", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("application/manifest+json", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")
        manifest_obj = json.loads(raw)
        self.assertEqual(manifest_obj.get("display"), "standalone")
        self.assertEqual(manifest_obj.get("start_url"), "/")

        icon_hash = html_text.split("/static/icon-180.png?v=", 1)[1].split('"', 1)[0]
        st, headers, raw = self.request("GET", f"/static/icon-180.png?v={icon_hash}", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("image/png", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
        hero_match = html_text.split("/static/home-hero.webp?v=", 1)[1].split('"', 1)[0]
        st, headers, raw = self.request("GET", f"/static/home-hero.webp?v={hero_match}", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("image/webp", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        self.assertEqual(raw[:4], b"RIFF")
        self.assertEqual(raw[8:12], b"WEBP")
        st, _, raw = self.request("GET", f"/static/home-hero.webp?v={hero_match}", cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        self.assertEqual(raw, b"")

        # 5c. Game cover WebP & coverVideo MP4 assets get immutable cache, Range 206 & 304
        for gid, gobj in (("oot-switch2", game), ("infinity-nikki", nikki), ("p5r", p5r), ("p3r", p3r), ("astro-bot", astro), ("dq7r", dq7r), ("yk3", yk3), ("nioh3", nioh3)):
            curl = f"/content/{gid}/assets/{gobj['cover']['file']}?v={gobj['cover']['hash']}"
            st, headers, raw = self.request("GET", curl, cookie=cookie_a)
            self.assertEqual(st, 200)
            self.assertIn("image/webp", headers.get("Content-Type", ""))
            self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
            self.assertEqual(raw[:4], b"RIFF")
            self.assertEqual(raw[8:12], b"WEBP")
            st, _, raw = self.request("GET", curl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
            self.assertEqual(st, 304)
            self.assertEqual(raw, b"")
            self.assertEqual(gobj["coverVideo"]["file"], "cover.mp4")
            self.assertTrue(gobj["coverVideo"].get("hash"))
            vurl = f"/content/{gid}/assets/{gobj['coverVideo']['file']}?v={gobj['coverVideo']['hash']}"
            st, vheaders, vraw = self.request("GET", vurl, cookie=cookie_a, extra_headers={"Range": "bytes=0-1023"})
            self.assertEqual(st, 206)
            self.assertEqual(vheaders.get("Content-Type"), "video/mp4")
            self.assertEqual(vheaders.get("Accept-Ranges"), "bytes")
            self.assertTrue(vheaders.get("Content-Range", "").startswith("bytes 0-1023/"))
            self.assertEqual(len(vraw), 1024)
            self.assertEqual(vheaders.get("Cache-Control"), "private, max-age=31536000, immutable")
            st, _, vraw304 = self.request("GET", vurl, cookie=cookie_a, extra_headers={"If-None-Match": vheaders["ETag"]})
            self.assertEqual(st, 304)
            self.assertEqual(vraw304, b"")

        # 5d. Login decorative background allowlist works unauthenticated; private static stays gated
        st, lheaders, lraw = self.request("GET", "/login")
        self.assertEqual(st, 200)
        self.assertIn(b"/login-bg.mp4?v=", lraw)
        self.assertIn(b"/login-bg.webp?v=", lraw)
        st, lvh, lvraw = self.request("GET", "/login-bg.mp4", extra_headers={"Range": "bytes=0-255"})
        self.assertEqual(st, 206)
        self.assertEqual(lvh.get("Content-Type"), "video/mp4")
        self.assertEqual(len(lvraw), 256)
        st, _, _ = self.request("GET", "/static/home-hero.mp4")
        self.assertEqual(st, 303)
        st, headers, _ = self.request("GET", "/static/app.js", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")
        app_etag = headers.get("ETag", "")
        self.assertTrue(app_etag)
        st, _, raw = self.request("GET", "/static/app.js", cookie=cookie_a, extra_headers={"If-None-Match": app_etag})
        self.assertEqual(st, 304)
        self.assertEqual(raw, b"")

        # 6. Fetch Stage 2, 3 & 4 watercolor WebP map assets with immutable cache & ETag/304
        st, _, raw = self.request("GET", "/api/games/oot-switch2/stages/02", cookie=cookie_a)
        self.assertEqual(st, 200)
        s2 = json.loads(raw)
        self.assertEqual(len(s2["stage"]["checklist"]), 25)
        s2_map1 = s2["stage"]["maps"][0]
        self.assertEqual(s2_map1["file"], "stage02-map1.webp")
        self.assertTrue(s2_map1.get("hash"))

        st, _, raw = self.request("GET", "/api/games/oot-switch2/stages/03", cookie=cookie_a)
        self.assertEqual(st, 200)
        s3 = json.loads(raw)
        self.assertEqual(len(s3["stage"]["checklist"]), 30)
        s3_map1 = s3["stage"]["maps"][0]
        self.assertEqual(s3_map1["file"], "stage03-map1.webp")
        self.assertTrue(s3_map1.get("hash"))

        st, _, raw = self.request("GET", "/api/games/oot-switch2/stages/04", cookie=cookie_a)
        self.assertEqual(st, 200)
        s4 = json.loads(raw)
        self.assertEqual(len(s4["stage"]["checklist"]), 25)
        self.assertEqual(len(s4["stage"]["maps"]), 3)
        for idx, expected_file in enumerate(("stage04-map1.webp", "stage04-map2.webp", "stage04-map3.webp")):
            self.assertEqual(s4["stage"]["maps"][idx]["file"], expected_file)
            self.assertTrue(s4["stage"]["maps"][idx].get("hash"))

        st, _, raw = self.request("GET", "/api/games/oot-switch2/stages/05", cookie=cookie_a)
        self.assertEqual(st, 200)
        s5 = json.loads(raw)
        self.assertEqual(len(s5["stage"]["checklist"]), 23)
        self.assertEqual(len(s5["stage"]["maps"]), 3)
        for idx, expected_file in enumerate(("stage05-map1.webp", "stage05-map2.webp", "stage05-map3.webp")):
            self.assertEqual(s5["stage"]["maps"][idx]["file"], expected_file)
            self.assertTrue(s5["stage"]["maps"][idx].get("hash"))

        st, _, raw = self.request("GET", "/api/games/oot-switch2/stages/06", cookie=cookie_a)
        self.assertEqual(st, 200)
        s6 = json.loads(raw)
        self.assertEqual(len(s6["stage"]["checklist"]), 27)
        self.assertEqual(len(s6["stage"]["maps"]), 3)
        for idx, expected_file in enumerate(("stage06-map1.webp", "stage06-map2.webp", "stage06-map3.webp")):
            self.assertEqual(s6["stage"]["maps"][idx]["file"], expected_file)
            self.assertTrue(s6["stage"]["maps"][idx].get("hash"))

        st, _, raw = self.request("GET", "/api/games/oot-switch2/stages/07", cookie=cookie_a)
        self.assertEqual(st, 200)
        s7 = json.loads(raw)
        self.assertEqual(len(s7["stage"]["checklist"]), 25)
        self.assertEqual(len(s7["stage"]["maps"]), 3)
        for idx, expected_file in enumerate(("stage07-map1.webp", "stage07-map2.webp", "stage07-map3.webp")):
            self.assertEqual(s7["stage"]["maps"][idx]["file"], expected_file)
            self.assertTrue(s7["stage"]["maps"][idx].get("hash"))

        st, _, raw = self.request("GET", "/api/games/oot-switch2/stages/08", cookie=cookie_a)
        self.assertEqual(st, 200)
        s8 = json.loads(raw)
        self.assertEqual(len(s8["stage"]["checklist"]), 17)
        self.assertEqual(len(s8["stage"]["maps"]), 2)
        for idx, expected_file in enumerate(("stage08-map1.webp", "stage08-map2.webp")):
            self.assertEqual(s8["stage"]["maps"][idx]["file"], expected_file)
            self.assertTrue(s8["stage"]["maps"][idx].get("hash"))

        st, _, raw = self.request("GET", "/api/games/oot-switch2/stages/09", cookie=cookie_a)
        self.assertEqual(st, 200)
        s9 = json.loads(raw)
        self.assertEqual(len(s9["stage"]["checklist"]), 20)
        self.assertEqual(len(s9["stage"]["maps"]), 2)
        for idx, expected_file in enumerate(("stage09-map1.webp", "stage09-map2.webp")):
            self.assertEqual(s9["stage"]["maps"][idx]["file"], expected_file)
            self.assertTrue(s9["stage"]["maps"][idx].get("hash"))

        st, _, raw = self.request("GET", "/api/games/oot-switch2/stages/10", cookie=cookie_a)
        self.assertEqual(st, 200)
        s10 = json.loads(raw)
        self.assertEqual(len(s10["stage"]["checklist"]), 25)
        self.assertEqual(len(s10["stage"]["maps"]), 2)
        for idx, expected_file in enumerate(("stage10-map1.webp", "stage10-map2.webp")):
            self.assertEqual(s10["stage"]["maps"][idx]["file"], expected_file)
            self.assertTrue(s10["stage"]["maps"][idx].get("hash"))

        for sid, expected_count, expected_files in (
            ("11", 26, ("stage11-map1.webp", "stage11-map2.webp")),
            ("12", 16, ("stage12-map1.webp", "stage12-map2.webp")),
            ("13", 14, ("stage13-map1.webp", "stage13-map2.webp")),
            ("14", 15, ("stage14-map1.webp", "stage14-map2.webp")),
            ("15", 9, ("stage15-map1.webp", "stage15-map2.webp")),
            ("16", 8, ("stage16-map1.webp", "stage16-map2.webp")),
            ("17", 6, ("stage17-map1.webp", "stage17-map2.webp")),
        ):
            st, _, raw = self.request("GET", f"/api/games/oot-switch2/stages/{sid}", cookie=cookie_a)
            self.assertEqual(st, 200)
            s_obj = json.loads(raw)
            self.assertEqual(len(s_obj["stage"]["checklist"]), expected_count)
            self.assertEqual(len(s_obj["stage"]["maps"]), len(expected_files))
            for idx, expected_file in enumerate(expected_files):
                self.assertEqual(s_obj["stage"]["maps"][idx]["file"], expected_file)
                self.assertTrue(s_obj["stage"]["maps"][idx].get("hash"))
            if sid == "11":
                self.assertEqual(s_obj["stage"]["maps"][1].get("video"), "stage11-map2.mp4")
                self.assertTrue(s_obj["stage"]["maps"][1].get("videoHash"))
            if sid == "16":
                self.assertEqual(s_obj["stage"]["maps"][1].get("video"), "stage16-map2.mp4")
                self.assertTrue(s_obj["stage"]["maps"][1].get("videoHash"))
            if sid == "17":
                self.assertEqual(s_obj["stage"]["celebrationVideo"]["file"], "stage17-celebrate.mp4")
                self.assertTrue(s_obj["stage"]["celebrationVideo"].get("hash"))

        # Versioned URL gets 1-year private immutable cache + ETag + 304
        ver_url = f"/content/oot-switch2/assets/{s2_map1['file']}?v={s2_map1['hash']}"
        st, headers, raw = self.request("GET", ver_url, cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("image/webp", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        self.assertTrue(headers.get("ETag"))
        self.assertTrue(headers.get("Last-Modified"))
        self.assertEqual(raw[:4], b"RIFF")
        self.assertEqual(raw[8:12], b"WEBP")

        st, _, raw = self.request("GET", ver_url, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        self.assertEqual(raw, b"")

        # Unversioned / stale ?v= never gets immutable cache, still supports ETag 304
        st, headers, _ = self.request("GET", "/content/oot-switch2/assets/stage02-map1.webp?v=stale", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")

        for asset_name in (
            "stage01-map1.webp",
            "stage01-map2.webp",
            "stage02-map2.webp",
            "stage03-map1.webp",
            "stage03-map2.webp",
            "stage04-map1.webp",
            "stage04-map2.webp",
            "stage04-map3.webp",
            "stage05-map1.webp",
            "stage05-map2.webp",
            "stage05-map3.webp",
            "stage06-map1.webp",
            "stage06-map2.webp",
            "stage06-map3.webp",
            "stage07-map1.webp",
            "stage07-map2.webp",
            "stage07-map3.webp",
            "stage08-map1.webp",
            "stage08-map2.webp",
            "stage09-map1.webp",
            "stage09-map2.webp",
            "stage10-map1.webp",
            "stage10-map2.webp",
            "stage11-map1.webp",
            "stage11-map2.webp",
            "stage12-map1.webp",
            "stage12-map2.webp",
            "stage13-map1.webp",
            "stage13-map2.webp",
            "stage14-map1.webp",
            "stage14-map2.webp",
            "stage15-map1.webp",
            "stage15-map2.webp",
            "stage16-map1.webp",
            "stage16-map2.webp",
            "stage17-map1.webp",
            "stage17-map2.webp",
        ):
            st, headers, raw = self.request("GET", f"/content/oot-switch2/assets/{asset_name}", cookie=cookie_a)
            self.assertEqual(st, 200)
            self.assertIn("image/webp", headers.get("Content-Type", ""))
            self.assertEqual(raw[:4], b"RIFF")
            self.assertEqual(raw[8:12], b"WEBP")

        # 6b. Verify Infinity Nikki 3.0 stages, WebP assets, immutable cache & ETag/304
        for sid, expected_count, asset_name in (
            ("v30-01", 14, "v30-01-map1.webp"),
            ("v30-02", 18, "v30-02-map1.webp"),
            ("v30-03", 6, "v30-03-map1.webp"),
        ):
            st, _, raw = self.request("GET", f"/api/games/infinity-nikki/stages/{sid}", cookie=cookie_a)
            self.assertEqual(st, 200)
            sdata = json.loads(raw)["stage"]
            self.assertEqual(len(sdata["checklist"]), expected_count)
            m0 = sdata["maps"][0]
            self.assertEqual(m0["file"], asset_name)
            self.assertTrue(m0.get("hash"))
            vurl = f"/content/infinity-nikki/assets/{asset_name}?v={m0['hash']}"
            st, headers, raw = self.request("GET", vurl, cookie=cookie_a)
            self.assertEqual(st, 200)
            self.assertIn("image/webp", headers.get("Content-Type", ""))
            self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
            self.assertEqual(raw[:4], b"RIFF")
            self.assertEqual(raw[8:12], b"WEBP")
            st, _, raw = self.request("GET", vurl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
            self.assertEqual(st, 304)
            self.assertEqual(raw, b"")

        # 6c. Verify all 12 P5R stages & 32 WebP map assets, immutable cache & ETag/304
        for sid, expected_count, map_count in (
            ("01", 25, 3),
            ("02", 26, 3),
            ("03", 22, 3),
            ("04", 13, 2),
            ("05", 16, 3),
            ("06", 20, 3),
            ("07", 12, 2),
            ("08", 17, 3),
            ("09", 27, 3),
            ("10", 6, 2),
            ("11", 14, 3),
            ("12", 8, 2),
        ):
            expected_files = tuple(f"stage{sid}-map{i}.webp" for i in range(1, map_count + 1))
            st, _, raw = self.request("GET", f"/api/games/p5r/stages/{sid}", cookie=cookie_a)
            self.assertEqual(st, 200)
            p5r_stage = json.loads(raw)["stage"]
            self.assertEqual(len(p5r_stage["checklist"]), expected_count)
            self.assertEqual(len(p5r_stage["maps"]), len(expected_files))
            for idx, expected_file in enumerate(expected_files):
                m = p5r_stage["maps"][idx]
                self.assertEqual(m["file"], expected_file)
                self.assertTrue(m.get("hash"))
                vurl = f"/content/p5r/assets/{expected_file}?v={m['hash']}"
                st, headers, raw = self.request("GET", vurl, cookie=cookie_a)
                self.assertEqual(st, 200)
                self.assertIn("image/webp", headers.get("Content-Type", ""))
                self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
                self.assertEqual(raw[:4], b"RIFF")
                self.assertEqual(raw[8:12], b"WEBP")
                st, _, raw = self.request("GET", vurl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
                self.assertEqual(st, 304)
                self.assertEqual(raw, b"")

        # 6c-bis. Verify P5R & P3R Dossier endpoints, stage floorMaps, and /content/<gid>/media/ caching & traversal guard
        st, _, _ = self.request("GET", "/api/games/p5r/dossier")
        self.assertEqual(st, 401)
        st, _, _ = self.request("GET", "/content/p5r/media/c_joker.webp")
        self.assertEqual(st, 303)
        st, _, _ = self.request("GET", "/api/games/oot-switch2/dossier", cookie=cookie_a)
        self.assertEqual(st, 404)
        self.assertTrue(p5r.get("dossierInfo", {}).get("hash"))
        self.assertEqual(len(p5r["dossierInfo"].get("media", [])), 11)
        p5r_s09_summary = next((s for s in p5r["publishedStages"] if s["id"] == "09"), None)
        self.assertIsNotNone(p5r_s09_summary)
        self.assertEqual(len(p5r_s09_summary.get("floorMaps", [])), 4)
        st, headers, raw = self.request("GET", "/api/games/p5r/dossier", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        p5r_dossier = json.loads(raw)["dossier"]
        self.assertEqual(len(p5r_dossier["socialLinks"]), 23)
        self.assertEqual(len(p5r_dossier["trophies"]), 53)
        self.assertEqual(len(p5r_dossier["characters"]), 11)
        self.assertGreaterEqual(len(p5r_dossier["quizzes"]), 100)
        joker_ch = p5r_dossier["characters"][0]
        self.assertEqual(joker_ch["portrait"], "c_joker.webp")
        self.assertTrue(joker_ch.get("portraitHash"))
        murl = f"/content/p5r/media/c_joker.webp?v={joker_ch['portraitHash']}"
        st, headers, raw = self.request("GET", murl, cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("image/webp", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        st, _, raw = self.request("GET", murl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        st, headers, _ = self.request("GET", "/content/p5r/media/c_joker.webp", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")
        st, headers, _ = self.request("GET", "/content/p5r/media/c_joker.webp?v=wronghash", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")
        st, _, _ = self.request("GET", "/content/p5r/media/..%2Fgame.json", cookie=cookie_a)
        self.assertEqual(st, 404)
        st, _, raw = self.request("GET", "/api/games/p5r/stages/09", cookie=cookie_a)
        s09 = json.loads(raw)["stage"]
        self.assertEqual(len(s09.get("floorMaps", [])), 4)
        self.assertTrue(all(fm.get("hash") for fm in s09["floorMaps"]))

        # Verify P3R Dossier endpoint, 13 portraits + 3 twilight sheets & immutable media cache
        self.assertTrue(p3r.get("dossierInfo", {}).get("hash"))
        self.assertEqual(len(p3r["dossierInfo"].get("media", [])), 16)
        st, headers, raw = self.request("GET", "/api/games/p3r/dossier", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        p3r_dossier = json.loads(raw)["dossier"]
        self.assertEqual(len(p3r_dossier["socialLinks"]), 22)
        self.assertEqual(len(p3r_dossier["trophies"]), 49)
        self.assertEqual(len(p3r_dossier["characters"]), 13)
        self.assertEqual(len(p3r_dossier["quizzes"]), 53)
        self.assertEqual(len(p3r_dossier.get("twilightSheets", [])), 3)
        self.assertTrue(all(ts.get("hash") for ts in p3r_dossier["twilightSheets"]))
        makoto_ch = p3r_dossier["characters"][0]
        self.assertEqual(makoto_ch["portrait"], "c_makoto.webp")
        self.assertTrue(makoto_ch.get("portraitHash"))
        p3r_murl = f"/content/p3r/media/c_makoto.webp?v={makoto_ch['portraitHash']}"
        st, headers, _ = self.request("GET", p3r_murl, cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("image/webp", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        st, _, _ = self.request("GET", p3r_murl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        tf_sheet = p3r_dossier["twilightSheets"][0]
        tf_url = f"/content/p3r/media/{tf_sheet['file']}?v={tf_sheet['hash']}"
        st, headers, _ = self.request("GET", tf_url, cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        st, _, _ = self.request("GET", tf_url, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        st, headers, _ = self.request("GET", f"/content/p3r/media/{tf_sheet['file']}?v=wronghash", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")
        p3r_stage_map = {s["id"]: s for s in p3r.get("publishedStages", [])}
        self.assertEqual(len(p3r_stage_map["01"].get("floorMaps", [])), 2)
        self.assertTrue(all(fm.get("hash") for fm in p3r_stage_map["01"]["floorMaps"]))
        self.assertEqual(len(p3r_stage_map["02"].get("floorMaps", [])), 1)
        self.assertTrue(all(fm.get("hash") for fm in p3r_stage_map["02"]["floorMaps"]))
        st, _, raw = self.request("GET", "/api/games/p3r/stages/01", cookie=cookie_a)
        p3r_s01 = json.loads(raw)["stage"]
        self.assertEqual(len(p3r_s01.get("floorMaps", [])), 2)
        self.assertTrue(all(fm.get("hash") for fm in p3r_s01["floorMaps"]))
        st, _, raw = self.request("GET", "/api/games/p3r/stages/02", cookie=cookie_a)
        p3r_s02 = json.loads(raw)["stage"]
        self.assertEqual(len(p3r_s02.get("floorMaps", [])), 1)
        self.assertTrue(all(fm.get("hash") for fm in p3r_s02["floorMaps"]))

        # 6d. Verify all 12 P3R stages & 25 WebP map assets, calendar metadata, immutable cache & ETag/304
        for sid, expected_count, map_count in (
            ("01", 30, 3),
            ("02", 17, 2),
            ("03", 13, 2),
            ("04", 12, 2),
            ("05", 10, 2),
            ("06", 11, 2),
            ("07", 11, 2),
            ("08", 12, 2),
            ("09", 11, 2),
            ("10", 19, 2),
            ("11", 6, 2),
            ("12", 7, 2),
        ):
            expected_files = tuple(f"stage{sid}-map{i}.webp" for i in range(1, map_count + 1))
            st, _, raw = self.request("GET", f"/api/games/p3r/stages/{sid}", cookie=cookie_a)
            self.assertEqual(st, 200)
            p3r_stage = json.loads(raw)["stage"]
            self.assertEqual(len(p3r_stage["checklist"]), expected_count)
            self.assertIsInstance(p3r_stage.get("calendar"), dict)
            self.assertTrue(p3r_stage["calendar"].get("moonLabel"))
            self.assertEqual(len(p3r_stage["maps"]), len(expected_files))
            for idx, expected_file in enumerate(expected_files):
                m = p3r_stage["maps"][idx]
                self.assertEqual(m["file"], expected_file)
                self.assertTrue(m.get("hash"))
                vurl = f"/content/p3r/assets/{expected_file}?v={m['hash']}"
                st, headers, raw = self.request("GET", vurl, cookie=cookie_a)
                self.assertEqual(st, 200)
                self.assertIn("image/webp", headers.get("Content-Type", ""))
                self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
                self.assertEqual(raw[:4], b"RIFF")
                self.assertEqual(raw[8:12], b"WEBP")
                st, _, raw = self.request("GET", vurl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
                self.assertEqual(st, 304)
                self.assertEqual(raw, b"")

        # Cross-device sync on p3r (including Twilight Fragment companion checkId)
        st, _, raw = self.request(
            "POST",
            "/api/progress/p3r",
            {
                "items": [
                    {"id": "p3r_s1_tf01", "checked": True},
                    {"id": "p3r_s1_sl_fool", "checked": True},
                    {"id": "p3r_s1_block_thebel", "checked": True},
                ],
                "lastStage": "01",
            },
            cookie=cookie_a,
        )
        self.assertEqual(st, 200)
        st, _, raw = self.request("GET", "/api/progress/p3r?since=0", cookie=cookie_b)
        self.assertEqual(st, 200)
        p3r_prog = json.loads(raw)
        self.assertTrue(p3r_prog["changed"])
        self.assertTrue(p3r_prog["checked"].get("p3r_s1_tf01"))
        self.assertTrue(p3r_prog["checked"].get("p3r_s1_sl_fool"))
        self.assertTrue(p3r_prog["checked"].get("p3r_s1_block_thebel"))
        self.assertEqual(p3r_prog["lastStage"], "01")

        # 6e. Verify all 10 ASTRO BOT stages & 20 WebP map assets, galaxyRibbon, immutable cache & ETag/304
        for sid, expected_count in (
            ("01", 21),
            ("02", 19),
            ("03", 18),
            ("04", 18),
            ("05", 17),
            ("06", 7),
            ("07", 7),
            ("08", 9),
            ("09", 12),
            ("10", 8),
        ):
            expected_files = (f"stage{sid}-map1.webp", f"stage{sid}-map2.webp")
            st, _, raw = self.request("GET", f"/api/games/astro-bot/stages/{sid}", cookie=cookie_a)
            self.assertEqual(st, 200)
            ab_stage = json.loads(raw)["stage"]
            self.assertEqual(len(ab_stage["checklist"]), expected_count)
            self.assertIsInstance(ab_stage.get("galaxyRibbon"), dict)
            self.assertTrue(ab_stage["galaxyRibbon"].get("badge"))
            self.assertEqual(len(ab_stage["maps"]), 2)
            for idx, expected_file in enumerate(expected_files):
                m = ab_stage["maps"][idx]
                self.assertEqual(m["file"], expected_file)
                self.assertTrue(m.get("hash"))
                vurl = f"/content/astro-bot/assets/{expected_file}?v={m['hash']}"
                st, headers, raw = self.request("GET", vurl, cookie=cookie_a)
                self.assertEqual(st, 200)
                self.assertIn("image/webp", headers.get("Content-Type", ""))
                self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
                self.assertEqual(raw[:4], b"RIFF")
                self.assertEqual(raw[8:12], b"WEBP")
                st, _, raw = self.request("GET", vurl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
                self.assertEqual(st, 304)
                self.assertEqual(raw, b"")

        # Cross-device sync on astro-bot (including Lost Galaxy warp & platinum companion checkIds)
        # 6d-bis. Verify Astro Bot Dossier endpoint, 4 hub overhead maps, floorMaps & immutable media cache
        st, _, _ = self.request("GET", "/api/games/astro-bot/dossier")
        self.assertEqual(st, 401)
        st, _, _ = self.request("GET", "/content/astro-bot/media/m_hub_jungle.webp")
        self.assertEqual(st, 303)
        self.assertTrue(astro.get("dossierInfo", {}).get("hash"))
        self.assertEqual(len(astro["dossierInfo"].get("media", [])), 4)
        ab_s01_summary = next((s for s in astro["publishedStages"] if s["id"] == "01"), None)
        ab_s08_summary = next((s for s in astro["publishedStages"] if s["id"] == "08"), None)
        self.assertIsNotNone(ab_s01_summary)
        self.assertIsNotNone(ab_s08_summary)
        self.assertEqual(len(ab_s01_summary.get("floorMaps", [])), 1)
        self.assertEqual(len(ab_s08_summary.get("floorMaps", [])), 4)
        st, headers, raw = self.request("GET", "/api/games/astro-bot/dossier", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        ab_dossier = json.loads(raw)["dossier"]
        self.assertEqual(ab_dossier["systems"]["kind"], "astro-bot")
        self.assertEqual(len(ab_dossier["trophies"]), 63)
        self.assertEqual(len(ab_dossier.get("hubMaps", [])), 4)
        self.assertTrue(all(hm.get("hash") for hm in ab_dossier["hubMaps"]))
        hm0 = ab_dossier["hubMaps"][0]
        ab_murl = f"/content/astro-bot/media/{hm0['file']}?v={hm0['hash']}"
        st, headers, raw = self.request("GET", ab_murl, cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("image/webp", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        self.assertEqual(raw[:4], b"RIFF")
        self.assertEqual(raw[8:12], b"WEBP")
        st, _, _ = self.request("GET", ab_murl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        st, headers, _ = self.request("GET", f"/content/astro-bot/media/{hm0['file']}?v=wronghash", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")
        st, _, _ = self.request("GET", "/content/astro-bot/media/..%2Fgame.json", cookie=cookie_a)
        self.assertEqual(st, 404)
        st, _, raw = self.request("GET", "/api/games/astro-bot/stages/08", cookie=cookie_a)
        ab_s08 = json.loads(raw)["stage"]
        self.assertEqual(len(ab_s08.get("floorMaps", [])), 4)
        self.assertTrue(all(fm.get("hash") for fm in ab_s08["floorMaps"]))

        st, _, raw = self.request(
            "POST",
            "/api/progress/astro-bot",
            {
                "items": [
                    {"id": "ab_s1_warp01", "checked": True},
                    {"id": "ab_s1_t_gorilla_all", "checked": True},
                    {"id": "ab_s9_t_platinum", "checked": True},
                ],
                "lastStage": "01",
            },
            cookie=cookie_a,
        )
        self.assertEqual(st, 200)
        st, _, raw = self.request("GET", "/api/progress/astro-bot?since=0", cookie=cookie_b)
        self.assertEqual(st, 200)
        ab_prog = json.loads(raw)
        self.assertTrue(ab_prog["changed"])
        self.assertTrue(ab_prog["checked"].get("ab_s1_warp01"))
        self.assertTrue(ab_prog["checked"].get("ab_s1_t_gorilla_all"))
        self.assertTrue(ab_prog["checked"].get("ab_s9_t_platinum"))
        self.assertEqual(ab_prog["lastStage"], "01")

        # 6e. Verify DQ7R all 10 stages, 12 watercolor maps, dossier (71 tablets / 100 medals / 311 armory / 61 trophies),
        #     6 portraits + 7 puzzle floorMaps & immutable private cache / traversal guard
        for sid, expected_count, map_cnt in (
            ("01", 17, 2),
            ("02", 20, 1),
            ("03", 20, 1),
            ("04", 22, 1),
            ("05", 14, 1),
            ("06", 23, 1),
            ("07", 19, 1),
            ("08", 30, 1),
            ("09", 63, 2),
            ("10", 41, 1),
        ):
            st, _, raw = self.request("GET", f"/api/games/dq7r/stages/{sid}", cookie=cookie_a)
            self.assertEqual(st, 200)
            dq_stage = json.loads(raw)["stage"]
            self.assertEqual(len(dq_stage["checklist"]), expected_count)
            self.assertEqual(len(dq_stage["maps"]), map_cnt)
            for idx in range(map_cnt):
                m = dq_stage["maps"][idx]
                self.assertEqual(m["file"], f"stage{sid}-map{idx + 1}.webp")
                self.assertTrue(m.get("hash"))
                vurl = f"/content/dq7r/assets/{m['file']}?v={m['hash']}"
                st, headers, raw = self.request("GET", vurl, cookie=cookie_a)
                self.assertEqual(st, 200)
                self.assertIn("image/webp", headers.get("Content-Type", ""))
                self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
                st, _, raw304 = self.request("GET", vurl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
                self.assertEqual(st, 304)
                self.assertEqual(raw304, b"")

        st, _, _ = self.request("GET", "/api/games/dq7r/dossier")
        self.assertEqual(st, 401)
        st, _, _ = self.request("GET", "/content/dq7r/media/char-hero.webp")
        self.assertEqual(st, 303)
        self.assertTrue(dq7r.get("dossierInfo", {}).get("hash"))
        self.assertEqual(len(dq7r["dossierInfo"].get("media", [])), 13)  # 6 portraits + 7 puzzle floor maps
        dq_s01_summary = next((s for s in dq7r["publishedStages"] if s["id"] == "01"), None)
        self.assertIsNotNone(dq_s01_summary)
        self.assertEqual(len(dq_s01_summary.get("floorMaps", [])), 3)
        st, headers, raw = self.request("GET", "/api/games/dq7r/dossier", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        dq_dossier = json.loads(raw)["dossier"]
        self.assertEqual(dq_dossier["systems"]["kind"], "dq7r")
        self.assertEqual(len(dq_dossier["tablets"]), 71)
        self.assertEqual(len(dq_dossier["medals"]), 96)
        self.assertEqual(sum(m["count"] for m in dq_dossier["medals"]), 100)
        self.assertEqual(len(dq_dossier["armory"]), 311)
        self.assertEqual(len(dq_dossier["characters"]), 6)
        self.assertEqual(len(dq_dossier["twilightSheets"]), 7)
        self.assertEqual(len(dq_dossier["trophies"]), 61)
        ch0 = dq_dossier["characters"][0]
        dq_murl = f"/content/dq7r/media/{ch0['portrait']}?v={ch0['portraitHash']}"
        st, headers, raw = self.request("GET", dq_murl, cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("image/webp", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        st, _, _ = self.request("GET", dq_murl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        st, headers, _ = self.request("GET", f"/content/dq7r/media/{ch0['portrait']}?v=badhash", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")
        st, _, _ = self.request("GET", "/content/dq7r/media/..%2Fgame.json", cookie=cookie_a)
        self.assertEqual(st, 404)
        st, _, raw = self.request(
            "POST",
            "/api/progress/dq7r",
            {
                "items": [
                    {"id": "dq7r_tab_01", "checked": True},
                    {"id": "dq7r_med_068", "checked": True},
                    {"id": "dq7r_t_01", "checked": True},
                ],
                "lastStage": "01",
            },
            cookie=cookie_a,
        )
        self.assertEqual(st, 200)
        st, _, raw = self.request("GET", "/api/progress/dq7r?since=0", cookie=cookie_b)
        self.assertEqual(st, 200)
        dq_prog = json.loads(raw)
        self.assertTrue(dq_prog["checked"].get("dq7r_tab_01"))
        self.assertTrue(dq_prog["checked"].get("dq7r_med_068"))
        self.assertTrue(dq_prog["checked"].get("dq7r_t_01"))

        # 6f. Verify YK3 all 6 stages, 6 route maps, dossier (31 substories / 100 lockers / 62 trophies / 7 media sheets),
        #     floorMaps, immutable private cache & traversal guard
        for sid, expected_count in (
            ("01", 27),
            ("02", 36),
            ("03", 29),
            ("04", 16),
            ("05", 16),
            ("06", 5),
        ):
            st, _, raw = self.request("GET", f"/api/games/yk3/stages/{sid}", cookie=cookie_a)
            self.assertEqual(st, 200)
            yk_stage = json.loads(raw)["stage"]
            self.assertEqual(len(yk_stage["checklist"]), expected_count)
            self.assertEqual(len(yk_stage["maps"]), 1)
            m = yk_stage["maps"][0]
            self.assertEqual(m["file"], f"stage{sid}-map1.webp")
            self.assertTrue(m.get("hash"))
            vurl = f"/content/yk3/assets/{m['file']}?v={m['hash']}"
            st, headers, raw = self.request("GET", vurl, cookie=cookie_a)
            self.assertEqual(st, 200)
            self.assertIn("image/webp", headers.get("Content-Type", ""))
            self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
            st, _, raw304 = self.request("GET", vurl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
            self.assertEqual(st, 304)
            self.assertEqual(raw304, b"")

        st, _, _ = self.request("GET", "/api/games/yk3/dossier")
        self.assertEqual(st, 401)
        st, _, _ = self.request("GET", "/content/yk3/media/map-ryukyu-lockers.webp")
        self.assertEqual(st, 303)
        self.assertTrue(yk3.get("dossierInfo", {}).get("hash"))
        self.assertEqual(len(yk3["dossierInfo"].get("media", [])), 7)
        yk_s01_summary = next((s for s in yk3["publishedStages"] if s["id"] == "01"), None)
        self.assertIsNotNone(yk_s01_summary)
        self.assertEqual(len(yk_s01_summary.get("floorMaps", [])), 2)
        st, headers, raw = self.request("GET", "/api/games/yk3/dossier", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        yk_dossier = json.loads(raw)["dossier"]
        self.assertEqual(yk_dossier["systems"]["kind"], "yk3")
        self.assertEqual(len(yk_dossier["substories"]), 31)
        self.assertEqual(len(yk_dossier["lockers"]), 100)
        self.assertEqual(len(yk_dossier["trophies"]), 62)
        self.assertEqual(len(yk_dossier["twilightSheets"]), 7)
        sh0 = yk_dossier["twilightSheets"][0]
        yk_murl = f"/content/yk3/media/{sh0['file']}?v={sh0['hash']}"
        st, headers, raw = self.request("GET", yk_murl, cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("image/webp", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        st, _, _ = self.request("GET", yk_murl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        st, headers, _ = self.request("GET", f"/content/yk3/media/{sh0['file']}?v=badhash", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")
        st, _, _ = self.request("GET", "/content/yk3/media/..%2Fgame.json", cookie=cookie_a)
        self.assertEqual(st, 404)
        st, _, raw = self.request(
            "POST",
            "/api/progress/yk3",
            {
                "items": [
                    {"id": "yk3_ch_01", "checked": True},
                    {"id": "yk3_sub_01", "checked": True},
                    {"id": "yk3_lk_r_a", "checked": True},
                    {"id": "yk3_t_01", "checked": True},
                ],
                "lastStage": "01",
            },
            cookie=cookie_a,
        )
        self.assertEqual(st, 200)
        st, _, raw = self.request("GET", "/api/progress/yk3?since=0", cookie=cookie_b)
        self.assertEqual(st, 200)
        yk_prog = json.loads(raw)
        self.assertTrue(yk_prog["checked"].get("yk3_ch_01"))
        self.assertTrue(yk_prog["checked"].get("yk3_sub_01"))
        self.assertTrue(yk_prog["checked"].get("yk3_lk_r_a"))
        self.assertTrue(yk_prog["checked"].get("yk3_t_01"))

        # 6g. Verify Nioh 3 all 8 stages, 8 route maps, dossier (14 weapons / 121 skills / 38 myths / 30 regions / 51 trophies / 9 atlases),
        #     floorMaps, immutable private cache & traversal guard
        for sid, expected_count in (
            ("01", 26),
            ("02", 28),
            ("03", 17),
            ("04", 20),
            ("05", 15),
            ("06", 19),
            ("07", 5),
            ("08", 10),
        ):
            st, _, raw = self.request("GET", f"/api/games/nioh3/stages/{sid}", cookie=cookie_a)
            self.assertEqual(st, 200)
            n3_stage = json.loads(raw)["stage"]
            self.assertEqual(len(n3_stage["checklist"]), expected_count)
            self.assertEqual(len(n3_stage["maps"]), 1)
            m = n3_stage["maps"][0]
            self.assertEqual(m["file"], f"stage{sid}-map1.webp")
            self.assertTrue(m.get("hash"))
            vurl = f"/content/nioh3/assets/{m['file']}?v={m['hash']}"
            st, headers, raw = self.request("GET", vurl, cookie=cookie_a)
            self.assertEqual(st, 200)
            self.assertIn("image/webp", headers.get("Content-Type", ""))
            self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
            st, _, raw304 = self.request("GET", vurl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
            self.assertEqual(st, 304)
            self.assertEqual(raw304, b"")

        st, _, _ = self.request("GET", "/api/games/nioh3/dossier")
        self.assertEqual(st, 401)
        st, _, _ = self.request("GET", "/content/nioh3/media/map-sengoku-early.webp")
        self.assertEqual(st, 303)
        self.assertTrue(nioh3.get("dossierInfo", {}).get("hash"))
        self.assertEqual(len(nioh3["dossierInfo"].get("media", [])), 9)
        n3_s01_summary = next((s for s in nioh3["publishedStages"] if s["id"] == "01"), None)
        self.assertIsNotNone(n3_s01_summary)
        self.assertEqual(len(n3_s01_summary.get("floorMaps", [])), 1)
        self.assertTrue(all(fm.get("hash") for fm in n3_s01_summary["floorMaps"]))
        n3_s04_summary = next((s for s in nioh3["publishedStages"] if s["id"] == "04"), None)
        self.assertIsNotNone(n3_s04_summary)
        self.assertEqual(len(n3_s04_summary.get("floorMaps", [])), 2)
        self.assertTrue(all(fm.get("hash") for fm in n3_s04_summary["floorMaps"]))
        st, _, raw = self.request("GET", "/api/games/nioh3/stages/01", cookie=cookie_a)
        n3_s01 = json.loads(raw)["stage"]
        self.assertEqual(len(n3_s01.get("floorMaps", [])), 1)
        self.assertTrue(n3_s01["floorMaps"][0].get("hash"))
        st, headers, raw = self.request("GET", "/api/games/nioh3/dossier", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        n3_dossier = json.loads(raw)["dossier"]
        self.assertEqual(n3_dossier["systems"]["kind"], "nioh3")
        self.assertEqual(len(n3_dossier["weapons"]), 14)
        self.assertEqual(len(n3_dossier["skills"]), 121)
        self.assertEqual(len(n3_dossier["myths"]), 38)
        self.assertEqual(len(n3_dossier["regions"]), 30)
        self.assertEqual(len(n3_dossier["trophies"]), 51)
        self.assertEqual(len(n3_dossier["twilightSheets"]), 9)
        sh0 = n3_dossier["twilightSheets"][0]
        n3_murl = f"/content/nioh3/media/{sh0['file']}?v={sh0['hash']}"
        st, headers, raw = self.request("GET", n3_murl, cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("image/webp", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        st, _, _ = self.request("GET", n3_murl, cookie=cookie_a, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        st, headers, _ = self.request("GET", f"/content/nioh3/media/{sh0['file']}?v=badhash", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")
        st, _, _ = self.request("GET", "/content/nioh3/media/..%2Fgame.json", cookie=cookie_a)
        self.assertEqual(st, 404)
        st, _, raw = self.request(
            "POST",
            "/api/progress/nioh3",
            {
                "items": [
                    {"id": "nioh3_m_01", "checked": True},
                    {"id": "nioh3_myth_01", "checked": True},
                    {"id": "nioh3_r_sg_01", "checked": True},
                    {"id": "nioh3_t_01", "checked": True},
                ],
                "lastStage": "01",
            },
            cookie=cookie_a,
        )
        self.assertEqual(st, 200)
        st, _, raw = self.request("GET", "/api/progress/nioh3?since=0", cookie=cookie_b)
        self.assertEqual(st, 200)
        n3_prog = json.loads(raw)
        self.assertTrue(n3_prog["checked"].get("nioh3_m_01"))
        self.assertTrue(n3_prog["checked"].get("nioh3_myth_01"))
        self.assertTrue(n3_prog["checked"].get("nioh3_r_sg_01"))
        self.assertTrue(n3_prog["checked"].get("nioh3_t_01"))

        # Cross-device sync on infinity-nikki (isolated from oot-switch2)
        st, _, raw = self.request(
            "POST",
            "/api/progress/infinity-nikki",
            {
                "items": [
                    {"id": "in_v30_e01", "checked": True},
                    {"id": "in_v30_g03", "checked": True},
                    {"id": "in_v30_b04", "checked": True},
                ],
                "lastStage": "v30-02",
            },
            cookie=cookie_a,
        )
        self.assertEqual(st, 200)
        st, _, raw = self.request("GET", "/api/progress/infinity-nikki?since=0", cookie=cookie_b)
        self.assertEqual(st, 200)
        nikki_prog = json.loads(raw)
        self.assertTrue(nikki_prog["changed"])
        self.assertTrue(nikki_prog["checked"].get("in_v30_e01"))
        self.assertTrue(nikki_prog["checked"].get("in_v30_g03"))
        self.assertTrue(nikki_prog["checked"].get("in_v30_b04"))
        self.assertEqual(nikki_prog["lastStage"], "v30-02")

        # 7. Device A checks items -> Device B polls and sees them
        st, _, raw = self.request(
            "POST",
            "/api/progress/oot-switch2",
            {
                "items": [
                    {"id": "oot_s1_g1", "checked": True},
                    {"id": "oot_s2_g5", "checked": True},
                    {"id": "oot_s2_i1", "checked": True},
                    {"id": "oot_s3_g8", "checked": True},
                    {"id": "oot_s4_g15", "checked": True},
                    {"id": "oot_s4_i1", "checked": True},
                ],
                "lastStage": "04",
            },
            cookie=cookie_a,
        )
        self.assertEqual(st, 200)
        ts = json.loads(raw)["lastUpdated"]

        # Poll with since=0 on Device B -> changed=True
        st, _, raw = self.request("GET", "/api/progress/oot-switch2?since=0", cookie=cookie_b)
        self.assertEqual(st, 200)
        prog_b = json.loads(raw)
        self.assertTrue(prog_b["changed"])
        self.assertTrue(prog_b["checked"].get("oot_s2_g5"))
        self.assertTrue(prog_b["checked"].get("oot_s2_i1"))
        self.assertTrue(prog_b["checked"].get("oot_s3_g8"))
        self.assertTrue(prog_b["checked"].get("oot_s4_g15"))
        self.assertTrue(prog_b["checked"].get("oot_s4_i1"))
        self.assertEqual(prog_b["lastStage"], "04")

        # Poll with since=ts -> changed=False
        st, _, raw = self.request("GET", f"/api/progress/oot-switch2?since={ts}", cookie=cookie_b)
        self.assertEqual(st, 200)
        self.assertFalse(json.loads(raw)["changed"])

        # 8. Export & Import roundtrip
        st, _, raw = self.request("GET", "/api/export", cookie=cookie_a)
        self.assertEqual(st, 200)
        backup = json.loads(raw)
        st, _, raw = self.request("POST", "/api/import", backup, cookie=cookie_b)
        self.assertEqual(st, 200)
        self.assertGreaterEqual(json.loads(raw)["imported"], 3)


class TestLibrarySyncAndManual(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name)
        self.http_calls: list[tuple[str, str]] = []
        self.ps5_play_duration = "PT48H30M0S"
        self.app = GuideApp(
            root_dir=ROOT,
            data_dir=self.data_dir,
            secure_cookie=False,
            initial_passcode="test-secret-2026",
            http_req=self._mock_http,
            start_library_scheduler=False,
        )
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.app.close()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmpdir.cleanup()

    def _mock_http(self, method, url, headers=None, body=None, timeout=20.0, follow_redirects=True):
        self.http_calls.append((method, url))

        # --- Steam mock endpoints ---
        if "shared.fastly.steamstatic.com/store_item_assets/steam/apps/1245620/header.jpg" in url:
            # Minimal valid JPEG bytes (SOI + SOF0 width=460 + EOI)
            fake_jpg = b"\xff\xd8\xff\xc0\x00\x0b\x08\x00\xd7\x01\xcc\x03\x01\x11\x00\xff\xd9"
            return 200, {"content-type": "image/jpeg"}, (b"" if method == "HEAD" else fake_jpg)
        if "shared.fastly.steamstatic.com/store_item_assets/steam/apps/4115450/header.jpg" in url:
            return 404, {}, b""
        if "shared.akamai.steamstatic.com/store_item_assets/steam/apps/4115450/7f882f889630270d3d3fb93825ac6f55b55e7a6c/header.jpg" in url:
            fake_webp = b"RIFF\x20\x00\x00\x00WEBPVP8 \x14\x00\x00\x00\x00\x00\x00\x00\x00\x00\xcc\x01\xd7\x00\x00\x00\x00\x00"
            return 200, {"content-type": "image/webp"}, (b"" if method == "HEAD" else fake_webp)
        if "store.steampowered.com/api/appdetails" in url and "appids=4115450" in url:
            payload = {
                "4115450": {
                    "success": True,
                    "data": {
                        "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/4115450/7f882f889630270d3d3fb93825ac6f55b55e7a6c/header.jpg?t=1793261976",
                        "short_description": "Dark martial arts action RPG built in Unreal Engine 5.",
                        "developers": ["S-GAME Studio"],
                        "publishers": ["S-GAME"],
                        "release_date": {"date": "2026 年 10 月 28 日"},
                        "genres": [{"description": "动作"}, {"description": "角色扮演"}],
                        "categories": [{"description": "单人"}, {"description": "完全支持控制器"}],
                        "metacritic": {"score": 88, "url": "https://www.metacritic.com/game/phantom-blade-zero/"},
                        "recommendations": {"total": 12500},
                        "screenshots": [
                            {
                                "id": 0,
                                "path_thumbnail": "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/4115450/ss_thumb0.jpg",
                                "path_full": "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/4115450/ss_full0.jpg",
                            }
                        ],
                    },
                }
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "shared.fastly.steamstatic.com/store_item_assets/steam/apps/4115450/ss_" in url:
            fake_jpg = b"\xff\xd8\xff\xc0\x00\x0b\x08\x01\x68\x02\x80\x03\x01\x11\x00\xff\xd9"
            return 200, {"content-type": "image/jpeg"}, fake_jpg
        if "shared.fastly.steamstatic.com/store_item_assets/steam/apps/367520/header.jpg" in url:
            return 404, {}, b""
        if "store.steampowered.com/api/appdetails" in url and "appids=367520" in url:
            return 200, {"content-type": "application/json"}, json.dumps({"367520": {"success": False}}).encode("utf-8")
        if "ISteamUser/ResolveVanityURL" in url:
            payload = {"response": {"success": 1, "steamid": "76561198012345678"}}
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "IPlayerService/GetOwnedGames" in url:
            payload = {
                "response": {
                    "game_count": 2,
                    "games": [
                        {
                            "appid": 1245620,
                            "name": "ELDEN RING",
                            "playtime_forever": 6120,
                            "rtime_last_played": 1766000000,
                        },
                        {
                            "appid": 4115450,
                            "name": "Phantom Blade Zero",
                            "playtime_forever": 1200,
                            "rtime_last_played": 1766100000,
                        },
                        {
                            "appid": 367520,
                            "name": "Hollow Knight",
                            "playtime_forever": 0,
                            "rtime_last_played": 0,
                        },
                    ],
                }
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "IPlayerService/GetRecentlyPlayedGames" in url:
            payload = {"response": {"total_count": 0, "games": []}}
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "ISteamUserStats/GetPlayerAchievements" in url:
            payload = {
                "playerstats": {
                    "success": True,
                    "achievements": [
                        {"apiname": "a1", "achieved": 1, "unlocktime": 1766001000},
                        {"apiname": "a2", "achieved": 1, "unlocktime": 1766002000},
                        {"apiname": "a3", "achieved": 0, "unlocktime": 0},
                        {"apiname": "a4", "achieved": 1, "unlocktime": 1766003000},
                    ],
                }
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "shared.fastly.steamstatic.com/community_assets/images/apps/1245620/icon_a1.jpg" in url:
            fake_jpg = b"\xff\xd8\xff\xc0\x00\x0b\x08\x00\x40\x00\x40\x03\x01\x11\x00\xff\xd9"
            return 200, {"content-type": "image/jpeg"}, fake_jpg
        if "IPlayerService/GetGameAchievements" in url:
            payload = {
                "response": {
                    "achievements": [
                        {"internal_name": "a1", "localized_name": "初入交界地", "localized_desc": "踏上宁姆格福", "icon": "icon_a1.jpg", "hidden": False, "player_percent_unlocked": "82.4"},
                        {"internal_name": "a2", "localized_name": "击败噩兆", "localized_desc": "击败恶兆妖鬼玛尔基特", "icon": "icon_a1.jpg", "hidden": False, "player_percent_unlocked": "61.2"},
                        {"internal_name": "a3", "localized_name": "隐藏结局", "localized_desc": "达成群星时代结局", "icon": "icon_a1.jpg", "hidden": True, "player_percent_unlocked": "4.3"},
                        {"internal_name": "a4", "localized_name": "艾尔登之王", "localized_desc": "修复艾尔登法环", "icon": "icon_a1.jpg", "hidden": False, "player_percent_unlocked": "25.0"},
                    ]
                }
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "ISteamUserStats/GetSchemaForGame" in url:
            payload = {
                "game": {
                    "availableGameStats": {
                        "achievements": [
                            {"name": "a1", "displayName": "初入交界地", "hidden": 0, "description": "踏上宁姆格福"},
                            {"name": "a2", "displayName": "击败噩兆", "hidden": 0, "description": "击败恶兆妖鬼玛尔基特"},
                            {"name": "a3", "displayName": "隐藏结局", "hidden": 1, "description": "达成群星时代结局"},
                            {"name": "a4", "displayName": "艾尔登之王", "hidden": 0, "description": "修复艾尔登法环"},
                        ]
                    }
                }
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "ISteamUserStats/GetGlobalAchievementPercentagesForApp" in url:
            payload = {
                "achievementpercentages": {
                    "achievements": [
                        {"name": "a1", "percent": 82.4},
                        {"name": "a2", "percent": 61.2},
                        {"name": "a3", "percent": 4.3},
                        {"name": "a4", "percent": 25.0},
                    ]
                }
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")

        # --- PSN mock endpoints ---
        if "image.api.playstation.com/vulcan/ap/rnd/astro.png" in url:
            # Verify cover downloader does not advertise image/avif (which causes Sony CDN to send AVIF)
            accept = (headers or {}).get("Accept", "")
            if "image/avif" in accept:
                return 200, {"content-type": "image/avif"}, b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00avifmif1"
            fake_jpg = b"\xff\xd8\xff\xc0\x00\x0b\x08\x00\xd7\x01\xcc\x03\x01\x11\x00\xff\xd9"
            return 200, {"content-type": "image/jpeg"}, fake_jpg
        if "ca.account.sony.com/api/authz/v3/oauth/authorize" in url:
            cookie = (headers or {}).get("Cookie", "")
            if "NPSSO_VALID_64_CHARS" in cookie:
                return (
                    302,
                    {"location": "com.scee.psxandroid.scecompcall://redirect?code=v3.MOCK_CODE&cid=abc"},
                    b"",
                )
            return 302, {"location": "com.scee.psxandroid.scecompcall://redirect?error=login_required"}, b""
        if "ca.account.sony.com/api/authz/v3/oauth/token" in url:
            form_str = (body or b"").decode("utf-8")
            if "grant_type=refresh_token" in form_str:
                payload = {
                    "access_token": "psn_refreshed_access_tok",
                    "expires_in": 3600,
                    "refresh_token": "psn_refresh_tok_v2",
                    "refresh_token_expires_in": 5184000,
                }
                return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
            payload = {
                "access_token": "psn_initial_access_tok",
                "expires_in": 3600,
                "refresh_token": "psn_refresh_tok_v1",
                "refresh_token_expires_in": 5184000,
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "m.np.playstation.com/api/gamelist/v2/users/me/titles" in url:
            payload = {
                "titles": [
                    {
                        "titleId": "PPSA01491_00",
                        "name": "Astro's Playroom",
                        "localizedName": "Astro's Playroom",
                        "category": "ps5_native_game",
                        "playDuration": self.ps5_play_duration,
                        "lastPlayedDateTime": "2026-12-20T10:00:00Z",
                        "imageUrl": "https://image.api.playstation.com/vulcan/ap/rnd/astro.png",
                    },
                    {
                        "titleId": "PPSA04558_00",
                        "name": "Rise of the Ronin™",
                        "localizedName": "Rise of the Ronin™",
                        "category": "ps5_native_game",
                        "playDuration": "PT4H42M0S",
                        "lastPlayedDateTime": "2026-12-18T10:00:00Z",
                        "imageUrl": "https://image.api.playstation.com/vulcan/ap/rnd/astro.png",
                    },
                ],
                "nextOffset": None,
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "m.np.playstation.com/api/trophy/v1/users/me/titles/trophyTitles" in url:
            payload = {
                "titles": [
                    {"npTitleId": "PPSA01491_00", "trophyTitles": [{"npCommunicationId": "NPWR20188_00"}]},
                    {"npTitleId": "PPSA04558_00", "trophyTitles": [{"npCommunicationId": "NPWR25668_00"}]},
                ]
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "m.np.playstation.com/api/trophy/v1/npCommunicationIds/NPWR25668_00/trophyGroups/all/trophies" in url:
            payload = {
                "trophies": [
                    {"trophyId": 0, "trophyType": "platinum", "trophyName": "浪人崛起", "trophyDetail": "获得所有奖杯", "trophyHidden": False, "trophyGroupId": "default", "trophyIconUrl": "https://image.api.playstation.com/vulcan/ap/rnd/astro.png"},
                    {"trophyId": 1, "trophyType": "gold", "trophyName": "幕末英雄", "trophyDetail": "通关全部主线", "trophyHidden": True, "trophyGroupId": "default", "trophyIconUrl": "https://image.api.playstation.com/vulcan/ap/rnd/astro.png"},
                    {"trophyId": 2, "trophyType": "bronze", "trophyName": "初出茅庐", "trophyDetail": "完成序章", "trophyHidden": False, "trophyGroupId": "default", "trophyIconUrl": "https://image.api.playstation.com/vulcan/ap/rnd/astro.png"},
                ]
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "m.np.playstation.com/api/trophy/v1/users/me/npCommunicationIds/NPWR25668_00/trophyGroups/all/trophies" in url:
            payload = {
                "trophies": [
                    {"trophyId": 0, "earned": False, "trophyEarnedRate": "4.8"},
                    {"trophyId": 1, "earned": False, "trophyEarnedRate": "12.3"},
                    {"trophyId": 2, "earned": True, "earnedDateTime": "2026-12-18T11:00:00Z", "trophyEarnedRate": "88.5"},
                ]
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "m.np.playstation.com/api/trophy/v1/npCommunicationIds/NPWR25668_00/trophyGroups" in url:
            payload = {"trophyGroups": [{"trophyGroupId": "default", "trophyGroupName": "浪人崛起"}]}
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
        if "m.np.playstation.com/api/trophy/v1/users/me/trophyTitles" in url:
            payload = {
                "trophyTitles": [
                    {
                        "npCommunicationId": "NPWR20188_00",
                        "trophyTitleName": "ASTRO's PLAYROOM",
                        "trophyTitlePlatform": "PS5",
                        "trophyTitleIconUrl": "https://image.api.playstation.com/trophy/astro.png",
                        "progress": 100,
                        "earnedTrophies": {"platinum": 1, "gold": 2, "silver": 13, "bronze": 30},
                        "definedTrophies": {"platinum": 1, "gold": 2, "silver": 13, "bronze": 30},
                        "lastUpdatedDateTime": "2026-12-20T09:50:00Z",
                    },
                    {
                        "npCommunicationId": "NPWR25668_00",
                        "trophyTitleName": "浪人崛起",
                        "trophyTitlePlatform": "PS5",
                        "trophyTitleIconUrl": "https://image.api.playstation.com/trophy/ronin.png",
                        "progress": 14,
                        "earnedTrophies": {"platinum": 0, "gold": 0, "silver": 0, "bronze": 1},
                        "definedTrophies": {"platinum": 1, "gold": 1, "silver": 0, "bronze": 1},
                        "lastUpdatedDateTime": "2026-12-18T11:00:00Z",
                    },
                    {
                        "npCommunicationId": "NPWR11111_00",
                        "trophyTitleName": "Bloodborne",
                        "trophyTitlePlatform": "PS4",
                        "trophyTitleIconUrl": "https://image.api.playstation.com/trophy/bb.png",
                        "progress": 65,
                        "earnedTrophies": {"platinum": 0, "gold": 3, "silver": 8, "bronze": 14},
                        "definedTrophies": {"platinum": 1, "gold": 6, "silver": 7, "bronze": 20},
                        "lastUpdatedDateTime": "2026-11-01T12:00:00Z",
                    },
                ],
                "nextOffset": None,
            }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")

        # --- Exophase mock endpoints ---
        if "m.exophase.com/nintendo/games/o/oot.png" in url:
            return 404, {}, b""
        if "m.exophase.com/nintendo/games/l/oot.png" in url:
            fake_jpg = b"\xff\xd8\xff\xc0\x00\x0b\x08\x00\xd7\x01\xcc\x03\x01\x11\x00\xff\xd9"
            return 200, {"content-type": "image/jpeg"}, fake_jpg
        if "www.exophase.com/user/patrick_ns/" in url:
            html = "<html><script>window.playerProfileId = 987654;</script></html>"
            return 200, {"content-type": "text/html"}, html.encode("utf-8")
        if "api.exophase.com/public/player/777001/games" in url:
            # Simulates live Exophase API format: omits totalPages, returns 20 items/page + resource_standard cover
            if "page=1" in url:
                games = [
                    {
                        "master_id": 60000 + i,
                        "resource_standard": f"https://m.exophase.com/nintendo/games/m/demo{i}.png",
                        "playtime": "2h 15m",
                        "playtimeUnits": {"hours": 2, "minutes": 15},
                        "lastplayed": 1766000000 + i,
                        "meta": {
                            "title": f"Switch Demo Game {i}",
                            "environment_slug": "nintendo",
                            "platforms": [{"name": "Switch 2", "slug": "switch-2"}],
                        },
                    }
                    for i in range(1, 21)
                ]
                return 200, {"content-type": "application/json"}, json.dumps({"success": True, "games": games}).encode("utf-8")
            if "page=2" in url:
                games = [
                    {
                        "master_id": 60021,
                        "resource_tile": "https://m.exophase.com/nintendo/games/t/demo21.png",
                        "playtimeUnits": {"hours": 5, "minutes": 0},
                        "meta": {
                            "title": "Switch Demo Game 21",
                            "environment_slug": "nintendo",
                            "platforms": [{"name": "Switch", "slug": "switch"}],
                        },
                    }
                ]
                return 200, {"content-type": "application/json"}, json.dumps({"success": True, "games": games}).encode("utf-8")
            return 200, {"content-type": "application/json"}, json.dumps({"success": False, "games": []}).encode("utf-8")
        if "api.exophase.com/public/player/987654/games" in url:
            if "page=2" in url:
                payload = {
                    "totalPages": 2.0,
                    "games": [
                        {
                            "master_id": 55002,
                            "environment": "nintendo",
                            "resource_standard": "https://m.exophase.com/nintendo/games/m/oot.png",
                            "meta": {
                                "title": "The Legend of Zelda: Ocarina of Time",
                                "platforms": [{"name": "Nintendo Switch 2"}],
                            },
                            "playtimeUnits": {"hours": 32, "minutes": 15},
                            "lastplayed": 1766100000,
                        },
                        {
                            "master_id": 99999,
                            "environment": "steam",
                            "meta": {"title": "Should Be Ignored Steam Game"},
                            "playtime": 10,
                        },
                    ],
                }
            else:
                payload = {
                    "totalPages": 2.0,
                    "games": [
                        {
                            "master_id": 55001,
                            "environment": "nintendo",
                            "meta": {
                                "title": "Super Mario Odyssey",
                                "platforms": [{"name": "Nintendo Switch"}],
                                "images": {"m": "https://media.exophase.com/nintendo/smo.jpg"},
                            },
                            "playtime": 25.5,
                            "lastplayed": 1765900000,
                        }
                    ],
                }
            return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")

        # --- PowerPyx WordPress REST API mocks ---
        if "www.powerpyx.com/wp-json/wp/v2/posts" in url:
            if "slug=phantom-blade-zero-trophy-guide-roadmap" in url:
                html_body = (
                    "<h2>Phantom Blade Zero Trophy Roadmap</h2>"
                    "<ul>"
                    "<li>Estimated trophy difficulty: 4/10 on Easy</li>"
                    "<li>Approximate amount of time to platinum: 30-40 hours</li>"
                    "<li>Offline Trophies: 36</li>"
                    "<li>Online Trophies: 0</li>"
                    "<li>Number of missable trophies: 7 - With Heart and Blood, Spectral Blade</li>"
                    "<li>Glitched trophies: 0</li>"
                    "<li>Does difficulty affect trophies?: No</li>"
                    "<li>Minimum Playthroughs: 1</li>"
                    "<li>Free-Roam / Level Select after Story?: Yes before NG+</li>"
                    "</ul>"
                    "<h3>Introduction</h3><p>Welcome to Phantom Blade Zero Trophy Guide.</p>"
                    "<h3>Step 1: Complete the Story</h3><p>Finish all 9 regions and keep manual saves.</p>"
                    "<h2>Phantom Blade Zero Trophy Guide</h2><p>Per trophy list...</p>"
                )
                post = [{
                    "id": 1001,
                    "slug": "phantom-blade-zero-trophy-guide-roadmap",
                    "link": "https://www.powerpyx.com/phantom-blade-zero-trophy-guide-roadmap/",
                    "title": {"rendered": "Phantom Blade Zero Trophy Guide &amp; Roadmap"},
                    "date": "2026-10-30T10:00:00",
                    "content": {"rendered": html_body},
                }]
                return 200, {"content-type": "application/json"}, json.dumps(post).encode("utf-8")
            if "slug=rise-of-the-ronin-trophy-guide-roadmap" in url:
                post = [{
                    "id": 1002,
                    "slug": "rise-of-the-ronin-trophy-guide-roadmap",
                    "link": "https://www.powerpyx.com/rise-of-the-ronin-trophy-guide-roadmap/",
                    "title": {"rendered": "Rise of the Ronin Trophy Guide &amp; Roadmap"},
                    "date": "2024-03-22T10:00:00",
                    "content": {"rendered": "<ul><li>Estimated trophy difficulty: 3/10</li><li>Number of missable trophies: 0</li></ul>"},
                }]
                return 200, {"content-type": "application/json"}, json.dumps(post).encode("utf-8")
            if "search=Phantom+Blade+Zero" in url:
                rel = [{
                    "slug": "phantom-blade-zero-all-side-quests-guide",
                    "link": "https://www.powerpyx.com/phantom-blade-zero-all-side-quests-guide/",
                    "title": {"rendered": "Phantom Blade Zero All Side Quests Guide"},
                }]
                return 200, {"content-type": "application/json"}, json.dumps(rel).encode("utf-8")
            return 200, {"content-type": "application/json"}, b"[]"

        # --- Gemini Interactions API mock for AI auto-matching & AI translation ---
        if "generativelanguage.googleapis.com/v1beta/interactions" in url:
            prompt_text = json.loads((body or b"{}").decode("utf-8")).get("input", "")
            if "zhTitle" in prompt_text:
                loc_items = []
                if "ns:exo:55001" in prompt_text:
                    loc_items.append({"id": "ns:exo:55001", "zhTitle": "超级马力欧 奥德赛", "englishTitle": "Super Mario Odyssey"})
                if "ns:exo:55002" in prompt_text:
                    loc_items.append({"id": "ns:exo:55002", "zhTitle": "塞尔达传说：时之笛", "englishTitle": "The Legend of Zelda: Ocarina of Time"})
                if "ns:exo:77001" in prompt_text:
                    loc_items.append({"id": "ns:exo:77001", "zhTitle": "银河战士 Prime 4：超越", "englishTitle": "Metroid Prime 4: Beyond"})
                resp = {"outputs": [{"type": "text", "text": json.dumps({"items": loc_items}, ensure_ascii=False)}]}
                return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")
            if "PowerPyx" in prompt_text or "storeDescription" in prompt_text:
                tr = {
                    "storeDescription": "虚幻5打造的暗黑武侠动作角色扮演游戏。",
                    "powerpyx": {
                        "overview": {
                            "difficulty": "简单难度 4/10",
                            "timeToPlatinum": "30-40 小时",
                            "missableTrophies": "7 个 - 以心血证道、幽冥之刃",
                            "difficultyAffects": "不影响，任意难度皆可",
                            "freeRoam": "通关后进入新游戏+前可自由探索",
                        },
                        "introduction": "欢迎查看影之刃零白金攻略总览。",
                        "steps": [{"title": "第一步：通关主线流程", "body": "完成全部 9 个区域并保留手动存档。"}],
                        "relatedTitles": ["影之刃零全支线任务攻略"],
                    },
                }
                resp = {"outputs": [{"type": "text", "text": json.dumps(tr, ensure_ascii=False)}]}
                return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")
            matches = []
            if "manual:ns:" in prompt_text:
                m = __import__("re").search(r'"gameId":\s*"(manual:ns:[a-f0-9]+)"', prompt_text)
                if m:
                    matches.append({"gameId": m.group(1), "guideId": "oot-switch2", "reason": "AI识别简称匹配时之笛"})
            # Include a bogus guideId to verify strict server-side validation filters it out
            matches.append({"gameId": "steam:1245620", "guideId": "nonexistent-guide", "reason": "invalid"})
            resp = {"outputs": [{"type": "text", "text": json.dumps({"matches": matches}, ensure_ascii=False)}]}
            return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

        return 404, {}, b""

    def request(self, method: str, path: str, body=None, cookie: str | None = None, extra_headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        if extra_headers:
            headers.update(extra_headers)
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, raw

    def login_cookie(self) -> str:
        st, headers, _ = self.request("POST", "/api/login", {"passcode": "test-secret-2026"})
        self.assertEqual(st, 200)
        return headers["Set-Cookie"].split(";", 1)[0]

    def test_library_auth_sync_manual_and_backup(self) -> None:
        # 1. All new library endpoints enforce private auth gate
        for m, p in (
            ("GET", "/api/library"),
            ("GET", "/api/library/config"),
            ("POST", "/api/library/config"),
            ("POST", "/api/library/sync"),
            ("POST", "/api/library/auto-match"),
            ("POST", "/api/library/localize-titles"),
            ("POST", "/api/library/games"),
            ("PATCH", "/api/library/games/steam:1245620"),
            ("DELETE", "/api/library/games/steam:1245620"),
        ):
            st, headers, _ = self.request(m, p, {} if m in ("POST", "PATCH") else None)
            self.assertEqual(st, 401, f"{m} {p} should require auth")
            self.assertEqual(headers.get("Cache-Control"), "no-store")

        cookie = self.login_cookie()

        # 2. Save Steam, PS5, NS config & verify secrets are strictly masked
        st, _, raw = self.request(
            "POST",
            "/api/library/config",
            {
                "autoSync": {"enabled": True, "intervalHours": 6},
                "steam": {
                    "enabled": True,
                    "autoSync": True,
                    "apiKey": "SECRET_STEAM_KEY_9999AABB",
                    "steamId": "https://steamcommunity.com/id/patrick",
                    "syncAchievements": True,
                    "achievementLimit": 10,
                },
                "ps5": {
                    "enabled": True,
                    "autoSync": True,
                    "npsso": "NPSSO_VALID_64_CHARS_XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX",
                    "includePs4": True,
                },
                "ns": {
                    "enabled": True,
                    "autoSync": False,
                    "exophaseUsername": "https://www.exophase.com/user/patrick_ns/",
                },
            },
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        text_resp = raw.decode("utf-8")
        self.assertNotIn("SECRET_STEAM_KEY_9999AABB", text_resp)
        self.assertNotIn("NPSSO_VALID_64_CHARS", text_resp)
        cfg_data = json.loads(raw)["config"]
        self.assertTrue(cfg_data["steam"]["hasApiKey"])
        self.assertEqual(cfg_data["steam"]["apiKeyMasked"], "SECR...AABB")
        self.assertTrue(cfg_data["ps5"]["hasNpsso"])
        self.assertEqual(cfg_data["ns"]["exophaseUsername"], "patrick_ns")

        # Pre-seed a legacy duplicate ps5:np:NPWR25668_00 with user notes to verify dedup migration on sync
        self.app.library.db.import_games([
            {
                "id": "ps5:np:NPWR25668_00",
                "platform": "ps5",
                "source": "psn",
                "externalId": "NPWR25668_00",
                "title": "浪人崛起",
                "subPlatform": "PS5",
                "ownership": "digital",
                "status": "playing",
                "notes": "老重复条目的备注必须迁移保留",
            }
        ])

        # 3. Run full sync across Steam, PS5, NS (Exophase)
        st, headers, raw = self.request(
            "POST", "/api/library/sync", {"providers": ["steam", "ps5", "ns"]}, cookie=cookie
        )
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        sync_resp = json.loads(raw)
        for p in ("steam", "ps5", "ns"):
            self.assertTrue(sync_resp["results"][p]["ok"], f"{p} sync failed: {sync_resp['results'][p]}")

        snap = sync_resp["snapshot"]
        games_by_id = {g["id"]: g for g in snap["games"]}

        # Verify Steam synced with achievements + resolved SteamID64 + hashed cover auto-repair
        self.assertIn("steam:1245620", games_by_id)
        er = games_by_id["steam:1245620"]
        self.assertEqual(er["playtimeMinutes"], 6120)
        self.assertEqual(er["achievementsEarned"], 3)
        self.assertEqual(er["achievementsTotal"], 4)
        self.assertEqual(er["trophyProgress"], 75)
        self.assertTrue(er["coverProxyUrl"].startswith("/library-covers/steam%3A1245620?v="))
        self.assertEqual(snap["config"]["steam"]["steamId"], "76561198012345678")

        self.assertIn("steam:4115450", games_by_id)
        pbz = games_by_id["steam:4115450"]
        self.assertIn("7f882f889630270d3d3fb93825ac6f55b55e7a6c/header.jpg", pbz["coverUrl"])

        # 3b. Verify /library-covers/ enforces auth, caches locally with immutable + ETag/304
        st, headers, _ = self.request("GET", pbz["coverProxyUrl"])
        self.assertEqual(st, 303)
        self.assertEqual(headers.get("Location"), "/login")

        calls_before_cover = len(self.http_calls)
        st, headers, raw = self.request("GET", pbz["coverProxyUrl"], cookie=cookie)
        self.assertEqual(st, 200)
        self.assertIn("image/webp", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        self.assertTrue(headers.get("ETag"))
        self.assertEqual(raw[:4], b"RIFF")

        # Second request hits local disk cache (zero upstream calls) & honors ETag -> 304
        calls_after_first = len(self.http_calls)
        self.assertGreater(calls_after_first, calls_before_cover)
        st, _, raw = self.request(
            "GET", pbz["coverProxyUrl"], cookie=cookie, extra_headers={"If-None-Match": headers["ETag"]}
        )
        self.assertEqual(st, 304)
        self.assertEqual(raw, b"")
        self.assertEqual(len(self.http_calls), calls_after_first)

        # Stale ?v= never gets immutable cache
        st, headers, _ = self.request("GET", "/library-covers/steam%3A4115450?v=stale", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, no-cache")

        # Missing cover (367520) returns 404 and negative-caches to avoid repeat upstream hits
        hk = games_by_id["steam:367520"]
        st, _, _ = self.request("GET", hk["coverProxyUrl"], cookie=cookie)
        self.assertEqual(st, 404)
        calls_after_miss = len(self.http_calls)
        st, _, _ = self.request("GET", hk["coverProxyUrl"], cookie=cookie)
        self.assertEqual(st, 404)
        self.assertEqual(len(self.http_calls), calls_after_miss)

        # PS5 cover downloads JPEG/WebP (not AVIF) and caches with immutable header
        st, headers, _ = self.request("GET", games_by_id["ps5:PPSA01491_00"]["coverProxyUrl"], cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")

        # Verify PS5 synced with ISO-8601 playtime + merged Platinum trophies + exact npTitleId dedup & Chinese title
        self.assertIn("ps5:PPSA01491_00", games_by_id)
        astro = games_by_id["ps5:PPSA01491_00"]
        self.assertEqual(astro["playtimeMinutes"], 2910)
        self.assertEqual(astro["subPlatform"], "PS5")
        self.assertEqual(astro["trophyProgress"], 100)
        self.assertEqual(astro["trophies"]["platinum"], 1)
        self.assertEqual(astro["status"], "platinum")
        self.assertIn("ps5:PPSA04558_00", games_by_id)
        self.assertNotIn("ps5:np:NPWR25668_00", games_by_id)  # legacy duplicate cleanly merged & deleted!
        ronin = games_by_id["ps5:PPSA04558_00"]
        self.assertEqual(ronin["title"], "浪人崛起")  # preferred Chinese trophyTitleName over English gamelist name!
        self.assertEqual(ronin["playtimeMinutes"], 282)
        self.assertEqual(ronin["notes"], "老重复条目的备注必须迁移保留")
        self.assertIn("ps5:np:NPWR11111_00", games_by_id)
        self.assertTrue(snap["config"]["ps5"]["hasRefreshToken"])

        # 3c. Verify Game Detail API (auth gate, Steam achievements + rarity + cache, PS5 trophies + groups + cache)
        st, _, _ = self.request("GET", "/api/library/games/steam%3A1245620/detail")
        self.assertEqual(st, 401)

        st, headers, raw = self.request("GET", "/api/library/games/steam%3A1245620/detail", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        er_det = json.loads(raw)
        self.assertTrue(er_det["awards"]["supported"])
        self.assertEqual(er_det["awards"]["kind"], "steam")
        self.assertFalse(er_det["awards"]["cached"])
        self.assertEqual(er_det["awards"]["summary"]["earned"], 3)
        self.assertEqual(er_det["awards"]["summary"]["total"], 4)
        self.assertEqual(len(er_det["awards"]["items"]), 4)
        hidden_item = next(x for x in er_det["awards"]["items"] if x["id"] == "a3")
        self.assertTrue(hidden_item["hidden"])
        self.assertEqual(hidden_item["description"], "达成群星时代结局")
        self.assertEqual(hidden_item["rarityPct"], 4.3)
        self.assertTrue(hidden_item["iconProxyUrl"].startswith("/library-award-icons/steam%3A1245620/a3?v="))

        # Verify award icon proxy enforces auth + immutable cache + ETag/304 + disk cache reuse
        st, headers, _ = self.request("GET", hidden_item["iconProxyUrl"])
        self.assertEqual(st, 303)
        st, headers, _ = self.request("GET", hidden_item["iconProxyUrl"], cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        calls_after_icon = len(self.http_calls)
        st, _, raw = self.request(
            "GET", hidden_item["iconProxyUrl"], cookie=cookie, extra_headers={"If-None-Match": headers["ETag"]}
        )
        self.assertEqual(st, 304)
        self.assertEqual(raw, b"")
        self.assertEqual(len(self.http_calls), calls_after_icon)

        # Second call hits SQLite cache (zero extra Steam API calls)
        calls_before_cache = len(self.http_calls)
        st, _, raw = self.request("GET", "/api/library/games/steam%3A1245620/detail", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(raw)["awards"]["cached"])
        self.assertEqual(len(self.http_calls), calls_before_cache)

        # PS5 detail returns trophy definitions, DLC groups, unlock time & global earn rate
        st, _, raw = self.request("GET", "/api/library/games/ps5%3APPSA04558_00/detail", cookie=cookie)
        self.assertEqual(st, 200)
        ps_det = json.loads(raw)
        self.assertEqual(ps_det["awards"]["kind"], "psn")
        self.assertEqual(len(ps_det["awards"]["items"]), 3)
        self.assertEqual(ps_det["awards"]["summary"]["definedTrophies"]["platinum"], 1)
        self.assertEqual(ps_det["awards"]["summary"]["trophies"]["bronze"], 1)
        self.assertEqual(ps_det["awards"]["groups"][0]["name"], "浪人崛起")

        # NS detail gracefully reports unsupported
        st, _, raw = self.request("GET", "/api/library/games/ns%3Aexo%3A55001/detail", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertFalse(json.loads(raw)["awards"]["supported"])

        # Verify NS Exophase synced across 2 float-paginated pages, ignoring non-Nintendo entries
        self.assertIn("ns:exo:55001", games_by_id)
        self.assertIn("ns:exo:55002", games_by_id)
        self.assertNotIn("ns:exo:99999", games_by_id)
        self.assertEqual(games_by_id["ns:exo:55001"]["playtimeMinutes"], 1530)
        self.assertEqual(games_by_id["ns:exo:55001"]["subPlatform"], "Switch")
        self.assertEqual(games_by_id["ns:exo:55002"]["playtimeMinutes"], 1935)
        self.assertEqual(games_by_id["ns:exo:55002"]["subPlatform"], "Switch 2")
        self.assertEqual(
            games_by_id["ns:exo:55002"]["coverUrl"],
            "https://m.exophase.com/nintendo/games/o/oot.png",
        )
        # Verify Exophase /games/o/ 404 automatically falls back to /games/l/ and updates DB coverUrl
        st, headers, _ = self.request("GET", games_by_id["ns:exo:55002"]["coverProxyUrl"], cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(
            self.app.library.db.get_game("ns:exo:55002")["coverUrl"],
            "https://m.exophase.com/nintendo/games/l/oot.png",
        )
        # Local smart auto-match automatically linked Ocarina of Time to oot-switch2!
        self.assertEqual(games_by_id["ns:exo:55002"]["guideId"], "oot-switch2")
        self.assertEqual(snap["config"]["ns"]["exophasePlayerId"], "987654")

        # Verify live Exophase format (omitted totalPages, 20 items/page, resource_standard/resource_tile -> /games/o/)
        exo_no_tp_games, exo_pid = self.app.library.exophase.fetch_games(player_id="777001")
        self.assertEqual(exo_pid, "777001")
        self.assertEqual(len(exo_no_tp_games), 21)
        self.assertEqual(
            exo_no_tp_games[0]["cover_url"], "https://m.exophase.com/nintendo/games/o/demo1.png"
        )
        self.assertEqual(
            exo_no_tp_games[-1]["cover_url"], "https://m.exophase.com/nintendo/games/o/demo21.png"
        )
        self.assertEqual(exo_no_tp_games[-1]["sub_platform"], "Switch")

        # 3d. Verify AI semantic auto-match + secret masking + user manual unlink protection
        st, _, raw = self.request(
            "POST",
            "/api/library/config",
            {
                "aiMatch": {
                    "enabled": True,
                    "autoOnSync": False,
                    "provider": "gemini",
                    "apiKey": "AI_SECRET_GEMINI_KEY_7788",
                    "model": "gemini-3.8-flash",
                }
            },
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        self.assertNotIn("AI_SECRET_GEMINI_KEY_7788", raw.decode("utf-8"))
        self.assertTrue(json.loads(raw)["config"]["aiMatch"]["hasApiKey"])

        # Add an abbreviated title that local rules won't match -> AI matches it cleanly!
        st, _, raw = self.request(
            "POST",
            "/api/library/games",
            {"platform": "ns", "title": "OoT NS2 实体卡"},
            cookie=cookie,
        )
        self.assertEqual(st, 201)
        abbr_game = json.loads(raw)["game"]
        self.assertEqual(abbr_game["guideId"], "")

        # User explicitly unlinks ns:exo:55002 -> auto-match must respect manual unlink!
        st, _, _ = self.request(
            "PATCH", "/api/library/games/ns%3Aexo%3A55002", {"guideId": ""}, cookie=cookie
        )
        self.assertEqual(st, 200)

        st, _, raw = self.request("POST", "/api/library/auto-match", {"useAi": True}, cookie=cookie)
        self.assertEqual(st, 200)
        am_data = json.loads(raw)
        self.assertTrue(am_data["result"]["aiUsed"])
        self.assertEqual(am_data["result"]["aiCount"], 1)
        after_map = {g["id"]: g for g in am_data["snapshot"]["games"]}
        self.assertEqual(after_map[abbr_game["id"]]["guideId"], "oot-switch2")
        self.assertEqual(after_map["ns:exo:55002"]["guideId"], "")  # manual unlink respected!
        self.assertEqual(after_map["steam:1245620"]["guideId"], "")  # invalid AI suggestion ignored!

        # 3d-2. Verify AI Chinese game title localization (preserves altTitle, persists across re-sync, respects manual edits)
        st, _, raw = self.request(
            "POST", "/api/library/localize-titles", {"platform": "ns"}, cookie=cookie
        )
        self.assertEqual(st, 200)
        loc_data = json.loads(raw)
        self.assertEqual(loc_data["result"]["updated"], 2)
        loc_map = {g["id"]: g for g in loc_data["snapshot"]["games"]}
        self.assertEqual(loc_map["ns:exo:55001"]["title"], "超级马力欧 奥德赛")
        self.assertEqual(loc_map["ns:exo:55001"]["altTitle"], "Super Mario Odyssey")
        self.assertTrue(loc_map["ns:exo:55001"]["manualOverrides"].get("ai_title"))
        self.assertEqual(loc_map["ns:exo:55002"]["title"], "塞尔达传说：时之笛")
        self.assertEqual(loc_map["ns:exo:55002"]["altTitle"], "The Legend of Zelda: Ocarina of Time")

        # Re-syncing NS must preserve the AI-localized Chinese title (not revert to English!)
        st, _, raw = self.request("POST", "/api/library/sync", {"providers": ["ns"]}, cookie=cookie)
        self.assertEqual(st, 200)
        resync_map = {g["id"]: g for g in json.loads(raw)["snapshot"]["games"]}
        self.assertEqual(resync_map["ns:exo:55001"]["title"], "超级马力欧 奥德赛")
        self.assertEqual(resync_map["ns:exo:55001"]["altTitle"], "Super Mario Odyssey")

        # Second localize call is a no-op (zero duplicate AI calls)
        calls_before_reloc = len(self.http_calls)
        st, _, raw = self.request(
            "POST", "/api/library/localize-titles", {"platform": "ns"}, cookie=cookie
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["result"]["updated"], 0)
        self.assertEqual(len(self.http_calls), calls_before_reloc)

        # 3e. Verify Dossier (Steam Store + Screenshots WebP/immutable + PowerPyx + AI auto-translation + PS5 altTitle lookup)
        st, _, _ = self.request("GET", "/api/library/games/steam%3A4115450/dossier")
        self.assertEqual(st, 401)

        st, headers, raw = self.request("GET", "/api/library/games/steam%3A4115450/dossier", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        dos = json.loads(raw)["dossier"]
        self.assertTrue(dos["store"]["found"])
        self.assertEqual(dos["store"]["metacriticScore"], 88)
        self.assertEqual(dos["store"]["shortDescription"], "虚幻5打造的暗黑武侠动作角色扮演游戏。")
        self.assertTrue(dos["powerpyx"]["found"])
        self.assertTrue(dos["powerpyx"]["translatedZh"])
        self.assertGreaterEqual(dos["powerpyx"].get("parserVersion", 0), 2)
        self.assertEqual(dos["powerpyx"]["missableCount"], 7)
        self.assertEqual(dos["powerpyx"]["overview"]["difficulty"], "简单难度 4/10")
        self.assertEqual(dos["powerpyx"]["steps"][0]["title"], "第一步：通关主线流程")
        self.assertEqual(dos["powerpyx"]["relatedGuides"][0]["title"], "影之刃零全支线任务攻略")

        # Second dossier call hits SQLite cache (0 extra PowerPyx / Gemini calls)
        calls_before_dos_cache = len(self.http_calls)
        st, _, raw = self.request("GET", "/api/library/games/steam%3A4115450/dossier", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(raw)["dossier"]["cached"])
        self.assertEqual(len(self.http_calls), calls_before_dos_cache)

        # Simulate legacy truncated cache (missing parserVersion inside TTL) -> must auto-refresh
        legacy_dos = {
            "store": dos["store"],
            "powerpyx": {
                "found": True,
                "title": "Legacy Truncated",
                "url": dos["powerpyx"]["url"],
                "overview": {"difficulty": "4/10..."},
                "steps": [],
                "translatedZh": True,
            },
            "translatedZh": True,
        }
        self.app.library.db.save_cached_dossier("steam:4115450", legacy_dos)
        calls_before_stale = len(self.http_calls)
        st, _, raw = self.request("GET", "/api/library/games/steam%3A4115450/dossier", cookie=cookie)
        self.assertEqual(st, 200)
        refreshed = json.loads(raw)["dossier"]
        self.assertFalse(refreshed["cached"])
        self.assertGreaterEqual(refreshed["powerpyx"].get("parserVersion", 0), 2)
        self.assertEqual(refreshed["powerpyx"]["overview"]["difficulty"], "简单难度 4/10")
        self.assertGreater(len(self.http_calls), calls_before_stale)

        # Cached dossier without PowerPyx match stays cached (no unnecessary refetch)
        self.app.library.db.save_cached_dossier(
            "steam:4115450", {"store": dos["store"], "powerpyx": None, "translatedZh": True}
        )
        calls_before_none_cache = len(self.http_calls)
        st, _, raw = self.request("GET", "/api/library/games/steam%3A4115450/dossier", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(raw)["dossier"]["cached"])
        self.assertEqual(len(self.http_calls), calls_before_none_cache)
        # Restore valid PowerPyx cache for cleanliness
        self.app.library.db.save_cached_dossier("steam:4115450", dos)

        # Verify screenshot media proxy enforces auth + immutable cache + 304
        shot_url = dos["store"]["screenshots"][0]["thumbProxyUrl"]
        st, headers, _ = self.request("GET", shot_url)
        self.assertEqual(st, 303)
        st, headers, _ = self.request("GET", shot_url, cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        st, _, raw = self.request("GET", shot_url, cookie=cookie, extra_headers={"If-None-Match": headers["ETag"]})
        self.assertEqual(st, 304)
        self.assertEqual(raw, b"")

        # Verify PS5 Chinese-titled game (浪人崛起) still hits PowerPyx via saved English altTitle (Rise of the Ronin™)
        self.assertEqual(ronin["altTitle"], "Rise of the Ronin™")
        st, _, raw = self.request("GET", "/api/library/games/ps5%3APPSA04558_00/dossier", cookie=cookie)
        self.assertEqual(st, 200)
        ps5_dos = json.loads(raw)["dossier"]
        self.assertTrue(ps5_dos["powerpyx"]["found"])
        self.assertEqual(ps5_dos["powerpyx"]["missableCount"], 0)

        # 4. Manual supplement for PS5 physical disc & NS Switch 2 game linked to guide
        st, _, raw = self.request(
            "POST",
            "/api/library/games",
            {
                "platform": "ps5",
                "subPlatform": "PS5",
                "title": "最终幻想7 重生",
                "ownership": "physical",
                "status": "backlog",
                "playtimeHours": 0,
                "notes": "港版实体盘未拆封",
            },
            cookie=cookie,
        )
        self.assertEqual(st, 201)
        manual_ps5 = json.loads(raw)["game"]
        self.assertEqual(manual_ps5["source"], "manual")
        self.assertEqual(manual_ps5["ownership"], "physical")

        st, _, raw = self.request(
            "POST",
            "/api/library/games",
            {
                "platform": "ns",
                "subPlatform": "Switch 2",
                "title": "塞尔达传说：时之笛 重制版",
                "ownership": "physical",
                "status": "playing",
                "playtimeHours": 12.5,
                "guideId": "oot-switch2",
            },
            cookie=cookie,
        )
        self.assertEqual(st, 201)
        manual_ns = json.loads(raw)["game"]
        self.assertEqual(manual_ns["playtimeMinutes"], 750)
        self.assertEqual(manual_ns["guideId"], "oot-switch2")

        # Invalid guideId rejected
        st, _, _ = self.request(
            "POST",
            "/api/library/games",
            {"platform": "ns", "title": "Bad Guide", "guideId": "nonexistent-guide"},
            cookie=cookie,
        )
        self.assertEqual(st, 400)

        # 5. User edits synced PS5 title, ownership & notes -> re-sync preserves user edits while updating playtime!
        st, _, raw = self.request(
            "PATCH",
            "/api/library/games/ps5%3APPSA01491_00",
            {
                "title": "宇宙机器人无线控制器使用指南",
                "ownership": "physical",
                "status": "completed",
                "guideId": "oot-switch2",
                "notes": "已通关并收集全彩蛋",
            },
            cookie=cookie,
        )
        self.assertEqual(st, 200)

        # Expire access_token to verify refresh_token flow without calling oauth/authorize again
        cfg_raw = self.app.library.config_store.load()
        cfg_raw["ps5"]["access_token_expires_at"] = 1
        self.app.library.config_store.save(cfg_raw)
        self.ps5_play_duration = "PT55H0M0S"
        calls_before = len(self.http_calls)

        st, _, raw = self.request("POST", "/api/library/sync", {"providers": ["ps5"]}, cookie=cookie)
        self.assertEqual(st, 200)
        new_calls = self.http_calls[calls_before:]
        self.assertFalse(any("oauth/authorize" in u for _, u in new_calls))
        self.assertTrue(any("oauth/token" in u for _, u in new_calls))
        self.assertFalse(any("titles/trophyTitles" in u for _, u in new_calls))  # title map cached in SQLite!

        updated_astro = {g["id"]: g for g in json.loads(raw)["snapshot"]["games"]}["ps5:PPSA01491_00"]
        self.assertEqual(updated_astro["playtimeMinutes"], 3300)  # updated from PSN
        self.assertEqual(updated_astro["title"], "宇宙机器人无线控制器使用指南")  # preserved!
        self.assertEqual(updated_astro["ownership"], "physical")  # preserved!
        self.assertEqual(updated_astro["status"], "completed")  # preserved!
        self.assertEqual(updated_astro["guideId"], "oot-switch2")  # preserved!
        self.assertEqual(updated_astro["notes"], "已通关并收集全彩蛋")  # preserved!

        # 6. Exophase JSON paste fallback works cleanly
        paste_json = json.dumps(
            {
                "games": [
                    {
                        "master_id": 77001,
                        "environment": "nintendo",
                        "meta": {"title": "Metroid Prime 4: Beyond", "platforms": ["Nintendo Switch 2"]},
                        "playtime": "14h 30m",
                    }
                ]
            }
        )
        st, _, raw = self.request(
            "POST", "/api/library/import/exophase", {"rawText": paste_json}, cookie=cookie
        )
        self.assertEqual(st, 200)
        imp_snap = json.loads(raw)["snapshot"]
        imp_by_id = {g["id"]: g for g in imp_snap["games"]}
        self.assertIn("ns:exo:77001", imp_by_id)
        self.assertEqual(imp_by_id["ns:exo:77001"]["playtimeMinutes"], 870)
        self.assertEqual(imp_by_id["ns:exo:77001"]["subPlatform"], "Switch 2")

        # 7. Hide synced item & delete manual item
        st, _, raw = self.request("DELETE", "/api/library/games/steam%3A367520", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["action"], "hidden")

        st, _, raw = self.request(
            "DELETE", f"/api/library/games/{manual_ps5['id']}", cookie=cookie
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["action"], "deleted")

        # 8. Scheduler auto-sync respects interval & per-provider auto_sync flags
        due_now = self.app.library.run_due_auto_syncs()
        self.assertEqual(due_now, {})  # just synced, none due yet

        # Backdate sync timestamps -> Steam & PS5 run, NS (auto_sync=False) skipped
        with self.app.library.db._connect() as conn:
            conn.execute("UPDATE library_sync_state SET last_sync_at = 1")
        due_after = self.app.library.run_due_auto_syncs()
        self.assertIn("steam", due_after)
        self.assertIn("ps5", due_after)
        self.assertNotIn("ns", due_after)

        # 9. Export & Import v2 backup roundtrip preserves library games
        st, _, raw = self.request("GET", "/api/export", cookie=cookie)
        self.assertEqual(st, 200)
        backup = json.loads(raw)
        self.assertEqual(backup["version"], 2)
        self.assertGreaterEqual(len(backup["libraryGames"]), 5)

        st, _, raw = self.request("POST", "/api/import", backup, cookie=cookie)
        self.assertEqual(st, 200)
        imp_res = json.loads(raw)
        self.assertGreaterEqual(imp_res["libraryImported"], 5)


class TestPowerPyxRoadmapNoTruncation(unittest.TestCase):
    def test_parse_roadmap_preserves_long_fields_and_all_steps(self) -> None:
        from library_dossier import POWERPYX_PARSER_VERSION, PowerPyxClient

        diff_txt = f"6/10 Easy / 7/10 Normal ({'hard boss mechanics ' * 12}) DIFF_END"
        time_txt = f"200-300+ hours ({'long open world challenges ' * 12}) TIME_END"
        off_txt = f"48 ({'offline campaign collectibles ' * 8}) OFF_END"
        on_txt = f"0 ({'no multiplayer requirement at all ' * 8}) ON_END"
        miss_txt = f"5 - Shadowlord, Battlefield Conqueror, Grand Collector, {'extra missable warning ' * 24} MISS_END"
        glitch_txt = f"0 ({'patched in version 1.04 update ' * 10}) GLITCH_END"
        affects_txt = f"No, Easy works ({'equipment upgrades and healing stock ' * 12}) AFFECTS_END"
        hardest_txt = f"Shadowlord ({'beat every optional raid boss solo ' * 10}) HARDEST_END"
        playthrough_txt = f"1 ({'everything doable on a single save slot ' * 8}) PLAY_END"
        roam_txt = f"Yes, free-roam after story ({'enemy camps cannot be replayed later ' * 16}) ROAM_END"
        ngp_txt = f"No ({'no New Game Plus mode available at launch ' * 6}) NGP_END"
        autopop_txt = f"No ({'no cross-save or trophy autopop between versions ' * 8}) AUTO_END"
        intro_txt = f"Intro start. {'Detailed anti-missable preparation notes. ' * 35}INTRO_END"

        # Put a bulky spacer before the last overview <li> so it sits well past char 7000
        spacer_comment = f"<!-- {'x' * 7500} -->"
        steps_html = []
        expected_steps = []
        for i in range(1, 9):
            s_title = f"Step {i}: {'Explore region and secure every missable challenge ' * 4}TITLE_END_{i}"
            s_body = f"Body {i} start. {'Check belfries, unlock fast travel, and craft gear before advancing. ' * 18}BODY_END_{i}"
            expected_steps.append((s_title, s_body))
            extra_li = "<ul><li>Estimated trophy difficulty: 99/10 TRAP_VALUE</li></ul>" if i == 1 else ""
            steps_html.append(f"<h3>{s_title}</h3><p>{s_body}</p>{extra_li}")

        html_body = (
            "<h2>Crimson Desert Trophy Roadmap</h2>"
            "<ul>"
            f"<li>Estimated trophy difficulty: {diff_txt}</li>"
            f"<li>Approximate amount of time to platinum: {time_txt}</li>"
            f"<li>Offline Trophies: {off_txt}</li>"
            f"<li>Online Trophies: {on_txt}</li>"
            f"<li>Number of missable trophies: {miss_txt}</li>"
            f"<li>Glitched trophies: {glitch_txt}</li>"
            f"<li>Does difficulty affect trophies?: {affects_txt}</li>"
            f"<li>Hardest trophy: {hardest_txt}</li>"
            f"<li>Minimum Playthroughs: {playthrough_txt}</li>"
            f"<li>Free-Roam / Level Select after Story?: {roam_txt}</li>"
            f"<li>New Game+: {ngp_txt}</li>"
            f"{spacer_comment}"
            f"<li>Autopop: {autopop_txt}</li>"
            "</ul>"
            f"<h3>Introduction</h3><p>{intro_txt}</p>"
            + "".join(steps_html)
            + '<h2><span id="guide">Crimson Desert Trophy Guide</span></h2>'
            + "<h3>Step 99: Fake Heading Inside Trophy Guide</h3><p>Should not leak into roadmap.</p>"
        )

        post = {
            "id": 9001,
            "slug": "crimson-desert-trophy-guide-roadmap",
            "link": "https://www.powerpyx.com/crimson-desert-trophy-guide-roadmap/",
            "title": {"rendered": "Crimson Desert Trophy Guide &amp; Roadmap"},
            "date": "2026-04-25T10:00:00",
            "content": {"rendered": html_body},
        }
        parsed = PowerPyxClient.parse_roadmap_post(post)

        self.assertTrue(parsed["found"])
        self.assertEqual(parsed["parserVersion"], POWERPYX_PARSER_VERSION)
        self.assertEqual(parsed["missableCount"], 5)

        ov = parsed["overview"]
        self.assertTrue(ov["difficulty"].endswith("DIFF_END"))
        self.assertNotIn("TRAP_VALUE", ov["difficulty"])
        self.assertTrue(ov["timeToPlatinum"].endswith("TIME_END"))
        self.assertTrue(ov["offlineTrophies"].endswith("OFF_END"))
        self.assertTrue(ov["onlineTrophies"].endswith("ON_END"))
        self.assertTrue(ov["missableTrophies"].endswith("MISS_END"))
        self.assertTrue(ov["glitchedTrophies"].endswith("GLITCH_END"))
        self.assertTrue(ov["difficultyAffects"].endswith("AFFECTS_END"))
        self.assertTrue(ov["hardestTrophy"].endswith("HARDEST_END"))
        self.assertTrue(ov["minPlaythroughs"].endswith("PLAY_END"))
        self.assertTrue(ov["freeRoam"].endswith("ROAM_END"))
        self.assertTrue(ov["newGamePlus"].endswith("NGP_END"))
        self.assertTrue(ov["autopop"].endswith("AUTO_END"))

        self.assertGreater(len(parsed["introduction"]), 900)
        self.assertTrue(parsed["introduction"].endswith("INTRO_END"))

        self.assertEqual(len(parsed["steps"]), 8)
        for idx, (exp_title, exp_body) in enumerate(expected_steps):
            self.assertGreater(len(exp_title), 140)
            self.assertGreater(len(exp_body), 650)
            self.assertEqual(parsed["steps"][idx]["title"], exp_title)
            if idx == 0:
                self.assertIn(exp_body, parsed["steps"][idx]["body"])
            else:
                self.assertEqual(parsed["steps"][idx]["body"], exp_body)

    def test_parse_roadmap_without_h2_cutoff_past_18000_chars(self) -> None:
        from library_dossier import PowerPyxClient

        long_intro = f"{'Very thorough overview paragraph. ' * 600}TAIL_INTRO_END"
        late_step = f"{'Complete final cleanup before credits. ' * 40}LATE_STEP_END"
        html_body = (
            "<ul><li>Estimated trophy difficulty: 5/10</li></ul>"
            f"<h3>Introduction</h3><p>{long_intro}</p>"
            f"<h3>Step 1: Final Cleanup</h3><p>{late_step}</p>"
        )
        self.assertGreater(len(html_body), 18000)

        parsed = PowerPyxClient.parse_roadmap_post(
            {
                "id": 9002,
                "slug": "long-no-h2-trophy-guide-roadmap",
                "link": "https://www.powerpyx.com/long-no-h2-trophy-guide-roadmap/",
                "title": {"rendered": "Long No H2 Trophy Guide &amp; Roadmap"},
                "date": "2026-04-26T10:00:00",
                "content": {"rendered": html_body},
            }
        )
        self.assertTrue(parsed["introduction"].endswith("TAIL_INTRO_END"))
        self.assertEqual(len(parsed["steps"]), 1)
        self.assertTrue(parsed["steps"][0]["body"].endswith("LATE_STEP_END"))

    def test_find_roadmap_keeps_more_than_6_long_related_guides(self) -> None:
        from library_dossier import PowerPyxClient

        seen_urls: list[str] = []

        def fake_http(method, url, headers, body, timeout, verify_tls):
            seen_urls.append(url)
            if "slug=crimson-desert-trophy-guide-roadmap" in url:
                post = [
                    {
                        "id": 9003,
                        "slug": "crimson-desert-trophy-guide-roadmap",
                        "link": "https://www.powerpyx.com/crimson-desert-trophy-guide-roadmap/",
                        "title": {"rendered": "Crimson Desert Trophy Guide &amp; Roadmap"},
                        "date": "2026-04-25T10:00:00",
                        "content": {"rendered": "<ul><li>Estimated trophy difficulty: 6/10</li></ul>"},
                    }
                ]
                return 200, {"content-type": "application/json"}, json.dumps(post).encode("utf-8")
            if "search=" in url:
                rels = [
                    {
                        "slug": f"crimson-desert-guide-{i}",
                        "link": f"https://www.powerpyx.com/crimson-desert-guide-{i}/",
                        "title": {
                            "rendered": f"Crimson Desert Guide {i} {'With Comprehensive Walkthrough Details ' * 5}REL_END_{i}"
                        },
                    }
                    for i in range(1, 16)
                ]
                return 200, {"content-type": "application/json"}, json.dumps(rels).encode("utf-8")
            return 200, {"content-type": "application/json"}, b"[]"

        client = PowerPyxClient(http_req=fake_http)
        res = client.find_roadmap(["Crimson Desert"])
        self.assertIsNotNone(res)
        self.assertTrue(any("per_page=25" in u for u in seen_urls))
        self.assertEqual(len(res["relatedGuides"]), 12)
        for idx, rg in enumerate(res["relatedGuides"], start=1):
            self.assertGreater(len(rg["title"]), 140)
            self.assertTrue(rg["title"].endswith(f"REL_END_{idx}"))

    def test_translate_dossier_preserves_long_roadmap_and_scales_timeout(self) -> None:
        from library_dossier import AITranslator

        captured: dict[str, object] = {}

        def fake_http(method, url, headers, body, timeout, verify_tls):
            payload = json.loads(body.decode("utf-8"))
            captured["timeout"] = timeout
            captured["prompt"] = payload["input"]
            raw_json = payload["input"].split("\n\n", 1)[1]
            src = json.loads(raw_json)
            ppx_src = src["powerpyx"]
            tr = {
                "powerpyx": {
                    "overview": {k: f"译文:{v}" for k, v in ppx_src["overview"].items()},
                    "introduction": f"译文:{ppx_src['introduction']}",
                    "steps": [
                        {"title": f"译文:{s['title']}", "body": f"译文:{s['body']}"}
                        for s in ppx_src["steps"]
                    ],
                    "relatedTitles": [f"译文:{t}" for t in ppx_src["relatedTitles"]],
                }
            }
            resp = {"outputs": [{"type": "text", "text": json.dumps(tr, ensure_ascii=False)}]}
            return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

        long_steps = [
            {"title": f"Step {i}: {'Long English Step Title ' * 6}T{i}", "body": f"{'Detailed step body sentence. ' * 35}B{i}"}
            for i in range(1, 9)
        ]
        long_rels = [
            {"title": f"Related Guide {i} {'Complete Location Checklist ' * 5}R{i}", "url": f"https://www.powerpyx.com/g-{i}/"}
            for i in range(1, 10)
        ]
        dossier = {
            "store": None,
            "powerpyx": {
                "found": True,
                "parserVersion": 2,
                "overview": {
                    "difficulty": f"6/10 {'Many tough bosses with multi-phase fights. ' * 10}D_END",
                    "missableTrophies": f"5 - {'Watch enemy camps carefully before clearing. ' * 12}M_END",
                },
                "introduction": f"{'Intro explanation for platinum trophy run. ' * 30}I_END",
                "steps": long_steps,
                "relatedGuides": long_rels,
                "translatedZh": False,
            },
        }
        translator = AITranslator(http_req=fake_http)
        out, changed = translator.translate_dossier(
            dossier, {"provider": "gemini", "model": "gemini-3.8-flash", "api_key": "fake-key"}
        )
        self.assertTrue(changed)
        self.assertGreater(float(captured["timeout"]), 60.0)
        self.assertIn("不得省略、概括或截断", str(captured["prompt"]))
        self.assertIn("D_END", str(captured["prompt"]))
        self.assertIn("B8", str(captured["prompt"]))
        self.assertTrue(out["powerpyx"]["overview"]["difficulty"].endswith("D_END"))
        self.assertTrue(out["powerpyx"]["overview"]["missableTrophies"].endswith("M_END"))
        self.assertTrue(out["powerpyx"]["introduction"].endswith("I_END"))
        self.assertEqual(len(out["powerpyx"]["steps"]), 8)
        self.assertTrue(out["powerpyx"]["steps"][7]["body"].endswith("B8"))
        self.assertEqual(len(out["powerpyx"]["relatedGuides"]), 9)
        self.assertTrue(out["powerpyx"]["relatedGuides"][8]["title"].endswith("R9"))


class TestGeminiAssistantSuite(unittest.TestCase):
    def setUp(self) -> None:
        import time as _time
        self._time = _time
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name)
        self.calls: list[dict] = []
        self.tts_should_fail = False

        def fake_http(method, url, headers, body, timeout, verify_tls):
            payload = json.loads(body.decode("utf-8"))
            self.calls.append({"url": url, "payload": payload})
            model = str(payload.get("model") or "")
            raw_input = payload.get("input")
            prompt_text = raw_input if isinstance(raw_input, str) else json.dumps(raw_input, ensure_ascii=False)

            if "tts" in model:
                if self.tts_should_fail:
                    return 503, {"content-type": "application/json"}, json.dumps({"error": {"message": "tts down"}}).encode("utf-8")
                import base64 as _b64
                resp = {
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {"type": "audio", "mime_type": "audio/wav", "data": _b64.b64encode(b"RIFFfakewav").decode("ascii")}
                            ],
                        }
                    ]
                }
                return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

            cites = [
                {"type": "url_citation", "url": "https://www.powerpyx.com/demo/", "title": "powerpyx.com", "start_index": 0, "end_index": 5},
                {"type": "url_citation", "url": "javascript:alert(1)", "title": "bad", "start_index": 0, "end_index": 3},
            ]
            if "贴身游戏伴游助手" in prompt_text:
                out = {"answer": "先回传送点向东走。", "suggestedIds": ["p5r_01_01", "fake_nonexistent"]}
            elif "3 级渐进式防剧透提示" in prompt_text:
                out = {"level1": "前期第一章区域", "level2": "在夜晚与特定 NPC 对话", "level3": "最终在秘密房间触发隐藏剧情"}
            elif "补杯体检与剩余路线规划" in prompt_text:
                out = {
                    "summary": "建议优先清易错过。",
                    "estimatedRemainingHours": "6-8 小时",
                    "tags": {
                        "t2": {"categories": ["missable", "bogus"], "note": "第三章前必做"},
                        "fake_id": {"categories": ["online"], "note": "should be dropped"},
                    },
                    "roadmap": [
                        {"phase": "第一阶段", "advice": "先注意防错过", "awardIds": ["t2", "fake_id"]}
                    ],
                }
            elif "准确的解锁方法" in prompt_text or "准确解锁方法" in prompt_text:
                out = {
                    "missable": True,
                    "missableNote": "最终章前完成",
                    "difficulty": "中等",
                    "estimatedTime": "15 分钟",
                    "prerequisites": ["完成序章"],
                    "steps": ["步骤 A", "步骤 B"],
                    "tips": "注意手动存档",
                }
            elif "私人游戏策展人" in prompt_text:
                out = {
                    "headline": "今晚轻松收个尾",
                    "picks": [
                        {"gameId": "ps5:PPSA00001_00", "reason": "进度已到 50%", "nextAction": "继续打 1 个奖杯", "estimatedSession": "40 分钟"},
                        {"gameId": "fake:999", "reason": "幻觉游戏应被过滤", "nextAction": "无", "estimatedSession": "0"},
                    ],
                }
            elif "自然语言筛选要求" in prompt_text:
                out = {"summary": "筛选出 PS5 作品", "gameIds": ["ps5:PPSA00001_00", "fake:888"]}
            elif "游玩战报数据" in prompt_text:
                out = {"title": "稳健收杯月", "comment": "战绩不错！", "topGoals": ["目标1", "目标2"]}
            elif "路线图质检编辑" in prompt_text:
                out = {"score": 92, "summary": "标号清晰完整。", "issues": [{"mapFile": "stage01-map1.webp", "severity": "ok", "summary": "无跳号", "suggestion": "保持"}]}
            elif "长线游戏" in prompt_text:
                out = {"versionLabel": "3.1", "title": "3.1 草稿", "markdown": "兑换码 [[copy:TEST31]] 【待复核】", "checklistDraft": [{"id": "IN_V31_01", "label": "限时活动任务", "area": "主活动"}]}
            else:
                out = {"ok": True}

            resp = {
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {"type": "text", "text": json.dumps(out, ensure_ascii=False), "annotations": cites}
                        ],
                    }
                ]
            }
            return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

        self.app = GuideApp(
            root_dir=ROOT,
            data_dir=self.data_dir,
            secure_cookie=False,
            initial_passcode="test-ai-2026",
            http_req=fake_http,
        )
        # Seed AI config + two PS5 games with underscore IDs to verify prefix isolation
        self.app.library.config_store.save({
            "ai_match": {"enabled": True, "provider": "gemini", "model": "gemini-helium", "api_key": "fake-gemini-key"}
        })
        self.app.library.db.import_games([
            {
                "id": "ps5:PPSA00001_00",
                "platform": "ps5",
                "source": "psn",
                "externalId": "PPSA00001_00",
                "title": "测试大作",
                "altTitle": "Test Opus",
                "status": "playing",
                "playtimeMinutes": 600,
                "achievementsUnlocked": 1,
                "achievementsTotal": 2,
                "lastPlayedAt": int(self._time.time() * 1000) - 86400 * 1000,
            },
            {
                "id": "ps5:PPSA00001A00",
                "platform": "ps5",
                "source": "psn",
                "externalId": "PPSA00001A00",
                "title": "下划线碰撞测试",
                "status": "backlog",
                "playtimeMinutes": 120,
                "achievementsUnlocked": 0,
                "achievementsTotal": 1,
            },
        ])
        now_iso = self._time.strftime("%Y-%m-%dT%H:%M:%SZ", self._time.gmtime())
        self.app.library.db.save_cached_awards(
            "ps5:PPSA00001_00",
            "psn",
            {
                "supported": True,
                "kind": "psn",
                "items": [
                    {"id": "t1", "name": "首胜", "description": "赢得第一场", "earned": True, "earnedAt": now_iso, "rarityPct": 3.2, "type": "silver"},
                    {"id": "t2", "name": "隐藏终章", "origName": "Secret Finale", "description": "触发隐藏结局", "earned": False, "hidden": True, "rarityPct": 8.4, "type": "gold"},
                ],
            },
        )
        self.app.library.db.save_cached_awards(
            "ps5:PPSA00001A00",
            "psn",
            {
                "supported": True,
                "kind": "psn",
                "items": [{"id": "x1", "name": "他库奖杯", "description": "不应串库", "earned": False, "type": "bronze"}],
            },
        )
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.app.close()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmpdir.cleanup()

    def request(self, method: str, path: str, body=None, cookie: str | None = None, extra_headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        if extra_headers:
            headers.update(extra_headers)
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, raw

    def login_cookie(self) -> str:
        st, hdr, _ = self.request("POST", "/api/login", {"passcode": "test-ai-2026"})
        self.assertEqual(st, 200)
        return hdr["Set-Cookie"].split(";", 1)[0]

    def test_all_ai_endpoints_and_static_assets(self) -> None:
        import base64 as _b64
        import re as _re

        # 1. Auth gate on all new AI endpoints
        for m, p in (
            ("GET", "/api/ai/status"),
            ("GET", "/api/ai/awards/cache?gameId=ps5:PPSA00001_00"),
            ("POST", "/api/ai/guide/ask"),
            ("POST", "/api/ai/guide/tts"),
            ("POST", "/api/ai/guide/audit-maps"),
            ("POST", "/api/ai/guide/draft-version"),
            ("POST", "/api/ai/awards/lookup"),
            ("POST", "/api/ai/awards/hint"),
            ("POST", "/api/ai/awards/plan"),
            ("POST", "/api/ai/library/recommend"),
            ("POST", "/api/ai/library/semantic-filter"),
            ("POST", "/api/ai/library/report"),
        ):
            st, hdr, _ = self.request(m, p, {} if m == "POST" else None)
            self.assertEqual(st, 401, f"{m} {p} should require auth")
            self.assertEqual(hdr.get("Cache-Control"), "no-store")

        cookie = self.login_cookie()

        # 2. Index injects hashed ai.css & ai.js with 1-year private immutable caching
        st, _, html_raw = self.request("GET", "/", cookie=cookie)
        self.assertEqual(st, 200)
        html = html_raw.decode("utf-8")
        for asset in ("ai.css", "ai.js"):
            m = _re.search(rf'/static/{_re.escape(asset)}\?v=([a-f0-9]+)', html)
            self.assertIsNotNone(m, f"missing hash for {asset}")
            st_a, hdr_a, _ = self.request("GET", f"/static/{asset}?v={m.group(1)}", cookie=cookie)
            self.assertEqual(st_a, 200)
            self.assertEqual(hdr_a.get("Cache-Control"), "private, max-age=31536000, immutable")

        # 3. Guide Ask (multimodal + real checklist + source sanitizing)
        tiny_png = _b64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode("ascii")
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {
                "gameId": "p5r",
                "stageId": "01",
                "question": "卡关了",
                "images": [{"mimeType": "image/png", "dataB64": tiny_png}],
            },
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        ask_data = json.loads(raw)
        self.assertIn("先回传送点", ask_data["answer"])
        self.assertNotIn("fake_nonexistent", ask_data["suggestedIds"])
        self.assertEqual(len(ask_data["sources"]), 1)
        self.assertEqual(ask_data["sources"][0]["url"], "https://www.powerpyx.com/demo/")

        # Reject oversized image (>3MB decoded)
        big_b64 = _b64.b64encode(b"x" * (3 * 1024 * 1024 + 32)).decode("ascii")
        st_big, _, _ = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "p5r", "stageId": "01", "images": [{"mimeType": "image/png", "dataB64": big_b64}]},
            cookie=cookie,
        )
        self.assertEqual(st_big, 400)

        # 4. TTS succeeds via Gemini, then gracefully falls back when upstream fails
        st, _, raw = self.request("POST", "/api/ai/guide/tts", {"gameId": "p5r", "stageId": "01"}, cookie=cookie)
        self.assertEqual(st, 200)
        tts_ok = json.loads(raw)
        self.assertEqual(tts_ok["mode"], "gemini_tts")
        self.assertEqual(tts_ok["mimeType"], "audio/wav")
        self.assertTrue(tts_ok["audioB64"])

        self.tts_should_fail = True
        st, _, raw = self.request("POST", "/api/ai/guide/tts", {"gameId": "p5r", "stageId": "01"}, cookie=cookie)
        self.assertEqual(st, 200)
        tts_fb = json.loads(raw)
        self.assertEqual(tts_fb["mode"], "browser_tts")
        self.assertTrue(tts_fb["script"])

        # 5. Award lookup + cache hit (no extra API call)
        calls_before = len(self.calls)
        st, _, raw = self.request("POST", "/api/ai/awards/lookup", {"gameId": "ps5:PPSA00001_00", "awardId": "t2"}, cookie=cookie)
        self.assertEqual(st, 200)
        lk1 = json.loads(raw)
        self.assertFalse(lk1["cached"])
        self.assertTrue(lk1["missable"])
        self.assertEqual(len(self.calls), calls_before + 1)
        st, _, raw = self.request("POST", "/api/ai/awards/lookup", {"gameId": "ps5:PPSA00001_00", "awardId": "t2"}, cookie=cookie)
        lk2 = json.loads(raw)
        self.assertTrue(lk2["cached"])
        self.assertEqual(len(self.calls), calls_before + 1)

        # 6. Progressive hidden award hint never leaks level2/3 early
        st, _, raw = self.request("POST", "/api/ai/awards/hint", {"gameId": "ps5:PPSA00001_00", "awardId": "t2", "level": 1}, cookie=cookie)
        self.assertEqual(st, 200)
        h1 = json.loads(raw)
        self.assertIn("level1", h1["hints"])
        self.assertNotIn("level2", h1["hints"])
        self.assertNotIn("level3", h1["hints"])
        self.assertNotIn("隐藏剧情", raw.decode("utf-8"))
        calls_after_h1 = len(self.calls)
        st, _, raw = self.request("POST", "/api/ai/awards/hint", {"gameId": "ps5:PPSA00001_00", "awardId": "t2", "level": 3}, cookie=cookie)
        h3 = json.loads(raw)
        self.assertTrue(h3["cached"])
        self.assertIn("level3", h3["hints"])
        self.assertEqual(len(self.calls), calls_after_h1)

        # 7. Award plan filters hallucinated IDs & invalid categories
        st, _, raw = self.request("POST", "/api/ai/awards/plan", {"gameId": "ps5:PPSA00001_00"}, cookie=cookie)
        self.assertEqual(st, 200)
        pl = json.loads(raw)
        self.assertIn("t2", pl["tags"])
        self.assertNotIn("fake_id", pl["tags"])
        self.assertEqual(pl["tags"]["t2"]["categories"], ["missable"])

        # 8. Cache prefix isolation: PPSA00001_00 must NOT leak into PPSA00001A00
        self.app.ai.cache.set("award_lookup", "ps5:PPSA00001A00:x1", {"awardId": "x1", "steps": ["other"]})
        st, _, raw = self.request("GET", "/api/ai/awards/cache?gameId=ps5:PPSA00001_00", cookie=cookie)
        self.assertEqual(st, 200)
        cc = json.loads(raw)
        self.assertIn("t2", cc["lookups"])
        self.assertNotIn("x1", cc["lookups"])
        self.assertIn("t2", cc["cachedHintIds"])
        self.assertNotIn("x1", cc["cachedHintIds"])

        # 9. Recommend & semantic filter drop hallucinated game IDs
        st, _, raw = self.request("POST", "/api/ai/library/recommend", {"scenario": "quick45"}, cookie=cookie)
        self.assertEqual(st, 200)
        rec = json.loads(raw)
        self.assertEqual([p["gameId"] for p in rec["picks"]], ["ps5:PPSA00001_00"])

        st, _, raw = self.request("POST", "/api/ai/library/semantic-filter", {"query": "PS5 正在玩"}, cookie=cookie)
        self.assertEqual(st, 200)
        sf = json.loads(raw)
        self.assertEqual(sf["gameIds"], ["ps5:PPSA00001_00"])

        # 10. Play report computes exact Python stats
        st, _, raw = self.request("POST", "/api/ai/library/report", {"period": "month"}, cookie=cookie)
        self.assertEqual(st, 200)
        rep = json.loads(raw)
        self.assertEqual(rep["stats"]["totalGames"], 2)
        self.assertEqual(rep["stats"]["totalHours"], 12.0)
        self.assertEqual(rep["stats"]["unlockedCount"], 1)
        self.assertEqual(rep["stats"]["rarestAwards"][0]["rarityPct"], 3.2)
        self.assertEqual(rep["ai"]["title"], "稳健收杯月")

        # 11. Map visual audit & versioned draft
        st, _, raw = self.request("POST", "/api/ai/guide/audit-maps", {"gameId": "p5r", "stageId": "01"}, cookie=cookie)
        self.assertEqual(st, 200)
        aud = json.loads(raw)
        self.assertEqual(aud["score"], 92)
        self.assertTrue(len(aud["mapsChecked"]) >= 1)

        st, _, raw = self.request("POST", "/api/ai/guide/draft-version", {"gameId": "infinity-nikki", "versionHint": "3.1"}, cookie=cookie)
        self.assertEqual(st, 200)
        dr = json.loads(raw)
        self.assertEqual(dr["versionLabel"], "3.1")
        self.assertEqual(dr["checklistDraft"][0]["id"], "in_v31_01")
        self.assertIn("待复核", dr["disclaimer"] + dr["markdown"])

    def test_guide_ask_web_verify_modes_and_fallbacks(self) -> None:
        # 0. Frontend defaults 联网核实 ON
        ai_js_text = (ROOT / "web" / "ai.js").read_text(encoding="utf-8")
        self.assertIn("askUseSearch: true", ai_js_text)

        from gemini_client import GeminiClient

        # 1. Default useSearch=True injects game identity + search prompt + parses google_search_call
        seen_payloads: list[dict] = []

        def grounded_http(method, url, headers, body, timeout, verify_tls):
            payload = json.loads(body.decode("utf-8"))
            seen_payloads.append(payload)
            resp = {
                "steps": [
                    {
                        "type": "google_search_call",
                        "arguments": {"queries": ["Ocarina of Time Switch 2 Kakariko 7 cuccos"]},
                    },
                    {"type": "google_search_result", "call_id": "s1", "result": [{"search_suggestions": "ok"}]},
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(
                                    {"answer": "已核实：第 5 只鸡可先借第 4 只鸡滑翔跳栏。", "suggestedIds": ["oot_s3_i1"]},
                                    ensure_ascii=False,
                                ),
                                "annotations": [
                                    {"type": "url_citation", "url": "https://www.zeldadungeon.net/demo", "title": "Zelda Dungeon"}
                                ],
                            }
                        ],
                    },
                ]
            }
            return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

        self.app.ai.client = GeminiClient(http_req=grounded_http)
        cookie = self.login_cookie()
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "oot-switch2", "stageId": "03", "question": "七只鸡在哪"},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_default = json.loads(raw)
        self.assertTrue(res_default["searchRequested"])
        self.assertTrue(res_default["searchExecuted"])
        self.assertEqual(res_default["searchStatus"], "grounded")
        self.assertEqual(res_default["searchNote"], "")
        self.assertEqual(res_default["searchQueries"], ["Ocarina of Time Switch 2 Kakariko 7 cuccos"])
        self.assertEqual(res_default["sources"][0]["title"], "Zelda Dungeon")
        self.assertEqual(seen_payloads[-1].get("tools"), [{"type": "google_search"}])
        self.assertEqual(
            seen_payloads[-1].get("response_format", {}).get("schema", {}).get("required"),
            ["answer", "suggestedIds"],
        )
        self.assertIn("联网核实模式", str(seen_payloads[-1].get("input") or ""))
        self.assertIn("Switch 2", str(seen_payloads[-1].get("input") or ""))
        self.assertIn("Ocarina of Time", str(seen_payloads[-1].get("input") or ""))

        # 1b. Official aliases include English names even when >4 aliases exist (e.g. p3r)
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "p3r", "stageId": "01", "question": "社群属性"},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        self.assertIn("Persona 3 Reload", str(seen_payloads[-1].get("input") or ""))

        # 1c. Legacy outputs top-level annotations + dict google_search_result URL extraction
        def legacy_outputs_http(method, url, headers, body, timeout, verify_tls):
            resp = {
                "outputs": [
                    {"type": "google_search_call", "arguments": {"queries": ["p3r social stats guide"]}},
                    {"type": "google_search_result", "result": {"url": "https://www.powerpyx.com/p3r-stats/", "title": "PowerPyx"}},
                    {
                        "type": "text",
                        "text": json.dumps({"answer": "legacy outputs 正常解析。", "suggestedIds": []}, ensure_ascii=False),
                        "annotations": [{"source": "https://www.ign.com/wikis/persona-3-reload", "title": "IGN"}],
                    },
                ]
            }
            return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

        self.app.ai.client = GeminiClient(http_req=legacy_outputs_http)
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "p3r", "stageId": "01", "question": "属性怎么刷"},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_legacy = json.loads(raw)
        self.assertEqual(res_legacy["searchStatus"], "grounded")
        self.assertEqual(res_legacy["searchQueries"], ["p3r social stats guide"])
        self.assertEqual(
            [s["url"] for s in res_legacy["sources"]],
            ["https://www.powerpyx.com/p3r-stats/", "https://www.ign.com/wikis/persona-3-reload"],
        )

        # 1d. candidates.groundingMetadata fallback + empty query guard
        def candidates_empty_q_http(method, url, headers, body, timeout, verify_tls):
            resp = {
                "candidates": [
                    {
                        "content": {"parts": [{"text": json.dumps({"answer": "空词不误判。", "suggestedIds": []})}]},
                        "groundingMetadata": {"webSearchQueries": ["", "  "], "groundingChunks": []},
                    }
                ]
            }
            return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

        self.app.ai.client = GeminiClient(http_req=candidates_empty_q_http)
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "oot-switch2", "stageId": "03", "question": "空词测试"},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["searchStatus"], "not_triggered")

        def candidates_grounded_http(method, url, headers, body, timeout, verify_tls):
            resp = {
                "candidates": [
                    {
                        "content": {"parts": [{"text": json.dumps({"answer": "candidates 引用。", "suggestedIds": []})}]},
                        "groundingMetadata": {
                            "webSearchQueries": ["oot cucco locations"],
                            "groundingChunks": [{"web": {"uri": "https://zelda.fandom.com/wiki/Cucco", "title": "Zelda Wiki"}}],
                        },
                    }
                ]
            }
            return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

        self.app.ai.client = GeminiClient(http_req=candidates_grounded_http)
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "oot-switch2", "stageId": "03", "question": "candidates 命中"},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_cand = json.loads(raw)
        self.assertEqual(res_cand["searchStatus"], "grounded")
        self.assertEqual(res_cand["searchQueries"], ["oot cucco locations"])
        self.assertEqual(res_cand["sources"][0]["url"], "https://zelda.fandom.com/wiki/Cucco")

        # Restore grounded_http for remaining assertions
        self.app.ai.client = GeminiClient(http_req=grounded_http)

        # 2. Explicit useSearch=False omits tools and marks searchStatus="off"
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "oot-switch2", "stageId": "03", "question": "七只鸡在哪", "useSearch": False},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_off = json.loads(raw)
        self.assertFalse(res_off["searchRequested"])
        self.assertFalse(res_off["searchExecuted"])
        self.assertEqual(res_off["searchStatus"], "off")
        self.assertEqual(res_off["searchQueries"], [])
        self.assertNotIn("tools", seen_payloads[-1])
        self.assertNotIn("联网核实模式", str(seen_payloads[-1].get("input") or ""))

        # 3. Model skips google_search -> searchStatus="not_triggered" with honest note
        def no_search_http(method, url, headers, body, timeout, verify_tls):
            resp = {
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {"type": "text", "text": json.dumps({"answer": "仅复述结果。", "suggestedIds": []}, ensure_ascii=False)}
                        ],
                    }
                ]
            }
            return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

        self.app.ai.client = GeminiClient(http_req=no_search_http)
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "oot-switch2", "stageId": "03", "question": "七只鸡在哪", "useSearch": True},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_not_trig = json.loads(raw)
        self.assertTrue(res_not_trig["searchRequested"])
        self.assertFalse(res_not_trig["searchExecuted"])
        self.assertEqual(res_not_trig["searchStatus"], "not_triggered")
        self.assertTrue(res_not_trig["searchNote"])

        # 4. Relay rejects response_format only -> preserves tools & stays grounded;
        #    Relay rejects tools -> marks searchStatus="relay_fallback"
        self.app.library.config_store.save({
            "ai_match": {
                "enabled": True,
                "provider": "gemini",
                "model": "gemini-helium",
                "api_key": "fake-gemini-key",
                "base_url": "https://relay.example.com",
            }
        })

        def reject_rf_only(method, url, headers, body, timeout, verify_tls):
            payload = json.loads(body.decode("utf-8"))
            if "response_format" in payload:
                return 400, {"content-type": "application/json"}, json.dumps({"error": {"message": "no response_format"}}).encode("utf-8")
            return grounded_http(method, url, headers, body, timeout, verify_tls)

        self.app.ai.client = GeminiClient(http_req=reject_rf_only)
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "oot-switch2", "stageId": "03", "question": "七只鸡在哪", "useSearch": True},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_rf_fb = json.loads(raw)
        self.assertEqual(res_rf_fb["searchStatus"], "grounded")
        self.assertTrue(res_rf_fb["searchExecuted"])

        def reject_tools_http(method, url, headers, body, timeout, verify_tls):
            payload = json.loads(body.decode("utf-8"))
            if "tools" in payload:
                return 400, {"content-type": "application/json"}, json.dumps({"error": {"message": "tools unsupported"}}).encode("utf-8")
            return no_search_http(method, url, headers, body, timeout, verify_tls)

        self.app.ai.client = GeminiClient(http_req=reject_tools_http)
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "oot-switch2", "stageId": "03", "question": "七只鸡在哪", "useSearch": True},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_relay_fb = json.loads(raw)
        self.assertFalse(res_relay_fb["searchExecuted"])
        self.assertEqual(res_relay_fb["searchStatus"], "relay_fallback")
        self.assertIn("中转", res_relay_fb["searchNote"])

        # 4b. Relay rejects BOTH tools and response_format -> recovers on final no_both retry
        def reject_both_http(method, url, headers, body, timeout, verify_tls):
            payload = json.loads(body.decode("utf-8"))
            if "tools" in payload or "response_format" in payload:
                return 400, {"content-type": "application/json"}, json.dumps({"error": {"message": "strict relay"}}).encode("utf-8")
            return no_search_http(method, url, headers, body, timeout, verify_tls)

        self.app.ai.client = GeminiClient(http_req=reject_both_http)
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "oot-switch2", "stageId": "03", "question": "七只鸡在哪", "useSearch": True},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_both_fb = json.loads(raw)
        self.assertFalse(res_both_fb["searchExecuted"])
        self.assertEqual(res_both_fb["searchStatus"], "relay_fallback")

        # 4c. Official endpoint (empty base_url) never silently drops google_search on 400
        self.app.library.config_store.save({
            "ai_match": {"enabled": True, "provider": "gemini", "model": "gemini-helium", "api_key": "fake-gemini-key", "base_url": ""}
        })
        self.app.ai.client = GeminiClient(http_req=reject_tools_http)
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "oot-switch2", "stageId": "03", "question": "七只鸡在哪", "useSearch": True},
            cookie=cookie,
        )
        self.assertEqual(st, 400)
        self.assertIn("tools unsupported", json.loads(raw)["error"])

        # 5. OpenAI-compatible provider -> marks searchStatus="provider_unsupported"
        self.app.library.config_store.save({
            "ai_match": {"enabled": True, "provider": "openai", "model": "gpt-4o-mini", "api_key": "fake-openai-key"}
        })

        def openai_http(method, url, headers, body, timeout, verify_tls):
            resp = {"choices": [{"message": {"content": json.dumps({"answer": "OpenAI 作答", "suggestedIds": []})}}]}
            return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

        self.app.ai.client = GeminiClient(http_req=openai_http)
        st, _, raw = self.request(
            "POST",
            "/api/ai/guide/ask",
            {"gameId": "oot-switch2", "stageId": "03", "question": "七只鸡在哪", "useSearch": True},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_openai = json.loads(raw)
        self.assertFalse(res_openai["searchExecuted"])
        self.assertEqual(res_openai["searchStatus"], "provider_unsupported")
        self.assertIn("OpenAI", res_openai["searchNote"])


class MobileOfflineStatusTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.app = GuideApp(
            root_dir=ROOT,
            data_dir=root / "data",
            secure_cookie=False,
            initial_passcode="offline-pass-1234",
        )
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.app.close()
        self.server.shutdown()
        self.server.server_close()
        self.tmpdir.cleanup()

    def request(self, method: str, path: str, body=None, cookie: str | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, raw

    def _login(self) -> str:
        st, headers, _ = self.request("POST", "/api/login", {"passcode": "offline-pass-1234"})
        self.assertEqual(st, 200)
        return headers["Set-Cookie"].split(";", 1)[0]

    def test_mobile_offline_state_lifecycle_and_validation(self) -> None:
        # Unauthenticated request rejected
        st, _, _ = self.request(
            "POST",
            "/api/offline/mobile-status",
            {"deviceId": "m_device_alpha1", "hasPack": True, "gameIds": ["oot-switch2"]},
        )
        self.assertEqual(st, 401)

        cookie = self._login()

        # Default bootstrap reports no mobile offline pack downloaded
        st, _, raw = self.request("GET", "/api/bootstrap", cookie=cookie)
        self.assertEqual(st, 200)
        boot = json.loads(raw)
        self.assertEqual(boot["mobileOffline"]["hasDownloaded"], False)
        self.assertEqual(boot["mobileOffline"]["deviceCount"], 0)
        self.assertEqual(boot["mobileOffline"]["gameIds"], [])

        # Input validation
        for bad in (
            {"deviceId": "short", "hasPack": True, "gameIds": ["oot-switch2"]},
            {"deviceId": "m_device_alpha1", "hasPack": "yes", "gameIds": ["oot-switch2"]},
            {"deviceId": "m_device_alpha1", "hasPack": True, "gameIds": []},
            {"deviceId": "m_device_alpha1", "hasPack": True, "gameIds": ["nonexistent-game"]},
        ):
            st, _, _ = self.request("POST", "/api/offline/mobile-status", bad, cookie=cookie)
            self.assertEqual(st, 400)

        # Device A downloads oot-switch2
        st, _, raw = self.request(
            "POST",
            "/api/offline/mobile-status",
            {"deviceId": "m_device_alpha1", "hasPack": True, "gameIds": ["oot-switch2", "unknown-ignored"]},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_a = json.loads(raw)
        self.assertTrue(res_a["ok"])
        self.assertEqual(res_a["mobileOffline"]["hasDownloaded"], True)
        self.assertEqual(res_a["mobileOffline"]["deviceCount"], 1)
        self.assertEqual(res_a["mobileOffline"]["gameIds"], ["oot-switch2"])

        # Device B downloads p5r
        st, _, raw = self.request(
            "POST",
            "/api/offline/mobile-status",
            {"deviceId": "m_device_bravo2", "hasPack": True, "gameIds": ["p5r"]},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        res_b = json.loads(raw)
        self.assertEqual(res_b["mobileOffline"]["deviceCount"], 2)
        self.assertEqual(res_b["mobileOffline"]["gameIds"], ["oot-switch2", "p5r"])

        # Bootstrap reflects aggregated mobile offline state
        st, _, raw = self.request("GET", "/api/bootstrap", cookie=cookie)
        self.assertEqual(st, 200)
        boot2 = json.loads(raw)
        self.assertTrue(boot2["mobileOffline"]["hasDownloaded"])
        self.assertEqual(boot2["mobileOffline"]["deviceCount"], 2)
        self.assertEqual(boot2["mobileOffline"]["gameIds"], ["oot-switch2", "p5r"])

        # Progress export must remain unaffected by mobile_offline_state metadata
        st, _, raw = self.request("GET", "/api/export", cookie=cookie)
        self.assertEqual(st, 200)
        exported = json.loads(raw)
        self.assertNotIn("mobile_offline_state", exported.get("games", {}))

        # Clearing Device A keeps Device B intact
        st, _, raw = self.request(
            "POST",
            "/api/offline/mobile-status",
            {"deviceId": "m_device_alpha1", "hasPack": False, "gameIds": []},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        after_a = json.loads(raw)["mobileOffline"]
        self.assertTrue(after_a["hasDownloaded"])
        self.assertEqual(after_a["deviceCount"], 1)
        self.assertEqual(after_a["gameIds"], ["p5r"])

        # Clearing Device B drops hasDownloaded back to False
        st, _, raw = self.request(
            "POST",
            "/api/offline/mobile-status",
            {"deviceId": "m_device_bravo2", "hasPack": False, "gameIds": []},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        after_b = json.loads(raw)["mobileOffline"]
        self.assertFalse(after_b["hasDownloaded"])
        self.assertEqual(after_b["deviceCount"], 0)
        self.assertEqual(after_b["gameIds"], [])

        # Clearing an unknown device is a no-op (no unnecessary write)
        st, _, raw = self.request(
            "POST",
            "/api/offline/mobile-status",
            {"deviceId": "m_device_missing", "hasPack": False, "gameIds": []},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        self.assertFalse(json.loads(raw)["mobileOffline"]["hasDownloaded"])

        # Reject oversized gameIds lists (>200)
        st, _, _ = self.request(
            "POST",
            "/api/offline/mobile-status",
            {"deviceId": "m_device_alpha1", "hasPack": True, "gameIds": ["oot-switch2"] * 201},
            cookie=cookie,
        )
        self.assertEqual(st, 400)

        # Corrupted user_meta JSON fails closed and self-heals on next update
        with self.app.db._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_meta (meta_key, meta_value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(meta_key) DO UPDATE SET meta_value = excluded.meta_value, updated_at = excluded.updated_at
                """,
                ("mobile_offline_state", "{not-json", 1),
            )
        st, _, raw = self.request("GET", "/api/bootstrap", cookie=cookie)
        self.assertEqual(st, 200)
        corrupted = json.loads(raw)["mobileOffline"]
        self.assertFalse(corrupted["hasDownloaded"])
        self.assertEqual(corrupted["deviceCount"], 0)

        # Cap device registry at 16 most recent entries
        for i in range(18):
            st, _, raw = self.request(
                "POST",
                "/api/offline/mobile-status",
                {"deviceId": f"m_device_cap_{i:02d}", "hasPack": True, "gameIds": ["oot-switch2"]},
                cookie=cookie,
            )
            self.assertEqual(st, 200)
        capped = json.loads(raw)["mobileOffline"]
        self.assertTrue(capped["hasDownloaded"])
        self.assertEqual(capped["deviceCount"], 16)


class TestPSPlusCatalog(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name) / "data"
        self.http_calls: list[tuple[str, str]] = []
        self.fail_upstream = False
        self.fail_categories: set[str] = set()

        # Minimal valid 1x1 PNG for cover proxy tests
        self.sample_png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00"
            b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
        )

        def mock_http(method, url, headers=None, body=None, timeout=20.0, follow_redirects=True):
            self.http_calls.append((method, url))
            if self.fail_upstream and "bin/imagic/gameslist" in url:
                return 503, {"content-type": "text/plain"}, b"Service Unavailable"

            if "bin/imagic/gameslist" in url:
                import urllib.parse as _urlparse
                qs = _urlparse.parse_qs(_urlparse.urlparse(url).query)
                loc = (qs.get("locale") or ["zh-hans-hk"])[0]
                cat = (qs.get("categoryList") or [""])[0]
                if cat in self.fail_categories:
                    return 503, {"content-type": "text/plain"}, b"Category Unavailable"
                if cat == "plus-monthly-games-list":
                    payload = [
                        {
                            "letter": "D",
                            "games": [
                                {
                                    "conceptId": 217012,
                                    "name": "七龙珠 异战2" if loc == "zh-hans-hk" else "DRAGON BALL XENOVERSE 2",
                                    "nameEn": "DRAGON BALL XENOVERSE 2",
                                    "conceptUrl": f"https://store.playstation.com/{loc}/concept/217012",
                                    "imageUrl": "https://image.api.playstation.com/vulcan/ap/rnd/mock-dbxv2.png",
                                    "genre": ["FIGHTING", "ACTION"],
                                    "device": ["PS4", "PS5"],
                                    "releaseDate": "2024-05-22T16:00:00Z",
                                    "productId": "HP0700-PPSA08585_00-DRAGONBALLXV2002",
                                },
                                {
                                    "conceptId": 231096,
                                    "name": "Hello Neighbor",
                                    "nameEn": "Hello Neighbor",
                                    "conceptUrl": f"https://store.playstation.com/{loc}/concept/231096",
                                    "imageUrl": "https://image.api.playstation.com/vulcan/ap/rnd/mock-hn.png",
                                    "genre": ["HORROR", "PUZZLE"],
                                    "device": ["PS5"],
                                    "releaseDate": "2026-03-26T16:00:00Z",
                                    "productId": "EP0096-PPSA35154_00-HNREMASTERED0000",
                                },
                            ],
                        }
                    ]
                elif cat == "plus-games-list":
                    payload = [
                        {
                            "letter": "P",
                            "games": [
                                {
                                    "conceptId": 10003143,
                                    "name": "纪元1800",
                                    "nameEn": "Anno 1800",
                                    "conceptUrl": f"https://store.playstation.com/{loc}/concept/10003143",
                                    "imageUrl": "https://image.api.playstation.com/vulcan/ap/rnd/mock-anno.png",
                                    "genre": ["STRATEGY", "SIMULATION"],
                                    "device": ["PS5"],
                                    "releaseDate": "2023-03-16T00:00:00Z",
                                    "productId": "UP0001-PPSA05555_00-ANNO180000000000",
                                },
                                {
                                    "conceptId": 10004499,
                                    "name": "女神异闻录5 皇家版",
                                    "nameEn": "Persona 5 Royal",
                                    "conceptUrl": f"https://store.playstation.com/{loc}/concept/10004499",
                                    "imageUrl": "https://image.api.playstation.com/vulcan/ap/rnd/mock-p5r.png",
                                    "genre": ["ROLE_PLAYING_GAMES"],
                                    "device": ["PS5", "PS4"],
                                    "releaseDate": "2022-10-21T00:00:00Z",
                                    "productId": "HP0177-PPSA05109_00-P5R0000000000000",
                                },
                            ],
                        }
                    ]
                elif cat == "plus-classics-list":
                    payload = [
                        {
                            "letter": "A",
                            "games": [
                                {
                                    "conceptId": 10011762,
                                    "name": "Alone in the Dark 2",
                                    "nameEn": "Alone in the Dark 2 (1996)",
                                    "conceptUrl": f"https://store.playstation.com/{loc}/concept/10011762",
                                    "imageUrl": "https://image.api.playstation.com/vulcan/ap/rnd/mock-aitd2.png",
                                    "genre": ["ACTION"],
                                    "device": ["PS4", "PS5"],
                                    "releaseDate": "2024-11-19T00:00:00Z",
                                    "productId": "UP0002-CUSA49999_00-AITD2CLASSIC0000",
                                }
                            ],
                        }
                    ]
                elif cat == "ubisoft-classics-list":
                    # Deliberately shares conceptId 10003143 with plus-games-list to verify deduplication & tier merge
                    payload = [
                        {
                            "letter": "A",
                            "games": [
                                {
                                    "conceptId": 10003143,
                                    "name": "纪元1800",
                                    "nameEn": "Anno 1800",
                                    "conceptUrl": f"https://store.playstation.com/{loc}/concept/10003143",
                                    "imageUrl": "https://image.api.playstation.com/vulcan/ap/rnd/mock-anno.png",
                                    "genre": ["STRATEGY", "SIMULATION", "UNIQUE"],
                                    "device": ["PS5"],
                                    "releaseDate": "2023-03-16T00:00:00Z",
                                    "productId": "UP0001-PPSA05555_00-ANNO180000000000",
                                }
                            ],
                        }
                    ]
                else:
                    payload = []
                return 200, {"content-type": "application/json"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")

            if url.startswith("https://image.api.playstation.com/"):
                return 200, {"content-type": "image/png"}, self.sample_png

            if url.endswith("/data/added.json"):
                return 200, {"content-type": "application/json"}, json.dumps(
                    {
                        "d": {
                            "anno-1800": "2024-06-18",
                            "alone-in-the-dark-2-1996": "2025-04-10",
                        },
                        "titles": {
                            "anno-1800": "Anno 1800",
                            "alone-in-the-dark-2-1996": "Alone in the Dark 2 (1996)",
                        },
                    }
                ).encode("utf-8")

            if url.endswith("/data/games.json"):
                return 200, {"content-type": "application/json"}, json.dumps(
                    [
                        {"id": "anno-1800", "t": "Anno 1800", "u": "https://store.playstation.com/en-ca/concept/10003143"},
                        {"id": "alone-in-the-dark-2-1996", "t": "Alone in the Dark 2 (1996)", "u": "https://store.playstation.com/en-ca/concept/10011762"},
                    ]
                ).encode("utf-8")

            if "docs.google.com/spreadsheets/" in url:
                csv_body = (
                    "Header\n"
                    "Game,System,Tier,Status,Added\n"
                    "Persona 5 Royal,PS5,Extra,Active,Dec 2026\n"
                    "Anno 1800,PS5,Extra,Active,Jun 2024\n"
                )
                return 200, {"content-type": "text/csv"}, csv_body.encode("utf-8")

            return 404, {"content-type": "text/plain"}, b"Not Found"

        self.app = GuideApp(
            root_dir=ROOT,
            data_dir=self.data_dir,
            secure_cookie=False,
            initial_passcode="test-psplus-password",
            http_req=mock_http,
            start_library_scheduler=False,
        )
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.app.close()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmpdir.cleanup()

    def request(self, method: str, path: str, body=None, cookie: str | None = None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = dict(headers or {})
        if cookie:
            hdrs["Cookie"] = cookie
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=payload, headers=hdrs)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, raw

    def login_cookie(self) -> str:
        st, headers, _ = self.request("POST", "/api/login", {"passcode": "test-psplus-password"})
        self.assertEqual(st, 200)
        return headers["Set-Cookie"].split(";", 1)[0]

    def test_ps_plus_auth_catalog_dedup_cache_stale_and_cover_proxy(self) -> None:
        # 1. Private auth gate blocks unauthenticated access to API and cover proxy
        st, _, _ = self.request("GET", "/api/library/ps-plus")
        self.assertEqual(st, 401)
        st, _, _ = self.request("GET", "/ps-plus-covers/217012")
        self.assertEqual(st, 303)

        cookie = self.login_cookie()

        # Seed a matching PS5 game in the user's library (matches DBXV2 by titleId PPSA08585)
        self.app.library.db.upsert_synced_games(
            [
                {
                    "id": "ps5:PPSA08585_00",
                    "platform": "ps5",
                    "source": "psn",
                    "external_id": "PPSA08585_00",
                    "title": "七龙珠 异战2",
                    "sub_platform": "PS5",
                    "ownership": "digital",
                    "playtime_minutes": 420,
                    "last_played_at": 1760000000000,
                    "trophy_progress": 64,
                }
            ]
        )

        # 2. First fetch pulls all 4 PlayStation categories and returns no-store JSON
        st, headers, raw = self.request("GET", "/api/library/ps-plus?locale=zh-hans-hk", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        data = json.loads(raw)
        self.assertEqual(data["locale"], "zh-hans-hk")
        self.assertFalse(data["fromCache"])
        self.assertFalse(data["stale"])
        self.assertEqual(data["counts"]["monthly"], 2)
        self.assertEqual(data["counts"]["catalogTotal"], 3)  # Anno 1800 deduplicated across extra + ubisoft
        self.assertEqual(data["counts"]["extra"], 2)
        self.assertEqual(data["counts"]["deluxe"], 1)
        self.assertEqual(data["counts"]["ubisoft"], 1)

        # Verify monthly game matched user's owned PS5 game via titleId
        monthly_by_cid = {g["conceptId"]: g for g in data["monthly"]}
        dbxv2 = monthly_by_cid["217012"]
        self.assertEqual(dbxv2["ownedGameId"], "ps5:PPSA08585_00")
        self.assertEqual(dbxv2["ownedTrophyProgress"], 64)
        self.assertEqual(dbxv2["devices"], ["PS5", "PS4"])  # PS5 sorted first
        self.assertIn("格斗", dbxv2["genreLabels"])
        self.assertTrue(dbxv2["coverProxyUrl"].startswith("/ps-plus-covers/217012?v="))

        # Verify Anno 1800 merged both extra & ubisoft tiers and extra genres cleanly
        cat_by_cid = {g["conceptId"]: g for g in data["catalog"]}
        anno = cat_by_cid["10003143"]
        self.assertEqual(anno["tiers"], ["extra", "ubisoft"])
        self.assertTrue(anno["isUbisoft"])
        self.assertIn("UNIQUE", anno["genres"])
        self.assertIn("w=440", anno["imageUrl"])

        # Verify Persona 5 Royal auto-matched existing site guide p5r & CSV addedDate, and default ordering puts newest added first
        p5r = cat_by_cid["10004499"]
        self.assertEqual(p5r["guideId"], "p5r")
        self.assertEqual(p5r["addedDate"], "2026-12")
        self.assertEqual(anno["addedDate"], "2024-06-18")  # exact day from added.json overrides CSV month
        self.assertEqual(data["catalog"][0]["conceptId"], "10004499")  # newest addedDate first!
        self.assertEqual(data["counts"]["withAddedDate"], 3)

        # 3. Second fetch hits SQLite cache (zero additional upstream HTTP calls)
        calls_after_first = len(self.http_calls)
        st, _, raw = self.request("GET", "/api/library/ps-plus?locale=zh-hans-hk", cookie=cookie)
        self.assertEqual(st, 200)
        cached_data = json.loads(raw)
        self.assertTrue(cached_data["fromCache"])
        self.assertEqual(len(self.http_calls), calls_after_first)

        # 3b. Partial category outage during refresh backfills from full cache, reports stale=True, and does NOT overwrite cache
        self.fail_categories.add("plus-monthly-games-list")
        st, _, raw = self.request("GET", "/api/library/ps-plus?locale=zh-hans-hk&refresh=1", cookie=cookie)
        self.assertEqual(st, 200)
        partial_data = json.loads(raw)
        self.assertTrue(partial_data["stale"])
        self.assertIn("本月会免", partial_data["staleReason"])
        self.assertEqual(partial_data["counts"]["monthly"], 2)  # backfilled from previous full cache
        self.fail_categories.clear()
        # Next non-refresh request still hits intact full cache cleanly with stale=False
        st, _, raw = self.request("GET", "/api/library/ps-plus?locale=zh-hans-hk", cookie=cookie)
        self.assertEqual(st, 200)
        intact_data = json.loads(raw)
        self.assertTrue(intact_data["fromCache"])
        self.assertFalse(intact_data["stale"])
        self.assertEqual(intact_data["counts"]["monthly"], 2)

        # 3c. Invalid locale falls back to zh-hans-hk; switching to en-us caches independently; cold outage returns 502
        st, _, raw = self.request("GET", "/api/library/ps-plus?locale=invalid-xx", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["locale"], "zh-hans-hk")

        self.fail_upstream = True
        st, _, raw = self.request("GET", "/api/library/ps-plus?locale=ja-jp", cookie=cookie)
        self.assertEqual(st, 502)
        self.assertEqual(json.loads(raw)["error"], "ps_plus_fetch_failed")
        self.fail_upstream = False

        st, _, raw = self.request("GET", "/api/library/ps-plus?locale=en-us", cookie=cookie)
        self.assertEqual(st, 200)
        us_data = json.loads(raw)
        self.assertEqual(us_data["locale"], "en-us")
        self.assertFalse(us_data["fromCache"])
        self.assertEqual(
            {g["conceptId"]: g["name"] for g in us_data["monthly"]}["217012"],
            "DRAGON BALL XENOVERSE 2",
        )

        # 3d. Classic CUSA titleId match + manual title match both resolve ownedGameId
        self.app.library.db.upsert_synced_games(
            [
                {
                    "id": "ps5:CUSA49999_00",
                    "platform": "ps5",
                    "source": "psn",
                    "external_id": "CUSA49999_00",
                    "title": "Ghost in the Dark Classic",
                    "sub_platform": "PS4",
                    "ownership": "digital",
                    "playtime_minutes": 90,
                    "last_played_at": 1760000000000,
                }
            ]
        )
        st, _, raw = self.request(
            "POST",
            "/api/library/games",
            {"platform": "ps5", "title": "Hello Neighbor", "ownership": "subscription"},
            cookie=cookie,
        )
        self.assertEqual(st, 201)
        manual_hn_id = json.loads(raw)["game"]["id"]
        st, _, raw = self.request("GET", "/api/library/ps-plus?locale=zh-hans-hk", cookie=cookie)
        self.assertEqual(st, 200)
        matched_data = json.loads(raw)
        self.assertEqual(
            {g["conceptId"]: g["ownedGameId"] for g in matched_data["monthly"]}["231096"],
            manual_hn_id,
        )
        self.assertEqual(
            {g["conceptId"]: g["ownedGameId"] for g in matched_data["catalog"]}["10011762"],
            "ps5:CUSA49999_00",
        )

        # 4. Upstream outage during forced refresh gracefully falls back to stale cache
        self.fail_upstream = True
        st, _, raw = self.request("GET", "/api/library/ps-plus?locale=zh-hans-hk&refresh=1", cookie=cookie)
        self.assertEqual(st, 200)
        stale_data = json.loads(raw)
        self.assertTrue(stale_data["stale"])
        self.assertEqual(stale_data["counts"]["monthly"], 2)
        self.fail_upstream = False

        # 5. Cover proxy enforces private immutable caching on matching ?v=, ETag/304, no-cache on mismatch, and rejects invalid IDs
        cover_url = dbxv2["coverProxyUrl"]
        st, c_headers, body = self.request("GET", cover_url, cookie=cookie)
        self.assertEqual(st, 200)
        self.assertTrue(len(body) > 0)
        self.assertEqual(c_headers.get("Cache-Control"), "private, max-age=31536000, immutable")
        etag = c_headers.get("ETag")
        self.assertTrue(etag)

        st, _, _ = self.request("GET", cover_url, cookie=cookie, headers={"If-None-Match": etag})
        self.assertEqual(st, 304)

        st, stale_headers, _ = self.request("GET", "/ps-plus-covers/217012?v=wronghash&locale=zh-hans-hk", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(stale_headers.get("Cache-Control"), "private, no-cache")

        st, _, _ = self.request("GET", "/ps-plus-covers/999999999?locale=zh-hans-hk", cookie=cookie)
        self.assertEqual(st, 404)
        st, _, _ = self.request("GET", "/ps-plus-covers/..%2Fsecret", cookie=cookie)
        self.assertEqual(st, 404)
        st, _, _ = self.request("GET", "/ps-plus-covers/abc123", cookie=cookie)
        self.assertEqual(st, 404)


class TestPSStoreLanguages(unittest.TestCase):
    def setUp(self) -> None:
        import time
        import urllib.parse

        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name)
        self.http_calls: list[str] = []
        self.fail_gql_pids: set[str] = set()
        self.transient_gql_pids: set[str] = set()
        self.slow_gql_delay: float = 0.0

        def mock_http(method, url, headers=None, body=None, timeout=20.0, follow_redirects=True):
            self.http_calls.append(url)
            if url.startswith("https://www.playstation.com/bin/imagic/gameslist"):
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                loc = (qs.get("locale") or ["zh-hans-hk"])[0]
                cat = (qs.get("categoryList") or [""])[0]
                if cat == "plus-monthly-games-list":
                    pid_db = (
                        "HP0700-PPSA08585_00-DRAGONBALLXV2002"
                        if loc == "zh-hans-hk"
                        else "UP0700-PPSA08587_00-DRAGONBALLXV2002"
                    )
                    payload = [
                        {
                            "letter": "D",
                            "games": [
                                {
                                    "conceptId": 217012,
                                    "name": "七龙珠 异战2" if loc == "zh-hans-hk" else "DRAGON BALL XENOVERSE 2",
                                    "nameEn": "DRAGON BALL XENOVERSE 2",
                                    "genre": ["FIGHTING"],
                                    "device": ["PS5", "PS4"],
                                    "releaseDate": "2024-05-22T16:00:00Z",
                                    "productId": pid_db,
                                },
                                {
                                    "conceptId": 231096,
                                    "name": "Hello Neighbor",
                                    "nameEn": "Hello Neighbor",
                                    "genre": ["HORROR"],
                                    "device": ["PS5"],
                                    "releaseDate": "2026-03-26T16:00:00Z",
                                    "productId": "EP0096-PPSA35154_00-HNREMASTERED0000",
                                },
                            ],
                        }
                    ]
                elif cat == "plus-games-list":
                    payload = [
                        {
                            "letter": "P",
                            "games": [
                                {
                                    "conceptId": 10004499,
                                    "name": "女神异闻录5 皇家版",
                                    "nameEn": "Persona 5 Royal",
                                    "genre": ["ROLE_PLAYING_GAMES"],
                                    "device": ["PS5"],
                                    "releaseDate": "2022-10-21T00:00:00Z",
                                    "productId": "HP0177-PPSA05109_00-P5R0000000000000",
                                }
                            ],
                        }
                    ]
                else:
                    payload = []
                return 200, {"content-type": "application/json"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")

            if url.startswith("https://web.np.playstation.com/api/graphql/v1/op"):
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
                vars_obj = json.loads((qs.get("variables") or ["{}"])[0])
                pid = str(vars_obj.get("productId") or "")
                gql_loc = ((headers or {}).get("x-psn-store-locale-override") or "").lower()
                if self.slow_gql_delay > 0:
                    time.sleep(self.slow_gql_delay)
                if pid in self.transient_gql_pids:
                    return 429, {"content-type": "application/json"}, b'{"errors":[{"message":"RateLimited"}]}'
                if pid in self.fail_gql_pids:
                    return 400, {"content-type": "application/json"}, b'{"errors":[{"message":"PersistedQueryNotFound"}]}'
                table = {
                    ("HP0700-PPSA08585_00-DRAGONBALLXV2002", "zh-hans-hk"): (["zh", "ch", "ja", "ko"], ["ja"], "217012", "PPSA08585_00"),
                    ("UP0700-PPSA08587_00-DRAGONBALLXV2002", "en-us"): (["en", "fr", "es_MX"], ["en", "ja"], "217012", "PPSA08587_00"),
                    ("EP0096-PPSA35154_00-HNREMASTERED0000", "zh-hans-hk"): (["en", "fr"], ["en"], "231096", "PPSA35154_00"),
                    ("EP0096-PPSA35154_00-HNREMASTERED0000", "en-us"): (["en", "fr"], ["en"], "231096", "PPSA35154_00"),
                    ("HP0177-PPSA05109_00-P5R0000000000000", "zh-hans-hk"): (["ch", "ko"], ["ja", "zh"], "10004499", "PPSA05109_00"),
                    ("HP0177-PPSA05109_00-P5R0000000000000", "en-us"): (["en", "fr"], ["en", "ja"], "10004499", "PPSA05109_00"),
                    ("HP0177-PPSA09894_00-UNICORNOVERLORD0", "zh-hans-hk"): (["zh", "ch", "ja"], ["ja", "en"], "10009001", "PPSA09894_00"),
                }
                hit = table.get((pid, gql_loc))
                if not hit:
                    return 404, {"content-type": "application/json"}, b"{}"
                scr, spk, cid, np_tid = hit
                resp = {
                    "data": {
                        "productRetrieve": {
                            "id": pid,
                            "npTitleId": np_tid,
                            "concept": {"id": cid},
                            "screenLanguages": scr,
                            "spokenLanguages": spk,
                        }
                    }
                }
                return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

            if url.startswith("https://store.playstation.com/zh-hans-hk/product/"):
                pid_in_url = url.rsplit("/", 1)[-1]
                if pid_in_url in self.transient_gql_pids:
                    return 503, {"content-type": "text/plain"}, b"Service Unavailable"
            if url.startswith("https://store.playstation.com/zh-hans-hk/product/HP0177-PPSA05109_00-P5R0000000000000"):
                mfe = {
                    "cache": {
                        "Product:HP0177-PPSA05109_00-P5R0000000000000": {
                            "id": "HP0177-PPSA05109_00-P5R0000000000000",
                            "platforms": ["PS5"],
                            "screenLanguages": ["ch", "ja"],
                            "spokenLanguages": ["ja", "zh"],
                        }
                    }
                }
                html = f'<html><script type="application/json">{json.dumps(mfe)}</script></html>'
                return 200, {"content-type": "text/html"}, html.encode("utf-8")

            if url.startswith("https://store.playstation.com/zh-hans-hk/concept/999001"):
                mfe = {
                    "cache": {
                        "Product:HP9000-PPSA12345_00-CONCEPTGAME00000": {
                            "id": "HP9000-PPSA12345_00-CONCEPTGAME00000",
                            "platforms": ["PS5"],
                            "screenLanguages": ["zh", "en"],
                            "spokenLanguages": ["zh", "en"],
                        }
                    }
                }
                html = f'<html><script type="application/json">{json.dumps(mfe)}</script></html>'
                return 200, {"content-type": "text/html"}, html.encode("utf-8")

            if url.startswith("https://store.playstation.com/store/api/chihiro/00_09_000/tumbler/HK/"):
                if "%E5%9C%A3%E5%85%BD%E4%B9%8B%E7%8E%8B" in url or "Unicorn" in url:
                    resp = {
                        "links": [
                            {
                                "id": "HP0177-PPSA09894_00-ADDONCOSTUME0001",
                                "name": "圣兽之王 追加服装包",
                                "top_category": "add_on",
                                "game_contentType": "追加内容",
                                "playable_platform": ["PS5"],
                            },
                            {
                                "id": "HP0177-PPSA09894_00-UNICORNOVERLORD0",
                                "name": "圣兽之王 PS4&PS5",
                                "top_category": "downloadable_game",
                                "game_contentType": "制品版游戏",
                                "playable_platform": ["PS5", "PS4"],
                            },
                        ]
                    }
                    return 200, {"content-type": "application/json"}, json.dumps(resp, ensure_ascii=False).encode("utf-8")
                return 200, {"content-type": "application/json"}, b'{"links":[]}'

            return 404, {"content-type": "text/plain"}, b"Not Found"

        self.app = GuideApp(
            root_dir=ROOT,
            data_dir=self.data_dir,
            secure_cookie=False,
            initial_passcode="test-lang-password",
            http_req=mock_http,
            start_library_scheduler=False,
        )
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.app.close()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmpdir.cleanup()

    def request(self, method: str, path: str, body=None, cookie: str | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = {}
        if cookie:
            hdrs["Cookie"] = cookie
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=payload, headers=hdrs)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, raw

    def login_cookie(self) -> str:
        st, headers, _ = self.request("POST", "/api/login", {"passcode": "test-lang-password"})
        self.assertEqual(st, 200)
        return headers["Set-Cookie"].split(";", 1)[0]

    def test_language_normalization_rules(self) -> None:
        from ps_store_languages import normalize_ps_languages

        both = normalize_ps_languages(["ja", "ch", "zh", "in", "en_CZ", "en"], ["ja"], locale="zh-hans-hk")
        self.assertEqual(both["badge"], "简/繁中")
        self.assertEqual(both["voiceBadge"], "")
        self.assertTrue(both["hasZhHans"])
        self.assertTrue(both["hasZhHant"])
        self.assertTrue(both["hasChinese"])
        self.assertFalse(both["hasChineseVoice"])
        self.assertEqual(both["screenLabels"][:2], ["简体中文", "繁体中文"])
        self.assertIn("印尼语", both["screenLabels"])
        self.assertEqual(both["screenLabels"].count("英语"), 1)

        hans_voice = normalize_ps_languages(["zh", "en"], ["zh", "en"])
        self.assertEqual(hans_voice["badge"], "简体中文")
        self.assertEqual(hans_voice["voiceBadge"], "中配")
        self.assertTrue(hans_voice["hasChineseVoice"])

        hant_only = normalize_ps_languages(["ch", "ko"], ["ko"])
        self.assertEqual(hant_only["badge"], "繁体中文")
        self.assertFalse(hant_only["hasZhHans"])
        self.assertTrue(hant_only["hasZhHant"])

        no_zh = normalize_ps_languages(["en", "fr"], ["en"])
        self.assertEqual(no_zh["badge"], "无中文")
        self.assertFalse(no_zh["hasChinese"])
        self.assertTrue(no_zh["known"])

        empty = normalize_ps_languages([], [])
        self.assertEqual(empty["badge"], "")
        self.assertFalse(empty["known"])

        # Hyphenated Chinese codes (cmn-Hans / cmn-Hant / zh-yue) and DOM/platform fallback parsing
        from ps_store_languages import _extract_languages_from_store_html, _title_match_score

        hyphen = normalize_ps_languages(["cmn-Hans", "cmn-Hant"], ["zh-yue"])
        self.assertEqual(hyphen["badge"], "简/繁中")
        self.assertEqual(hyphen["voiceBadge"], "中配")

        dom_html = (
            '<dd data-qa="gameInfo#releaseInformation#subtitles-value">中文 (繁体), 日本語, 英语</dd>'
            '<dd data-qa="gameInfo#releaseInformation#voice-value">中国語 (簡体字), 日语</dd>'
        )
        parsed_dom = _extract_languages_from_store_html(dom_html, preferred_product_id="HP0001-PPSA00001_00-TEST")
        self.assertIsNotNone(parsed_dom)
        dom_norm = normalize_ps_languages(parsed_dom["screen"], parsed_dom["spoken"])
        self.assertEqual(dom_norm["badge"], "繁体中文")
        self.assertEqual(dom_norm["voiceBadge"], "中配")

        by_plat_mfe = {
            "cache": {
                "Product:HP0001-PPSA00002_00-PLAT": {
                    "id": "HP0001-PPSA00002_00-PLAT",
                    "platforms": ["PS5"],
                    "screenLanguages": [],
                    "spokenLanguages": [],
                    "screenLanguagesByPlatform": [{"platform": "PS5", "screenLanguages": ["zh", "en"]}],
                    "spokenLanguagesByPlatform": [{"platform": "PS5", "spokenLanguages": ["ja"]}],
                }
            }
        }
        parsed_plat = _extract_languages_from_store_html(
            f'<script type="application/json">{json.dumps(by_plat_mfe)}</script>'
        )
        self.assertIsNotNone(parsed_plat)
        self.assertEqual(parsed_plat["screen"], ["zh", "en"])
        self.assertEqual(parsed_plat["spoken"], ["ja"])

        # Sequel digits must not cross-match (Persona 5 vs Persona 4)
        self.assertLess(_title_match_score("Persona 4", ["Persona 5"]), 0.72)
        self.assertGreaterEqual(_title_match_score("Persona 5", ["Persona 5"]), 0.99)

    def test_ps_plus_and_personal_library_languages_end_to_end(self) -> None:
        import time
        import urllib.parse

        # 1. Auth gate on all 4 new language endpoints
        for method, path in (
            ("GET", "/api/library/ps-plus/languages"),
            ("POST", "/api/library/ps-plus/languages/sync"),
            ("GET", "/api/library/ps-languages"),
            ("POST", "/api/library/ps-languages/sync"),
        ):
            st, _, _ = self.request(method, path, {} if method == "POST" else None)
            self.assertEqual(st, 401, f"Expected 401 for {method} {path}")

        cookie = self.login_cookie()

        # 2. Load HK PS Plus catalog first (zero implicit language requests)
        st, hdrs, raw = self.request("GET", "/api/library/ps-plus?locale=zh-hans-hk", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("Cache-Control"), "no-store")
        cat = json.loads(raw)
        self.assertEqual(cat["languageSync"]["cached"], 0)
        self.assertEqual(cat["languageSync"]["total"], 3)

        # Force GraphQL failure on P5R to verify automatic HTML fallback
        self.fail_gql_pids.add("HP0177-PPSA05109_00-P5R0000000000000")

        # 3. Trigger async HK PS Plus language sync and wait for completion
        st, hdrs, raw = self.request(
            "POST", "/api/library/ps-plus/languages/sync", {"locale": "zh-hans-hk"}, cookie=cookie
        )
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("Cache-Control"), "no-store")

        snap = {}
        for _ in range(40):
            st, _, raw = self.request("GET", "/api/library/ps-plus/languages?locale=zh-hans-hk", cookie=cookie)
            self.assertEqual(st, 200)
            snap = json.loads(raw)
            if not snap["running"] and snap["cached"] == snap["total"]:
                break
            time.sleep(0.05)

        self.assertFalse(snap["running"])
        self.assertEqual(snap["cached"], 3)
        self.assertEqual(snap["languages"]["217012"]["badge"], "简/繁中")
        self.assertEqual(snap["languages"]["231096"]["badge"], "无中文")
        # P5R recovered via HTML fallback with Traditional Chinese + Chinese voice
        self.assertEqual(snap["languages"]["10004499"]["badge"], "繁体中文")
        self.assertEqual(snap["languages"]["10004499"]["voiceBadge"], "中配")
        self.assertEqual(snap["languages"]["10004499"]["source"], "store_html")
        self.fail_gql_pids.clear()

        # Verify subsequent catalog GET embeds cached languages directly
        st, _, raw = self.request("GET", "/api/library/ps-plus?locale=zh-hans-hk", cookie=cookie)
        self.assertEqual(st, 200)
        cat_enriched = json.loads(raw)
        self.assertEqual(cat_enriched["languageSync"]["cached"], 3)
        by_cid = {g["conceptId"]: g for g in cat_enriched["monthly"] + cat_enriched["catalog"]}
        self.assertEqual(by_cid["217012"]["languages"]["badge"], "简/繁中")

        # 4. US locale sync returns region-specific languages (DBXV2 has no Chinese on US store)
        st, _, _ = self.request("GET", "/api/library/ps-plus?locale=en-us", cookie=cookie)
        self.assertEqual(st, 200)
        self.app.library.ps_plus.sync_languages("en-us", blocking=True)
        st, _, raw = self.request("GET", "/api/library/ps-plus/languages?locale=en-us", cookie=cookie)
        us_snap = json.loads(raw)
        self.assertEqual(us_snap["languages"]["217012"]["badge"], "无中文")
        self.assertFalse(us_snap["languages"]["217012"]["hasChinese"])

        # 5. Seed 3 personal PS5 library games testing Tier 1 (titleId cache), Tier 3 (conceptId), Tier 4 (Chihiro)
        self.app.library.db.upsert_synced_games(
            [
                {
                    "id": "ps5:PPSA08585_00",
                    "platform": "ps5",
                    "source": "psn",
                    "external_id": "PPSA08585_00",
                    "title": "七龙珠 异战2",
                    "sub_platform": "PS5",
                    "ownership": "digital",
                    "playtime_minutes": 180,
                    "last_played_at": 1760000000000,
                },
                {
                    "id": "ps5:PPSA12345_00",
                    "platform": "ps5",
                    "source": "psn",
                    "external_id": "PPSA12345_00",
                    "psn_concept_id": "999001",
                    "title": "Concept Direct Game",
                    "sub_platform": "PS5",
                    "ownership": "digital",
                    "playtime_minutes": 60,
                    "last_played_at": 1759000000000,
                },
            ]
        )
        # Manual physical PS5 disc resolved via Chihiro search (filters out DLC add-on)
        st, _, raw = self.request(
            "POST",
            "/api/library/games",
            {"platform": "ps5", "title": "圣兽之王", "ownership": "physical", "psLocale": "zh-hans-hk"},
            cookie=cookie,
        )
        self.assertEqual(st, 201)
        uo_id = json.loads(raw)["game"]["id"]

        # Quick-add from PS Plus carrying psnConceptId & psnProductId immediately gets cached languages
        st, _, raw = self.request(
            "POST",
            "/api/library/games",
            {
                "platform": "ps5",
                "title": "女神异闻录5 皇家版",
                "ownership": "subscription",
                "psnConceptId": "10004499",
                "psnProductId": "HP0177-PPSA05109_00-P5R0000000000000",
                "psLocale": "zh-hans-hk",
            },
            cookie=cookie,
        )
        self.assertEqual(st, 201)
        quick_p5r = json.loads(raw)["game"]
        self.assertEqual(quick_p5r["languages"]["badge"], "繁体中文")
        self.assertEqual(quick_p5r["languages"]["voiceBadge"], "中配")

        # Library snapshot reuses Tier-1 titleId cache for DBXV2 immediately with zero network
        calls_before_lib = len(self.http_calls)
        st, _, raw = self.request("GET", "/api/library?includeHidden=1&psLocale=zh-hans-hk", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(len(self.http_calls), calls_before_lib)
        lib_snap = json.loads(raw)
        games_by_id = {g["id"]: g for g in lib_snap["games"]}
        self.assertEqual(games_by_id["ps5:PPSA08585_00"]["languages"]["badge"], "简/繁中")
        self.assertIsNone(games_by_id["ps5:PPSA12345_00"]["languages"])
        self.assertIsNone(games_by_id[uo_id]["languages"])

        # Blocking on-demand sync for the remaining two games (conceptId + Chihiro search)
        st, _, raw = self.request(
            "POST",
            "/api/library/ps-languages/sync",
            {"locale": "zh-hans-hk", "gameIds": ["ps5:PPSA12345_00", uo_id], "wait": True},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        sync_res = json.loads(raw)
        self.assertEqual(sync_res["languages"]["ps5:PPSA12345_00"]["badge"], "简体中文")
        self.assertEqual(sync_res["languages"]["ps5:PPSA12345_00"]["voiceBadge"], "中配")
        self.assertEqual(sync_res["languages"][uo_id]["badge"], "简/繁中")
        self.assertEqual(sync_res["languages"][uo_id]["productId"], "HP0177-PPSA09894_00-UNICORNOVERLORD0")

        # Detail API returns cached languages for personal PS5 game
        st, _, raw = self.request(
            "GET", f"/api/library/games/{urllib.parse.quote(uo_id, safe='')}/detail?psLocale=zh-hans-hk", cookie=cookie
        )
        self.assertEqual(st, 200)
        detail = json.loads(raw)
        self.assertEqual(detail["game"]["languages"]["badge"], "简/繁中")
        self.assertIn("简体中文", detail["game"]["languages"]["screenLabels"])

        # 6. Regression P1-5: Synced PSN game with titleId PPSA09894 must skip Add-On DLC sharing same titleId
        self.app.library.db.upsert_synced_games(
            [
                {
                    "id": "ps5:PPSA09894_00",
                    "platform": "ps5",
                    "source": "psn",
                    "external_id": "PPSA09894_00",
                    "title": "圣兽之王",
                    "sub_platform": "PS5",
                    "ownership": "digital",
                    "playtime_minutes": 300,
                    "last_played_at": 1760000000000,
                }
            ]
        )
        st, _, raw = self.request(
            "POST",
            "/api/library/ps-languages/sync",
            {"locale": "zh-hans-hk", "gameIds": ["ps5:PPSA09894_00"], "force": True, "wait": True},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        uo_sync = json.loads(raw)["languages"]["ps5:PPSA09894_00"]
        self.assertEqual(uo_sync["productId"], "HP0177-PPSA09894_00-UNICORNOVERLORD0")
        self.assertEqual(uo_sync["badge"], "简/繁中")

        # 7. Regression P1-1: Force refresh encountering 429/503 transient outage preserves existing valid cache
        self.transient_gql_pids.add("HP0700-PPSA08585_00-DRAGONBALLXV2002")
        self.app.library.ps_plus.sync_languages("zh-hans-hk", force=True, blocking=True)
        self.transient_gql_pids.clear()
        st, _, raw = self.request("GET", "/api/library/ps-plus/languages?locale=zh-hans-hk", cookie=cookie)
        self.assertEqual(st, 200)
        preserved = json.loads(raw)["languages"]["217012"]
        self.assertEqual(preserved["badge"], "简/繁中")

        # 8. Regression P1-2: Switching same-titleId game (PPSA05109) to en-us stays isolated from zh-hans-hk
        self.app.library.db.upsert_synced_games(
            [
                {
                    "id": "ps5:PPSA05109_00",
                    "platform": "ps5",
                    "source": "psn",
                    "external_id": "PPSA05109_00",
                    "title": "Persona 5 Royal",
                    "sub_platform": "PS5",
                    "ownership": "digital",
                    "playtime_minutes": 100,
                    "last_played_at": 1760000000000,
                }
            ]
        )
        st, _, raw = self.request(
            "POST",
            "/api/library/ps-languages/sync",
            {"locale": "zh-hans-hk", "gameIds": ["ps5:PPSA05109_00"], "wait": True},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["languages"]["ps5:PPSA05109_00"]["badge"], "繁体中文")
        st, _, raw = self.request(
            "POST",
            "/api/library/ps-languages/sync",
            {"locale": "en-us", "gameIds": ["ps5:PPSA05109_00"], "wait": True},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        us_p5r = json.loads(raw)["languages"]["ps5:PPSA05109_00"]
        self.assertEqual(us_p5r["locale"], "en-us")
        self.assertEqual(us_p5r["badge"], "无中文")
        # Confirm zh-hans-hk cache was not overwritten by en-us
        st, _, raw = self.request("GET", "/api/library/ps-languages?locale=zh-hans-hk", cookie=cookie)
        self.assertEqual(json.loads(raw)["languages"]["ps5:PPSA05109_00"]["badge"], "繁体中文")

        # 9. Regression P0-1: Concurrent non-blocking POST /api/library/ps-languages/sync must NOT deadlock
        self.slow_gql_delay = 0.25
        try:
            st1, _, raw1 = self.request(
                "POST",
                "/api/library/ps-languages/sync",
                {"locale": "zh-hans-hk", "force": True},
                cookie=cookie,
            )
            self.assertEqual(st1, 200)
            res1 = json.loads(raw1)
            self.assertTrue(res1["running"])
            self.assertTrue(res1["started"])

            st2, _, raw2 = self.request(
                "POST",
                "/api/library/ps-languages/sync",
                {"locale": "zh-hans-hk", "force": True},
                cookie=cookie,
            )
            self.assertEqual(st2, 200)
            res2 = json.loads(raw2)
            self.assertTrue(res2["running"])
            self.assertFalse(res2["started"])
        finally:
            self.slow_gql_delay = 0.0
            for _ in range(50):
                st_p, _, raw_p = self.request("GET", "/api/library/ps-languages?locale=zh-hans-hk", cookie=cookie)
                if st_p == 200 and not json.loads(raw_p)["running"]:
                    break
                time.sleep(0.05)


class TestAIProviderProfileIsolation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name)
        self.model_http_calls: list[tuple[str, dict[str, str]]] = []
        # Seed legacy flat library_config.json (without profiles) as OpenAI-compatible
        (self.data_dir / "library_config.json").write_text(
            json.dumps(
                {
                    "ai_match": {
                        "enabled": True,
                        "auto_on_sync": True,
                        "auto_translate": True,
                        "provider": "openai",
                        "api_key": "sk-legacy-openai-secret-9999",
                        "base_url": "https://api.openai.com/v1",
                        "model": "gpt-6-luna",
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        def mock_http(method, url, headers=None, body=None, timeout=20.0, follow_redirects=True):
            hdrs = {k.lower(): v for k, v in (headers or {}).items()}
            self.model_http_calls.append((url, hdrs))
            if url.startswith("https://generativelanguage.googleapis.com/v1beta/models"):
                if hdrs.get("x-goog-api-key") != "AIza-gemini-secret-2jjl":
                    return 401, {"content-type": "application/json"}, b'{"error":{"message":"API key not valid"}}'
                payload = {
                    "models": [
                        {
                            "name": "models/gemini-3.8-flash",
                            "displayName": "Gemini 3.8 Flash",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {
                            "name": "models/gemini-3.7-flash",
                            "displayName": "Gemini 3.7 Flash",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {
                            "name": "models/gemini-embedding-001",
                            "displayName": "Gemini Embedding",
                            "supportedGenerationMethods": ["embedContent"],
                        },
                        {
                            "name": "models/gemini-2.0-flash",
                            "displayName": "Deprecated 2.0",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                    ]
                }
                return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")

            if url == "https://api.openai.com/v1/models":
                if hdrs.get("authorization") != "Bearer sk-legacy-openai-secret-9999":
                    return 401, {"content-type": "application/json"}, b'{"error":{"message":"Invalid key"}}'
                payload = {
                    "data": [
                        {"id": "gpt-6-luna"},
                        {"id": "gpt-4o-mini"},
                        {"id": "gpt-4o-mini-tts"},
                        {"id": "text-embedding-3-large"},
                        {"id": "whisper-1"},
                    ]
                }
                return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")

            if url.startswith("https://relay.example.com/v1beta/models"):
                payload = {"models": [{"name": "models/gemini-3.8-flash", "displayName": "Gemini 3.8 Flash"}]}
                return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")

            if url == "https://azure-compat.example.com/v1/models?api-version=2025-01-01":
                payload = {"data": [{"id": "gpt-4o"}]}
                return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")

            if url == "https://api.deepseek.com/v1/models":
                if hdrs.get("authorization") != "Bearer sk-temp-deepseek-key":
                    return 401, {"content-type": "application/json"}, b'{"error":{"message":"Unauthorized"}}'
                payload = {"data": [{"id": "deepseek-chat"}, {"id": "deepseek-reasoner"}]}
                return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")

            return 404, {"content-type": "application/json"}, b"{}"

        self.app = GuideApp(
            root_dir=ROOT,
            data_dir=self.data_dir,
            secure_cookie=False,
            initial_passcode="test-ai-prof-pass",
            http_req=mock_http,
            start_library_scheduler=False,
        )
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.app.close()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmpdir.cleanup()

    def request(self, method: str, path: str, body=None, cookie: str | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = {}
        if cookie:
            hdrs["Cookie"] = cookie
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=payload, headers=hdrs)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, raw

    def test_legacy_migration_and_independent_provider_profiles(self) -> None:
        st, hdrs, _ = self.request("POST", "/api/login", {"passcode": "test-ai-prof-pass"})
        self.assertEqual(st, 200)
        cookie = hdrs["Set-Cookie"].split(";", 1)[0]

        # 1. Legacy flat OpenAI config migrates strictly to profiles.openai; gemini stays clean
        st, _, raw = self.request("GET", "/api/library/config", cookie=cookie)
        self.assertEqual(st, 200)
        self.assertNotIn("sk-legacy-openai-secret-9999", raw.decode("utf-8"))
        ai = json.loads(raw)["config"]["aiMatch"]
        self.assertEqual(ai["provider"], "openai")
        self.assertTrue(ai["hasApiKey"])
        self.assertEqual(ai["model"], "gpt-6-luna")
        self.assertEqual(ai["baseUrl"], "https://api.openai.com/v1")

        self.assertTrue(ai["profiles"]["openai"]["hasApiKey"])
        self.assertEqual(ai["profiles"]["openai"]["model"], "gpt-6-luna")
        self.assertEqual(ai["profiles"]["openai"]["baseUrl"], "https://api.openai.com/v1")

        self.assertFalse(ai["profiles"]["gemini"]["hasApiKey"])
        self.assertEqual(ai["profiles"]["gemini"]["model"], "gemini-3.8-flash")
        self.assertEqual(ai["profiles"]["gemini"]["baseUrl"], "")

        # 2. Switch to Gemini and save Gemini credentials while keeping OpenAI profile intact
        st, _, raw = self.request(
            "POST",
            "/api/library/config",
            {
                "aiMatch": {
                    "enabled": True,
                    "provider": "gemini",
                    "profiles": {
                        "gemini": {
                            "apiKey": "AIza-gemini-secret-2jjl",
                            "model": "gemini-3.8-flash",
                            "baseUrl": "",
                            "clearApiKey": False,
                        },
                        "openai": {
                            "model": "gpt-6-luna",
                            "baseUrl": "https://api.openai.com/v1",
                            "clearApiKey": False,
                        },
                    },
                }
            },
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        text = raw.decode("utf-8")
        self.assertNotIn("AIza-gemini-secret-2jjl", text)
        self.assertNotIn("sk-legacy-openai-secret-9999", text)
        ai2 = json.loads(raw)["config"]["aiMatch"]
        self.assertEqual(ai2["provider"], "gemini")
        self.assertTrue(ai2["hasApiKey"])
        self.assertEqual(ai2["model"], "gemini-3.8-flash")
        self.assertEqual(ai2["baseUrl"], "")
        self.assertTrue(ai2["profiles"]["gemini"]["hasApiKey"])
        self.assertTrue(ai2["profiles"]["openai"]["hasApiKey"])
        self.assertEqual(ai2["profiles"]["openai"]["model"], "gpt-6-luna")
        self.assertEqual(ai2["profiles"]["openai"]["baseUrl"], "https://api.openai.com/v1")

        # Internal raw config mirrors active Gemini credentials to top-level
        raw_cfg = self.app.library.config_store.load()["ai_match"]
        self.assertEqual(raw_cfg["api_key"], "AIza-gemini-secret-2jjl")
        self.assertEqual(raw_cfg["model"], "gemini-3.8-flash")
        self.assertEqual(raw_cfg["profiles"]["openai"]["api_key"], "sk-legacy-openai-secret-9999")

        # 3. Switch back to OpenAI and clear ONLY Gemini key -> OpenAI remains untouched
        st, _, raw = self.request(
            "POST",
            "/api/library/config",
            {
                "aiMatch": {
                    "enabled": True,
                    "provider": "openai",
                    "profiles": {
                        "gemini": {"clearApiKey": True, "model": "", "baseUrl": ""},
                        "openai": {"clearApiKey": False, "model": "gpt-6-luna", "baseUrl": "https://api.openai.com/v1"},
                    },
                }
            },
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        ai3 = json.loads(raw)["config"]["aiMatch"]
        self.assertEqual(ai3["provider"], "openai")
        self.assertTrue(ai3["hasApiKey"])
        self.assertEqual(ai3["model"], "gpt-6-luna")
        self.assertEqual(ai3["baseUrl"], "https://api.openai.com/v1")
        self.assertFalse(ai3["profiles"]["gemini"]["hasApiKey"])
        self.assertEqual(ai3["profiles"]["gemini"]["model"], "gemini-3.8-flash")
        raw_cfg3 = self.app.library.config_store.load()["ai_match"]
        self.assertEqual(raw_cfg3["api_key"], "sk-legacy-openai-secret-9999")
        self.assertEqual(raw_cfg3["profiles"]["gemini"]["api_key"], "")

        # 4. Legacy flat POST targeting gemini must not overwrite openai profile
        st, _, raw = self.request(
            "POST",
            "/api/library/config",
            {
                "aiMatch": {
                    "provider": "gemini",
                    "apiKey": "AIza-flat-gemini-5555",
                    "model": "gemini-3.8-flash",
                    "baseUrl": "https://relay.example.com",
                }
            },
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        ai4 = json.loads(raw)["config"]["aiMatch"]
        self.assertEqual(ai4["provider"], "gemini")
        self.assertEqual(ai4["baseUrl"], "https://relay.example.com")
        self.assertTrue(ai4["profiles"]["gemini"]["hasApiKey"])
        self.assertTrue(ai4["profiles"]["openai"]["hasApiKey"])
        self.assertEqual(ai4["profiles"]["openai"]["model"], "gpt-6-luna")
        self.assertEqual(ai4["profiles"]["openai"]["baseUrl"], "https://api.openai.com/v1")
        raw_cfg4 = self.app.library.config_store.load()["ai_match"]
        self.assertEqual(raw_cfg4["profiles"]["openai"]["api_key"], "sk-legacy-openai-secret-9999")

    def test_list_ai_models_with_saved_and_unsaved_keys(self) -> None:
        # 1. Auth gate blocks unauthenticated calls
        st, _, _ = self.request("POST", "/api/library/ai/models", {"provider": "gemini"})
        self.assertEqual(st, 401)

        st, hdrs, _ = self.request("POST", "/api/login", {"passcode": "test-ai-prof-pass"})
        self.assertEqual(st, 200)
        cookie = hdrs["Set-Cookie"].split(";", 1)[0]

        # 2. Gemini has no saved key yet -> 400 with clear message (must NOT leak OpenAI key)
        st, resp_hdrs, raw = self.request("POST", "/api/library/ai/models", {"provider": "gemini"}, cookie=cookie)
        self.assertEqual(st, 400)
        self.assertEqual(resp_hdrs.get("Cache-Control"), "no-store")
        self.assertIn("API Key", json.loads(raw)["error"])

        # 3. Gemini with unsaved key in body -> uses x-goog-api-key header (never query), filters embedding & deprecated
        st, resp_hdrs, raw = self.request(
            "POST",
            "/api/library/ai/models",
            {"provider": "gemini", "apiKey": "AIza-gemini-secret-2jjl", "baseUrl": ""},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        self.assertEqual(resp_hdrs.get("Cache-Control"), "no-store")
        gem_res = json.loads(raw)
        gem_ids = [m["id"] for m in gem_res["models"]]
        self.assertEqual(gem_ids, ["gemini-3.8-flash", "gemini-3.7-flash"])
        last_url, last_hdrs = self.model_http_calls[-1]
        self.assertNotIn("AIza-gemini-secret-2jjl", last_url)
        self.assertEqual(last_hdrs.get("x-goog-api-key"), "AIza-gemini-secret-2jjl")

        # 4. OpenAI using saved key (empty apiKey in body) -> filters whisper & embedding
        st, _, raw = self.request("POST", "/api/library/ai/models", {"provider": "openai"}, cookie=cookie)
        self.assertEqual(st, 200)
        oa_ids = [m["id"] for m in json.loads(raw)["models"]]
        self.assertEqual(oa_ids, ["gpt-4o-mini", "gpt-6-luna"])

        # 5. OpenAI with unsaved key + custom baseUrl (even ending with /chat/completions)
        st, _, raw = self.request(
            "POST",
            "/api/library/ai/models",
            {
                "provider": "openai",
                "apiKey": "sk-temp-deepseek-key",
                "baseUrl": "https://api.deepseek.com/v1/chat/completions",
            },
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        ds_ids = [m["id"] for m in json.loads(raw)["models"]]
        self.assertEqual(ds_ids, ["deepseek-chat", "deepseek-reasoner"])

        # 6. Invalid key returns 400 with clean Chinese error
        st, _, raw = self.request(
            "POST",
            "/api/library/ai/models",
            {"provider": "gemini", "apiKey": "bad-key"},
            cookie=cookie,
        )
        self.assertEqual(st, 400)
        self.assertIn("无效", json.loads(raw)["error"])

        # 7. Validation & URL normalization: invalid provider, invalid scheme, Gemini /v1beta relay, query preservation
        st, _, _ = self.request("POST", "/api/library/ai/models", {"provider": "unknown"}, cookie=cookie)
        self.assertEqual(st, 400)

        st, _, _ = self.request(
            "POST",
            "/api/library/ai/models",
            {"provider": "openai", "apiKey": "k", "baseUrl": "file:///etc/passwd"},
            cookie=cookie,
        )
        self.assertEqual(st, 400)

        st, _, raw = self.request(
            "POST",
            "/api/library/ai/models",
            {"provider": "gemini", "apiKey": "AIza-relay", "baseUrl": "https://relay.example.com/v1beta/interactions"},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        self.assertEqual([m["id"] for m in json.loads(raw)["models"]], ["gemini-3.8-flash"])

        st, _, raw = self.request(
            "POST",
            "/api/library/ai/models",
            {"provider": "openai", "apiKey": "sk-az", "baseUrl": "https://azure-compat.example.com/v1?api-version=2025-01-01"},
            cookie=cookie,
        )
        self.assertEqual(st, 200)
        self.assertEqual([m["id"] for m in json.loads(raw)["models"]], ["gpt-4o"])

        from gemini_client import GeminiClient
        gc = GeminiClient()
        self.assertEqual(
            gc._build_gemini_endpoint("https://relay.example.com/v1beta"),
            "https://relay.example.com/v1beta/interactions",
        )
        # Verify production SSRF helper rejects loopback/private hosts
        from library_sync import is_safe_public_url
        self.assertFalse(is_safe_public_url("http://127.0.0.1:8080/v1/models"))
        self.assertFalse(is_safe_public_url("http://169.254.169.254/latest/meta-data"))


class TestMCPAndOAuth(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name)
        self.cimd_docs: dict[str, tuple[int, bytes]] = {}

        def fake_cimd(url: str) -> tuple[int, bytes]:
            if url in self.cimd_docs:
                return self.cimd_docs[url]
            return 404, b""

        self.app = GuideApp(
            root_dir=ROOT,
            data_dir=self.data_dir,
            secure_cookie=False,
            initial_passcode="mcp-secret-2027",
            cimd_fetcher=fake_cimd,
            allow_insecure_cimd_for_test=True,
        )
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.app.close()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmpdir.cleanup()

    def raw_request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        req_headers = dict(headers or {})
        conn.request(method, path, body=body, headers=req_headers)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        conn.close()
        return resp.status, resp_headers, raw

    def json_request(
        self,
        method: str,
        path: str,
        body: object | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        hdrs = dict(headers or {})
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        return self.raw_request(method, path, body=payload, headers=hdrs)

    def _pkce_pair(self) -> tuple[str, str]:
        import base64
        import hashlib
        verifier = "test_pkce_verifier_0123456789abcdefghijklmnopqrstuvwxyz"
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        return verifier, challenge

    def _extract_csrf(self, html_bytes: bytes, resp_headers: dict[str, str]) -> tuple[str, str]:
        import re as _re
        text = html_bytes.decode("utf-8")
        m = _re.search(r'name="csrf_token"\s+value="([^"]+)"', text)
        self.assertIsNotNone(m, "Missing csrf_token hidden input")
        sc = resp_headers.get("set-cookie", "")
        cookie_pair = sc.split(";", 1)[0]
        self.assertTrue(cookie_pair.startswith("guide_oauth_csrf="))
        return cookie_pair, m.group(1)

    def _mcp_rpc(
        self,
        token: str,
        method: str,
        params: dict | None = None,
        req_id: int | str | None = 1,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        msg: dict = {"jsonrpc": "2.0", "method": method}
        if req_id is not None:
            msg["id"] = req_id
        if params is not None:
            msg["params"] = params
        hdrs = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}
        if extra_headers:
            hdrs.update(extra_headers)
        return self.json_request("POST", "/mcp", msg, headers=hdrs)

    def test_oauth_discovery_dcr_pkce_refresh_and_replay_protection(self) -> None:
        from urllib.parse import parse_qs, urlencode, urlparse

        fwd = {"X-Forwarded-Proto": "https", "Host": "guides.example.com"}

        # 1. RFC 9728 & RFC 8414 discovery endpoints are publicly accessible without site cookie
        for p in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            st, hdrs, raw = self.raw_request("GET", p, headers=fwd)
            self.assertEqual(st, 200)
            self.assertEqual(hdrs.get("access-control-allow-origin"), "*")
            meta = json.loads(raw)
            self.assertEqual(meta["resource"], "https://guides.example.com/mcp")
            self.assertEqual(meta["authorization_servers"], ["https://guides.example.com"])

        st, _, raw = self.raw_request("GET", "/.well-known/oauth-authorization-server", headers=fwd)
        self.assertEqual(st, 200)
        as_meta = json.loads(raw)
        self.assertEqual(as_meta["issuer"], "https://guides.example.com")
        self.assertEqual(as_meta["authorization_endpoint"], "https://guides.example.com/oauth/authorize")
        self.assertEqual(as_meta["token_endpoint"], "https://guides.example.com/oauth/token")
        self.assertEqual(as_meta["registration_endpoint"], "https://guides.example.com/oauth/register")
        self.assertTrue(as_meta["authorization_response_iss_parameter_supported"])
        self.assertTrue(as_meta["client_id_metadata_document_supported"])
        self.assertEqual(as_meta["code_challenge_methods_supported"], ["S256"])

        # 2. Unauthenticated /mcp returns 401 with WWW-Authenticate resource_metadata; OPTIONS returns 204
        st, hdrs, _ = self.raw_request("OPTIONS", "/mcp")
        self.assertEqual(st, 204)
        self.assertIn("Mcp-Protocol-Version", hdrs.get("access-control-allow-headers", ""))

        st, hdrs, _ = self.json_request("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers=fwd)
        self.assertEqual(st, 401)
        self.assertIn(
            'resource_metadata="https://guides.example.com/.well-known/oauth-protected-resource/mcp"',
            hdrs.get("www-authenticate", ""),
        )

        # 3. DCR rejects unsafe redirect URIs and accepts ChatGPT connector callback
        st, _, _ = self.json_request("POST", "/oauth/register", {"redirect_uris": ["javascript:alert(1)"]})
        self.assertEqual(st, 400)
        st, _, _ = self.json_request("POST", "/oauth/register", {"redirect_uris": ["https://chatgpt.com/cb#frag"]})
        self.assertEqual(st, 400)

        redirect_uri = "https://chatgpt.com/connector_platform_oauth_redirect"
        st, _, raw = self.json_request(
            "POST",
            "/oauth/register",
            {
                "client_name": "ChatGPT",
                "redirect_uris": [redirect_uri],
                "token_endpoint_auth_method": "none",
            },
        )
        self.assertEqual(st, 201)
        client = json.loads(raw)
        cid = client["client_id"]
        self.assertTrue(cid.startswith("ggh_cli_"))

        # 4. /oauth/authorize blocks open redirect on unknown client or mismatched redirect_uri
        st, _, _ = self.raw_request("GET", "/oauth/authorize?client_id=unknown&redirect_uri=https://evil.test/cb")
        self.assertEqual(st, 400)
        st, _, _ = self.raw_request(
            "GET",
            "/oauth/authorize?" + urlencode({"client_id": cid, "redirect_uri": "https://evil.test/cb"}),
        )
        self.assertEqual(st, 400)

        # Missing PKCE redirects with error + RFC 9207 iss
        st, hdrs, _ = self.raw_request(
            "GET",
            "/oauth/authorize?" + urlencode({"client_id": cid, "redirect_uri": redirect_uri, "response_type": "code", "state": "s0"}),
            headers=fwd,
        )
        self.assertEqual(st, 302)
        err_q = parse_qs(urlparse(hdrs["location"]).query)
        self.assertEqual(err_q["error"][0], "invalid_request")
        self.assertEqual(err_q["iss"][0], "https://guides.example.com")
        self.assertEqual(err_q["state"][0], "s0")

        # 5. Full interactive PKCE authorization (wrong passcode -> 401; missing CSRF -> 400; correct passcode -> 302 with code & iss)
        verifier, challenge = self._pkce_pair()
        auth_qs = urlencode(
            {
                "response_type": "code",
                "client_id": cid,
                "redirect_uri": redirect_uri,
                "scope": "guides:read guides:write offline_access",
                "state": "chatgpt-state-42",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "resource": "https://guides.example.com/mcp",
            }
        )
        st, hdrs, raw = self.raw_request("GET", f"/oauth/authorize?{auth_qs}", headers=fwd)
        self.assertEqual(st, 200)
        self.assertIn("default-src 'none'", hdrs.get("content-security-policy", ""))
        csrf_cookie, csrf_token = self._extract_csrf(raw, hdrs)

        # CSRF cookie missing -> rejected
        st, _, _ = self.raw_request(
            "POST",
            "/oauth/authorize",
            body=urlencode({"csrf_token": csrf_token, "decision": "approve", "passcode": "mcp-secret-2027"}).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", **fwd},
        )
        self.assertEqual(st, 400)

        # Wrong passcode -> 401 + fresh CSRF
        st, hdrs, raw = self.raw_request(
            "POST",
            "/oauth/authorize",
            body=urlencode({"csrf_token": csrf_token, "decision": "approve", "passcode": "wrong-pass"}).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", "Cookie": csrf_cookie, **fwd},
        )
        self.assertEqual(st, 401)
        csrf_cookie, csrf_token = self._extract_csrf(raw, hdrs)

        # Correct passcode -> 302 redirect with code + iss + state
        st, hdrs, _ = self.raw_request(
            "POST",
            "/oauth/authorize",
            body=urlencode({"csrf_token": csrf_token, "decision": "approve", "passcode": "mcp-secret-2027"}).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", "Cookie": csrf_cookie, **fwd},
        )
        self.assertEqual(st, 302)
        cb_parsed = urlparse(hdrs["location"])
        self.assertEqual(f"{cb_parsed.scheme}://{cb_parsed.netloc}{cb_parsed.path}", redirect_uri)
        cb_q = parse_qs(cb_parsed.query)
        self.assertEqual(cb_q["state"][0], "chatgpt-state-42")
        self.assertEqual(cb_q["iss"][0], "https://guides.example.com")
        code = cb_q["code"][0]

        # 6. Token exchange: wrong PKCE verifier fails; valid form-encoded exchange succeeds
        st, _, raw = self.raw_request(
            "POST",
            "/oauth/token",
            body=urlencode(
                {
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "client_id": cid,
                    "code_verifier": "wrong_verifier_0123456789abcdefghijklmnopqrstuvwxyz",
                }
            ).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", **fwd},
        )
        self.assertEqual(st, 400)
        self.assertEqual(json.loads(raw)["error"], "invalid_grant")

        st, hdrs, raw = self.raw_request(
            "POST",
            "/oauth/token",
            body=urlencode(
                {
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "client_id": cid,
                    "code_verifier": verifier,
                    "resource": "https://guides.example.com/mcp",
                }
            ).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", **fwd},
        )
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("pragma"), "no-cache")
        tok = json.loads(raw)
        access_1 = tok["access_token"]
        refresh_1 = tok["refresh_token"]
        self.assertEqual(tok["token_type"], "Bearer")

        # 7. Access token works on /mcp; replaying authorization code revokes token
        st, _, _ = self._mcp_rpc(access_1, "ping", extra_headers=fwd)
        self.assertEqual(st, 200)

        st, _, _ = self.raw_request(
            "POST",
            "/oauth/token",
            body=urlencode(
                {
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "client_id": cid,
                    "code_verifier": verifier,
                }
            ).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", **fwd},
        )
        self.assertEqual(st, 400)
        st, _, _ = self._mcp_rpc(access_1, "ping", extra_headers=fwd)
        self.assertEqual(st, 401)

        # 8. Logged-in browser session skips passcode on /oauth/authorize; test refresh rotation & replay revocation
        st, hdrs, _ = self.json_request("POST", "/api/login", {"passcode": "mcp-secret-2027"})
        self.assertEqual(st, 200)
        site_cookie = hdrs["set-cookie"].split(";", 1)[0]

        st, hdrs, raw = self.raw_request("GET", f"/oauth/authorize?{auth_qs}", headers={"Cookie": site_cookie, **fwd})
        self.assertEqual(st, 200)
        csrf_cookie, csrf_token = self._extract_csrf(raw, hdrs)
        st, hdrs, _ = self.raw_request(
            "POST",
            "/oauth/authorize",
            body=urlencode({"csrf_token": csrf_token, "decision": "approve"}).encode(),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Cookie": f"{site_cookie}; {csrf_cookie}",
                **fwd,
            },
        )
        self.assertEqual(st, 302)
        code2 = parse_qs(urlparse(hdrs["location"]).query)["code"][0]

        st, _, raw = self.raw_request(
            "POST",
            "/oauth/token",
            body=urlencode(
                {
                    "grant_type": "authorization_code",
                    "code": code2,
                    "redirect_uri": redirect_uri,
                    "client_id": cid,
                    "code_verifier": verifier,
                }
            ).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", **fwd},
        )
        self.assertEqual(st, 200)
        tok2 = json.loads(raw)
        rt_old = tok2["refresh_token"]

        # Refresh token rotation
        st, _, raw = self.raw_request(
            "POST",
            "/oauth/token",
            body=urlencode(
                {
                    "grant_type": "refresh_token",
                    "refresh_token": rt_old,
                    "client_id": cid,
                }
            ).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", **fwd},
        )
        self.assertEqual(st, 200)
        tok3 = json.loads(raw)
        self.assertNotEqual(tok3["refresh_token"], rt_old)
        st, _, _ = self._mcp_rpc(tok3["access_token"], "ping", extra_headers=fwd)
        self.assertEqual(st, 200)

        # Replaying rotated refresh token revokes the entire token family
        st, _, _ = self.raw_request(
            "POST",
            "/oauth/token",
            body=urlencode(
                {
                    "grant_type": "refresh_token",
                    "refresh_token": rt_old,
                    "client_id": cid,
                }
            ).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", **fwd},
        )
        self.assertEqual(st, 400)
        st, _, _ = self._mcp_rpc(tok3["access_token"], "ping", extra_headers=fwd)
        self.assertEqual(st, 401)

        # Deny flow returns error=access_denied
        st, hdrs, raw = self.raw_request("GET", f"/oauth/authorize?{auth_qs}", headers={"Cookie": site_cookie, **fwd})
        csrf_cookie, csrf_token = self._extract_csrf(raw, hdrs)
        st, hdrs, _ = self.raw_request(
            "POST",
            "/oauth/authorize",
            body=urlencode({"csrf_token": csrf_token, "decision": "deny"}).encode(),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Cookie": f"{site_cookie}; {csrf_cookie}",
                **fwd,
            },
        )
        self.assertEqual(st, 302)
        self.assertEqual(parse_qs(urlparse(hdrs["location"]).query)["error"][0], "access_denied")

    def test_oauth_cimd_discovery_and_ssrf_guard(self) -> None:
        from urllib.parse import parse_qs, urlencode, urlparse
        from mcp_oauth import is_public_https_url

        # Production CIMD SSRF guard rejects non-HTTPS, loopback, link-local, RFC1918 and bare roots
        self.assertFalse(is_public_https_url("http://chatgpt.com/oauth/client.json"))
        self.assertFalse(is_public_https_url("https://127.0.0.1/oauth/client.json"))
        self.assertFalse(is_public_https_url("https://169.254.169.254/latest/meta-data"))
        self.assertFalse(is_public_https_url("https://10.0.0.1/client.json"))
        self.assertFalse(is_public_https_url("https://chatgpt.com/"))

        cimd_id = "https://chatgpt.com/oauth/client.json"
        cb_uri = "https://chatgpt.com/connector_platform_oauth_redirect"
        self.cimd_docs[cimd_id] = (
            200,
            json.dumps(
                {
                    "client_id": cimd_id,
                    "client_name": "ChatGPT Official",
                    "redirect_uris": [cb_uri],
                    "token_endpoint_auth_method": "private_key_jwt",
                    "token_endpoint_auth_methods_supported": ["none", "private_key_jwt"],
                }
            ).encode("utf-8"),
        )
        verifier, challenge = self._pkce_pair()
        qs = urlencode(
            {
                "response_type": "code",
                "client_id": cimd_id,
                "redirect_uri": cb_uri,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
        st, hdrs, raw = self.raw_request("GET", f"/oauth/authorize?{qs}")
        self.assertEqual(st, 200)
        self.assertIn("ChatGPT Official", raw.decode("utf-8"))
        csrf_cookie, csrf_token = self._extract_csrf(raw, hdrs)
        st, hdrs, _ = self.raw_request(
            "POST",
            "/oauth/authorize",
            body=urlencode({"csrf_token": csrf_token, "decision": "approve", "passcode": "mcp-secret-2027"}).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", "Cookie": csrf_cookie},
        )
        self.assertEqual(st, 302)
        code = parse_qs(urlparse(hdrs["location"]).query)["code"][0]

        st, _, raw = self.raw_request(
            "POST",
            "/oauth/token",
            body=urlencode(
                {
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": cb_uri,
                    "client_id": cimd_id,
                    "code_verifier": verifier,
                }
            ).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(st, 200)
        access_tok = json.loads(raw)["access_token"]
        st, _, raw = self._mcp_rpc(access_tok, "tools/list")
        self.assertEqual(st, 200)
        tool_names = [t["name"] for t in json.loads(raw)["result"]["tools"]]
        self.assertIn("search", tool_names)
        self.assertIn("fetch", tool_names)
        self.assertIn("update_checklist", tool_names)

        # Revoke token via /oauth/revoke
        st, _, _ = self.raw_request(
            "POST",
            "/oauth/revoke",
            body=urlencode({"token": access_tok}).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(st, 200)
        st, _, _ = self._mcp_rpc(access_tok, "ping")
        self.assertEqual(st, 401)

    def test_mcp_protocol_static_tokens_and_all_tools(self) -> None:
        import subprocess

        # 1. Seed a library game + cached awards for library tool tests
        lib_game = self.app.library.db.create_manual_game(
            {
                "platform": "ps5",
                "title": "女神异闻录5 皇家版",
                "status": "playing",
                "ownership": "digital",
                "playtimeHours": 25.5,
                "guideId": "p5r",
                "notes": "刚打完鸭志田殿堂",
            }
        )
        self.app.library.db.save_cached_awards(
            lib_game["id"],
            "trophy",
            {
                "supported": True,
                "kind": "trophy",
                "summary": {"earned": 1, "total": 2, "progress": 50},
                "items": [
                    {"id": "t1", "name": "色欲之城，陷落", "description": "攻陷鸭志田殿堂", "type": "bronze", "earned": True},
                    {"id": "t2", "name": "传说中的怪盗", "description": "获得全部奖杯", "type": "platinum", "earned": False},
                ],
            },
        )

        # 2. Issue read-write and read-only static tokens (plus CLI smoke test)
        rw_tok_rec = self.app.mcp_oauth.create_static_token("ci-rw", scope_mode="readwrite")
        ro_tok_rec = self.app.mcp_oauth.create_static_token("ci-ro", scope_mode="read")
        rw_token = rw_tok_rec["token"]
        ro_token = ro_tok_rec["token"]

        cli_out = subprocess.check_output(
            [sys.executable, str(ROOT / "server" / "app.py"), "--data-dir", str(self.data_dir), "--list-mcp-tokens"],
            text=True,
        )
        self.assertIn("ci-rw", cli_out)
        self.assertNotIn(rw_token, cli_out)

        # 3. Protocol checks: GET /mcp -> 405, DELETE /mcp -> 204, initialize, notification -> 202, SSE Accept
        st, hdrs, _ = self.raw_request("GET", "/mcp", headers={"Authorization": f"Bearer {rw_token}"})
        self.assertEqual(st, 405)
        self.assertIn("POST", hdrs.get("allow", ""))

        st, _, _ = self.raw_request("DELETE", "/mcp", headers={"Authorization": f"Bearer {rw_token}"})
        self.assertEqual(st, 204)

        st, _, raw = self._mcp_rpc(
            rw_token,
            "initialize",
            {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "chatgpt", "version": "1.0"}},
        )
        self.assertEqual(st, 200)
        init_res = json.loads(raw)["result"]
        self.assertEqual(init_res["protocolVersion"], "2025-11-25")
        self.assertEqual(init_res["serverInfo"]["name"], "game-guides-hub")

        st, _, raw = self._mcp_rpc(rw_token, "notifications/initialized", req_id=None)
        self.assertEqual(st, 202)
        self.assertEqual(raw, b"")

        # SSE-only Accept header receives valid event-stream frame
        st, hdrs, raw = self._mcp_rpc(rw_token, "ping", extra_headers={"Accept": "text/event-stream"})
        self.assertEqual(st, 200)
        self.assertIn("text/event-stream", hdrs.get("content-type", ""))
        self.assertTrue(raw.decode("utf-8").startswith("event: message\ndata: "))

        # tools/list exposes all 12 tools with proper annotations
        st, _, raw = self._mcp_rpc(rw_token, "tools/list")
        tools = {t["name"]: t for t in json.loads(raw)["result"]["tools"]}
        self.assertEqual(len(tools), 12)
        self.assertTrue(tools["list_guides"]["annotations"]["readOnlyHint"])
        self.assertFalse(tools["update_checklist"]["annotations"]["readOnlyHint"])
        self.assertFalse(tools["update_library_game"]["annotations"]["readOnlyHint"])

        def call_tool(token: str, name: str, arguments: dict) -> tuple[int, dict, dict]:
            status, rh, body = self._mcp_rpc(token, "tools/call", {"name": name, "arguments": arguments})
            parsed = json.loads(body) if body else {}
            return status, rh, parsed

        def tool_json(token: str, name: str, arguments: dict) -> dict:
            status, _, parsed = call_tool(token, name, arguments)
            self.assertEqual(status, 200, f"{name} failed: {parsed}")
            res = parsed["result"]
            self.assertFalse(res.get("isError"), f"{name} returned tool error: {res}")
            return json.loads(res["content"][0]["text"])

        # 4. Read tools: list_guides, get_guide_overview (alias resolution), get_stage_guide, search_guides, search_dossier, get_progress
        guides_data = tool_json(rw_token, "list_guides", {})
        self.assertGreaterEqual(guides_data["total"], 8)

        overview = tool_json(rw_token, "get_guide_overview", {"game_id": "女神异闻录5 皇家版"})
        self.assertEqual(overview["game_id"], "p5r")
        self.assertIn("socialLinks", overview["dossier_sections"])
        self.assertGreaterEqual(len(overview["stages"]), 12)

        stage_data = tool_json(
            rw_token,
            "get_stage_guide",
            {"game_id": "p5r", "stage_id": "1", "section_query": "鸭志田殿堂", "max_chars": 2000},
        )
        self.assertEqual(stage_data["stage_id"], "01")
        self.assertIn("鸭志田", stage_data["markdown"])
        self.assertTrue(stage_data["pagination"]["has_more"])
        self.assertTrue(any(it["id"] == "p5r_s1_red" for it in stage_data["checklist"]))

        search_res = tool_json(rw_token, "search_guides", {"query": "红欲石", "game_id": "p5r"})
        self.assertGreater(search_res["returned"], 0)

        dos_toc = tool_json(rw_token, "search_dossier", {"game_id": "p5r"})
        self.assertIn("socialLinks", dos_toc["sections"])

        dos_hit = tool_json(rw_token, "search_dossier", {"game_id": "p5r", "section": "socialLinks", "query": "伊格尔"})
        self.assertGreaterEqual(dos_hit["returned"], 1)
        self.assertFalse(dos_hit["items"][0]["data"]["unlockChecked"])

        # 5. Write tool: update_checklist rejects hallucinated IDs atomically, commits valid IDs & syncs to web API
        st, _, err_rpc = call_tool(
            rw_token,
            "update_checklist",
            {
                "game_id": "p5r",
                "items": [
                    {"id": "p5r_s1_red", "checked": True},
                    {"id": "p5r_nonexistent_id", "checked": True},
                ],
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(err_rpc["result"]["isError"])
        checked_after_err, _ = self.app.db.get_game_progress("p5r")
        self.assertFalse(checked_after_err.get("p5r_s1_red", False))

        upd = tool_json(
            rw_token,
            "update_checklist",
            {
                "game_id": "p5r",
                "items": [{"id": "p5r_s1_red", "checked": True}, {"id": "p5r_s1_coop_auto", "checked": True}],
                "last_stage": "02",
            },
        )
        self.assertTrue(upd["ok"])
        self.assertEqual(upd["updated_count"], 2)
        self.assertEqual(upd["last_stage"], "02")

        # Verify web API and dossier immediately see the MCP write
        prog = tool_json(rw_token, "get_progress", {"game_id": "p5r", "stage_id": "01", "status": "checked"})
        checked_ids = {it["id"] for it in prog["items"]}
        self.assertIn("p5r_s1_red", checked_ids)
        dos_hit2 = tool_json(rw_token, "search_dossier", {"game_id": "p5r", "section": "socialLinks", "query": "伊格尔"})
        self.assertTrue(dos_hit2["items"][0]["data"]["unlockChecked"])

        # 6. Library tools: list_library_games, get_library_game_detail, update_library_game
        lib_list = tool_json(rw_token, "list_library_games", {"platform": "ps5", "has_guide": True})
        self.assertEqual(lib_list["returned"], 1)
        self.assertEqual(lib_list["games"][0]["id"], lib_game["id"])

        lib_detail = tool_json(rw_token, "get_library_game_detail", {"library_game_id": lib_game["id"], "award_filter": "unearned"})
        self.assertEqual(lib_detail["awards"]["returned"], 1)
        self.assertEqual(lib_detail["awards"]["items"][0]["id"], "t2")

        lib_upd = tool_json(
            rw_token,
            "update_library_game",
            {"library_game_id": lib_game["id"], "status": "completed", "notes": "已通关第三学期"},
        )
        self.assertEqual(lib_upd["game"]["status"], "completed")
        self.assertEqual(lib_upd["game"]["notes"], "已通关第三学期")

        # 7. ChatGPT Deep Research search & fetch
        dr_search = tool_json(rw_token, "search", {"query": "鸭志田"})
        dr_ids = [r["id"] for r in dr_search["results"]]
        self.assertIn("stage:p5r:01", dr_ids)

        dr_stage = tool_json(rw_token, "fetch", {"id": "stage:p5r:01"})
        self.assertEqual(dr_stage["id"], "stage:p5r:01")
        self.assertIn("鸭志田", dr_stage["text"])

        dr_lib = tool_json(rw_token, "fetch", {"id": f"library:{lib_game['id']}"})
        self.assertEqual(dr_lib["metadata"]["type"], "library")
        self.assertIn("已通关第三学期", dr_lib["text"])

        # 8. MCP Resources read
        st, _, raw = self._mcp_rpc(rw_token, "resources/read", {"uri": "guide://games/p5r/stages/01"})
        self.assertEqual(st, 200)
        self.assertIn("鸭志田", json.loads(raw)["result"]["contents"][0]["text"])

        # 9. Read-only static token allows reads, blocks writes with HTTP 403 insufficient_scope, and stops working once revoked
        _ = tool_json(ro_token, "list_guides", {})
        st, hdrs, _ = call_tool(ro_token, "update_checklist", {"game_id": "p5r", "items": [{"id": "p5r_s1_red", "checked": False}]})
        self.assertEqual(st, 403)
        self.assertIn('error="insufficient_scope"', hdrs.get("www-authenticate", ""))

        st, _, _ = call_tool(ro_token, "update_library_game", {"library_game_id": lib_game["id"], "status": "dropped"})
        self.assertEqual(st, 403)

        self.assertEqual(self.app.mcp_oauth.revoke_static_token(ro_tok_rec["id"]), 1)
        st, _, _ = self._mcp_rpc(ro_token, "ping")
        self.assertEqual(st, 401)

    def test_security_hardening_review_regressions(self) -> None:
        import base64
        import time as _time
        from urllib.parse import parse_qs, urlencode, urlparse
        from mcp_oauth import SlidingWindowLimiter, is_public_https_url, is_valid_redirect_uri, normalize_resource

        fwd = {"X-Forwarded-Proto": "https", "Host": "GUIDES.EXAMPLE.COM:443"}

        # 1. Discovery metadata & WWW-Authenticate include offline_access and revocation auth methods
        st, _, raw = self.raw_request("GET", "/.well-known/oauth-authorization-server", headers=fwd)
        self.assertEqual(st, 200)
        as_meta = json.loads(raw)
        self.assertEqual(as_meta["issuer"], "https://guides.example.com")
        self.assertIn("none", as_meta["revocation_endpoint_auth_methods_supported"])

        st, hdrs, _ = self.raw_request("POST", "/mcp", body=b"{}", headers={"Content-Type": "application/json", **fwd})
        self.assertEqual(st, 401)
        self.assertIn("offline_access", hdrs.get("www-authenticate", ""))
        self.assertEqual(hdrs.get("connection", "").lower(), "close")

        # 2. URI, SSRF & default-port normalization hardening
        self.assertFalse(is_valid_redirect_uri("https://chatgpt.com@evil.com/cb"))
        self.assertFalse(is_valid_redirect_uri("https://chatgpt.com/cb#"))
        self.assertFalse(is_valid_redirect_uri("https://chatgpt.com/cb\r\nX-Injected: 1"))
        self.assertFalse(is_public_https_url("https://chatgpt.com:8443/client.json"))
        self.assertFalse(is_public_https_url("https://100.64.0.1/client.json"))
        self.assertFalse(is_public_https_url("https://[::ffff:127.0.0.1]/client.json"))
        self.assertEqual(normalize_resource("HTTPS://Guides.Example.Com:443/mcp/"), "https://guides.example.com/mcp")

        # 3. Confidential client (client_secret_basic) + CSP allows HTTPS form redirect + malformed Basic -> 401 WWW-Authenticate
        cb_uri = "https://chatgpt.com/connector_platform_oauth_redirect"
        st, _, raw = self.json_request(
            "POST",
            "/oauth/register",
            {"client_name": "BasicClient", "redirect_uris": [cb_uri], "token_endpoint_auth_method": "client_secret_basic"},
        )
        self.assertEqual(st, 201)
        c_basic = json.loads(raw)
        cid_b, sec_b = c_basic["client_id"], c_basic["client_secret"]

        verifier, challenge = self._pkce_pair()
        qs_b = urlencode(
            {
                "response_type": "code",
                "client_id": cid_b,
                "redirect_uri": cb_uri,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "scope": "offline_access",
                "resource": "https://guides.example.com:443/mcp",
            }
        )
        st, hdrs, raw = self.raw_request("GET", f"/oauth/authorize?{qs_b}", headers=fwd)
        self.assertEqual(st, 200)
        self.assertIn("form-action 'self' https:", hdrs.get("content-security-policy", ""))
        csrf_c, csrf_t = self._extract_csrf(raw, hdrs)
        st, hdrs, _ = self.raw_request(
            "POST",
            "/oauth/authorize",
            body=urlencode({"csrf_token": csrf_t, "decision": "approve", "passcode": "mcp-secret-2027"}).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", "Cookie": csrf_c, **fwd},
        )
        self.assertEqual(st, 302)
        code_b = parse_qs(urlparse(hdrs["location"]).query)["code"][0]

        # Malformed Basic header (no colon) -> 401 + WWW-Authenticate: Basic
        bad_basic = base64.b64encode(b"nocolon").decode("ascii")
        st, hdrs, _ = self.raw_request(
            "POST",
            "/oauth/token",
            body=urlencode(
                {"grant_type": "authorization_code", "code": code_b, "redirect_uri": cb_uri, "code_verifier": verifier}
            ).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", "Authorization": f"Basic {bad_basic}", **fwd},
        )
        self.assertEqual(st, 401)
        self.assertIn("Basic", hdrs.get("www-authenticate", ""))

        # Valid Basic auth exchanges code (note scope is offline_access only)
        good_basic = base64.b64encode(f"{cid_b}:{sec_b}".encode("utf-8")).decode("ascii")
        st, _, raw = self.raw_request(
            "POST",
            "/oauth/token",
            body=urlencode(
                {"grant_type": "authorization_code", "code": code_b, "redirect_uri": cb_uri, "code_verifier": verifier}
            ).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded", "Authorization": f"Basic {good_basic}", **fwd},
        )
        self.assertEqual(st, 200)
        tok_b = json.loads(raw)["access_token"]

        # offline_access-only token is blocked from resources/list (403) and wrong resource host (401)
        st, _, _ = self._mcp_rpc(tok_b, "resources/list", extra_headers=fwd)
        self.assertEqual(st, 403)
        st, _, _ = self._mcp_rpc(tok_b, "ping", extra_headers={"X-Forwarded-Proto": "https", "Host": "other.example.com"})
        self.assertEqual(st, 401)

        # 4. Active clients with live tokens survive DCR pruning; DCR limiter throttles 201 bursts
        with self.app.mcp_oauth._lock, self.app.mcp_oauth._connect() as conn:
            self.app.mcp_oauth._prune_inactive_clients(conn, "dcr", 0, int(_time.time()))
        self.assertIsNotNone(self.app.mcp_oauth.get_or_resolve_client(cid_b))

        self.app.dcr_limiter = SlidingWindowLimiter(per_ip_limit=2, global_limit=10, window_seconds=60)
        for _ in range(2):
            st, _, _ = self.json_request("POST", "/oauth/register", {"redirect_uris": [cb_uri]})
            self.assertEqual(st, 201)
        st, hdrs, _ = self.json_request("POST", "/oauth/register", {"redirect_uris": [cb_uri]})
        self.assertEqual(st, 429)
        self.assertTrue(int(hdrs.get("retry-after", "0")) >= 1)

        # 5. Transfer-Encoding: chunked POST /mcp succeeds cleanly
        rw_tok = self.app.mcp_oauth.create_static_token("chunk-test", scope_mode="readwrite")["token"]
        rpc_bytes = json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}).encode("utf-8")
        chunked_payload = (
            f"{len(rpc_bytes[:10]):x}\r\n".encode()
            + rpc_bytes[:10]
            + b"\r\n"
            + f"{len(rpc_bytes[10:]):x}\r\n".encode()
            + rpc_bytes[10:]
            + b"\r\n0\r\n\r\n"
        )
        st, _, raw = self.raw_request(
            "POST",
            "/mcp",
            body=chunked_payload,
            headers={
                "Authorization": f"Bearer {rw_tok}",
                "Content-Type": "application/json",
                "Transfer-Encoding": "chunked",
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["id"], 9)

        # 6. Batch limit > 20 rejected
        oversized_batch = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(21)]
        st, _, raw = self.json_request(
            "POST", "/mcp", oversized_batch, headers={"Authorization": f"Bearer {rw_tok}"}
        )
        self.assertEqual(st, 400)
        self.assertEqual(json.loads(raw)["error"]["code"], -32600)

        # 7. Tool quality checks: oot-switch2 maxHearts, dossier systems dict, level-2 section_query includes ###, Deep Research hash URLs, strict arg types
        def call_raw(name: str, arguments: dict) -> dict:
            status, _, body = self._mcp_rpc(rw_tok, "tools/call", {"name": name, "arguments": arguments}, extra_headers=fwd)
            self.assertEqual(status, 200)
            return json.loads(body)["result"]

        # oot-switch2 maxHearts & null total on seedBag
        oot_ov = json.loads(call_raw("get_guide_overview", {"game_id": "oot-switch2"})["content"][0]["text"])
        oot_metrics = {m["key"]: m for m in oot_ov["metrics"]}
        self.assertEqual(oot_metrics["maxHearts"]["current"], 3)
        self.assertIsNone(oot_metrics["seedBag"]["total"])

        # dossier systems dictionary is searchable
        sys_res = json.loads(
            call_raw("search_dossier", {"game_id": "p5r", "section": "systems", "query": "twins"})["content"][0]["text"]
        )
        self.assertGreaterEqual(sys_res["returned"], 1)

        # section_query matching level-2 heading (## 1.2 ...) includes its child ### 4/18 subsections
        st_sec = json.loads(
            call_raw("get_stage_guide", {"game_id": "p5r", "stage_id": "01", "section_query": "1.2 自由行动解禁"})["content"][0]["text"]
        )
        self.assertIn("4/18", st_sec["markdown"])
        self.assertIn("4/20", st_sec["markdown"])

        # Deep Research URLs align with web/app.js hash router and library fetch rejects fuzzy match
        dr = json.loads(call_raw("search", {"query": "鸭志田"})["content"][0]["text"])
        stage_hit = next(r for r in dr["results"] if r["id"] == "stage:p5r:01")
        self.assertEqual(stage_hit["url"], "https://guides.example.com/#/p5r/01")

        self.app.library.db.create_manual_game({"platform": "ps5", "title": "Unique Fuzzy Guard Title"})
        self.assertTrue(call_raw("fetch", {"id": "library:Unique Fuzzy"})["isError"])

        # Strict parameter type guards (reject string "false", bool playtime_hours)
        self.assertTrue(call_raw("get_stage_guide", {"game_id": "p5r", "stage_id": "01", "include_checklist": "false"})["isError"])
        lib_g = self.app.library.db.list_games()[0]
        self.assertTrue(call_raw("update_library_game", {"library_game_id": lib_g["id"], "playtime_hours": True})["isError"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
