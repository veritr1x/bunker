"""The pause and log buttons beside SKIP and AUTO, and the log they open (story_hud.c), against a stand-in for the game.

Each letter of a run is one thing that happens: see STEPS. Needs a host C compiler (cc).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CPP = ROOT / "native"
pytestmark = pytest.mark.skipif(not shutil.which("cc"), reason="needs cc")

GAME = r"""
#define FAKE_METHODS
#define FAKE_OBJECT 2048
#include "fake_il2cpp.h"
#include "story_hud.h"
#include "story_pause.h"
#include <math.h>

// An object of the scene: a GameObject and its components are one. What the module reads by offset comes first.
enum { ALIVE = 16, FLAG = 32, OTHER = 40, BUTTON = 48, MASTER = 56, ENABLED = 57, ANIMATOR = 64, SHOWN = 72, TEXT = 80, LINES = 88, TAP = 96, BOX = 104, SIZE = 1024 };
typedef struct {
    uint8_t head[SIZE];
    void *parent, *action, *texture;
    const char *name, *text;
    float place[2], size[2], alpha;
    int active, state, gone;
} Thing;
FakeField fields[] = {{"CalculatorPause", "_isPauseRequested", 0}, {"Object", "m_CachedPtr", ALIVE}, {"TowerRadioMessageView", "_radioMessageRootCanvas", BOX},
    {"StateEventMap", "<CurrentEventMapFiniteStateMachines>k__BackingField", 24}, {"TurnbaseFrameCounterController", "_instance", 0},
    {"BattleComponent", "_battleContext", 24}, {"BattleContext", "_game", 40},
    {"RecollectionMenuAction", "_menuButton", BUTTON}, {"RecollectionMenuAction", "_isEnabled", ENABLED}, {"RecollectionMenuAction", "_masterEnabled", MASTER},
    {"AutoRunButtonAction", "_autoRunButton", BUTTON}, {"AutoRunButtonAction", "_animator", ANIMATOR}, {"AutoRunButtonAction", "_isVisible", SHOWN},
    {"AutoRunButtonAction", "kHashAnimationIn", 0}, {"DarkButton", "_onChangeEnable", FLAG}, {"DarkButton", "_isCheckOtherState", OTHER},
    {"Delegate", "method_ptr", 24}, {"Delegate", "m_target", 40}, {"Delegate", "method", 48}, {"TowerRadioMessageView", "_eventMessageTextPlayer", TEXT},
    {"EventMessageTextPlayer", "_playingTextParameters", LINES}, {"EventMessageTextPlayer", "_messageTap", TAP}, {0}};

// The methods the game has, with the overloads that must not be taken.
FakeSignature signatures[] = {
    {"FindObjectOfType", 1, "System.Type"}, {"Instantiate", 1, "T"}, {"Instantiate", 1, "UnityEngine.Object"}, {"Destroy", 1, "UnityEngine.Object"},
    {"set_name", 1, NULL}, {"get_gameObject", 0, NULL}, {"get_transform", 0, NULL}, {".ctor", 1, "System.String"}, {"SetActive", 1, NULL},
    {"GetComponentsInternal", 6, NULL}, {"GetComponent", 1, "System.Type"}, {"AddComponent", 1, "System.Type"}, {"get_layer", 0, NULL},
    {"set_layer", 1, NULL}, {"get_parent", 0, NULL}, {"SetParent", 2, "UnityEngine.Transform"},
    {"TransformPoint", 1, "UnityEngine.Vector3"}, {"InverseTransformPoint", 1, "UnityEngine.Vector3"}, {"get_rect", 0, NULL},
    {"get_anchoredPosition", 0, NULL}, {"set_anchoredPosition", 1, NULL}, {"set_anchorMin", 1, NULL}, {"set_anchorMax", 1, NULL},
    {"set_pivot", 1, NULL}, {"set_sizeDelta", 1, NULL}, {"set_renderMode", 1, NULL}, {"set_sortingOrder", 1, NULL}, {"set_color", 1, NULL},
    {"set_raycastTarget", 1, NULL}, {"set_texture", 1, NULL}, {"set_alpha", 1, NULL}, {".ctor", 4, "System.Int32"},
    {"SetPixels32", 1, NULL}, {"Apply", 2, NULL}, {"get_font", 0, NULL}, {"set_font", 1, NULL}, {"set_fontSize", 1, NULL},
    {"set_enableWordWrapping", 1, NULL}, {"set_alignment", 1, NULL}, {"set_text", 1, NULL}, {"set_lineSpacing", 1, NULL},
    {"GetPreferredValues", 2, "System.String"}, {"GetPreferredValues", 2, "System.Single"}, {"RegisterTapEvent", 1, NULL}, {"RegisterOnChangeEnableEvent", 1, NULL},
    {"UnRegisterOnChangeEnableEvent", 0, NULL}, {"set_IsEnable", 1, NULL}, {"Play", 2, "System.Int32"},
    {"GetCurrentAnimatorStateInfo", 1, NULL}, {"get_unscaledTime", 0, NULL}, {"GetMouseButtonDown", 1, NULL}, {"get_touchCount", 0, NULL},
    {"SetEnable", 1, NULL}, {"get_InvisibleSkipButton", 0, NULL}, {0}};

