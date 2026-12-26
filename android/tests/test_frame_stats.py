"""Display > Frame rate overlay (frame_stats.c), one for Android, iOS and the desktop players: the setting, the numbers (frame_stats_rules.c, needs a host C compiler) and that each phone build has it and feeds it every frame."""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import android_display as display
import android_platforms
import pytest

ROOT = Path(__file__).resolve().parents[2]
CPP = ROOT / "native"
HAVE_CC = bool(shutil.which("cc"))


def run(body, top='#include "render/frame_stats.h"'):
    """Compiles body into main() beside frame_stats_rules.c and returns what it prints."""
    with tempfile.TemporaryDirectory() as tmp:
        main = Path(tmp) / "main.c"
        main.write_text(
            f"#include <stdio.h>\n{top}\nstatic FrameStats s;\nint main(void) {{\n"
            "FrameStatsNow n = {0}; double t = 100; int texts = 0;\n" + body + "\n(void)s; (void)texts; (void)t; (void)n; return 0; }\n"
        )
        exe = Path(tmp) / "stats"
        subprocess.run(  # noqa: S603
            [
                shutil.which("cc", path="/usr/bin") or "cc",
                "-std=gnu11",
                "-Wall",
                "-Werror",
                "-fsanitize=address,undefined",
                "-I",
                str(CPP),
                "-o",
                str(exe),
                str(main),
                str(CPP / "render/frame_stats_rules.c"),
            ],
            check=True,
        )
        return subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout  # noqa: S603


SHOW = 'printf("%.1f %.2f %.1f %.1f %d", n.fps, n.ms, n.low, n.bars[FRAME_STATS_BARS - 1], texts);'


