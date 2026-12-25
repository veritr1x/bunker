#!/usr/bin/env python3
"""The controller's sticks and triggers for a mod's control program (mobile_bindings.h). Needs a host C compiler (cc)."""
from pathlib import Path
import subprocess, sys, tempfile, unittest

root = Path(__file__).resolve().parents[2]
SOURCE = root / "android/app/src/main/cpp/controller_rules.c"


class ModPad(unittest.TestCase):
    """The sticks and triggers a mod's control program reads in the field (mobile_bindings.h)."""

    BODY = """
#define BUNKER_REAL_TIME
#ifndef __APPLE__
#define __ANDROID__
#endif
#include "mobile_bindings.h"
%s
int main(void) {
    mb_game_pad(1, .5f, -1, 0, .25f, .75f, 1);
    mb_game_pad(0, 0, 0, 0, 0, 0, 0);
    printf("end");
    return 0;
}
"""
    HOST = """
void rein_game_pad(int field, float lx, float ly, float rx, float ry, float lt, float rt, float dead) {
    printf("%d %g %g %g %g %g %g %g;", field, lx, ly, rx, ry, lt, rt, dead);
}"""

    def program(self, host, flags=()):
        with tempfile.TemporaryDirectory() as tmp:
            main, exe = Path(tmp) / "main.c", Path(tmp) / "pad"
            main.write_text("#include <stdio.h>\n" + self.BODY.replace("%s", host))
            subprocess.run(["cc", "-std=c11", "-I", str(SOURCE.parent), *flags, "-o", str(exe), str(main), str(SOURCE), "-lm"], check=True)
            return subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout

    def test_the_sticks_and_triggers_reach_the_program(self):
        self.assertEqual(self.program(self.HOST), "1 0.5 -1 0 0.25 0.75 1 0;0 0 0 0 0 0 0 0;end")

    def test_a_player_without_the_program_host_ignores_them(self):
        flags = ["-Wl,-undefined,dynamic_lookup"] if sys.platform == "darwin" else []
        self.assertEqual(self.program("", flags), "end")

    def test_both_phones_send_them_only_in_the_field(self):
        java = (root / "android/app/src/main/java/org/veritr1x/bunker/PadInput.java").read_text()
        self.assertIn("gamePad(scope == 0 && device >= 0, lx, -ly, rx, -ry, leftTrigger, rightTrigger);", java)
        core = (SOURCE.parent / "controller_actions.c").read_text()
        self.assertIn("Java_org_veritr1x_bunker_PadInput_gamePad(", core)
        pad = (root / "ios/launcher/LunarPad.m").read_text()
        self.assertIn("mb_game_pad(p && scope == CB_FIELD, move.x, -move.y, aim.x, -aim.y,", pad)


if __name__ == "__main__":
    unittest.main()
