#!/usr/bin/env python3
"""Pod Programs → Display, and the instructions display_patch.c rewrites.

The settings tests need fastapi (the uv environment) and the
prepared Tools sources (scripts/prepare.py). The binary test runs when
BUNKER_GAME_LIB points at the original 3.7.1 ARM64 libil2cpp.so.
"""
from pathlib import Path
import os, re, shutil, struct, subprocess, sys, tempfile, unittest

CC = shutil.which("cc") or shutil.which("gcc") or "cc"
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "android/app/src/main/python"))


class Settings(unittest.TestCase):
    def setUp(self):
        import android_display
        self.display = android_display
        self.dir = tempfile.TemporaryDirectory()
        self.conf = Path(self.dir.name) / "display.conf"

    def tearDown(self):
        self.dir.cleanup()

    def test_a_known_failure_is_shown_in_the_pages_language(self):
        # The iOS launcher writes a code for what it knows (no IL2CPP API); other text (Java's) is shown as it is.
        from types import SimpleNamespace
        from unittest import mock
        import bunker_text
        status = Path(self.dir.name) / "display.status"
        self.addCleanup(bunker_text.use, None)
        with mock.patch.object(self.display, "config", SimpleNamespace(DATA_DIR=Path(self.dir.name))):
            status.write_text("error=il2cpp-missing")
            self.assertEqual(self.display.last_result(), {"ok": False, "error": "The game's IL2CPP API is missing"})
            bunker_text.use({"pods.display.il2cpp_missing": "Die IL2CPP-Schnittstelle des Spiels fehlt"}, "de")
            self.assertEqual(self.display.last_result()["error"], "Die IL2CPP-Schnittstelle des Spiels fehlt")
            status.write_text("error=java.lang.NoSuchMethodError: x")
            self.assertEqual(self.display.last_result()["error"], "java.lang.NoSuchMethodError: x")
        self.assertNotIn("The game's IL2CPP API is missing", (root / "ios/launcher/LunarDisplay.m").read_text())

    def test_missing_file_keeps_the_game_defaults(self):
        self.assertEqual(self.display.read_settings(self.conf), {"fps": "30", "resolution": "default", "screen": "full", "textures": "full", "idle": "off", "heat": "off", "shadows": "on", "reflections": "on", "bloom": "on", "upscale": "off", "window": "stretch", "frame_stats": "off"})

    def test_saved_choices_are_read_back(self):
        self.display.write_settings("60", "native", "full", self.conf)
        self.assertEqual(self.conf.read_text(), "fps=60\nresolution=native\nscreen=full\ntextures=full\nidle=off\nheat=off\nshadows=on\nreflections=on\nbloom=on\nupscale=off\nwindow=stretch\n")
        self.assertEqual(self.display.read_settings(self.conf), {"fps": "60", "resolution": "native", "screen": "full", "textures": "full", "idle": "off", "heat": "off", "shadows": "on", "reflections": "on", "bloom": "on", "upscale": "off", "window": "stretch", "frame_stats": "off"})
        self.display.write_settings("max", "1440", "safe", self.conf)
        self.assertEqual(self.display.read_settings(self.conf), {"fps": "max", "resolution": "1440", "screen": "safe", "textures": "full", "idle": "off", "heat": "off", "shadows": "on", "reflections": "on", "bloom": "on", "upscale": "off", "window": "stretch", "frame_stats": "off"})

    def test_scene_controls_are_optional_and_survive_older_forms(self):
        scene = {"hdr": "on", "hdr_color": "100", "shadow_map": "4096", "shadow_detail": "36", "hdr_hue": "-64"}
        self.display.write_settings("60", "native", "full", self.conf, scene=scene)
        self.display.write_settings("30", "default", "safe", self.conf)
        result = self.display.scene_options(self.conf)["scene"]
        self.assertEqual({k: result[k] for k in scene}, scene)
        previous = self.conf.read_bytes()
        for key, value in (("hdr", "yes"), ("shadow_map", "8092"), ("shadow_strength", "-1"),
                           ("hdr_midtones", "151"), ("hdr_hue", "181"), ("hdr_color", "1\nfps=120")):
            with self.assertRaises(ValueError):
                self.display.write_settings("60", "native", "full", self.conf, scene={key: value})
            self.assertEqual(previous, self.conf.read_bytes())

    def test_keep_shape_is_ios_only_and_saved_when_offered(self):
        # Android offers stretching only; iPhone and iPad add "fit" (ios_runtime).
        with self.assertRaises(ValueError):
            self.display.write_settings("30", "default", "full", self.conf, window="fit")
        from unittest import mock
        with mock.patch.object(self.display, "WINDOW", self.display.WINDOW + self.display.WINDOW_IOS):
            self.display.write_settings("60", "1080", "full", self.conf, upscale="off", window="fit")
            self.assertTrue(self.conf.read_text().endswith("upscale=off\nwindow=fit\n"))
            self.assertEqual(self.display.read_settings(self.conf)["window"], "fit")
        # A file saved on iOS read where "fit" isn't offered: the game's own.
        self.assertEqual(self.display.read_settings(self.conf)["window"], "stretch")

    def test_lower_resolutions_and_texture_sizes_are_saved(self):
        self.display.write_settings("30", "540", "full", self.conf, textures="quarter")
        self.assertEqual(self.display.read_settings(self.conf), {"fps": "30", "resolution": "540", "screen": "full", "textures": "quarter", "idle": "off", "heat": "off", "shadows": "on", "reflections": "on", "bloom": "on", "upscale": "off", "window": "stretch", "frame_stats": "off"})
        self.display.write_settings("60", "640", "safe", self.conf, textures="half")
        self.assertEqual(self.display.read_settings(self.conf), {"fps": "60", "resolution": "640", "screen": "safe", "textures": "half", "idle": "off", "heat": "off", "shadows": "on", "reflections": "on", "bloom": "on", "upscale": "off", "window": "stretch", "frame_stats": "off"})
        with self.assertRaises(ValueError):
            self.display.write_settings("30", "default", "full", self.conf, textures="tiny")

    def test_resolutions_above_the_screen_are_saved(self):
        for value in ("native150", "native200"):
            self.display.write_settings("60", value, "full", self.conf)
            self.assertEqual(self.display.read_settings(self.conf)["resolution"], value)
        self.assertEqual([value for value, _ in self.display.RESOLUTIONS][-3:], ["native", "native150", "native200"])

    def test_settings_saved_before_the_screen_choice_use_the_full_screen(self):
        self.conf.write_text("fps=60\nresolution=native\n")
        self.assertEqual(self.display.read_settings(self.conf), {"fps": "60", "resolution": "native", "screen": "full", "textures": "full", "idle": "off", "heat": "off", "shadows": "on", "reflections": "on", "bloom": "on", "upscale": "off", "window": "stretch", "frame_stats": "off"})

    def test_unknown_values_are_refused_and_ignored(self):
        with self.assertRaises(ValueError):
            self.display.write_settings("240", "native", "safe", self.conf)
        with self.assertRaises(ValueError):
            self.display.write_settings("60", "native", "wide", self.conf)
        self.conf.write_text("fps=240\nresolution=8k\nscreen=wide\nnoise\n")
        self.assertEqual(self.display.read_settings(self.conf), {"fps": "30", "resolution": "default", "screen": "full", "textures": "full", "idle": "off", "heat": "off", "shadows": "on", "reflections": "on", "bloom": "on", "upscale": "off", "window": "stretch", "frame_stats": "off"})

    def test_idle_and_heat_are_independent_opt_ins(self):
        for idle, heat in (("on", "off"), ("off", "on"), ("on", "on")):
            self.display.write_settings("120", "native", "full", self.conf, idle=idle, heat=heat)
            settings = self.display.read_settings(self.conf)
            self.assertEqual((settings["idle"], settings["heat"]), (idle, heat))
        self.conf.write_text("fps=120\nidle=on\nheat=unknown\n")
        settings = self.display.read_settings(self.conf)
        self.assertEqual((settings["idle"], settings["heat"]), ("on", "off"))

    def test_idle_and_heat_slow_downs_can_be_turned_off(self):
        self.display.write_settings("120", "native", "full", self.conf, idle="off", heat="off")
        self.assertEqual(self.conf.read_text(), "fps=120\nresolution=native\nscreen=full\ntextures=full\nidle=off\nheat=off\nshadows=on\nreflections=on\nbloom=on\nupscale=off\nwindow=stretch\n")
        self.assertEqual(self.display.read_settings(self.conf)["idle"], "off")
        self.assertEqual(self.display.read_settings(self.conf)["heat"], "off")
        with self.assertRaises(ValueError):
            self.display.write_settings("120", "native", "full", self.conf, idle="sometimes")

    def test_upscaling_is_saved_where_offered(self):
        # Android offers FSR 1 and SGSR; iPhone and iPad MetalFX in their place (ios_runtime).
        for upscaler in ("fsr", "sgsr"):
            self.display.write_settings("60", "default", "full", self.conf, upscale=upscaler)
            self.assertEqual(self.display.read_settings(self.conf)["upscale"], upscaler)
        with self.assertRaises(ValueError):
            self.display.write_settings("60", "1080", "full", self.conf, upscale="metalfx")
        from unittest import mock
        with mock.patch.object(self.display, "UPSCALE", self.display.UPSCALE[:1] + self.display.UPSCALE_IOS):
            self.display.write_settings("60", "1080", "full", self.conf, upscale="metalfx")
            self.assertEqual(self.display.read_settings(self.conf)["upscale"], "metalfx")
            self.assertEqual(self.display.read_settings(self.conf.with_name("none"))["upscale"], "off")
        self.conf.write_text("upscale=metalfx\nwindow=stretch\n")  # an iPhone setting read on Android
        self.assertEqual(self.display.read_settings(self.conf)["upscale"], "off")

    def test_effects_can_be_turned_off(self):
        self.display.write_settings("60", "1440", "full", self.conf, shadows="off", bloom="off")
        settings = self.display.read_settings(self.conf)
        self.assertEqual((settings["shadows"], settings["reflections"], settings["bloom"]), ("off", "on", "off"))
        with self.assertRaises(ValueError):
            self.display.write_settings("60", "1440", "full", self.conf, bloom="half")


