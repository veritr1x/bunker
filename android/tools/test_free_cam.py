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
        main.write_text('#include <math.h>\n#include <stdio.h>\n#include <string.h>\n#include "free_cam_pose.h"\nint main(void) {\n'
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


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Follow(unittest.TestCase):
    # The subject is deliberately off centre. Looking at the character, or
    # rotating around the camera instead of the character, must fail this test.
    SETUP = ('p = (FreeCamPose){{3, 5, 9}, 37, -13, 42, 7};'
             'FreeCamAttachment a = {p, {{1, 2, 5}, 30}};'
             'FreeCamAnchor now = {{10, 3, -6}, 120};')
    RESULT = POSE + 'printf("%f %f ", p.fov, p.speed);'

    def test_no_snap_on_attachment_or_when_reframing(self):
        self.assertEqual(numbers(self.SETUP +
                                 'free_cam_follow_pose(&p, &a, &a.origin, FREE_CAM_RELATIVE);' + self.RESULT +
                                 'free_cam_follow_pose(&p, &a, &now, FREE_CAM_RELATIVE);'
                                 'a = (FreeCamAttachment){p, now};'
                                 'free_cam_follow_pose(&p, &a, &now, FREE_CAM_FIXED);' + self.RESULT),
                         [3, 5, 9, 37, -13, 42, 7, 14, 6, -8, 127, -13, 42, 7])

    def test_fixed_does_not_orbit_or_aim(self):
        self.assertEqual(numbers(self.SETUP + 'free_cam_follow_pose(&p, &a, &now, FREE_CAM_FIXED);' + self.RESULT),
                         [12, 6, -2, 37, -13, 42, 7])

    def test_relative_crosses_the_heading_seam_and_does_not_drift(self):
        self.assertEqual(numbers(self.SETUP +
                                 'a.origin.yaw = 135; now.yaw = -135;'
                                 'for (int i=0; i<10000; i++) {'
                                 '  free_cam_follow_pose(&p, &a, &now, FREE_CAM_RELATIVE);'
                                 '  free_cam_follow_pose(&p, &a, &a.origin, FREE_CAM_RELATIVE);'
                                 '}' + self.RESULT +
                                 'free_cam_follow_pose(&p, &a, &now, FREE_CAM_RELATIVE);' + self.RESULT),
                         [3, 5, 9, 37, -13, 42, 7, 14, 6, -8, 127, -13, 42, 7])

    def test_turn_reverses_smoothly_at_different_frame_rates(self):
        # A held stick can reverse the character almost immediately. The camera
        # travels the shorter arc at a bounded speed, then settles exactly.
        data = numbers('for (int hz=30; hz<=120; hz*=2) {'
                       ' FreeCamTurn t = {0}; float peak=0, last=0, half=0;'
                       ' for (int i=1; i<=2*hz; i++) {'
                       '   float angle=free_cam_turn_step(&t,180,1.f/hz);'
                       '   if (angle<last || angle>180) return 2;'
                       '   peak=fmaxf(peak,(angle-last)*hz); last=angle;'
                       '   if (i==hz/2) half=angle;'
                       ' }'
                       ' printf("%f %f %f %f ",half,peak,t.yaw,t.speed);'
                       '}')
        for half, peak, final, speed in zip(*[iter(data)] * 4):
            self.assertAlmostEqual(half, data[0], delta=.05)
            self.assertTrue(80 < half < 110)
            self.assertLessEqual(peak, 210)
            self.assertEqual([final, speed], [180, 0])

    def test_turn_crosses_the_angle_seam_and_ignores_stalls(self):
        values = numbers('FreeCamTurn t={179,0};'
                         'printf("%f ",free_cam_turn_step(&t,0,0));'
                         'for (int i=0; i<60; i++) {'
                         '  float yaw=free_cam_turn_step(&t,-179,1.f/60);'
                         '  if (fabsf(yaw)<179) return 2;'
                         '}'
                         'printf("%f ",t.yaw);'
                         'printf("%f",remainderf(free_cam_turn_step(&t,0,5)+179,360));')
        self.assertEqual(values[:2], [179, -179])
        self.assertTrue(0 < values[2] < 11)

    def test_turn_eases_around_the_moving_subject_without_losing_the_shot(self):
        values = numbers(self.SETUP +
                         'FreeCamTurn t={a.origin.yaw,0};'
                         'for(int i=0;i<120;i++){'
                         '  FreeCamAnchor frame=now;'
                         '  frame.yaw=free_cam_turn_step(&t,now.yaw,1.f/60);'
                         '  free_cam_follow_pose(&p,&a,&frame,FREE_CAM_RELATIVE);'
                         '  float x=p.position[0]-now.position[0], z=p.position[2]-now.position[2];'
                         '  float angle=(p.yaw-a.shot.yaw)*0.01745329252f;'
                         '  if(fabsf(x*cosf(angle)-z*sinf(angle)-2)>.001f ||'
                         '     fabsf(x*sinf(angle)+z*cosf(angle)-4)>.001f) return 3;'
                         '  if(i==0) printf("%f ",p.yaw);'
                         '}' + self.RESULT)
        self.assertTrue(37 < values[0] < 39)
        self.assertEqual(values[1:], [14, 6, -8, 127, -13, 42, 7])

    def test_turn_can_reverse_mid_orbit_and_reattach_without_leftover_momentum(self):
        values = numbers('FreeCamTurn t={0};'
                         'for(int i=0;i<12;i++)free_cam_turn_step(&t,90,1.f/60);'
                         'for(int i=0;i<120;i++)free_cam_turn_step(&t,-90,1.f/60);'
                         'printf("%f %f ",t.yaw,t.speed);'
                         'free_cam_turn_step(&t,-45,.02f);'
                         't=(FreeCamTurn){52,0};'
                         'printf("%f",free_cam_turn_step(&t,52,.02f));')
        self.assertEqual(values, [-90, 0, 52])

    def test_heading_is_independent_of_pitch_and_quaternion_sign(self):
        self.assertEqual(numbers('p.yaw=-73; p.pitch=21; free_cam_pose_rotation(&p,q);'
                                 'printf("%f ",free_cam_heading(q));'
                                 'for(int i=0;i<4;i++){q[i]=-q[i];} printf("%f",free_cam_heading(q));'),
                         [-73, -73])


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Hud(unittest.TestCase):
    START = ('FreeCamHud h={0};'
             '\n#define SHOW(t, mode, click, fingers) printf("%f ", free_cam_hud_alpha(&h,t,mode,click,fingers))\n')

    def test_three_seconds_in_flight_and_both_follow_modes(self):
        for mode in ("FREE_CAM_OFF", "FREE_CAM_FLY", "FREE_CAM_RELATIVE", "FREE_CAM_FIXED"):
            with self.subTest(mode=mode):
                self.assertEqual(numbers(self.START + f'FreeCamMode m={mode};'
                                         'SHOW(7,m,0,0); SHOW(9.75,m,0,0); SHOW(9.875,m,0,0); SHOW(10,m,0,0);'
                                         'SHOW(13,m,1,0); SHOW(16,m,0,0);'),
                                 [1, 1, .5, 0, 1, 0])

    def test_switching_mode_reveals_the_selection_even_without_a_click(self):
        self.assertEqual(numbers(self.START +
                                 'SHOW(0,FREE_CAM_FLY,0,0); SHOW(4,FREE_CAM_FLY,0,0);'
                                 'SHOW(5,FREE_CAM_RELATIVE,0,0); SHOW(7,FREE_CAM_FIXED,0,0);'
                                 'SHOW(9,FREE_CAM_FIXED,0,0); SHOW(10,FREE_CAM_FIXED,0,0);'
                                 'SHOW(12,FREE_CAM_FLY,0,0);'),
                         [1, 0, 1, 1, 1, 0, 1])

    def test_new_fingers_wake_the_row_but_a_continuous_drag_does_not(self):
        self.assertEqual(numbers(self.START + 'FreeCamMode m=FREE_CAM_RELATIVE;'
                                 'SHOW(0,m,0,0); SHOW(4,m,0,1); SHOW(6,m,0,1); SHOW(7,m,0,1);'
                                 'SHOW(8,m,0,2); SHOW(12,m,0,1); SHOW(13,m,0,0); SHOW(14,m,0,1);'),
                         [1, 1, 1, 0, 1, 0, 0, 1])


CPP = SOURCE.parent


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class TurnInput(unittest.TestCase):
    def test_movement_sees_the_scene_camera_once_per_frame(self):
        # The 3D Viewer steers against the last camera transform. Feeding
        # the TURN view into the next input sample makes a held stick spin.
        source = r"""
#include <assert.h>
#include "free_cam.c"
typedef struct { void *header[2]; float data[4]; } Box;
static Box at={{0},{2,5,7}}, rotation={{0},{0,0,0,1}};
static void *camera[3];
static Method transform, position, heading, set_position, set_heading;
static int writes;
static void *target(uint32_t handle) { assert(handle==1); return camera; }
static void *invoke(Method *m, void *object, void **args, void **e) {
    (void)e;
    assert(object==camera);
    if(m==&transform) return camera;
    if(m==&position) return &at;
    if(m==&heading) return &rotation;
    if(m==&set_position) memcpy(at.data,args[0],3*sizeof(float));
    else if(m==&set_heading) memcpy(rotation.data,args[0],4*sizeof(float));
    else assert(0);
    writes++;
    return NULL;
}
int main(void) {
    camera[2]=camera;
    game.transform=&transform;
    game.position=&position;
    game.rotation=&heading;
    game.set_position=&set_position;
    game.set_rotation=&set_heading;
    il2cpp.runtime_invoke=invoke;
    il2cpp.gchandle_get_target=target;
    follow.camera_handle=1;
    change_mode(FREE_CAM_RELATIVE);
    for(int i=0;i<120;i++){
        remember_scene_camera(camera);
        at.data[0]=9;
        rotation.data[1]=1; rotation.data[3]=0;
        free_cam_begin_frame();
        assert(at.data[0]==2 && rotation.data[1]==0 && rotation.data[3]==1);
        free_cam_begin_frame();
        assert(writes==2*(i+1));
    }
    remember_scene_camera(camera);
    change_mode(FREE_CAM_FIXED);
    free_cam_begin_frame();
    assert(writes==240);
    // The stick follows the view only in an inertial profile (2) and at a fixed angle.
    assert(!scene_camera_steers());
    change_mode(FREE_CAM_PROFILE);
    use_profile=1;
    assert(scene_camera_steers());
    use_profile=2;
    assert(!scene_camera_steers());
    change_mode(FREE_CAM_RELATIVE);
    remember_scene_camera(camera);
    camera[2]=NULL;  // The scene ended between drawing and sampling input.
    free_cam_begin_frame();
    assert(writes==240);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            main, exe = Path(tmp) / "turn.c", Path(tmp) / "turn"
            main.write_text(source)
            subprocess.run(["cc", "-std=gnu11", "-Wall", "-Werror", "-I", str(CPP), "-o", str(exe), str(main),
                            str(SOURCE), str(CPP / "free_cam_ui.c"), "-lm", "-pthread"], check=True)
            subprocess.run([str(exe)], check=True, cwd=tmp)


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
        for name in ("freeCamToggle", "freeCamFollow", "freeCamActive", "freeCamPad"):
            self.assertIn("private static native ", pad)
            self.assertIn(" " + name + "(", pad)
            self.assertIn("Java_org_veritr1x_bunker_PadInput_" + name + "(", core)
        self.assertIn("bit(raw, BTN_L3) && bit(raw, BTN_R3) && !bothSticks", pad)
        self.assertIn("freeCamFollow(bit(pressed, BTN_Y))", pad)
        self.assertIn("freeCamPad(lx + direction(EAST, WEST), -ly + direction(FORWARD, BACKWARD), rx, -ry, cameraLevels[0], cameraLevels[1], flyFast, seconds)", pad)

    def test_ios_builds_and_starts_it(self):
        build = (root / "ios/tools/build_framework.sh").read_text()
        for name in ("free_cam.c", "free_cam_pose.c", "free_cam_ui.c"):
            self.assertIn("cpp/" + name, build)
        display = (root / "ios/launcher/LunarDisplay.m").read_text()
        self.assertIn('@"saves/free_cam.conf"', display)
        self.assertIn("free_cam_touch(1);", display)
        self.assertIn("free_cam_init(IL2CPPSymbol, GameLog, freeCamera.fileSystemRepresentation, 1)", display)
        pad = (root / "ios/launcher/LunarPad.m").read_text()
        self.assertIn("if (pressed & MB_BIT(MB_TOGGLE)) { [self cancel]; free_cam_request_toggle(); return; }", pad)
        self.assertIn("if (pressed & MB_BIT(PAD_BTN_X)) free_cam_request_follow(FREE_CAM_RELATIVE)", pad)
        self.assertIn("if (pressed & MB_BIT(PAD_BTN_Y)) free_cam_request_follow(FREE_CAM_FIXED)", pad)
        self.assertIn("free_cam_pad(left, right, _bindings.lt, _bindings.rt, !!(_mask & MB_BIT(PAD_BTN_A)), (float)dt);", pad)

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
