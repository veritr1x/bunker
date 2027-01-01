"""The story's log and pause on phones and the Switch (story_touch.c): what the log gets of touches, Back and the controller.

Against a stand-in for the game (fake_il2cpp.h) and for the log itself. Needs a host C compiler (cc).
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CPP = ROOT / "native"
pytestmark = pytest.mark.skipif(not shutil.which("cc"), reason="needs cc")

GAME = r"""
#define FAKE_METHODS
#include "fake_il2cpp.h"
#include "ui/story_touch.h"
#include "ui/story_hud.h"
#include "ui/story_log.h"
#include "ui/story_pause.h"
#include "input/controller_actions.h"

typedef struct { float x, y; } Point;
typedef struct { float x, y, z; } Point3;
typedef struct { float x, y, width, height; } Area;
typedef struct { _Alignas(16) uint8_t bytes[128]; } Touch;
FakeField fields[] = {{"Touch", "m_Phase", 16 + 40}, {"Touch", "m_Position", 16 + 4}, {0}};
FakeSignature signatures[] = {{0}};

static int fingers, phase, mouse, key_up, battle, shown, open, lines, updates, game_backs[2];
static Point at = {300, 200};
static Area safe = {0, 0, 1000, 500};
static int width(void *m) { (void)m; return 1000; }
static int height(void *m) { (void)m; return 500; }
static float seconds(void *m) { (void)m; return .25f; }
static int frame_count;
static int frames(void *m) { (void)m; return frame_count; }
static int touches(void *m) { (void)m; return fingers; }
static Touch touch(int index, void *m) {
    Touch t = {0};
    (void)m;
    if (index) abort();
    AT(&t, 40, int) = phase;
    AT(&t, 4, Point) = at;
    return t;
}
static uint8_t button(int which, void *m) { (void)m; return !which && mouse; }
static uint8_t key(int which, void *m) { (void)m; return which == 27 && key_up; }
static uint8_t wrong(const char *name, void *m) { (void)name; (void)m; abort(); }
static Point3 pointer(void *m) { (void)m; return (Point3){7, 8, 0}; }
static Area safe_area(void *m) { (void)m; return safe; }
static void update(void *self, void *m) { (void)self; (void)m; updates++; }
static void in_back(void *self, void *m) { (void)self; (void)m; game_backs[0]++; }
static void out_back(void *self, void *m) { (void)self; (void)m; game_backs[1]++; }

static struct Known { void *pointer; const char *klass, *name; int args; const char *first; } known[] = {
    {(void *)width, "Screen", "get_width", 0, NULL}, {(void *)height, "Screen", "get_height", 0, NULL},
    {(void *)safe_area, "Screen", "get_safeArea", 0, NULL}, {(void *)seconds, "Time", "get_unscaledDeltaTime", 0, NULL},
    {(void *)frames, "Time", "get_frameCount", 0, NULL},
    {(void *)touches, "Input", "get_touchCount", 0, NULL}, {(void *)touch, "Input", "GetTouch", 1, "System.Int32"},
    {(void *)button, "Input", "GetMouseButton", 1, "System.Int32"}, {(void *)pointer, "Input", "get_mousePosition", 0, NULL},
    {(void *)wrong, "Input", "GetKeyUp", 1, "System.String"}, {(void *)key, "Input", "GetKeyUp", 1, "UnityEngine.KeyCode"},
    {(void *)update, "EventMessageTextPlayer", "Update", 0, NULL}, {(void *)in_back, "InGameAndroidBackKey", "Update", 0, NULL},
    {(void *)out_back, "OutGameAndroidBackKey", "Update", 0, NULL}, {0}};