static Thing *skip, *automatic, *box, *events, *made[2], *things[16384];
static int count, broken, hidden_skip, paused, layer = 5;
static float now;
static const char *shown_text;

static Thing *thing(const char *name, void *parent) {
    Thing *t = calloc(1, sizeof *t);
    AT(t, ALIVE, void *) = t;
    t->name = name;
    t->parent = parent;
    t->active = 1;
    t->alpha = 1;
    things[count++] = t;
    return t;
}
static void *boxed(const void *value, size_t size) { uint8_t *o = calloc(1, 64); memcpy(o + 16, value, size); return o; }
static void *number(float value) { return boxed(&value, sizeof value); }
static void *whole(int value) { return boxed(&value, sizeof value); }
static void *pair(const float *value) { return boxed(value, 8); }
static void *list(Thing *item) { uint8_t *o = calloc(1, 64); AT(o, 24, size_t) = item ? 1 : 0; AT(o, 32, void *) = item; return o; }
static Thing *named(const char *name) {
    for (int i = count; i--;) if (!things[i]->gone && !strcmp(things[i]->name, name)) return things[i];
    return NULL;
}
void static_value(const char *name, void *value) {
    if (!strcmp(name, "_isPauseRequested")) *(uint8_t *)value = (uint8_t)paused;
    else if (!strcmp(name, "kHashAnimationIn")) *(int *)value = 7;
    else *(void **)value = NULL;
}
void *invoked(const char *klass, const char *name, void *object, void **args, void **exception) {
    Thing *t = object;
#define IS(text) !strcmp(name, text)
    if (broken && IS("GetComponentsInternal")) { *exception = events; return NULL; }
    if (IS("Pause")) paused = 1;
    else if (IS("Resume")) paused = 0;
    else if (IS("get_StateEventMap")) return events;
    else if (IS("FindObjectsOfType")) return list(NULL);
    else if (IS("get_width")) return whole(1280);
    else if (IS("get_height")) return whole(720);
    else if (IS("get_unscaledTime")) return number(now);
    else if (IS("get_InvisibleSkipButton")) return whole(hidden_skip);
    else if (IS("GetMouseButtonDown") || IS("get_touchCount")) return whole(0);
    else if (IS("FindObjectOfType")) {
        Thing *found = !strcmp(args[0], "RecollectionMenuAction") ? skip : !strcmp(args[0], "AutoRunButtonAction") ? automatic : box;
        return found && !found->gone ? found : NULL;
    }
    else if (IS("Instantiate")) return thing("copy", NULL);
    else if (IS("Destroy")) {
        for (int i = 0; i < count; i++)
            for (Thing *up = things[i]; up; up = up->parent)
                if (up == args[0]) { things[i]->gone = 1; AT(things[i], ALIVE, void *) = NULL; break; }
    }
    else if (IS("set_name")) { t->name = args[0]; made[!strcmp(t->name, "story_log_button")] = t; }
    else if (IS(".ctor")) {
        AT(t, ALIVE, void *) = t;
        if (!strcmp(klass, "GameObject")) { t->name = args[0]; t->active = 1; things[count++] = t; }
    }
    else if (IS("AddComponent")) return t;
    else if (IS("GetComponentsInternal")) return list(t);
    else if (IS("GetComponent")) return NULL;
    else if (IS("get_gameObject") || IS("get_transform")) return t;
    else if (IS("get_layer")) return whole(layer);
    else if (IS("set_layer")) { if (*(int *)args[0] != layer) abort(); }
    else if (IS("get_parent")) return t->parent ? t->parent : t;
    else if (IS("SetParent")) t->parent = args[0];
    else if (IS("SetActive")) { t->active = *(uint8_t *)args[0]; AT(t, FLAG, void *) = NULL; }
    else if (IS("get_anchoredPosition")) return pair((float[]){-16, -16});
    else if (IS("set_anchoredPosition")) memcpy(t->place, args[0], 8);
    else if (IS("set_sizeDelta")) memcpy(t->size, args[0], 8);
    else if (IS("get_rect")) return boxed((float[]){-667, -375, 1334, 750}, 16);
    else if (IS("TransformPoint") || IS("InverseTransformPoint")) return boxed((float[]){0, 100, 0}, 12);
    else if (IS("set_alpha")) t->alpha = *(float *)args[0];
    else if (IS("set_texture")) t->texture = args[0];
    else if (IS("set_text")) t->text = shown_text = strdup(args[0]);
    else if (IS("get_font")) return t;
    else if (IS("GetPreferredValues")) {
        int lines = 1;
        for (const char *c = t->text; *c; c++) lines += *c == '\n';
        return pair((float[]){100, (float)lines * 40});
    }
    else if (IS("RegisterTapEvent")) t->action = args[0];
    else if (IS("RegisterOnChangeEnableEvent")) AT(t, FLAG, void *) = args[0];
    else if (IS("SetEnable")) AT(t, ENABLED, uint8_t) = *(uint8_t *)args[0];
    else if (IS("GetCurrentAnimatorStateInfo")) return whole(t->state);
    else if (IS("Play")) t->state = *(int *)args[0];
    return NULL;
}

