"""Pod Programs → Display, and the instructions display_patch.c rewrites.

The settings tests need fastapi (the uv environment) and the
prepared Tools sources (scripts/prepare.py). The binary test runs when
BUNKER_GAME_LIB points at the original 3.7.1 ARM64 libil2cpp.so.
"""

import os
import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import android_display
import bunker_text
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
CC = shutil.which("cc") or shutil.which("gcc") or "cc"
HAVE_CC = bool(shutil.which("cc") or shutil.which("gcc"))


class TestSettings:
    @pytest.fixture(autouse=True)
    def display_settings(self):
        self.display = android_display
        self.dir = tempfile.TemporaryDirectory()
        try:
            self.conf = Path(self.dir.name) / "display.conf"
            yield
        finally:
            self.dir.cleanup()

    def test_a_known_failure_is_shown_in_the_pages_language(self, monkeypatch):
        # The iOS launcher writes a code for what it knows (no IL2CPP API); other text (Java's) is shown as it is.
        status = Path(self.dir.name) / "display.status"
        try:
            monkeypatch.setattr(self.display, "config", SimpleNamespace(DATA_DIR=Path(self.dir.name)))
            status.write_text("error=il2cpp-missing")
            assert self.display.last_result() == {"ok": False, "error": "The game's IL2CPP API is missing"}
            bunker_text.use({"pods.display.il2cpp_missing": "Die IL2CPP-Schnittstelle des Spiels fehlt"}, "de")
            assert self.display.last_result()["error"] == "Die IL2CPP-Schnittstelle des Spiels fehlt"
            status.write_text("error=java.lang.NoSuchMethodError: x")
            assert self.display.last_result()["error"] == "java.lang.NoSuchMethodError: x"
            assert "The game's IL2CPP API is missing" not in (ROOT / "ios/launcher/LunarDisplay.m").read_text()
        finally:
            bunker_text.use(None)

    def test_missing_file_keeps_the_game_defaults(self):
        assert self.display.read_settings(self.conf) == {
            "fps": "30",
            "resolution": "default",
            "screen": "full",
            "textures": "full",
            "idle": "off",
            "heat": "off",
            "shadows": "on",
            "reflections": "on",
            "bloom": "on",
            "upscale": "off",
            "window": "stretch",
            "frame_stats": "off",
        }

    def test_saved_choices_are_read_back(self):
        self.display.write_settings("60", "native", "full", self.conf)
        expected = (
            "fps=60\nresolution=native\nscreen=full\ntextures=full\nidle=off\nheat=off\n"
            "shadows=on\nreflections=on\nbloom=on\nupscale=off\nwindow=stretch\n"
        )
        assert self.conf.read_text() == expected
        assert self.display.read_settings(self.conf) == {
            "fps": "60",
            "resolution": "native",
            "screen": "full",
            "textures": "full",
            "idle": "off",
            "heat": "off",
            "shadows": "on",
            "reflections": "on",
            "bloom": "on",
            "upscale": "off",
            "window": "stretch",
            "frame_stats": "off",
        }
        self.display.write_settings("max", "1440", "safe", self.conf)
        assert self.display.read_settings(self.conf) == {
            "fps": "max",
            "resolution": "1440",
            "screen": "safe",
            "textures": "full",
            "idle": "off",
            "heat": "off",
            "shadows": "on",
            "reflections": "on",
            "bloom": "on",
            "upscale": "off",
            "window": "stretch",
            "frame_stats": "off",
        }

    @pytest.mark.parametrize("platform", ["android", "ios", "switch"])
    @pytest.mark.parametrize(("fps", "key", "label"), [("45", "fps_45", "45 fps"), ("1000", "fps_unlimited", "Unlimited")])
    def test_frame_rate_round_trips_on_the_display_page(self, monkeypatch, platform, fps, key, label):
        monkeypatch.setattr(self.display, "PLATFORM", platform)
        monkeypatch.setattr(self.display, "config", SimpleNamespace(DATA_DIR=self.conf.parent))
        monkeypatch.setattr(self.display, "DEFAULTS", self.display.defaults(platform))
        app = FastAPI()
        app.include_router(self.display.router)
        client = TestClient(app)
        assert dict(self.display.options(platform)["fps"])[fps] == f"pods.display.option.{key}"
        assert f'<option value="{fps}">{label}</option>' in client.get("/display").text
        answer = client.post("/display", data={"fps": fps, "resolution": "default"}, follow_redirects=False)
        assert answer.status_code == 303 and "message=" in answer.headers["location"]
        assert f"fps={fps}\n" in self.conf.read_text()
        assert self.display.read_settings(self.conf)["fps"] == fps
        assert f'<option value="{fps}" selected>{label}</option>' in client.get("/display").text
        assert all(self.display.read_settings(self.conf)[key] == "on" for key in ("bloom", "reflections", "shadows"))
        answer = client.post("/display", data={"fps": "60", "resolution": "default"}, follow_redirects=False)
        assert answer.status_code == 303 and self.display.read_settings(self.conf)["fps"] == "60"

    def test_unlimited_preserves_the_physical_rate_for_idle_and_heat(self):
        java = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/DisplayPatch.java").read_text()
        assert 'if (value.equals("1000")) return UNLIMITED;' in java
        assert "refresh = fps == UNLIMITED ? screen : fps;" in java
        assert "rate = Math.min(Math.min(rate, screen), 240);" in java
        native = (ROOT / "native/display_patch.c").read_text()
        assert "render_pace_cadence(fps, android_refresh)" in native
        assert "render_pace_step(step, field_target)" in native
        ios = (ROOT / "ios/launcher/LunarDisplay.m").read_text()
        assert '[value isEqual:@"1000"] ? FRAME_STATS_UNLIMITED' in ios
        assert "render_pace_cadence(gFps, (int)screen)" in ios
        assert "render_pace_step(delta, gFps)" in ios
        assert '[value isEqual:@"max"] ? screen : MIN(value.integerValue, screen);' in ios

    def test_scene_controls_are_optional_and_survive_older_forms(self):
        scene = {"hdr": "on", "hdr_color": "100", "shadow_map": "4096", "shadow_detail": "36", "hdr_hue": "-64"}
        self.display.write_settings("60", "native", "full", self.conf, scene=scene)
        self.display.write_settings("30", "default", "safe", self.conf)
        result = self.display.scene_options(self.conf)["scene"]
        assert {k: result[k] for k in scene} == scene
        previous = self.conf.read_bytes()
        for key, value in (
            ("hdr", "yes"),
            ("shadow_map", "8092"),
            ("shadow_strength", "-1"),
            ("hdr_midtones", "151"),
            ("hdr_hue", "181"),
            ("hdr_color", "1\nfps=120"),
        ):
            with pytest.raises(ValueError, match="Unknown display setting"):
                self.display.write_settings("60", "native", "full", self.conf, scene={key: value})
            assert previous == self.conf.read_bytes()

    def test_switch_only_offers_settings_the_player_applies(self, monkeypatch):
        offered = self.display.options("switch")
        assert "switch" not in self.display.PLATFORMS  # no remote profile
        assert [v for v, _ in offered["fps"]] == ["30", "45", "60", "1000"]
        assert [v for v, _ in offered["resolution"]] == ["540", "640", "default", "1080"]
        monkeypatch.setattr(self.display, "PLATFORM", "switch")
        monkeypatch.setattr(self.display, "DEFAULTS", {**self.display.defaults("switch"), "fps": "60"})
        monkeypatch.setattr(self.display, "config", SimpleNamespace(DATA_DIR=self.conf.parent))
        app = FastAPI()
        app.include_router(self.display.router)
        client = TestClient(app)
        # Earlier builds showed all Android settings. Loading a stale value
        # must leave the Switch with a valid selection and keep the file intact.
        previous = "fps=120\nresolution=1440\nheat=on\nupscale=sgsr\nhdr=on\nshadow_map=2048\n"
        self.conf.write_text(previous)
        page = client.get("/display")
        assert page.status_code == 200
        fields = set(re.findall(r'<(?:select|input) [^>]*name="([^"]+)"', page.text))
        assert fields == {"fps", "resolution", "shadows", "reflections", "bloom", "frame_stats", "shadow_map", "shadow_strength"}
        assert '<option value="60" selected>' in page.text
        assert '<option value="default" selected>' in page.text
        assert '<option value="2048" selected>' in page.text
        assert self.conf.read_text() == previous
        values = {"fps": "60", "resolution": "640", "frame_stats": "top_right", "shadow_strength": "110"}
        for key, bad in (
            ("fps", "90"),
            ("resolution", "native200"),
            ("screen", "safe"),
            ("idle", "on"),
            ("heat", "on"),
            ("textures", "half"),
            ("upscale", "fsr"),
            ("hdr", "on"),
            ("hdr_color", "150"),
            ("shadow_detail", "25"),
        ):
            result = client.post("/display", data={**values, key: bad}, follow_redirects=False)
            assert result.status_code == 303 and "error=" in result.headers["location"]
            assert self.conf.read_text() == previous
        saved = client.post("/display", data=values, follow_redirects=False)
        assert saved.status_code == 303 and "message=" in saved.headers["location"]
        lines = dict(line.split("=", 1) for line in self.conf.read_text().splitlines())
        assert lines == {**values, "shadows": "on", "reflections": "on", "bloom": "on", "shadow_map": "2048", "screen": "full"}
        assert '<option value="640" selected>' in client.get("/display").text
        saved = client.post("/display", data={**values, "resolution": "1080"})
        assert '<option value="1080" selected>' in saved.text
        assert "Close Pod Programs, then restart the game." in saved.text
        assert "tap Deploy" not in saved.text

    def test_keep_shape_is_ios_only_and_saved_when_offered(self, monkeypatch):
        # Android offers stretching only; iPhone and iPad add "fit" (ios_runtime).
        with pytest.raises(ValueError, match="Unknown display setting"):
            self.display.write_settings("30", "default", "full", self.conf, window="fit")
        with monkeypatch.context() as m:
            m.setattr(self.display, "PLATFORM", "ios")
            self.display.write_settings("60", "1080", "full", self.conf, upscale="off", window="fit")
            assert self.conf.read_text().endswith("upscale=off\nwindow=fit\n")
            assert self.display.read_settings(self.conf)["window"] == "fit"
        # A file saved on iOS read where "fit" isn't offered: the game's own.
        assert self.display.read_settings(self.conf)["window"] == "stretch"

    def test_lower_resolutions_and_texture_sizes_are_saved(self):
        self.display.write_settings("30", "540", "full", self.conf, textures="quarter")
        assert self.display.read_settings(self.conf) == {
            "fps": "30",
            "resolution": "540",
            "screen": "full",
            "textures": "quarter",
            "idle": "off",
            "heat": "off",
            "shadows": "on",
            "reflections": "on",
            "bloom": "on",
            "upscale": "off",
            "window": "stretch",
            "frame_stats": "off",
        }
        self.display.write_settings("60", "640", "safe", self.conf, textures="half")
        assert self.display.read_settings(self.conf) == {
            "fps": "60",
            "resolution": "640",
            "screen": "safe",
            "textures": "half",
            "idle": "off",
            "heat": "off",
            "shadows": "on",
            "reflections": "on",
            "bloom": "on",
            "upscale": "off",
            "window": "stretch",
            "frame_stats": "off",
        }
        with pytest.raises(ValueError, match="Unknown display setting"):
            self.display.write_settings("30", "default", "full", self.conf, textures="tiny")

    def test_resolutions_above_the_screen_are_saved(self):
        for value in ("native150", "native200"):
            self.display.write_settings("60", value, "full", self.conf)
            assert self.display.read_settings(self.conf)["resolution"] == value
        assert [value for value, _ in self.display.RESOLUTIONS][-3:] == ["native", "native150", "native200"]

    def test_settings_saved_before_the_screen_choice_use_the_full_screen(self):
        self.conf.write_text("fps=60\nresolution=native\n")
        assert self.display.read_settings(self.conf) == {
            "fps": "60",
            "resolution": "native",
            "screen": "full",
            "textures": "full",
            "idle": "off",
            "heat": "off",
            "shadows": "on",
            "reflections": "on",
            "bloom": "on",
            "upscale": "off",
            "window": "stretch",
            "frame_stats": "off",
        }

    def test_unknown_values_are_refused_and_ignored(self):
        with pytest.raises(ValueError, match="Unknown display setting"):
            self.display.write_settings("240", "native", "safe", self.conf)
        with pytest.raises(ValueError, match="Unknown display setting"):
            self.display.write_settings("60", "native", "wide", self.conf)
        self.conf.write_text("fps=240\nresolution=8k\nscreen=wide\nnoise\n")
        assert self.display.read_settings(self.conf) == {
            "fps": "30",
            "resolution": "default",
            "screen": "full",
            "textures": "full",
            "idle": "off",
            "heat": "off",
            "shadows": "on",
            "reflections": "on",
            "bloom": "on",
            "upscale": "off",
            "window": "stretch",
            "frame_stats": "off",
        }

    def test_idle_and_heat_are_independent_opt_ins(self):
        for idle, heat in (("on", "off"), ("off", "on"), ("on", "on")):
            self.display.write_settings("120", "native", "full", self.conf, idle=idle, heat=heat)
            settings = self.display.read_settings(self.conf)
            assert (settings["idle"], settings["heat"]) == (idle, heat)
        self.conf.write_text("fps=120\nidle=on\nheat=unknown\n")
        settings = self.display.read_settings(self.conf)
        assert (settings["idle"], settings["heat"]) == ("on", "off")

    def test_idle_and_heat_slow_downs_can_be_turned_off(self):
        self.display.write_settings("120", "native", "full", self.conf, idle="off", heat="off")
        expected = (
            "fps=120\nresolution=native\nscreen=full\ntextures=full\nidle=off\nheat=off\n"
            "shadows=on\nreflections=on\nbloom=on\nupscale=off\nwindow=stretch\n"
        )
        assert self.conf.read_text() == expected
        assert self.display.read_settings(self.conf)["idle"] == "off"
        assert self.display.read_settings(self.conf)["heat"] == "off"
        with pytest.raises(ValueError, match="Unknown display setting"):
            self.display.write_settings("120", "native", "full", self.conf, idle="sometimes")

    def test_upscaling_is_saved_where_offered(self, monkeypatch):
        # Android offers FSR 1 and SGSR; iPhone and iPad MetalFX in their place (ios_runtime).
        for upscaler in ("fsr", "sgsr"):
            self.display.write_settings("60", "default", "full", self.conf, upscale=upscaler)
            assert self.display.read_settings(self.conf)["upscale"] == upscaler
        with pytest.raises(ValueError, match="Unknown display setting"):
            self.display.write_settings("60", "1080", "full", self.conf, upscale="metalfx")
        with monkeypatch.context() as m:
            m.setattr(self.display, "PLATFORM", "ios")
            self.display.write_settings("60", "1080", "full", self.conf, upscale="metalfx")
            assert self.display.read_settings(self.conf)["upscale"] == "metalfx"
            assert self.display.read_settings(self.conf.with_name("none"))["upscale"] == "off"
        self.conf.write_text("upscale=metalfx\nwindow=stretch\n")  # an iPhone setting read on Android
        assert self.display.read_settings(self.conf)["upscale"] == "off"

    def test_older_reincomp_can_put_its_own_choices_in(self, monkeypatch):
        # As install() in desktop_display.py of reincomp 1.12.1 and older does, by these names.
        monkeypatch.setattr(self.display, "FPS", [("165", "165 FPS")])
        monkeypatch.setattr(self.display, "RESOLUTIONS", [("1080", "1080p"), ("2160", "2160p")])
        monkeypatch.setattr(self.display, "UPSCALE", [("off", "Off"), ("fsr31", "AMD FSR 3.1")])
        monkeypatch.setitem(self.display.DEFAULTS, "resolution", "1080")
        assert self.display.read_settings(self.conf.with_name("none"))["resolution"] == "1080"
        self.display.write_settings("165", "2160", "full", self.conf, upscale="fsr31")
        saved = self.display.read_settings(self.conf)
        assert (saved["fps"], saved["resolution"], saved["upscale"]) == ("165", "2160", "fsr31")

    def test_effects_can_be_turned_off(self):
        self.display.write_settings("60", "1440", "full", self.conf, shadows="off", bloom="off")
        settings = self.display.read_settings(self.conf)
        assert (settings["shadows"], settings["reflections"], settings["bloom"]) == ("off", "on", "off")
        with pytest.raises(ValueError, match="Unknown display setting"):
            self.display.write_settings("60", "1440", "full", self.conf, bloom="half")


