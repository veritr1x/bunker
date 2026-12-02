#!/usr/bin/env python3
"""The player's place the game's process writes for the second screen's map: the line of JSON and the facing
worked out from how the character moved (map_live_format.c). Needs a host C compiler (cc)."""
import json
from pathlib import Path
import shutil, subprocess, tempfile, unittest

root = Path(__file__).resolve().parents[2]
CPP = root / "android/app/src/main/cpp"
SOURCE = CPP / "map_live_format.c"


def run(body):
    with tempfile.TemporaryDirectory() as tmp:
        main = Path(tmp) / "main.c"
        main.write_text('#include <stdio.h>\n#include <string.h>\n#include <math.h>\n#include "map_live_format.h"\nint main(void) {\n' + body + "\nreturn 0; }\n")
        exe = Path(tmp) / "live"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(CPP), "-o", str(exe), str(main), str(SOURCE), "-lm"], check=True)
        return subprocess.run([str(exe)], check=True, capture_output=True).stdout.decode("utf-8")


def walked(*places):
    """The line written after the character was seen at each place in turn."""
    steps = "".join(f"map_live_step(&s, (float){float(x)!r}, (float){float(y)!r}, (float){float(z)!r});\n" for x, y, z in places)
    out = run("MapLive s; memset(&s, 0, sizeof s);\n" + steps
              + 's.t = 1796218061416LL; char b[MAP_LIVE_JSON]; int n = map_live_format(&s, b, sizeof b); printf("%d\\n%s", n, b);')
    length, line = out.split("\n", 1)
    assert int(length) == len(line.encode()), out
    assert "\n" not in line
    return json.loads(line)


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Format(unittest.TestCase):
    def test_a_place_before_any_step(self):
        self.assertEqual(walked((-42.5, -5.0, 106.0)), {"t": 1796218061416, "x": -42.5, "y": -5.0, "z": 106.0, "yaw": None})

    def test_walking_north_faces_north(self):
        self.assertEqual(walked((0, 0, 0), (0, 0, 1))["yaw"], 0.0)

    def test_walking_east_south_and_west(self):
        self.assertEqual(walked((0, 0, 0), (1, 0, 0))["yaw"], 90.0)
        self.assertEqual(walked((0, 0, 0), (0, 0, -1))["yaw"], 180.0)
        self.assertEqual(walked((0, 0, 0), (-1, 0, 0))["yaw"], 270.0)

    def test_standing_still_keeps_the_facing(self):
        self.assertEqual(walked((0, 0, 0), (1, 0, 0), (1, 0, 0), (1.01, 0, 0.01))["yaw"], 90.0)

    def test_small_steps_add_up(self):
        # Slower than the least step in one reading: the facing comes once the character is far enough from where
        # it last turned.
        self.assertIsNone(walked((0, 0, 0), (0, 0, 0.03))["yaw"])
        self.assertEqual(walked((0, 0, 0), (0, 0, 0.03), (0, 0, 0.06), (0, 0, 0.09), (0, 0, 0.12))["yaw"], 0.0)

    def test_going_up_or_down_is_no_facing(self):
        self.assertIsNone(walked((0, 0, 0), (0, 5, 0))["yaw"])

    def test_a_jump_to_another_place_forgets_the_facing(self):
        got = walked((0, 0, 0), (1, 0, 0), (300, 0, 40))
        self.assertEqual((got["x"], got["yaw"]), (300.0, None))

    def test_a_place_that_is_no_number_is_not_written(self):
        out = run('MapLive s; memset(&s, 0, sizeof s); map_live_step(&s, NAN, 0, 0); char b[MAP_LIVE_JSON]; printf("%d", map_live_format(&s, b, sizeof b));')
        self.assertEqual(out, "-1")
        out = run('MapLive s; memset(&s, 0, sizeof s); map_live_step(&s, 0, 0, INFINITY); char b[MAP_LIVE_JSON]; printf("%d", map_live_format(&s, b, sizeof b));')
        self.assertEqual(out, "-1")

    def test_nothing_seen_yet_is_not_written(self):
        out = run('MapLive s; memset(&s, 0, sizeof s); char b[MAP_LIVE_JSON]; printf("%d", map_live_format(&s, b, sizeof b));')
        self.assertEqual(out, "-1")

    def test_a_buffer_too_small(self):
        out = run('MapLive s; memset(&s, 0, sizeof s); map_live_step(&s, 1, 2, 3); char b[16]; memset(b, 0x55, sizeof b);'
                  'int n = map_live_format(&s, b, 8); printf("%d %d", n, b[8] == 0x55);')
        self.assertEqual(out, "-1 1")


class Wiring(unittest.TestCase):
    """How the reader is built into the game's process and fed."""

    def test_built_into_the_games_library(self):
        line = next(l for l in (root / "android/tools/build_native.sh").read_text().splitlines() if "libbunkerdisplay.so" in l)
        self.assertIn("cpp/map_live.c", line)
        self.assertIn("cpp/map_live_format.c", line)

    def test_read_once_a_frame_on_unitys_thread(self):
        frame = (CPP / "audio_resume.c").read_text().split("static void frame(const void *method) {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("map_live_tick();", frame)
        self.assertLess(frame.index("map_live_tick();"), frame.index("frame_original(method);"))

    def test_started_with_the_other_readers(self):
        patch = (CPP / "display_patch.c").read_text()
        self.assertIn("map_live_init(game_symbol, bunker_log)", patch)
        self.assertIn("Java_org_veritr1x_bunker_DisplayPatch_mapLivePaths", patch)

    def test_writes_beside_the_saves_only_while_the_second_screen_is_open(self):
        java = (root / "android/app/src/main/java/org/veritr1x/bunker/DisplayPatch.java").read_text()
        self.assertIn('mapLivePaths(new File(context.getFilesDir(), "saves/second.on").getPath(), new File(context.getFilesDir(), "saves/map.now").getPath());', java)
        self.assertIn("private static native void mapLivePaths(String marker, String target);", java)
        self.assertLess(java.index("mapLivePaths(new File"), java.index("result = apply("))

    def test_reads_the_games_fields_by_name(self):
        # No fixed offsets into the game's objects: the field is looked up, so another build of the game either
        # has it or the reader says so and writes nothing.
        reader = (CPP / "map_live.c").read_text()
        self.assertIn('class_get_field_from_name(', reader)
        self.assertIn('"_previousPosition"', reader)
        self.assertIn('"GetUserActorManpokei"', reader)

    def test_in_the_suite(self):
        self.assertIn(" test_map_live ", (root / "scripts/unit_tests.sh").read_text())


if __name__ == "__main__":
    unittest.main()
