"""The Japanese iOS game beside the Global one (ios/python/ios_regions.py, patch_game_ipa.py).

The synthetic tests need no game files. Set BUNKER_GLOBAL_IPA and BUNKER_JP_IPA (decrypted
3.7.1 IPAs) to check every address against the real games, and BUNKER_TEST_GLOBAL_MASTER and
BUNKER_TEST_JP_MASTER for the master data pairing; neither is modified.
"""
import io
import os
from pathlib import Path
import plistlib
import re
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ios/python"))
sys.path.insert(0, str(ROOT / "android/tools"))
import bunker_ios_update  # noqa: E402
import gimmick_capacity  # noqa: E402
import guerrilla_unlock  # noqa: E402
import ios_region_map  # noqa: E402
import ios_regions  # noqa: E402
import patch_game_ipa  # noqa: E402
import remain_days  # noqa: E402
import scroll_snap  # noqa: E402
import text_buffer  # noqa: E402

ALL_SITES = (text_buffer.SITES + scroll_snap.SITES + remain_days.SITES + gimmick_capacity.SITES
             + guerrilla_unlock.SITES + bunker_ios_update.ADJUST_SITES)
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
    with open(path, "wb") as handle:
        for offset, original, new in ios_regions.for_region(ALL_SITES, region):
            handle.seek(offset)
            handle.write(struct.pack("<I", new if patched else original))
        for _, offset, original, _ in (ios_region_map.JP_GAME if region == "jp" else ()):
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
        piece = self.data[self.at:self.at + self.size]
        self.at += len(piece)
        return piece


class Map(unittest.TestCase):
    def test_free_camera_checks_game_names_but_ignores_button_labels(self):
        names = hook_names(ROOT / "android/app/src/main/cpp/free_cam_ui.c")
        self.assertIn(b"AutoRunButtonAction", names)
        self.assertIn(b"_autoRunButton", names)
        self.assertNotIn(b"TURN", names)

    def test_every_site_has_a_japanese_place(self):
        for table in (text_buffer.SITES, scroll_snap.SITES, remain_days.SITES, gimmick_capacity.SITES,
                      guerrilla_unlock.SITES, bunker_ios_update.ADJUST_SITES):
            jp = ios_regions.for_region(table, "jp")
            self.assertEqual(len(jp), len(table))
            self.assertEqual(len({o for o, _, _ in jp}), len(table))
        self.assertEqual(ios_regions.for_region(text_buffer.SITES, "global"), text_buffer.SITES)
        with self.assertRaises(ValueError):
            ios_regions.for_region(text_buffer.SITES, "kr")

    def test_no_place_is_shared_between_the_games(self):
        # The fingerprint tells the games apart only when no site lies where the other game's does.
        g = {o for o, _, _ in ios_regions.fingerprint("global")}
        j = {o for o, _, _ in ios_regions.fingerprint("jp")}
        self.assertFalse(g & j)

    def test_the_guerrilla_code_calls_the_japanese_methods(self):
        def target(offset, word):
            imm = word & 0x3FFFFFF
            return offset + (imm - (1 << 26) if imm & 1 << 25 else imm) * 4
        jp = {o: new for o, _, new in ios_regions.for_region(guerrilla_unlock.SITES, "jp")}
        cave = ios_region_map.JP_OFFSETS[guerrilla_unlock.CAVE]
        calls = [target(cave + 4 * i, jp[cave + 4 * i]) for i in range(19) if jp[cave + 4 * i] >> 26 == 0b100101]
        # CalculatorGuerrillaQuest.TryGetGuerrillaFreeOpen, Component.get_gameObject, GameObject.SetActive
        self.assertEqual(calls, [0x22A54A0, 0x3EBC6B0, 0x3EC5778])
        end = ios_region_map.JP_OFFSETS[guerrilla_unlock.TIMETABLE_END]
        self.assertEqual(target(end, jp[end]), cave)

    def test_the_launcher_uses_the_maps_native_addresses(self):
        # LunarDisplay.m tells the games apart by il2cpp_init and reads Unity's manager table.
        source = (ROOT / "ios/launcher/LunarDisplay.m").read_text().lower()
        self.assertIn(f"== {ios_region_map.IL2CPP_INIT['jp']:#x}", source)
        for region in ("global", "jp"):
            load, table = ios_region_map.UNITY_MANAGERS[region]
            self.assertIn(f"{load:#x}", source)
            self.assertIn(f"{table:#x}", source)

    def test_the_japanese_game_is_left_alone_where_android_leaves_it(self):
        # Roulette ads (no IronSource in the Japanese game) and the voice step, as display_patch.c does.
        source = (ROOT / "ios/launcher/LunarDisplay.m").read_text()
        self.assertIn("!bunker_game_japanese && roulette_ads_init(", source)
        self.assertIn("!bunker_game_japanese && voice_language_init(", source)
        self.assertIn("-DBUNKER_GAME_REGION", (ROOT / "ios/tools/build_framework.sh").read_text())
        for name in ("bunker_button.c", "battle_mods_ui.c"):
            c = (ROOT / "android/app/src/main/cpp" / name).read_text()
            self.assertRegex(c, r"#if defined\(__ANDROID__\) \|\| defined\(BUNKER_GAME_REGION\)\n\s+if \(bunker_game_japanese\)")


