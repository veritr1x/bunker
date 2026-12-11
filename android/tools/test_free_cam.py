#!/usr/bin/env python3
"""Free camera: the settings file and how input moves the camera's pose
(free_cam_pose.c). Needs a host C compiler (cc)."""
from pathlib import Path
import shutil, subprocess, tempfile, unittest

root = Path(__file__).resolve().parents[2]
SOURCE = root / "android/app/src/main/cpp/free_cam_pose.c"


def run(body, files=None):
    """Compiles body into main() beside free_cam_pose.c and returns its output; files are written
    first, into the directory the program runs in."""
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (files or {}).items():
            (Path(tmp) / name).write_bytes(text.encode())
        main = Path(tmp) / "main.c"
        main.write_text('#include <stdio.h>\n#include <string.h>\n#include "free_cam_pose.h"\nint main(void) {\n'
                        'FreeCamPose p; memset(&p, 0, sizeof p); FreeCamInput in; memset(&in, 0, sizeof in);\n'
                        'float at[3] = {1, 2, 3}, level[4] = {0, 0, 0, 1}, q[4]; (void)at; (void)level; (void)q;\n'
                        + body + "\nreturn 0; }\n")
        exe = Path(tmp) / "pose"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-I", str(SOURCE.parent), "-o", str(exe), str(main), str(SOURCE), "-lm"], check=True)
        return subprocess.run([str(exe)], check=True, capture_output=True, text=True, cwd=tmp).stdout


def numbers(body):
    return [round(float(x), 3) for x in run(body).split()]


POSE = 'printf("%f %f %f %f %f ", p.position[0], p.position[1], p.position[2], p.yaw, p.pitch);'


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Settings(unittest.TestCase):
    def allowed(self, text):
        literal = '"' + text.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r") + '"'
        return run('FreeCamSettings s; free_cam_parse(%s, &s); printf("%%d", s.enabled);' % literal)

    def test_only_enabled_on_allows_it(self):
        self.assertEqual(self.allowed("enabled=on\n"), "1")
        self.assertEqual(self.allowed(" enabled = on \r\n"), "1")
        self.assertEqual(self.allowed("enabled=off\n"), "0")
        self.assertEqual(self.allowed("enabled=yes\n"), "0")
        self.assertEqual(self.allowed(""), "0")

    def test_a_missing_file_is_off(self):
        self.assertEqual(run('FreeCamSettings s = {1}; int r = free_cam_load("missing.conf", &s); printf("%d %d", r, s.enabled);'), "-1 0")
        self.assertEqual(run('FreeCamSettings s; int r = free_cam_load("free_cam.conf", &s); printf("%d %d", r, s.enabled);',
                             {"free_cam.conf": "enabled=on\n"}), "0 1")


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Pose(unittest.TestCase):
    def test_starts_where_the_camera_is(self):
        self.assertEqual(numbers('free_cam_pose_from(&p, at, level, 60); ' + POSE + 'printf("%f %f", p.fov, p.speed);'),
                         [1, 2, 3, 0, 0, 60, 3])

    def test_forward_follows_the_look_and_right_is_beside_it(self):
        # Unity's space: forward is +Z, a quarter turn to the right faces +X, whose right is -Z.
        self.assertEqual(numbers('free_cam_pose_from(&p, at, level, 60); in.move[2] = 1; free_cam_pose_step(&p, &in, 0.1f); ' + POSE),
                         [1, 2, 3.3, 0, 0])
        self.assertEqual(numbers('free_cam_pose_from(&p, at, level, 60); in.look[0] = 90; free_cam_pose_step(&p, &in, 0); in.look[0] = 0;'
                                 'in.move[2] = 1; free_cam_pose_step(&p, &in, 0.1f); in.move[2] = 0; in.move[0] = 1;'
                                 'free_cam_pose_step(&p, &in, 0.1f); ' + POSE), [1.3, 2, 2.7, 90, 0])

    def test_looking_down_moves_down_and_up_is_the_worlds(self):
        down = numbers('free_cam_pose_from(&p, at, level, 60); in.look[1] = 30; in.move[2] = 1; free_cam_pose_step(&p, &in, 0.1f); ' + POSE)
        self.assertLess(down[1], 2)
        self.assertEqual(numbers('free_cam_pose_from(&p, at, level, 60); in.look[1] = 30; in.move[1] = 1; free_cam_pose_step(&p, &in, 0.1f); ' + POSE),
                         [1, 2.3, 3, 0, 30])

    def test_rotation_round_trips(self):
        self.assertEqual(numbers('free_cam_pose_from(&p, at, level, 60); in.look[0] = 90; in.look[1] = 30; free_cam_pose_step(&p, &in, 0);'
                                 'free_cam_pose_rotation(&p, q); FreeCamPose r; memset(&r, 0, sizeof r); free_cam_pose_from(&r, at, q, 60);'
                                 'printf("%f %f", r.yaw, r.pitch);'), [90, 30])
        self.assertEqual(numbers('free_cam_pose_from(&p, at, level, 60); in.look[0] = 90; free_cam_pose_step(&p, &in, 0);'
                                 'free_cam_pose_rotation(&p, q); printf("%f %f %f %f", q[0], q[1], q[2], q[3]);'), [0, 0.707, 0, 0.707])

    def test_limits(self):
        self.assertEqual(numbers('free_cam_pose_from(&p, at, level, 60); in.look[1] = 500; in.zoom = -500; in.speed_steps = 100;'
                                 'free_cam_pose_step(&p, &in, 0); printf("%f %f %f", p.pitch, p.fov, p.speed);'), [89, 5, 200])
        # A long frame moves no further than a tenth of a second does; Fast is four times the speed.
        self.assertEqual(numbers('free_cam_pose_from(&p, at, level, 60); in.move[2] = 1; in.fast = 1; free_cam_pose_step(&p, &in, 5); ' + POSE),
                         [1, 2, 4.2, 0, 0])

    def test_speed_steps(self):
        self.assertEqual(numbers('free_cam_pose_from(&p, at, level, 60); in.speed_steps = 1; free_cam_pose_step(&p, &in, 0); printf("%f", p.speed);'), [3.75])


