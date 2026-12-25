"""The in-game Bunker button: its icon (bunker_icon.py) and its row and tap rules (bunker_button_layout.c).

The C tests need a host C compiler (cc).
"""

import base64
import io
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import bunker_icon
import pytest

ROOT = Path(__file__).resolve().parents[2]
HEADER = ROOT / "android/app/src/main/cpp/bunker_icon.h"
LAYOUT = ROOT / "android/app/src/main/cpp/bunker_button_layout.c"

from PIL import Image


def header_png(text):
    data = re.search(r"kBunkerIconPng\[\] = \{(.*?)\};", text, re.DOTALL).group(1)
    return bytes(int(x) for x in data.split(","))


def same_png_pixels(actual, expected):
    # PNG compression differs between platforms even with the same Pillow
    # version. The generated mark must match in dimensions and every pixel.
    with Image.open(io.BytesIO(actual)) as a, Image.open(io.BytesIO(expected)) as b:
        return a.size == b.size and a.convert("RGBA").tobytes() == b.convert("RGBA").tobytes()


class TestIcon:
    def test_icon_header_matches_the_generator(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "bunker_icon.h"
            bunker_icon.write_header(out)
            expected = HEADER.read_text()
            assert same_png_pixels(header_png(out.read_text()), header_png(expected))
            declared = int(re.search(r"kBunkerIconPngSize = (\d+)", expected).group(1))
            assert declared == len(header_png(expected))

    def test_in_game_icon_matches_its_native_header_slot(self):
        icon = Image.open(io.BytesIO(header_png(HEADER.read_text())))
        assert (icon.size, icon.mode) == ((45, 45), "RGBA")
        assert icon.getpixel((0, 0))[3] == 0  # outside the plate
        assert icon.getpixel((22, 4)) == (43, 39, 38, 179)
        assert icon.getpixel((22, 10)) == (226, 220, 201, 252)


ASSETS = ROOT / "android/emblem"
IOS_LAUNCHER = ROOT / "ios/launcher"


class TestEmblemElsewhere:
    """The emblem replaces Bunker's other marks.

    Android's notification and shortcut icons, iOS's quick action and the web builder's tab icon.
    """

    def test_files_match_the_generator(self):
        with tempfile.TemporaryDirectory() as tmp:
            bunker_icon.write_assets(Path(tmp))
            for name, made in bunker_icon.asset_files(Path(tmp)).items():
                assert same_png_pixels(made.read_bytes(), bunker_icon.asset_files(ROOT)[name].read_bytes()), name

    def test_notification_icon_is_white_on_transparent(self):
        icon = Image.open(ASSETS / "bunker-emblem-notification.png").convert("RGBA")
        assert icon.size == (96, 96)
        colours = {px[:3] for px in icon.getdata() if px[3] > 0}
        assert colours == {(255, 255, 255)}

    def test_shortcut_icon_has_the_plate_on_paper(self):
        icon = Image.open(ASSETS / "bunker-emblem-shortcut.png").convert("RGBA")
        assert icon.size == (192, 192)
        assert icon.getpixel((4, 4)) == (211, 206, 184, 255)  # the launcher's paper, edge to edge (adaptive icon)

    @pytest.mark.parametrize(("scale", "side"), [pytest.param(2, 70, id="2x"), pytest.param(3, 105, id="3x")])
    def test_ios_quick_action_template_at_2x_and_3x(self, scale, side):
        icon = Image.open(IOS_LAUNCHER / f"BunkerEmblem@{scale}x.png").convert("RGBA")
        assert icon.size == (side, side)
        assert icon.getpixel((0, 0))[3] == 0

    def test_the_apps_use_them(self):
        java = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/Look.java").read_text()
        assert "bunker-emblem-notification.png" in java
        assert "bunker-emblem-shortcut.png" in java
        assert "Look.emblem(this)" in (ROOT / "android/app/src/main/java/org/veritr1x/bunker/ServerService.java").read_text()
        assert "Look.shortcutEmblem(this)" in (ROOT / "android/app/src/main/java/org/veritr1x/bunker/MainActivity.java").read_text()
        launcher = (IOS_LAUNCHER / "LunarLauncher.m").read_text()
        assert 'iconWithTemplateImageName:@"BunkerEmblem"' in launcher
        assert "slider.horizontal.3" not in launcher
        assert "BunkerEmblem@" in (ROOT / "ios/tools/build_framework.sh").read_text()
        assert "BunkerEmblem@" in (ROOT / "ios/tools/package_ipa.py").read_text()

    def test_web_builder_tab_icon(self):
        page = (ROOT / "web/index.html").read_text()
        icon = re.search(r'<link rel="icon" href="data:image/png;base64,([^"\s]+)">', page)
        assert icon is not None
        assert same_png_pixels(base64.b64decode(bunker_icon.favicon_data_uri().split(",", 1)[1]), base64.b64decode(icon.group(1)))


@pytest.mark.skipif(not (shutil.which("cc")), reason="needs a C compiler")
class TestRules:
    """Each case runs the C functions through a small driver."""

    def run_c(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "main.c"
            main.write_text('#include <stdio.h>\n#include "bunker_button_layout.h"\nint main(void) {\n' + body + "\nreturn 0; }\n")
            exe = Path(tmp) / "rules"
            cc = shutil.which("cc") or "cc"
            subprocess.run(  # noqa: S603 - fixed test command
                [cc, "-std=c11", "-Wall", "-Werror", "-I", str(LAYOUT.parent), "-o", str(exe), str(main), str(LAYOUT)], check=True
            )
            return subprocess.run(  # noqa: S603 - fixed test command
                [str(exe)], check=True, capture_output=True, text=True
            ).stdout.split()

    def gap(self, available, width, buttons, gap, min_gap):
        return float(
            self.run_c(f'printf("%f", bunker_row_gap({float(available)}f, {float(width)}f, {buttons}, {float(gap)}f, {float(min_gap)}f));')[
                0
            ]
        )

    def test_gap_unchanged_when_it_fits(self):
        assert self.gap(800, 90, 8, 10, 2) == 10

    def test_gap_tightens_to_fit(self):
        assert self.gap(760, 90, 8, 10, 2) == pytest.approx((760 - 8 * 90) / 7, rel=0, abs=5e-5)

    def test_gap_never_below_minimum(self):
        assert self.gap(700, 90, 8, 10, 2) == 2

    def test_one_button_keeps_its_gap(self):
        assert self.gap(50, 90, 1, 10, 2) == 10

    def keep(self, own_gap, own_buttons, button, min_gap=0):
        return float(
            self.run_c(f'printf("%f", bunker_row_gap_keep({float(own_gap)}f, {own_buttons}, {float(button)}f, {float(min_gap)}f));')[0]
        )

    def test_keep_holds_the_rows_width(self):
        # 7 buttons 30 wide, 10 apart (270): 8 buttons in the same 270.
        gap = self.keep(10, 7, 30)
        assert 8 * 30 + 7 * gap == pytest.approx(7 * 30 + 6 * 10, rel=0, abs=5e-4)

    def test_keep_never_widens_or_goes_below_the_minimum(self):
        assert self.keep(10, 7, 0) <= 10
        assert self.keep(10, 3, 90, 0) == 0
        assert self.keep(10, 3, 90, -4) == (-4)
        assert self.keep(10, 0, 90) == 10

    def test_keep_depends_on_nothing_but_the_row(self):
        # The same row gives the same gap every time it is asked: no back and forth.
        assert self.keep(10, 8, 88) == self.keep(10, 8, 88)

    def test_tap_gate(self):
        out = self.run_c('for (int a = 0; a < 2; a++) for (int b = 0; b < 2; b++) printf("%d ", bunker_tap_allowed(a, b));')
        assert out == ["0", "0", "0", "1"]
