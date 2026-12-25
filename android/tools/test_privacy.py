"""Telemetry binary guards and preservation of game/messaging code."""

import struct
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import axml
import privacy
import pytest
from axml import Attr, Document, Element


def manifest():
    app = Element(
        "application",
        children=[
            Element(
                "meta-data",
                [Attr.string("name", "firebase_analytics_collection_deactivated", 0x01010003), Attr.boolean("value", False, 0x01010024)],
            ),
            Element(
                "meta-data",
                [Attr.string("name", "com.facebook.sdk.AutoLogAppEventsEnabled", 0x01010003), Attr.boolean("value", True, 0x01010024)],
            ),
            Element("meta-data", [Attr.string("name", "game.setting", 0x01010003), Attr.string("value", "keep", 0x01010024)]),
            Element("provider", [Attr.string("name", "com.google.firebase.provider.FirebaseInitProvider", 0x01010003)]),
            Element("provider", [Attr.string("name", "com.facebook.internal.FacebookInitProvider", 0x01010003)]),
            Element("provider", [Attr.string("name", "com.applovin.sdk.AppLovinInitProvider", 0x01010003)]),
            Element("provider", [Attr.string("name", "org.veritr1x.bunker.GameProcessProvider", 0x01010003)]),
            Element(
                "meta-data",
                [Attr.string("name", "firebase_messaging_auto_init_enabled", 0x01010003), Attr.boolean("value", True, 0x01010024)],
            ),
            Element("service", [Attr.string("name", "com.google.firebase.messaging.FirebaseMessagingService", 0x01010003)]),
            Element("receiver", [Attr.string("name", "com.adjust.sdk.AdjustReferrerReceiver", 0x01010003)]),
            Element("receiver", [Attr.string("name", "game.Notifications", 0x01010003)]),
            Element(
                "service",
                [Attr.string("name", "com.google.firebase.components.ComponentDiscoveryService", 0x01010003)],
                [
                    Element(
                        "meta-data",
                        [
                            Attr.string(
                                "name", "com.google.firebase.components:com.google.firebase.crashlytics.CrashlyticsRegistrar", 0x01010003
                            )
                        ],
                    ),
                    Element("meta-data", [Attr.string("name", "unrelated.component", 0x01010003)]),
                ],
            ),
        ],
    )
    return Element(
        "manifest",
        children=[
            Element("uses-permission", [Attr.string("name", "android.permission.INTERNET", 0x01010003)]),
            *(Element("uses-permission", [Attr.string("name", name, 0x01010003)]) for name in sorted(privacy.AD_PERMISSIONS)),
            app,
        ],
    )


