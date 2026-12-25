"""Tests for release_assets.py: release bundles, update.json and changelog notes."""

import hashlib
import json
import zipfile
from pathlib import Path

import build_info
import pytest
import release_assets

ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class TestMake:
    @pytest.fixture(autouse=True)
    def release_work(self, tmp_path):
        self.work = tmp_path
        self.apk = tmp_path / "app-debug.apk"
        with zipfile.ZipFile(self.apk, "w") as z:
            z.writestr("AndroidManifest.xml", "m")
            z.writestr("classes.dex", "d")
            z.writestr("lib/arm64-v8a/liblunar.so", "l")
            z.writestr("assets/lunar/bunker-version.txt", "1.2.3\n")
            z.writestr("res/x.png", "unrelated")
        self.framework = tmp_path / "LunarTear.framework"
        self.framework.mkdir()
        (self.framework / "LunarTear").write_text("bin")
        (self.framework / "build.json").write_text('{"version": "1.2.3"}')
        self.python = tmp_path / "python-bundle"
        (self.python / "python").mkdir(parents=True)
        (self.python / "python/a.py").write_text("x")
        self.out = tmp_path / "dist"

    def test_makes_bundles_and_update_json(self):
        update = release_assets.make("1.2.3", self.apk, self.framework, self.python, self.out)
        names = sorted(p.name for p in self.out.iterdir())
        assert names == ["bunker-android-1.2.3.zip", "bunker-ios-framework-1.2.3.zip", "bunker-ios-python-1.2.3.zip", "update.json"]
        assert json.loads((self.out / "update.json").read_text()) == update
        assert update["version"] == "1.2.3"
        assert update["gamePatch"] == build_info.GAME_PATCH
        for key, name in [
            ("android", "bunker-android-1.2.3.zip"),
            ("iosFramework", "bunker-ios-framework-1.2.3.zip"),
            ("iosPython", "bunker-ios-python-1.2.3.zip"),
        ]:
            path = self.out / name
            assert update["assets"][key] == {"name": name, "size": path.stat().st_size, "sha256": sha256(path)}
        with zipfile.ZipFile(self.out / "bunker-android-1.2.3.zip") as z:
            assert "assets/lunar/bunker-version.txt" in z.namelist()
            assert "res/x.png" not in z.namelist()
        with zipfile.ZipFile(self.out / "bunker-ios-framework-1.2.3.zip") as z:
            assert "LunarTear.framework/LunarTear" in z.namelist()

    def test_includes_the_notice_pack(self):
        pack = self.work / "bunker-notices.zip"
        with zipfile.ZipFile(pack, "w") as z:
            z.writestr("notices.json", "{}")
        update = release_assets.make("1.2.3", self.apk, self.framework, self.python, self.out, notices=pack)
        digest = sha256(pack)
        name = f"bunker-notices-{digest[:12]}.zip"
        assert update["assets"]["notices"] == {"name": name, "size": pack.stat().st_size, "sha256": digest}
        assert (self.out / name).read_bytes() == pack.read_bytes()
        assert "noticePack" not in update["assets"]  # no web app: one pack for every launcher

    def test_a_pack_with_the_web_app_goes_only_to_launchers_that_take_it(self):
        # Launchers before 1.4 accept only notices.json and img/ in the pack they
        # update with ("notices"); 1.4 and later take the whole pack ("noticePack").
        # One file: an older launcher finds no "notices" and keeps the pack it has.
        pack = self.work / "bunker-notices.zip"
        with zipfile.ZipFile(pack, "w") as z:
            z.writestr("notices.json", "{}")
            z.writestr("img/a.webp", b"RIFF")
            z.writestr("web/default_page.html", "<!doctype html>")
        update = release_assets.make("1.2.3", self.apk, self.framework, self.python, self.out, notices=pack)
        full = update["assets"]["noticePack"]
        assert full["sha256"] == sha256(pack)
        assert (self.out / full["name"]).read_bytes() == pack.read_bytes()
        assert "notices" not in update["assets"]
        assert sorted(p.name for p in self.out.glob("bunker-notices-*.zip")) == [full["name"]]

    def test_refuses_a_notice_pack_android_launchers_would_refuse(self):
        # Android launchers check every file of the pack they update with (notice_pack.py on the phone).
        pack = self.work / "bunker-notices.zip"
        with zipfile.ZipFile(pack, "w") as z:
            z.writestr("notices.json", "{}")
            z.writestr("banners/en/event_banner_900.astc", b"x")
        with pytest.raises(ValueError, match=r"banners/en/event_banner_900\.astc"):
            release_assets.make("1.2.3", self.apk, self.framework, self.python, self.out, notices=pack)

    def test_refuses_master_data(self):
        (self.framework / "20240404193219.bin.e").write_text("master")
        with zipfile.ZipFile(self.apk, "a") as z:
            z.writestr("assets/lunar/original-master.bin.e", "master")
        update = release_assets.make("1.2.3", self.apk, self.framework, self.python, self.out)
        for asset in update["assets"].values():
            with zipfile.ZipFile(self.out / asset["name"]) as z:
                assert not any(n.endswith(".bin.e") for n in z.namelist()), asset["name"]

    def test_refuses_mismatched_version(self):
        with pytest.raises(ValueError, match="Bundles are version"):
            release_assets.make("9.9.9", self.apk, self.framework, self.python, self.out)


