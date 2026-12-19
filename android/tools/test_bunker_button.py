#!/usr/bin/env python3
"""The in-game Bunker button: its icon (bunker_icon.py) and its row and tap
rules (bunker_button_layout.c). The icon tests need Pillow; the C tests a host
C compiler (cc)."""
from pathlib import Path
import base64, io, re, shutil, subprocess, sys, tempfile, unittest

root = Path(__file__).resolve().parents[2]
HEADER = root / "android/app/src/main/cpp/bunker_icon.h"
LAYOUT = root / "android/app/src/main/cpp/bunker_button_layout.c"
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from PIL import Image
except ImportError:
    Image = None


def header_png(text):
    data = re.search(r"kBunkerIconPng\[\] = \{(.*?)\};", text, re.S).group(1)
    return bytes(int(x) for x in data.split(","))


def same_png_pixels(actual, expected):
    # PNG compression differs between platforms even with the same Pillow
    # version. The generated mark must match in dimensions and every pixel.
    with Image.open(io.BytesIO(actual)) as a, Image.open(io.BytesIO(expected)) as b:
        return a.size == b.size and a.convert("RGBA").tobytes() == b.convert("RGBA").tobytes()


@unittest.skipUnless(Image, "needs Pillow")
class Icon(unittest.TestCase):
    def test_icon_header_matches_the_generator(self):
        import bunker_icon
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "bunker_icon.h"
            bunker_icon.write_header(out)
            expected = HEADER.read_text()
            self.assertTrue(same_png_pixels(header_png(out.read_text()), header_png(expected)))
            declared = int(re.search(r"kBunkerIconPngSize = (\d+)", expected).group(1))
            self.assertEqual(declared, len(header_png(expected)))

    def test_in_game_icon_matches_its_native_header_slot(self):
        icon = Image.open(io.BytesIO(header_png(HEADER.read_text())))
        self.assertEqual((icon.size, icon.mode), ((45, 45), "RGBA"))
        self.assertEqual(icon.getpixel((0, 0))[3], 0)  # outside the plate
        self.assertEqual(icon.getpixel((22, 4)), (43, 39, 38, 179))
        self.assertEqual(icon.getpixel((22, 10)), (226, 220, 201, 252))


ASSETS = root / "android/emblem"
IOS_LAUNCHER = root / "ios/launcher"