static int placed(Thing *button) { return button && !button->gone && button->place[1] < 0; }
static void hide(const char *path, const char *lines) { FILE *file = fopen(path, "w"); fputs(lines, file); fclose(file); }
static int ready(Thing *button) { return button && !button->gone && button->active && button->alpha > 0 && AT(button, FLAG, void *) && !AT(button, OTHER, uint8_t); }
static void tap(int i) { if (ready(made[i])) AT(made[i], FLAG, void *) = NULL; }

int main(int argc, char **argv) {
    (void)argc;
    events = thing("events", NULL);
    AT(events, 24, void *) = events;
    Thing *all = thing("all", NULL);
    if (strchr(argv[2], '/')[1] == 's') {
        skip = thing("skip", all);
        AT(skip, BUTTON, void *) = thing("skip button", all);
        AT(skip, MASTER, uint8_t) = 1;
    } else {
        automatic = thing("auto", all);
        AT(automatic, BUTTON, void *) = thing("auto button", all);
        AT(automatic, ANIMATOR, void *) = thing("auto root", all);
        box = thing("box", all);
        Thing *player = thing("player", all);
        AT(box, TEXT, void *) = player;
        AT(player, TAP, void *) = thing("message", all);
    }
    if (story_pause_init(resolve, said) || story_hud_init(resolve, said, argv[1], argv[3])) return 1;
    int story = 1;
    StoryHudInput in = {.width = 1280, .height = 720, .seconds = 1 / 60.f, .x = 640, .y = 300};
    for (const char *step = argv[2]; *step != '/'; step++) {
        int frames = 1, covered = 0, wheel = 0;
        in.press = in.back = in.choose = 0;
        switch (*step) {
        case 'p': tap(0); break;
        case 'l': tap(1); break;
        case 'k': story_pause_key(); break;
        case 'x': in.press = in.held = 1; in.x = 1242; in.y = 682; break;
        case 'o': in.press = in.held = 1; in.x = 100; in.y = 300; break;
        case 'i': in.press = in.held = 1; in.x = 640; in.y = 300; break;
        case 'd': in.y -= 200; break;
        case 'u': in.held = in.buttons = 0; break;
        case 'B': in.back = in.buttons = 1; break;
        case 'w': wheel = 1; break;
        case 'j': in.choose = 1; break;
        case 'm': story = 0; frames = 60; break;
        case 's': story = 1; break;
        case 'g': paused = 0; break;
        case 'A': AT(automatic, SHOWN, uint8_t) = 1; break;
        case 'a': AT(automatic, SHOWN, uint8_t) = 0; break;
        case 't': { Thing *player = AT(box, TEXT, void *); AT(player, LINES, void *) = player; break; }
        case 'q': { Thing *player = AT(box, TEXT, void *); AT(player, LINES, void *) = NULL; break; }
        case 'E': AT(skip, ENABLED, uint8_t) = 1; frames = 20; break;
        case 'h': tap(0); AT(skip, ENABLED, uint8_t) = 0; break;
        case 'b': tap(0); AT(skip, ENABLED, uint8_t) = 1; break;
        case 'e': AT(skip, ENABLED, uint8_t) = 0; break;
        case 'H': hidden_skip = 1; break;
        case 'G': { Thing *host = skip ? skip : automatic; host->gone = 1; AT(host, ALIVE, void *) = NULL; break; }
        case 'X': broken = 1; break;
        case '1': hide(argv[3], "hide_pause=on\n"); frames = 40; break;
        case '2': hide(argv[3], "hide_log=on\n"); frames = 40; break;
        case '3': hide(argv[3], "hide_log=on\nhide_pause=on\n"); frames = 40; break;
        case '0': remove(argv[3]); frames = 40; break;
        case '5': frames = 300; break;
        }
        while (frames--) {
            now += 1 / 60.f;
            covered = story_hud_input(&in);
            if (wheel && covered) story_hud_wheel(1);
            story_hud_frame(story);
            story_pause_frame(story);
        }
        Thing *log = named("story_log");
        printf("%c", log ? '#' : covered ? '+' : paused ? '=' : ready(made[0]) && ready(made[1]) ? '|' : ready(made[0]) ? 'P' : ready(made[1]) ? 'L' : '.');
    }
    Thing *text = named("text");
    printf(" buttons %d skip %d", ready(made[0]) && ready(made[1]), skip ? AT(skip, ENABLED, uint8_t) : -1);
    for (int i = 0; i < 2; i++) if (placed(made[i])) printf("%s%.0f,%.0f", i && placed(made[0]) ? " " : " at ", made[i]->place[0], made[i]->place[1]);
    if (text) printf(" down %.0f", text->place[1]);
    printf("\n%s", text ? text->text : "");
    return 0;
}
"""


@pytest.fixture(scope="module")
def game(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hud")
    main, exe = folder / "main.c", folder / "hud"
    main.write_text(GAME, encoding="utf-8")
    command = ["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-I", CPP / "ui", "-I", Path(__file__).parent]
    sources = [CPP / "ui" / f"{name}.c" for name in ("story_hud", "story_pause", "story_log_format")]
    subprocess.run([*map(str, command), "-o", str(exe), str(main), *map(str, sources), "-lm"], check=True)  # noqa: S603  # fixed test command
    return exe


# /s: a story scene, with SKIP. /c: the Cage, with AUTO. 5: five seconds pass. -: a frame passes. k: the pause key.
# p, l: a tap on the pause button, the log button. x: a press on the log's X. o, i: one beside its lines, on them.
# j: A or Enter. d: the finger moves down. u: everything is let go. B: Esc or B. w: a notch of the wheel. E, e: SKIP shows, is gone.
# A, a: the same for AUTO. H: this scene must not be skipped. h, b: a tap on the pause
# button that hides SKIP, or brings it. t, q: somebody speaks, falls silent. m: a menu for a second.
# 1, 2, 3, 0: Mods hides the pause button, LOG, both, neither. g: the game goes on by itself. G: the scene goes. X: the game's classes do not answer.
# Shown after each: | the buttons, P or L only that one, . no buttons, = paused, # the log, + the log closed and its press still kept from the game.
SCENE, CAGE, UNDER = "at -224,-16 -120,-16", "at -224,-16 -120,-16", "at -120,-309 -16,-309"
STEPS = {
    "pause button pauses and goes on": ("5Epp/s", "||=|", f"buttons 1 skip 1 {SCENE}"),
    "tap that hides SKIP counts": ("5Eh-/s", "||==", f"buttons 1 skip 1 {SCENE}"),
    "tap that brings SKIP does not": ("5b-/s", "|||", f"buttons 1 skip 1 {SCENE}"),
    "button that faded out takes no tap": ("5p/s", "||", f"buttons 1 skip 0 {SCENE}"),
    "paused, SKIP stays in view": ("5k-/s", "|==", f"buttons 1 skip 1 {SCENE}"),
    "going on, SKIP is let go": ("5k-k-/s", "|==||", f"buttons 1 skip 0 {SCENE}"),
    "scene without a skip gets none": ("H5k-/s", ".|==", f"buttons 1 skip 0 {SCENE}"),
    "log opens and its X closes it": ("5Elxu/s", "||#+|", f"buttons 1 skip 1 {SCENE}"),
    "Esc closes it, and is kept until it is up": ("5ElB-u/s", "||#++|", f"buttons 1 skip 1 {SCENE}"),
    "press beside the lines closes it": ("5Elou-/s", "||##+|", f"buttons 1 skip 1 {SCENE}"),
    "press on the lines does not": ("5Eliu-/s", "||####", f"buttons 1 skip 1 {SCENE} down 2376"),
    "drag scrolls, also from beside the lines": ("5Elodu-/s", "||#####", f"buttons 1 skip 1 {SCENE} down 2176"),
    "wheel scrolls": ("5Elw5/s", "||###", f"buttons 1 skip 1 {SCENE} down 2292"),
    "key does not end the pause under the log": ("5Elk-xu/s", "||###+|", f"buttons 1 skip 1 {SCENE}"),
    "story paused before stays paused after": ("5Eplxu/s", "||=#+=", f"buttons 1 skip 1 {SCENE}"),
    "story that goes on by itself closes the log": ("5Elg--/s", "||##+|", f"buttons 1 skip 1 {SCENE}"),
    "menu closes the log": ("5Elm/s", "||#|", f"buttons 1 skip 1 {SCENE}"),
    "scene that goes takes its buttons": ("5EG5/s", "||..", "buttons 0 skip 1"),
    "log outlives the scene's button": ("5ElG5/s", "||###", "buttons 0 skip 1 down 2376"),
    "game that refuses has no buttons, and the key": ("X5k-/s", "..==", "buttons 0 skip 0"),
    "without the pause button": ("15E/s", "LLL", "buttons 0 skip 1 at -120,-16"),
    "LOG alone opens the log": ("15Elxu/s", "LLL#+L", "buttons 0 skip 1 at -120,-16"),
    "without LOG": ("25Ep/s", "PPP=", "buttons 0 skip 1 at -120,-16"),
    "without either, the key pauses": ("35Ek/s", "...=", "buttons 0 skip 1"),
    "hidden and back while the game runs": ("5E1230/s", "||LP.|", f"buttons 1 skip 1 {SCENE}"),
    "hidden while paused, SKIP is let go": ("5k-3k/s", "|===.", "buttons 0 skip 0"),
    "pause button hidden while paused": ("5k-1-/s", "|====", "buttons 0 skip 1 at -120,-16"),
    "LOG hidden while the log is open": ("5El2xu/s", "||##+P", "buttons 0 skip 1 at -120,-16"),
    "Cage: without the pause button": ("15A/c", "..L", "buttons 0 skip -1 at -120,-16"),
    "Cage: LOG alone under the message box": ("15t/c", "..L", "buttons 0 skip -1 at -16,-309"),
    "Cage: pause alone under the message box": ("25t/c", "..P", "buttons 0 skip -1 at -16,-309"),
    "Cage: with AUTO": ("5Aa5/c", ".||.", f"buttons 0 skip -1 {CAGE}"),
    "Cage: for a while after a press": ("5j--5/c", ".|||.", f"buttons 0 skip -1 {CAGE}"),
    "Cage: pause button": ("5A--p/c", ".|||=", f"buttons 1 skip -1 {CAGE}"),
    "Cage: paused, they stay": ("5k5/c", ".==", f"buttons 1 skip -1 {CAGE}"),
    "Cage: under the message box": ("5t/c", ".|", f"buttons 1 skip -1 {UNDER}"),
    "Cage: gone when nobody speaks": ("5tq5/c", ".||.", f"buttons 0 skip -1 {UNDER}"),
    "Cage: back at once while AUTO shows": ("5At5q5/c", ".|||||", f"buttons 1 skip -1 {CAGE}"),
    "Cage: back beside AUTO": ("5tq5A/c", ".||.|", f"buttons 1 skip -1 {CAGE}"),
}


@pytest.fixture
def log(tmp_path):
    path = tmp_path / "dialogue.log"
    rows = [{"t": 1796218061416, "who": "Mama" if n % 2 else "", "text": f"Line {n}."} for n in range(30)]
    path.write_text("".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows), encoding="utf-8", newline="\n")
    return path


@pytest.mark.parametrize("name", STEPS)
def test_buttons_and_log(game, log, name):
    steps, shown, end = STEPS[name]
    done = subprocess.run([str(game), str(log), steps, str(log.with_name("story_buttons.conf"))], capture_output=True, check=False)  # noqa: S603  # fixed test command
    first = done.stdout.decode("utf-8").splitlines()[0]
    assert (done.returncode, first) == (0, f"{shown} {end}"), done.stderr.decode("utf-8")


def test_log_shows_the_lines_with_their_speakers(game, log):
    done = subprocess.run([str(game), str(log), "5El/s", str(log.with_name("none"))], capture_output=True, check=True)  # noqa: S603  # fixed test command
    _, _, text = done.stdout.decode("utf-8").replace("\r\n", "\n").partition("\n")
    assert text.startswith("Line 0.\n")
    assert text.endswith("<color=#C7B684>Mama</color></size>\nLine 29.")


def test_log_without_lines_opens_and_closes(game, tmp_path):
    done = subprocess.run([str(game), str(tmp_path / "none"), "5Elxu/s", str(tmp_path / "none")], capture_output=True, check=True)  # noqa: S603  # fixed test command
    assert done.stdout.decode("utf-8").split()[0] == "||#+|"