class TestEncodings:
    def test_power_saving_is_patched_at_every_rate(self):
        """The game's 10 frames a second become the chosen rate, or its own 30 when none is chosen."""
        source = (ROOT / "native/display_patch.c").read_text()
        always = re.search(r"static int sites\(.*?\n\}", source, re.DOTALL).group().split("if (fps) {")[0]
        assert "(Site){0x2C7AC68, 0x%08xu, mov_w(9, fps ? fps : 30)}" % (0x52800000 | 10 << 5 | 9) in always

    def test_highest_preset_immediates(self):
        """Orr x11, x11, #(size << 32) for each size display_patch.c can choose."""
        source = (ROOT / "native/display_patch.c").read_text()
        body = re.search(r"static uint32_t orr_x11_size\(int size\) \{(.*?)\n\}", source, re.DOTALL).group(1)
        chosen = {name: int(word, 16) for name, word in re.findall(r"case (\w+): return 0x([0-9a-f]+)u;", body)}
        sizes = {"H540": 3, "H640": 4, "FullHD": 6, "WQHD": 7}
        assert set(chosen) == set(sizes)
        for name, word in chosen.items():
            assert word == orr_x11(sizes[name] << 32), name


def orr_x11(value):
    """The A64 instruction orr x11, x11, #value, for a value that is one run of set bits."""
    ones = value.bit_count()
    low = (value & -value).bit_length() - 1
    assert value == ((1 << ones) - 1) << low
    return 0xB2400000 | ((64 - low) % 64) << 16 | (ones - 1) << 10 | 11 << 5 | 11