class TestChangelog:
    TEXT = (
        "# Changelog\n\nIntro.\n\n## 1.1.0 (2026-11-01)\n\nNew.\n\n### Area\n- thing\n\n"
        "## 1.0.0 (2026-10-15)\n\nFirst.\n\n## 2026-10-15\n\n### Old\n- x\n"
    )

    def test_section(self):
        assert release_assets.changelog_section(self.TEXT, "1.1.0") == "New.\n\n### Area\n- thing"
        # A release's notes run to the previous release, dated sections included.
        assert release_assets.changelog_section(self.TEXT, "1.0.0") == "First.\n\n## 2026-10-15\n\n### Old\n- x"

    def test_wrapped_lines_are_joined(self):
        # GitHub release notes break lines where the file does; the file wraps at ~76 columns.
        text = (
            "## 1.2.0 (2026-11-01)\n\nA paragraph that\nwraps here.\n\n### Area\n- A bullet that\n"
            "  wraps twice\n  here. [abc1234]\n"
            "- Next bullet.\n\n```sh\nkeep\nthese\n```\n"
            "\n## 1.1.0 (2026-10-01)\n"
        )
        assert (
            release_assets.changelog_section(text, "1.2.0")
            == "A paragraph that wraps here.\n\n### Area\n- A bullet that wraps twice here. [abc1234]\n"
            "- Next bullet.\n\n```sh\nkeep\nthese\n```"
        )

    def test_wrapped_numbers_are_not_list_items(self):
        source = "- Open until\n  2099. [3e4ea8b]\n- Import revision\n  0. [cdb901d]\n\n1. Open\n2. Save"
        assert release_assets.unwrap(source) == "- Open until 2099. [3e4ea8b]\n- Import revision 0. [cdb901d]\n\n1. Open\n2. Save"

    def test_missing_section(self):
        with pytest.raises(ValueError, match=r"no section for 2\.0\.0"):
            release_assets.changelog_section(self.TEXT, "2.0.0")

    def test_downloads_name_the_exe(self):
        text = release_assets.downloads("1.3.0")
        assert "`Bunker-1.3.0.exe`" in text
        assert "update.json" in text

    def test_downloads_name_the_linux_builds(self):
        text = release_assets.downloads("1.3.0")
        assert "`Bunker-1.3.0-linux-x86_64`" in text
        assert "`Bunker-1.3.0-linux-arm64`" in text
        assert "Waydroid" in text
