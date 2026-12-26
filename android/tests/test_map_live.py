"""The player's place the game's process writes for the second screen's map.

The line of JSON and the facing are worked out from how the character moved (map_live_format.c). Needs a host C compiler (cc).
"""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CPP = ROOT / "native"
SOURCE = CPP / "ui/map_live_format.c"


def run(body):
    with tempfile.TemporaryDirectory() as tmp:
        main = Path(tmp) / "main.c"
        main.write_text(
            '#include <stdio.h>\n#include <string.h>\n#include <math.h>\n#include "ui/map_live_format.h"\nint main(void) {\n'
            + body
            + "\nreturn 0; }\n"
        )
        exe = Path(tmp) / "live"
        subprocess.run(  # noqa: S603  # fixed test command
            [  # noqa: S607  # PATH tool
                "cc",
                "-std=c11",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-I",
                str(CPP),
                "-o",
                str(exe),
                str(main),
                str(SOURCE),
                "-lm",
            ],
            check=True,
        )
        return subprocess.run([str(exe)], check=True, capture_output=True).stdout.decode("utf-8")  # noqa: S603  # fixed test command


def walked(*places):
    """The line written after the character was seen at each place in turn."""
    steps = "".join(f"map_live_step(&s, (float){float(x)!r}, (float){float(y)!r}, (float){float(z)!r});\n" for x, y, z in places)
    out = run(
        "MapLive s; memset(&s, 0, sizeof s);\n"
        + steps
        + 's.t = 1796218061416LL; char b[MAP_LIVE_JSON]; int n = map_live_format(&s, b, sizeof b); printf("%d\\n%s", n, b);'
    )
    length, line = out.split("\n", 1)
    assert int(length) == len(line.encode()), out
    assert "\n" not in line
    return json.loads(line)


@pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
class TestFormat:
    def test_a_place_before_any_step(self):
        assert walked((-42.5, -5.0, 106.0)) == {"t": 1796218061416, "x": -42.5, "y": -5.0, "z": 106.0, "yaw": None}

    def test_walking_north_faces_north(self):
        assert walked((0, 0, 0), (0, 0, 1))["yaw"] == 0.0

    def test_walking_east_south_and_west(self):
        assert walked((0, 0, 0), (1, 0, 0))["yaw"] == 90.0
        assert walked((0, 0, 0), (0, 0, -1))["yaw"] == 180.0
        assert walked((0, 0, 0), (-1, 0, 0))["yaw"] == 270.0

    def test_standing_still_keeps_the_facing(self):
        assert walked((0, 0, 0), (1, 0, 0), (1, 0, 0), (1.01, 0, 0.01))["yaw"] == 90.0

    def test_small_steps_add_up(self):
        # Slower than the least step in one reading: the facing comes once the character is far enough from where
        # it last turned.
        assert walked((0, 0, 0), (0, 0, 0.03))["yaw"] is None
        assert walked((0, 0, 0), (0, 0, 0.03), (0, 0, 0.06), (0, 0, 0.09), (0, 0, 0.12))["yaw"] == 0.0

    def test_going_up_or_down_is_no_facing(self):
        assert walked((0, 0, 0), (0, 5, 0))["yaw"] is None

    def test_a_jump_to_another_place_forgets_the_facing(self):
        got = walked((0, 0, 0), (1, 0, 0), (300, 0, 40))
        assert (got["x"], got["yaw"]) == (300.0, None)

    def test_a_place_that_is_no_number_is_not_written(self):
        out = run(
            "MapLive s; memset(&s, 0, sizeof s); map_live_step(&s, NAN, 0, 0); char b[MAP_LIVE_JSON]; "
            'printf("%d", map_live_format(&s, b, sizeof b));'
        )
        assert out == "-1"
        out = run(
            "MapLive s; memset(&s, 0, sizeof s); map_live_step(&s, 0, 0, INFINITY); char b[MAP_LIVE_JSON]; "
            'printf("%d", map_live_format(&s, b, sizeof b));'
        )
        assert out == "-1"

    def test_nothing_seen_yet_is_not_written(self):
        out = run('MapLive s; memset(&s, 0, sizeof s); char b[MAP_LIVE_JSON]; printf("%d", map_live_format(&s, b, sizeof b));')
        assert out == "-1"

    def test_a_buffer_too_small(self):
        out = run(
            "MapLive s; memset(&s, 0, sizeof s); map_live_step(&s, 1, 2, 3); char b[16]; memset(b, 0x55, sizeof b);"
            'int n = map_live_format(&s, b, 8); printf("%d %d", n, b[8] == 0x55);'
        )
        assert out == "-1 1"


class TestWiring:
    """How the reader is built into the game's process and fed."""

    def test_built_into_the_games_library(self):
        line = next(entry for entry in (ROOT / "android/tools/build_native.sh").read_text().splitlines() if "libbunkerdisplay.so" in entry)
        assert "native/ui/map_live.c" in line
        assert "native/ui/map_live_format.c" in line

    def test_read_once_a_frame_on_unitys_thread(self):
        frame = (CPP / "audio_resume.c").read_text().split("static void frame(const void *method) {", 1)[1].split("\n}\n", 1)[0]
        assert "map_live_tick();" in frame
        assert frame.index("map_live_tick();") < frame.index("frame_original(method);")

    def test_started_with_the_other_readers(self):
        patch = (CPP / "display_patch.c").read_text()
        assert "map_live_init(game_symbol, bunker_log)" in patch
        assert "Java_org_veritr1x_bunker_DisplayPatch_mapLivePaths" in patch

    def test_writes_beside_the_saves_only_while_the_second_screen_is_open(self):
        java = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/DisplayPatch.java").read_text()
        assert (
            'mapLivePaths(new File(context.getFilesDir(), "saves/second.on").getPath(), '
            'new File(context.getFilesDir(), "saves/map.now").getPath());' in java
        )
        assert "private static native void mapLivePaths(String marker, String target);" in java
        assert java.index("mapLivePaths(new File") < java.index("result = apply(")

    def test_reads_the_games_fields_by_name(self):
        # No fixed offsets into the game's objects: the field is looked up, so another build of the game either
        # has it or the reader says so and writes nothing.
        reader = (CPP / "ui/map_live.c").read_text()
        assert "class_get_field_from_name(" in reader
        assert '"_previousPosition"' in reader
        assert '"GetUserActorManpokei"' in reader

    def test_in_the_suite(self):
        suite = (ROOT / "scripts/unit_tests.py").read_text()
        assert '"test_map_live"' in suite
