#!/usr/bin/env python3
"""Summons banner drags on touch screens, independent of the Unity runtime."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

CPP = Path(__file__).resolve().parents[1] / "app/src/main/cpp"


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class SummonScroll(unittest.TestCase):
    def check(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "drag.c"
            main.write_text('#include "summon_scroll.h"\n#include <assert.h>\n'
                            'int main(void) { SummonDrag drag = {0};\n' + body + '\n}\n')
            exe = Path(tmp) / "drag"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", CPP, main,
                            "-lm", "-o", exe], check=True)
            subprocess.run([exe], check=True)

    def test_stationary_finger_does_not_repeat_the_last_step(self):
        self.check("""
            int rates[] = {30, 60, 90, 120, 144, 240};
            for (int i = 0; i < 6; ++i) {
                drag = (SummonDrag){0};
                float dt = 1.f / rates[i], speed = 72.f / dt;
                float y = 193 * 126;
                for (int frame = 0; frame < rates[i] * 5; ++frame) {
                    assert(!summon_drag_ended(&drag, 1));
                    y += dt * summon_drag_speed(&drag, 72, speed, dt, y, 126, 519);
                }
                assert(y == 193 * 126 + 72);
                // Equal speed on a new sample must still move. Then turn around.
                assert(summon_drag_speed(&drag, 144, speed, dt, y, 126, 519) == speed);
                assert(summon_drag_speed(&drag, 72, -speed, dt, y, 126, 519) == -speed);
            }
        """)

    def test_first_last_and_short_lists(self):
        self.check("""
            float end = 518 * 126;
            assert(summon_drag_speed(&drag, 1, -4000, .02f, 0, 126, 519) == 0);
            assert(summon_drag_speed(&drag, 2, 4000, .02f, end, 126, 519) == 0);
            assert(summon_drag_speed(&drag, 3, 4000, .02f, end - 10, 126, 519) == 500);
            assert(summon_drag_speed(&drag, 4, -4000, .02f, 10, 126, 519) == -500);
            assert(summon_drag_speed(&drag, 5, 4000, .02f, 0, 126, 1) == 0);
            assert(summon_drag_speed(&drag, 6, 4000, .02f, 0, 126, 0) == 0);
            assert(summon_drag_speed(&drag, 7, -4000, .02f, 126, 126, 2) == -4000);
        """)

    def test_lost_release_settles_after_two_frames_without_input(self):
        self.check("""
            assert(!summon_drag_ended(&drag, 1));
            assert(!summon_drag_ended(&drag, 0));
            assert(summon_drag_speed(&drag, 10, 4000, .02f, 126, 126, 519) == 0);
            assert(!summon_drag_ended(&drag, 1));
            assert(summon_drag_speed(&drag, 11, 200, .02f, 126, 126, 519) == 200);
            assert(!summon_drag_ended(&drag, 0));
            assert(summon_drag_ended(&drag, 0));
        """)

    def test_invalid_speed_or_timing_cannot_move_a_banner(self):
        self.check("""
            assert(summon_drag_speed(&drag, 1, INFINITY, .02f, 126, 126, 519) == 0);
            assert(summon_drag_speed(&drag, 2, NAN, .02f, 126, 126, 519) == 0);
            assert(summon_drag_speed(&drag, 3, 7000, 0, 126, 126, 519) == 0);
            assert(summon_drag_speed(&drag, 4, 7000, NAN, 126, 126, 519) == 0);
        """)


if __name__ == "__main__":
    unittest.main()
