"""Rebuilding the installed iOS app into an IPA with a newer Bunker (bunker_ios_update.build_ipa)."""

import hashlib
import io
import os
import plistlib
import zipfile
from pathlib import Path

import assemble_apk
import bunker_ios_update
import guerrilla_unlock
import ios_regions
import pytest
from text_buffer import patch_words


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestBuildIpa:
    @pytest.fixture(autouse=True)
    def _build_ipa(self, tmp_path, monkeypatch):
        self.work = tmp_path
        self.app = self.work / "NieR.app"
        with (write(self.app / "Info.plist", b"") or (self.app / "Info.plist")).open("wb") as f:
            plistlib.dump(
                {
                    "CFBundleIdentifier": "org.example.nier",
                    "BunkerVersion": "1.0.0",
                    "LunarPortOffset": 3,
                    "UIRequiresFullScreen": True,
                },
                f,
            )
        write(self.app / "NieR", "game executable")
        write(self.app / "Data/data.unity3d", "game data")
        write(self.app / "_CodeSignature/CodeResources", "old signature")
        write(self.app / "embedded.mobileprovision", "old profile")
        # Adjust's start at offset 16 of a small stand-in library (the real one is 100 MB).
        self.unity = b"patched unity..." + (0xA9BD57F6).to_bytes(4, "little") + b"rest"
        monkeypatch.setattr(bunker_ios_update, "unity_sites", lambda: ((16, 0xA9BD57F6, 0xD65F03C0),))
        monkeypatch.setattr(ios_regions, "library_story_sites", lambda region: ())
        write(self.app / "Frameworks/UnityFramework.framework/UnityFramework", self.unity)
        write(self.app / "Frameworks/UnityFramework.framework/_CodeSignature/CodeResources", "sig")
        write(self.app / "Frameworks/LunarTear.framework/LunarTear", "old launcher")
        write(self.app / "Frameworks/LunarTear.framework/build.json", '{"version": "1.0.0", "gamePatch": 1}')
        write(self.app / "Frameworks/LunarTear.framework/20240404193219.bin.e", "patched master")
        write(self.app / "Frameworks/LunarTear.framework/original-master.bin.e", "original master")
        write(self.app / "Frameworks/Python.framework/Python", "old python")
        write(self.app / "Frameworks/old.module.framework/old.module", "old module")
        write(self.app / "Frameworks/old.module.framework/old.module.origin", "python/x.fwork")
        write(self.app / "python/app/old.py", "old code")
        write(self.app / "notices.zip", "old notices")
        self.framework_zip = self.work / "framework.zip"
        with zipfile.ZipFile(self.framework_zip, "w") as z:
            binary = zipfile.ZipInfo("LunarTear.framework/LunarTear")
            binary.external_attr = 0o100755 << 16
            z.writestr(binary, "new launcher")
            z.writestr("LunarTear.framework/build.json", '{"version": "1.1.0", "gamePatch": 1}')
        self.python_zip = self.work / "python.zip"
        with zipfile.ZipFile(self.python_zip, "w") as z:
            z.writestr("Frameworks/Python.framework/Python", "new python")
            z.writestr("Frameworks/new.module.framework/new.module", "new module")
            z.writestr("Frameworks/new.module.framework/new.module.origin", "python/y.fwork")
            z.writestr("python/app/new.py", "new code")
        self.output = self.work / "Bunker-1.1.0.ipa"

    def build(self, sha_framework=None, sha_python=None):
        return bunker_ios_update.build_ipa(
            self.app,
            self.framework_zip,
            self.python_zip,
            sha_framework or sha(self.framework_zip),
            sha_python or sha(self.python_zip),
            self.output,
            lambda m: None,
        )

    def test_files_dated_before_1980_are_kept(self):
        # Installed from an IPA dated 1980-01-01 00:00 in a time zone east of the device's: 1979 here.
        os.utime(self.app / "NieR", (0, 0))
        self.build()
        with zipfile.ZipFile(self.output) as z:
            assert z.getinfo("Payload/NieR.app/NieR").date_time[0] == 1980
            assert z.read("Payload/NieR.app/NieR") == b"game executable"

    def test_changed_files_are_dated_now(self):
        # Dated 1980-01-01 00:00 (ZipInfo's default), they made the next update fail.
        write(self.app / "Data/globalgamemanagers", b"head\x01\0\0\0\x2b\0\0\0https://api.uca.cloud.unity3d.com/v1/events\0tail")
        self.build()
        with zipfile.ZipFile(self.output) as z:
            for name in ("Info.plist", "Data/globalgamemanagers"):
                assert z.getinfo("Payload/NieR.app/" + name).date_time[0] >= 2026, name

    def test_keeps_the_installed_notices(self):
        self.build()
        with zipfile.ZipFile(self.output) as z:
            assert z.read("Payload/NieR.app/notices.zip") == b"old notices"

    def test_replaces_the_notices_with_a_new_pack(self):
        pack = self.work / "new-notices.zip"
        pack.write_bytes(b"new notices")
        bunker_ios_update.build_ipa(
            self.app,
            self.framework_zip,
            self.python_zip,
            sha(self.framework_zip),
            sha(self.python_zip),
            self.output,
            lambda m: None,
            pack,
            sha(pack),
        )
        with zipfile.ZipFile(self.output) as z:
            assert z.read("Payload/NieR.app/notices.zip") == b"new notices"
            assert z.namelist().count("Payload/NieR.app/notices.zip") == 1
            assert plistlib.loads(z.read("Payload/NieR.app/Info.plist"))["BunkerNotices"] == sha(pack)

    def test_damaged_notices_are_refused(self):
        pack = self.work / "new-notices.zip"
        pack.write_bytes(b"new notices")
        with pytest.raises(RuntimeError, match="damaged"):
            bunker_ios_update.build_ipa(
                self.app,
                self.framework_zip,
                self.python_zip,
                sha(self.framework_zip),
                sha(self.python_zip),
                self.output,
                lambda m: None,
                pack,
                "0" * 64,
            )

    def test_ipa_has_new_bunker_and_same_game(self):
        assert self.build() == str(self.output)
        with zipfile.ZipFile(self.output) as z:
            names = set(z.namelist())
            app = "Payload/NieR.app/"
            assert z.read(app + "NieR") == b"game executable"
            assert z.read(app + "Data/data.unity3d") == b"game data"
            assert (
                z.read(app + "Frameworks/UnityFramework.framework/UnityFramework")
                == self.unity[:16] + (0xD65F03C0).to_bytes(4, "little") + b"rest"
            )
            assert z.read(app + "Frameworks/LunarTear.framework/LunarTear") == b"new launcher"
            assert z.read(app + "Frameworks/Python.framework/Python") == b"new python"
            assert z.read(app + "Frameworks/new.module.framework/new.module") == b"new module"
            assert z.read(app + "python/app/new.py") == b"new code"
            for gone in [
                "_CodeSignature/CodeResources",
                "embedded.mobileprovision",
                "python/app/old.py",
                "Frameworks/old.module.framework/old.module",
                "Frameworks/UnityFramework.framework/_CodeSignature/CodeResources",
            ]:
                assert app + gone not in names
            assert z.getinfo(app + "Frameworks/LunarTear.framework/LunarTear").external_attr >> 16 == 0o100755
            info = plistlib.loads(z.read(app + "Info.plist"))
        assert info["BunkerVersion"] == "1.1.0"
        assert info["CFBundleIdentifier"] == "org.example.nier"
        assert info["LunarPortOffset"] == 3

    def test_quick_action_icon_goes_beside_the_app(self):
        # iOS looks up the quick action's template image in the app's own folder.
        with zipfile.ZipFile(self.framework_zip, "a") as z:
            z.writestr("LunarTear.framework/BunkerEmblem@2x.png", "emblem 2x")
            z.writestr("LunarTear.framework/BunkerEmblem@3x.png", "emblem 3x")
        self.build()
        with zipfile.ZipFile(self.output) as z:
            app = "Payload/NieR.app/"
            assert z.read(app + "BunkerEmblem@2x.png") == b"emblem 2x"
            assert z.read(app + "BunkerEmblem@3x.png") == b"emblem 3x"
            assert len([n for n in z.namelist() if n == app + "BunkerEmblem@3x.png"]) == 1

    def test_master_data_stays(self):
        # Release bundles never hold master data; the player's own copy stays in the framework.
        self.build()
        with zipfile.ZipFile(self.output) as z:
            framework = "Payload/NieR.app/Frameworks/LunarTear.framework/"
            assert z.read(framework + "20240404193219.bin.e") == b"patched master"
            assert z.read(framework + "original-master.bin.e") == b"original master"

    def test_leftover_partial_is_removed_on_failure(self):
        with pytest.raises(RuntimeError):
            self.build(sha_python="0" * 64)
        assert not self.output.with_name(self.output.name + ".partial").exists()

    def test_damaged_download_is_refused(self):
        with pytest.raises(RuntimeError, match="damaged"):
            self.build(sha_framework="0" * 64)
        assert not self.output.exists()

    def test_game_patch_change_needs_web_builder(self):
        with zipfile.ZipFile(self.framework_zip, "w") as z:
            z.writestr("LunarTear.framework/LunarTear", "new launcher")
            z.writestr("LunarTear.framework/build.json", '{"version": "1.1.0", "gamePatch": 2}')
        with pytest.raises(RuntimeError, match="web builder"):
            self.build()

    def test_turns_unity_connect_and_analytics_off(self):
        settings = b"head\x01\0\0\0\x2b\0\0\0https://api.uca.cloud.unity3d.com/v1/events\0tail"
        write(self.app / "Data/globalgamemanagers", settings)
        self.build()
        with zipfile.ZipFile(self.output) as z:
            assert z.read("Payload/NieR.app/Data/globalgamemanagers") == settings.replace(b"\x01", b"\0", 1)
            info = plistlib.loads(z.read("Payload/NieR.app/Info.plist"))
        for key, value in bunker_ios_update.SDK_SWITCHES.items():
            assert info[key] is value, key
        assert "UIRequiresFullScreen" not in info  # Stage Manager may resize the game
        assert info["NSLocalNetworkUsageDescription"] == bunker_ios_update.LOCAL_NETWORK["NSLocalNetworkUsageDescription"]


