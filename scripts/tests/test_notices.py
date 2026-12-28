"""Tests for notices.py: fetching and syncing the pinned notice pack."""

import hashlib
import json
import zipfile

import notices
import pytest


class TestFetchTest:
    @pytest.fixture(autouse=True)
    def fetch_dir(self, tmp_path):
        self.dir = tmp_path
        self.pack = tmp_path / "published.zip"
        self.pack.write_bytes(b"PK notice pack")
        self.lock = tmp_path / "notices.lock.json"
        self.lock.write_text(
            json.dumps(
                {"url": self.pack.as_uri(), "size": self.pack.stat().st_size, "sha256": hashlib.sha256(self.pack.read_bytes()).hexdigest()}
            )
        )
        self.out = tmp_path / "inputs/bunker-notices.zip"

    def test_downloads_and_checks_the_pinned_pack(self):
        assert notices.fetch(self.lock, self.out) == self.out
        assert self.out.read_bytes() == b"PK notice pack"

    def test_keeps_a_matching_copy(self):
        notices.fetch(self.lock, self.out)
        self.pack.unlink()  # A second fetch must not need the network.
        assert notices.fetch(self.lock, self.out).read_bytes() == b"PK notice pack"

    def test_refuses_a_different_file(self):
        lock = json.loads(self.lock.read_text())
        lock["sha256"] = "0" * 64
        self.lock.write_text(json.dumps(lock))
        with pytest.raises(RuntimeError, match="does not match"):
            notices.fetch(self.lock, self.out)
        assert not self.out.exists()


class TestSyncedTest:
    """fetch_synced: the pinned pack, kept as fetched, and a copy synced to the summon rules."""

    @pytest.fixture(autouse=True)
    def synced_dir(self, tmp_path):
        d = self.dir = tmp_path
        body = (
            '<h3>Summons Details</h3><div class="information_table"><table><tbody>'
            "<tr><td>10x summon</td><td>3,000 gems</td><td>—</td></tr></tbody></table></div>"
        )
        self.pack = d / "published.zip"
        with zipfile.ZipFile(self.pack, "w") as z:
            z.writestr(
                "notices.json", json.dumps({"version": 1, "gacha": {"186": 1500000186}, "notices": [{"id": 1500000186, "body": body}]})
            )
        self.lock = d / "notices.lock.json"
        self.lock.write_text(
            json.dumps(
                {"url": self.pack.as_uri(), "size": self.pack.stat().st_size, "sha256": hashlib.sha256(self.pack.read_bytes()).hexdigest()}
            )
        )
        self.rules = d / "rules.json"
        self.rules.write_text(json.dumps({"rules": {"186": {"steps": [{"cur": "paid", "draws": 10, "price": 3000}]}}, "new": []}))
        self.pinned, self.out = d / "inputs/pinned.zip", d / "inputs/bunker-notices.zip"

    def body(self):
        with zipfile.ZipFile(self.out) as z:
            return json.loads(z.read("notices.json"))["notices"][0]["body"]

    def test_panel_media_preserves_good_originals_and_replaces_html(self):
        root = "web/web/images/common/"
        png = b"\x89PNG\r\n\x1a\n"
        wav = b"RIFF0000WAVEdata"
        with zipfile.ZipFile(self.pack, "a") as z:
            z.writestr("web/css/main.bundle.css", "")
            z.writestr("web/images/common/button/webview_parts_btn_back.png", png + b"back")
            z.writestr("web/audio/se_ui_panel_panelopen.wav", wav)
            z.writestr("web/audio/se_ui_common_panelopen.wav", b"<!doctype html>")
            z.writestr(root + "header_rhombus.png", b"<!doctype html>")
            z.writestr(root + "header_gradation_01.png", png + b"original")
        repaired = notices.web_repairs(self.pack)
        assert repaired["web/audio/se_ui_common_panelopen.wav"] == wav
        assert repaired[root + "button/btn_history_back.png"] == png + b"back"
        assert repaired[root + "information/img_ui_swiper_arrow.png"].startswith(png)
        assert repaired[root + "header_rhombus.png"].startswith(png)
        assert root + "header_gradation_01.png" not in repaired

    def test_the_build_gets_the_synced_copy(self):
        assert notices.fetch_synced(self.lock, self.pinned, self.out, self.rules) == self.out
        assert "3,000 paid gems" in self.body()
        assert self.pinned.read_bytes() == self.pack.read_bytes()  # kept as published
        # Unchanged pack and rules: nothing is written again, and nothing downloaded.
        self.pack.unlink()
        written = self.out.stat().st_mtime_ns
        notices.fetch_synced(self.lock, self.pinned, self.out, self.rules)
        assert self.out.stat().st_mtime_ns == written
        # New rules: synced again.
        self.rules.write_text(json.dumps({"rules": {"186": {"steps": [{"cur": "paid", "draws": 10, "price": 1500}]}}, "new": []}))
        notices.fetch_synced(self.lock, self.pinned, self.out, self.rules)
        assert "1,500 paid gems" in self.body()

    def test_jp_art_updates_without_downloading_or_duplicating_an_entry(self, monkeypatch):
        art = self.dir / "quest_art"
        art.mkdir()
        manifest = (notices.QUEST_ART / "home_banners.json").read_bytes()
        (art / "home_banners.json").write_bytes(manifest)
        homes = {name for name in json.loads(manifest).values() if name.endswith(".png")}
        assert len(homes) == 14
        names = homes | {f"event_banner_{n}.png" for n in (518, 529, 533)}
        images = {name: (notices.QUEST_ART / name).read_bytes() for name in names}
        for name, data in images.items():
            (art / name).write_bytes(data)
        monkeypatch.setattr(notices, "QUEST_ART", art)
        with zipfile.ZipFile(self.pack, "a") as z:
            z.writestr("web/bunker/banners/ja/event_banner_518.png", b"previous")
            z.writestr("web/bunker/banners/ja/home_event_994.png", b"previous")
        lock = json.loads(self.lock.read_text())
        lock.update(size=self.pack.stat().st_size, sha256=notices._sha256(self.pack))
        self.lock.write_text(json.dumps(lock))
        notices.fetch_synced(self.lock, self.pinned, self.out, self.rules)
        self.pack.unlink()
        original = self.out.read_bytes()
        with zipfile.ZipFile(self.out) as z:
            for name, data in images.items():
                path = "web/bunker/banners/ja/" + name
                assert z.namelist().count(path) == 1
                assert z.read(path) == data
        for name in ("event_banner_518.png", "home_event_994.png"):
            (art / name).write_bytes(b"updated")
            notices.fetch_synced(self.lock, self.pinned, self.out, self.rules)
            with zipfile.ZipFile(self.out) as z:
                assert z.read("web/bunker/banners/ja/" + name) == b"updated"
            (art / name).write_bytes(images[name])
        notices.fetch_synced(self.lock, self.pinned, self.out, self.rules)
        assert self.out.read_bytes() == original

    def test_a_copy_fetched_before_needs_no_download(self):
        self.out.parent.mkdir(parents=True)
        self.out.write_bytes(self.pack.read_bytes())  # what fetch() used to leave
        self.pack.unlink()
        notices.fetch_synced(self.lock, self.pinned, self.out, self.rules)
        assert self.pinned.is_file()
        assert "3,000 paid gems" in self.body()
