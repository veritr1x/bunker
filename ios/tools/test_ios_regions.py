"""The Japanese iOS game beside the Global one (ios/python/ios_regions.py, patch_game_ipa.py).

The synthetic tests need no game files. Set BUNKER_GLOBAL_IPA and BUNKER_JP_IPA (decrypted
3.7.1 IPAs) to check every address against the real games, and BUNKER_TEST_GLOBAL_MASTER and
BUNKER_TEST_JP_MASTER for the master data pairing; neither is modified.
"""

import importlib.util
import io
import os
import plistlib
import re
import struct
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import bunker_ios_update
import gimmick_capacity
import guerrilla_unlock
import ios_region_map
import ios_regions
import master_region
import patch_game_ipa
import pytest
import remain_days
import scroll_snap
import text_buffer

ROOT = Path(__file__).resolve().parents[2]

ALL_SITES = (
    text_buffer.SITES
    + scroll_snap.SITES
    + remain_days.SITES
    + gimmick_capacity.SITES
    + guerrilla_unlock.SITES
    + bunker_ios_update.ADJUST_SITES
)
UNITY = "Payload/NieR.app/Frameworks/UnityFramework.framework/UnityFramework"


def hook_names(source):
    text = re.sub(rb"//[^\n]*", b"", source.read_bytes())
    if source.name == "free_cam_ui.c":
        # Bunker creates these buttons. Their labels (e.g. TURN) can also
        # appear incidentally in one game's metadata.
        text = re.sub(rb"\bchoices\[\]\s*=\s*\{.*?\};", b"", text, flags=re.DOTALL)
    return set(re.findall(rb'"([A-Za-z_<>][A-Za-z0-9_<>.`$|]*)"', text))


def sparse_unity(path, region, patched=False):
    """A stand-in UnityFramework holding only the region's site words (zeros elsewhere)."""
    with Path(path).open("wb") as handle:
        for offset, original, new in ios_regions.for_region(ALL_SITES, region) + ios_regions.library_story_sites(region):
            handle.seek(offset)
            handle.write(struct.pack("<I", new if patched else original))
        for _, offset, original, _ in ios_region_map.JP_GAME if region == "jp" else ():
            handle.seek(offset)
            handle.write(bytes.fromhex(original))
    return path


def ipa(path, unity, bundle_id):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Payload/NieR.app/Info.plist", plistlib.dumps({"CFBundleIdentifier": bundle_id, "CFBundleExecutable": "NieR"}))
        z.write(unity, UNITY)
    return path


class Chunks(io.RawIOBase):
    """Reads in pieces of an odd size, so words fall across two reads."""

    def __init__(self, data, size=4093):
        self.data, self.at, self.size = data, 0, size

    def read(self, n=-1):
        piece = self.data[self.at : self.at + self.size]
        self.at += len(piece)
        return piece


