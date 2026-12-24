"""Back to the title screen at once after a change in Pod Programs (title_now.c).

Tested against a stand-in for the game's IL2CPP API: the dialog only for a game that has signed in, never for a marker from before the game started. Needs a host C compiler (cc).
"""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
CPP = ROOT / "android/app/src/main/cpp"

# The game as title_now.c sees it. Commands on stdin, one per line:
#   init          title_now_init with the marker path (argv[1])
#   signed N      DatabaseDefine.User set (1) or not (0)
#   battle N      a battle running (1) or not
#   wait S        S seconds pass
#   tick          a second passes, then title_now_tick
# After each tick: "<dialogs shown> <marker there>".
HOST = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "title_now.h"

static double clock_now = 1000;
int fake_clock_gettime(clockid_t id, struct timespec *t) {
    (void)id;
    t->tv_sec = (time_t)clock_now;
    t->tv_nsec = (long)((clock_now - (double)t->tv_sec) * 1e9);
    return 0;
}

typedef struct { void *pointer; } Method;
static int signed_in, shown;
static char klass, assembly, image, handler, handler_class, game, user;
static struct { char move_title, instance, user, battle_context, game; } fields;
static Method invoke;
static uint8_t component[64], context[64];

static void *domain_get(void) { return &assembly; }
static void **domain_get_assemblies(void *domain, size_t *count) {
    static void *list[1] = {&assembly};
    (void)domain;
    *count = 1;
    return list;
}
static void *assembly_get_image(void *a) { (void)a; return &image; }
static void *class_from_name(void *i, const char *ns, const char *name) { (void)i; (void)ns; (void)name; return &klass; }
static Method *class_get_method_from_name(void *k, const char *name, int args) {
    return k == &handler_class && !strcmp(name, "Invoke") && args == 5 ? &invoke : NULL;
}
static void *class_get_field_from_name(void *k, const char *name) {
    (void)k;
    if (!strcmp(name, "MoveTitleError")) return &fields.move_title;
    if (!strcmp(name, "_instance")) return &fields.instance;
    if (!strcmp(name, "<User>k__BackingField")) return &fields.user;
    if (!strcmp(name, "_battleContext")) return &fields.battle_context;
    if (!strcmp(name, "_game")) return &fields.game;
    return NULL;
}
static size_t field_get_offset(void *f) { return f == &fields.battle_context ? 16 : 24; }
static void field_static_get_value(void *f, void *value) {
    void *v = NULL;
    if (f == &fields.move_title) v = &handler;
    if (f == &fields.instance) v = component;
    if (f == &fields.user) v = signed_in ? &user : NULL;
    memcpy(value, &v, sizeof v);
}
static void runtime_class_init(void *k) { (void)k; }
static void *object_get_class(void *o) { return o == &handler ? &handler_class : NULL; }
static void *string_new(const char *text) { return (void *)text; }
static void *runtime_invoke(Method *m, void *o, void **args, void **exception) {
    if (m == &invoke && o == &handler && !strcmp(args[0], "900000") && !strcmp(args[1], "104000")) shown++;
    *exception = NULL;
    return NULL;
}

static void *resolve(const char *name) {
    static const struct { const char *name; void *fn; } api[] = {
        {"il2cpp_domain_get", (void *)domain_get}, {"il2cpp_domain_get_assemblies", (void *)domain_get_assemblies},
        {"il2cpp_assembly_get_image", (void *)assembly_get_image}, {"il2cpp_class_from_name", (void *)class_from_name},
        {"il2cpp_class_get_method_from_name", (void *)class_get_method_from_name},
        {"il2cpp_class_get_field_from_name", (void *)class_get_field_from_name}, {"il2cpp_field_get_offset", (void *)field_get_offset},
        {"il2cpp_field_static_get_value", (void *)field_static_get_value}, {"il2cpp_runtime_class_init", (void *)runtime_class_init},
        {"il2cpp_object_get_class", (void *)object_get_class}, {"il2cpp_string_new", (void *)string_new},
        {"il2cpp_runtime_invoke", (void *)runtime_invoke},
    };
    for (size_t i = 0; i < sizeof api / sizeof *api; i++) if (!strcmp(api[i].name, name)) return api[i].fn;
    return NULL;
}
static void say(const char *line) { fprintf(stderr, "%s\n", line); }

