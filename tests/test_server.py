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

        # 3. Wrong passcode rejected
        st, _, _ = self.request("POST", "/api/login", {"passcode": "wrong-pass"})
        self.assertEqual(st, 401)

        # 4. Login on Device A & Device B
        cookie_a = self.login_cookie()
        cookie_b = self.login_cookie()

        # 5. Bootstrap returns both oot-switch2 and infinity-nikki with published stages & map hashes
        st, _, raw = self.request("GET", "/api/bootstrap", cookie=cookie_a)
        self.assertEqual(st, 200)
        boot = json.loads(raw)
        games_by_id = {g["id"]: g for g in boot["games"]}
        self.assertIn("oot-switch2", games_by_id)
        self.assertIn("infinity-nikki", games_by_id)

        game = games_by_id["oot-switch2"]
        self.assertEqual([s["id"] for s in game["publishedStages"]], ["01", "02", "03", "04"])
        self.assertEqual(len(game["allChecklist"]), 104)  # 24 (S1) + 26 (S2) + 30 (S3) + 24 (S4)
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

        # 5b. Authenticated index.html injects versioned hashes on static CSS/JS/hero & supports 304
        st, _, raw = self.request("GET", "/", cookie=cookie_a)
        self.assertEqual(st, 200)
        html_text = raw.decode("utf-8")
        self.assertIn("/static/styles.css?v=", html_text)
        self.assertIn("/static/app.js?v=", html_text)
        self.assertIn("/static/home-hero.webp?v=", html_text)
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

        # 5c. Game cover WebP assets get immutable cache & 304
        for gid, gobj in (("oot-switch2", game), ("infinity-nikki", nikki)):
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
        self.assertEqual(len(s2["stage"]["checklist"]), 26)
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
        self.assertEqual(len(s4["stage"]["checklist"]), 24)
        self.assertEqual(len(s4["stage"]["maps"]), 3)
        for idx, expected_file in enumerate(("stage04-map1.webp", "stage04-map2.webp", "stage04-map3.webp")):
            self.assertEqual(s4["stage"]["maps"][idx]["file"], expected_file)
            self.assertTrue(s4["stage"]["maps"][idx].get("hash"))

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