def patch_sites():
    """(rva, original word) for every site in display_patch.c."""
    source = (ROOT / "native/display_patch.c").read_text()
    return [(int(rva, 16), int(word, 16)) for rva, word in re.findall(r"\(Site\)\{(0x[0-9A-F]+), (0x[0-9a-f]+)u", source)]


def hook_sites():
    """(rva, four original words) for each hook in display_patch.c."""
    source = (ROOT / "native/display_patch.c").read_text()
    words = {
        name: [int(w, 16) for w in re.findall(r"0x([0-9a-f]{8})u", body)]
        for name, body in re.findall(r"static const uint32_t (\w+)\[4\] = \{([^}]*)\}", source)
    }
    return [(int(rva, 16), words[name]) for rva, name in re.findall(r"\{(0x[0-9A-F]+), (k\w+)\}", source)]


def run_pace(source, harness, text=""):
    """Builds one of the pace modules with a main of its own for this computer and gives what it prints."""
    with tempfile.TemporaryDirectory() as temp:
        main = Path(temp) / "harness.c"
        main.write_text(harness)
        binary = Path(temp) / ("harness.exe" if os.name == "nt" else "harness")
        cpp = ROOT / "native"
        link = ["-static"] if os.name == "nt" else ["-pthread"]
        subprocess.run(  # noqa: S603
            [CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(binary), str(main), str(cpp / source), *link], check=True
        )
        return subprocess.run([str(binary)], input=text, capture_output=True, text=True, check=True).stdout.split()  # noqa: S603


