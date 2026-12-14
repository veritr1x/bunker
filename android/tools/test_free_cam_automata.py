#!/usr/bin/env python3
"""Free camera, AUTOMATA follow mode (free_cam_automata.h): stick response, frame-rate independence, the turn
behind a run, the recenter, walls and the floor. Needs a host C compiler (cc)."""
from pathlib import Path
import shutil, subprocess, tempfile, unittest

root = Path(__file__).resolve().parents[2]
HEADER = root / "android/app/src/main/cpp/free_cam_automata.h"

# A test world: one wall (seen from its free side, n.p > d) and a floor, and helpers that drive the camera.
PRELUDE = r"""
#include <stdio.h>
#include "free_cam_automata.h"
typedef struct { int wall, floor; float n[3], d; } World;
static void keep(float *best, float *normal, float t, float x, float y, float z) {
    if (t >= 0 && (*best < 0 || t < *best)) { *best = t; normal[0] = x; normal[1] = y; normal[2] = z; }
}
static float cast(void *context, int kind, const float from[3], const float dir[3], float length, float normal[3]) {
    (void)kind;
    World *w = context; float best = -1;
    if (w->floor && dir[1] < 0) keep(&best, normal, from[1] / -dir[1], 0, 1, 0);
    if (w->wall) {
        float d0 = w->n[0] * from[0] + w->n[1] * from[1] + w->n[2] * from[2] - w->d;
        float nd = w->n[0] * dir[0] + w->n[1] * dir[1] + w->n[2] * dir[2];
        if (d0 >= 0 && nd < 0) keep(&best, normal, d0 / -nd, w->n[0], w->n[1], w->n[2]);
    }
    return best > length ? -1 : best;
}
static const float ORIGIN[3] = {0, 0, 0};
static AcParams p;
static AcState s;
static void start(float yaw, float pitch, float arm) {
    ac_defaults(&p);
    float look[3] = {0, p.pivot, 0}, d[3], camera[3];
    ac_vec(yaw, pitch, d);
    for (int i = 0; i < 3; i++) camera[i] = look[i] + d[i] * arm;
    ac_begin(&p, &s, look, camera);
}
/* The right stick at (x, y) for `held` seconds, then released for `rest`, at frames of dt; open ground. */
static void hold(float x, float y, float held, float rest, float dt) {
    start(0, -4, 3.8f);
    int n_held = (int)lroundf(held / dt), n = (int)lroundf((held + rest) / dt);
    for (int i = 0; i < n; i++) {
        if (i < n_held) ac_stick(&p, &s, x, y);
        ac_step(&p, &s, dt, ORIGIN, 0, 0, 0, NULL, NULL);
    }
}
/* Runs at v m/s, `angle` degrees off the view, for `seconds`, pushing the stick that way. */
static void run_at(float v, float angle, float seconds, float dt) {
    start(0, -4, 3.8f);
    float her[3] = {0, 0, 0};
    for (int i = 0; i < (int)lroundf(seconds / dt); i++) {
        float h = (s.yaw_cmd + angle) / 57.29578f;
        her[0] += v * sinf(h) * dt; her[2] += v * cosf(h) * dt;
        ac_step(&p, &s, dt, her, s.yaw_cmd + angle, sinf(angle / 57.29578f), cosf(angle / 57.29578f), NULL, NULL);
    }
}
"""


