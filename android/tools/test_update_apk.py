"""Rebuilding an installed Bunker APK with a newer launcher (assemble_apk.update)."""

import hashlib
import io
import json
import os
import re
import struct
import sys
import tempfile
import types
import zipfile
from pathlib import Path
from typing import ClassVar

import assemble_apk
import axml
import build_info
import bunker_update
import notice_pack
import privacy
import pytest
from axml import Attr, Document, Element
from test_privacy import elf

ROOT = Path(__file__).resolve().parents[2]
GAME_APK = Path(os.environ.get("BUNKER_GLOBAL_APK", ROOT / "inputs/game-3.7.1.apk"))
COMPANION_APK = ROOT / "android/app/build/outputs/apk/debug/app-debug.apk"
MASTER = "assets/lunar/20240404193219.bin.e"
SETTINGS = b"prefix" + b"\x01\0\0\0\x2b\0\0\0https://api.uca.cloud.unity3d.com/v1/events" + b"suffix"
UNITY_CONNECT_URL = b"\x2b\0\0\0https://api.uca.cloud.unity3d.com/v1/events"


def manifests():
    if GAME_APK.is_file() and COMPANION_APK.is_file():
        with zipfile.ZipFile(GAME_APK) as g, zipfile.ZipFile(COMPANION_APK) as c:
            return g.read("AndroidManifest.xml"), c.read("AndroidManifest.xml")

    # CI exercises update/signing with synthetic manifests and ELF instructions.
    def named(tag, name, children=()):
        return Element(tag, [Attr.string("name", name, assemble_apk.NAME)], children)

    game = Element(
        "manifest",
        children=[
            Element("uses-sdk"),
            *(named("uses-permission", name) for name in sorted(privacy.AD_PERMISSIONS)),
            named("uses-permission", "android.permission.INTERNET"),
            Element(
                "application",
                children=[
                    named(
                        "activity",
                        ".GameActivity",
                        [Element("intent-filter", children=[named("category", "android.intent.category.LAUNCHER")])],
                    ),
                    named("receiver", "com.adjust.sdk.AdjustReferrerReceiver"),
                    named("provider", "com.google.firebase.provider.FirebaseInitProvider"),
                    *(named("provider", name) for name in assemble_apk.SDK_PROVIDERS),
                ],
            ),
        ],
    )
    # The launcher's shape as the real companion has it: the launcher entry and the
    # game-process provider, which a second copy relabels and renames.
    companion = Element(
        "manifest",
        children=[
            Element(
                "application",
                children=[
                    named(
                        "activity",
                        "org.veritr1x.bunker.MainActivity",
                        [
                            Element(
                                "intent-filter",
                                children=[
                                    named("action", "android.intent.action.MAIN"),
                                    named("category", "android.intent.category.LAUNCHER"),
                                ],
                            )
                        ],
                    ),
                    Element(
                        "provider",
                        [
                            Attr.string("name", "org.veritr1x.bunker.GameProcessProvider", assemble_apk.NAME),
                            Attr.string("authorities", "org.veritr1x.bunker.lunar_loopback", assemble_apk.AUTHORITIES),
                        ],
                    ),
                ],
            )
        ],
    )
    game.set(Attr("package", ns=None, raw=assemble_apk.PACKAGE))
    game.set(Attr.string("versionName", "3.7.1", 0x0101021C))
    return tuple(axml.serialize(Document(root, [("android", axml.ANDROID_NS, 0)])) for root in (game, companion))


