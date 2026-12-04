#!/usr/bin/env python3
"""The new player's voice language step: the rules voice_language.c follows each
check (voice_language_step.c). Needs a host C compiler (cc)."""
from pathlib import Path
import shutil, subprocess, tempfile, unittest

root = Path(__file__).resolve().parents[2]
CPP = root / "android/app/src/main/cpp"
SOURCE = CPP / "voice_language_step.c"

# One check per input line: asked name_entry screen choice saved cancel. One output line per check:
# open mark cut voice phase.
MAIN = r"""
#include <stdio.h>
#include "voice_language_step.h"
int main(void) {
    VoiceStep step;
    voice_step_start(&step);
    VoiceSeen s;
    while (scanf("%d %d %d %d %d %d", &s.asked, &s.name_entry, &s.screen, &s.choice, &s.saved, &s.cancel) == 6) {
        VoiceDo d = voice_step(&step, s);
        printf("%d %d %d %d %d\n", d.open, d.mark, d.cut, d.voice, step.phase);
    }
    return 0;
}
"""

WAIT, OPENING, OPEN, DONE = range(4)
ENGLISH, JAPANESE, SETTING_UP = 10, 23, 22  # the global game's voice values; 22 passes by while the screen sets up


def run(checks):
    """Runs the rules over checks (tuples of asked, name_entry, screen, choice, saved, cancel); one result per check."""
    with tempfile.TemporaryDirectory() as tmp:
        main = Path(tmp) / "main.c"
        main.write_text(MAIN)
        exe = Path(tmp) / "step"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(CPP), "-o", str(exe), str(main), str(SOURCE)], check=True)
        text = "\n".join(" ".join(str(v) for v in check) for check in checks) + "\n"
        out = subprocess.run([str(exe)], input=text, check=True, capture_output=True, text=True).stdout
        return [tuple(int(v) for v in line.split()) for line in out.splitlines()]


def settle():
    """The checks while the screen sets itself up: its choice passes through other values meanwhile."""
    return [(0, 0, 1, SETTING_UP, ENGLISH, 0)] * 29 + [(0, 0, 1, ENGLISH, ENGLISH, 0)]


def opened(saved=ENGLISH):
    """Waiting, the name entry comes up, the voice screen appears."""
    return [(0, 0, 0, 0, saved, 0), (0, 1, 0, 0, saved, 0), (0, 0, 0, 0, saved, 0), (0, 0, 1, saved, saved, 0)]