def numbers(body):
    """Compiles body into main() after PRELUDE and returns the numbers it prints."""
    with tempfile.TemporaryDirectory() as tmp:
        main = Path(tmp) / "main.c"
        main.write_text("#include <math.h>\n" + PRELUDE + "int main(void) {\n" + body + "\nreturn 0; }\n")
        exe = Path(tmp) / "automata"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-Wno-unused-function", "-I", str(HEADER.parent), "-o", str(exe), str(main), "-lm"], check=True)
        out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout
        return [float(x) for x in out.split()]


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Stick(unittest.TestCase):
    def test_dead_zone_then_linear(self):
        rates = numbers('ac_defaults(&p); printf("%f %f %f %f", ac_stick_rate(&p, .2f), ac_stick_rate(&p, -.15f), '
                        'ac_stick_rate(&p, 1), ac_stick_rate(&p, -.5f));')
        self.assertEqual(rates[:2], [0, 0])
        self.assertAlmostEqual(rates[2], 123, places=2)
        self.assertAlmostEqual(rates[3], -46.125, places=2)

    def test_same_turn_at_any_frame_rate(self):
        for rest in (3.0, 0.5):
            out = numbers("".join('hold(1, 0, 3, %s, 1 / %s.0f); printf("%%f %%f ", s.yaw, s.arm);' % (rest, fps)
                                  for fps in (30, 60, 144, 240)))
            yaws, arms = out[0::2], out[1::2]
            for yaw, arm in zip(yaws, arms):
                self.assertAlmostEqual(yaw, yaws[1], delta=0.5)
                self.assertAlmostEqual(arm, arms[1], delta=0.03)

    def test_steady_turn_shortens_the_arm(self):
        yaw_cmd, arm = numbers('hold(1, 0, 4, 0, 1 / 60.0f); printf("%f %f", s.yaw_cmd, s.arm);')
        self.assertAlmostEqual(yaw_cmd, 492, delta=0.05)
        self.assertAlmostEqual(arm, 2.51, delta=0.02)

    def test_pitch_stops_at_72_and_up_looks_up(self):
        up, down, shown = numbers('hold(0, 1, 6, 1, 1 / 120.0f); printf("%f ", s.pitch_cmd); '
                                  'hold(0, -1, 6, 1, 1 / 120.0f); printf("%f %f", s.pitch_cmd, s.pitch);')
        self.assertAlmostEqual(up, 72, delta=0.01)
        self.assertAlmostEqual(down, -72, delta=0.01)
        self.assertAlmostEqual(shown, -72, delta=0.1)


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Run(unittest.TestCase):
    def test_turns_behind_a_sideways_run(self):
        running, before, arm, after = numbers(
            'run_at(3.73f, 90, 6, 1 / 60.0f); printf("%d %f %f ", s.running, s.yaw_cmd, s.arm); '
            'run_at(3.73f, 90, 7, 1 / 60.0f); printf("%f", s.yaw_cmd);')
        self.assertEqual(running, 1)
        self.assertAlmostEqual(after - before, 30, delta=0.3)  # 30 degrees a second
        self.assertTrue(4.3 < arm < 4.85)

    def test_trails_a_straight_run_at_any_frame_rate(self):
        at60, arm60, at144, arm144 = numbers('run_at(3.73f, 0, 8, 1 / 60.0f); printf("%f %f ", s.look[2], s.arm); '
                                             'run_at(3.73f, 0, 8, 1 / 144.0f); printf("%f %f", s.look[2], s.arm);')
        self.assertAlmostEqual(3.73 * 8 - at60, 0.877 / 0.123 * 3.73 / 60, delta=0.02)
        self.assertAlmostEqual(at144, at60, delta=0.02)
        self.assertAlmostEqual(arm144, arm60, delta=0.02)

    def test_a_walk_does_not_turn_it(self):
        yaw_cmd, running = numbers('run_at(1, 90, 4, 1 / 60.0f); printf("%f %d", s.yaw_cmd, s.running);')
        self.assertAlmostEqual(yaw_cmd, 0, delta=1e-3)
        self.assertEqual(running, 0)


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Recenter(unittest.TestCase):
    def test_waits_then_swings_behind_and_levels(self):
        out = numbers(
            'start(10, -40, 3.8f); ac_reset(&p, &s, 100); float dt = 1 / 60.0f;'
            'for (int i = 0; i < 9; i++) ac_step(&p, &s, dt, ORIGIN, 0, 0, 0, NULL, NULL);'
            'printf("%f %f ", s.yaw_cmd, s.pitch_cmd);'
            'for (int i = 0; i < 16; i++) { ac_stick(&p, &s, 1, 1); ac_step(&p, &s, dt, ORIGIN, 0, 0, 0, NULL, NULL); }'
            'printf("%d %f %f ", s.rs, s.yaw_cmd, s.pitch_cmd);'
            'for (int i = 0; i < 60; i++) ac_step(&p, &s, dt, ORIGIN, 0, 0, 0, NULL, NULL);'
            'printf("%f %f", s.yaw, s.pitch);')
        self.assertAlmostEqual(out[0], 10, delta=0.01)   # nothing yet in the first ten ticks
        self.assertAlmostEqual(out[1], -40, delta=0.01)
        self.assertEqual(out[2], 0)                       # done, the stick ignored meanwhile
        self.assertAlmostEqual(out[3], 100, delta=0.01)
        self.assertAlmostEqual(out[4], 0, delta=0.01)
        self.assertAlmostEqual(out[5], 100, delta=1)      # the shown camera follows
        self.assertAlmostEqual(out[6], 0, delta=1)

    def test_second_press_cancels(self):
        state, = numbers('start(0, 0, 3.8f); ac_reset(&p, &s, 0); ac_step(&p, &s, 1 / 60.0f, ORIGIN, 0, 0, 0, NULL, NULL); '
                         'ac_reset(&p, &s, 0); printf("%d", s.rs);')
        self.assertEqual(state, 0)


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Walls(unittest.TestCase):
    def test_stops_in_front_of_a_wall_and_eases_back_out(self):
        near, later = numbers(
            'static World w = {1, 0, {0, 0, 1}, -1.5f}; start(0, 0, 3.8f); float dt = 1 / 60.0f;'
            'for (int i = 0; i < 180; i++) ac_step(&p, &s, dt, ORIGIN, 0, 0, 0, cast, &w);'
            'printf("%f ", s.arm); w.wall = 0;'
            'for (int i = 0; i < 74; i++) ac_step(&p, &s, dt, ORIGIN, 0, 0, 0, cast, &w);'
            'printf("%f", s.arm);')
        self.assertAlmostEqual(near, 1.25, delta=0.02)    # 0.25 m in front of the wall 1.5 m behind
        self.assertTrue(2.6 < later < 3.05)              # slowly out again once it is gone

    def test_looking_up_stays_over_the_floor(self):
        height, side = numbers(
            'static World w = {0, 1, {0, 0, 0}, 0}; start(0, 0, 3.8f); float dt = 1 / 60.0f;'
            'for (int i = 0; i < 300; i++) { ac_stick(&p, &s, 0, 1); ac_step(&p, &s, dt, ORIGIN, 0, 0, 0, cast, &w); }'
            'printf("%f %f", s.cam[1], s.look[0]);')
        self.assertTrue(0.18 < height < 0.3)
        self.assertAlmostEqual(abs(side), 1, delta=0.05)  # the look-at moves aside, as in Automata

    def test_guard_keeps_the_shown_camera_out_of_a_wall(self):
        arm, = numbers(
            'static World w = {0, 0, {0, 0, 1}, -1.5f}; start(0, 0, 3.8f);'
            'w.wall = 1; ac_guard(&p, &s, cast, &w); printf("%f", s.arm);')
        self.assertAlmostEqual(arm, 1.25, delta=0.02)    # at once, not after the follow step catches up


if __name__ == "__main__":
    unittest.main()
