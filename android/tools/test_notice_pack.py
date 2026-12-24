"""Tests for notice_pack's zip entries and hashing."""

import hashlib
import io
import json
import zipfile

import build_info
import notice_pack
import pytest

CARD_PATH = "web/images/en/operations/panel_mission/8/page1/card/" + "ab" * 32
WEB_APP_FILES = {
    "notices.json": "{}",
    "web/default_page.html": "<!doctype html>",
    "web/main/main.bundle.js": "var a;",
    "web/npm/vue2-perfect-scrollbar@1.5.0/dist/vue2-perfect-scrollbar.css": "",
    CARD_PATH: b"\xff\xd8\xff",
    "web/audio/se_ui_common_ok.wav": b"RIFF",
    "web/images/common/icon/gem_icon.png": b"\x89PNG",
}


def pack(folder, files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    path = folder / "notices.zip"
    path.write_bytes(buf.getvalue())
    return path


class TestNoticePack:
    @pytest.fixture
    def web_app_entries(self, tmp_path):
        path = pack(tmp_path, WEB_APP_FILES)
        return {n: c for n, _, c in notice_pack.entries(path)}

    def test_entries_go_under_assets_notices(self, tmp_path):
        path = pack(tmp_path, {"notices.json": json.dumps({"version": 1, "notices": []}), "img/ab_1.webp": b"RIFF"})
        assert sorted(n for n, _, _ in notice_pack.entries(path)) == ["assets/notices/img/ab_1.webp", "assets/notices/notices.json"]

    def test_images_are_stored_and_the_index_compressed(self, tmp_path):
        path = pack(tmp_path, {"notices.json": "{}", "img/a.webp": b"RIFF"})
        kinds = {n: c for n, _, c in notice_pack.entries(path)}
        assert kinds["assets/notices/img/a.webp"] == zipfile.ZIP_STORED
        assert kinds["assets/notices/notices.json"] == zipfile.ZIP_DEFLATED

    def test_sha256(self, tmp_path):
        path = pack(tmp_path, {"notices.json": "{}"})
        assert notice_pack.sha256(path) == hashlib.sha256(path.read_bytes()).hexdigest()

    def test_describe_records_the_pack(self):
        companion = zipfile.ZipFile(io.BytesIO(b"PK\x05\x06" + b"\0" * 18))
        assert "notices" not in build_info.describe(companion, 1, 0)
        assert build_info.describe(companion, 1, 0, notices="abc")["notices"] == "abc"

    def test_carries_the_web_app(self, web_app_entries):
        """The official web app (web/...) for the Anecdotes' panel mission page."""
        assert web_app_entries["assets/notices/web/main/main.bundle.js"] == zipfile.ZIP_DEFLATED

    @pytest.mark.parametrize(
        "stored",
        [
            pytest.param(CARD_PATH, id="panel-card"),
            pytest.param("web/audio/se_ui_common_ok.wav", id="sound"),
            pytest.param("web/images/common/icon/gem_icon.png", id="icon"),
        ],
    )
    def test_web_app_assets_are_stored(self, web_app_entries, stored):
        assert web_app_entries["assets/notices/" + stored] == zipfile.ZIP_STORED, stored

    @pytest.mark.parametrize(
        "bad",
        [
            pytest.param("web/../lib/x.so", id="parent-traversal"),
            pytest.param("web/a b.js", id="space-in-name"),
            pytest.param("webx/a.js", id="wrong-prefix"),
        ],
    )
    def test_rejects_bad_web_paths(self, tmp_path, bad):
        with pytest.raises(ValueError, match="Unexpected file in the notice pack"):
            list(notice_pack.entries(pack(tmp_path, {"notices.json": "{}", bad: b"x"})))

    @pytest.mark.parametrize(
        "bad",
        [
            pytest.param({"img/a.webp": b"x"}, id="image-without-index"),
            pytest.param({"notices.json": "{}", "../evil.so": b"x"}, id="parent-traversal"),
            pytest.param({"notices.json": "{}", "lib/arm64-v8a/x.so": b"x"}, id="native-library"),
            pytest.param({"notices.json": "{}", "img/a.png": b"x"}, id="png-image"),
        ],
    )
    def test_rejects_other_files(self, tmp_path, bad):
        with pytest.raises(ValueError, match=r"not a notice pack|Unexpected file in the notice pack"):
            list(notice_pack.entries(pack(tmp_path, bad)))