INPUT = 'printf("%f %f %f %f %f %d ", in.move[0], in.move[1], in.move[2], in.look[0], in.look[1], in.fast);'


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Controller(unittest.TestCase):
    def test_sticks_and_triggers(self):
        self.assertEqual(numbers('float l[2] = {0.5f, -1}, r[2] = {1, 1}; free_cam_pad_input(&in, l, r, 0.25f, 1, 1, 0.02f); ' + INPUT),
                         [0.5, 0.75, -1, 2.4, -1.8, 1])

    def test_a_long_frame_turns_no_further_than_a_twentieth_of_a_second(self):
        self.assertEqual(numbers('float l[2] = {0, 0}, r[2] = {1, 0}; free_cam_pad_input(&in, l, r, 0, 0, 0, 3); ' + INPUT),
                         [0, 0, 0, 6, 0, 0])


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Touch(unittest.TestCase):
    """A 1000 x 500 screen: the stick's full push is 75 pixels, a drag of the screen's height turns 150 degrees."""
    START = 'FreeCamTouch t; free_cam_touch_reset(&t); FreeCamFinger f[3];'

    def step(self, fingers):
        body = "".join("f[%d] = (FreeCamFinger){%d, %s, %s};" % (i, *finger) for i, finger in enumerate(fingers))
        return body + "memset(&in, 0, sizeof in); free_cam_touch_step(&t, f, %d, 1000, 500, &in);" % len(fingers)

    def test_a_finger_on_the_left_is_a_stick(self):
        self.assertEqual(numbers(self.START + self.step([(4, 100, 100)]) + INPUT + self.step([(4, 100, 137.5)]) + INPUT +
                                 self.step([(4, 400, 100)]) + INPUT + self.step([]) + INPUT),
                         [0, 0, 0, 0, 0, 0,  0, 0, 0.5, 0, 0, 0,  1, 0, 0, 0, 0, 0,  0, 0, 0, 0, 0, 0])

    def test_a_finger_on_the_right_looks(self):
        # Dragged to the right looks right; dragged upward looks up (pitch counts downward).
        self.assertEqual(numbers(self.START + self.step([(0, 800, 200)]) + INPUT + self.step([(0, 900, 250)]) + INPUT +
                                 self.step([(0, 900, 250)]) + INPUT),
                         [0, 0, 0, 0, 0, 0,  0, 0, 0, 30, -15, 0,  0, 0, 0, 0, 0, 0])

    def test_one_finger_of_each_and_a_new_finger_starts_anew(self):
        both = self.START + self.step([(0, 100, 100), (1, 800, 200), (2, 200, 300)]) + self.step([(0, 100, 175), (1, 850, 200), (2, 200, 400)]) + INPUT
        self.assertEqual(numbers(both), [0, 0, 1, 15, 0, 0])
        # The stick's finger lifts: the third finger, already down, becomes the stick where it is now.
        self.assertEqual(numbers(both + self.step([(1, 850, 200), (2, 200, 400)]) + INPUT + self.step([(1, 850, 200), (2, 275, 400)]) + INPUT)[6:],
                         [0, 0, 0, 0, 0, 0,  1, 0, 0, 0, 0, 0])

    def test_no_screen_asks_nothing(self):
        self.assertEqual(numbers(self.START + 'f[0] = (FreeCamFinger){0, 10, 10}; free_cam_touch_step(&t, f, 1, 0, 0, &in);' + INPUT),
                         [0, 0, 0, 0, 0, 0])


