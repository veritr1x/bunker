#!/usr/bin/env python3
"""The per-frame entry of controller_actions.c for hosts that call it themselves (Windows and Linux
players) in place of the EventSystem.Update hook. Runs against a game that has no classes: what is
checked is that presses are taken, dropped or ignored at the right time. Needs a host C compiler (cc)."""
from pathlib import Path
import shutil, subprocess, tempfile, unittest

CPP = Path(__file__).resolve().parents[2] / "android/app/src/main/cpp"

# A game with nothing in it: every lookup finds nothing, and each lookup of a class is counted.
HARNESS = r'''
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stddef.h>
#include "controller_actions.h"
static int lookups, domains;
static void *domain_get(void) { ++domains; return (void *)1; }
static void *one_assembly[] = {(void *)2};
static void **domain_get_assemblies(void *d, size_t *n) { (void)d; *n = 1; return one_assembly; }
static void *assembly_get_image(void *a) { (void)a; return (void *)3; }
static void *class_from_name(void *i, const char *ns, const char *name) { (void)i; (void)ns; (void)name; ++lookups; return NULL; }
static void *nothing(void) { return NULL; }
static uintptr_t zero(void) { return 0; }
static void *resolve(const char *name) {
    if (!strcmp(name, "il2cpp_domain_get")) return (void *)domain_get;
    if (!strcmp(name, "il2cpp_domain_get_assemblies")) return (void *)domain_get_assemblies;
    if (!strcmp(name, "il2cpp_assembly_get_image")) return (void *)assembly_get_image;
    if (!strcmp(name, "il2cpp_class_from_name")) return (void *)class_from_name;
    if (!strcmp(name, "il2cpp_array_length") || !strcmp(name, "il2cpp_array_object_header_size")) return (void *)zero;
    return (void *)nothing;
}
static void *missing(const char *name) { (void)name; return NULL; }
int main(void) {
%s
return 0; }
'''


def run(body):
    with tempfile.TemporaryDirectory() as tmp:
        main = Path(tmp) / "main.c"
        main.write_text(HARNESS % body)
        exe = Path(tmp) / "frame"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-Wno-unused-function", "-I", str(CPP), "-o", str(exe), str(main),
                        str(CPP / "controller_actions.c"), str(CPP / "controller_rules.c"), "-lm"], check=True)
        return subprocess.run([str(exe)], check=True, capture_output=True, text=True, cwd=tmp).stdout.split()


@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Frame(unittest.TestCase):
    def test_a_frame_before_prepare_or_with_no_game_api_does_nothing(self):
        out = run('bunker_pad_frame(NULL, 0); bunker_pad_prepare(missing); bunker_pad_frame(NULL, 0);'
                  'bunker_pad_request(PAD_BTN_X); bunker_pad_frame(NULL, 0); printf("%d %d", lookups, domains);')
        self.assertEqual(out, ["0", "0"])

    def test_the_first_frame_makes_presses_count_and_a_press_is_acted_on_once(self):
        # A press looks the game's classes up; with no press waiting a frame looks nothing up.
        out = run('bunker_pad_prepare(resolve); bunker_pad_request(PAD_BTN_X); bunker_pad_frame(NULL, 0); int early = lookups;'
                  'bunker_pad_request(PAD_BTN_X); bunker_pad_frame(NULL, 0); int first = lookups;'
                  'bunker_pad_frame(NULL, 0); printf("%d %d %d", early, first > 0, lookups - first);')
        self.assertEqual(out, ["0", "1", "0"])  # before the first frame a press is not taken, as on the phones

    def test_a_covered_frame_drops_what_is_waiting(self):
        out = run('bunker_pad_prepare(resolve); bunker_pad_frame(NULL, 0);'
                  'bunker_pad_request(PAD_BTN_X); bunker_pad_frame(NULL, 1); int covered = lookups;'
                  'bunker_pad_frame(NULL, 0); printf("%d %d", covered, lookups);')
        self.assertEqual(out, ["0", "0"])

    def test_a_covered_frame_does_not_watch_the_screen_either(self):
        out = run('bunker_pad_prepare(resolve); bunker_pad_frame(NULL, 0); PadState s; bunker_pad_state(&s);'
                  'bunker_pad_frame(NULL, 1); int covered = lookups; bunker_pad_frame(NULL, 0); printf("%d %d", covered, lookups > 0);')
        self.assertEqual(out, ["0", "1"])  # asking for the state keeps the game side watching, but not under a cover

    def test_state_still_answers(self):
        out = run('bunker_pad_prepare(resolve); bunker_pad_frame(NULL, 0); PadState s = {9, 9, 9, 9, 9}; bunker_pad_state(&s);'
                  'printf("%d %d %d", s.screen, s.park, s.walking);')
        self.assertEqual(out, [out[0], "0", "0"])
        self.assertIn(out[0], {"0", "1", "2"})


if __name__ == "__main__":
    unittest.main()