class TestMap:
    def test_free_camera_checks_game_names_but_ignores_button_labels(self):
        names = hook_names(ROOT / "native/camera/free_cam_ui.c")
        assert b"AutoRunButtonAction" in names
        assert b"_autoRunButton" in names
        assert b"TURN" not in names

    def test_every_site_has_a_japanese_place(self):
        for table in (
            text_buffer.SITES,
            scroll_snap.SITES,
            remain_days.SITES,
            gimmick_capacity.SITES,
            guerrilla_unlock.SITES,
            bunker_ios_update.ADJUST_SITES,
        ):
            jp = ios_regions.for_region(table, "jp")
            assert len(jp) == len(table)
            assert len({o for o, _, _ in jp}) == len(table)
        assert ios_regions.for_region(text_buffer.SITES, "global") == text_buffer.SITES
        with pytest.raises(ValueError, match="Unknown game: kr"):
            ios_regions.for_region(text_buffer.SITES, "kr")

    def test_no_place_is_shared_between_the_games(self):
        # The fingerprint tells the games apart only when no site lies where the other game's does.
        g = {o for o, _, _ in ios_regions.fingerprint("global")}
        j = {o for o, _, _ in ios_regions.fingerprint("jp")}
        assert not (g & j)

    def test_the_guerrilla_code_calls_the_japanese_methods(self):
        def target(offset, word):
            imm = word & 0x3FFFFFF
            return offset + (imm - (1 << 26) if imm & 1 << 25 else imm) * 4

        jp = {o: new for o, _, new in ios_regions.for_region(guerrilla_unlock.SITES, "jp")}
        cave = ios_region_map.JP_OFFSETS[guerrilla_unlock.CAVE]
        calls = [target(cave + 4 * i, jp[cave + 4 * i]) for i in range(19) if jp[cave + 4 * i] >> 26 == 0b100101]
        # CalculatorGuerrillaQuest.TryGetGuerrillaFreeOpen, Component.get_gameObject, GameObject.SetActive
        assert calls == [0x22A54A0, 0x3EBC6B0, 0x3EC5778]
        end = ios_region_map.JP_OFFSETS[guerrilla_unlock.TIMETABLE_END]
        assert target(end, jp[end]) == cave

    @pytest.mark.parametrize(("region", "flag"), [("global", 0x6787FFC), ("jp", 0x6027FFC)])
    def test_library_calls_preserve_the_off_path(self, region, flag):
        def target(pc, instruction):
            delta = instruction & 0x3FFFFFF
            return pc + (delta - (1 << 26) if delta & (1 << 25) else delta) * 4

        launcher = (ROOT / "ios/launcher/LunarDisplay.m").read_text(encoding="utf-8").lower()
        sites = ios_regions.library_story_sites(region)
        words = {pc: new for pc, _, new in sites}
        assert len(words) == len(sites)
        assert f"{flag:#x}" in launcher
        calls = [(pc, old, new) for pc, old, new in sites if old]
        assert len(calls) == 30
        for pc, old, new in calls:
            assert new >> 26 == old >> 26 == 0b100101  # BL
            stub = target(pc, new)
            page = (stub >> 12) + ((words[stub] >> 3) & 0x1FFFFC) + ((words[stub] >> 29) & 3)
            assert page * 4096 + ((words[stub + 4] >> 10) & 4095) == flag
            yes = stub + 8 + ((words[stub + 8] >> 5) & 0x7FFFF) * 4
            assert (words[yes], words[yes + 4]) == (0x52800020, 0xD65F03C0)
            assert f"{yes:#x}" in launcher
            assert words[stub + 12] >> 26 == 0b000101  # B preserves the caller's link register
            assert target(stub + 12, words[stub + 12]) == target(pc, old)

    def test_the_launcher_uses_the_maps_native_addresses(self):
        # LunarDisplay.m tells the games apart by il2cpp_init and reads Unity's manager table.
        source = (ROOT / "ios/launcher/LunarDisplay.m").read_text(encoding="utf-8").lower()
        assert f"== {ios_region_map.IL2CPP_INIT['jp']:#x}" in source
        for region in ("global", "jp"):
            load, table = ios_region_map.UNITY_MANAGERS[region]
            assert f"{load:#x}" in source
            assert f"{table:#x}" in source

    def test_the_japanese_game_is_left_alone_where_android_leaves_it(self):
        # Roulette ads (no IronSource in the Japanese game) and the voice step, as display_patch.c does.
        source = (ROOT / "ios/launcher/LunarDisplay.m").read_text(encoding="utf-8")
        assert "!bunker_game_japanese && roulette_ads_init(" in source
        assert "!bunker_game_japanese && voice_language_init(" in source
        assert "-DBUNKER_GAME_REGION" in (ROOT / "ios/tools/build_framework.sh").read_text(encoding="utf-8")
        for name in ("ui/bunker_button.c", "battle/battle_mods_ui.c"):
            c = (ROOT / "native" / name).read_text(encoding="utf-8")
            assert re.search(r"#if defined\(__ANDROID__\) \|\| defined\(BUNKER_GAME_REGION\)\n\s+if \(bunker_game_japanese\)", c)