int main(int argc, char **argv) {
    (void)argc;
    *(void **)(component + 16) = context;
    char command[16];
    int value;
    while (scanf("%15s", command) == 1) {
        if (!strcmp(command, "init")) printf("init %d\n", title_now_init(resolve, say, argv[1]));
        else if (!strcmp(command, "signed") && scanf("%d", &value) == 1) signed_in = value;
        else if (!strcmp(command, "battle") && scanf("%d", &value) == 1) *(void **)(context + 24) = value ? &game : NULL;
        else if (!strcmp(command, "wait") && scanf("%d", &value) == 1) clock_now += value;
        else if (!strcmp(command, "tick")) {
            clock_now += 1.5;
            title_now_tick();
            printf("%d %d\n", shown, access(argv[1], F_OK) == 0);
        }
        fflush(stdout);
    }
    return 0;
}
"""


@pytest.fixture(scope="class")
def title_host():
    tmp = tempfile.TemporaryDirectory()
    try:
        main, exe = Path(tmp.name) / "host.c", Path(tmp.name) / "host"
        main.write_text(HOST)
        subprocess.run(  # noqa: S603 - fixed argv of local C test build
            [  # noqa: S607 - cc resolved from PATH via skipif
                "cc",
                "-std=gnu11",
                "-Wall",
                "-Werror",
                "-Dclock_gettime=fake_clock_gettime",
                "-I",
                str(CPP),
                "-o",
                str(exe),
                str(main),
                str(CPP / "title_now.c"),
            ],
            check=True,
        )
        yield SimpleNamespace(tmp=tmp, exe=exe)
    finally:
        tmp.cleanup()


@pytest.fixture
def title_game(title_host):
    marker = Path(title_host.tmp.name) / "title.now"
    marker.unlink(missing_ok=True)
    try:
        yield SimpleNamespace(exe=title_host.exe, marker=marker)
    finally:
        marker.unlink(missing_ok=True)


@pytest.mark.skipif(not shutil.which("cc") or os.name == "nt", reason="needs a POSIX C toolchain")
class TestTitleNow:
    def run_game(self, game, *steps):
        """Runs the game's steps; "mark" and "unmark" write and remove the marker as Lunar Tear does.

        One (dialogs shown, marker there) per tick.
        """
        proc = subprocess.Popen(  # noqa: S603 - fixed argv of the test's own binary
            [str(game.exe), str(game.marker)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        out = []
        for step in steps:
            if step == "mark":
                game.marker.write_text("")
            elif step == "unmark":
                game.marker.unlink(missing_ok=True)
            else:
                proc.stdin.write(step + "\n")
                proc.stdin.flush()
                if step == "init":
                    assert proc.stdout.readline().split() == ["init", "0"]
                elif step == "tick":
                    shown, there = proc.stdout.readline().split()
                    out.append((int(shown), bool(int(there))))
        self.log = proc.communicate()[1]
        return out

    def test_a_signed_in_game_goes_back_at_once(self, title_game):
        out = self.run_game(title_game, "init", "signed 1", "tick", "mark", "tick")
        assert out == [(0, False), (1, False)]
        assert "Title now: back to the title screen" in self.log

    def test_a_marker_from_before_the_game_started_is_removed_unshown(self, title_game):
        # The player's log: Pod Programs changed, then the game started and showed
        # "Refresh / unknown" on its splash screen.
        title_game.marker.write_text("")
        out = self.run_game(title_game, "init", "tick", "signed 1", "tick")
        assert not title_game.marker.exists()
        assert out == [(0, False), (0, False)]

    def test_nothing_before_the_game_has_signed_in(self, title_game):
        out = self.run_game(title_game, "init", "mark", "tick", "tick", "tick")
        assert out == [(0, True)] * 3  # left for Lunar Tear: signing in ends the return

    def test_a_change_while_starting_ends_with_the_sign_in(self, title_game):
        out = self.run_game(title_game, "init", "mark", "tick", "unmark", "signed 1", "tick")
        assert out == [(0, True), (0, False)]

    def test_after_a_battle(self, title_game):
        out = self.run_game(title_game, "init", "signed 1", "battle 1", "mark", "tick", "tick", "battle 0", "tick")
        assert out == [(0, True), (0, True), (1, False)]


class TestWiring:
    """Android, iOS and the desktop players (reincomp) start it with the marker beside the saves."""

    def test_android_and_ios_start_it(self):
        assert "cpp/title_now.c" in (ROOT / "android/tools/build_native.sh").read_text()
        assert "title_now_init(game_symbol, bunker_log, title_marker)" in (CPP / "display_patch.c").read_text()
        assert "cpp/title_now.c" in (ROOT / "ios/tools/build_framework.sh").read_text()
        assert '@"saves/title.now"' in (ROOT / "ios/launcher/LunarDisplay.m").read_text()