HOST = r"""
#include <stdio.h>
#include "voice_language.h"
static void *none(const char *name) { (void)name; return NULL; }
static void say(const char *line) { puts(line); }
int main(int argc, char **argv) {
    (void)argc;
    printf("init %d\n", voice_language_init(none, say, argv[1], 0));
    printf("prepare %d\n", voice_language_prepare());
    voice_language_frame();
    puts("frame done");
    return 0;
}
"""


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class DesktopHost(unittest.TestCase):
    """A desktop player calls init, prepare and frame itself (start 0), as Windows' frame hook does."""

    def test_a_device_asked_before_needs_nothing_of_the_game(self):
        # Asked before: init loads none of the IL2CPP API, so prepare and frame must not use it.
        with tempfile.TemporaryDirectory() as tmp:
            main, exe, marker = Path(tmp) / "host.c", Path(tmp) / "host", Path(tmp) / "voice_language.asked"
            main.write_text(HOST)
            marker.write_text("")
            subprocess.run(["cc", "-std=gnu11", "-I", str(CPP), "-o", str(exe), str(main), str(CPP / "voice_language.c"),
                            str(SOURCE), "-lpthread"], check=True)
            out = subprocess.run([str(exe), str(marker)], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(out.stdout.splitlines(), ["init 0", "prepare 0", "frame done"])


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class VoiceStep(unittest.TestCase):
    def test_a_device_asked_before_is_not_asked_again(self):
        self.assertEqual(run([(1, 1, 0, 0, ENGLISH, 0), (0, 1, 0, 0, ENGLISH, 0)]), [(0, 0, 0, -1, DONE)] * 2)

    def test_the_name_entry_opens_the_voice_screen_once(self):
        out = run(opened())
        self.assertEqual(out[0], (0, 0, 0, -1, WAIT))
        self.assertEqual(out[1], (1, 1, 0, -1, OPENING))  # asked for, and the device marked
        self.assertEqual(out[2], (0, 0, 0, -1, OPENING))  # not asked for twice while the game opens it
        self.assertEqual(out[3], (0, 0, 1, -1, OPEN))     # cut to the voice choice once it is there

    def test_the_choice_applies_as_it_is_made_and_ok_keeps_it(self):
        checks = opened() + settle() + [(0, 0, 1, JAPANESE, ENGLISH, 0), (0, 0, 1, JAPANESE, JAPANESE, 0),
                                         (0, 0, 0, 0, JAPANESE, 0)]
        out = run(checks)
        settling = out[4:4 + 30]
        self.assertTrue(all(o[3] == -1 for o in settling), "nothing is applied while the screen sets up")
        self.assertEqual(out[-3], (0, 0, 0, JAPANESE, OPEN))  # applied at once: OK then needs no restart
        self.assertEqual(out[-2], (0, 0, 0, -1, OPEN))        # not again
        self.assertEqual(out[-1], (0, 0, 0, -1, DONE))        # OK: the choice stays

    def test_cancel_puts_the_voice_back(self):
        checks = opened() + settle() + [(0, 0, 1, JAPANESE, ENGLISH, 0), (0, 0, 1, JAPANESE, JAPANESE, 1),
                                         (0, 0, 0, 0, JAPANESE, 0)]
        out = run(checks)
        self.assertEqual(out[-1], (0, 0, 0, ENGLISH, DONE))

    def test_cancel_with_no_change_changes_nothing(self):
        out = run(opened() + settle() + [(0, 0, 1, ENGLISH, ENGLISH, 1), (0, 0, 0, 0, ENGLISH, 0)])
        self.assertEqual(out[-1], (0, 0, 0, -1, DONE))

    def test_a_screen_that_never_opens_lets_the_name_entry_go_on(self):
        out = run([(0, 1, 0, 0, ENGLISH, 0)] + [(0, 0, 0, 0, ENGLISH, 0)] * 901)
        self.assertEqual(out[-2][4], OPENING)
        self.assertEqual(out[-1], (0, 0, 0, -1, DONE))


class Wiring(unittest.TestCase):
    """The step is built and started on Android and iOS; the JP game, which has only the Japanese voice, is left alone."""

    def test_android_builds_and_starts_it(self):
        build = (root / "android/tools/build_native.sh").read_text()
        self.assertIn("cpp/voice_language.c", build)
        self.assertIn("cpp/voice_language_step.c", build)
        patch = (CPP / "display_patch.c").read_text()
        self.assertIn("if (!bunker_game_japanese && battle_mods_path[0]) {", patch)
        self.assertIn('"%.*s/voice_language.asked"', patch)
        self.assertIn("voice_language_init(game_symbol, bunker_log, voice_marker, 1)", patch)

    def test_ios_builds_and_starts_it(self):
        build = (root / "ios/tools/build_framework.sh").read_text()
        self.assertIn("cpp/voice_language.c", build)
        self.assertIn("cpp/voice_language_step.c", build)
        display = (root / "ios/launcher/LunarDisplay.m").read_text()
        self.assertIn('@"saves/voice_language.asked"', display)
        self.assertIn("voice_language_init(IL2CPPSymbol, GameLog, voiceMarker.fileSystemRepresentation, 1)", display)

    def test_no_game_code_is_patched(self):
        source = (CPP / "voice_language.c").read_text()
        for word in ("mprotect", "mmap", "__builtin___clear_cache", "dlopen", "0x2ED8178"):
            self.assertNotIn(word, source)
        self.assertIn("__atomic_compare_exchange_n(&game.update->pointer", source)


if __name__ == "__main__":
    unittest.main()