class TestIdentify:
    @pytest.fixture(autouse=True)
    def _temp_dir(self, tmp_path):
        self.dir = tmp_path

    def test_each_game_by_its_code_before_and_after_bunker(self):
        for region in ("global", "jp"):
            for patched in (False, True):
                path = sparse_unity(self.dir / f"{region}{patched}", region, patched)
                assert ios_regions.identify_file(path) == region
                assert ios_regions.identify_stream(Chunks(path.read_bytes())) == region

    def test_another_game_is_refused(self):
        path = self.dir / "other"
        path.write_bytes(b"\0" * 64)
        with pytest.raises(RuntimeError, match="Unsupported game"):
            ios_regions.identify_file(path)

    def test_an_ipa_by_its_code_not_its_name_or_bundle_id(self):
        jp = sparse_unity(self.dir / "jp", "jp")
        renamed = ipa(self.dir / "com.square-enix.NieRSPww_3.7.1.ipa", jp, "org.example.second")
        assert ios_regions.identify_ipa(renamed) == "jp"
        assert ios_regions.identify_ipa(ipa(self.dir / "own.ipa", jp, "com.square-enix.NieRSPjp")) == "jp"
        with pytest.raises(RuntimeError, match="bundle ID"):
            ios_regions.identify_ipa(ipa(self.dir / "mixed.ipa", jp, "com.square-enix.NieRSPww"))


class TestJapanesePatches:
    @pytest.fixture(autouse=True)
    def _japanese_unity(self, tmp_path):
        self.path = sparse_unity(tmp_path / "UnityFramework", "jp")

    def bytes_at(self, offset, length):
        with self.path.open("rb") as handle:
            handle.seek(offset)
            return handle.read(length)

    def test_every_change_is_written_with_the_port(self, monkeypatch):
        monkeypatch.setattr("builtins.print", lambda *args, **kwargs: None)
        assert patch_game_ipa.patch_jp_unity(self.path, 8003, log=lambda m: None) == len(ios_region_map.JP_GAME)
        changes = {name: (offset, new) for name, offset, _, new in ios_region_map.JP_GAME}
        offset, _ = changes["NetworkConfig.get_OriginalServerPort"]
        assert self.bytes_at(offset, 8) == struct.pack("<II", 0x52800000 | 8003 << 5, 0xD65F03C0)  # mov w0, #8003; ret
        offset, _ = changes["InitializeApiClient port"]
        assert self.bytes_at(offset, 4) == struct.pack("<I", 0x52800002 | 8003 << 5)
        offset, _ = changes["NetworkConfig.get_OriginalServerAddress (serialized host)"]
        assert self.bytes_at(offset, 4).hex() == "1f2003d5"  # nop: the metadata's loopback host wins
        # Again is fine: every place already holds its change.
        assert patch_game_ipa.patch_jp_unity(self.path, 8003, log=lambda m: None) == len(ios_region_map.JP_GAME)

    def test_an_unknown_word_writes_nothing(self):
        _, offset, _, _ = ios_region_map.JP_GAME[-1]
        with self.path.open("r+b") as handle:
            handle.seek(offset)
            handle.write(b"\xff" * 4)
        before = self.path.read_bytes()
        with pytest.raises(RuntimeError, match="nothing was changed"):
            patch_game_ipa.patch_jp_unity(self.path, 8003, log=lambda m: None)
        assert self.path.read_bytes() == before

    def test_the_global_game_goes_through_lunar_scripts_unchanged(self, monkeypatch):
        root = self.path.parent
        jp = ipa(root / "jp.ipa", self.path, "com.square-enix.NieRSPjp")
        glob = ipa(root / "global.ipa", sparse_unity(root / "g", "global"), "com.square-enix.NieRSPww")
        seen = []

        def upstream_main():
            seen.append(list(sys.argv[1:]))

        upstream = SimpleNamespace(main=upstream_main)
        monkeypatch.setattr(patch_game_ipa, "_upstream", lambda: upstream)
        args = ["--grpc-addr", "127.0.0.1:8003", "--http-addr", "127.0.0.1:8080", "--auth-host", "127.0.0.1:3000"]
        assert patch_game_ipa.main([str(glob), *args, "-o", "out.ipa"]) == "global"
        assert seen == [[str(glob), *args, "-o", "out.ipa"]]
        jp_app_calls = []

        def patch_jp_app(app, grpc_port, http_port, log=print):
            jp_app_calls.append((app, grpc_port, http_port))
            return 14

        repack_calls = []

        def repack(source, output):
            repack_calls.append((source, output))

        monkeypatch.setattr(patch_game_ipa, "patch_jp_app", patch_jp_app)
        monkeypatch.setattr("builtins.print", lambda *args, **kwargs: None)
        monkeypatch.setattr(patch_game_ipa, "repack_ipa", repack)
        monkeypatch.setattr(patch_game_ipa, "unpack_ipa", lambda ipa, dest: zipfile.ZipFile(ipa).extractall(dest))
        assert patch_game_ipa.main([str(jp), *args, "-o", str(root / "out.ipa")]) == "jp"
        assert len(seen) == 1  # not for the Japanese game
        assert jp_app_calls[0][1:] == (8003, 8080)
        assert len(repack_calls) == 1