@pytest.mark.skipif(not HAVE_CC, reason="needs a C compiler")
class TestNumbers:
    def test_a_steady_rate(self):
        out = run("for (int i = 0; i <= 600; i++, t += 1 / 60.0) { texts += frame_stats_add(&s, t, 1, &n); }" + SHOW).split()
        assert out[:4] == ["60.0", "16.67", "60.0", "16.7"]
        assert int(out[4]) in (19, 20)  # twice a second

    def test_one_slow_frame_shows_in_the_low_for_ten_seconds(self):
        slow = "for (int i = 0; i <= LAST; i++, t += i == 100 ? 0.1 : 1 / 60.0) { frame_stats_add(&s, t, 1, &n); }" + SHOW
        out = run(slow.replace("LAST", "300")).split()
        assert out[0] == "60.0"  # the last half second is smooth again
        assert float(out[2]) < 30
        assert run(slow.replace("LAST", "800")).split()[2] == "60.0"

    def test_a_late_update_made_up_by_the_next_is_no_missed_frame(self):
        # 120 a second in pairs of 15.7 and 1 ms, as a 120 Hz iPad gives them; the screen misses none
        out = run(
            "for (int i = 0; i <= 2400; i++, t += i % 2 ? 0.001 : 1 / 60.0 - 0.001) { frame_stats_add(&s, t, 1, &n); }" + SHOW
        ).split()
        for got, want in zip(map(float, out[:4]), (120, 8.33, 120, 8.3), strict=True):
            assert got == pytest.approx(want, rel=0.03)  # the half second can end inside a pair

    def test_a_missed_frame_is_not_evened_out(self):
        out = run(
            "for (int i = 0; i <= 1200; i++, t += i == 1190 ? 1 / 60.0 : 1 / 120.0) { frame_stats_add(&s, t, 1, &n); }"
            "for (int i = 0; i < 60; i++, t += 1 / 120.0) { frame_stats_add(&s, t, 1, &n); }"
            'float most = 0; for (int i = 0; i < FRAME_STATS_BARS; i++) if (n.bars[i] > most) most = n.bars[i]; printf("%.1f", most);'
        )
        assert out == "16.7"

    def test_counts_drawn_frames_only(self):
        # 120 updates a second, one in four drawn: 30 fps
        out = run("for (int i = 0; i <= 600; i++, t += 1 / 120.0) { frame_stats_add(&s, t, 4, &n); }" + SHOW).split()
        assert out[:2] == ["30.0", "33.33"]

    def test_the_background_is_not_a_slow_frame(self):
        out = run("for (int i = 0; i <= 300; i++, t += i == 150 ? 60 : 1 / 60.0) { frame_stats_add(&s, t, 1, &n); }" + SHOW).split()
        assert out[:4] == ["60.0", "16.67", "60.0", "16.7"]

    def test_more_frames_than_are_kept(self):
        out = run("for (int i = 0; i <= 9000; i++, t += 1 / 1000.0) { frame_stats_add(&s, t, 1, &n); }" + SHOW).split()
        assert out[:4] == ["1000.0", "1.00", "1000.0", "1.0"]

    def test_the_graph_has_the_longest_frame_of_each_half_second(self):
        out = run(
            "for (int i = 0; i <= 700; i++, t += i == 640 ? 0.1 : 1 / 60.0) { frame_stats_add(&s, t, 1, &n); }"
            'for (int i = 0; i < FRAME_STATS_BARS; i++) printf("%.0f ", n.bars[i]);'
        ).split()
        assert len(out) == 20
        assert out.count("100") == 1
        assert out.index("100") > 15  # about a second ago: near the right end
        assert set(out) == {"17", "100"}

    def test_a_graph_just_begun_is_empty_on_the_left(self):
        out = run(
            "for (int i = 0; i <= 61; i++, t += 1 / 60.0) { frame_stats_add(&s, t, 1, &n); }"
            'for (int i = 0; i < FRAME_STATS_BARS; i++) printf("%.0f ", n.bars[i]);'
        ).split()
        assert out[:15] == ["0"] * 15
        assert out[-1] == "17"

    def test_judged_by_the_chosen_rate(self):
        level = 'printf("%%d ", frame_stats_level(%s, frame_stats_budget(%d, %d)));'
        assert run(
            level % ("8.4f", 120, 1)
            + level % ("16.7f", 120, 1)
            + level % ("30.1f", 120, 1)
            + level % ("33.4f", 120, 4)
            + level % ("16.7f", -1, 1)
        ).split() == ["0", "1", "2", "0", "0"]
        assert run(
            'printf("%.2f %.2f %.2f %.2f", frame_stats_bar(10, 10), frame_stats_bar(90, 10), '
            "frame_stats_bar(0, 10), frame_stats_bar(.1f, 10));"
        ).split() == ["0.25", "1.00", "0.00", "0.04"]

    def test_unlimited_is_judged_as_no_cap(self):
        budget = 'printf("%%.1f ", frame_stats_budget(%d, 1));'
        assert run(budget % 1000 + budget % 0 + budget % 240).split() == ["16.7", "16.7", "4.2"]
        assert self.words('1920, 1080, 1920, 1080, ""', target=1000)[4] == "Native"

    def test_the_graph_holds_ten_seconds_at_any_rate(self):
        out = run(
            "for (int i = 0; i <= 9000; i++, t += 1 / 800.0) { frame_stats_add(&s, t, 1, &n); }"
            'for (int i = 0; i < FRAME_STATS_BARS; i++) printf("%.2f ", n.bars[i]);'
        ).split()
        assert set(out) == {"1.25"}

    def words(self, picture, fps="59.94f", ms="16.68f", target=60):
        return run(
            f"n.fps = {fps}; n.ms = {ms}; n.low = 48.2f; FrameStatsPicture p = {{{picture}}}; "
            f"FrameStatsWords w; frame_stats_words(&n, &p, {target}, &w);"
            'printf("%s|%s|%s|%s|%s", w.rate, w.time, w.low, w.size, w.how);'
        ).split("|")

    def test_words(self):
        assert self.words('1566, 1080, 2420, 1668, "MetalFX"') == [
            "60",
            "16.7 ms",
            "48",
            "1566 x 1080 > 2420 x 1668",
            "MetalFX   Cap 60",
        ]
        assert self.words('1920, 1080, 0, 0, ""', "4", "250.4f", -1) == ["4", "250 ms", "48", "1920 x 1080", "Native"]

    def test_how_the_picture_is_scaled(self):
        for picture, how in (
            ('1566, 1080, 2420, 1668, ""', "Stretched"),
            ('4840, 3336, 2420, 1668, ""', "Supersampled"),
            ('2420, 1668, 2420, 1668, ""', "Native"),
            ('2419, 1668, 2420, 1668, ""', "Native"),
            ('1920, 1080, 1920, 1080, "DLSS"', "DLSS"),
            ('1920, 1080, 1920, 1080, "", 1', "Native HDR"),
            ('1566, 1080, 2420, 1668, "MetalFX", 1', "MetalFX HDR"),
        ):
            assert self.words(picture, target=0)[4] == how, picture

    def test_the_cap_gives_way_to_a_long_line(self):
        assert self.words('2560, 1440, 3840, 2160, "FSR 3.1.4"')[4] == "FSR 3.1.4   Cap 60"
        assert self.words('2560, 1440, 3840, 2160, "A longer name"')[4] == "A longer name"

    def test_the_setting_in_the_file(self):
        for conf, corner in (
            ("fps=60\nframe_stats=top_left\n", 1),
            ("frame_stats = top_right", 2),
            ("frame_stats=bottom_left\r\nfps=30", 3),
            ("frame_stats=bottom_right\n", 4),
            ("frame_stats=off\n", 0),
            ("fps=60\n", 0),
            ("", 0),
            ("frame_stats=on\n", 0),
            ("frame_stats=top_left_x\n", 0),
            ("frame_stats_x=top_left\n", 0),
        ):
            text = conf.replace("\n", "\\n").replace("\r", "\\r")
            assert run(f'printf("%d", frame_stats_chosen("{text}"));') == str(corner), conf


