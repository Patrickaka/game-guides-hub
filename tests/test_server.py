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

    def request(self, method: str, path: str, body=None, cookie: str | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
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

        st, _, _ = self.request("GET", "/content/oot-switch2/assets/stage02-map1.jpg")
        self.assertEqual(st, 303)

        # 3. Wrong passcode rejected
        st, _, _ = self.request("POST", "/api/login", {"passcode": "wrong-pass"})
        self.assertEqual(st, 401)

        # 4. Login on Device A & Device B
        cookie_a = self.login_cookie()
        cookie_b = self.login_cookie()

        # 5. Bootstrap returns oot-switch2 with stages 01 & 02
        st, _, raw = self.request("GET", "/api/bootstrap", cookie=cookie_a)
        self.assertEqual(st, 200)
        boot = json.loads(raw)
        self.assertEqual(len(boot["games"]), 1)
        game = boot["games"][0]
        self.assertEqual(game["id"], "oot-switch2")
        self.assertEqual([s["id"] for s in game["publishedStages"]], ["01", "02"])
        self.assertEqual(len(game["allChecklist"]), 50)  # 24 (Stage 1) + 26 (Stage 2)

        # 6. Fetch Stage 2 & watercolor JPEG map assets
        st, _, raw = self.request("GET", "/api/games/oot-switch2/stages/02", cookie=cookie_a)
        self.assertEqual(st, 200)
        s2 = json.loads(raw)
        self.assertEqual(len(s2["stage"]["checklist"]), 26)

        st, headers, raw = self.request("GET", "/content/oot-switch2/assets/stage02-map1.jpg", cookie=cookie_a)
        self.assertEqual(st, 200)
        self.assertIn("image/jpeg", headers.get("Content-Type", ""))
        self.assertTrue(raw.startswith(b"\xff\xd8\xff"))

        for asset_name in ("stage01-map1.jpg", "stage01-map2.jpg"):
            st, headers, raw = self.request("GET", f"/content/oot-switch2/assets/{asset_name}", cookie=cookie_a)
            self.assertEqual(st, 200)
            self.assertIn("image/jpeg", headers.get("Content-Type", ""))
            self.assertTrue(raw.startswith(b"\xff\xd8\xff"))

        # 7. Device A checks items -> Device B polls and sees them
        st, _, raw = self.request(
            "POST",
            "/api/progress/oot-switch2",
            {
                "items": [
                    {"id": "oot_s1_g1", "checked": True},
                    {"id": "oot_s2_g5", "checked": True},
                    {"id": "oot_s2_i1", "checked": True},
                ],
                "lastStage": "02",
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
        self.assertEqual(prog_b["lastStage"], "02")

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
