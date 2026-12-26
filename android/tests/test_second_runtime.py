"""The second screen's own page runtime (second_runtime.py, second_tabs.py): pages that only read, behind the same private cookie rule as Pod Programs.

Needs the uv environment.
"""

try:
    import fcntl
except ImportError:  # Windows has no fcntl; the file-locking test is Unix-only.
    fcntl = None  # type: ignore[assignment]
import hashlib
import re
import threading

import android_runtime
import pytest
import second_runtime
from fastapi.testclient import TestClient
from lunar_base.web import config

ORIGIN = "http://testserver"


@pytest.fixture
def client():
    def make_client(cookie="token"):
        c = TestClient(second_runtime.create_app("token", ORIGIN), follow_redirects=False)
        if cookie:
            c.cookies.set("lunar_second", cookie)
        return c

    return make_client


class TestPages:
    def test_opens_on_the_map(self, client):
        r = client().get("/")
        assert r.status_code in (302, 307)
        assert r.headers["location"] == "/second/map"

    def test_bunker_tab_offers_the_three_screens(self, client):
        r = client().get("/second/bunker")
        assert r.status_code == 200
        for name in ("launcher", "programs", "archive"):
            assert f"BunkerSecond.open('{name}')" in r.text
        for label in ("Launcher", "Pod Programs", "Archive"):
            assert ">" + label + "<" in r.text
        # the three tabs, Bunker the active one
        for tab in ("map", "battle", "bunker"):
            assert f'href="/second/{tab}"' in r.text
        assert re.search(r'href="/second/bunker"[^>]*class="on"', r.text)
        assert "pods.second." not in r.text  # every key has its words

    def test_no_battle_yet(self, client):
        assert client().get("/second/state").json() == {"battle": False}

    def test_pages_never_cache(self, client):
        assert client().get("/second/bunker").headers["cache-control"] == "no-store"

    def test_only_the_versioned_stylesheet_can_be_reused_without_a_request(self, client):
        with client() as c:
            path = c.app.state.static_prefix + "/static/css/automata.css"
            assert f'href="{path}"' in c.get("/second/bunker").text
            assert c.get(path).headers["cache-control"] == "private, max-age=31536000, immutable"
            assert c.get("/static/css/automata.css").headers["cache-control"] == "private, no-cache"
            assert c.get("/second/state").headers["cache-control"] == "no-store"
            c.cookies.clear()
            assert c.get(path).status_code == 403


class TestReadOnly:
    @pytest.mark.parametrize(
        ("path", "method"),
        [
            pytest.param(path, method, id=f"{method}-{path.strip('/').replace('/', '-') or 'root'}")
            for path in ("/", "/second/bunker", "/second/state", "/second/map")
            for method in ("post", "put", "delete", "patch")
        ],
    )
    def test_nothing_accepts_a_change(self, client, path, method):
        assert getattr(client(), method)(path).status_code == 405

    def test_every_route_is_read_only(self):
        for route in second_runtime.create_app("token", ORIGIN).routes:
            assert set(getattr(route, "methods", None) or ()) <= {"GET", "HEAD"}, route.path


class TestPrivate:
    def test_without_the_cookie(self, client):
        assert client(cookie=None).get("/second/bunker").status_code == 403

    def test_with_another_cookie(self, client):
        assert client(cookie="guess").get("/second/state").status_code == 403

    def test_from_another_host(self, client):
        assert client().get("/second/state", headers={"host": "example.com"}).status_code == 403


class TestPrepareTogether:
    """Pod Programs and the second screen each prepare the game's tables in their own process: never at once."""

    @pytest.mark.skipif(fcntl is None, reason="needs Unix fcntl file locking")
    def test_waits_for_the_other_process(self, tmp_path, monkeypatch):
        folder = tmp_path
        outcome = []

        def prepare():
            try:
                android_runtime.prepare_data()
                outcome.append("prepared")
            except FileNotFoundError:
                outcome.append("no master data")

        monkeypatch.setattr(config, "DATA_DIR", folder)
        monkeypatch.setattr(config, "find_master_data_bin", lambda: folder / "missing.bin.e")
        with (folder / "prepare.lock").open("w") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            thread = threading.Thread(target=prepare)
            thread.start()
            thread.join(0.3)
            assert outcome == []  # still waiting
            fcntl.flock(other, fcntl.LOCK_UN)
        thread.join(5)
        assert outcome == ["no master data"]


class TestFingerprintsKept:
    """A file is read once for its fingerprint, in this run and the next (the phone starts anew at every opening)."""

    @pytest.fixture(autouse=True)
    def _kept(self, tmp_path, monkeypatch):
        self.kept = tmp_path / "fingerprints.json"
        self.file = tmp_path / "master.bin"
        self.file.write_bytes(b"one")
        monkeypatch.setattr(android_runtime, "_fingerprints", {"path": self.kept, "kept": None})
        self.read = []
        real = android_runtime.pod_file_cache.sha256
        monkeypatch.setattr(android_runtime.pod_file_cache, "sha256", lambda stream: self.read.append(1) or real(stream))

    def next_run(self):
        android_runtime._fingerprints["kept"] = None
        android_runtime.pod_file_cache._values.clear()

    def test_next_run_does_not_read_the_file_again(self):
        first = android_runtime.fingerprint(self.file)
        assert first == hashlib.sha256(b"one").hexdigest()
        self.next_run()
        assert android_runtime.fingerprint(self.file) == first
        assert len(self.read) == 1

    def test_changed_file_is_read_again(self):
        android_runtime.fingerprint(self.file)
        self.file.write_bytes(b"other")
        self.next_run()
        assert android_runtime.fingerprint(self.file) == hashlib.sha256(b"other").hexdigest()
        assert len(self.read) == 2

    def test_damaged_record_is_ignored(self):
        self.kept.write_text('{"x": 1, "' + str(self.file).replace("\\", "\\\\") + '": ["no", 5]}', encoding="utf-8")
        assert android_runtime.fingerprint(self.file) == hashlib.sha256(b"one").hexdigest()
        self.kept.write_text("not json", encoding="utf-8")
        self.next_run()
        assert android_runtime.fingerprint(self.file) == hashlib.sha256(b"one").hexdigest()

    def test_without_a_place_to_keep_them_nothing_is_written(self, monkeypatch):
        monkeypatch.setattr(android_runtime, "_fingerprints", {"path": None, "kept": None})
        assert android_runtime.fingerprint(self.file) == hashlib.sha256(b"one").hexdigest()
        assert not self.kept.exists()
