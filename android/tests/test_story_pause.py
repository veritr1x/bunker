"""Pausing the story to read a line (story_pause.c), against a stand-in for the game (fake_il2cpp.h).

Each letter of a run is one thing that happens: see STEPS. Needs a host C compiler (cc).
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CPP = ROOT / "native"
pytestmark = pytest.mark.skipif(not shutil.which("cc"), reason="needs cc")

GAME = r"""
#include "fake_il2cpp.h"
#include "story_pause.h"
enum { ALIVE = 16, BOX = 96 };
FakeField fields[] = {{"CalculatorPause", "_isPauseRequested", 0}, {"Object", "m_CachedPtr", ALIVE},
                      {"TowerRadioMessageView", "_radioMessageRootCanvas", BOX}, {"StateEventMap", "<CurrentEventMapFiniteStateMachines>k__BackingField", 24},
                      {"TurnbaseFrameCounterController", "_instance", 0}, {"BattleComponent", "_battleContext", 24},
                      {"BattleContext", "_game", 40}, {0}};
static void *events, *battle, *context;
static uint8_t paused, refuse, late, *boxes[2];  // boxes: a message box that shows, and one that does not
static int objects, destroyed, pauses, resumes;
static void *views;
static void *alive(void) { uint8_t *o = calloc(1, 256); AT(o, ALIVE, void *) = o; return o; }
static void *boxed(int value) { uint8_t *o = calloc(1, 32); AT(o, 16, int) = value; return o; }
void static_value(const char *name, void *value) {
    if (!strcmp(name, "_isPauseRequested")) *(uint8_t *)value = paused;
    else *(void **)value = battle;
}
void *invoked(const char *klass, const char *name, void *object, void **args, void **exception) {
    (void)klass;
#define IS(text) !strcmp(name, text)
    if (IS("Pause")) { pauses++; if (!refuse) { paused = 1; boxes[0][200] = boxes[1][200] = 0; } }
    else if (IS("Resume")) {
        resumes++;
        if (*(uint8_t *)args[0] && (!AT(events, 24, void *) || late)) { *exception = events; return NULL; }
        if (!*(uint8_t *)args[0] && AT(events, 24, void *) && !late) abort();  // the scene's events stay paused
        paused = 0;
        boxes[0][200] = 1;
    }
    else if (IS("get_StateEventMap")) return events;
    else if (IS("FindObjectsOfType")) return views;
    else if (IS("get_enabled")) return boxed(((uint8_t *)object)[200]);
    else if (IS("set_enabled")) ((uint8_t *)object)[200] = *(uint8_t *)args[0];
    else if (IS(".ctor")) { AT(object, ALIVE, void *) = object; objects++; }
    else if (IS("AddComponent") || IS("get_transform")) return alive();
    else if (IS("Destroy")) { destroyed++; AT(args[0], ALIVE, void *) = NULL; }
    else if (IS("get_width")) return boxed(1280);
    else if (IS("get_height")) return boxed(720);
    return NULL;
}
int main(int argc, char **argv) {
    (void)argc;
    views = calloc(1, 64);
    AT(views, 24, size_t) = 2;
    for (int i = 0; i < 2; i++) {
        uint8_t *view = alive();
        AT(view, BOX, void *) = boxes[i] = alive();
        ((void **)((uint8_t *)views + 32))[i] = view;
    }
    boxes[0][200] = 1;
    events = alive();
    AT(events, 24, void *) = events;
    battle = alive();  // the last battle's, which the game keeps
    AT(battle, 24, void *) = context = alive();
    if (story_pause_init(resolve, said)) return 1;
    int story = 1;
    for (const char *step = argv[1]; *step; step++) {
        if (*step == 'k') story_pause_key();
        else if (*step == 'o') story_pause_read(1);
        else if (*step == 'c') story_pause_read(0);
        else if (*step == 'P') paused = 1;
        else if (*step == 'G') paused = 0;
        else if (*step == 's') story = 1;
        else if (*step == 'm') story = 0;
        else if (*step == 'x') refuse = 1;
        else if (*step == 'b') AT(context, 40, void *) = context;
        else if (*step == 'e') AT(context, 40, void *) = NULL;
        else if (*step == 't') AT(events, 24, void *) = NULL;
        else if (*step == 'f') late = 1;
        int frames = *step == 'l' ? 40 : 1;
        while (frames--) story_pause_frame(story);
        printf("%c", paused ? '#' : '.');
    }
    printf(" pauses %d resumes %d box %d hidden box %d signs %d", pauses, resumes, boxes[0][200], boxes[1][200], objects / 4 - destroyed);
    return 0;
}
"""


@pytest.fixture(scope="module")
def game(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pause")
    main, exe = folder / "main.c", folder / "pause"
    main.write_text(GAME, encoding="utf-8")
    command = ["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-I", CPP / "ui", "-I", Path(__file__).parent]
    subprocess.run([*map(str, command), "-o", str(exe), str(main), str(CPP / "ui/story_pause.c")], check=True)  # noqa: S603  # fixed test command
    return exe


# k: the key. o, c: the log opens, closes. l: 40 frames pass. -: a frame passes.
# P, G: the game pauses itself, goes on by itself. m, s: a menu shows, the story shows. x: the game refuses to pause.
# b, e: a battle runs, is over. t: the title screen. f: the scene goes while it resumes.
STEPS = {
    "key pauses and goes on": ("-k-k-", ".##..", "pauses 1 resumes 1 box 1 hidden box 0 signs 0"),
    "message box that showed stays, with the sign": ("k-", "##", "pauses 1 resumes 0 box 1 hidden box 0 signs 1"),
    "the log holds while it is open, without the sign": ("-o-", ".##", "pauses 1 resumes 0 box 1 hidden box 0 signs 0"),
    "closing the log goes on": ("-o-c-", ".##..", "pauses 1 resumes 1 box 1 hidden box 0 signs 0"),
    "the log over a pause leaves it, with its sign": ("ko-c-", "#####", "pauses 1 resumes 0 box 1 hidden box 0 signs 1"),
    "key while the log is open does not go on": ("okk", "###", "pauses 1 resumes 0 box 1 hidden box 0 signs 0"),
    "game's own pause is left alone": ("Pk-G-", "###..", "pauses 0 resumes 0 box 1 hidden box 0 signs 0"),
    "game goes on by itself": ("k-G--k", "##...#", "pauses 2 resumes 0 box 1 hidden box 0 signs 1"),
    "nothing in a menu, nor afterwards": ("mk-s-", ".....", "pauses 0 resumes 0 box 1 hidden box 0 signs 0"),
    "nothing in a battle, nor afterwards": ("bk-e-k", ".....#", "pauses 1 resumes 0 box 1 hidden box 0 signs 1"),
    "the log waits for the end of a battle": ("bo-e", "...#", "pauses 1 resumes 0 box 1 hidden box 0 signs 0"),
    "nothing at the title screen": ("tk-", "...", "pauses 0 resumes 0 box 1 hidden box 0 signs 0"),
    "a scene that goes while it resumes": ("kfk-", "##..", "pauses 1 resumes 2 box 1 hidden box 0 signs 0"),
    "the title screen ends the pause": ("ktl", "##.", "pauses 1 resumes 1 box 1 hidden box 0 signs 0"),
    "a screen that flickers by keeps the pause": ("km-s-", "#####", "pauses 1 resumes 0 box 1 hidden box 0 signs 1"),
    "leaving the story ends the pause": ("kml-s", "##...", "pauses 1 resumes 1 box 1 hidden box 0 signs 0"),
    "a game that refuses is not asked again": ("xk---", ".....", "pauses 1 resumes 0 box 1 hidden box 0 signs 0"),
}


@pytest.mark.parametrize("name", STEPS)
def test_pause(game, name):
    steps, shown, end = STEPS[name]
    out = subprocess.run([str(game), steps], check=True, capture_output=True, text=True, timeout=30).stdout  # noqa: S603  # fixed test command
    assert out == f"{shown} {end}"