@pytest.mark.skipif(not HAVE_CC, reason="needs a C compiler")
class TestStoryPace:
    """story_pace.c's choice of which updates of a story text may show a letter."""

    HARNESS = r"""
#include <stdio.h>
#include "story_pace.h"
static StoryPace pace;
int main(void) {
    // fps, seconds, the language's wait between letters: prints the letters shown.
    float fps, seconds, wait;
    while (scanf("%f %f %f", &fps, &seconds, &wait) == 3) {
        float clock = 0;
        int letters = 0;
        void *text = (void *)(size_t)(fps * 16 + 16);
        for (int frame = 0; frame < (int)(fps * seconds); frame++) {
            if (story_pace_hold(&pace, text, 1 / fps)) { clock += 1 / fps; continue; }
            clock += 1 / fps;
            if (clock >= wait) { clock = 0; letters++; story_pace_shown(&pace, text); }
        }
        printf("%d\n", letters);
    }
    return 0;
}
"""

    def test_english_letters_come_at_the_games_pace(self):
        # The English wait is zero: one letter a frame at 30 fps, and no more above it.
        out = [int(n) for n in run_pace("story_pace.c", self.HARNESS, "30 2 0\n60 2 0\n90 2 0\n120 2 0\n240 2 0\n700 2 0\n1000 2 0\n")]
        assert out[0] == 60
        assert all(59 <= n <= 61 for n in out[1:]), out  # the first letter is never held

    def test_a_language_with_its_own_wait_is_not_slowed(self):
        out = [int(n) for n in run_pace("story_pace.c", self.HARNESS, "30 4 0.08\n120 4 0.08\n240 4 0.08\n")]
        assert out[0] == 40  # at 30 fps a letter every third frame (0.1 s)
        assert all(n >= 46 for n in out[1:]), out  # above it every 0.08 s, as the game means


@pytest.mark.skipif(not HAVE_CC, reason="needs a C compiler")
class TestFollowerPace:
    """follower_pace.c's distance below which a follower counts as not moving."""

    HARNESS = r"""
#include <stdio.h>
#include "follower_pace.h"
int main(void) {
    // fps, speed in m/s: 1 when a follower at that speed counts as moving.
    float fps, speed;
    while (scanf("%f %f", &fps, &speed) == 2) {
        float moved = speed / fps;
        printf("%d\n", moved * moved >= follower_pace_limit(0.05f * 0.05f, 1 / fps));
    }
    printf("%d\n", follower_pace_limit(0.0025f, 0) == 0.0025f && follower_pace_limit(0.0025f, 0.5f) == 0.0025f);
    return 0;
}
"""

    def test_the_same_speed_counts_as_moving_at_every_rate(self):
        rates = (30, 60, 90, 120, 240, 700, 1000)
        text = "".join(f"{fps} {speed}\n" for fps in rates for speed in (1.6, 3, 6, 1.4, 0.2))
        assert run_pace("follower_pace.c", self.HARNESS, text) == ["1", "1", "1", "0", "0"] * len(rates) + ["1"]