@unittest.skipUnless(Image, "needs Pillow")
class EmblemElsewhere(unittest.TestCase):
    """The emblem replaces Bunker's other marks: Android's notification and
    shortcut icons, iOS's quick action and the web builder's tab icon."""
    def test_files_match_the_generator(self):
        import bunker_icon
        with tempfile.TemporaryDirectory() as tmp:
            bunker_icon.write_assets(Path(tmp))
            for name, made in bunker_icon.asset_files(Path(tmp)).items():
                self.assertTrue(same_png_pixels(made.read_bytes(), bunker_icon.asset_files(root)[name].read_bytes()), name)

    def test_notification_icon_is_white_on_transparent(self):
        icon = Image.open(ASSETS / "bunker-emblem-notification.png").convert("RGBA")
        self.assertEqual(icon.size, (96, 96))
        colours = {px[:3] for px in icon.getdata() if px[3] > 0}
        self.assertEqual(colours, {(255, 255, 255)})

    def test_shortcut_icon_has_the_plate_on_paper(self):
        icon = Image.open(ASSETS / "bunker-emblem-shortcut.png").convert("RGBA")
        self.assertEqual(icon.size, (192, 192))
        self.assertEqual(icon.getpixel((4, 4)), (211, 206, 184, 255))  # the launcher's paper, edge to edge (adaptive icon)

    def test_ios_quick_action_template_at_2x_and_3x(self):
        for scale, side in ((2, 70), (3, 105)):
            icon = Image.open(IOS_LAUNCHER / f"BunkerEmblem@{scale}x.png").convert("RGBA")
            self.assertEqual(icon.size, (side, side))
            self.assertEqual(icon.getpixel((0, 0))[3], 0)

    def test_the_apps_use_them(self):
        java = (root / "android/app/src/main/java/org/veritr1x/bunker/Look.java").read_text()
        self.assertIn("bunker-emblem-notification.png", java)
        self.assertIn("bunker-emblem-shortcut.png", java)
        self.assertIn("Look.emblem(this)", (root / "android/app/src/main/java/org/veritr1x/bunker/ServerService.java").read_text())
        self.assertIn("Look.shortcutEmblem(this)", (root / "android/app/src/main/java/org/veritr1x/bunker/MainActivity.java").read_text())
        launcher = (IOS_LAUNCHER / "LunarLauncher.m").read_text()
        self.assertIn('iconWithTemplateImageName:@"BunkerEmblem"', launcher)
        self.assertNotIn("slider.horizontal.3", launcher)
        self.assertIn("BunkerEmblem@", (root / "ios/tools/build_framework.sh").read_text())
        self.assertIn("BunkerEmblem@", (root / "ios/tools/package_ipa.py").read_text())

    def test_web_builder_tab_icon(self):
        import bunker_icon
        page = (root / "web/index.html").read_text()
        icon = re.search(r'<link rel="icon" href="data:image/png;base64,([^"\s]+)">', page)
        self.assertIsNotNone(icon)
        self.assertTrue(same_png_pixels(base64.b64decode(bunker_icon.favicon_data_uri().split(",", 1)[1]),
                                        base64.b64decode(icon.group(1))))


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Rules(unittest.TestCase):
    """Each case runs the C functions through a small driver."""
    def run_c(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "main.c"
            main.write_text('#include <stdio.h>\n#include "bunker_button_layout.h"\nint main(void) {\n' + body + "\nreturn 0; }\n")
            exe = Path(tmp) / "rules"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-I", str(LAYOUT.parent), "-o", str(exe), str(main), str(LAYOUT)], check=True)
            return subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.split()

    def gap(self, available, width, buttons, gap, min_gap):
        return float(self.run_c(f'printf("%f", bunker_row_gap({float(available)}f, {float(width)}f, {buttons}, {float(gap)}f, {float(min_gap)}f));')[0])

    def test_gap_unchanged_when_it_fits(self):
        self.assertEqual(self.gap(800, 90, 8, 10, 2), 10)

    def test_gap_tightens_to_fit(self):
        self.assertAlmostEqual(self.gap(760, 90, 8, 10, 2), (760 - 8 * 90) / 7, places=4)

    def test_gap_never_below_minimum(self):
        self.assertEqual(self.gap(700, 90, 8, 10, 2), 2)

    def test_one_button_keeps_its_gap(self):
        self.assertEqual(self.gap(50, 90, 1, 10, 2), 10)

    def settle(self, gap, fits, last_gap, last_fits, have_last, full=10, min_gap=0):
        return float(self.run_c(f'printf("%f", bunker_row_gap_settle({float(gap)}f, {float(fits)}f, {float(last_gap)}f, '
                                f'{float(last_fits)}f, {have_last}, {float(full)}f, {float(min_gap)}f));')[0])

    def test_settle_first_try_follows_the_fit(self):
        self.assertAlmostEqual(self.settle(3.4, 4.0, 0, 0, 0), 4.0, places=4)
        self.assertEqual(self.settle(8, 12, 0, 0, 0), 10)  # never wider than the row's own gap
        self.assertEqual(self.settle(3, -1, 0, 0, 0), 0)

    def test_settle_fixed_room_goes_to_the_fit(self):
        # Counters that stay put: the gap that fits does not follow the gap.
        self.assertAlmostEqual(self.settle(4.0, 6.0, 3.4, 6.0, 1), 6.0, places=4)

    def test_settle_room_that_moves_with_the_row_goes_to_the_full_gap(self):
        # The creep seen in the game: each widening made the same room again (3.4 -> 4.0 -> 4.6 ...).
        self.assertEqual(self.settle(4.0, 4.6, 3.4, 4.0, 1), 10)
        self.assertEqual(self.settle(4.0, 3.4, 4.6, 4.0, 1), 10)  # and when narrowing gains nothing

    def test_settle_partly_moving_room(self):
        # The room follows half the widening: fits(g) = 2 + g/2 settles at g = 4.
        self.assertAlmostEqual(self.settle(3.0, 3.5, 2.0, 3.0, 1), 4.0, places=4)

    def test_tap_gate(self):
        out = self.run_c('for (int a = 0; a < 2; a++) for (int b = 0; b < 2; b++) printf("%d ", bunker_tap_allowed(a, b));')
        self.assertEqual(out, ["0", "0", "0", "1"])


if __name__ == "__main__":
    unittest.main()