# TextMeshPro as the overlay sees it: setting the text a component already has does nothing.
TEXTS = """#include "render/frame_stats.c"
static char objects[PARTS][32], held[PARTS][FRAME_STATS_WORD];
static int laid_out[PARTS];
static void *text_of(const char *text) { return (void *)text; }
static void *invoke(Method *method, void *object, void **args, void **exception) {
    static int32_t boxed[8] = {[4] = 1080};
    (void)exception;
    if (method != m_set_text) return boxed;
    int part = (int)(((char *)object - objects[0]) / 32);
    if (!strcmp(held[part], args[0])) return NULL;
    snprintf(held[part], sizeof held[part], "%s", (const char *)args[0]);
    laid_out[part] += held[part][0] != 0;
    return NULL;
}"""


@pytest.mark.skipif(not HAVE_CC, reason="needs a C compiler")
class TestTexts:
    def test_each_is_laid_out_every_time(self):
        """The game empties its font now and then and tells only its own texts: one left alone shows pieces of letters."""
        out = run(
            "il2cpp.string_new = text_of; il2cpp.runtime_invoke = invoke; memset(objects, 1, sizeof objects); font = objects[0];\n"
            "for (int i = 0; i < PARTS; i++) parts[i].component = parts[i].transform = objects[i];\n"
            "m_set_text = (Method *)objects[1]; m_width = m_height = (Method *)objects[2];\n"
            "n.fps = n.low = 60; n.ms = 16.7f; for (int i = 0; i < 3; i++) draw(&n, 1, 0);\n"
            'for (int i = RATE; i < PARTS; i++) printf("%s:%d|", held[i], laid_out[i]);',
            TEXTS,
        )
        assert out == "60:3|FPS:3|16.7 ms:3|1%:3|60:3|1080 x 1080:3|Native:3|"


class TestSetting:
    def test_saved_and_read_back_off_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "display.conf"
            assert display.read_settings(conf)["frame_stats"] == "off"
            display.write_settings("60", "native", "full", conf, frame_stats="bottom_left")
            assert "frame_stats=bottom_left\n" in conf.read_text()
            assert display.read_settings(conf)["frame_stats"] == "bottom_left"
            display.write_settings("60", "native", "full", conf)
            assert "frame_stats" not in conf.read_text()
            with pytest.raises(ValueError, match="Unknown display setting"):
                display.write_settings("60", "native", "full", conf, frame_stats="yes")

    def test_the_page_and_the_game_name_the_corners_alike(self):
        names = [key for key, _ in display.FRAME_STATS]
        assert ", ".join(f'"{name}"' for name in names) in (CPP / "render/frame_stats_rules.c").read_text()

    def test_offered_on_every_platform(self):
        for platform in android_platforms.PLATFORMS:
            assert [key for key, _ in android_platforms.options(platform)["frame_stats"]] == [
                "off",
                "top_left",
                "top_right",
                "bottom_left",
                "bottom_right",
            ], platform


class TestBuilds:
    def test_android_go_library_is_not_interrupted_by_signals(self):
        """MuMu's ARM translation corrupts Go's state when a signal interrupts it (build_native.sh)."""
        text = (ROOT / "android/tools/build_native.sh").read_text(encoding="utf-8")
        assert re.search(r"go build -buildmode=c-shared [^\n]*-X runtime\.godebugDefault=asyncpreemptoff=1 ", text)

    def test_both_phone_builds_have_it_and_feed_it(self):
        for script in ("android/tools/build_native.sh", "ios/tools/build_framework.sh"):
            text = (ROOT / script).read_text()
            for name in ("render/frame_stats.c", "render/frame_stats_rules.c"):
                assert "/native/" + name in text, script
        assert "overlay ? frame_stats_frame : NULL" in (ROOT / "ios/launcher/LunarDisplay.m").read_text()
        assert "|| supersample || overlay) ? every_frame : NULL" in (CPP / "display_patch.c").read_text()