@pytest.mark.skipif(not HAVE_CC, reason="needs a C compiler")
class TestBadgePace:
    """badge_pace.c's choice of when a campaign badge updates, built for this computer."""

    def run_calls(self, calls):
        """calls: (badge, label, second); returns 1 or 0 for each."""
        with tempfile.TemporaryDirectory() as temp:
            harness = Path(temp) / "harness.c"
            harness.write_text(r"""
#include <stdio.h>
#include <stdint.h>
#include "ui/badge_pace.h"
static BadgePace pace;
int main(void) {
    unsigned long long self, label; long long second;
    while (scanf("%llx %llx %lld", &self, &label, &second) == 3) printf("%d\n", badge_pace_due(&pace, (void *)self, (void *)label, second));
    return 0;
}
""")
            binary = Path(temp) / ("harness.exe" if os.name == "nt" else "harness")
            cpp = ROOT / "native"
            # Avoid loading another toolchain's libwinpthread from PATH.
            link = ["-static"] if os.name == "nt" else ["-pthread"]
            subprocess.run(  # noqa: S603
                [CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(binary), str(harness), str(cpp / "ui/badge_pace.c"), *link],
                check=True,
            )
            text = "".join(f"{badge:x} {label:x} {second}\n" for badge, label, second in calls)
            return [
                int(x)
                for x in subprocess.run(  # noqa: S603 - fixed test command
                    [str(binary)], input=text, capture_output=True, text=True, check=True
                ).stdout.split()
            ]

    def test_once_a_second_per_badge(self):
        # Two badges, 120 frames each second for three seconds.
        calls = [(badge, badge + 8, second) for second in (100, 101, 102) for _ in range(120) for badge in (0x1000, 0x2000)]
        out = self.run_calls(calls)
        assert sum(out) == 6
        assert out[:2] == [1, 1]  # each badge's first frame

    def test_a_new_badge_updates_at_once(self):
        assert self.run_calls([(0x1000, 0x10, 5), (0x1000, 0x10, 5), (0x3000, 0x30, 5)]) == [1, 0, 1]

    def test_a_new_badge_where_a_destroyed_one_was_updates_at_once(self):
        # Same address, same second, but a new label: a new badge.
        assert self.run_calls([(0x1000, 0x10, 5), (0x1000, 0x10, 5), (0x1000, 0x20, 5), (0x1000, 0x20, 5)]) == [1, 0, 1, 0]

    def test_full_subquests_page_only_updates_each_timer_once(self):
        timers = [(0x100000 + i * 128, i + 1, 100) for i in range(320)]
        assert self.run_calls(timers * 2) == [1] * 320 + [0] * 320

    def test_many_badges_in_one_slot_still_update(self):
        # Badges whose addresses share a slot: each still updates on its first frame.
        calls = [(0x10 * 256 * n, n, 7) for n in range(1, 12)]
        assert self.run_calls(calls) == [1] * 11


@pytest.fixture(scope="class")
def render_pace_binary():
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "harness.c"
        # Reads "fps current delta touching battle thermal idle heat" lines; prints each frame's interval.
        harness.write_text(r"""
#include <stdio.h>
#include "render/render_pace.h"
int main(int argc, char **argv) {
    (void)argv;
    RenderPace pace = {0};
    int fps, current, touching, battle, thermal, idle, heat; float delta;
    if (argc > 1) {
        int screen;
        while (scanf("%d %d %f", &fps, &screen, &delta) == 3) {
            int rate = render_pace_cadence(fps, screen);
            int hot = render_pace_decide(&pace, rate, 1, delta, 1, 0, 2, 0, 1);
            int still = render_pace_decide(&pace, rate, 1, 3, 0, 0, 0, 1, 0);
            printf("%d %d %d %.9f\n", rate, hot, still, render_pace_step(delta, fps));
        }
        return 0;
    }
    while (scanf("%d %d %f %d %d %d %d %d", &fps, &current, &delta, &touching, &battle, &thermal, &idle, &heat) == 8)
        printf("%d\n", render_pace_decide(&pace, fps, current, delta, touching, battle, thermal, idle, heat)), fflush(stdout);
    return 0;
}
""")
        binary = Path(tmp) / ("harness.exe" if os.name == "nt" else "harness")
        cpp = ROOT / "native"
        subprocess.run(  # noqa: S603
            [CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(binary), str(harness), str(cpp / "render/render_pace.c")],
            check=True,
        )
        yield binary