static void *known_methods(void *klass, void **iter) {
    for (struct Known *k = *iter ? (struct Known *)*iter + 1 : known; k->pointer; k++)
        if (!strcmp(k->klass, klass)) return *iter = k;
    return NULL;
}
static const char *known_name(struct Known *k) { return k->name; }
static uint32_t known_count(struct Known *k) { return (uint32_t)k->args; }
static void *known_param(struct Known *k, uint32_t i) { (void)i; return (void *)k->first; }
static void *resolve_touch(const char *name) {
    if (!strcmp(name, "il2cpp_class_get_methods")) return (void *)known_methods;
    if (!strcmp(name, "il2cpp_method_get_name")) return (void *)known_name;
    if (!strcmp(name, "il2cpp_method_get_param_count")) return (void *)known_count;
    if (!strcmp(name, "il2cpp_method_get_param")) return (void *)known_param;
    return resolve(name);
}
void *invoked(const char *klass, const char *name, void *object, void **args, void **exception) {
    (void)klass; (void)name; (void)object; (void)args; (void)exception;
    abort();
}
void static_value(const char *name, void *value) { (void)name; (void)value; abort(); }
/** As the game runs one of its methods: by its MethodInfo. */
static void run(const char *klass) {
    for (struct Known *k = known; k->pointer; k++)
        if (!strcmp(k->klass, klass)) ((void (*)(void *, void *))k->pointer)(k, k);
}

// The log: what it was given in this frame.
static StoryHudInput got;
static float wheel;
static int story_now, folder;
int story_log_init(void *(*r)(const char *), void (*log)(const char *), const char *path) { (void)r; (void)log; folder += !strcmp(path, "saves/dialogue.log"); return 0; }
int story_pause_init(void *(*r)(const char *), void (*log)(const char *)) { (void)r; (void)log; return 0; }
int story_hud_init(void *(*r)(const char *), void (*log)(const char *), const char *path, const char *choices) {
    (void)r; (void)log;
    folder += !strcmp(path, "saves/dialogue.log") && !strcmp(choices, "saves/story_buttons.conf");
    return 0;
}
void story_log_text(void *player) { lines += !strcmp(((struct Known *)player)->klass, "EventMessageTextPlayer"); }
void story_log_tick(void) {}
int story_hud_input(const StoryHudInput *input) { got = *input; return open; }
void story_hud_wheel(float notches) { wheel = notches; }
int story_hud_shown(void) { return shown; }
void story_hud_frame(int story) { story_now = story; }
void story_pause_frame(int story) { if (story != story_now) abort(); }
static int paused;
int story_pause_held(void) { return paused; }
int story_pause_battle(void) { if (!shown) abort(); return battle; }
static const PadPage *page;
void bunker_pad_page(const PadPage *given) { page = given; }

static void frame(void) {
    wheel = 0;
    frame_count++;
    page->frame();
    printf("%d%d%d%d ", got.press, got.held, got.finger, got.back);
}

