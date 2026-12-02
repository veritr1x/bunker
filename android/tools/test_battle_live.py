#!/usr/bin/env python3
"""The live battle values the game's process writes for the second screen: the line of JSON
(battle_live_format.c). Needs a host C compiler (cc)."""
import json
from pathlib import Path
import re
import shutil, subprocess, tempfile, unittest

root = Path(__file__).resolve().parents[2]
CPP = root / "android/app/src/main/cpp"
SOURCE = CPP / "battle_live_format.c"

STATE = r'''
BattleLive s;
memset(&s, 0, sizeof s);
s.t = 1796212345678LL; s.wave = 2; s.waves = 3; s.end = 0; s.paused = 1;
s.party_count = 2;
strcpy(s.party[0].name, "A2 \"Type-B\" \xe2\x91\xa1\\"); s.party[0].character = 1001; s.party[0].hp = 1200; s.party[0].max = 3400; s.party[0].alive = 1;
s.party[0].skill_count = 2; s.party[0].skills[0].cool = 4; s.party[0].skills[0].max = 10; s.party[0].skills[1].cool = 7; s.party[0].skills[1].max = 7;
strcpy(s.party[1].name, "2B\tx\n"); s.party[1].character = 1002; s.party[1].hp = 0; s.party[1].max = 2800; s.party[1].alive = 0;
s.enemy_count = 1;
strcpy(s.enemies[0].name, "\xe6\xa9\x9f\xe6\xa2\xb0"); s.enemies[0].hp = 900; s.enemies[0].max = 900; s.enemies[0].alive = 1;
'''


