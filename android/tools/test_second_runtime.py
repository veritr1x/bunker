#!/usr/bin/env python3
"""The second screen's own page runtime (second_runtime.py, second_tabs.py): pages that only read, behind the
same private cookie rule as Pod Programs. Needs the Android Python requirements."""
import fcntl
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "android/app/src/main/python"))
import android_runtime  # noqa: E402
import second_runtime  # noqa: E402
from web import config  # noqa: E402

ORIGIN = "http://testserver"


def client(cookie="token"):
    from fastapi.testclient import TestClient
    c = TestClient(second_runtime.create_app("token", ORIGIN), follow_redirects=False)
    if cookie:
        c.cookies.set("lunar_second", cookie)
    return c


class Pages(unittest.TestCase):
    def test_opens_on_the_map(self):
        r = client().get("/")
        self.assertIn(r.status_code, (302, 307))
        self.assertEqual(r.headers["location"], "/second/map")

    def test_bunker_tab_offers_the_three_screens(self):
        r = client().get("/second/bunker")
        self.assertEqual(r.status_code, 200)
        for name in ("launcher", "programs", "archive"):
            self.assertIn(f"BunkerSecond.open('{name}')", r.text)
        for label in ("Launcher", "Pod Programs", "Archive"):
            self.assertIn(">" + label + "<", r.text)
        # the three tabs, Bunker the active one
        for tab in ("map", "battle", "bunker"):
            self.assertIn(f'href="/second/{tab}"', r.text)
        self.assertRegex(r.text, r'href="/second/bunker"[^>]*class="on"')
        self.assertNotIn("pods.second.", r.text)  # every key has its words

    def test_no_battle_yet(self):
        self.assertEqual(client().get("/second/state").json(), {"battle": False})

    def test_read_only_pages_revalidate_privately(self):
        response = client().get("/second/bunker")
        self.assertEqual(response.headers["cache-control"], "private, no-cache")
        self.assertRegex(response.headers["etag"], r'^"[0-9a-f]{64}"$')
        self.assertEqual(response.headers["vary"], "Cookie")
        cached = client().get("/second/bunker", headers={"If-None-Match": response.headers["etag"]})
        self.assertEqual(cached.status_code, 304)

    def test_only_the_versioned_stylesheet_can_be_reused_without_a_request(self):
        with client() as c:
            path = c.app.state.static_prefix + "/static/css/automata.css"
            self.assertIn(f'href="{path}"', c.get("/second/bunker").text)
            self.assertEqual(c.get(path).headers["cache-control"], "private, max-age=31536000, immutable")
            self.assertEqual(c.get("/static/css/automata.css").headers["cache-control"], "private, no-cache")
            self.assertEqual(c.get("/second/state").headers["cache-control"], "no-store")
            c.cookies.clear()
            self.assertEqual(c.get(path).status_code, 403)


class ReadOnly(unittest.TestCase):
    def test_nothing_accepts_a_change(self):
        for path in ("/", "/second/bunker", "/second/state", "/second/map"):
            for method in ("post", "put", "delete", "patch"):
                with self.subTest(path=path, method=method):
                    self.assertEqual(getattr(client(), method)(path).status_code, 405)

    def test_every_route_is_read_only(self):
        for route in second_runtime.create_app("token", ORIGIN).routes:
            self.assertLessEqual(set(getattr(route, "methods", None) or ()), {"GET", "HEAD"}, route.path)


class Private(unittest.TestCase):
    def test_without_the_cookie(self):
        self.assertEqual(client(cookie=None).get("/second/bunker").status_code, 403)

    def test_with_another_cookie(self):
        self.assertEqual(client(cookie="guess").get("/second/state").status_code, 403)

    def test_from_another_host(self):
        self.assertEqual(client().get("/second/state", headers={"host": "example.com"}).status_code, 403)


class PrepareTogether(unittest.TestCase):
    """Pod Programs and the second screen each prepare the game's tables in their own process: never at once."""

    def test_waits_for_the_other_process(self):
        folder = Path(tempfile.mkdtemp())
        outcome = []

        def prepare():
            try:
                android_runtime.prepare_data()
                outcome.append("prepared")
            except FileNotFoundError:
                outcome.append("no master data")

        with mock.patch.object(config, "DATA_DIR", folder), \
                mock.patch.object(config, "find_master_data_bin", lambda: folder / "missing.bin.e"):
            with open(folder / "prepare.lock", "w") as other:
                fcntl.flock(other, fcntl.LOCK_EX)
                thread = threading.Thread(target=prepare)
                thread.start()
                thread.join(.3)
                self.assertEqual(outcome, [])  # still waiting
                fcntl.flock(other, fcntl.LOCK_UN)
            thread.join(5)
        self.assertEqual(outcome, ["no master data"])


if __name__ == "__main__":
    unittest.main()