@pytest.mark.skipif(not HAVE_CC, reason="needs a C compiler")
class TestRenderPace:
    """render_pace.c's choice of how often to draw, built for this computer."""

    def test_unlimited_physics_and_mobile_cadence(self, render_pace_binary):
        rows = [
            # target, screen, elapsed, expected update rate, heat divisor, idle divisor, physics step
            (1000, 120, 1 / 120, 120, 2, 4, 1 / 120),
            (1000, 60, 1 / 60, 60, 1, 2, 1 / 60),
            (60, 120, 1 / 500, 60, 1, 2, 1 / 240),
            (1000, 0, 1 / 300, 1000, 17, 34, 1 / 300),
            (1000, 0, 1 / 700, 1000, 17, 34, 1 / 700),
            (1000, 0, 1 / 1500, 1000, 17, 34, 1 / 1000),
            (1000, 120, 0.75, 120, 2, 4, 1 / 30),
            (1000, 120, 0, 120, 2, 4, 0),
        ]
        data = "".join(f"{target} {screen} {elapsed}\n" for target, screen, elapsed, *_ in rows)
        result = subprocess.run(  # noqa: S603
            [str(render_pace_binary), "rates"], input=data, capture_output=True, text=True, check=True
        )
        for line, (_, _, _, *expected) in zip(result.stdout.splitlines(), rows, strict=True):
            assert list(map(float, line.split())) == pytest.approx(expected)

    def run_frames(self, binary, frames, fps=120, idle=1, heat=1):
        """frames: (current, delta, touching, battle, thermal) per frame; current None follows the last answer."""
        out, last = [], 1
        # Each frame's current interval is the one decided the frame before, unless the game sets its own.
        with subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:  # noqa: S603
            for current, delta, touching, battle, thermal in frames:
                proc.stdin.write(f"{fps} {last if current is None else current} {delta} {touching} {battle} {thermal} {idle} {heat}\n")
                proc.stdin.flush()
                last = int(proc.stdout.readline())
                out.append(last)
        assert proc.returncode == 0
        return out

    def still(self, seconds, fps=120, **kw):
        return [(None, 1 / fps, 0, 0, 0)] * int(seconds * fps)

    def test_draws_every_frame_while_touched(self, render_pace_binary):
        assert set(self.run_frames(render_pace_binary, [(None, 1 / 120, 1, 0, 0)] * 600)) == {1}

    def test_slows_to_30_a_second_after_two_idle_seconds(self, render_pace_binary):
        out = self.run_frames(render_pace_binary, self.still(3))
        assert out[int(1.9 * 120)] == 1
        assert out[-1] == 4  # 120 / 4 = 30 drawn a second

    def test_a_touch_draws_every_frame_again_at_once(self, render_pace_binary):
        out = self.run_frames(render_pace_binary, [*self.still(3), (None, 1 / 120, 1, 0, 0), *self.still(1)])
        assert out[360] == 1
        assert out[-1] == 1

    def test_battles_keep_the_chosen_rate(self, render_pace_binary):
        assert set(self.run_frames(render_pace_binary, [(None, 1 / 120, 0, 1, 0)] * 600)) == {1}

    def test_at_60_fps_idle_draws_every_other_frame(self, render_pace_binary):
        assert self.run_frames(render_pace_binary, self.still(3, fps=60), fps=60)[-1] == 2

    def test_idle_off_keeps_every_frame(self, render_pace_binary):
        assert set(self.run_frames(render_pace_binary, self.still(3), idle=0)) == {1}

    @pytest.mark.parametrize("interval", [4, 12])
    def test_a_preset_from_before_the_patch_is_drawn_every_frame(self, render_pace_binary, interval):
        # At 120: the game's own 30 a second (every 4th), or 10 in power saving and on Low, from before the table was changed.
        assert self.run_frames(render_pace_binary, [(interval, 1 / 120, 1, 0, 0)])[0] == 1

    def test_serious_heat_draws_60_a_second_and_critical_30(self, render_pace_binary):
        assert self.run_frames(render_pace_binary, [(None, 1 / 120, 1, 0, 2)])[0] == 2
        assert self.run_frames(render_pace_binary, [(None, 1 / 120, 1, 1, 3)])[0] == 4

    def test_heat_off_keeps_the_chosen_rate(self, render_pace_binary):
        assert self.run_frames(render_pace_binary, [(None, 1 / 120, 1, 0, 3)], heat=0)[0] == 1

    def test_heat_does_not_slow_a_rate_already_low_enough(self, render_pace_binary):
        assert self.run_frames(render_pace_binary, [(None, 1 / 60, 1, 0, 2)], fps=60)[0] == 1


class TestUpscalers:
    def test_display_conf_names_match_render_scale(self):
        java = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/DisplayPatch.java").read_text()
        header = (ROOT / "native/render/render_scale.h").read_text()
        assert 'case "fsr": return 1;' in java
        assert 'case "sgsr": return 2;' in java
        assert "RENDER_SCALE_FSR = 1, RENDER_SCALE_SGSR = 2" in header

    def test_shaders_keep_their_licences(self):
        shaders = (ROOT / "native/render/render_scale_shaders.h").read_text()
        assert "Advanced Micro Devices" in shaders
        assert "BSD-3-Clause" in shaders
        for name in ("fidelityfx-fsr1.txt", "snapdragon-gsr.txt"):
            assert (ROOT / "android/licenses" / name).is_file()


@pytest.fixture(scope="class")
def supersampling_binary():
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "harness.c"
        harness.write_text(r"""
#include <stdio.h>
#include <stdlib.h>
#include "render/render_supersample.h"
int main(int argc, char **argv) {
    if (argc != 4) return 2;
    int32_t width = atoi(argv[1]), height = atoi(argv[2]);
    render_supersample_size(&width, &height, atoi(argv[3]));
    printf("%d %d\n", width, height);
    return 0;
}
""")
        binary = Path(tmp) / ("harness.exe" if os.name == "nt" else "harness")
        cpp = ROOT / "native"
        subprocess.run(  # noqa: S603
            [CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(binary), str(harness), str(cpp / "render/render_supersample.c")],
            check=True,
        )
        yield binary


