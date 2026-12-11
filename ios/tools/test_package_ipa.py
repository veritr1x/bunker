"""Packaging checks on tiny generated binaries; no game files are needed."""
import os
from pathlib import Path
import plistlib
import subprocess
import re
import tempfile
import unittest
import zipfile
from unittest import mock

from package_ipa import LAUNCHER, dylibs, insert_dylib, patch_info, turn_off_adjust, write_ipa
from bunker_ios_update import ADJUST_SITES
from text_buffer import SITES, patch_text_buffer


def build_executable(directory, *flags):
    source = Path(directory) / "main.c"
    source.write_text("int main(void) { return 0; }\n")
    output = Path(directory) / "Game"
    sdk = subprocess.check_output(["xcrun", "--sdk", "iphoneos", "--show-sdk-path"], text=True).strip()
    subprocess.run(["xcrun", "--sdk", "iphoneos", "clang", "-isysroot", sdk, "-arch", "arm64",
                    "-miphoneos-version-min=14.0", *flags, str(source), "-o", str(output)], check=True)
    return output


class InsertDylibTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def test_adds_launcher_once_and_keeps_existing_libraries(self):
        executable = build_executable(self.temp.name, "-Wl,-headerpad,0x1000")
        before = dylibs(executable.read_bytes())
        self.assertTrue(insert_dylib(executable))
        after = dylibs(executable.read_bytes())
        self.assertEqual(after, before + [LAUNCHER])
        self.assertFalse(insert_dylib(executable))
        self.assertEqual(dylibs(executable.read_bytes()), after)
        listing = subprocess.check_output(["otool", "-L", str(executable)], text=True)
        self.assertIn(LAUNCHER, listing)

    def test_refuses_executable_without_header_space(self):
        executable = build_executable(self.temp.name, "-Wl,-headerpad,0")
        data = bytearray(executable.read_bytes())
        # Fill any remaining padding so no command can fit.
        size = int.from_bytes(data[20:24], "little")
        data[32 + size:32 + size + 4096] = b"\xff" * min(4096, len(data) - 32 - size)
        executable.write_bytes(data)
        with self.assertRaisesRegex(RuntimeError, "No free load-command space"):
            insert_dylib(executable)


class WriteIpaTests(unittest.TestCase):
    def test_entries_have_their_files_dates_and_never_the_first_moment(self):
        # The in-app updater zips the installed app again; a file at 1980-01-01 00:00 reads as 1979
        # in a time zone west of the one it was installed in, and zipfile refuses it.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            app = root / "Payload/NieR.app"
            app.mkdir(parents=True)
            (app / "old").write_bytes(b"x")
            (app / "new").write_bytes(b"y")
            os.utime(app / "old", (0, 0))
            os.utime(app / "new", (1_700_000_000, 1_700_000_000))
            write_ipa(root, root / "out.ipa")
            with zipfile.ZipFile(root / "out.ipa") as z:
                self.assertEqual(z.getinfo("Payload/NieR.app/new").date_time[0], 2023)
                self.assertEqual(z.getinfo("Payload/NieR.app/old").date_time, (1980, 1, 3, 0, 0, 0))