def run(body):
    with tempfile.TemporaryDirectory() as tmp:
        main = Path(tmp) / "main.c"
        main.write_text('#include <stdio.h>\n#include <string.h>\n#include "battle_live_format.h"\nint main(void) {\n' + body + "\nreturn 0; }\n")
        exe = Path(tmp) / "live"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(CPP), "-o", str(exe), str(main), str(SOURCE)], check=True)
        return subprocess.run([str(exe)], check=True, capture_output=True).stdout.decode("utf-8")


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Format(unittest.TestCase):
    def test_a_battle(self):
        out = run(STATE + 'char b[BATTLE_LIVE_JSON]; int n = battle_live_format(&s, b, sizeof b); printf("%d\\n%s", n, b);')
        length, line = out.split("\n", 1)
        self.assertEqual(int(length), len(line.encode()))
        self.assertNotIn("\n", line)
        self.assertEqual(json.loads(line), {
            "t": 1796212345678, "wave": 2, "waves": 3, "end": 0, "paused": True,
            "party": [
                {"name": 'A2 "Type-B" ②\\', "character": 1001, "hp": 1200, "max": 3400, "alive": True,
                 "skills": [{"id": 1, "cool": 4, "max": 10}, {"id": 2, "cool": 7, "max": 7}]},
                {"name": "2B\tx\n", "character": 1002, "hp": 0, "max": 2800, "alive": False, "skills": []}],
            "enemies": [{"name": "機械", "hp": 900, "max": 900, "alive": True}]})

    def test_nobody(self):
        out = run('BattleLive s; memset(&s, 0, sizeof s); s.end = 1; char b[BATTLE_LIVE_JSON]; battle_live_format(&s, b, sizeof b); printf("%s", b);')
        self.assertEqual(json.loads(out), {"t": 0, "wave": 0, "waves": 0, "end": 1, "paused": False, "party": [], "enemies": []})

    def test_a_buffer_too_small(self):
        # -1, and nothing written past the size given.
        out = run(STATE + 'char b[200]; memset(b, 0x55, sizeof b); int n = battle_live_format(&s, b, 120);'
                          'int clean = 1; for (int i = 120; i < 200; i++) clean &= b[i] == 0x55; printf("%d %d", n, clean);')
        self.assertEqual(out, "-1 1")

    def test_every_size_too_small_is_refused(self):
        out = run(STATE + 'char full[BATTLE_LIVE_JSON]; int n = battle_live_format(&s, full, sizeof full); int bad = 0;'
                          'for (int size = 0; size <= n; size++) { char b[BATTLE_LIVE_JSON + 8]; memset(b, 0x55, sizeof b);'
                          '  if (battle_live_format(&s, b, (size_t)size) != -1 || b[size] != 0x55) bad++; }'
                          'char exact[BATTLE_LIVE_JSON]; printf("%d %d", bad, battle_live_format(&s, exact, (size_t)n + 1) == n);')
        self.assertEqual(out, "0 1")

    def test_the_fullest_battle_fits(self):
        # Three of the party with three skills each and eight enemies, every name as long as it can be and all quotes.
        out = run('BattleLive s; memset(&s, 0, sizeof s); s.t = 9999999999999LL; s.wave = s.waves = 2147483647; s.end = 3; s.paused = 1;'
                  's.party_count = BATTLE_LIVE_PARTY; s.enemy_count = BATTLE_LIVE_ENEMIES;'
                  'for (int i = 0; i < BATTLE_LIVE_PARTY; i++) { memset(s.party[i].name, 1, BATTLE_LIVE_NAME - 1); s.party[i].character = -2147483647; s.party[i].hp = s.party[i].max = -2147483647;'
                  '  s.party[i].skill_count = BATTLE_LIVE_SKILLS; for (int k = 0; k < BATTLE_LIVE_SKILLS; k++) s.party[i].skills[k].cool = s.party[i].skills[k].max = -2147483647; }'
                  'for (int i = 0; i < BATTLE_LIVE_ENEMIES; i++) { memset(s.enemies[i].name, 1, BATTLE_LIVE_NAME - 1); s.enemies[i].hp = s.enemies[i].max = -2147483647; }'
                  'char b[BATTLE_LIVE_JSON]; int n = battle_live_format(&s, b, sizeof b); printf("%d\\n%s", n, n > 0 ? b : "");')
        length, line = out.split("\n", 1)
        self.assertGreater(int(length), 0)
        got = json.loads(line)
        self.assertEqual((len(got["party"]), len(got["enemies"]), len(got["party"][2]["skills"])), (3, 8, 3))
        self.assertEqual(got["enemies"][7]["name"], "\x01" * 63)

    def test_counts_past_the_limits_are_cut(self):
        out = run('BattleLive s; memset(&s, 0, sizeof s); s.party_count = 9; s.enemy_count = 99; s.party[0].skill_count = 9;'
                  'char b[BATTLE_LIVE_JSON]; battle_live_format(&s, b, sizeof b); printf("%s", b);')
        got = json.loads(out)
        self.assertEqual((len(got["party"]), len(got["enemies"]), len(got["party"][0]["skills"])), (3, 8, 3))


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Names(unittest.TestCase):
    """The game's names are UTF-16; a name that does not fit is cut between characters."""

    def utf8(self, text, size):
        raw = text.encode("utf-16-le")
        return self.units([int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)], size)

    def units(self, units, size):
        """([bytes written, nothing written past size], the text) for UTF-16 units and a buffer of size bytes."""
        out = run('unsigned short t[] = {%s}; char b[64]; memset(b, 0x55, sizeof b); size_t n = battle_live_utf8(t, %d, b, %d);'
                  'printf("%%d %%d|%%s", (int)n, b[%d] == 0x55, b);' % (", ".join(map(str, units)) or "0", len(units), size, size))
        head, value = out.split("|", 1)
        return [int(x) for x in head.split()], value

    def test_plain(self):
        self.assertEqual(self.utf8("2B", 16), ([2, 1], "2B"))

    def test_other_scripts_and_pairs(self):
        self.assertEqual(self.utf8("機械 é 😀", 32), ([len("機械 é 😀".encode()), 1], "機械 é 😀"))

    def test_cut_between_characters(self):
        # Room for five bytes and the end: one three-byte character and "ab", never half of the next one.
        self.assertEqual(self.utf8("機ab械", 6), ([5, 1], "機ab"))
        self.assertEqual(self.utf8("機械", 6), ([3, 1], "機"))
        self.assertEqual(self.utf8("a😀", 4), ([1, 1], "a"))

    def test_a_broken_pair_is_left_out(self):
        self.assertEqual(self.units([0x61, 0xD83D, 0x62], 16), ([2, 1], "ab"))   # a high half alone
        self.assertEqual(self.units([0x61, 0xDE00, 0x62], 16), ([2, 1], "ab"))   # a low half alone
        self.assertEqual(self.units([0x61, 0xD83D], 16), ([1, 1], "a"))          # cut off at the end

    def test_nothing(self):
        self.assertEqual(self.utf8("", 8), ([0, 1], ""))
        self.assertEqual(self.utf8("abc", 1), ([0, 1], ""))


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class End(unittest.TestCase):
    """The game sets "win" when a wave is won and leaves it set while the next waves are fought (seen in an
    event fight of three waves): a win counts only on the last wave with no opponent left."""

    def end(self, game, wave, waves, alive):
        return int(run('printf("%%d", battle_live_end(%d, %d, %d, %d));' % (game, wave, waves, alive)))

    def test_a_win_left_over_from_an_earlier_wave_is_not_the_end(self):
        self.assertEqual(self.end(1, 2, 3, 3), 0)
        self.assertEqual(self.end(1, 2, 3, 0), 0)   # the wave is won, the next one is still to come
        self.assertEqual(self.end(1, 3, 3, 8), 0)   # the last wave has just begun

    def test_a_win_on_the_last_wave(self):
        self.assertEqual(self.end(1, 3, 3, 0), 1)
        self.assertEqual(self.end(1, 1, 1, 0), 1)

    def test_not_over(self):
        self.assertEqual(self.end(0, 1, 1, 0), 0)
        self.assertEqual(self.end(0, 3, 3, 2), 0)

    def test_a_loss_or_a_retreat_is_the_end_in_any_wave(self):
        self.assertEqual(self.end(2, 1, 3, 3), 2)
        self.assertEqual(self.end(3, 2, 3, 3), 3)

    def test_a_value_the_game_does_not_have_is_not_an_end(self):
        self.assertEqual(self.end(7, 1, 1, 0), 0)
        self.assertEqual(self.end(-1, 1, 1, 0), 0)


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Once(unittest.TestCase):
    """In a fight of several waves the game keeps the same fighters in each wave's party (seen in an event fight:
    3 opponents listed as 6 in wave 2): each is read once."""

    def test_a_fighter_met_again_is_known(self):
        out = run('int things[3] = {0}; int order[] = {0, 1, 0, 2, 1}; BattleLiveSeen seen = {0};'
                  'for (int i = 0; i < 5; i++) printf("%d", battle_live_seen(&seen, &things[order[i]]));'
                  'printf(" %d", seen.count);')
        self.assertEqual(out, "00101 3")

    def test_nothing_is_never_new(self):
        out = run('BattleLiveSeen seen = {0}; printf("%d %d", battle_live_seen(&seen, NULL), seen.count);')
        self.assertEqual(out, "1 0")

    def test_past_the_room_everything_counts_as_met(self):
        # No room to remember more: the rest is left out rather than shown twice.
        out = run('static int things[BATTLE_LIVE_SEEN + 2]; BattleLiveSeen seen = {0}; int fresh = 0;'
                  'for (int i = 0; i < BATTLE_LIVE_SEEN + 2; i++) fresh += !battle_live_seen(&seen, &things[i]);'
                  'printf("%d %d", fresh == BATTLE_LIVE_SEEN, seen.count == BATTLE_LIVE_SEEN);')
        self.assertEqual(out, "1 1")