@pytest.mark.skipif(not HAVE_CC, reason="needs a C compiler")
class TestSupersampling:
    """render_supersample.c's size above the screen's own, built for this computer."""

    def size(self, binary, width, height, percent):
        out = subprocess.run(  # noqa: S603 - fixed test command
            [str(binary), str(width), str(height), str(percent)], check=True, capture_output=True, text=True
        ).stdout
        return tuple(int(n) for n in out.split())

    def test_twice_and_one_and_a_half_times_the_screen(self, supersampling_binary):
        assert self.size(supersampling_binary, 2856, 1280, 200) == (5712, 2560)
        assert self.size(supersampling_binary, 2856, 1280, 150) == (4284, 1920)
        assert self.size(supersampling_binary, 1280, 2856, 200) == (2560, 5712)  # held upright

    def test_sides_stay_even(self, supersampling_binary):
        assert self.size(supersampling_binary, 2341, 1085, 150) == (3510, 1626)

    def test_the_longer_side_stops_at_8192_and_keeps_the_shape(self, supersampling_binary):
        assert self.size(supersampling_binary, 5120, 2880, 200) == (8192, 4608)
        assert self.size(supersampling_binary, 2880, 5120, 200) == (4608, 8192)
        assert self.size(supersampling_binary, 3840, 2160, 200) == (7680, 4320)

    @pytest.mark.parametrize("percent", [0, 100, 99, -150, 201, 1000], ids=["0", "100", "99", "-150", "201", "1000"])
    def test_a_scale_that_is_not_above_the_screen_changes_nothing(self, supersampling_binary, percent):
        assert self.size(supersampling_binary, 2856, 1280, percent) == (2856, 1280)

    def test_a_screen_with_no_size_is_left_alone(self, supersampling_binary):
        assert self.size(supersampling_binary, 0, 0, 200) == (0, 0)
        assert self.size(supersampling_binary, -1, 1280, 200) == (-1, 1280)

    def test_display_conf_names_reach_the_game_on_android_and_ios(self, supersampling_binary):
        java = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/DisplayPatch.java").read_text()
        assert 'case "native150": return 150;' in java
        assert 'case "native200": return 200;' in java
        ios = (ROOT / "ios/launcher/LunarDisplay.m").read_text()
        assert '@"native150": @150' in ios
        assert '@"native200": @200' in ios
        for name in ("android/tools/build_native.sh", "ios/tools/build_framework.sh"):
            assert "render_supersample.c" in (ROOT / name).read_text()

    def test_the_upscaler_is_left_out_above_the_screens_resolution(self, supersampling_binary):
        java = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/DisplayPatch.java").read_text()
        assert "if (supersample != 0) upscale = 0;" in java
        assert java.index("if (supersample != 0) upscale = 0;") < java.index(
            'result = apply(fps, refresh, size, idle, heat, effectsOff, upscale, supersample, new File(tools, "display.conf").getPath());'
        )
        ios = (ROOT / "ios/launcher/LunarDisplay.m").read_text()
        assert ios.index("if (supersample) upscale = NO;") < ios.index("if (upscale || LTSceneRequested()) LTUpscaleStart(upscale);")

    def test_the_page_offers_both_sizes_above_the_screen(self, supersampling_binary, monkeypatch):
        app = FastAPI()
        app.include_router(android_display.router)
        with tempfile.TemporaryDirectory() as folder, monkeypatch.context() as m:
            m.setattr(android_display, "config", SimpleNamespace(DATA_DIR=Path(folder)))
            (Path(folder) / "display.conf").write_text("fps=60\nresolution=native200\n")
            page = TestClient(app).get("/display").text
        assert '<option value="native150">1.5× the screen\'s resolution</option>' in page.replace("&#39;", "'")
        assert '<option value="native200" selected>2× the screen\'s resolution</option>' in page.replace("&#39;", "'")


