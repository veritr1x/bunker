"""Packaging checks on tiny generated binaries; no game files are needed."""

import os
import platform
import plistlib
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import bunker_ios_update
import game_fonts
import gimmick_capacity
import guerrilla_unlock
import package_ipa
import pytest
import remain_days
import scroll_snap
from bunker_ios_update import ADJUST_SITES
from package_ipa import LAUNCHER, add_letters, dylibs, insert_dylib, patch_info, turn_off_adjust, write_ipa
from test_game_fonts import cff_font, font_object, has_mark, unity_file
from text_buffer import SITES, patch_text_buffer, patch_words


def build_executable(directory, *flags):
    source = Path(directory) / "main.c"
    source.write_text("int main(void) { return 0; }\n")
    output = Path(directory) / "Game"
    sdk = subprocess.check_output(["xcrun", "--sdk", "iphoneos", "--show-sdk-path"], text=True).strip()  # noqa: S607
    subprocess.run(  # noqa: S603
        [  # noqa: S607
            "xcrun",
            "--sdk",
            "iphoneos",
            "clang",
            "-isysroot",
            sdk,
            "-arch",
            "arm64",
            "-miphoneos-version-min=14.0",
            *flags,
            str(source),
            "-o",
            str(output),
        ],
        check=True,
    )
    return output


HAVE_XCODE_TOOLS = platform.system() == "Darwin" and bool(shutil.which("xcrun") and shutil.which("otool"))


@pytest.mark.skipif(not HAVE_XCODE_TOOLS, reason="needs macOS Xcode tools (xcrun, otool)")
class TestInsertDylib:
    def test_adds_launcher_once_and_keeps_existing_libraries(self, tmp_path):
        executable = build_executable(tmp_path, "-Wl,-headerpad,0x1000")
        before = dylibs(executable.read_bytes())
        assert insert_dylib(executable)
        after = dylibs(executable.read_bytes())
        assert after == [*before, LAUNCHER]
        assert not insert_dylib(executable)
        assert dylibs(executable.read_bytes()) == after
        listing = subprocess.check_output(["otool", "-L", str(executable)], text=True)  # noqa: S603, S607
        assert LAUNCHER in listing

    def test_refuses_executable_without_header_space(self, tmp_path):
        executable = build_executable(tmp_path, "-Wl,-headerpad,0")
        data = bytearray(executable.read_bytes())
        # Fill any remaining padding so no command can fit.
        size = int.from_bytes(data[20:24], "little")
        data[32 + size : 32 + size + 4096] = b"\xff" * min(4096, len(data) - 32 - size)
        executable.write_bytes(data)
        with pytest.raises(RuntimeError, match="No free load-command space"):
            insert_dylib(executable)


class TestWriteIpa:
    def test_entries_have_their_files_dates_and_never_the_first_moment(self, tmp_path):
        # The in-app updater zips the installed app again; a file at 1980-01-01 00:00 reads as 1979
        # in a time zone west of the one it was installed in, and zipfile refuses it.
        app = tmp_path / "Payload/NieR.app"
        app.mkdir(parents=True)
        (app / "old").write_bytes(b"x")
        (app / "new").write_bytes(b"y")
        os.utime(app / "old", (0, 0))
        os.utime(app / "new", (1_700_000_000, 1_700_000_000))
        write_ipa(tmp_path, tmp_path / "out.ipa")
        with zipfile.ZipFile(tmp_path / "out.ipa") as z:
            assert z.getinfo("Payload/NieR.app/new").date_time[0] == 2023
            assert z.getinfo("Payload/NieR.app/old").date_time == (1980, 1, 3, 0, 0, 0)