class Identify(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_each_game_by_its_code_before_and_after_bunker(self):
        for region in ("global", "jp"):
            for patched in (False, True):
                path = sparse_unity(self.dir / f"{region}{patched}", region, patched)
                self.assertEqual(ios_regions.identify_file(path), region)
                self.assertEqual(ios_regions.identify_stream(Chunks(path.read_bytes())), region)

    def test_another_game_is_refused(self):
        path = self.dir / "other"
        path.write_bytes(b"\0" * 64)
        with self.assertRaisesRegex(RuntimeError, "Unsupported game"):
            ios_regions.identify_file(path)

    def test_an_ipa_by_its_code_not_its_name_or_bundle_id(self):
        jp = sparse_unity(self.dir / "jp", "jp")
        renamed = ipa(self.dir / "com.square-enix.NieRSPww_3.7.1.ipa", jp, "org.example.second")
        self.assertEqual(ios_regions.identify_ipa(renamed), "jp")
        self.assertEqual(ios_regions.identify_ipa(ipa(self.dir / "own.ipa", jp, "com.square-enix.NieRSPjp")), "jp")
        with self.assertRaisesRegex(RuntimeError, "bundle ID"):
            ios_regions.identify_ipa(ipa(self.dir / "mixed.ipa", jp, "com.square-enix.NieRSPww"))


class JapanesePatches(unittest.TestCase):
    def setUp(self):
        self.path = sparse_unity(Path(self.enterContext(tempfile.TemporaryDirectory())) / "UnityFramework", "jp")

    def bytes_at(self, offset, length):
        with open(self.path, "rb") as handle:
            handle.seek(offset)
            return handle.read(length)

    def test_every_change_is_written_with_the_port(self):
        with mock.patch("builtins.print"):
            self.assertEqual(patch_game_ipa.patch_jp_unity(self.path, 8003, log=lambda m: None), len(ios_region_map.JP_GAME))
        changes = {name: (offset, new) for name, offset, _, new in ios_region_map.JP_GAME}
        offset, _ = changes["NetworkConfig.get_OriginalServerPort"]
        self.assertEqual(self.bytes_at(offset, 8), struct.pack("<II", 0x52800000 | 8003 << 5, 0xD65F03C0))  # mov w0, #8003; ret
        offset, _ = changes["InitializeApiClient port"]
        self.assertEqual(self.bytes_at(offset, 4), struct.pack("<I", 0x52800002 | 8003 << 5))
        offset, new = changes["NetworkConfig.get_OriginalServerAddress (serialized host)"]
        self.assertEqual(self.bytes_at(offset, 4).hex(), "1f2003d5")  # nop: the metadata's loopback host wins
        # Again is fine: every place already holds its change.
        self.assertEqual(patch_game_ipa.patch_jp_unity(self.path, 8003, log=lambda m: None), len(ios_region_map.JP_GAME))

    def test_an_unknown_word_writes_nothing(self):
        _, offset, _, _ = ios_region_map.JP_GAME[-1]
        with open(self.path, "r+b") as handle:
            handle.seek(offset)
            handle.write(b"\xff" * 4)
        before = self.path.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "nothing was changed"):
            patch_game_ipa.patch_jp_unity(self.path, 8003, log=lambda m: None)
        self.assertEqual(self.path.read_bytes(), before)

    def test_the_global_game_goes_through_lunar_scripts_unchanged(self):
        root = self.path.parent
        jp = ipa(root / "jp.ipa", self.path, "com.square-enix.NieRSPjp")
        glob = ipa(root / "global.ipa", sparse_unity(root / "g", "global"), "com.square-enix.NieRSPww")
        upstream = mock.MagicMock()
        args = ["--grpc-addr", "127.0.0.1:8003", "--http-addr", "127.0.0.1:8080", "--auth-host", "127.0.0.1:3000"]
        with mock.patch.object(patch_game_ipa, "_upstream", return_value=upstream):
            seen = []
            upstream.main.side_effect = lambda: seen.append(list(sys.argv[1:]))
            self.assertEqual(patch_game_ipa.main([str(glob), *args, "-o", "out.ipa"]), "global")
            self.assertEqual(seen, [[str(glob), *args, "-o", "out.ipa"]])
            with mock.patch.object(patch_game_ipa, "patch_jp_app", return_value=14) as jp_app, mock.patch("builtins.print"), \
                    mock.patch.object(patch_game_ipa, "repack_ipa") as repack, \
                    mock.patch.object(patch_game_ipa, "unpack_ipa", lambda ipa, dest: zipfile.ZipFile(ipa).extractall(dest)):
                self.assertEqual(patch_game_ipa.main([str(jp), *args, "-o", str(root / "out.ipa")]), "jp")
            upstream.main.assert_called_once()  # not for the Japanese game
            self.assertEqual(jp_app.call_args.args[1:], (8003, 8080))
            repack.assert_called_once()


