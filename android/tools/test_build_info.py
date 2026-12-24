"""What a Bunker APK records about itself (assets/lunar/build.json)."""

import io
import zipfile

import build_info
import pytest


def zip_of(entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, content in entries.items():
            z.writestr(name, content)
    data.seek(0)
    return zipfile.ZipFile(data)


class TestBuildInfo:
    def test_android_version_code_follows_bunker_releases(self):
        code = build_info.android_version_code
        assert code("2.8.1+dev.807d750") == 2_008_001
        assert code("2.8.1+dev") == code("2.8.1")
        assert code("2.8.1") > 152
        assert code("2.8.1") < code("2.8.2")
        assert code("2.8.999") < code("2.9.0")
        assert code("2.999.999") < code("3.0.0")
        for bad in ("dev", "2.8", "0.0.0", "2.1000.0", "2.8.1000", "2100.0.1"):
            with pytest.raises(ValueError, match="Bunker version"):
                code(bad)
        with pytest.raises(ValueError, match="Bunker version"):
            build_info.companion_version_code(zip_of({}))

    def test_describe(self):
        companion = zip_of(
            {
                "classes.dex": "d",
                "lib/arm64-v8a/liblunar.so": "l",
                "lib/arm64-v8a/libbunkerdisplay.so": "b",
                "assets/lunar/bunker-version.txt": "1.2.3\n",
            }
        )
        info = build_info.describe(companion, game_dex=2, port_offset=5)
        assert info["version"] == "1.2.3"
        assert info["gameDex"] == 2
        assert info["portOffset"] == 5
        assert info["gamePatch"] == build_info.GAME_PATCH
        assert info["bunkerLibs"] == ["lib/arm64-v8a/libbunkerdisplay.so", "lib/arm64-v8a/liblunar.so"]

    def test_describe_without_version_file(self):
        assert build_info.describe(zip_of({"classes.dex": "d"}), 1, 0)["version"] == "dev"

    def test_describe_records_app_identity_only_when_set(self):
        companion = zip_of({"lib/arm64-v8a/liblunar.so": b""})
        plain = build_info.describe(companion, 1, 0)
        assert "appId" not in plain
        assert "appName" not in plain
        copy = build_info.describe(companion, 1, 10000, app_id="com.example.nier2", app_name="NieR 2")
        assert (copy["appId"], copy["appName"]) == ("com.example.nier2", "NieR 2")
        assert "appName" not in build_info.describe(companion, 1, 10000, app_id="com.example.nier2")

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            pytest.param("classes3.dex", True, id="classes3.dex"),
            pytest.param("classes4.dex", True, id="classes4.dex"),
            pytest.param("lib/arm64-v8a/liblunar.so", True, id="liblunar.so"),
            pytest.param("assets/chaquopy/a", True, id="chaquopy-asset"),
            pytest.param("assets/lunar/build.json", True, id="build-json"),
            pytest.param("classes.dex", False, id="classes.dex"),
            pytest.param("classes2.dex", False, id="classes2.dex"),
            pytest.param("lib/arm64-v8a/libil2cpp.so", False, id="libil2cpp.so"),
            pytest.param("assets/bin/Data/x", False, id="game-data"),
            pytest.param("AndroidManifest.xml", False, id="manifest"),
        ],
    )
    def test_is_bunker_entry(self, name, expected):
        info = {"gameDex": 2, "bunkerLibs": ["lib/arm64-v8a/liblunar.so"]}
        assert build_info.is_bunker_entry(name, info) == expected, name

    def test_old_launcher_bundle_cannot_claim_new_game_patch(self):
        for entries in [{}, {build_info.COMPANION_PATCH_ENTRY: str(build_info.GAME_PATCH - 1)}]:
            with pytest.raises(RuntimeError, match="launcher bundle is out of date"):
                build_info.check_companion(zip_of(entries))
        build_info.check_companion(zip_of({build_info.COMPANION_PATCH_ENTRY: str(build_info.GAME_PATCH)}))
