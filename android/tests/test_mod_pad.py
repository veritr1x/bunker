"""The controller's sticks and triggers for a mod's control program (mobile_bindings.h). Needs a host C compiler (cc)."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CPP = ROOT / "native/input"

PROGRAM = """
#include <stdio.h>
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
}
"""


def run(tmp_path, host, flags=()):
    cc = shutil.which("cc")
    if not cc:
        pytest.skip("requires a C compiler")
    source, program = tmp_path / "main.c", tmp_path / "pad"
    source.write_text(PROGRAM.replace("%s", host, 1), encoding="utf-8")
    subprocess.run(  # noqa: S603 - fixed test command
        [cc, "-std=c11", "-I", str(CPP), *flags, "-o", str(program), str(source), str(CPP / "controller_rules.c"), "-lm"],
        check=True,
    )
    return subprocess.run([str(program)], check=True, capture_output=True, text=True).stdout  # noqa: S603 - fixed test command


def test_the_sticks_and_triggers_reach_the_program(tmp_path):
    assert run(tmp_path, HOST) == "1 0.5 -1 0 0.25 0.75 1 0;0 0 0 0 0 0 0 0;end"


def test_a_player_without_the_program_host_ignores_them(tmp_path):
    flags = ["-Wl,-undefined,dynamic_lookup"] if sys.platform == "darwin" else []
    assert run(tmp_path, "", flags) == "end"


def test_both_phones_send_them_only_in_the_field():
    java = (ROOT / "android/app/src/main/java/org/veritr1x/bunker/PadInput.java").read_text(encoding="utf-8")
    assert "gamePad(scope == 0 && device >= 0, lx, -ly, rx, -ry, leftTrigger, rightTrigger);" in java
    assert "Java_org_veritr1x_bunker_PadInput_gamePad(" in (CPP / "controller_actions.c").read_text(encoding="utf-8")
    pad = (ROOT / "ios/launcher/LunarPad.m").read_text(encoding="utf-8")
    assert "mb_game_pad(p && scope == CB_FIELD, move.x, -move.y, aim.x, -aim.y," in pad


def test_the_iphone_links_without_the_program_host():
    assert " -Wl,-U,_rein_game_pad " in (ROOT / "ios/tools/build_framework.sh").read_text(encoding="utf-8")