class InfoTests(unittest.TestCase):
    def test_enables_file_sharing_and_raises_minimum_os(self):
        with tempfile.TemporaryDirectory() as temp:
            app = Path(temp)
            with (app / "Info.plist").open("wb") as handle:
                plistlib.dump({"MinimumOSVersion": "11.0", "CFBundleIdentifier": "game", "CFBundleExecutable": "Game", "CFBundleDisplayName": "NieR"}, handle)
            info = patch_info(app, "org.example.nier")
            self.assertEqual(info["MinimumOSVersion"], "14.0")
            self.assertTrue(info["UIFileSharingEnabled"])
            self.assertTrue(info["LSSupportsOpeningDocumentsInPlace"])
            self.assertIn("Server setting", info["NSLocalNetworkUsageDescription"])  # iOS asks before the forwarder reaches a computer
            self.assertEqual(info["CFBundleIdentifier"], "org.example.nier")
            with (app / "Info.plist").open("rb") as handle:
                self.assertEqual(plistlib.load(handle)["CFBundleDisplayName"], "NieR")

    def test_second_copy_gets_its_bundle_id_and_name(self):
        import package_ipa
        with tempfile.TemporaryDirectory() as temp:
            app = Path(temp)
            original = {"CFBundleIdentifier": "com.square-enix.NieRSPww", "CFBundleExecutable": "Game", "CFBundleDisplayName": "NieR"}
            for options, expected in (({}, ("com.square-enix.NieRSPww", "NieR")),
                                      ({"bundle_id": "com.example.nier2", "display_name": "NieR 2"}, ("com.example.nier2", "NieR 2"))):
                with (app / "Info.plist").open("wb") as handle:
                    plistlib.dump(original, handle)
                with mock.patch.multiple(package_ipa, place=mock.DEFAULT, insert_dylib=mock.DEFAULT, patch_unity_connect=lambda b: b,
                                         add_letters=mock.DEFAULT, turn_off_adjust=mock.DEFAULT, patch_text_buffer=mock.DEFAULT,
                                         patch_words=mock.DEFAULT, game_region=lambda unity: "global"):
                    (app / package_ipa.SETTINGS).parent.mkdir(parents=True, exist_ok=True)
                    (app / package_ipa.SETTINGS).write_bytes(b"")
                    info = package_ipa.prepare_app(app, Path(temp) / "framework", **options)
                self.assertEqual((info["CFBundleIdentifier"], info["CFBundleDisplayName"]), expected)

    def test_menu_may_turn_upright_but_the_game_starts_on_its_side(self):
        with tempfile.TemporaryDirectory() as temp:
            app = Path(temp)
            landscape = ["UIInterfaceOrientationLandscapeRight", "UIInterfaceOrientationLandscapeLeft"]
            with (app / "Info.plist").open("wb") as handle:
                plistlib.dump({"CFBundleExecutable": "Game", "UISupportedInterfaceOrientations": landscape, "UIRequiresFullScreen": True}, handle)
            info = patch_info(app)
            self.assertNotIn("UIRequiresFullScreen", info)  # Stage Manager may resize it
            self.assertEqual(info["UISupportedInterfaceOrientations"], landscape + ["UIInterfaceOrientationPortrait"])
            self.assertEqual(info["UISupportedInterfaceOrientations~ipad"],
                             landscape + ["UIInterfaceOrientationPortrait", "UIInterfaceOrientationPortraitUpsideDown"])
            # Packaging twice adds nothing more.
            self.assertEqual(patch_info(app)["UISupportedInterfaceOrientations"], landscape + ["UIInterfaceOrientationPortrait"])

    def test_turns_analytics_off(self):
        with tempfile.TemporaryDirectory() as temp:
            app = Path(temp)
            with (app / "Info.plist").open("wb") as handle:
                plistlib.dump({"CFBundleExecutable": "Game", "FacebookAutoLogAppEventsEnabled": True,
                               "GADApplicationIdentifier": "ca-app-pub-1~2"}, handle)
            info = patch_info(app)
            self.assertTrue(info["FIREBASE_ANALYTICS_COLLECTION_DEACTIVATED"])
            for key in ("FirebaseCrashlyticsCollectionEnabled", "FirebaseMessagingAutoInitEnabled", "FacebookAutoInitEnabled",
                        "FacebookAutoLogAppEventsEnabled", "FacebookAdvertiserIDCollectionEnabled"):
                self.assertIs(info[key], False, key)
            self.assertEqual(info["GADApplicationIdentifier"], "ca-app-pub-1~2")  # AdMob stops the game without it