class Hook(unittest.TestCase):
    """The reader runs from Battle Mods' hook in every kind of battle, on Android, and only reads."""

    def test_called_before_the_arena_only_return(self):
        text = (CPP / "battle_mods.c").read_text()
        tick = text[text.index("static void tick(void) {"):]
        call = tick.index("battle_live_tick(record);")
        self.assertLess(call, tick.index("if (!record || refused) return;"))
        self.assertRegex(tick[:call], r"#ifdef __ANDROID__\s*$")

    def test_reads_only(self):
        text = (CPP / "battle_live.c").read_text()
        # No accessor with a value to set (the game's setters take the record and one or two more arguments).
        for name, args in re.findall(r'find\(\w+, "(\w+)", (\d)\)', text):
            self.assertEqual(args, "1", name)
        self.assertNotIn("set_", text)

    def test_each_fighter_is_read_once(self):
        text = (CPP / "battle_live.c").read_text()
        walk = text[text.index("static int read_battle("):text.index("// --- The file")]
        self.assertIn("if (!actor || battle_live_seen(&seen, actor)) continue;", walk)

    def test_built_into_the_library(self):
        build = (root / "android/tools/build_native.sh").read_text()
        for name in ("battle_live.c", "battle_live_format.c"):
            self.assertIn("../android/app/src/main/cpp/" + name, build)

    def test_given_its_paths_beside_the_saves(self):
        java = (root / "android/app/src/main/java/org/veritr1x/bunker/DisplayPatch.java").read_text()
        self.assertIn('battleLivePaths(new File(context.getFilesDir(), "saves/second.on").getPath(), new File(context.getFilesDir(), "saves/battle.now").getPath());', java)
        self.assertIn("private static native void battleLivePaths(String marker, String target);", java)


if __name__ == "__main__":
    unittest.main()