class UpdateFiles:
    @pytest.fixture(autouse=True)
    def update_files(self):
        self.t = tempfile.TemporaryDirectory()
        try:
            self.work = Path(self.t.name)
            self.game_manifest, self.companion_manifest = manifests()
            self.game_library = bytes(elf()[0]) + b"unrelated local-server patch"
            yield
        finally:
            self.t.cleanup()

    def installed(self, *, library=None, compression=zipfile.ZIP_STORED, settings=SETTINGS, **info_changes):
        info = {
            "version": "1.0.0",
            "gamePatch": build_info.GAME_PATCH,
            "portOffset": 0,
            "gameDex": 1,
            "bunkerLibs": ["lib/arm64-v8a/liblunar.so", "lib/arm64-v8a/libold.so"],
        }
        info.update(info_changes)
        path = self.work / "installed.apk"
        with zipfile.ZipFile(path, "w") as z:
            if GAME_APK.is_file():
                with zipfile.ZipFile(GAME_APK) as original:
                    resources = original.read("resources.arsc")
            else:
                pool = axml._encode_pool([], True)
                types, keys = axml._encode_pool(["string"], True), axml._encode_pool([], True)
                header = struct.pack("<HHII", 0x0200, 288, 288 + len(types) + len(keys), 0x7F)
                header += "game".encode("utf-16-le").ljust(256, b"\0")
                header += struct.pack("<5I", 288, 1, 288 + len(types), 0, 0)
                package = header + types + keys
                resources = struct.pack("<HHII", 2, 12, 12 + len(pool) + len(package), 1) + pool + package
            z.writestr("resources.arsc", resources)
            z.writestr("AndroidManifest.xml", b"patched manifest, replaced by the update")
            z.writestr("classes.dex", b"game dex")
            z.writestr(assemble_apk.LIB, self.game_library if library is None else library, compress_type=compression)
            z.writestr(assemble_apk.SETTINGS, settings)
            z.writestr("assets/bin/Data/a", b"game data")
            z.writestr("classes2.dex", b"old launcher dex")
            z.writestr("lib/arm64-v8a/liblunar.so", b"old server")
            z.writestr("lib/arm64-v8a/libold.so", b"dropped library")
            z.writestr("assets/chaquopy/old.zip", b"old python")
            z.writestr(MASTER, b"patched master")
            z.writestr("assets/lunar/original-master.bin.e", b"original master")
            z.writestr("assets/lunar/LUNAR_TEAR_LICENSE.txt", b"license")
            z.writestr("assets/lunar/game-manifest.xml", self.game_manifest)
            z.writestr("assets/lunar/build.json", json.dumps(info))
            z.writestr("META-INF/CERT.RSA", b"old signature")
            z.writestr("assets/notices/notices.json", b"old notices")
            z.writestr("assets/notices/img/old.webp", b"old image")
        return path

    def notice_pack(self):
        path = self.work / "notices.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("notices.json", b"new notices")
            z.writestr("img/new.webp", b"new image")
        return path

    def companion(self):
        path = self.work / "bundle.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("AndroidManifest.xml", self.companion_manifest)
            z.writestr("classes.dex", b"new launcher dex")
            z.writestr("lib/arm64-v8a/liblunar.so", b"new server")
            z.writestr("lib/arm64-v8a/libnew.so", b"new library")
            z.writestr("assets/chaquopy/new.zip", b"new python")
            z.writestr("assets/lunar/bunker-version.txt", b"1.1.0\n")
            z.writestr(build_info.COMPANION_PATCH_ENTRY, str(build_info.GAME_PATCH))
        return path


