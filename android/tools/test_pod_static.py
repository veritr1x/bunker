"""Cache only reusable assets, with a fresh URL for each packaged UI."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urljoin

from fastapi import FastAPI, Response
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "android/app/src/main/python"))
import pod_static  # noqa: E402


class StaticAssets(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.web = Path(temp.name) / "web"
        self.archive = Path(temp.name) / "archive"
        for path in (self.web / "css/test.css", self.web / "fonts/test.woff2",
                     self.archive / "viewer.js", self.archive / "vendor/module.js"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"one")

    def serve(self):
        app = FastAPI()
        app.mount("/static", StaticFiles(directory=self.web))
        prefix = pod_static.mount(app, self.web, self.archive)

        @app.middleware("http")
        async def cache(request, call_next):
            response = await call_next(request)
            pod_static.cache_headers(request, response)
            return response

        @app.api_route("/{rest:path}", methods=["GET", "POST"])
        def other(rest):
            if rest.endswith("missing"):
                return Response(status_code=404)
            return Response("sample", headers={"Cache-Control": "private, max-age=86400"})

        return prefix, TestClient(app)

    def test_relative_fonts_and_modules_share_the_revision(self):
        prefix, client = self.serve()
        css = prefix + "/static/css/test.css"
        viewer = prefix + "/archive-static/viewer.js"
        font = urljoin(css, "../fonts/test.woff2")
        for url in (css, font, viewer, urljoin(viewer, "./vendor/module.js")):
            for method in ("GET", "HEAD"):
                with self.subTest(url=url, method=method):
                    response = client.request(method, url)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers["cache-control"], "private, max-age=31536000, immutable")
        self.assertEqual(client.get(font).headers["content-type"], "font/woff2")
        legacy = client.get("/static/css/test.css")
        self.assertEqual(legacy.headers["cache-control"], "private, no-cache")
        self.assertEqual(client.get("/static/css/test.css", headers={"If-None-Match": legacy.headers["etag"]}).status_code, 304)

    def test_changed_contents_invalidate_even_when_size_stays_the_same(self):
        original, _ = self.serve()
        self.assertEqual(self.serve()[0], original)
        for path in (self.web / "fonts/test.woff2", self.archive / "vendor/module.js", self.web / "css/test.css"):
            path.write_bytes(b"two")
            updated, _ = self.serve()
            self.assertNotEqual(updated, original)
            original = updated

    def test_dynamic_responses_writes_and_errors_never_persist(self):
        prefix, client = self.serve()
        for url in ("/", "/bunker/state", "/users", "/program-stats/example", "/patcher/content/item",
                    "/media/missing", prefix + "/static/missing", "/static/missing"):
            with self.subTest(url=url):
                self.assertEqual(client.get(url).headers["cache-control"], "no-store")
        for url in ("/media/image/thumb/a", "/program-art/banner/1", "/patcher/calendar/art?path=a",
                    "/decks/portrait/1.png", "/decks/icon/companion/1.png"):
            with self.subTest(url=url):
                self.assertEqual(client.get(url).headers["cache-control"], "private, max-age=86400")
                self.assertEqual(client.post(url).headers["cache-control"], "no-store")


if __name__ == "__main__":
    unittest.main()