class TextBufferTests(unittest.TestCase):
    SITES = ((0x10, 0x531F7941, 0x0B0B0141), (0x20, 0x531F7901, 0x0B090101))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "UnityFramework"

    def write(self, words):
        data = bytearray(0x30)
        for offset, word in words:
            data[offset:offset + 4] = word.to_bytes(4, "little")
        self.path.write_bytes(data)

    def word(self, offset):
        return int.from_bytes(self.path.read_bytes()[offset:offset + 4], "little")

    def test_patches_each_site_once(self):
        self.write([(o, w) for o, w, _ in self.SITES])
        self.assertEqual(patch_text_buffer(self.path, self.SITES), 2)
        self.assertEqual([self.word(o) for o, _, _ in self.SITES], [p for _, _, p in self.SITES])
        self.assertEqual(patch_text_buffer(self.path, self.SITES), 0)

    def test_unknown_binary_is_left_alone(self):
        self.write([(0x10, 0x531F7941), (0x20, 0xD503201F)])
        before = self.path.read_bytes()
        with self.assertRaises(RuntimeError):
            patch_text_buffer(self.path, self.SITES)
        self.assertEqual(self.path.read_bytes(), before)

    def test_reads_only_the_patched_words(self):
        # The 109 MB library is patched where it lies: a browser build holds files in memory.
        self.write([(o, w) for o, w, _ in self.SITES])
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("read the whole file")):
            self.assertEqual(patch_text_buffer(self.path, self.SITES), 2)
        self.assertEqual([self.word(o) for o, _, _ in self.SITES], [p for _, _, p in self.SITES])

    def test_adjust_is_turned_off_in_place(self):
        (offset, original, patched), = ADJUST_SITES
        with self.path.open("wb") as handle:
            handle.seek(offset)
            handle.write(original.to_bytes(4, "little") + b"tail")
        self.assertEqual(turn_off_adjust(self.path), 1)
        self.assertEqual(self.word(offset), patched)
        self.assertEqual(self.path.read_bytes()[offset + 4:], b"tail")
        self.assertEqual(turn_off_adjust(self.path), 0)
        self.path.write_bytes(b"\0" * (offset + 4))
        with self.assertRaises(RuntimeError):
            turn_off_adjust(self.path)

    def test_sites_are_lsl_to_add(self):
        self.assertEqual(len(SITES), 58)
        for offset, original, patched in SITES:
            self.assertEqual(original & 0xFFFFFC1F, 0x531F7801)  # lsl w1, wN, #1
            self.assertEqual(patched & 0xFFE0FC1F, 0x0B000001)   # add w1, wN, wM
            self.assertEqual(original >> 5 & 31, patched >> 5 & 31)

class BunkerVersionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = Path(self.temp.name) / "Game.app"
        (self.app / "Frameworks/LunarTear.framework").mkdir(parents=True)
        with (self.app / "Info.plist").open("wb") as f:
            plistlib.dump({"CFBundleIdentifier": "a.b", "CFBundleExecutable": "Game", "MinimumOSVersion": "14.0"}, f)

    def test_records_the_framework_version(self):
        (self.app / "Frameworks/LunarTear.framework/build.json").write_text('{"version": "1.2.3"}')
        self.assertEqual(patch_info(self.app)["BunkerVersion"], "1.2.3")
        with (self.app / "Info.plist").open("rb") as f:
            self.assertEqual(plistlib.load(f)["BunkerVersion"], "1.2.3")

    def test_framework_without_version_is_dev(self):
        self.assertEqual(patch_info(self.app)["BunkerVersion"], "dev")


class GuerrillaUnlockTests(unittest.TestCase):
    def test_the_epilogue_jumps_to_code_that_ends_with_the_same_epilogue(self):
        import guerrilla_unlock as g

        def branch(offset, word):
            imm = word & 0x3FFFFFF
            return offset + (imm - (1 << 26) if imm & 1 << 25 else imm) * 4
        sites = {o: (orig, new) for o, orig, new in g.SITES}
        self.assertEqual(sites[g.MENU_BUTTON], (0xD65F03C0, 0xD65F03C0))  # Only into a method that already returns.
        original, jump = sites[g.TIMETABLE_END]
        self.assertEqual(jump >> 26, 0b000101)  # b
        self.assertEqual(branch(g.TIMETABLE_END, jump), g.CAVE)
        cave = [sites[g.CAVE + 4 * i][1] for i in range(19)]
        self.assertEqual(cave[14], original)  # The epilogue's first word, then the rest of it.
        self.assertEqual(cave[-1], 0xD65F03C0)
        calls = [branch(g.CAVE + 4 * i, w) for i, w in enumerate(cave) if w >> 26 == 0b100101]
        self.assertEqual(calls, [g.TRY_GET_FREE_OPEN, g.GET_GAME_OBJECT, g.SET_ACTIVE])
        self.assertLess(g.CAVE + 4 * 19, 0x1F1BD9C)  # Inside InitializeMenuButton.

    def test_an_unpatched_title_screen_is_left_alone(self):
        import guerrilla_unlock as g
        from text_buffer import patch_words
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "UnityFramework"
            with path.open("wb") as handle:
                for offset, original, _ in g.SITES:
                    handle.seek(offset)
                    handle.write(original.to_bytes(4, "little"))
                handle.seek(g.MENU_BUTTON)
                handle.write((0xD10103FF).to_bytes(4, "little"))  # The method's own first word: not returned yet.
            before = path.read_bytes()
            with self.assertRaises(RuntimeError):
                patch_words(path, g.SITES, "unsupported at 0x{offset:X}")
            self.assertEqual(path.read_bytes(), before)