class TestInfo:
    def test_enables_file_sharing_and_raises_minimum_os(self, tmp_path):
        app = tmp_path
        with (app / "Info.plist").open("wb") as handle:
            plistlib.dump(
                {"MinimumOSVersion": "11.0", "CFBundleIdentifier": "game", "CFBundleExecutable": "Game", "CFBundleDisplayName": "NieR"},
                handle,
            )
        info = patch_info(app, "org.example.nier")
        assert info["MinimumOSVersion"] == "14.0"
        assert info["UIFileSharingEnabled"]
        assert info["LSSupportsOpeningDocumentsInPlace"]
        assert "Server setting" in info["NSLocalNetworkUsageDescription"]  # iOS asks before the forwarder reaches a computer
        assert info["CFBundleIdentifier"] == "org.example.nier"
        with (app / "Info.plist").open("rb") as handle:
            assert plistlib.load(handle)["CFBundleDisplayName"] == "NieR"

    def test_second_copy_gets_its_bundle_id_and_name(self, tmp_path, monkeypatch):
        monkeypatch.setattr(package_ipa, "place", lambda *args, **kwargs: None)
        monkeypatch.setattr(package_ipa, "insert_dylib", lambda *args, **kwargs: True)
        monkeypatch.setattr(package_ipa, "patch_unity_connect", lambda data: data)
        monkeypatch.setattr(package_ipa, "add_letters", lambda *args, **kwargs: None)
        monkeypatch.setattr(package_ipa, "turn_off_adjust", lambda *args, **kwargs: 0)
        monkeypatch.setattr(package_ipa, "patch_text_buffer", lambda *args, **kwargs: 0)
        monkeypatch.setattr(package_ipa, "patch_words", lambda *args, **kwargs: 0)
        monkeypatch.setattr(package_ipa, "game_region", lambda unity: "global")

        app = tmp_path
        original = {"CFBundleIdentifier": "com.square-enix.NieRSPww", "CFBundleExecutable": "Game", "CFBundleDisplayName": "NieR"}
        for options, expected in (
            ({}, ("com.square-enix.NieRSPww", "NieR")),
            ({"bundle_id": "com.example.nier2", "display_name": "NieR 2"}, ("com.example.nier2", "NieR 2")),
        ):
            with (app / "Info.plist").open("wb") as handle:
                plistlib.dump(original, handle)
            (app / package_ipa.SETTINGS).parent.mkdir(parents=True, exist_ok=True)
            (app / package_ipa.SETTINGS).write_bytes(b"")
            info = package_ipa.prepare_app(app, tmp_path / "framework", **options)
            assert (info["CFBundleIdentifier"], info["CFBundleDisplayName"]) == expected

    def test_menu_may_turn_upright_but_the_game_starts_on_its_side(self, tmp_path):
        app = tmp_path
        landscape = ["UIInterfaceOrientationLandscapeRight", "UIInterfaceOrientationLandscapeLeft"]
        with (app / "Info.plist").open("wb") as handle:
            plistlib.dump(
                {"CFBundleExecutable": "Game", "UISupportedInterfaceOrientations": landscape, "UIRequiresFullScreen": True}, handle
            )
        info = patch_info(app)
        assert "UIRequiresFullScreen" not in info  # Stage Manager may resize it
        assert info["UISupportedInterfaceOrientations"] == [*landscape, "UIInterfaceOrientationPortrait"]
        assert info["UISupportedInterfaceOrientations~ipad"] == [
            *landscape,
            "UIInterfaceOrientationPortrait",
            "UIInterfaceOrientationPortraitUpsideDown",
        ]
        # Packaging twice adds nothing more.
        assert patch_info(app)["UISupportedInterfaceOrientations"] == [*landscape, "UIInterfaceOrientationPortrait"]

    def test_turns_analytics_off(self, tmp_path):
        app = tmp_path
        with (app / "Info.plist").open("wb") as handle:
            plistlib.dump(
                {"CFBundleExecutable": "Game", "FacebookAutoLogAppEventsEnabled": True, "GADApplicationIdentifier": "ca-app-pub-1~2"},
                handle,
            )
        info = patch_info(app)
        assert info["FIREBASE_ANALYTICS_COLLECTION_DEACTIVATED"]
        for key in (
            "FirebaseCrashlyticsCollectionEnabled",
            "FirebaseMessagingAutoInitEnabled",
            "FacebookAutoInitEnabled",
            "FacebookAutoLogAppEventsEnabled",
            "FacebookAdvertiserIDCollectionEnabled",
        ):
            assert info[key] is False, key
        assert info["GADApplicationIdentifier"] == "ca-app-pub-1~2"  # AdMob stops the game without it


