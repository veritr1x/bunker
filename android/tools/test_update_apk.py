#!/usr/bin/env python3
"""Rebuilding an installed Bunker APK with a newer launcher (assemble_apk.update)."""
import json
import struct
import os
from pathlib import Path
import tempfile
import unittest
import zipfile

import assemble_apk
import build_info
import axml
from axml import Attr, Document, Element
import privacy
from test_privacy import elf

ROOT = Path(__file__).resolve().parents[2]
GAME_APK = Path(os.environ.get("BUNKER_GLOBAL_APK", ROOT / "inputs/game-3.7.1.apk"))
COMPANION_APK = ROOT / "android/app/build/outputs/apk/debug/app-debug.apk"
MASTER = "assets/lunar/20240404193219.bin.e"
SETTINGS = b"prefix" + b"\x01\0\0\0\x2b\0\0\0https://api.uca.cloud.unity3d.com/v1/events" + b"suffix"


def manifests():
    if GAME_APK.is_file() and COMPANION_APK.is_file():
        with zipfile.ZipFile(GAME_APK) as g, zipfile.ZipFile(COMPANION_APK) as c:
            return g.read("AndroidManifest.xml"), c.read("AndroidManifest.xml")
    # CI exercises update/signing with synthetic manifests and ELF instructions.
    def named(tag, name, children=()):
        return Element(tag, [Attr.string("name", name, assemble_apk.NAME)], children)
    game = Element("manifest", children=[
        Element("uses-sdk"),
        *(named("uses-permission", name) for name in sorted(privacy.AD_PERMISSIONS)),
        named("uses-permission", "android.permission.INTERNET"),
        Element("application", children=[
            named("activity", ".GameActivity", [Element("intent-filter", children=[
                named("category", "android.intent.category.LAUNCHER")])]),
            named("receiver", "com.adjust.sdk.AdjustReferrerReceiver"),
            named("provider", "com.google.firebase.provider.FirebaseInitProvider"),
            *(named("provider", name) for name in assemble_apk.SDK_PROVIDERS),
        ]),
    ])
    # The launcher's shape as the real companion has it: the launcher entry and the
    # game-process provider, which a second copy relabels and renames.
    companion = Element("manifest", children=[Element("application", children=[
        named("activity", "org.veritr1x.bunker.MainActivity", [Element("intent-filter", children=[
            named("action", "android.intent.action.MAIN"),
            named("category", "android.intent.category.LAUNCHER")])]),
        Element("provider", [Attr.string("name", "org.veritr1x.bunker.GameProcessProvider", assemble_apk.NAME),
                             Attr.string("authorities", "org.veritr1x.bunker.lunar_loopback", assemble_apk.AUTHORITIES)]),
    ])])
    game.set(Attr("package", ns=None, raw=assemble_apk.PACKAGE))
    game.set(Attr.string("versionName", "3.7.1", 0x0101021C))
    return tuple(axml.serialize(Document(root, [("android", axml.ANDROID_NS, 0)])) for root in (game, companion))


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.work = Path(self.t.name)
        self.game_manifest, self.companion_manifest = manifests()
        self.game_library = bytes(elf()[0]) + b"unrelated local-server patch"

    def installed(self, *, library=None, compression=zipfile.ZIP_STORED, settings=SETTINGS, **info_changes):
        info = {"version": "1.0.0", "gamePatch": build_info.GAME_PATCH, "portOffset": 0, "gameDex": 1,
                "bunkerLibs": ["lib/arm64-v8a/liblunar.so", "lib/arm64-v8a/libold.so"]}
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

    def test_update_replaces_bunker_files_keeps_game(self):
        out = self.work / "out.apk"
        info = assemble_apk.update(self.installed(), self.companion(), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            names = set(z.namelist())
            for name, data in [("classes.dex", b"game dex"), (assemble_apk.LIB, privacy.patch_library(self.game_library)),
                               ("assets/bin/Data/a", b"game data"), (MASTER, b"patched master"),
                               ("assets/lunar/original-master.bin.e", b"original master"),
                               ("assets/lunar/game-manifest.xml", self.game_manifest),
                               ("classes2.dex", b"new launcher dex"), ("lib/arm64-v8a/liblunar.so", b"new server"),
                               ("lib/arm64-v8a/libnew.so", b"new library"), ("assets/chaquopy/new.zip", b"new python")]:
                self.assertEqual(z.read(name), data, name)
            for gone in ["lib/arm64-v8a/libold.so", "assets/chaquopy/old.zip", "META-INF/CERT.RSA"]:
                self.assertNotIn(gone, names)
            manifest = z.read("AndroidManifest.xml")
            self.assertNotEqual(manifest, b"patched manifest, replaced by the update")
            self.assertIn("org.veritr1x.bunker".encode("utf-16-le"), manifest)
            self.assertEqual(z.read(assemble_apk.SETTINGS), assemble_apk.patch_unity_connect(SETTINGS))
            root = axml.parse(manifest).root
            self.assertEqual(root.get("versionCode").data, 1_001_000)
            self.assertEqual(root.get("versionName").raw, "3.7.1")
            self.assertFalse(privacy.AD_PERMISSIONS.intersection(x.get("name").raw for x in root.find_all("uses-permission")))
            app = root.find_all("application")[0]
            self.assertFalse(privacy.TRACKING_RECEIVERS.intersection(x.get("name").raw for x in app.find_all("receiver")))
            flags = {x.get("name").raw: x.get("value") for x in app.find_all("meta-data")}
            for name, enabled in assemble_apk.SDK_SWITCHES:
                self.assertEqual(bool(flags[name].data), enabled, name)
            written = json.loads(z.read("assets/lunar/build.json"))
        self.assertEqual(written, info)
        self.assertEqual(info["version"], "1.1.0")
        self.assertEqual(info["gameDex"], 1)
        self.assertEqual(info["gamePatch"], build_info.GAME_PATCH)
        self.assertEqual(info["bunkerLibs"], ["lib/arm64-v8a/liblunar.so", "lib/arm64-v8a/libnew.so"])

    def test_update_applies_telemetry_to_current_revision_and_can_repeat(self):
        for compression in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            with self.subTest(compression=compression):
                installed = self.installed(compression=compression)
                original = installed.read_bytes()
                out, again = self.work / "out.apk", self.work / "again.apk"
                assemble_apk.update(installed, self.companion(), out, log=lambda m: None)
                self.assertEqual(installed.read_bytes(), original)
                assemble_apk.update(out, self.companion(), again, log=lambda m: None)
                with zipfile.ZipFile(out) as first, zipfile.ZipFile(again) as second:
                    for name in (assemble_apk.LIB, assemble_apk.SETTINGS, "AndroidManifest.xml"):
                        self.assertEqual(first.read(name), second.read(name), name)
                    self.assertEqual(second.read(assemble_apk.LIB), privacy.patch_library(self.game_library))
                    self.assertEqual(second.getinfo(assemble_apk.LIB).compress_type, compression)
                    self.assertEqual(json.loads(second.read("assets/lunar/build.json"))["gamePatch"], build_info.GAME_PATCH)

    def test_unknown_library_does_not_replace_output_or_leave_partial(self):
        library, offsets = elf()
        library[offsets[-1] + 12] ^= 1
        installed = self.installed(library=library)
        original = installed.read_bytes()
        out = self.work / "out.apk"
        out.write_bytes(b"previous output")
        with self.assertRaisesRegex(ValueError, "Unsupported game binary"):
            assemble_apk.update(installed, self.companion(), out, log=lambda m: None)
        self.assertEqual(installed.read_bytes(), original)
        self.assertEqual(out.read_bytes(), b"previous output")
        self.assertFalse(out.with_suffix(".apk.partial").exists())

    def test_update_keeps_the_installed_notices(self):
        out = self.work / "out.apk"
        info = assemble_apk.update(self.installed(notices="abc"), self.companion(), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            self.assertEqual(z.read("assets/notices/notices.json"), b"old notices")
            self.assertEqual(z.read("assets/notices/img/old.webp"), b"old image")
        self.assertEqual(info["notices"], "abc")

    def test_update_replaces_the_notices_with_a_new_pack(self):
        import notice_pack
        out = self.work / "out.apk"
        pack = self.notice_pack()
        info = assemble_apk.update(self.installed(notices="abc"), self.companion(), out, log=lambda m: None, notices=pack)
        with zipfile.ZipFile(out) as z:
            names = set(z.namelist())
            self.assertEqual(z.read("assets/notices/notices.json"), b"new notices")
            self.assertEqual(z.read("assets/notices/img/new.webp"), b"new image")
            self.assertNotIn("assets/notices/img/old.webp", names)
        self.assertEqual(info["notices"], notice_pack.sha256(pack))

    def test_update_turns_unity_connect_off(self):
        settings = b"head\x01\0\0\0\x2b\0\0\0https://api.uca.cloud.unity3d.com/v1/events\0tail"
        path = self.installed(settings=settings)
        out = self.work / "out.apk"
        assemble_apk.update(path, self.companion(), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            self.assertEqual(z.read(assemble_apk.SETTINGS), settings.replace(b"\x01", b"\0", 1))

    def test_update_keeps_port_offset(self):
        out = self.work / "out.apk"
        info = assemble_apk.update(self.installed(portOffset=7), self.companion(), out, log=lambda m: None)
        self.assertEqual(info["portOffset"], 7)

    def test_update_keeps_app_id_and_name(self):
        out = self.work / "out.apk"
        info = assemble_apk.update(self.installed(portOffset=10000, appId="com.example.nier2", appName="NieR 2"),
                                   self.companion(), out, log=lambda m: None)
        self.assertEqual((info["portOffset"], info["appId"], info["appName"]), (10000, "com.example.nier2", "NieR 2"))
        with zipfile.ZipFile(out) as z:
            root = axml.parse(z.read("AndroidManifest.xml")).root
            self.assertEqual(json.loads(z.read("assets/lunar/build.json"))["appId"], "com.example.nier2")
        self.assertEqual(root.get("package", ns=None).raw, "com.example.nier2")
        self.assertEqual(root.find_all("application")[0].get("label").raw, "NieR 2")
        offsets = [m.get("value").data for m in root.find_all("application")[0].find_all("meta-data")
                   if m.get("name").raw == "org.veritr1x.bunker.PORT_OFFSET"]
        self.assertEqual(offsets, [10000])

    def test_update_from_build_without_app_id_stays_original(self):
        out = self.work / "out.apk"
        info = assemble_apk.update(self.installed(), self.companion(), out, log=lambda m: None)
        self.assertNotIn("appId", info)
        self.assertNotIn("appName", info)
        with zipfile.ZipFile(out) as z:
            package = axml.parse(z.read("AndroidManifest.xml")).root.get("package", ns=None).raw
        self.assertEqual(package, axml.parse(self.game_manifest).root.get("package", ns=None).raw)

    def test_old_build_needs_web_builder(self):
        path = self.work / "old.apk"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("AndroidManifest.xml", b"x")
            z.writestr("classes.dex", b"game dex")
        with self.assertRaisesRegex(RuntimeError, "web builder"):
            assemble_apk.update(path, self.companion(), self.work / "out.apk", log=lambda m: None)
        self.assertFalse((self.work / "out.apk").exists())

    def test_game_patch_change_needs_web_builder(self):
        with self.assertRaisesRegex(RuntimeError, "web builder"):
            assemble_apk.update(self.installed(gamePatch=build_info.GAME_PATCH + 1), self.companion(),
                                self.work / "out.apk", log=lambda m: None)


class ManifestTests(unittest.TestCase):
    def test_ad_and_analytics_libraries_stay_off(self):
        import axml
        game, companion = manifests()
        app = axml.parse(assemble_apk.patch_manifest(game, companion)[0]).root.find_all("application")[0]
        providers = {p.get("name").raw for p in app.find_all("provider")}
        self.assertFalse(providers & set(assemble_apk.SDK_PROVIDERS))
        self.assertIn("com.google.firebase.provider.FirebaseInitProvider", providers)
        meta = [m for m in app.find_all("meta-data") if m.get("name").raw in dict(assemble_apk.SDK_SWITCHES)]
        self.assertEqual(len(meta), len(assemble_apk.SDK_SWITCHES))
        for m in meta:
            on = dict(assemble_apk.SDK_SWITCHES)[m.get("name").raw]
            self.assertEqual((m.get("value").type, m.get("value").data), (axml.TYPE_INT_BOOLEAN, 0xFFFFFFFF if on else 0))


COMPONENTS = {"activity", "activity-alias", "service", "receiver", "provider", "application", "instrumentation"}


def second_copy_manifests():
    """The test manifests plus the shapes a rename must handle: several authorities in one
    attribute, a relative and an absolute class name under the game's package, a permission."""
    game, companion = manifests()
    doc = axml.parse(game)
    old = doc.root.get("package", ns=None).raw
    app = doc.root.find_all("application")[0]
    app.children += [
        Element("provider", [Attr.string("name", "com.example.Multi", assemble_apk.NAME),
                             Attr.string("authorities", f"{old}.a;{old}.b", assemble_apk.AUTHORITIES)]),
        Element("activity", [Attr.string("name", ".Relative", assemble_apk.NAME)]),
        Element("activity", [Attr.string("name", f"{old}.Absolute", assemble_apk.NAME),
                             Attr.string("taskAffinity", old, 0x01010012)],
                [Element("intent-filter", children=[Element("data", [Attr.string("host", f"cct.{old}", 0x01010028)])])]),
    ]
    doc.root.children.append(Element("permission", [Attr.string("name", f"{old}.permission.C2D_MESSAGE", assemble_apk.NAME)]))
    doc.root.children.append(Element("uses-permission", [Attr.string("name", f"{old}.permission.C2D_MESSAGE", assemble_apk.NAME)]))
    return axml.serialize(doc), companion, old


class SecondCopyManifestTests(unittest.TestCase):
    def setUp(self):
        self.game, self.companion, self.old = second_copy_manifests()

    def patched(self, **options):
        manifest, game_activity = assemble_apk.patch_manifest(self.game, self.companion, 10000, **options)
        return axml.parse(manifest).root, game_activity

    def test_rename_package_moves_every_package_name(self):
        root, _ = self.patched(app_id="com.example.nier2")
        self.assertEqual(root.get("package", ns=None).raw, "com.example.nier2")
        authorities = {part for e in root.iter() if e.get("authorities") for part in e.get("authorities").raw.split(";")}
        self.assertLessEqual({"com.example.nier2.a", "com.example.nier2.b", "com.example.nier2.lunar_loopback"}, authorities)
        left = [(e.name, a.name, a.raw) for e in root.iter() for a in e.attrs
                if a.type == axml.TYPE_STRING and a.raw and self.old in a.raw
                and not (a.name == "name" and e.name in COMPONENTS) and not (e.name == "meta-data" and a.name == "value")]
        self.assertEqual(left, [])
        self.assertIn("cct.com.example.nier2", {e.get("host").raw for e in root.iter() if e.name == "data" and e.get("host")})

    def test_rename_package_keeps_class_names(self):
        root, game_activity = self.patched(app_id="com.example.nier2")
        names = {e.get("name").raw for e in root.iter() if e.name == "activity"}
        self.assertLessEqual({f"{self.old}.Relative", f"{self.old}.Absolute"}, names)
        self.assertEqual(game_activity, self.patched()[1])

    def test_app_name_sets_the_label(self):
        root, _ = self.patched(app_id="com.example.nier2", app_name="NieR & Co 2 — 니어")
        app = root.find_all("application")[0]
        self.assertEqual(app.get("label").raw, "NieR & Co 2 — 니어")
        launcher = [a for a in app.find_all("activity") if any(c.get("name") and c.get("name").raw == "android.intent.category.LAUNCHER"
                                                               for f in a.find_all("intent-filter") for c in f.find_all("category"))]
        self.assertEqual([a.get("label").raw for a in launcher], ["NieR & Co 2 — 니어"])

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
        self.assertEqual(len(renamed), len(table))
        self.assertEqual(renamed, self.resources("com.example.nier2"))
        with self.assertRaises(RuntimeError):
            assemble_apk.rename_resource_package(table, "com.other.game", "com.example.nier2")
        with self.assertRaises(ValueError):
            assemble_apk.rename_resource_package(table, self.old, "a." + "b" * 126)

    def test_no_app_id_keeps_the_manifest(self):
        plain = assemble_apk.patch_manifest(self.game, self.companion, 10000)
        self.assertEqual(assemble_apk.patch_manifest(self.game, self.companion, 10000, app_id=None, app_name=None), plain)
        self.assertEqual(axml.parse(plain[0]).root.get("package", ns=None).raw, self.old)


class UnityConnectTests(unittest.TestCase):
    def test_game_settings(self):
        if not GAME_APK.is_file():
            raise unittest.SkipTest("needs inputs/game-3.7.1.apk")
        with zipfile.ZipFile(GAME_APK) as g:
            original = g.read(assemble_apk.SETTINGS)
        patched = assemble_apk.patch_unity_connect(original)
        changed = [i for i in range(len(original)) if original[i] != patched[i]]
        self.assertEqual(len(patched), len(original))
        self.assertEqual(len(changed), 1)
        self.assertEqual((original[changed[0]], patched[changed[0]]), (1, 0))
        self.assertEqual(assemble_apk.patch_unity_connect(patched), patched)

    def test_unknown_data_is_refused(self):
        url = b"\x2b\0\0\0https://api.uca.cloud.unity3d.com/v1/events"
        for data in (b"no settings here", b"\x07\0\0\0" + url, b"\x01\0\0\0" + url + b"\x01\0\0\0" + url):
            with self.assertRaisesRegex(RuntimeError, "Unity Connect"):
                assemble_apk.patch_unity_connect(data)


class FontLicenceTests(unittest.TestCase):
    def test_update_keeps_the_noto_licence(self):
        case = UpdateTests("test_update_keeps_port_offset")
        case.setUp()
        self.addCleanup(case.doCleanups)
        installed = case.installed()
        with zipfile.ZipFile(installed, "a") as z:
            z.writestr("assets/lunar/NOTO_OFL.txt", b"ofl")
        out = case.work / "out.apk"
        assemble_apk.update(installed, case.companion(), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            self.assertEqual(z.read("assets/lunar/NOTO_OFL.txt"), b"ofl")


class LunarTearLicenceTests(unittest.TestCase):
    """LUNAR_TEAR_LICENSE.txt is Lunar Tear's licence (upstream/lunar-tear/LICENSE), never
    the repository's LICENSE, which is Bunker's: 1.12.22 and 1.12.23 shipped the wrong one."""
    UPSTREAM = ROOT / "upstream/lunar-tear/LICENSE"

    def setUp(self):
        self.case = UpdateTests("test_update_keeps_port_offset")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def companion_with_licence(self, data):
        companion = self.case.companion()
        with zipfile.ZipFile(companion, "a") as z:
            z.writestr(assemble_apk.LICENSE_ENTRY, data)
        return companion

    def test_update_replaces_a_wrong_licence_with_the_launchers(self):
        out = self.case.work / "out.apk"
        assemble_apk.update(self.case.installed(), self.companion_with_licence(b"lunar tear"), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            self.assertEqual(z.read(assemble_apk.LICENSE_ENTRY), b"lunar tear")
            self.assertEqual(z.namelist().count(assemble_apk.LICENSE_ENTRY), 1)

    def test_update_keeps_the_licence_when_the_launcher_has_none(self):
        out = self.case.work / "out.apk"
        assemble_apk.update(self.case.installed(), self.case.companion(), out, log=lambda m: None)
        with zipfile.ZipFile(out) as z:
            self.assertEqual(z.read(assemble_apk.LICENSE_ENTRY), b"license")

    def test_launchers_copy_comes_first_then_the_submodules(self):
        with zipfile.ZipFile(self.companion_with_licence(b"lunar tear")) as z:
            self.assertEqual(assemble_apk.lunar_tear_license(z), b"lunar tear")
        with zipfile.ZipFile(self.case.companion()) as z:
            self.assertEqual(assemble_apk.lunar_tear_license(z), self.UPSTREAM.read_bytes())

    def test_the_licence_is_lunar_tears_not_bunkers(self):
        self.assertEqual(assemble_apk.LUNAR_TEAR_LICENSE, self.UPSTREAM)
        self.assertIn(b"Ilya Groshev", self.UPSTREAM.read_bytes())

    def test_no_build_ships_the_repository_licence_as_lunar_tears(self):
        import re
        for path in ["android/tools/build_native.sh", "ios/tools/build_framework.sh", "android/tools/package_game.py",
                     "android/tools/assemble_apk.py"]:
            for line in (ROOT / path).read_text().splitlines():
                if "LUNAR_TEAR_LICENSE" in line and re.search(r"[\"/(]LICENSE\b", line):
                    self.assertIn("upstream/lunar-tear/LICENSE", line, f"{path}: {line.strip()}")
        self.assertIn('upstream/lunar-tear/LICENSE" ../android/app/src/main/assets/lunar/LUNAR_TEAR_LICENSE.txt',
                      (ROOT / "android/tools/build_native.sh").read_text())


class DeviceToolsTests(unittest.TestCase):
    def test_device_copy_has_every_tool_assemble_apk_imports(self):
        import re
        script = (ROOT / "android/tools/build_native.sh").read_text()
        copied = set(re.findall(r"\.\./android/tools/(\w+)\.py", script))
        source = (ROOT / "android/tools/assemble_apk.py").read_text()
        siblings = {name for name in re.findall(r"^import (\w+)", source, re.M)
                    if (ROOT / "android/tools" / f"{name}.py").is_file()}
        self.assertIn("game_patch", siblings)
        self.assertEqual(siblings - copied, set())


class DeviceBuildTests(unittest.TestCase):
    """bunker_update.build_android, as the launcher runs it (with the tools importable as bunker_tools)."""

    def setUp(self):
        import sys
        import types
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.work = Path(self.t.name)
        package = types.ModuleType("bunker_tools")
        package.__path__ = [str(Path(__file__).resolve().parent)]
        sys.modules["bunker_tools"] = package
        sys.path.insert(0, str(ROOT / "android/app/src/main/python"))
        import bunker_update
        self.bunker_update = bunker_update
        self.case = UpdateTests("test_update_keeps_port_offset")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def test_damaged_download_is_refused(self):
        bundle = self.case.companion()
        with self.assertRaisesRegex(RuntimeError, "damaged"):
            self.bunker_update.build_android(self.case.installed(), bundle, "0" * 64, self.work / "update",
                                             ROOT / "web/signing/bunker-key.pem", ROOT / "web/signing/bunker-cert.der", print)
        self.assertFalse(any((self.work / "update").glob("*.apk")))

    def test_damaged_notices_are_refused(self):
        import hashlib
        bundle = self.case.companion()
        digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
        with self.assertRaisesRegex(RuntimeError, "damaged"):
            self.bunker_update.build_android(self.case.installed(), bundle, digest, self.work / "update",
                                             ROOT / "web/signing/bunker-key.pem", ROOT / "web/signing/bunker-cert.der", print,
                                             self.case.notice_pack(), "0" * 64)

    def test_builds_and_signs(self):
        import hashlib
        bundle = self.case.companion()
        digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
        apk = Path(self.bunker_update.build_android(self.case.installed(), bundle, digest, self.work / "update",
                                                    ROOT / "web/signing/bunker-key.pem", ROOT / "web/signing/bunker-cert.der",
                                                    lambda m: None))
        self.assertTrue(apk.is_file())
        self.assertIn(b"APK Sig Block 42", apk.read_bytes())


if __name__ == "__main__":
    unittest.main()