@pytest.fixture(scope="class")
def render_effects_binary():
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "harness.c"
        # Reads OFF then 12-byte entries as hex; prints them back after clearing.
        harness.write_text(r"""
#include <stdio.h>
#include <stdlib.h>
#include "render/render_effects.h"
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
        binary = Path(tmp) / ("harness.exe" if os.name == "nt" else "harness")
        cpp = ROOT / "native"
        subprocess.run(  # noqa: S603
            [CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(binary), str(harness), str(cpp / "render/render_effects.c")],
            check=True,
        )
        yield binary


@pytest.mark.skipif(not HAVE_CC, reason="needs a C compiler")
class TestRenderEffects:
    """render_effects.c's flag clearing on Config.LevelConfig entries, built for this computer."""

    def clear(self, binary, off, entries):
        # entries: (frame rate, size, shadow, reflection, vignette, bloom)
        raw = []
        for rate, size, *flags in entries:
            raw += list(rate.to_bytes(4, "little")) + list(size.to_bytes(4, "little")) + flags
        out = subprocess.run(  # noqa: S603 - fixed test command
            [str(binary), str(off), *(f"{b:x}" for b in raw)], check=True, capture_output=True, text=True
        ).stdout.strip()
        data = bytes.fromhex(out)
        return [
            (int.from_bytes(data[i : i + 4], "little"), int.from_bytes(data[i + 4 : i + 8], "little"), *data[i + 8 : i + 12])
            for i in range(0, len(data), 12)
        ]

    def test_nothing_off_keeps_every_preset(self, render_effects_binary):
        presets = [(120, 8, 1, 1, 1, 1), (120, 6, 1, 0, 1, 1), (10, 5, 0, 0, 0, 0)]
        assert self.clear(render_effects_binary, 0, presets) == presets

    def test_each_effect_is_turned_off_in_every_preset(self, render_effects_binary):
        presets = [(120, 8, 1, 1, 1, 1), (60, 6, 1, 1, 1, 0)]
        assert self.clear(render_effects_binary, 1, presets) == [(120, 8, 0, 1, 1, 1), (60, 6, 0, 1, 1, 0)]
        assert self.clear(render_effects_binary, 2, presets) == [(120, 8, 1, 0, 1, 1), (60, 6, 1, 0, 1, 0)]
        assert self.clear(render_effects_binary, 4, presets) == [(120, 8, 1, 1, 1, 0), (60, 6, 1, 1, 1, 0)]

    def test_vignette_rate_and_size_are_never_changed(self, render_effects_binary):
        assert self.clear(render_effects_binary, 7, [(120, 8, 1, 1, 1, 1)]) == [(120, 8, 0, 0, 1, 0)]

    def test_an_effect_already_off_stays_off(self, render_effects_binary):
        assert self.clear(render_effects_binary, 0, [(30, 5, 0, 0, 0, 0)]) == [(30, 5, 0, 0, 0, 0)]


@pytest.fixture(scope="class")
def flying_mom_binary():
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "harness.c"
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
        binary = Path(tmp) / ("harness.exe" if os.name == "nt" else "harness")
        cpp = ROOT / "native"
        subprocess.run(  # noqa: S603
            [CC, "-Wall", "-Wextra", "-Werror", "-I", str(cpp), "-o", str(binary), str(harness), str(cpp / "flying_mom.c")], check=True
        )
        yield binary


@pytest.mark.skipif(not HAVE_CC, reason="needs a C compiler")
class TestFlyingMom:
    """flying_mom.c's step clock and internal-call decoding, built for this computer."""

    def frames(self, binary, count, delta, touches=()):
        out = subprocess.run(  # noqa: S603 - fixed test command
            [str(binary), "clock", str(count), str(delta), *map(str, touches)], check=True, capture_output=True, text=True
        ).stdout.split("\n")[:count]
        return [None if line == "-" else float(line.split()[1]) for line in out]

    @pytest.mark.parametrize("delta", [1 / 30, 1 / 20], ids=["30fps", "20fps"])
    def test_at_30_fps_or_slower_every_frame_is_a_step(self, flying_mom_binary, delta):
        steps = self.frames(flying_mom_binary, 10, delta)
        assert all(s is not None for s in steps)
        assert steps[5] == pytest.approx(delta, abs=5e-06)

    def test_at_60_fps_every_other_frame_is_a_step_of_two_frames(self, flying_mom_binary):
        steps = self.frames(flying_mom_binary, 12, 1 / 60)
        assert [s is not None for s in steps] == [True, False] * 6
        assert steps[2] == pytest.approx(2 / 60, abs=5e-06)

    def test_at_120_fps_every_fourth_frame_is_a_step(self, flying_mom_binary):
        steps = self.frames(flying_mom_binary, 16, 1 / 120)
        assert [s is not None for s in steps] == [True, False, False, False] * 4
        assert steps[4] == pytest.approx(4 / 120, abs=5e-06)

    def test_a_display_a_little_over_60_hz_still_steps_every_other_frame(self, flying_mom_binary):
        # 60.000004 Hz (the emulator's display): each frame is a hair under 1/60 s.
        steps = self.frames(flying_mom_binary, 600, 1 / 60.000004)
        assert sum(s is not None for s in steps) == 300
        assert [s is not None for s in steps[-6:]] == [True, False] * 3

    def test_a_touch_on_an_in_between_frame_runs_a_step_then_keeps_30_a_second(self, flying_mom_binary):
        steps = self.frames(flying_mom_binary, 60, 1 / 60, touches=[3, 21, 40])
        assert steps[3] is not None  # the tap's own frame, so its "began" isn't missed
        assert steps[3] == pytest.approx(1 / 60, abs=5e-06)
        assert sum(s is not None for s in steps) == 30

    def test_the_time_of_every_step_adds_up_to_the_time_played(self, flying_mom_binary):
        steps = self.frames(flying_mom_binary, 240, 1 / 120, touches=[5, 6, 50, 51, 52, 130])
        # All but the frames after the last step, which the next step covers.
        assert abs(sum(s for s in steps if s is not None) - 240 / 120) <= 1 / 30 + 1e-6

    def slot(self, binary, address, words):
        out = subprocess.run(  # noqa: S603 - fixed test command
            [str(binary), "slot", hex(address), *(hex(w) for w in words)], check=True, capture_output=True, text=True
        ).stdout
        return int(out, 16)

    def test_the_cached_pointer_of_time_get_delta_time_is_found(self, flying_mom_binary):
        # 3.7.1 ARM64 Time.get_deltaTime at 0x4d7ecf4: "adrp x19, 0x79a0000; ldr x0, [x19, #0xc78]".
        words = [0xF81E0FF3, 0xA9017BFD, 0x910043FD, 0xD0016113, 0xF9463E60, 0xB50000A0]
        assert self.slot(flying_mom_binary, 0x4D7ECF4, words) == 0x79A0C78

    def test_code_that_is_not_an_internal_call_wrapper_gives_nothing(self, flying_mom_binary):
        # Flying Mama's OnUpdateFreeFall: the adrp is followed by ldrb, not a pointer load.
        words = [0xFC1C0FEA, 0x6D0123E9, 0xA9024FF4, 0xA9037BFD, 0x9100C3FD, 0xF0028354, 0x396D7288, 0xAA0003F3]
        assert self.slot(flying_mom_binary, 0x291D5C4, words) == 0


@pytest.mark.skipif(not os.environ.get("BUNKER_GAME_LIB"), reason="set BUNKER_GAME_LIB to the original 3.7.1 libil2cpp.so")
class TestGameBinary:
    def test_every_site_holds_the_expected_instruction(self):
        data = Path(os.environ["BUNKER_GAME_LIB"]).read_bytes()
        sites = patch_sites()
        assert len(sites) == 7
        for rva, original in sites:
            # The library's first segment maps at address 0 with file offset 0.
            assert struct.unpack_from("<I", data, rva)[0] == original, hex(rva)

    def test_every_hook_finds_its_original_instructions(self):
        data = Path(os.environ["BUNKER_GAME_LIB"]).read_bytes()
        hooks = hook_sites()
        assert len(hooks) == 4
        for rva, original in hooks:
            assert list(struct.unpack_from("<4I", data, rva)) == original, hex(rva)

    def test_event_zone_methods_are_where_the_patch_calls_them(self):
        data = Path(os.environ["BUNKER_GAME_LIB"]).read_bytes()
        prologue = [0xF81D0FF5, 0xA9014FF4, 0xA9027BFD, 0x910083FD]
        # EventTriggerOnStayCollision.OnStateBegin and OnStay.
        for rva in (0x2984210, 0x2984420):
            assert list(struct.unpack_from("<4I", data, rva)) == prologue, hex(rva)
        # StateConductor.OnStateUpdate, the empty virtual the patch replaces: "ret".
        assert struct.unpack_from("<I", data, 0x3A05C64)[0] == 0xD65F03C0