def elf(sites=None):
    sites = privacy.SITES if sites is None else sites
    # Small synthetic ELF: each original instruction sequence gets its own
    # executable mapping at the real RVA; no copyrighted game file is needed.
    count = len(sites)
    start = 64 + count * 56
    data = bytearray(start + count * 32)
    data[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<H", data, 18, 183)
    struct.pack_into("<Q", data, 32, 64)
    struct.pack_into("<HH", data, 54, 56, count)
    offsets = []
    for index, site in enumerate(sites):
        offset = start + index * 32
        struct.pack_into("<IIQQQQQQ", data, 64 + index * 56, 1, 5, offset, site["rva"], 0, 16, 16, 4)
        data[offset : offset + 16] = bytes.fromhex(site["original"])
        offsets.append(offset)
    return data, offsets


class TestPrivacy:
    def test_japanese_guards_and_idempotence(self):
        data, offsets = elf(privacy.JP_SITES)
        patched = privacy.patch_library(data, profile="jp")
        for site, offset in zip(privacy.JP_SITES, offsets, strict=False):
            replacement = bytes.fromhex(site["replacement"])
            assert patched[offset : offset + len(replacement)] == replacement
        assert privacy.patch_library(patched, profile="jp") == patched
        with pytest.raises(ValueError, match="Telemetry site outside executable ELF data"):
            privacy.patch_library(data)  # Never apply global SDK addresses to JP.

    def test_manifest_removals_preserve_sdk_settings_and_other_components(self):
        root = manifest()
        app = root.find_all("application")[0]
        preserved = [entry for entry in app.children if entry.name != "receiver"]
        privacy.harden_manifest(root)
        assert [entry for entry in app.children if entry.name != "receiver"] == preserved
        assert [x.get("name").raw for x in root.find_all("uses-permission")] == ["android.permission.INTERNET"]
        assert [x.get("name").raw for x in app.find_all("receiver")] == ["game.Notifications"]

    def test_binary_manifest_round_trip_and_idempotence(self):
        root = manifest()
        privacy.harden_manifest(root)
        namespaces = [("android", axml.ANDROID_NS, 0)]
        first = axml.serialize(Document(root, namespaces))
        doc = axml.parse(first)
        privacy.harden_manifest(doc.root)
        assert first == axml.serialize(doc)

    def test_apktool_manifest_removals_preserve_other_components(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "AndroidManifest.xml"
            permissions = "".join('<uses-permission android:name="' + name + '"/>' for name in sorted(privacy.AD_PERMISSIONS))
            path.write_text(
                '<manifest xmlns:android="'
                + axml.ANDROID_NS
                + '"><uses-permission android:name="android.permission.INTERNET"/>'
                + permissions
                + '<application><meta-data android:name="firebase_analytics_collection_deactivated" android:value="true"/>'
                '<provider android:name="com.google.firebase.provider.FirebaseInitProvider"/>'
                '<receiver android:name="game.Notifications"/>'
                '<receiver android:name="com.adjust.sdk.AdjustReferrerReceiver"/></application></manifest>'
            )
            privacy.harden_text_manifest(path)
            first = path.read_bytes()
            privacy.harden_text_manifest(path)
            assert first == path.read_bytes()
            root = ET.parse(path).getroot()  # noqa: S314 - test parses its own manifest fixture
            name = "{" + axml.ANDROID_NS + "}name"
            assert [x.get(name) for x in root.findall("uses-permission")] == ["android.permission.INTERNET"]
            app = root.find("application")
            assert [x.get(name) for x in app.findall("receiver")] == ["game.Notifications"]
            assert app.find("provider").get(name) == "com.google.firebase.provider.FirebaseInitProvider"
            assert app.find("meta-data").get("{" + axml.ANDROID_NS + "}value") == "true"

    def test_native_patches_are_checked_idempotent_and_localized(self):
        source, offsets = elf()
        original = bytes(source)
        patched = privacy.patch_library(source)
        assert bytes(source) == original
        allowed = set()
        for site, offset in zip(privacy.SITES, offsets, strict=False):
            replacement = bytes.fromhex(site["replacement"])
            assert patched[offset : offset + len(replacement)] == replacement
            allowed.update(range(offset, offset + len(replacement)))
        assert all(a == b or index in allowed for index, (a, b) in enumerate(zip(original, patched, strict=False)))
        assert privacy.patch_library(patched) == patched

    def test_unknown_instruction_fails_before_mutating_input(self):
        source, offsets = elf()
        source[offsets[-1] + 12] ^= 1
        original = bytes(source)
        with pytest.raises(ValueError, match="Unsupported game binary"):
            privacy.patch_library(source)
        assert bytes(source) == original

    def test_library_file_is_patched_where_it_lies(self, monkeypatch):
        # The browser build keeps files in memory: the 127 MB library is not read whole.
        source, _ = elf()

        def fail_read_bytes(self):
            raise AssertionError("read the whole library")

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "libil2cpp.so"
            path.write_bytes(source)
            with monkeypatch.context() as patch_read:
                patch_read.setattr(Path, "read_bytes", fail_read_bytes)
                privacy.patch_library_file(path)
            assert path.read_bytes() == privacy.patch_library(source)
            privacy.patch_library_file(path)  # Already patched is fine.
            assert path.read_bytes() == privacy.patch_library(source)

    def test_unknown_library_file_is_left_alone(self):
        source, offsets = elf()
        source[offsets[-1] + 12] ^= 1
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "libil2cpp.so"
            path.write_bytes(source)
            with pytest.raises(ValueError, match="Unsupported game binary"):
                privacy.patch_library_file(path)
            assert path.read_bytes() == bytes(source)

    def test_non_executable_mapping_and_wrong_architecture_are_rejected(self):
        source, _ = elf()
        struct.pack_into("<I", source, 64 + 4, 4)
        with pytest.raises(ValueError, match="outside executable"):
            privacy.patch_library(source)
        struct.pack_into("<H", source, 18, 62)
        with pytest.raises(ValueError, match="ARM64"):
            privacy.patch_library(source)

    def test_real_game_messaging_and_rewards_boundary(self):
        apk = Path(__file__).resolve().parents[2] / "inputs/game-3.7.1.apk"
        if not apk.is_file():
            pytest.skip("requires the user's original APK")
        with zipfile.ZipFile(apk) as archive:
            library = archive.read("lib/arm64-v8a/libil2cpp.so")
            patched = privacy.patch_library(library)
            assert privacy.patch_library(patched) == patched
            segments = privacy._segments(library)
            # Messaging, ad display and IronSource availability/reward callbacks
            # retain the original game's instructions.
            for rva in (
                0x53C8CD4,
                0x53C9600,
                0x53C903C,
                0x53C9110,
                53027100,
                53027280,
                53028000,
                53027640,
                53026144,
                53025940,
                53026920,
                53025564,
                0x3291FB4,
                0x4AA866C,
                0x2808430,
            ):
                offset = next(file + rva - address for file, address, size in segments if address <= rva < address + size)
                assert patched[offset : offset + 16] == library[offset : offset + 16]