class TestUpdate:
    def test_an_installed_japanese_app_gets_the_changes_at_its_places(self, tmp_path):
        path = sparse_unity(tmp_path / "UnityFramework", "jp")
        # As lunar-scripts' "ret" (the Japanese patcher's) leaves the title screen.
        menu = ios_region_map.JP_OFFSETS[guerrilla_unlock.MENU_BUTTON]
        with path.open("r+b") as handle:
            handle.seek(menu)
            handle.write(struct.pack("<I", 0xD65F03C0))
        assert bunker_ios_update.game_region(path) == "jp"
        out = io.BytesIO()
        with path.open("rb") as source:
            bunker_ios_update.patch_unity(source, out, region="jp")
        data = out.getvalue()
        for offset, _, new in ios_regions.for_region(bunker_ios_update.unity_sites(), "jp") + ios_regions.library_story_sites("jp"):
            assert struct.unpack_from("<I", data, offset)[0] == new
        with path.open("rb") as source, pytest.raises(RuntimeError, match="Unsupported game binary"):
            bunker_ios_update.patch_unity(source, io.BytesIO(), region="global")

    def test_the_updater_carries_the_region_modules(self):
        runtime = (ROOT / "ios/python/ios_runtime.py").read_text(encoding="utf-8")
        (modules,) = re.findall(r"^UPDATER_MODULES = \(([^)]*)\)", runtime, re.MULTILINE)
        for name in ("ios_regions", "ios_region_map"):
            assert f'"{name}"' in modules
        site = (ROOT / "web/build_site.py").read_text(encoding="utf-8")
        for path in (
            "ios/python/ios_regions.py",
            "ios/python/ios_region_map.py",
            "ios/tools/patch_game_ipa.py",
            "android/tools/master_region.py",
        ):
            assert f'"{path}"' in site


@pytest.fixture(scope="class")
def real_games():
    unity, metadata = {}, {}
    for region, name in (("global", "BUNKER_GLOBAL_IPA"), ("jp", "BUNKER_JP_IPA")):
        with zipfile.ZipFile(os.environ[name]) as z:
            unity[region] = z.read(UNITY)
            metadata[region] = z.read("Payload/NieR.app/Data/Managed/Metadata/global-metadata.dat")
        assert ios_regions.identify_ipa(os.environ[name]) == region
    return SimpleNamespace(unity=unity, metadata=metadata)


def word(unity, region, offset):
    return struct.unpack_from("<I", unity[region], offset)[0]