class Update(unittest.TestCase):
    def test_an_installed_japanese_app_gets_the_changes_at_its_places(self):
        with tempfile.TemporaryDirectory() as temp:
            path = sparse_unity(Path(temp) / "UnityFramework", "jp")
            # As lunar-scripts' "ret" (the Japanese patcher's) leaves the title screen.
            menu = ios_region_map.JP_OFFSETS[guerrilla_unlock.MENU_BUTTON]
            with open(path, "r+b") as handle:
                handle.seek(menu)
                handle.write(struct.pack("<I", 0xD65F03C0))
            self.assertEqual(bunker_ios_update.game_region(path), "jp")
            out = io.BytesIO()
            with open(path, "rb") as source:
                bunker_ios_update.patch_unity(source, out, region="jp")
            data = out.getvalue()
            for offset, _, new in ios_regions.for_region(bunker_ios_update.unity_sites(), "jp"):
                self.assertEqual(struct.unpack_from("<I", data, offset)[0], new)
            with open(path, "rb") as source, self.assertRaisesRegex(RuntimeError, "Unsupported game binary"):
                bunker_ios_update.patch_unity(source, io.BytesIO(), region="global")

    def test_the_updater_carries_the_region_modules(self):
        runtime = (ROOT / "ios/python/ios_runtime.py").read_text()
        modules, = re.findall(r"^UPDATER_MODULES = \(([^)]*)\)", runtime, re.M)
        for name in ("ios_regions", "ios_region_map"):
            self.assertIn(f'"{name}"', modules)
        site = (ROOT / "web/build_site.py").read_text()
        for path in ("ios/python/ios_regions.py", "ios/python/ios_region_map.py", "ios/tools/patch_game_ipa.py",
                     "android/tools/master_region.py"):
            self.assertIn(f'"{path}"', site)


@unittest.skipUnless(os.environ.get("BUNKER_GLOBAL_IPA") and os.environ.get("BUNKER_JP_IPA"),
                     "needs BUNKER_GLOBAL_IPA and BUNKER_JP_IPA")
