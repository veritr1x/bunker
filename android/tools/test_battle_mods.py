"""Arena battle mods: the settings file and the rules the battle hook applies each frame (battle_mods_settings.c).

Needs a host C compiler (cc).
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "android/app/src/main/cpp/battle_mods_settings.c"


def run(body, files=None):
    """Compiles body into main() beside battle_mods_settings.c and returns its output.

    Files are written first, into the directory the program runs in.
    """
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (files or {}).items():
            (Path(tmp) / name).write_bytes(text.encode())
        main = Path(tmp) / "main.c"
        main.write_text('#include <stdio.h>\n#include "battle_mods_settings.h"\nint main(void) {\n' + body + "\nreturn 0; }\n")
        exe = Path(tmp) / "mods"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-I", str(SOURCE.parent), "-o", str(exe), str(main), str(SOURCE)], check=True)  # noqa: S603, S607  # fixed test command
        out = subprocess.run([str(exe)], check=True, capture_output=True, text=True, cwd=tmp).stdout  # noqa: S603  # fixed test command
        saved = {p.name: p.read_text() for p in Path(tmp).iterdir() if p.suffix == ".conf"}
        return out, saved


PRINT = 'printf("%d %d %d %d %d", r, m.no_death, m.one_hit, m.zero_cooldown, m.story);'


def check_calls(cases):
    calls = list(cases)
    out, _ = run(" ".join(f'printf("%d ", {call});' for call in calls))
    for call, expected, actual in zip(calls, cases.values(), map(int, out.split()), strict=True):
        assert actual == expected, call


@pytest.mark.skipif(not (shutil.which("cc")), reason="needs a C compiler")
class TestSettings:
    def parse(self, text):
        out, _ = run(f"BattleMods m; battle_mods_parse({c_string(text)}, &m); int r = 0; {PRINT}")
        return [int(x) for x in out.split()][1:]

    def test_parse(self):
        assert self.parse("no_death=on\none_hit=off\r\nzero_cooldown=on\nfoo=on\n") == [1, 0, 1, 0]
        assert self.parse("") == [0, 0, 0, 0]
        assert self.parse("no_death=ON") == [0, 0, 0, 0]  # the value is exact
        assert self.parse("  one_hit = on  \n\n") == [0, 1, 0, 0]

    def test_story_is_off_unless_asked_for(self):
        # A file written before Story battles existed has no story line: the mods stay the Arena's.
        assert self.parse("no_death=on\none_hit=on\nzero_cooldown=on\n") == [1, 1, 1, 0]
        assert self.parse("story=on\n") == [0, 0, 0, 1]
        assert self.parse("story=yes\n") == [0, 0, 0, 0]

    def test_round_trip(self):
        out, saved = run(
            'BattleMods s = {1, 1, 0, 1}; int w = battle_mods_save("mods.conf", &s);'
            'BattleMods m; int r = battle_mods_load("mods.conf", &m); printf("%d ", w); ' + PRINT
        )
        assert out.split() == ["0", "0", "1", "1", "0", "1"]
        assert saved["mods.conf"] == "no_death=on\none_hit=on\nzero_cooldown=off\nstory=on\n"

    def test_missing_or_truncated_file(self):
        out, _ = run('BattleMods m = {1, 1, 1, 1}; int r = battle_mods_load("missing.conf", &m); ' + PRINT)
        assert out.split() == ["-1", "0", "0", "0", "0"]
        out, _ = run('BattleMods m = {1, 1, 1, 1}; int r = battle_mods_load("cut.conf", &m); ' + PRINT, {"cut.conf": "no_dea"})
        assert out.split()[1:] == ["0", "0", "0", "0"]

    def test_format_too_small(self):
        out, _ = run('BattleMods s = {0, 0, 0, 0}; char b[8]; printf("%d", battle_mods_format(&s, b, sizeof b));')
        assert out == "-1"


@pytest.mark.skipif(not (shutil.which("cc")), reason="needs a C compiler")
class TestRules:
    def test_hp_rules(self):
        check_calls(
            {
                "battle_mods_player_max(1, 421632)": 1000000000,
                "battle_mods_player_max(0, 421632)": 421632,
                "battle_mods_player_hp(1, 5, 421632)": 1000000000,
                "battle_mods_player_hp(0, 1000000000, 421632)": 421632,
                "battle_mods_player_hp(0, 300000, 421632)": 300000,
                "battle_mods_opponent_hp(1, 291364)": 1,
                "battle_mods_opponent_hp(1, 0)": 0,
                "battle_mods_opponent_hp(0, 291364)": 291364,
            }
        )

    def test_cooltime_rule(self):
        check_calls(
            {
                "battle_mods_cooltime(1, 0, 690)": 690,
                "battle_mods_cooltime(1, 0, 0)": 0,
                "battle_mods_cooltime(0, 12, 690)": 12,
            }
        )

    def test_filler(self):
        check_calls({"battle_mods_is_filler(1234567890)": 1, "battle_mods_is_filler(421632)": 0})


@pytest.mark.skipif(not (shutil.which("cc")), reason="needs a C compiler")
class TestStoryBattles:
    """Outside the Arena the mods work only while Story battles is on."""

    def effective(self, arena, *, no_death, one_hit, zero_cooldown, story):
        mods = f"{no_death}, {one_hit}, {zero_cooldown}, {story}"
        out, _ = run(
            f"BattleMods s = {{{mods}}}; BattleMods m = battle_mods_effective(&s, {arena}); "
            f"int r = battle_mods_applies({arena}, s.story); {PRINT}"
        )
        fields = ("applies", "no_death", "one_hit", "zero_cooldown", "story")
        return dict(zip(fields, map(int, out.split()), strict=True))

    def test_arena_is_as_before_whatever_story_is(self):
        assert self.effective(1, no_death=1, one_hit=1, zero_cooldown=1, story=0) == {
            "applies": 1,
            "no_death": 1,
            "one_hit": 1,
            "zero_cooldown": 1,
            "story": 0,
        }
        assert self.effective(1, no_death=1, one_hit=0, zero_cooldown=1, story=1) == {
            "applies": 1,
            "no_death": 1,
            "one_hit": 0,
            "zero_cooldown": 1,
            "story": 1,
        }

    def test_other_battles_are_left_alone_by_default(self):
        assert self.effective(0, no_death=1, one_hit=1, zero_cooldown=1, story=0) == {
            "applies": 0,
            "no_death": 0,
            "one_hit": 0,
            "zero_cooldown": 0,
            "story": 0,
        }

    def test_other_battles_take_the_mods_when_story_is_on(self):
        assert self.effective(0, no_death=1, one_hit=1, zero_cooldown=1, story=1) == {
            "applies": 1,
            "no_death": 1,
            "one_hit": 1,
            "zero_cooldown": 1,
            "story": 1,
        }
        assert self.effective(0, no_death=0, one_hit=1, zero_cooldown=0, story=1) == {
            "applies": 1,
            "no_death": 0,
            "one_hit": 1,
            "zero_cooldown": 0,
            "story": 1,
        }


@pytest.mark.skipif(not (shutil.which("cc")), reason="needs a C compiler")
class TestPlayerSide:
    def test_player_hp_touched_only_for_no_death_or_restore(self):
        # With No death off the game owns max HP, unless No death's value is still there to undo.
        check_calls(
            {
                "battle_mods_player_touch(1, 421632)": 1,
                "battle_mods_player_touch(0, 421632)": 0,
                "battle_mods_player_touch(0, BATTLE_MODS_HUGE_HP)": 1,
                "battle_mods_player_touch(1, BATTLE_MODS_HUGE_HP)": 1,
            }
        )

    def test_same_party_needs_both_hashes(self):
        # A hash the game did not give (absent) never matches, even when the stand-in values are equal.
        check_calls(
            {
                "battle_mods_same_party(1, 6, 1, 6)": 1,
                "battle_mods_same_party(1, 6, 1, 1)": 0,
                "battle_mods_same_party(0, -1, 0, -1)": 0,
                "battle_mods_same_party(1, 0, 0, 0)": 0,
            }
        )


@pytest.mark.skipif(not (shutil.which("cc")), reason="needs a C compiler")
class TestPopup:
    """The popup's life: opening, dressed once, open, and always let go of the battle's pause."""

    def steps(self, script):
        # script: (failed, same_battle, dialog_found, dialog_open, dressed_ok) per frame; prints action and state.
        body = "BattleModsPopup p; battle_mods_popup_open(&p);"
        for failed, same, found, still_open, ok in script:
            body += (
                f"{{ int a = battle_mods_popup_step(&p, {failed}, {same}, {found}, {still_open});"
                f" if (a == BATTLE_MODS_POPUP_DRESS) battle_mods_popup_dressed(&p, {ok}),"
                " a = p.state == BATTLE_MODS_POPUP_CLOSED ? BATTLE_MODS_POPUP_RELEASE : a;"
                ' printf("%d/%d ", a, p.state); }'
            )
        out, _ = run(body)
        return out.split()

    def test_opens_dresses_once_and_releases_on_close(self):
        dress, release, keep = "1", "2", "0"  # DRESS, RELEASE, KEEP
        out = self.steps([(0, 1, 0, 0, 1), (0, 1, 1, 1, 1), (0, 1, 1, 1, 1), (0, 1, 1, 0, 1)])
        assert [a.split("/")[0] for a in out] == [keep, dress, keep, release]
        assert out[-1].split("/")[1] == "0"  # closed

    def test_failed_dress_is_not_retried(self):
        out = self.steps([(0, 1, 1, 1, 0), (0, 1, 1, 1, 1)])
        assert out == ["2/0", "0/0"]  # released and closed once; nothing more to do

    def test_ui_failure_while_open_releases(self):
        out = self.steps([(0, 1, 1, 1, 1), (1, 1, 1, 1, 1)])
        assert out[1] == "2/0"

    def test_another_battle_releases(self):
        out = self.steps([(0, 1, 1, 1, 1), (0, 0, 1, 1, 1)])
        assert out[1] == "2/0"

    def test_gives_up_after_ten_seconds(self):
        out = self.steps([(0, 1, 0, 0, 1)] * 301)
        assert out[-1] == "2/0"
        assert all(a == "0/1" for a in out[:-1])


def c_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r") + '"'
