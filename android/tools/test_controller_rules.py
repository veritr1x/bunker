"""Controller rules shared by Android and iOS (controller_rules.c).

The settings file, which action a button has on each screen, and the numbers both platforms use. Needs a host C compiler (cc).
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "android/app/src/main/cpp/controller_rules.c"


def run(body, files=None):
    """Compiles body into main() beside controller_rules.c and returns what it prints.

    files are written first, into the directory the program runs in.
    """
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (files or {}).items():
            (Path(tmp) / name).write_bytes(text.encode())
        main = Path(tmp) / "main.c"
        main.write_text('#include <stdio.h>\n#include "controller_rules.h"\nint main(void) {\n' + body + "\nreturn 0; }\n")
        exe = Path(tmp) / "rules"
        cc = shutil.which("cc") or "cc"
        subprocess.run(  # noqa: S603 - fixed test command
            [cc, "-std=c11", "-Wall", "-Werror", "-I", str(SOURCE.parent), "-o", str(exe), str(main), str(SOURCE), "-lm"], check=True
        )
        return subprocess.run(  # noqa: S603 - fixed test command
            [str(exe)], check=True, capture_output=True, text=True, cwd=tmp
        ).stdout


def c_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r") + '"'


PRINT = 'printf("%.1f %.1f %d %d %d %d", s.cursor_speed, s.dead_zone, s.direct_buttons, s.walk_toggle, s.touchpad, s.ring_fade);'
DEFAULTS = ["1.0", "1.0", "1", "1", "1", "1"]

# The approved layout: button -> (field, battle, menus).
LAYOUT = {
    "PAD_BTN_X": ("PAD_ACT_AUTO_RUN", "PAD_ACT_SKILL_1", "PAD_ACT_NONE"),
    "PAD_BTN_Y": ("PAD_ACT_SKIP", "PAD_ACT_SKIP_OR_SKILL_2", "PAD_ACT_SKIP"),
    "PAD_BTN_B": ("PAD_ACT_BACK", "PAD_ACT_BACK", "PAD_ACT_BACK"),
    "PAD_BTN_LB": ("PAD_ACT_NONE", "PAD_ACT_PREV_ALLY", "PAD_ACT_PREV_TAB"),
    "PAD_BTN_RB": ("PAD_ACT_NONE", "PAD_ACT_NEXT_ALLY", "PAD_ACT_NEXT_TAB"),
    "PAD_BTN_LT": ("PAD_ACT_NONE", "PAD_ACT_COMPANION", "PAD_ACT_NONE"),
    "PAD_BTN_RT": ("PAD_ACT_NONE", "PAD_ACT_OWN_SKILL", "PAD_ACT_NONE"),
    "PAD_BTN_L3": ("PAD_ACT_WALK_TOGGLE", "PAD_ACT_NONE", "PAD_ACT_NONE"),
    "PAD_BTN_R3": ("PAD_ACT_NONE", "PAD_ACT_NEXT_TARGET", "PAD_ACT_NONE"),
    "PAD_BTN_MENU": ("PAD_ACT_MENU", "PAD_ACT_BATTLE_MENU", "PAD_ACT_MENU"),  # the field's own menu button
    "PAD_BTN_A": ("PAD_ACT_CONFIRM", "PAD_ACT_CONFIRM", "PAD_ACT_CONFIRM"),  # sent only while the ring is at rest
    "PAD_BTN_DPAD_UP": ("PAD_ACT_NONE", "PAD_ACT_BATTLE_AUTO", "PAD_ACT_NONE"),
    "PAD_BTN_DPAD_RIGHT": ("PAD_ACT_NONE", "PAD_ACT_BATTLE_SPEED", "PAD_ACT_NONE"),
    "PAD_BTN_NONE": ("PAD_ACT_NONE", "PAD_ACT_NONE", "PAD_ACT_NONE"),
}
SCREENS = ("PAD_SCREEN_FIELD", "PAD_SCREEN_BATTLE", "PAD_SCREEN_MENUS")


@pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
class TestLayout:
    def check(self, setup, expected):
        body = "PadSettings s; pad_settings_defaults(&s); " + setup
        for button, row in expected.items():
            for screen, action in zip(SCREENS, row, strict=False):
                body += f'printf("%s ", pad_action({screen}, {button}, &s) == {action} ? "ok" : "{button}/{screen}");'
        assert set(run(body).split()) == {"ok"}

    def test_every_cell_of_the_approved_layout(self):
        self.check("", LAYOUT)

    def test_direct_buttons_off_answers_as_the_field_everywhere(self):
        self.check("s.direct_buttons = 0;", {b: (row[0],) * 3 for b, row in LAYOUT.items()})

    def test_walk_toggle_off_makes_l3_nothing(self):
        self.check("s.walk_toggle = 0;", {"PAD_BTN_L3": ("PAD_ACT_NONE",) * 3, "PAD_BTN_X": LAYOUT["PAD_BTN_X"]})

    def test_an_unknown_screen_or_button_is_nothing(self):
        out = run(
            'PadSettings s; pad_settings_defaults(&s); printf("%d %d %d", '
            "pad_action(9, PAD_BTN_X, &s), pad_action(PAD_SCREEN_BATTLE, 99, &s), "
            "pad_action(-1, -1, &s));"
        )
        assert out.split() == ["0", "0", "0"]


@pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
class TestSettings:
    def test_gamepad_is_on_by_default_and_can_be_disabled(self):
        assert run('PadSettings s; pad_settings_parse("other=off", &s); printf("%d", s.gamepad);') == "1"
        assert run('PadSettings s; pad_settings_parse("gamepad=off", &s); printf("%d", s.gamepad);') == "0"

    def parse(self, text):
        return run(f"PadSettings s; pad_settings_parse({c_string(text)}, &s); {PRINT}").split()

    def test_parse(self):
        assert self.parse("cursor_speed=fast\r\ndead_zone=small\nfoo=1\ntouchpad=off\n") == ["1.6", "0.6", "1", "1", "0", "1"]
        assert self.parse("cursor_speed=slow\ndead_zone=large\ndirect_buttons=off\nwalk_toggle=off\nring_fade=off") == [
            "0.6",
            "1.5",
            "0",
            "0",
            "1",
            "0",
        ]
        assert self.parse("  ring_fade = off  \n\n") == ["1.0", "1.0", "1", "1", "1", "0"]

    def test_empty_unknown_and_truncated_text_give_defaults(self):
        assert self.parse("") == DEFAULTS
        assert self.parse("cursor_speed=FAST") == DEFAULTS  # the value is exact
        assert self.parse("cursor_sp") == DEFAULTS
        assert self.parse("touchpad=offf\n=off\ntouchpad\n") == DEFAULTS

    def test_load(self):
        out = run('PadSettings s = {9, 9, 9, 9, 9, 9}; int r = pad_settings_load("missing.conf", &s); printf("%d ", r); ' + PRINT)
        assert out.split() == ["-1", *DEFAULTS]
        out = run(
            'PadSettings s; int r = pad_settings_load("c.conf", &s); printf("%d ", r); ' + PRINT,
            {"c.conf": "touchpad=off\ncursor_speed=fast\n"},
        )
        assert out.split() == ["0", "1.6", "1.0", "1", "1", "0", "1"]

    def test_a_file_longer_than_the_buffer_is_read_up_to_its_last_whole_line(self):
        text = "touchpad=off\n" + "# filler filler filler\n" * 400 + "ring_fade=off\n"
        out = run('PadSettings s; int r = pad_settings_load("big.conf", &s); printf("%d %d", r, s.touchpad);', {"big.conf": text})
        assert out.split() == ["0", "0"]


@pytest.mark.skipif(not shutil.which("cc"), reason="needs a C compiler")
class TestNumbers:
    def test_trigger_fires_once_and_rearms_below_a_quarter(self):
        out = run(
            "int armed = 1; float v[] = {.4f, .6f, .9f, .3f, .6f, .2f, .5f};"
            'for (int i = 0; i < 7; i++) printf("%d ", pad_trigger(&armed, v[i]));'
        )
        assert out.split() == ["0", "1", "0", "0", "0", "0", "1"]

    def test_next_alive_skips_the_dead_and_wraps(self):
        out = run(
            "unsigned char a[] = {1, 0, 1}, none[] = {0, 0, 0}, one[] = {0, 1, 0};"
            'printf("%d %d %d %d %d %d %d", pad_next_alive(a, 3, 0, 1), pad_next_alive(a, 3, 2, 1), pad_next_alive(a, 3, 0, -1),'
            " pad_next_alive(none, 3, 0, 1), pad_next_alive(one, 3, 1, 1), pad_next_alive(one, 3, 0, -1), pad_next_alive(a, 0, 0, 1));"
        )
        assert out.split() == ["2", "0", "2", "-1", "1", "1", "-1"]

    def test_next_alive_from_a_dead_or_unknown_selection_finds_the_first_living(self):
        out = run(
            'unsigned char a[] = {0, 1, 1}; printf("%d %d %d", '
            "pad_next_alive(a, 3, -1, 1), pad_next_alive(a, 3, 0, 0), "
            "pad_next_alive(a, 3, 2, 0));"
        )
        assert out.split() == ["1", "1", "2"]  # step 0: stay when alive, else the next living

    def test_wrap(self):
        out = run('printf("%d %d %d %d", pad_wrap(0, 8, -1), pad_wrap(7, 8, 1), pad_wrap(3, 8, 1), pad_wrap(0, 0, 1));')
        assert out.split() == ["7", "0", "4", "0"]

    def test_ring_is_full_for_point_eight_seconds_then_fades_over_point_two(self):
        out = run(
            'float t[] = {0, .8f, .9f, 1.0f, 5, -1}; for (int i = 0; i < 6; i++) printf("%.2f ", pad_ring_opacity(t[i], 1));'
            'printf("%.2f", pad_ring_opacity(5, 0));'
        )
        assert out.split() == ["1.00", "1.00", "0.50", "0.00", "0.00", "1.00", "1.00"]

    def test_the_ring_is_at_rest_a_second_after_the_last_aim_whether_or_not_it_fades(self):
        out = run('float t[] = {0, .5f, .99f, 1.0f, 30}; for (int i = 0; i < 5; i++) printf("%d ", pad_ring_idle(t[i]));')
        assert out.split() == ["0", "0", "0", "1", "1"]

    def test_the_numbers_the_platforms_copy_stay_where_they_were(self):
        out = run('printf("%d %d %d %d", PAD_BTN_DPAD_RIGHT, PAD_BTN_A, PAD_ACT_MENU, PAD_ACT_CONFIRM);')
        assert out.split() == ["12", "13", "17", "18"]

    def test_walk_radius_is_point_three_five_centimetres(self):
        out = run('printf("%.3f %.3f %.3f", pad_walk_radius(0), pad_walk_radius(420), pad_walk_radius(-5));')
        r0, r420, negative = (float(x) for x in out.split())
        assert r0 == pytest.approx(22.047, abs=0.01)
        assert r420 == pytest.approx(57.874, abs=0.01)
        assert negative == pytest.approx(22.047, abs=0.01)

    def test_walk_limit_shortens_a_long_push_and_keeps_a_short_one(self):
        out = run(
            "float x = 30, y = 40, sx = 3, sy = 4, zx = 5, zy = 5; pad_walk_limit(0, 0, &x, &y, 10); pad_walk_limit(0, 0, &sx, &sy, 10);"
            'pad_walk_limit(5, 5, &zx, &zy, 10); printf("%.1f %.1f %.1f %.1f %.1f %.1f", x, y, sx, sy, zx, zy);'
        )
        assert out.split() == ["6.0", "8.0", "3.0", "4.0", "5.0", "5.0"]