class ScrollSnapTests(unittest.TestCase):
    def test_site_is_the_threshold_load(self):
        import scroll_snap
        (offset, original, patched), = scroll_snap.SITES
        self.assertEqual(original & 0xFFFFFFE0, 0xBD401900)  # ldr sN, [x8, #0x18]
        self.assertEqual(patched & 0xFFFFFFE0, 0x1E2E1000)   # fmov sN, #1.0
        self.assertEqual(original & 31, patched & 31)


class RemainDaysTests(unittest.TestCase):
    def test_each_caller_caps_the_days_then_jumps_to_its_call(self):
        import remain_days
        self.assertEqual(len(remain_days.SITES), 8)
        for start in (0, 4):
            sites = remain_days.SITES[start:start + 4]
            self.assertEqual([p for _, _, p in sites[:3]], [0x52807CE8, 0x6B08001F, 0x1A88D000])
            offset, original, patched = sites[3]
            self.assertEqual(original & 0xFFF8001F, 0x36480008)  # tbz w8, #9, ...
            self.assertEqual(offset + (patched & 0x3FFFFFF) * 4, offset + (original >> 5 & 0x3FFF) * 4 + 4)  # the call after the init check
            self.assertEqual([o - offset for o, _, _ in sites], [-12, -8, -4, 0])


class GimmickCapacityTests(unittest.TestCase):
    """The world map's gimmick tables hold 4096 rows instead of 1024 (gimmick_capacity.py)."""

    @staticmethod
    def movi_4s_lsl8(word):
        """(register, lane value) of "movi vD.4s, #imm8, lsl #8"; None otherwise."""
        if word & 0xFFF8FC00 != 0x4F002400:
            return None
        imm8 = (word >> 16 & 7) << 5 | (word >> 5 & 31)
        return word & 31, imm8 << 8

    def test_the_constructor_sizes_become_4096(self):
        import gimmick_capacity
        (offset, original, patched), = gimmick_capacity.SITES
        self.assertEqual(offset, 0x281F924)  # WorldMapGimmickModel..cctor
        self.assertEqual(self.movi_4s_lsl8(original), (1, 1024))
        self.assertEqual(self.movi_4s_lsl8(patched), (1, 4096))

    def test_new_builds_and_updates_apply_it(self):
        import bunker_ios_update, gimmick_capacity
        for site in gimmick_capacity.SITES:
            self.assertIn(site, bunker_ios_update.unity_sites())
        runtime = (Path(__file__).parents[1] / "python/ios_runtime.py").read_text()
        modules, = re.findall(r"^UPDATER_MODULES = \(([^)]*)\)", runtime, re.M)
        self.assertIn('"gimmick_capacity"', modules)
        self.assertIn("gimmick_capacity.SITES", (Path(__file__).parent / "package_ipa.py").read_text())


class AddLettersTests(unittest.TestCase):
    def test_fonts_get_letters_and_the_licence_ships(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "android/tools"))
        import game_fonts
        from package_ipa import add_letters
        from test_game_fonts import cff_font, font_object, has_mark, unity_file

        with tempfile.TemporaryDirectory() as temp:
            app = Path(temp) / "NieR.app"
            (app / "Data").mkdir(parents=True)
            fonts = [(i + 2, 128, font_object(g.name, cff_font({"A": 600, "Ж": 1000}, name=f"F{i}")))
                     for i, g in enumerate(game_fonts.GAME_FONTS)]
            (app / game_fonts.IOS_FONT_FILE).write_bytes(unity_file([(1, 114, b"behaviour")] + fonts))
            add_letters(app, log=lambda m: None)
            found = game_fonts.read_fonts(app / game_fonts.IOS_FONT_FILE)
            for g in game_fonts.GAME_FONTS:
                self.assertTrue(has_mark(found[g.name]), g.name)
            self.assertEqual((app / "NOTO_OFL.txt").read_bytes(), (game_fonts.NOTO / "OFL.txt").read_bytes())


if __name__ == "__main__":
    unittest.main()