class Encodings(unittest.TestCase):
    def test_highest_preset_immediates(self):
        """orr x11, x11, #(size << 32) for each size display_patch.c can choose."""
        source = (root / "android/app/src/main/cpp/display_patch.c").read_text()
        body = re.search(r"static uint32_t orr_x11_size\(int size\) \{(.*?)\n\}", source, re.S).group(1)
        chosen = {name: int(word, 16) for name, word in re.findall(r"case (\w+): return 0x([0-9a-f]+)u;", body)}
        sizes = {"H540": 3, "H640": 4, "FullHD": 6, "WQHD": 7}
        self.assertEqual(set(chosen), set(sizes))
        for name, word in chosen.items():
            self.assertEqual(word, orr_x11(sizes[name] << 32), name)


def orr_x11(value):
    """The A64 instruction orr x11, x11, #value, for a value that is one run of set bits."""
    ones = bin(value).count("1")
    low = (value & -value).bit_length() - 1
    assert value == ((1 << ones) - 1) << low
    return 0xb2400000 | ((64 - low) % 64) << 16 | (ones - 1) << 10 | 11 << 5 | 11


def patch_sites():
    """(rva, original word) for every site in display_patch.c."""
    source = (root / "android/app/src/main/cpp/display_patch.c").read_text()
    return [(int(rva, 16), int(word, 16)) for rva, word in re.findall(r"\(Site\)\{(0x[0-9A-F]+), (0x[0-9a-f]+)u", source)]