class TestUpdate(UpdateFiles):
    def test_update_replaces_bunker_files_keeps_game(self):
        out = self.work / "out.apk"
        info = assemble_apk.update(self.installed(), self.companion(), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            names = set(z.namelist())
            for name, data in [
                ("classes.dex", b"game dex"),
                (assemble_apk.LIB, privacy.patch_library(self.game_library)),
                ("assets/bin/Data/a", b"game data"),
                (MASTER, b"patched master"),
                ("assets/lunar/original-master.bin.e", b"original master"),
                ("assets/lunar/game-manifest.xml", self.game_manifest),
                ("classes2.dex", b"new launcher dex"),
                ("lib/arm64-v8a/liblunar.so", b"new server"),
                ("lib/arm64-v8a/libnew.so", b"new library"),
                ("assets/chaquopy/new.zip", b"new python"),
            ]:
                assert z.read(name) == data, name
            for gone in ["lib/arm64-v8a/libold.so", "assets/chaquopy/old.zip", "META-INF/CERT.RSA"]:
                assert gone not in names
            manifest = z.read("AndroidManifest.xml")
            assert manifest != b"patched manifest, replaced by the update"
            assert "org.veritr1x.bunker".encode("utf-16-le") in manifest
            assert z.read(assemble_apk.SETTINGS) == assemble_apk.patch_unity_connect(SETTINGS)
            root = axml.parse(manifest).root
            assert root.get("versionCode").data == 1_001_000
            assert root.get("versionName").raw == "3.7.1"
            assert not privacy.AD_PERMISSIONS.intersection(x.get("name").raw for x in root.find_all("uses-permission"))
            app = root.find_all("application")[0]
            assert not privacy.TRACKING_RECEIVERS.intersection(x.get("name").raw for x in app.find_all("receiver"))
            flags = {x.get("name").raw: x.get("value") for x in app.find_all("meta-data")}
            for name, enabled in assemble_apk.SDK_SWITCHES:
                assert bool(flags[name].data) == enabled, name
            written = json.loads(z.read("assets/lunar/build.json"))
        assert written == info
        assert info["version"] == "1.1.0"
        assert info["gameDex"] == 1
        assert info["gamePatch"] == build_info.GAME_PATCH
        assert info["bunkerLibs"] == ["lib/arm64-v8a/liblunar.so", "lib/arm64-v8a/libnew.so"]

    @pytest.mark.parametrize("compression", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
    def test_update_applies_telemetry_to_current_revision_and_can_repeat(self, compression):
        installed = self.installed(compression=compression)
        original = installed.read_bytes()
        out, again = self.work / "out.apk", self.work / "again.apk"
        assemble_apk.update(installed, self.companion(), out, log=lambda m: None)
        assert installed.read_bytes() == original
        assemble_apk.update(out, self.companion(), again, log=lambda m: None)
        with zipfile.ZipFile(out) as first, zipfile.ZipFile(again) as second:
            for name in (assemble_apk.LIB, assemble_apk.SETTINGS, "AndroidManifest.xml"):
                assert first.read(name) == second.read(name), name
            assert second.read(assemble_apk.LIB) == privacy.patch_library(self.game_library)
            assert second.getinfo(assemble_apk.LIB).compress_type == compression
            assert json.loads(second.read("assets/lunar/build.json"))["gamePatch"] == build_info.GAME_PATCH

    def test_unknown_library_does_not_replace_output_or_leave_partial(self):
        library, offsets = elf()
        library[offsets[-1] + 12] ^= 1
        installed = self.installed(library=library)
        original = installed.read_bytes()
        out = self.work / "out.apk"
        out.write_bytes(b"previous output")
        with pytest.raises(ValueError, match="Unsupported game binary"):
            assemble_apk.update(installed, self.companion(), out, log=lambda m: None)
        assert installed.read_bytes() == original
        assert out.read_bytes() == b"previous output"
        assert not out.with_suffix(".apk.partial").exists()

    def test_update_keeps_the_installed_notices(self):
        out = self.work / "out.apk"
        info = assemble_apk.update(self.installed(notices="abc"), self.companion(), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            assert z.read("assets/notices/notices.json") == b"old notices"
            assert z.read("assets/notices/img/old.webp") == b"old image"
        assert info["notices"] == "abc"

    def test_update_replaces_the_notices_with_a_new_pack(self):
        out = self.work / "out.apk"
        pack = self.notice_pack()
        info = assemble_apk.update(self.installed(notices="abc"), self.companion(), out, log=lambda m: None, notices=pack)
        with zipfile.ZipFile(out) as z:
            names = set(z.namelist())
            assert z.read("assets/notices/notices.json") == b"new notices"
            assert z.read("assets/notices/img/new.webp") == b"new image"
            assert "assets/notices/img/old.webp" not in names
        assert info["notices"] == notice_pack.sha256(pack)

    def test_update_turns_unity_connect_off(self):
        settings = b"head\x01\0\0\0\x2b\0\0\0https://api.uca.cloud.unity3d.com/v1/events\0tail"
        path = self.installed(settings=settings)
        out = self.work / "out.apk"
        assemble_apk.update(path, self.companion(), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            assert z.read(assemble_apk.SETTINGS) == settings.replace(b"\x01", b"\0", 1)

    def test_update_keeps_port_offset(self):
        out = self.work / "out.apk"
        info = assemble_apk.update(self.installed(portOffset=7), self.companion(), out, log=lambda m: None)
        assert info["portOffset"] == 7

    def test_update_keeps_app_id_and_name(self):
        out = self.work / "out.apk"
        info = assemble_apk.update(
            self.installed(portOffset=10000, appId="com.example.nier2", appName="NieR 2"), self.companion(), out, log=lambda m: None
        )
        assert (info["portOffset"], info["appId"], info["appName"]) == (10000, "com.example.nier2", "NieR 2")
        with zipfile.ZipFile(out) as z:
            root = axml.parse(z.read("AndroidManifest.xml")).root
            assert json.loads(z.read("assets/lunar/build.json"))["appId"] == "com.example.nier2"
        assert root.get("package", ns=None).raw == "com.example.nier2"
        assert root.find_all("application")[0].get("label").raw == "NieR 2"
        offsets = [
            m.get("value").data
            for m in root.find_all("application")[0].find_all("meta-data")
            if m.get("name").raw == "org.veritr1x.bunker.PORT_OFFSET"
        ]
        assert offsets == [10000]

    def test_update_from_build_without_app_id_stays_original(self):
        out = self.work / "out.apk"
        info = assemble_apk.update(self.installed(), self.companion(), out, log=lambda m: None)
        assert "appId" not in info
        assert "appName" not in info
        with zipfile.ZipFile(out) as z:
            package = axml.parse(z.read("AndroidManifest.xml")).root.get("package", ns=None).raw
        assert package == axml.parse(self.game_manifest).root.get("package", ns=None).raw

    def test_old_build_needs_web_builder(self):
        path = self.work / "old.apk"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("AndroidManifest.xml", b"x")
            z.writestr("classes.dex", b"game dex")
        with pytest.raises(RuntimeError, match="web builder"):
            assemble_apk.update(path, self.companion(), self.work / "out.apk", log=lambda m: None)
        assert not (self.work / "out.apk").exists()

    def test_game_patch_change_needs_web_builder(self):
        with pytest.raises(RuntimeError, match="web builder"):
            assemble_apk.update(
                self.installed(gamePatch=build_info.GAME_PATCH + 1), self.companion(), self.work / "out.apk", log=lambda m: None
            )


class TestManifest:
    def test_ad_and_analytics_libraries_stay_off(self):
        game, companion = manifests()
        app = axml.parse(assemble_apk.patch_manifest(game, companion)[0]).root.find_all("application")[0]
        providers = {p.get("name").raw for p in app.find_all("provider")}
        assert not providers & set(assemble_apk.SDK_PROVIDERS)
        assert "com.google.firebase.provider.FirebaseInitProvider" in providers
        meta = [m for m in app.find_all("meta-data") if m.get("name").raw in dict(assemble_apk.SDK_SWITCHES)]
        assert len(meta) == len(assemble_apk.SDK_SWITCHES)
        for m in meta:
            on = dict(assemble_apk.SDK_SWITCHES)[m.get("name").raw]
            assert (m.get("value").type, m.get("value").data) == (axml.TYPE_INT_BOOLEAN, 0xFFFFFFFF if on else 0)


COMPONENTS = {"activity", "activity-alias", "service", "receiver", "provider", "application", "instrumentation"}


def second_copy_manifests():
    """The test manifests plus the shapes a rename must handle.

    Covers several authorities in one attribute, a relative and an absolute class name under the game's package, a permission.
    """
    game, companion = manifests()
    doc = axml.parse(game)
    old = doc.root.get("package", ns=None).raw
    app = doc.root.find_all("application")[0]
    app.children += [
        Element(
            "provider",
            [
                Attr.string("name", "com.example.Multi", assemble_apk.NAME),
                Attr.string("authorities", f"{old}.a;{old}.b", assemble_apk.AUTHORITIES),
            ],
        ),
        Element("activity", [Attr.string("name", ".Relative", assemble_apk.NAME)]),
        Element(
            "activity",
            [Attr.string("name", f"{old}.Absolute", assemble_apk.NAME), Attr.string("taskAffinity", old, 0x01010012)],
            [Element("intent-filter", children=[Element("data", [Attr.string("host", f"cct.{old}", 0x01010028)])])],
        ),
    ]
    doc.root.children.append(Element("permission", [Attr.string("name", f"{old}.permission.C2D_MESSAGE", assemble_apk.NAME)]))
    doc.root.children.append(Element("uses-permission", [Attr.string("name", f"{old}.permission.C2D_MESSAGE", assemble_apk.NAME)]))
    return axml.serialize(doc), companion, old


class TestSecondCopyManifest:
    @pytest.fixture(autouse=True)
    def manifest_pair(self):
        self.game, self.companion, self.old = second_copy_manifests()

    def patched(self, **options):
        manifest, game_activity = assemble_apk.patch_manifest(self.game, self.companion, 10000, **options)
        return axml.parse(manifest).root, game_activity

    def test_rename_package_moves_every_package_name(self):
        root, _ = self.patched(app_id="com.example.nier2")
        assert root.get("package", ns=None).raw == "com.example.nier2"
        authorities = {part for e in root.iter() if e.get("authorities") for part in e.get("authorities").raw.split(";")}
        assert {"com.example.nier2.a", "com.example.nier2.b", "com.example.nier2.lunar_loopback"} <= authorities
        left = [
            (e.name, a.name, a.raw)
            for e in root.iter()
            for a in e.attrs
            if a.type == axml.TYPE_STRING
            and a.raw
            and self.old in a.raw
            and not (a.name == "name" and e.name in COMPONENTS)
            and not (e.name == "meta-data" and a.name == "value")
        ]
        assert left == []
        assert "cct.com.example.nier2" in {e.get("host").raw for e in root.iter() if e.name == "data" and e.get("host")}

    def test_rename_package_keeps_class_names(self):
        root, game_activity = self.patched(app_id="com.example.nier2")
        names = {e.get("name").raw for e in root.iter() if e.name == "activity"}
        assert {f"{self.old}.Relative", f"{self.old}.Absolute"} <= names
        assert game_activity == self.patched()[1]

    def test_app_name_sets_the_label(self):
        root, _ = self.patched(app_id="com.example.nier2", app_name="NieR & Co 2 — 니어")
        app = root.find_all("application")[0]
        assert app.get("label").raw == "NieR & Co 2 — 니어"
        launcher = [
            a
            for a in app.find_all("activity")
            if any(
                c.get("name") and c.get("name").raw == "android.intent.category.LAUNCHER"
                for f in a.find_all("intent-filter")
                for c in f.find_all("category")
            )
        ]
        assert [a.get("label").raw for a in launcher] == ["NieR & Co 2 — 니어"]

    def resources(self, package):
        pool = axml._encode_pool([], True)
        types, keys = axml._encode_pool(["string"], True), axml._encode_pool([], True)
        header = struct.pack("<HHII", 0x0200, 288, 288 + len(types) + len(keys), 0x7F)
        header += package.encode("utf-16-le").ljust(256, b"\0")
        header += struct.pack("<5I", 288, 1, 288 + len(types), 0, 0)
        chunk = header + types + keys
        return struct.pack("<HHII", 2, 12, 12 + len(pool) + len(chunk), 1) + pool + chunk

    # Unity finds its own strings by the package name in the resource table
    # (getIdentifier(..., getPackageName())): a second copy crashed at start without this.
    def test_resource_table_follows_the_package(self):
        table = self.resources(self.old)
        renamed = assemble_apk.rename_resource_package(table, self.old, "com.example.nier2")
        assert len(renamed) == len(table)
        assert renamed == self.resources("com.example.nier2")
        with pytest.raises(RuntimeError):
            assemble_apk.rename_resource_package(table, "com.other.game", "com.example.nier2")
        with pytest.raises(ValueError, match="App ID must be at most"):
            assemble_apk.rename_resource_package(table, self.old, "a." + "b" * 126)

    def test_no_app_id_keeps_the_manifest(self):
        plain = assemble_apk.patch_manifest(self.game, self.companion, 10000)
        assert assemble_apk.patch_manifest(self.game, self.companion, 10000, app_id=None, app_name=None) == plain
        assert axml.parse(plain[0]).root.get("package", ns=None).raw == self.old


class TestUnityConnect:
    @pytest.mark.skipif(not GAME_APK.is_file(), reason="needs inputs/game-3.7.1.apk")
    def test_game_settings(self):
        with zipfile.ZipFile(GAME_APK) as g:
            original = g.read(assemble_apk.SETTINGS)
        patched = assemble_apk.patch_unity_connect(original)
        changed = [i for i in range(len(original)) if original[i] != patched[i]]
        assert len(patched) == len(original)
        assert len(changed) == 1
        assert (original[changed[0]], patched[changed[0]]) == (1, 0)
        assert assemble_apk.patch_unity_connect(patched) == patched

    @pytest.mark.parametrize(
        "data",
        [
            pytest.param(b"no settings here", id="no-settings"),
            pytest.param(b"\x07\0\0\0" + UNITY_CONNECT_URL, id="wrong-marker"),
            pytest.param(b"\x01\0\0\0" + UNITY_CONNECT_URL + b"\x01\0\0\0" + UNITY_CONNECT_URL, id="duplicate-settings"),
        ],
    )
    def test_unknown_data_is_refused(self, data):
        with pytest.raises(RuntimeError, match="Unity Connect"):
            assemble_apk.patch_unity_connect(data)


class TestFontLicence(UpdateFiles):
    def test_update_keeps_the_noto_licence(self):
        installed = self.installed()
        with zipfile.ZipFile(installed, "a") as z:
            z.writestr("assets/lunar/NOTO_OFL.txt", b"ofl")
        out = self.work / "out.apk"
        assemble_apk.update(installed, self.companion(), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            assert z.read("assets/lunar/NOTO_OFL.txt") == b"ofl"


class TestLunarTearLicence(UpdateFiles):
    """LUNAR_TEAR_LICENSE.txt is Lunar Tear's licence (upstream/lunar-tear/LICENSE).

    Never the repository's LICENSE, which is Bunker's: 1.12.22 and 1.12.23 shipped the wrong one.
    """

    UPSTREAM = ROOT / "upstream/lunar-tear/LICENSE"

    def companion_with_licence(self, data):
        companion = self.companion()
        with zipfile.ZipFile(companion, "a") as z:
            z.writestr(assemble_apk.LICENSE_ENTRY, data)
        return companion

    def test_update_replaces_a_wrong_licence_with_the_launchers(self):
        out = self.work / "out.apk"
        assemble_apk.update(self.installed(), self.companion_with_licence(b"lunar tear"), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            assert z.read(assemble_apk.LICENSE_ENTRY) == b"lunar tear"
            assert z.namelist().count(assemble_apk.LICENSE_ENTRY) == 1

    def test_update_keeps_the_licence_when_the_launcher_has_none(self):
        out = self.work / "out.apk"
        assemble_apk.update(self.installed(), self.companion(), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            assert z.read(assemble_apk.LICENSE_ENTRY) == b"license"

    def test_launchers_copy_comes_first_then_the_submodules(self):
        with zipfile.ZipFile(self.companion_with_licence(b"lunar tear")) as z:
            assert assemble_apk.lunar_tear_license(z) == b"lunar tear"
        with zipfile.ZipFile(self.companion()) as z:
            assert assemble_apk.lunar_tear_license(z) == self.UPSTREAM.read_bytes()

    def test_the_licence_is_lunar_tears_not_bunkers(self):
        assert assemble_apk.LUNAR_TEAR_LICENSE == self.UPSTREAM
        assert b"Ilya Groshev" in self.UPSTREAM.read_bytes()

    def test_no_build_ships_the_repository_licence_as_lunar_tears(self):
        for path in [
            "android/tools/build_native.sh",
            "ios/tools/build_framework.sh",
            "android/tools/package_game.py",
            "android/tools/assemble_apk.py",
        ]:
            for line in (ROOT / path).read_text().splitlines():
                if "LUNAR_TEAR_LICENSE" in line and re.search(r"[\"/(]LICENSE\b", line):
                    assert "upstream/lunar-tear/LICENSE" in line, f"{path}: {line.strip()}"
        assert (
            'upstream/lunar-tear/LICENSE" ../android/app/src/main/assets/lunar/LUNAR_TEAR_LICENSE.txt'
            in (ROOT / "android/tools/build_native.sh").read_text()
        )


class TestDeviceTools:
    def test_device_copy_has_every_tool_assemble_apk_imports(self):
        script = (ROOT / "android/tools/build_native.sh").read_text()
        copied = set(re.findall(r"\.\./android/tools/(\w+)\.py", script))
        source = (ROOT / "android/tools/assemble_apk.py").read_text()
        siblings = {
            name for name in re.findall(r"^import (\w+)", source, re.MULTILINE) if (ROOT / "android/tools" / f"{name}.py").is_file()
        }
        assert "game_patch" in siblings
        assert siblings - copied == set()


class TestDeviceBuild(UpdateFiles):
    """bunker_update.build_android, as the launcher runs it (with the tools importable as bunker_tools)."""

    @pytest.fixture(autouse=True)
    def device_build(self, update_files):
        self.bunker_update = bunker_update
        package = types.ModuleType("bunker_tools")
        package.__path__ = [str(Path(__file__).resolve().parent)]
        before_tools = sys.modules.get("bunker_tools")
        sys.modules["bunker_tools"] = package
        try:
            yield
        finally:
            if before_tools is None:
                sys.modules.pop("bunker_tools", None)
            else:
                sys.modules["bunker_tools"] = before_tools

    def test_damaged_download_is_refused(self):
        bundle = self.companion()
        with pytest.raises(RuntimeError, match="damaged"):
            self.bunker_update.build_android(
                self.installed(),
                bundle,
                "0" * 64,
                self.work / "update",
                ROOT / "web/signing/bunker-key.pem",
                ROOT / "web/signing/bunker-cert.der",
                print,
            )
        assert not any((self.work / "update").glob("*.apk"))

    def test_damaged_notices_are_refused(self):
        bundle = self.companion()
        digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
        with pytest.raises(RuntimeError, match="damaged"):
            self.bunker_update.build_android(
                self.installed(),
                bundle,
                digest,
                self.work / "update",
                ROOT / "web/signing/bunker-key.pem",
                ROOT / "web/signing/bunker-cert.der",
                print,
                self.notice_pack(),
                "0" * 64,
            )

    def test_builds_and_signs(self):
        bundle = self.companion()
        digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
        apk = Path(
            self.bunker_update.build_android(
                self.installed(),
                bundle,
                digest,
                self.work / "update",
                ROOT / "web/signing/bunker-key.pem",
                ROOT / "web/signing/bunker-cert.der",
                lambda m: None,
            )
        )
        assert apk.is_file()
        assert b"APK Sig Block 42" in apk.read_bytes()

    def release_bundle(self, tools):
        """The bundle of a release whose Python carries tools (name -> source) as bunker_tools."""
        python = io.BytesIO()
        with zipfile.ZipFile(python, "w") as z:
            for name, source in tools.items():
                z.writestr("bunker_tools/" + name, source)
        bundle = self.companion()
        with zipfile.ZipFile(bundle, "a") as z:
            z.writestr("assets/chaquopy/app.imy", python.getvalue())
        return bundle, hashlib.sha256(bundle.read_bytes()).hexdigest()

    def build(self, bundle, digest, reporter=lambda m: None):
        keys = ROOT / "web/signing"
        return Path(
            self.bunker_update.build_android(
                self.installed(), bundle, digest, self.work / "update", keys / "bunker-key.pem", keys / "bunker-cert.der", reporter
            )
        )

    RELEASE_TOOLS: ClassVar[dict[str, str | bytes]] = {
        # The release's assembler imports its own helper as it builds, as the real one imports axml.
        "assemble_apk.py": "def update(installed, bundle, output, log=print, notices=None):\n"
        "    import build_info\n    output.write_bytes(build_info.MARK)\n",
        "build_info.py": "MARK = b'built by the release'\n",
        "apk_sign.py": "def sign(apk, key, cert):\n    apk.write_bytes(apk.read_bytes() + b', signed by the release')\n",
        "assemble_apk.pyc": b"not python",
        "telemetry_patches.json": "{}",
    }

    def check_installed_tools_back(self):
        assert sys.modules["assemble_apk"] is assemble_apk
        assert sys.modules["build_info"] is build_info
        assert not any(path.startswith(str(self.work)) for path in sys.path)

    def test_the_release_tools_build_the_update(self):
        apk = self.build(*self.release_bundle(self.RELEASE_TOOLS))
        assert apk.read_bytes() == b"built by the release, signed by the release"
        assert sorted(p.name for p in (self.work / "update/tools").iterdir() if p.name != "__pycache__") == [
            "apk_sign.py",
            "assemble_apk.py",
            "build_info.py",
            "telemetry_patches.json",
        ]
        self.check_installed_tools_back()

    def test_the_release_tools_build_when_this_apps_cannot_load(self, monkeypatch):
        """2.12.0 and 2.13.0: their own assembler needed fontTools. From 2.13.1 the release's builds instead."""
        broken = self.work / "installed-tools"
        broken.mkdir()
        (broken / "assemble_apk.py").write_text("import fontTools\n")
        (broken / "apk_sign.py").write_text("def sign(apk, key, cert): pass\n")
        monkeypatch.setattr(sys.modules["bunker_tools"], "__path__", [str(broken)])
        monkeypatch.setitem(sys.modules, "fontTools", None)
        apk = self.build(*self.release_bundle(self.RELEASE_TOOLS))
        assert apk.read_bytes() == b"built by the release, signed by the release"

    @pytest.mark.parametrize(
        "tools",
        [
            {},  # a release before 2.13.1 read as one without tools
            {"assemble_apk.py": RELEASE_TOOLS["assemble_apk.py"]},  # no signer
            {**RELEASE_TOOLS, "assemble_apk.py": "raise RuntimeError('broken release')\n"},
            {**RELEASE_TOOLS, "assemble_apk.py": "update = None\n"},
        ],
    )
    def test_this_apps_tools_build_when_the_releases_do_not_load(self, tools):
        apk = self.build(*self.release_bundle(tools))
        assert b"APK Sig Block 42" in apk.read_bytes()
        self.check_installed_tools_back()

    def test_a_bundle_without_python_is_built_by_this_app(self):
        bundle = self.companion()
        apk = self.build(bundle, hashlib.sha256(bundle.read_bytes()).hexdigest())
        assert b"APK Sig Block 42" in apk.read_bytes()
        self.check_installed_tools_back()

    def test_a_bundle_that_is_not_the_release_runs_nothing_from_it(self):
        bundle, _ = self.release_bundle({**self.RELEASE_TOOLS, "assemble_apk.py": "raise SystemExit('ran')\n"})
        with pytest.raises(RuntimeError, match="damaged"):
            self.build(bundle, "0" * 64)
        assert not (self.work / "update/tools").exists()

    def test_tools_are_written_only_side_by_side(self):
        bundle, digest = self.release_bundle({**self.RELEASE_TOOLS, "../escape.py": "x = 1\n", "deep/inner.py": "x = 1\n"})
        self.build(bundle, digest)
        assert not (self.work / "update/escape.py").exists()
        assert not (self.work / "update/tools/deep").exists()

    def test_a_failed_build_puts_this_apps_tools_back(self):
        tools = {
            **self.RELEASE_TOOLS,
            "assemble_apk.py": "def update(*a, **k):\n    raise RuntimeError('This update needs the web builder')\n",
        }
        with pytest.raises(RuntimeError, match="web builder"):
            self.build(*self.release_bundle(tools))
        self.check_installed_tools_back()

    def test_builds_without_fonttools(self, monkeypatch):
        """The app carries no fontTools (it is a build tool): 2.12.0 and 2.13.0 loaded it and could not update."""
        for name in ("assemble_apk", "game_fonts"):  # loaded anew, as the app's first update does
            monkeypatch.delitem(sys.modules, name, raising=False)
        monkeypatch.setitem(sys.modules, "fontTools", None)  # importing it now fails, as on the device
        bundle = self.companion()
        apk = Path(
            self.bunker_update.build_android(
                self.installed(),
                bundle,
                hashlib.sha256(bundle.read_bytes()).hexdigest(),
                self.work / "update",
                ROOT / "web/signing/bunker-key.pem",
                ROOT / "web/signing/bunker-cert.der",
                lambda m: None,
            )
        )
        assert b"APK Sig Block 42" in apk.read_bytes()
        assert "game_fonts" not in sys.modules