class TestTextBuffer:
    SITES = ((0x10, 0x531F7941, 0x0B0B0141), (0x20, 0x531F7901, 0x0B090101))

    @pytest.fixture(autouse=True)
    def _unity_file(self, tmp_path):
        self.path = tmp_path / "UnityFramework"

    def write(self, words):
        data = bytearray(0x30)
        for offset, word in words:
            data[offset : offset + 4] = word.to_bytes(4, "little")
        self.path.write_bytes(data)

    def word(self, offset):
        return int.from_bytes(self.path.read_bytes()[offset : offset + 4], "little")

    def test_patches_each_site_once(self):
        self.write([(o, w) for o, w, _ in self.SITES])
        assert patch_text_buffer(self.path, self.SITES) == 2
        assert [self.word(o) for o, _, _ in self.SITES] == [p for _, _, p in self.SITES]
        assert patch_text_buffer(self.path, self.SITES) == 0

    def test_unknown_binary_is_left_alone(self):
        self.write([(0x10, 0x531F7941), (0x20, 0xD503201F)])
        before = self.path.read_bytes()
        with pytest.raises(RuntimeError):
            patch_text_buffer(self.path, self.SITES)
        assert self.path.read_bytes() == before

    def test_reads_only_the_patched_words(self, monkeypatch):
        # The 109 MB library is patched where it lies: a browser build holds files in memory.
        self.write([(o, w) for o, w, _ in self.SITES])

        def fail_read_bytes(self):
            raise AssertionError("read the whole file")

        with monkeypatch.context() as patch:
            patch.setattr(Path, "read_bytes", fail_read_bytes)
            assert patch_text_buffer(self.path, self.SITES) == 2
        assert [self.word(o) for o, _, _ in self.SITES] == [p for _, _, p in self.SITES]

    def test_adjust_is_turned_off_in_place(self):
        ((offset, original, patched),) = ADJUST_SITES
        with self.path.open("wb") as handle:
            handle.seek(offset)
            handle.write(original.to_bytes(4, "little") + b"tail")
        assert turn_off_adjust(self.path) == 1
        assert self.word(offset) == patched
        assert self.path.read_bytes()[offset + 4 :] == b"tail"
        assert turn_off_adjust(self.path) == 0
        self.path.write_bytes(b"\0" * (offset + 4))
        with pytest.raises(RuntimeError):
            turn_off_adjust(self.path)

    def test_sites_are_lsl_to_add(self):
        assert len(SITES) == 58
        for _offset, original, patched in SITES:
            assert original & 0xFFFFFC1F == 0x531F7801  # lsl w1, wN, #1
            assert patched & 0xFFE0FC1F == 0x0B000001  # add w1, wN, wM
            assert original >> 5 & 31 == patched >> 5 & 31


class TestBunkerVersion:
    @pytest.fixture(autouse=True)
    def _game_app(self, tmp_path):
        self.app = tmp_path / "Game.app"
        (self.app / "Frameworks/LunarTear.framework").mkdir(parents=True)
        with (self.app / "Info.plist").open("wb") as f:
            plistlib.dump({"CFBundleIdentifier": "a.b", "CFBundleExecutable": "Game", "MinimumOSVersion": "14.0"}, f)

    def test_records_the_framework_version(self):
        (self.app / "Frameworks/LunarTear.framework/build.json").write_text('{"version": "1.2.3"}')
        assert patch_info(self.app)["BunkerVersion"] == "1.2.3"
        with (self.app / "Info.plist").open("rb") as f:
            assert plistlib.load(f)["BunkerVersion"] == "1.2.3"

    def test_framework_without_version_is_dev(self):
        assert patch_info(self.app)["BunkerVersion"] == "dev"


class TestGuerrillaUnlock:
    def test_the_epilogue_jumps_to_code_that_ends_with_the_same_epilogue(self):
        def branch(offset, word):
            imm = word & 0x3FFFFFF
            return offset + (imm - (1 << 26) if imm & 1 << 25 else imm) * 4

        sites = {o: (orig, new) for o, orig, new in guerrilla_unlock.SITES}
        assert sites[guerrilla_unlock.MENU_BUTTON] == (0xD65F03C0, 0xD65F03C0)  # Only into a method that already returns.
        original, jump = sites[guerrilla_unlock.TIMETABLE_END]
        assert jump >> 26 == 0b000101  # b
        assert branch(guerrilla_unlock.TIMETABLE_END, jump) == guerrilla_unlock.CAVE
        cave = [sites[guerrilla_unlock.CAVE + 4 * i][1] for i in range(19)]
        assert cave[14] == original  # The epilogue's first word, then the rest of it.
        assert cave[-1] == 0xD65F03C0
        calls = [branch(guerrilla_unlock.CAVE + 4 * i, w) for i, w in enumerate(cave) if w >> 26 == 0b100101]
        assert calls == [guerrilla_unlock.TRY_GET_FREE_OPEN, guerrilla_unlock.GET_GAME_OBJECT, guerrilla_unlock.SET_ACTIVE]
        assert guerrilla_unlock.CAVE + 4 * 19 < 0x1F1BD9C  # Inside InitializeMenuButton.

    def test_an_unpatched_title_screen_is_left_alone(self, tmp_path):
        path = tmp_path / "UnityFramework"
        with path.open("wb") as handle:
            for offset, original, _ in guerrilla_unlock.SITES:
                handle.seek(offset)
                handle.write(original.to_bytes(4, "little"))
            handle.seek(guerrilla_unlock.MENU_BUTTON)
            handle.write((0xD10103FF).to_bytes(4, "little"))  # The method's own first word: not returned yet.
        before = path.read_bytes()
        with pytest.raises(RuntimeError):
            patch_words(path, guerrilla_unlock.SITES, "unsupported at 0x{offset:X}")
        assert path.read_bytes() == before


