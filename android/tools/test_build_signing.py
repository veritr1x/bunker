#!/usr/bin/env python3
"""Every Bunker APK, built here or in the web builder, is signed with the one public Bunker key
(web/signing/bunker-key.p12): any build installs over any other and keeps its data, and each can update
itself (Updater.bunkerKey checks for that key)."""

from pathlib import Path

import package_game
import pytest

ROOT = Path(__file__).resolve().parents[2]


class TestSigning:
    def test_decoded_game_version_matches_binary_manifest(self):
        for q in ("", "'", '"'):
            src = f"  minSdkVersion: {q}24{q}\n  targetSdkVersion: 33\n  versionCode: {q}152{q}\n  versionName: 3.7.1\n"
            expected = src.replace("24", "28").replace("152", "2008001")
            assert package_game.apktool_versions(src, 2_008_001) == expected
            assert package_game.apktool_versions(expected, 2_008_001) == expected

    def test_signs_with_the_public_bunker_key(self):
        args = [str(a) for a in package_game.signing_args(Path("tools"), Path("out.apk"))]
        assert args[:2] == [str(Path("tools") / "apksigner"), "sign"]
        assert Path(args[args.index("--ks") + 1]) == ROOT / "web/signing/bunker-key.p12"
        assert args[args.index("--ks-key-alias") + 1] == "bunker"
        assert args[args.index("--ks-pass") + 1] == "pass:bunker"
        assert args[args.index("--key-pass") + 1] == "pass:bunker"
        assert args[-1] == "out.apk"
        assert (ROOT / "web/signing/bunker-key.p12").is_file()

    @pytest.mark.parametrize(
        "gone",
        [
            pytest.param("--keystore", id="keystore-flag"),
            pytest.param("lunar-local", id="local-alias"),
            pytest.param("keytool", id="keytool"),
        ],
    )
    def test_no_local_key(self, gone):
        source = (ROOT / "android/tools/package_game.py").read_text() + (ROOT / "scripts/build.py").read_text()
        assert gone not in source