def hook_sites():
    """(rva, four original words) for each hook in display_patch.c."""
    source = (root / "android/app/src/main/cpp/display_patch.c").read_text()
    words = {name: [int(w, 16) for w in re.findall(r"0x([0-9a-f]{8})u", body)]
             for name, body in re.findall(r"static const uint32_t (\w+)\[4\] = \{([^}]*)\}", source)}
    return [(int(rva, 16), words[name]) for rva, name in re.findall(r"\{(0x[0-9A-F]+), (k\w+)\}", source)]


class BadgePace(unittest.TestCase):
    """badge_pace.c's choice of when a campaign badge updates, built for this computer."""

    def run_calls(self, calls):
        """calls: (badge, label, second); returns 1 or 0 for each."""
        with tempfile.TemporaryDirectory() as temp:
            harness = Path(temp) / "harness.c"
            harness.write_text(r"""
#include <stdio.h>
#include <stdint.h>
#include "badge_pace.h"
static BadgePace pace;
int main(void) {
    unsigned long long self, label; long long second;
    while (scanf("%llx %llx %lld", &self, &label, &second) == 3) printf("%d\n", badge_pace_due(&pace, (void *)self, (void *)label, second));
    return 0;
}
""")
            binary = Path(temp) / "harness"
            cpp = root / "android/app/src/main/cpp"
            # Avoid loading another toolchain's libwinpthread from PATH.
            link = ["-static"] if os.name == "nt" else ["-pthread"]
            subprocess.run([CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(binary),
                            str(harness), str(cpp / "badge_pace.c"), *link], check=True)
            text = "".join(f"{badge:x} {label:x} {second}\n" for badge, label, second in calls)
            return [int(x) for x in subprocess.run([str(binary)], input=text, capture_output=True, text=True, check=True).stdout.split()]

    def test_once_a_second_per_badge(self):
        # Two badges, 120 frames each second for three seconds.
        calls = [(badge, badge + 8, second) for second in (100, 101, 102) for _ in range(120) for badge in (0x1000, 0x2000)]
        out = self.run_calls(calls)
        self.assertEqual(sum(out), 6)
        self.assertEqual(out[:2], [1, 1])  # each badge's first frame

    def test_a_new_badge_updates_at_once(self):
        self.assertEqual(self.run_calls([(0x1000, 0x10, 5), (0x1000, 0x10, 5), (0x3000, 0x30, 5)]), [1, 0, 1])

    def test_a_new_badge_where_a_destroyed_one_was_updates_at_once(self):
        # Same address, same second, but a new label: a new badge.
        self.assertEqual(self.run_calls([(0x1000, 0x10, 5), (0x1000, 0x10, 5), (0x1000, 0x20, 5), (0x1000, 0x20, 5)]), [1, 0, 1, 0])

    def test_full_subquests_page_only_updates_each_timer_once(self):
        timers = [(0x100000 + i * 128, i + 1, 100) for i in range(320)]
        self.assertEqual(self.run_calls(timers * 2), [1] * 320 + [0] * 320)

    def test_many_badges_in_one_slot_still_update(self):
        # Badges whose addresses share a slot: each still updates on its first frame.
        calls = [(0x10 * 256 * n, n, 7) for n in range(1, 12)]
        self.assertEqual(self.run_calls(calls), [1] * 11)