@pytest.mark.skipif(
    not (os.environ.get("BUNKER_GLOBAL_IPA") and os.environ.get("BUNKER_JP_IPA")), reason="needs BUNKER_GLOBAL_IPA and BUNKER_JP_IPA"
)
class TestRealGames:
    """Every address against the real games: each site holds its original in the game it is for."""

    def test_every_site_holds_its_original(self, real_games):
        menu = guerrilla_unlock.MENU_BUTTON  # lunar-scripts makes it "ret" first
        for region in ("global", "jp"):
            for offset, original, new in ios_regions.for_region(ALL_SITES, region) + ios_regions.library_story_sites(region):
                if original == new and offset == (menu if region == "global" else ios_region_map.JP_OFFSETS[menu]):
                    continue
                assert word(real_games.unity, region, offset) == original, f"{region} 0x{offset:X}"

    def test_every_japanese_game_patch_holds_its_original(self, real_games):
        for name, offset, original, _ in ios_region_map.JP_GAME:
            assert real_games.unity["jp"][offset : offset + len(original) // 2].hex() == original, name

    def test_the_native_addresses(self, real_games):
        spec = importlib.util.spec_from_file_location("patch_ipa", ROOT / "upstream/lunar-scripts/ios/patch_ipa.py")
        upstream = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(upstream)
        for region in ("global", "jp"):
            assert upstream._parse_macho_symbols(real_games.unity[region])["_il2cpp_init"] == ios_region_map.IL2CPP_INIT[region]
            load, _ = ios_region_map.UNITY_MANAGERS[region]
            assert word(real_games.unity, region, load) == 0xF860D900  # ldr x0, [x8, w0, sxtw #3]

    def test_the_hooks_find_their_names_in_the_japanese_game(self, real_games):
        # The launcher's hooks look the game's classes, methods and fields up by name. Every name the
        # Global game has is in the Japanese one, but IronSource's (its ads, left alone there).
        names = {region: set(re.findall(rb"[A-Za-z_<>.`0-9$|]+", real_games.metadata[region])) for region in real_games.metadata}
        cpp = ROOT / "native"
        sources = [ROOT / "ios/launcher/LunarDisplay.m", ROOT / "ios/launcher/LunarLauncher.m"] + [
            cpp / f"{n}.c"
            for n in (
                "flying_mom",
                "render_pace",
                "badge_pace",
                "story_pace",
                "follower_pace",
                "render_effects",
                "render_supersample",
                "bunker_button",
                "controller_actions",
                "title_now",
                "big_hunt_season",
                "arena_season",
                "battle_mods",
                "battle_mods_ui",
                "voice_language",
                "free_cam",
                "free_cam_ui",
            )
        ]
        for source in sources:
            missing = (hook_names(source) & names["global"]) - names["jp"]
            assert not missing, f"{source.name}: {sorted(missing)}"
        roulette = (cpp / "roulette_ads.c").read_text(encoding="utf-8")
        assert '"IronSource"' in roulette
        assert b"IronSourceEvents" not in names["jp"]


@pytest.mark.skipif(
    not (os.environ.get("BUNKER_TEST_GLOBAL_MASTER") and os.environ.get("BUNKER_TEST_JP_MASTER")),
    reason="needs BUNKER_TEST_GLOBAL_MASTER and BUNKER_TEST_JP_MASTER",
)
class TestMasterPairing:
    def test_each_master_by_its_contents_and_the_other_games_warns(self):
        data = {
            region: Path(os.environ[name]).read_bytes()
            for region, name in (("global", "BUNKER_TEST_GLOBAL_MASTER"), ("jp", "BUNKER_TEST_JP_MASTER"))
        }
        assert master_region.master_region(data["global"]) == "global"
        assert master_region.master_region(data["jp"]) == "jp"
        assert master_region.pairing_warning("jp", data["jp"], "Japanese") is None
        assert "20240405123139.bin.e" in master_region.pairing_warning("jp", data["global"], "Japanese")
        assert master_region.master_region(b"not master data" * 10) is None
