#!/usr/bin/env python3
"""Pod Programs on a computer for the devices that play on it (desktop_runtime.py --listen): the pages answer by
any name without the cookie, a change must still come from the pages themselves, the Archive's links lead to its
port and the second screen's pages are there.

Needs fastapi and httpx (the Android Python requirements) and the prepared Tools sources (scripts/prepare.py).
"""
from pathlib import Path
import sys, tempfile, unittest

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))


class Served(unittest.TestCase):
    def setUp(self):
        import android_runtime
        self.runtime = android_runtime
        self.dir = tempfile.TemporaryDirectory()
        work = Path(self.dir.name)
        android_runtime.configure(work / "saves", work / "server", work / "tools", lambda *a: "{}", print)

    def tearDown(self):
        self.dir.cleanup()

    def client(self, served, base="http://192.168.1.5:8090"):
        from fastapi.testclient import TestClient
        app = self.runtime.create_app("token", "http://127.0.0.1:8888", served=served)
        return app, TestClient(app, base_url=base)

    def test_without_listen_the_app_is_made_as_before(self):
        # reincomp's players replace create_app with one that takes (token, origin) only.
        source = (root / "overlays/python/desktop_runtime.py").read_text()
        self.assertIn("create_app(token, url, served=True) if listen else android_runtime.create_app(token, url)", source)

    def test_any_name_reaches_the_pages_without_the_cookie(self):
        _, phone = self.client(False)
        self.assertEqual(phone.get("/bunker/state").status_code, 403)  # on a phone, as before
        for base in ("http://192.168.1.5:8090", "http://127.0.0.1:8090", "http://studio.lan:8090"):
            self.assertEqual(self.client(True, base)[1].get("/bunker/state").status_code, 200, base)

    def test_a_change_must_come_from_the_pages_themselves(self):
        _, c = self.client(True)
        self.assertEqual(c.post("/backups/create", headers={"Origin": "http://evil.example"}).status_code, 403)
        self.assertEqual(c.post("/backups/create", headers={"Origin": "http://127.0.0.1:8090"}).status_code, 403)
        self.assertNotEqual(c.post("/nothing", headers={"Origin": "http://192.168.1.5:8090"}).status_code, 403)

    def test_the_archive_and_the_second_screen_are_served_beside(self):
        import android_archive
        import desktop_runtime
        from fastapi import FastAPI
        app, c = self.client(True)
        served, make = [], android_archive.create_app
        android_archive.create_app = lambda *a, **k: served.append(k) or FastAPI()
        serve, desktop_runtime._serve = desktop_runtime._serve, lambda *a: None
        try:
            desktop_runtime.serve_others(app, self.dir.name + "/saves", self.dir.name + "/server", self.dir.name + "/tools", "127.0.0.1", 0)
        finally:
            android_archive.create_app, desktop_runtime._serve = make, serve
        self.assertEqual(served, [{"served": True}])
        r = c.get("/bunker/archive/records?tab=weapons&q=Fang", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertRegex(r.headers["location"], r"^http://192\.168\.1\.5:\d+/records\?tab=weapons&q=Fang$")
        paths = {route.path for route in app.routes}
        self.assertTrue({"/second/map", "/second/battle", "/second/bunker"} <= paths)


class Arguments(unittest.TestCase):
    def test_pod_programs_and_the_archive_follow_the_servers_port_offset(self):
        import desktop_runtime
        base = ["--data", "d", "--assets", "a", "--tools", "t", "--control", "c"]
        args = desktop_runtime.arguments(base + ["--listen", "0.0.0.0", "--port-offset", "7"])[1]
        self.assertEqual((args.listen, args.port_offset), ("0.0.0.0", 7))
        self.assertEqual(desktop_runtime.arguments(base)[1].listen, "")


if __name__ == "__main__":
    unittest.main()