class RenderPace(unittest.TestCase):
    """render_pace.c's choice of how often to draw, built for this computer."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        harness = Path(cls.dir.name) / "harness.c"
        # Reads "fps current delta touching battle thermal idle heat" lines; prints each frame's interval.
        harness.write_text(r"""
#include <stdio.h>
#include "render_pace.h"
int main(void) {
    RenderPace pace = {0};
    int fps, current, touching, battle, thermal, idle, heat; float delta;
    while (scanf("%d %d %f %d %d %d %d %d", &fps, &current, &delta, &touching, &battle, &thermal, &idle, &heat) == 8)
        printf("%d\n", render_pace_decide(&pace, fps, current, delta, touching, battle, thermal, idle, heat)), fflush(stdout);
    return 0;
}
""")
        cls.binary = Path(cls.dir.name) / "harness"
        cpp = root / "android/app/src/main/cpp"
        subprocess.run([CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(cls.binary),
                        str(harness), str(cpp / "render_pace.c")], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def run_frames(self, frames, fps=120, idle=1, heat=1):
        """frames: (current, delta, touching, battle, thermal) per frame; current None follows the last answer."""
        out, last = [], 1
        # Each frame's current interval is the one decided the frame before, unless the game sets its own.
        with subprocess.Popen([str(self.binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            for current, delta, touching, battle, thermal in frames:
                proc.stdin.write(f"{fps} {last if current is None else current} {delta} {touching} {battle} {thermal} {idle} {heat}\n")
                proc.stdin.flush()
                last = int(proc.stdout.readline())
                out.append(last)
        self.assertEqual(proc.returncode, 0)
        return out

    def still(self, seconds, fps=120, **kw):
        return [(None, 1 / fps, 0, 0, 0)] * int(seconds * fps)

    def test_draws_every_frame_while_touched(self):
        self.assertEqual(set(self.run_frames([(None, 1 / 120, 1, 0, 0)] * 600)), {1})

    def test_slows_to_30_a_second_after_two_idle_seconds(self):
        out = self.run_frames(self.still(3))
        self.assertEqual(out[int(1.9 * 120)], 1)
        self.assertEqual(out[-1], 4)  # 120 / 4 = 30 drawn a second

    def test_a_touch_draws_every_frame_again_at_once(self):
        out = self.run_frames(self.still(3) + [(None, 1 / 120, 1, 0, 0)] + self.still(1))
        self.assertEqual(out[360], 1)
        self.assertEqual(out[-1], 1)

    def test_battles_keep_the_chosen_rate(self):
        self.assertEqual(set(self.run_frames([(None, 1 / 120, 0, 1, 0)] * 600)), {1})

    def test_at_60_fps_idle_draws_every_other_frame(self):
        self.assertEqual(self.run_frames(self.still(3, fps=60), fps=60)[-1], 2)

    def test_idle_off_keeps_every_frame(self):
        self.assertEqual(set(self.run_frames(self.still(3), idle=0)), {1})

    def test_power_saving_keeps_the_games_own_slower_rate(self):
        # The game asks for 10 a second (every 12th frame at 120); a touch doesn't speed it up.
        out = self.run_frames([(12, 1 / 120, 1, 0, 0)] + [(None, 1 / 120, 1, 0, 0)] * 10)
        self.assertEqual(set(out), {12})

    def test_a_preset_from_before_the_patch_is_drawn_every_frame(self):
        # The game's own 30 a second at 120 (every 4th) from before the table was changed.
        self.assertEqual(self.run_frames([(4, 1 / 120, 1, 0, 0)])[0], 1)

    def test_serious_heat_draws_60_a_second_and_critical_30(self):
        self.assertEqual(self.run_frames([(None, 1 / 120, 1, 0, 2)])[0], 2)
        self.assertEqual(self.run_frames([(None, 1 / 120, 1, 1, 3)])[0], 4)

    def test_heat_off_keeps_the_chosen_rate(self):
        self.assertEqual(self.run_frames([(None, 1 / 120, 1, 0, 3)], heat=0)[0], 1)

    def test_heat_does_not_slow_a_rate_already_low_enough(self):
        self.assertEqual(self.run_frames([(None, 1 / 60, 1, 0, 2)], fps=60)[0], 1)


class Upscalers(unittest.TestCase):
    def test_display_conf_names_match_render_scale(self):
        java = (root / "android/app/src/main/java/org/veritr1x/bunker/DisplayPatch.java").read_text()
        header = (root / "android/app/src/main/cpp/render_scale.h").read_text()
        self.assertIn('case "fsr": return 1;', java)
        self.assertIn('case "sgsr": return 2;', java)
        self.assertIn("RENDER_SCALE_FSR = 1, RENDER_SCALE_SGSR = 2", header)

    def test_shaders_keep_their_licences(self):
        shaders = (root / "android/app/src/main/cpp/render_scale_shaders.h").read_text()
        self.assertIn("Advanced Micro Devices", shaders)
        self.assertIn("BSD-3-Clause", shaders)
        for name in ("fidelityfx-fsr1.txt", "snapdragon-gsr.txt"):
            self.assertTrue((root / "android/licenses" / name).is_file())


class Supersampling(unittest.TestCase):
    """render_supersample.c's size above the screen's own, built for this computer."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        harness = Path(cls.dir.name) / "harness.c"
        harness.write_text(r"""
#include <stdio.h>
#include <stdlib.h>
#include "render_supersample.h"
int main(int argc, char **argv) {
    if (argc != 4) return 2;
    int32_t width = atoi(argv[1]), height = atoi(argv[2]);
    render_supersample_size(&width, &height, atoi(argv[3]));
    printf("%d %d\n", width, height);
    return 0;
}
""")
        cls.binary = Path(cls.dir.name) / "harness"
        cpp = root / "android/app/src/main/cpp"
        subprocess.run([CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(cls.binary), str(harness),
                        str(cpp / "render_supersample.c")], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def size(self, width, height, percent):
        out = subprocess.run([str(self.binary), str(width), str(height), str(percent)], check=True, capture_output=True, text=True).stdout
        return tuple(int(n) for n in out.split())

    def test_twice_and_one_and_a_half_times_the_screen(self):
        self.assertEqual(self.size(2856, 1280, 200), (5712, 2560))
        self.assertEqual(self.size(2856, 1280, 150), (4284, 1920))
        self.assertEqual(self.size(1280, 2856, 200), (2560, 5712))  # held upright

    def test_sides_stay_even(self):
        self.assertEqual(self.size(2341, 1085, 150), (3510, 1626))

    def test_the_longer_side_stops_at_8192_and_keeps_the_shape(self):
        self.assertEqual(self.size(5120, 2880, 200), (8192, 4608))
        self.assertEqual(self.size(2880, 5120, 200), (4608, 8192))
        self.assertEqual(self.size(3840, 2160, 200), (7680, 4320))

    def test_a_scale_that_is_not_above_the_screen_changes_nothing(self):
        for percent in (0, 100, 99, -150, 201, 1000):
            self.assertEqual(self.size(2856, 1280, percent), (2856, 1280))

    def test_a_screen_with_no_size_is_left_alone(self):
        self.assertEqual(self.size(0, 0, 200), (0, 0))
        self.assertEqual(self.size(-1, 1280, 200), (-1, 1280))

    def test_display_conf_names_reach_the_game_on_android_and_ios(self):
        java = (root / "android/app/src/main/java/org/veritr1x/bunker/DisplayPatch.java").read_text()
        self.assertIn('case "native150": return 150;', java)
        self.assertIn('case "native200": return 200;', java)
        ios = (root / "ios/launcher/LunarDisplay.m").read_text()
        self.assertIn('@"native150": @150', ios)
        self.assertIn('@"native200": @200', ios)
        for name in ("android/tools/build_native.sh", "ios/tools/build_framework.sh"):
            self.assertIn("render_supersample.c", (root / name).read_text())

    def test_the_upscaler_is_left_out_above_the_screens_resolution(self):
        java = (root / "android/app/src/main/java/org/veritr1x/bunker/DisplayPatch.java").read_text()
        self.assertIn("if (supersample != 0) upscale = 0;", java)
        self.assertLess(java.index("if (supersample != 0) upscale = 0;"), java.index('result = apply(fps, size, idle, heat, effectsOff, upscale, supersample, new File(tools, "display.conf").getPath());'))
        ios = (root / "ios/launcher/LunarDisplay.m").read_text()
        self.assertLess(ios.index("if (supersample) upscale = NO;"),
                        ios.index("if (upscale || LTSceneRequested()) LTUpscaleStart(upscale);"))

    def test_the_page_offers_both_sizes_above_the_screen(self):
        from types import SimpleNamespace
        from unittest import mock
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import android_display
        app = FastAPI()
        app.include_router(android_display.router)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(android_display, "config", SimpleNamespace(DATA_DIR=Path(folder))):
            (Path(folder) / "display.conf").write_text("fps=60\nresolution=native200\n")
            page = TestClient(app).get("/display").text
        self.assertIn('<option value="native150">1.5× the screen\'s resolution</option>', page.replace("&#39;", "'"))
        self.assertIn('<option value="native200" selected>2× the screen\'s resolution</option>', page.replace("&#39;", "'"))


class RenderEffects(unittest.TestCase):
    """render_effects.c's flag clearing on Config.LevelConfig entries, built for this computer."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        harness = Path(cls.dir.name) / "harness.c"
        # Reads OFF then 12-byte entries as hex; prints them back after clearing.
        harness.write_text(r"""
#include <stdio.h>
#include <stdlib.h>
#include "render_effects.h"
int main(int argc, char **argv) {
    int off = atoi(argv[1]); size_t n = (size_t)(argc - 2) / 12;
    uint8_t entries[12 * 8];
    for (int i = 2; i < argc; i++) entries[i - 2] = (uint8_t)strtoul(argv[i], 0, 16);
    render_effects_clear(entries, n, off);
    for (size_t i = 0; i < n * 12; i++) printf("%02x", entries[i]);
    printf("\n");
    return 0;
}
""")
        cls.binary = Path(cls.dir.name) / "harness"
        cpp = root / "android/app/src/main/cpp"
        subprocess.run([CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(cls.binary), str(harness),
                        str(cpp / "render_effects.c")], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def clear(self, off, entries):
        # entries: (frame rate, size, shadow, reflection, vignette, bloom)
        raw = []
        for rate, size, *flags in entries:
            raw += list(rate.to_bytes(4, "little")) + list(size.to_bytes(4, "little")) + flags
        out = subprocess.run([str(self.binary), str(off), *(f"{b:x}" for b in raw)], check=True, capture_output=True, text=True).stdout.strip()
        data = bytes.fromhex(out)
        return [(int.from_bytes(data[i:i + 4], "little"), int.from_bytes(data[i + 4:i + 8], "little"), *data[i + 8:i + 12])
                for i in range(0, len(data), 12)]

    def test_nothing_off_keeps_every_preset(self):
        presets = [(120, 8, 1, 1, 1, 1), (120, 6, 1, 0, 1, 1), (10, 5, 0, 0, 0, 0)]
        self.assertEqual(self.clear(0, presets), presets)

    def test_each_effect_is_turned_off_in_every_preset(self):
        presets = [(120, 8, 1, 1, 1, 1), (60, 6, 1, 1, 1, 0)]
        self.assertEqual(self.clear(1, presets), [(120, 8, 0, 1, 1, 1), (60, 6, 0, 1, 1, 0)])
        self.assertEqual(self.clear(2, presets), [(120, 8, 1, 0, 1, 1), (60, 6, 1, 0, 1, 0)])
        self.assertEqual(self.clear(4, presets), [(120, 8, 1, 1, 1, 0), (60, 6, 1, 1, 1, 0)])

    def test_vignette_rate_and_size_are_never_changed(self):
        self.assertEqual(self.clear(7, [(120, 8, 1, 1, 1, 1)]), [(120, 8, 0, 0, 1, 0)])

    def test_an_effect_already_off_stays_off(self):
        self.assertEqual(self.clear(0, [(30, 5, 0, 0, 0, 0)]), [(30, 5, 0, 0, 0, 0)])


class FlyingMom(unittest.TestCase):
    """flying_mom.c's step clock and internal-call decoding, built for this computer."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        harness = Path(cls.dir.name) / "harness.c"
        harness.write_text(r"""
#include <stdio.h>
#include <stdlib.h>
#include "flying_mom.h"
// clock FRAMES DELTA TOUCHES...: one line per frame, "step time" or "-".
int main(int argc, char **argv) {
    if (argv[1][0] == 's') {
        uint32_t code[16]; int n = 0;
        for (int i = 3; i < argc; i++) code[n++] = (uint32_t)strtoul(argv[i], 0, 16);
        printf("%lx\n", (unsigned long)flying_mom_icall_slot(code, strtoul(argv[2], 0, 16)));
        return 0;
    }
    FlyingMomClock clock = {0};
    int frames = atoi(argv[2]);
    for (int f = 0; f < frames; f++) {
        float delta = (float)atof(argv[3]);
        int touch = 0;
        for (int i = 4; i < argc; i++) if (atoi(argv[i]) == f) touch = 1;
        if (flying_mom_clock_tick(&clock, delta, delta, touch)) printf("step %.6f\n", clock.step_time);
        else printf("-\n");
    }
    return 0;
}
""")
        cls.binary = Path(cls.dir.name) / "harness"
        cpp = root / "android/app/src/main/cpp"
        subprocess.run([CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(cls.binary), str(harness),
                        str(cpp / "flying_mom.c")], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def frames(self, count, delta, touches=()):
        out = subprocess.run([str(self.binary), "clock", str(count), str(delta), *map(str, touches)],
                             check=True, capture_output=True, text=True).stdout.split("\n")[:count]
        return [None if line == "-" else float(line.split()[1]) for line in out]

    def test_at_30_fps_or_slower_every_frame_is_a_step(self):
        for delta in (1 / 30, 1 / 20):
            steps = self.frames(10, delta)
            self.assertTrue(all(s is not None for s in steps))
            self.assertAlmostEqual(steps[5], delta, places=5)

    def test_at_60_fps_every_other_frame_is_a_step_of_two_frames(self):
        steps = self.frames(12, 1 / 60)
        self.assertEqual([s is not None for s in steps], [True, False] * 6)
        self.assertAlmostEqual(steps[2], 2 / 60, places=5)

    def test_at_120_fps_every_fourth_frame_is_a_step(self):
        steps = self.frames(16, 1 / 120)
        self.assertEqual([s is not None for s in steps], [True, False, False, False] * 4)
        self.assertAlmostEqual(steps[4], 4 / 120, places=5)

    def test_a_display_a_little_over_60_hz_still_steps_every_other_frame(self):
        # 60.000004 Hz (the emulator's display): each frame is a hair under 1/60 s.
        steps = self.frames(600, 1 / 60.000004)
        self.assertEqual(sum(s is not None for s in steps), 300)
        self.assertEqual([s is not None for s in steps[-6:]], [True, False] * 3)

    def test_a_touch_on_an_in_between_frame_runs_a_step_then_keeps_30_a_second(self):
        steps = self.frames(60, 1 / 60, touches=[3, 21, 40])
        self.assertIsNotNone(steps[3])      # the tap's own frame, so its "began" isn't missed
        self.assertAlmostEqual(steps[3], 1 / 60, places=5)
        self.assertEqual(sum(s is not None for s in steps), 30)

    def test_the_time_of_every_step_adds_up_to_the_time_played(self):
        steps = self.frames(240, 1 / 120, touches=[5, 6, 50, 51, 52, 130])
        # All but the frames after the last step, which the next step covers.
        self.assertLessEqual(abs(sum(s for s in steps if s is not None) - 240 / 120), 1 / 30 + 1e-6)

    def slot(self, address, words):
        out = subprocess.run([str(self.binary), "slot", hex(address), *(hex(w) for w in words)],
                             check=True, capture_output=True, text=True).stdout
        return int(out, 16)

    def test_the_cached_pointer_of_time_get_delta_time_is_found(self):
        # 3.7.1 ARM64 Time.get_deltaTime at 0x4d7ecf4: "adrp x19, 0x79a0000; ldr x0, [x19, #0xc78]".
        words = [0xf81e0ff3, 0xa9017bfd, 0x910043fd, 0xd0016113, 0xf9463e60, 0xb50000a0]
        self.assertEqual(self.slot(0x4d7ecf4, words), 0x79a0c78)

    def test_code_that_is_not_an_internal_call_wrapper_gives_nothing(self):
        # Flying Mama's OnUpdateFreeFall: the adrp is followed by ldrb, not a pointer load.
        words = [0xfc1c0fea, 0x6d0123e9, 0xa9024ff4, 0xa9037bfd, 0x9100c3fd, 0xf0028354, 0x396d7288, 0xaa0003f3]
        self.assertEqual(self.slot(0x291d5c4, words), 0)


@unittest.skipUnless(os.environ.get("BUNKER_GAME_LIB"), "set BUNKER_GAME_LIB to the original 3.7.1 libil2cpp.so")
class GameBinary(unittest.TestCase):
    def test_every_site_holds_the_expected_instruction(self):
        data = Path(os.environ["BUNKER_GAME_LIB"]).read_bytes()
        sites = patch_sites()
        self.assertEqual(len(sites), 6)
        for rva, original in sites:
            # The library's first segment maps at address 0 with file offset 0.
            self.assertEqual(struct.unpack_from("<I", data, rva)[0], original, hex(rva))

    def test_every_hook_finds_its_original_instructions(self):
        data = Path(os.environ["BUNKER_GAME_LIB"]).read_bytes()
        hooks = hook_sites()
        self.assertEqual(len(hooks), 4)
        for rva, original in hooks:
            self.assertEqual(list(struct.unpack_from("<4I", data, rva)), original, hex(rva))

    def test_event_zone_methods_are_where_the_patch_calls_them(self):
        data = Path(os.environ["BUNKER_GAME_LIB"]).read_bytes()
        prologue = [0xf81d0ff5, 0xa9014ff4, 0xa9027bfd, 0x910083fd]
        # EventTriggerOnStayCollision.OnStateBegin and OnStay.
        for rva in (0x2984210, 0x2984420):
            self.assertEqual(list(struct.unpack_from("<4I", data, rva)), prologue, hex(rva))
        # StateConductor.OnStateUpdate, the empty virtual the patch replaces: "ret".
        self.assertEqual(struct.unpack_from("<I", data, 0x3A05C64)[0], 0xd65f03c0)


if __name__ == "__main__":
    unittest.main()