CPP = SOURCE.parent


class Wiring(unittest.TestCase):
    """The camera is built and started on Android and iOS, flown by touch and by the controller there, and offered
    by the pages only where the game has it."""

    def test_android_builds_and_starts_it(self):
        build = (root / "android/tools/build_native.sh").read_text()
        for name in ("free_cam.c", "free_cam_pose.c", "free_cam_ui.c"):
            self.assertIn("cpp/" + name, build)
        patch = (CPP / "display_patch.c").read_text()
        self.assertIn('"%.*s/free_cam.conf"', patch)
        self.assertIn("free_cam_touch(1);", patch)
        self.assertIn("free_cam_init(game_symbol, bunker_log, free_cam_path, 1)", patch)

    def test_android_controller(self):
        pad = (root / "android/app/src/main/java/org/veritr1x/bunker/PadInput.java").read_text()
        core = (CPP / "free_cam.c").read_text()
        for name in ("freeCamToggle", "freeCamActive", "freeCamPad"):
            self.assertIn("private static native ", pad)
            self.assertIn(" " + name + "(", pad)
            self.assertIn("Java_org_veritr1x_bunker_PadInput_" + name + "(", core)
        self.assertIn("first && thumbLeft && thumbRight", pad)
        self.assertIn("freeCamPad(lx, -ly, rx, -ry, leftTrigger, rightTrigger, flyFast, seconds)", pad)

    def test_ios_builds_and_starts_it(self):
        build = (root / "ios/tools/build_framework.sh").read_text()
        for name in ("free_cam.c", "free_cam_pose.c", "free_cam_ui.c"):
            self.assertIn("cpp/" + name, build)
        display = (root / "ios/launcher/LunarDisplay.m").read_text()
        self.assertIn('@"saves/free_cam.conf"', display)
        self.assertIn("free_cam_touch(1);", display)
        self.assertIn("free_cam_init(IL2CPPSymbol, GameLog, freeCamera.fileSystemRepresentation, 1)", display)
        pad = (root / "ios/launcher/LunarPad.m").read_text()
        self.assertIn("if ((mask & 384) == 384 && (pressed & 384)) { [self cancel]; free_cam_request_toggle(); return; }", pad)
        self.assertIn("free_cam_pad(left, right, p.leftTrigger.value, p.rightTrigger.value, p.buttonA.isPressed, (float)dt);", pad)

    def test_the_pages_offer_it_where_the_game_has_it(self):
        for runtime in ("android/app/src/main/python/android_runtime.py", "ios/python/ios_runtime.py"):
            self.assertIn("app.state.free_camera = True", (root / runtime).read_text())
        self.assertNotIn("free_camera", (root / "overlays/python/desktop_runtime.py").read_text())

    def test_no_game_code_is_patched(self):
        for name in ("free_cam.c", "free_cam_ui.c"):
            source = (CPP / name).read_text()
            for word in ("mprotect", "mmap", "__builtin___clear_cache", "dlopen"):
                self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