class RealGames(unittest.TestCase):
    """Every address against the real games: each site holds its original in the game it is for."""

    @classmethod
    def setUpClass(cls):
        cls.unity, cls.metadata = {}, {}
        for region, name in (("global", "BUNKER_GLOBAL_IPA"), ("jp", "BUNKER_JP_IPA")):
            with zipfile.ZipFile(os.environ[name]) as z:
                cls.unity[region] = z.read(UNITY)
                cls.metadata[region] = z.read("Payload/NieR.app/Data/Managed/Metadata/global-metadata.dat")
            assert ios_regions.identify_ipa(os.environ[name]) == region

    def word(self, region, offset):
        return struct.unpack_from("<I", self.unity[region], offset)[0]

    def test_every_site_holds_its_original(self):
        menu = guerrilla_unlock.MENU_BUTTON  # lunar-scripts makes it "ret" first
        for region in ("global", "jp"):
            for offset, original, new in ios_regions.for_region(ALL_SITES, region):
                if original == new and offset == (menu if region == "global" else ios_region_map.JP_OFFSETS[menu]):
                    continue
                self.assertEqual(self.word(region, offset), original, f"{region} 0x{offset:X}")

    def test_every_japanese_game_patch_holds_its_original(self):
        for name, offset, original, _ in ios_region_map.JP_GAME:
            self.assertEqual(self.unity["jp"][offset:offset + len(original) // 2].hex(), original, name)

    def test_the_native_addresses(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("patch_ipa", ROOT / "upstream/lunar-scripts/ios/patch_ipa.py")
        upstream = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(upstream)
        for region in ("global", "jp"):
            self.assertEqual(upstream._parse_macho_symbols(self.unity[region])["_il2cpp_init"], ios_region_map.IL2CPP_INIT[region])
            load, _ = ios_region_map.UNITY_MANAGERS[region]
            self.assertEqual(self.word(region, load), 0xF860D900)  # ldr x0, [x8, w0, sxtw #3]

    def test_the_hooks_find_their_names_in_the_japanese_game(self):
        # The launcher's hooks look the game's classes, methods and fields up by name. Every name the
        # Global game has is in the Japanese one, but IronSource's (its ads, left alone there).
        names = {region: set(re.findall(rb"[A-Za-z_<>.`0-9$|]+", self.metadata[region])) for region in self.metadata}
        cpp = ROOT / "android/app/src/main/cpp"
        sources = [ROOT / "ios/launcher/LunarDisplay.m", ROOT / "ios/launcher/LunarLauncher.m"] + [
            cpp / f"{n}.c" for n in ("flying_mom", "render_pace", "badge_pace", "render_effects", "render_supersample", "bunker_button",
                                     "controller_actions", "title_now", "big_hunt_season", "arena_season", "battle_mods",
                                     "battle_mods_ui", "voice_language", "free_cam", "free_cam_ui")]
        for source in sources:
            missing = (hook_names(source) & names["global"]) - names["jp"]
            self.assertFalse(missing, f"{source.name}: {sorted(missing)}")
        roulette = (cpp / "roulette_ads.c").read_text()
        self.assertIn('"IronSource"', roulette)
        self.assertNotIn(b"IronSourceEvents", names["jp"])


@unittest.skipUnless(os.environ.get("BUNKER_TEST_GLOBAL_MASTER") and os.environ.get("BUNKER_TEST_JP_MASTER"),
                     "needs BUNKER_TEST_GLOBAL_MASTER and BUNKER_TEST_JP_MASTER")
class MasterPairing(unittest.TestCase):
    def test_each_master_by_its_contents_and_the_other_games_warns(self):
        import master_region
        data = {region: Path(os.environ[name]).read_bytes()
                for region, name in (("global", "BUNKER_TEST_GLOBAL_MASTER"), ("jp", "BUNKER_TEST_JP_MASTER"))}
        self.assertEqual(master_region.master_region(data["global"]), "global")
        self.assertEqual(master_region.master_region(data["jp"]), "jp")
        self.assertIsNone(master_region.pairing_warning("jp", data["jp"], "Japanese"))
        self.assertIn("20240405123139.bin.e", master_region.pairing_warning("jp", data["global"], "Japanese"))
        self.assertIsNone(master_region.master_region(b"not master data" * 10))


if __name__ == "__main__":
    unittest.main()