int main(void) {
    if (story_touch_init(resolve_touch, said, "saves") || folder != 2 || !page) return 1;
    printf("%s", "");
%s
    return 0;
}
"""


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    def result(body):
        folder = tmp_path_factory.mktemp("touch")
        main, exe = folder / "main.c", folder / "touch"
        main.write_text(GAME.replace("%s\n    return 0;", body + "\n    return 0;"), encoding="utf-8")
        command = [
            "cc",
            "-std=gnu11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wno-unused-function",
            "-Wno-psabi",
            "-I",
            CPP,
            "-I",
            Path(__file__).parent,
        ]
        subprocess.run([*map(str, command), "-o", str(exe), str(main), str(CPP / "ui/story_touch.c")], check=True)  # noqa: S603  # fixed test command
        return subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.split()  # noqa: S603  # fixed test command

    return result


# Each frame prints what the log was given: press, held, finger, back.
def test_closed_log_takes_no_input_and_knows_the_screen(run):
    out = run("""
        fingers = 1; key_up = 1; safe = (Area){60, 0, 900, 500};
        frame();
        printf("%d %d %.2f %.0f", got.width, got.height, got.seconds, got.inset);""")
    assert out == ["0000", "1000", "500", "0.25", "60"]


def test_open_log_follows_the_first_finger(run):
    # A finger that was down before the log is no press on it.
    out = run("""
        fingers = 1; phase = 2; open = 1;
        frame(); frame();
        phase = 3; frame(); fingers = 0; frame();
        fingers = 1; phase = 0; frame(); printf("%.0f,%.0f ", got.x, got.y);
        phase = 1; at.y = 260; frame(); printf("%.0f,%.0f ", got.x, got.y);
        phase = 4; frame();""")
    assert out == ["0000", "0110", "0010", "0000", "1110", "300,200", "0110", "300,260", "0010"]


def test_paused_story_is_given_the_taps(run):
    # They bring its buttons back. The game still reads Back itself.
    out = run("""
        fingers = 1; phase = 1; frame(); paused = 1; frame();
        fingers = 0; frame(); fingers = 1; phase = 0; frame(); phase = 3; frame();
        run("InGameAndroidBackKey"); printf("%d %d ", game_backs[0], page->open());
        paused = 0; phase = 1; frame();""")
    assert out == ["0000", "0110", "0000", "1110", "0010", "1", "0", "0000"]


def test_pointer_works_where_there_is_no_finger(run):
    out = run('open = 1; frame(); frame(); mouse = 1; frame(); printf("%.0f,%.0f ", got.x, got.y); frame(); mouse = 0; frame();')
    assert out == ["0000", "0000", "1100", "7,8", "0100", "0000"]


def test_back_is_the_logs_while_it_is_open(run):
    out = run("""
        frame(); run("InGameAndroidBackKey"); run("OutGameAndroidBackKey"); printf("%d%d ", game_backs[0], game_backs[1]);
        open = 1; frame();
        key_up = 1; frame(); run("InGameAndroidBackKey"); run("OutGameAndroidBackKey"); printf("%d%d ", game_backs[0], game_backs[1]);
        key_up = 0; open = 0; frame(); run("InGameAndroidBackKey"); run("OutGameAndroidBackKey"); printf("%d%d ", game_backs[0], game_backs[1]);""")
    assert out == ["0000", "11", "0000", "0001", "11", "0000", "22"]


def test_controller_closes_and_scrolls_it(run):
    out = run("""
        open = 1; frame(); printf("%d ", page->open());
        page->back(); frame(); frame();
        page->scroll(.5f); frame(); printf("%.1f ", wheel);
        frame(); printf("%.1f ", wheel);
        open = 0; frame(); printf("%d", page->open());""")
    assert out == ["0000", "1", "0001", "0000", "0000", "-3.5", "0000", "0.0", "0000", "0"]


def test_every_line_of_the_story_is_handed_on(run):
    assert run('frame(); run("EventMessageTextPlayer"); run("EventMessageTextPlayer"); printf("%d %d", lines, updates);') == [
        "0000",
        "2",
        "2",
    ]


def test_second_run_in_a_frame_does_nothing(run):
    assert run('open = 1; frame(); key_up = 1; page->frame(); printf("%d ", got.back); frame();') == ["0000", "0", "0001"]


def test_battle_is_no_story_once_there_was_a_scene(run):
    # Before the first scene the game cannot be asked yet.
    out = run("""
        battle = 1; frame(); printf("%d ", story_now);
        shown = 1; frame(); printf("%d ", story_now);
        battle = 0; frame(); printf("%d", story_now);""")
    assert out == ["0000", "1", "0000", "0", "0000", "1"]


@pytest.mark.parametrize(
    ("area", "inset"), [("{0, 0, 1000, 500}", "0"), ("{0, 20, 940, 480}", "60"), ("{400, 0, 400, 500}", "125"), ("{0}", "0")]
)
def test_cut_out_moves_the_log_in(run, area, inset):
    assert run(f'safe = (Area){area}; frame(); printf("%.0f", got.inset);') == ["0000", inset]


def test_both_phones_build_and_start_it():
    for script in ("android/tools/build_native.sh", "ios/tools/build_framework.sh"):
        text = (ROOT / script).read_text(encoding="utf-8")
        for name in ("story_touch", "story_hud", "story_log", "story_log_format", "story_pause", "story_voice"):
            assert f"native/ui/{name}.c" in text, (script, name)
    for source in ("native/display_patch.c", "ios/launcher/LunarDisplay.m"):
        text = (ROOT / source).read_text(encoding="utf-8")
        assert 0 < text.index("bunker_button_init(") < text.index("story_touch_init("), source
    for runtime in ("app/android_runtime.py", "ios/python/ios_runtime.py"):
        assert "app.state.story_buttons = True" in (ROOT / runtime).read_text(encoding="utf-8")
