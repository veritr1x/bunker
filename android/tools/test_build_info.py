#!/usr/bin/env python3
"""What a Bunker APK records about itself (assets/lunar/build.json)."""
import io
import unittest
import zipfile

import build_info


def zip_of(entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, content in entries.items():
            z.writestr(name, content)
    data.seek(0)
    return zipfile.ZipFile(data)


class BuildInfoTests(unittest.TestCase):
    def test_android_version_code_follows_bunker_releases(self):
        code = build_info.android_version_code
        self.assertEqual(code("2.8.1+dev.807d750"), 2_008_001)
        self.assertEqual(code("2.8.1+dev"), code("2.8.1"))
        self.assertLess(152, code("2.8.1"))
        self.assertLess(code("2.8.1"), code("2.8.2"))
        self.assertLess(code("2.8.999"), code("2.9.0"))
        self.assertLess(code("2.999.999"), code("3.0.0"))
        for bad in ("dev", "2.8", "0.0.0", "2.1000.0", "2.8.1000", "2100.0.1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                code(bad)
        with self.assertRaises(ValueError):
            build_info.companion_version_code(zip_of({}))

    def test_describe(self):
        companion = zip_of({"classes.dex": "d", "lib/arm64-v8a/liblunar.so": "l", "lib/arm64-v8a/libbunkerdisplay.so": "b",
                            "assets/lunar/bunker-version.txt": "1.2.3\n"})
        info = build_info.describe(companion, game_dex=2, port_offset=5)
        self.assertEqual(info["version"], "1.2.3")
        self.assertEqual(info["gameDex"], 2)
        self.assertEqual(info["portOffset"], 5)
        self.assertEqual(info["gamePatch"], build_info.GAME_PATCH)
        self.assertEqual(info["bunkerLibs"], ["lib/arm64-v8a/libbunkerdisplay.so", "lib/arm64-v8a/liblunar.so"])

    def test_describe_without_version_file(self):
        self.assertEqual(build_info.describe(zip_of({"classes.dex": "d"}), 1, 0)["version"], "dev")

    def test_describe_records_app_identity_only_when_set(self):
        companion = zip_of({"lib/arm64-v8a/liblunar.so": b""})
        plain = build_info.describe(companion, 1, 0)
        self.assertNotIn("appId", plain)
        self.assertNotIn("appName", plain)
        copy = build_info.describe(companion, 1, 10000, app_id="com.example.nier2", app_name="NieR 2")
        self.assertEqual((copy["appId"], copy["appName"]), ("com.example.nier2", "NieR 2"))
        self.assertNotIn("appName", build_info.describe(companion, 1, 10000, app_id="com.example.nier2"))

    def test_is_bunker_entry(self):
        info = {"gameDex": 2, "bunkerLibs": ["lib/arm64-v8a/liblunar.so"]}
        for name in ["classes3.dex", "classes4.dex", "lib/arm64-v8a/liblunar.so", "assets/chaquopy/a", "assets/lunar/build.json"]:
            self.assertTrue(build_info.is_bunker_entry(name, info), name)
        for name in ["classes.dex", "classes2.dex", "lib/arm64-v8a/libil2cpp.so", "assets/bin/Data/x", "AndroidManifest.xml"]:
            self.assertFalse(build_info.is_bunker_entry(name, info), name)

    def test_old_launcher_bundle_cannot_claim_new_game_patch(self):
        for entries in [{}, {build_info.COMPANION_PATCH_ENTRY: str(build_info.GAME_PATCH - 1)}]:
            with self.assertRaisesRegex(RuntimeError, "launcher bundle is out of date"):
                build_info.check_companion(zip_of(entries))
        build_info.check_companion(zip_of({build_info.COMPANION_PATCH_ENTRY: str(build_info.GAME_PATCH)}))


if __name__ == "__main__":
    unittest.main()
