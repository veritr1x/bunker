"""Cache only reusable assets, with a fresh URL for each packaged UI."""

import os
import time
from pathlib import Path
from urllib.parse import urljoin

import pod_static
import pytest
from bunker_http import static
from fastapi import FastAPI, Response
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

# It starts its own server: scripts/unit_tests.py runs it outside the side-by-side processes.
pytestmark = pytest.mark.serial

ROOT = Path(__file__).resolve().parents[2]


class TestStaticAssets:
    @pytest.fixture(autouse=True)
    def _static_assets(self, tmp_path):
        self.web = tmp_path / "web"
        self.archive = tmp_path / "archive"
        for path in (
            self.web / "css/test.css",
            self.web / "fonts/test.woff2",
            self.archive / "viewer.js",
            self.archive / "vendor/module.js",
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"one")

    @pytest.fixture
    def serve(self, _static_assets):
        def make():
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

        return make

    def test_relative_fonts_and_modules_share_the_revision(self, serve):
        prefix, client = serve()
        css = prefix + "/static/css/test.css"
        viewer = prefix + "/archive-static/viewer.js"
        font = urljoin(css, "../fonts/test.woff2")
        for url in (css, font, viewer, urljoin(viewer, "./vendor/module.js")):
            for method in ("GET", "HEAD"):
                response = client.request(method, url)
                assert response.status_code == 200
                assert response.headers["cache-control"] == "private, max-age=31536000, immutable"
        assert client.get(font).headers["content-type"] == "font/woff2"
        legacy = client.get("/static/css/test.css")
        assert legacy.headers["cache-control"] == "private, no-cache"
        assert client.get("/static/css/test.css", headers={"If-None-Match": legacy.headers["etag"]}).status_code == 304

    def test_changed_contents_invalidate_even_when_size_stays_the_same(self, serve):
        original, _ = serve()
        assert serve()[0] == original
        for path in (self.web / "fonts/test.woff2", self.archive / "vendor/module.js", self.web / "css/test.css"):
            path.write_bytes(b"two")
            updated, _ = serve()
            assert updated != original
            original = updated

    def test_a_file_rewritten_within_one_tick_of_the_file_clock_is_seen(self):
        path = self.web / "css/test.css"
        before, stamp = static._file_digest(path), path.stat().st_mtime_ns
        path.write_bytes(b"two")
        os.utime(path, ns=(stamp, stamp))  # the same size and the same time, as two quick writes can leave it
        assert static._file_digest(path) != before

    def test_only_a_settled_file_is_remembered(self):
        fresh, settled = self.web / "css/test.css", self.web / "fonts/test.woff2"
        long_ago = time.time_ns() - 60_000_000_000
        os.utime(settled, ns=(long_ago, long_ago))
        digests = {path: static._file_digest(path) for path in (fresh, settled)}
        assert settled in static._digests
        assert fresh not in static._digests
        assert static._file_digest(settled) == digests[settled]

    @pytest.mark.parametrize(
        "url",
        [
            pytest.param("/", id="root"),
            pytest.param("/bunker/state", id="bunker-state"),
            pytest.param("/users", id="users"),
            pytest.param("/program-stats/example", id="program-stats"),
            pytest.param("/patcher/content/item", id="patcher-content"),
            pytest.param("/media/missing", id="media-missing"),
            pytest.param("/static/missing", id="static-missing"),
        ],
    )
    def test_dynamic_responses_writes_and_errors_never_persist(self, serve, url):
        _, client = serve()
        assert client.get(url).headers["cache-control"] == "no-store"

    def test_prefixed_missing_static_response_never_persists(self, serve):
        prefix, client = serve()
        assert client.get(prefix + "/static/missing").headers["cache-control"] == "no-store"

    @pytest.mark.parametrize(
        "url",
        [
            pytest.param("/media/image/thumb/a", id="media-thumb"),
            pytest.param("/program-art/banner/1", id="program-banner"),
            pytest.param("/patcher/calendar/art?path=a", id="calendar-art"),
            pytest.param("/decks/portrait/1.png", id="deck-portrait"),
            pytest.param("/decks/icon/companion/1.png", id="companion-icon"),
        ],
    )
    def test_cacheable_art_responses_are_private_for_a_day(self, serve, url):
        _, client = serve()
        assert client.get(url).headers["cache-control"] == "private, max-age=86400"
        assert client.post(url).headers["cache-control"] == "no-store"