def patch_bytes(data, sites=None):
    out = io.BytesIO()
    bunker_ios_update.patch_unity(io.BytesIO(data), out, sites)
    return out.getvalue()


class TestUnityPatch:
    def test_an_update_makes_the_same_changes_as_a_new_build(self, tmp_path):
        # An app built before a change (the 999-day cap, the guerrilla button) gets it on its next update.
        ipa = Path(__file__).resolve().parents[2] / "inputs/game-3.7.1.ipa"
        if not ipa.is_file():
            pytest.skip("needs inputs/game-3.7.1.ipa")
        with zipfile.ZipFile(ipa) as z:
            original = bytearray(z.read("Payload/NieR.app/" + bunker_ios_update.UNITY))
        original[guerrilla_unlock.MENU_BUTTON : guerrilla_unlock.MENU_BUTTON + 4] = (0xD65F03C0).to_bytes(4, "little")  # lunar-scripts
        updated = patch_bytes(bytes(original))
        built = tmp_path / "UnityFramework"
        built.write_bytes(original)
        patch_words(built, bunker_ios_update.unity_sites() + ios_regions.library_story_sites("global"), "0x{offset:X}")
        assert updated == built.read_bytes()
        assert patch_bytes(updated) == updated  # Already changed is fine.

    def test_unknown_binary_is_refused(self):
        with pytest.raises(RuntimeError, match=r"3\.7\.1 UnityFramework"):
            patch_bytes(b"\0" * 0x18F2000, bunker_ios_update.ADJUST_SITES)
        with pytest.raises(RuntimeError, match="too short"):
            patch_bytes(b"\0" * 16, bunker_ios_update.ADJUST_SITES)


class TestUnityConnect:
    def test_game_settings_match_android(self):
        root = Path(__file__).resolve().parents[2]
        ipa, apk = root / "inputs/game-3.7.1.ipa", root / "inputs/game-3.7.1.apk"
        if not ipa.is_file() or not apk.is_file():
            pytest.skip("needs inputs/game-3.7.1.ipa and .apk")
        with zipfile.ZipFile(ipa) as z:
            original = z.read("Payload/NieR.app/" + bunker_ios_update.SETTINGS)
        patched = bunker_ios_update.patch_unity_connect(original)
        assert sum(a != b for a, b in zip(original, patched, strict=False)) == 1
        assert bunker_ios_update.patch_unity_connect(patched) == patched
        assert assemble_apk.patch_unity_connect(original) == patched
        with zipfile.ZipFile(apk) as z:
            android = z.read(assemble_apk.SETTINGS)
        assert bunker_ios_update.patch_unity_connect(android) == assemble_apk.patch_unity_connect(android)