class TestScrollSnap:
    def test_site_is_the_threshold_load(self):
        ((_offset, original, patched),) = scroll_snap.SITES
        assert original & 0xFFFFFFE0 == 0xBD401900  # ldr sN, [x8, #0x18]
        assert patched & 0xFFFFFFE0 == 0x1E2E1000  # fmov sN, #1.0
        assert original & 31 == patched & 31


class TestRemainDays:
    def test_each_caller_caps_the_days_then_jumps_to_its_call(self):
        assert len(remain_days.SITES) == 8
        for start in (0, 4):
            sites = remain_days.SITES[start : start + 4]
            assert [p for _, _, p in sites[:3]] == [0x52807CE8, 0x6B08001F, 0x1A88D000]
            offset, original, patched = sites[3]
            assert original & 0xFFF8001F == 0x36480008  # tbz w8, #9, ...
            assert offset + (patched & 0x3FFFFFF) * 4 == offset + (original >> 5 & 0x3FFF) * 4 + 4  # the call after the init check
            assert [o - offset for o, _, _ in sites] == [-12, -8, -4, 0]


def movi_4s_lsl8(word):
    """(register, lane value) of "movi vD.4s, #imm8, lsl #8"; None otherwise."""
    if word & 0xFFF8FC00 != 0x4F002400:
        return None
    imm8 = (word >> 16 & 7) << 5 | (word >> 5 & 31)
    return word & 31, imm8 << 8


class TestGimmickCapacity:
    """The world map's gimmick tables hold 4096 rows instead of 1024 (gimmick_capacity.py)."""

    def test_the_constructor_sizes_become_4096(self):
        ((offset, original, patched),) = gimmick_capacity.SITES
        assert offset == 0x281F924  # WorldMapGimmickModel..cctor
        assert movi_4s_lsl8(original) == (1, 1024)
        assert movi_4s_lsl8(patched) == (1, 4096)

    def test_new_builds_and_updates_apply_it(self):
        for site in gimmick_capacity.SITES:
            assert site in bunker_ios_update.unity_sites()
        runtime = (Path(__file__).parents[1] / "python/ios_runtime.py").read_text(encoding="utf-8")
        (modules,) = re.findall(r"^UPDATER_MODULES = \(([^)]*)\)", runtime, re.MULTILINE)
        assert '"gimmick_capacity"' in modules
        assert "gimmick_capacity.SITES" in (Path(__file__).parent / "package_ipa.py").read_text(encoding="utf-8")


class TestAddLetters:
    def test_fonts_get_letters_and_the_licence_ships(self, tmp_path):
        app = tmp_path / "NieR.app"
        (app / "Data").mkdir(parents=True)
        fonts = [
            (i + 2, 128, font_object(g.name, cff_font({"A": 600, "Ж": 1000}, name=f"F{i}"))) for i, g in enumerate(game_fonts.GAME_FONTS)
        ]
        (app / game_fonts.IOS_FONT_FILE).write_bytes(unity_file([(1, 114, b"behaviour"), *fonts]))
        add_letters(app, log=lambda m: None)
        found = game_fonts.read_fonts(app / game_fonts.IOS_FONT_FILE)
        for g in game_fonts.GAME_FONTS:
            assert has_mark(found[g.name]), g.name
        assert (app / "NOTO_OFL.txt").read_bytes() == (game_fonts.NOTO / "OFL.txt").read_bytes()
