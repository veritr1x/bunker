"""The pause and log buttons beside SKIP and AUTO, the log they open (story_hud.c) and its voices (story_voice.c).

They run against a stand-in for the game. Each letter of a run is one thing that happens: see STEPS. Needs a host C compiler (cc).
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
enum { ALIVE = 16, FLAG = 32, OTHER = 40, BUTTON = 48, MASTER = 56, ENABLED = 57, ANIMATOR = 64, SHOWN = 72, TEXT = 80, LINES = 88, TAP = 96, BOX = 104, LAID_OUT = 112,
    VOICE = 120, LINKS = 128, LINK_COUNT = 136, LETTERS = 144, SIZE = 1024 };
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
    {"EventMessageTextPlayer", "_playingTextParameters", LINES}, {"EventMessageTextPlayer", "_messageTap", TAP},
    {"TextMeshProUGUI", "m_textInfo", LAID_OUT}, {"TMP_TextInfo", "linkInfo", LINKS}, {"TMP_TextInfo", "linkCount", LINK_COUNT},
    {"TMP_TextInfo", "characterInfo", LETTERS}, {"TMP_LinkInfo", "linkTextfirstCharacterIndex", 16}, {"TMP_LinkInfo", "linkTextLength", 20},
    {"TMP_CharacterInfo", "ascender", 16}, {"TMP_CharacterInfo", "descender", 20}, {"AudioManager", "_audioSourceVoice", VOICE},
    {"AudioManager", "VoiceVolume", 0}, {0}};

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
    {"GetCurrentAnimatorStateInfo", 1, NULL}, {"get_unscaledTime", 0, NULL}, {"GetSiblingIndex", 0, NULL}, {"SetSiblingIndex", 1, NULL},
    {"SetEnable", 1, NULL}, {"get_InvisibleSkipButton", 0, NULL}, {"SetButtonVisible", 1, NULL},
    {"GetValue", 1, "System.Int32[]"}, {"GetValue", 1, "System.Int32"}, {0}};

static Thing *skip, *automatic, *original, *box, *events, *made[2], *things[16384];
static int count, beneath, broken, hidden_skip, paused, layer = 5;
static float now;
static const char *shown_text;
static Thing *sounds, *manager;     // what loads the game's voices, and what plays them
static int arrived, plays, broken_voice;
static char heard[1024];            // what became of the voices: see STEPS
static void hear(char what, const char *path) { sprintf(heard + strlen(heard), " %c%s", what, path); }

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
static void *lines(int count) { uint8_t *o = calloc(1, 64); AT(o, 24, int) = count; return o; }  // a List<T>
// A text as it is drawn: every line of it is 40 high, and has one letter.
static void lay_out(Thing *text) {
    static uint8_t info[256], links[64], letters[64];
    int count = 0;
    for (const char *c = text->text; c && (c = strstr(c, "<link=")); c++) count++;
    AT(info, LINKS, void *) = links;
    AT(info, LINK_COUNT, int) = count;
    AT(info, LETTERS, void *) = letters;
    AT(links, 0, Thing *) = text;
    AT(text, LAID_OUT, void *) = info;
}
static void *structure(void *array, int i) {
    Thing *text = AT(array, 0, Thing *);
    if (!text) return boxed((float[]){(float)-40 * i - 5, (float)-40 * i - 35}, 8);
    int from = 0, length = 1;
    const char *c = text->text;
    for (; strncmp(c, "<link=", 6) || i--; c++) from += *c == '\n';
    for (; strncmp(c, "</link>", 7); c++) length += *c == '\n';
    return boxed((int[]){from, length}, 8);
}
static Thing *named(const char *name) {
    for (int i = count; i--;) if (!things[i]->gone && !strcmp(things[i]->name, name)) return things[i];
    return NULL;
}
void static_value(const char *name, void *value) {
    if (!strcmp(name, "_isPauseRequested")) *(uint8_t *)value = (uint8_t)paused;
    else if (!strcmp(name, "kHashAnimationIn")) *(int *)value = 7;
    else if (!strcmp(name, "VoiceVolume")) *(float *)value = .5f;
    else *(void **)value = NULL;
}
void *invoked(const char *klass, const char *name, void *object, void **args, void **exception) {
    Thing *t = object;
#define IS(text) !strcmp(name, text)
    if (broken && IS("GetComponentsInternal")) { *exception = events; return NULL; }
    if (broken_voice && (IS("CreateAssetWithPath") || IS("GetValue"))) { *exception = events; return NULL; }
    if (!strcmp(klass, "AudioSource")) {
        static Thing *clip;
        if (IS("get_outputAudioMixerGroup")) return t == AT(manager, VOICE, Thing *) ? t->parent : NULL;
        if (IS("set_outputAudioMixerGroup")) { if (args[0] != AT(manager, VOICE, Thing *)->parent) abort(); t->state = 1; }
        else if (IS("set_volume")) t->alpha = *(float *)args[0];
        else if (IS("set_clip")) clip = args[0];
        else if (IS("Play")) { if (!t->state || t->alpha != .5f) abort(); plays = 1; hear('>', clip->name); }
        else if (IS("Stop")) hear('.', clip->name);
        else if (IS("get_isPlaying")) return whole(plays);
        return NULL;
    }
    if (IS("get_Instance")) return sounds;
    if (IS("IsAssetExists")) return whole(!strstr(args[0], "none"));
    if (IS("CreateAssetWithPath")) { hear('+', args[0]); return whole(0); }
    if (IS("GetVoiceClip")) return arrived ? thing(strdup(args[0]), sounds) : NULL;
    if (IS("DisposeAssetWithKey")) { hear('-', args[0]); return NULL; }
    if (IS("GetValue")) return structure(object, *(int *)args[0]);
    if (IS("Pause")) paused = 1;
    else if (IS("Resume")) paused = 0;
    else if (IS("get_StateEventMap")) return events;
    else if (IS("FindObjectsOfType")) return list(NULL);
    else if (IS("get_width")) return whole(1280);
    else if (IS("get_height")) return whole(720);
    else if (IS("get_unscaledTime")) return number(now);
    else if (IS("get_InvisibleSkipButton")) return whole(hidden_skip);
    else if (IS("GetSiblingIndex")) return whole(t == original ? 7 : 9);
    else if (IS("SetSiblingIndex")) { if (*(int *)args[0] != 7) abort(); ++beneath; }
    else if (IS("FindObjectOfType")) {
        Thing *found = !strcmp(args[0], "RecollectionMenuAction") ? skip : !strcmp(args[0], "AutoRunButtonAction") ? automatic :
                       !strcmp(args[0], "AudioManager") ? manager : box;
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
    else if (IS("SetPixels32")) AT(t, 1000, void *) = args[0];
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
    else if (IS("SetButtonVisible")) AT(t, SHOWN, uint8_t) = *(uint8_t *)args[0];
    else if (IS("GetCurrentAnimatorStateInfo")) return whole(t->state);
    else if (IS("Play")) t->state = *(int *)args[0];
    return NULL;
}

static int placed(Thing *button) { return button && !button->gone && button->place[1] < 0; }
static void choose(const char *path, const char *lines) { FILE *file = fopen(path, "w"); fputs(lines, file); fclose(file); }
static int ready(Thing *button) { return button && !button->gone && button->active && button->alpha > 0 && AT(button, FLAG, void *) && !AT(button, OTHER, uint8_t); }
static void tap(int i) { if (ready(made[i])) AT(made[i], FLAG, void *) = NULL; }

static uint8_t pixel(void *texture, int x, int y) { return AT(AT(texture, 1000, void *), 32 + 4 * (64 * y + x) + 3, uint8_t); }

int main(int argc, char **argv) {
    events = thing("events", NULL);
    sounds = thing("sounds", NULL);
    manager = thing("manager", NULL);
    AT(manager, VOICE, void *) = thing("voice", thing("mixer", NULL));
    AT(events, 24, void *) = events;
    Thing *all = thing("all", NULL);
    if (strchr(argv[2], '/')[1] == 's') {
        skip = thing("skip", all);
        AT(skip, BUTTON, void *) = original = thing("skip button", all);
        AT(skip, MASTER, uint8_t) = 1;
    } else {
        automatic = thing("auto", all);
        AT(automatic, BUTTON, void *) = thing("auto button", all);
        AT(automatic, ANIMATOR, void *) = original = thing("auto root", all);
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
        in.press = in.back = 0;
        switch (*step) {
        case 'p': tap(0); break;
        case 'l': tap(1); break;
        case 'k': story_pause_key(); break;
        case 'x': in.press = in.held = 1; in.x = 1242; in.y = 682; break;
        case 'o': in.press = in.held = 1; in.x = 100; in.y = 300; break;
        case 'i': in.press = in.held = 1; in.x = 640; in.y = 300; break;
        case 'd': in.y -= 200; break;
        case 'f': in.finger = 1; break;
        case 'n': in.inset = 100; break;
        case 'N': in.press = in.held = 1; in.x = 1142; in.y = 682; break;
        case 'S': in.x += 200; break;
        case 'u': in.held = in.buttons = 0; break;
        case 'B': in.back = in.buttons = 1; break;
        case 'w': wheel = 1; break;
        case 'm': story = 0; frames = 60; break;
        case 's': story = 1; break;
        case 'g': paused = 0; break;
        case 'A': AT(automatic, SHOWN, uint8_t) = 1; break;
        case 'a': AT(automatic, SHOWN, uint8_t) = 0; break;
        case 't': { Thing *player = AT(box, TEXT, void *); AT(player, LINES, void *) = lines(1); break; }
        case 'M': { Thing *player = AT(box, TEXT, void *); AT(player, LINES, void *) = lines(0); break; }
        case 'q': { Thing *player = AT(box, TEXT, void *); AT(player, LINES, void *) = NULL; break; }
        case 'E': AT(skip, ENABLED, uint8_t) = 1; frames = 20; break;
        case 'h': tap(0); AT(skip, ENABLED, uint8_t) = 0; break;
        case 'b': tap(0); AT(skip, ENABLED, uint8_t) = 1; break;
        case 'e': AT(skip, ENABLED, uint8_t) = 0; break;
        case 'H': hidden_skip = 1; break;
        case 'G': { Thing *host = skip ? skip : automatic; host->gone = 1; AT(host, ALIVE, void *) = NULL; break; }
        case 'X': broken = 1; break;
        case '1': remove(argv[3]); frames = 40; break;
        case '2': choose(argv[3], "show_pause=on\nhide_log=on\n"); frames = 40; break;
        case '3': choose(argv[3], "hide_log=on\n"); frames = 40; break;
        case '0': choose(argv[3], "show_pause=on\n"); frames = 40; break;
        case '5': frames = 300; break;
        case '7': frames = 30; break;
        case 'v': case 'y': case 'z': case 'j': case 'r':
            in.press = in.held = 1;
            in.x = *step == 'r' ? 1086 : 640;
            in.y = 720 - 78 - 20 - 40 * (*step == 'y' ? 3 : *step == 'z' ? 5 : *step == 'j' ? 8 : 0);
            break;
        case 'c': in.press = in.held = 1; in.x = 640; in.y = 200; break;
        case 'D': arrived = 1; frames = 40; break;
        case 'T': plays = 0; break;
        case 'W': frames = 1500; break;
        case 'F': broken_voice = 1; break;
        case 'Q': sounds = NULL; break;
        }
        while (frames--) {
            now += 1 / 60.f;
            covered = story_hud_input(&in);
            if (wheel && covered) story_hud_wheel(1);
            story_hud_frame(story);
            story_pause_frame(story);
            for (int i = 0; i < count; i++) if (!things[i]->gone && !strcmp(things[i]->name, "text")) lay_out(things[i]);
        }
        Thing *log = named("story_log");
        printf("%c", log ? '#' : covered ? '+' : named("story_cover") ? '-' : paused ? '=' : ready(made[0]) && ready(made[1]) ? '|' : ready(made[0]) ? 'P' : ready(made[1]) ? 'L' : '.');
    }
    Thing *text = named("text");
    if (!beneath != !(made[0] || made[1])) return 2;  // every copy lies under the button it was made from
    printf(" buttons %d %s %d", ready(made[0]) && ready(made[1]), skip ? "skip" : "auto", skip ? AT(skip, ENABLED, uint8_t) : AT(automatic, SHOWN, uint8_t));
    for (int i = 0; i < 2; i++) if (placed(made[i])) printf("%s%.0f,%.0f", i && placed(made[0]) ? " " : " at ", made[i]->place[0], made[i]->place[1]);
    if (text) printf(" down %.0f", text->place[1]);
    printf("\n");
    if (argc > 4) {
        // Each mark's place in the text and what it shows.
        for (int i = 0; i < count; i++) {
            Thing *mark = things[i];
            if (mark->gone || strcmp(mark->name, "voice") || mark->parent != (void *)text) continue;
            printf("%s:%.0f,%.0f ", pixel(mark->texture, 9, 32) ? "voice" : "stop", mark->place[0], mark->place[1]);
        }
        printf("|%s\n", heard);
    }
    printf("%s", text ? text->text : "");
    return 0;
}
"""


@pytest.fixture(scope="module")
def game(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hud")
    main, exe = folder / "main.c", folder / "hud"
    main.write_text(GAME, encoding="utf-8")
    command = ["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-I", CPP / "ui", "-I", Path(__file__).parent]
    sources = [CPP / "ui" / f"{name}.c" for name in ("story_hud", "story_pause", "story_log_format", "story_voice")]
    subprocess.run([*map(str, command), "-o", str(exe), str(main), *map(str, sources), "-lm"], check=True)  # noqa: S603  # fixed test command
    return exe


# /s: a story scene, with SKIP. /c: the Cage, with AUTO. 5: five seconds pass. 7: half a second passes. -: a frame passes. k: the pause key.
# p, l: a tap on the pause button, the log button. x: a press on the log's X. o, i: one beside its lines, on them.
# d, S: the pointer moves down, sideways. f: it is a finger. n: a camera takes 100 pixels at the sides. N: a press on the X there. u: everything is let go. B: Esc or B. w: a notch of the wheel. E, e: SKIP shows, is gone.
# A, a: the same for AUTO. H: this scene must not be skipped. h, b: a tap on the pause
# button that hides SKIP, or brings it. t, q: somebody speaks, falls silent. M: nobody speaks, and the game
# keeps an empty list of lines, as on the first stairs. m: a menu for a second.
# Mods starts with both buttons on. 1, 2, 3, 0: it leaves LOG, the pause button, neither, both. g: the game goes on by itself. G: the scene goes. X: the game's classes do not answer.
# Shown after each: | the buttons, P or L only that one, . no buttons, = paused, - paused and the next tap kept from the game, # the log, + the log closed and its press still kept from the game.
SCENE, CAGE, UNDER = "at -224,-16 -120,-16", "at -224,-16 -120,-16", "at -120,-309 -16,-309"
STEPS = {
    "pause button pauses and goes on": ("5Epp/s", "||=|", f"buttons 1 skip 1 {SCENE}"),
    "tap that hides SKIP counts": ("5Eh-/s", "||==", f"buttons 1 skip 1 {SCENE}"),
    "tap that brings SKIP does not": ("5b-/s", "|||", f"buttons 1 skip 1 {SCENE}"),
    "button that faded out takes no tap": ("5p/s", "||", f"buttons 1 skip 0 {SCENE}"),
    "paused, SKIP shows": ("5k-/s", "|==", f"buttons 1 skip 1 {SCENE}"),
    "paused, SKIP goes again after a moment": ("5k5/s", "|=-", f"buttons 1 skip 0 {SCENE}"),
    "paused, SKIP that the game showed goes too": ("5Ep5/s", "||=-", f"buttons 1 skip 0 {SCENE}"),
    "paused, a tap brings SKIP back": ("5k5iu-/s", "|=--==", f"buttons 1 skip 1 {SCENE}"),
    "paused, SKIP waits until the finger is up": ("5k5i7/s", "|=---", f"buttons 1 skip 0 {SCENE}"),
    "paused, a key or button brings SKIP back": ("5k5Bu-/s", "|=--==", f"buttons 1 skip 1 {SCENE}"),
    "paused, the tap that brings the buttons presses none": ("5k5iup-/s", "|=--===", f"buttons 1 skip 1 {SCENE}"),
    "paused, the next tap does": ("5k5iu7p/s", "|=--==|", f"buttons 1 skip 1 {SCENE}"),
    "paused, each tap keeps SKIP longer": ("5k77iu7777iu7777/s", "|===============", f"buttons 1 skip 1 {SCENE}"),
    "going on, SKIP is let go": ("5k-k-/s", "|==||", f"buttons 1 skip 0 {SCENE}"),
    "scene without a skip gets none": ("H5k-/s", ".|==", f"buttons 1 skip 0 {SCENE}"),
    "log opens and its X closes it": ("5Elxu/s", "||#+|", f"buttons 1 skip 0 {SCENE}"),
    "Esc closes it, and is kept until it is up": ("5ElB-u/s", "||#++|", f"buttons 1 skip 0 {SCENE}"),
    "press beside the lines closes it": ("5Elou-/s", "||##+|", f"buttons 1 skip 0 {SCENE}"),
    "press on the lines does not": ("5Eliu-/s", "||####", f"buttons 1 skip 0 {SCENE} down 2376"),
    "drag scrolls, also from beside the lines": ("5Elodu-/s", "||#####", f"buttons 1 skip 0 {SCENE} down 2176"),
    "swipe sideways beside the lines does not close it": ("5EloSu-/s", "||#####", f"buttons 1 skip 0 {SCENE} down 2376"),
    "flick of a finger goes on": ("5Elfidu5/s", "||######", f"buttons 1 skip 0 {SCENE} down 976"),
    "cut-out moves the X in": ("5EnlNu/s", "|||#+|", f"buttons 1 skip 0 {SCENE}"),
    "wheel scrolls": ("5Elw5/s", "||###", f"buttons 1 skip 0 {SCENE} down 2292"),
    "key does not end the pause under the log": ("5Elk-xu/s", "||###+|", f"buttons 1 skip 0 {SCENE}"),
    "SKIP is away while the log is open": ("5El-/s", "||##", f"buttons 1 skip 0 {SCENE} down 2376"),
    "story paused before stays paused after": ("5Eplxu/s", "||=#+=", f"buttons 1 skip 1 {SCENE}"),
    "story that goes on by itself closes the log": ("5Elg--/s", "||##+|", f"buttons 1 skip 0 {SCENE}"),
    "menu closes the log": ("5Elm/s", "||#|", f"buttons 1 skip 0 {SCENE}"),
    "scene that goes takes its buttons": ("5EG5/s", "||..", "buttons 0 skip 1"),
    "log outlives the scene's button": ("5ElG5/s", "||###", "buttons 0 skip 1 down 2376"),
    "game that refuses has no buttons, and the key": ("X5k-/s", "..==", "buttons 0 skip 0"),
    "without the pause button": ("15E/s", "LLL", "buttons 0 skip 1 at -120,-16"),
    "LOG alone opens the log": ("15Elxu/s", "LLL#+L", "buttons 0 skip 0 at -120,-16"),
    "without LOG": ("25Ep/s", "PPP=", "buttons 0 skip 1 at -120,-16"),
    "refused while paused, nothing stays over the game": ("5k5X1k/s", "|=--=.", "buttons 0 skip 0"),
    "without either, the key pauses": ("35Ek/s", "...=", "buttons 0 skip 1"),
    "hidden and back while the game runs": ("5E1230/s", "||LP.|", f"buttons 1 skip 1 {SCENE}"),
    "hidden while paused, SKIP is let go": ("5k-3k/s", "|===.", "buttons 0 skip 0"),
    "pause button hidden while paused": ("5k-1-/s", "|====", "buttons 0 skip 1 at -120,-16"),
    "LOG hidden while the log is open": ("5El2xu/s", "||##+P", "buttons 0 skip 0 at -120,-16"),
    "Cage: without the pause button": ("15A/c", "..L", "buttons 0 auto 1 at -120,-16"),
    "Cage: LOG alone under the message box": ("15At/c", "..LL", "buttons 0 auto 1 at -16,-309"),
    "Cage: pause alone under the message box": ("25At/c", "..PP", "buttons 0 auto 1 at -16,-309"),
    "Cage: with AUTO": ("5Aa5/c", ".||.", f"buttons 0 auto 0 {CAGE}"),
    "Cage: a press alone brings nothing": ("5iu5/c", "....", f"buttons 0 auto 0 {CAGE}"),
    "Cage: pause button": ("5A--p/c", ".|||=", f"buttons 1 auto 1 {CAGE}"),
    "Cage: paused, they show without AUTO": ("5Aka-/c", ".|===", f"buttons 1 auto 0 {CAGE}"),
    "Cage: paused, they go after a moment": ("5Aka5/c", ".|==-", f"buttons 0 auto 0 {CAGE}"),
    "Cage: paused, a tap brings them back": ("5Aka5iu-/c", ".|==--==", f"buttons 1 auto 0 {CAGE}"),
    "Cage: paused, the tap that brings them presses none": ("5Aka5iup/c", ".|==--==", f"buttons 1 auto 0 {CAGE}"),
    "Cage: paused, the next tap does": ("5Aka5iu7p7/c", ".|==--==|.", f"buttons 0 auto 0 {CAGE}"),
    "Cage: paused on an automatic walk, AUTO goes with them": ("5Ak5/c", ".|=-", f"buttons 0 auto 0 {CAGE}"),
    "Cage: and a tap brings it back too": ("5Ak5iu-/c", ".|=--==", f"buttons 1 auto 1 {CAGE}"),
    "Cage: and it goes again": ("5Ak5iu5/c", ".|=--=-", f"buttons 0 auto 0 {CAGE}"),
    "Cage: going on brings AUTO back": ("5Ak5k-/c", ".|=--|", f"buttons 1 auto 1 {CAGE}"),
    "Cage: AUTO stays as it was under the log": ("5A--kl5/c", ".|||=##", f"buttons 1 auto 1 {CAGE} down 2376"),
    "Cage: hidden while paused, AUTO is let go": ("5Ak53/c", ".|=-=", "buttons 0 auto 1"),
    "Cage: AUTO that the game took away stays away": ("5Aka5iu-g5/c", ".|==--==|.", f"buttons 0 auto 0 {CAGE}"),
    "Cage: going on, they leave with AUTO": ("5Akak5/c", ".|==|.", f"buttons 0 auto 0 {CAGE}"),
    "Cage: away while the log is open": ("5A--la5/c", ".|||###", f"buttons 0 auto 0 {CAGE} down 2376"),
    "Cage: gone in a menu, after a press too": ("5Aa5iu5/c", ".||....", f"buttons 0 auto 0 {CAGE}"),
    "Cage: under the message box": ("5At/c", ".||", f"buttons 1 auto 1 {UNDER}"),
    "Cage: a line alone brings nothing": ("5t5/c", "...", f"buttons 0 auto 0 {CAGE}"),
    "Cage: gone with AUTO while somebody speaks": ("5Ata5/c", ".|||.", f"buttons 0 auto 0 {UNDER}"),
    "Cage: back at once while AUTO shows": ("5At5q5/c", ".|||||", f"buttons 1 auto 1 {CAGE}"),
    "Cage: beside AUTO while the list of lines is empty": ("5MA5/c", "..||", f"buttons 1 auto 1 {CAGE}"),
    "Cage: back when the lines are taken off the list": ("5At5M5/c", ".|||||", f"buttons 1 auto 1 {CAGE}"),
    "Cage: under the message box between two lines": ("5AtM7/c", ".||||", f"buttons 1 auto 1 {UNDER}"),
    "Cage: back beside AUTO": ("5Atqa5A/c", ".||||.|", f"buttons 1 auto 1 {CAGE}"),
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
    choices = log.with_name("story_buttons.conf")
    choices.write_text("show_pause=on\n")
    done = subprocess.run([str(game), str(log), steps, str(choices)], capture_output=True, check=False)  # noqa: S603  # fixed test command
    first = done.stdout.decode("utf-8").splitlines()[0]
    assert (done.returncode, first) == (0, f"{shown} {end}"), done.stderr.decode("utf-8")


def test_only_log_shows_until_mods_adds_the_pause_button(game, log):
    done = subprocess.run([str(game), str(log), "5E0/s", str(log.with_name("none"))], capture_output=True, check=True)  # noqa: S603  # fixed test command
    assert done.stdout.decode("utf-8").split()[0] == "LL|"


def test_log_shows_the_lines_with_their_speakers(game, log):
    done = subprocess.run([str(game), str(log), "5El/s", str(log.with_name("none"))], capture_output=True, check=True)  # noqa: S603  # fixed test command
    _, _, text = done.stdout.decode("utf-8").replace("\r\n", "\n").partition("\n")
    assert text.startswith("Line 0.\n")
    assert text.endswith("<color=#C7B684>Mama</color></size>\nLine 29.")


def test_log_without_lines_opens_and_closes(game, tmp_path):
    done = subprocess.run([str(game), str(tmp_path / "none"), "5Elxu/s", str(tmp_path / "none")], capture_output=True, check=True)  # noqa: S603  # fixed test command
    assert done.stdout.decode("utf-8").split()[0] == "LL#+L"


# v: a press on the first line with a voice, j: on the last one, y: on one without, z: on one whose voice the game does not have, r: on the
# edge of the first one's row, c: under them all. D: the voices the game was asked for have come. T: a voice is at its end. W: 25 seconds pass.
# F: the game refuses to load one, and to tell where the lines are. Q: the game has nothing that loads voices.
# The marks shown at the end with their places, then what became of the voices: + asked for, - given back, > played, . stopped.
ONE, FOUR = "voice:-31,-9", "voice:-31,-329"
VOICES = {
    "lines with a voice have a mark": ("5El-", f"{ONE} {FOUR} |"),
    "a tap plays the voice": ("5El-vuD", f"stop:-31,-9 {FOUR} | +v)1 >v)1"),
    "on all of its row": ("5El-ruD", f"stop:-31,-9 {FOUR} | +v)1 >v)1"),
    "it shows while it comes": ("5El-vu7", f"stop:-31,-9 {FOUR} | +v)1"),
    "not before the finger is up": ("5El-v7", f"{ONE} {FOUR} |"),
    "a drag plays nothing": ("5El-vdu7", f"{ONE} {FOUR} |"),
    "a line without a voice does nothing": ("5El-yu7", f"{ONE} {FOUR} |"),
    "nor one the game does not have": ("5El-zu7", f"{ONE} {FOUR} |"),
    "nor a tap under the last one": ("5El-cu7", f"{ONE} {FOUR} |"),
    "the mark is back at its end": ("5El-vuDT-", f"{ONE} {FOUR} | +v)1 >v)1 .v)1 -v)1"),
    "one more tap stops it": ("5El-vuDvu7", f"{ONE} {FOUR} | +v)1 >v)1 .v)1 -v)1"),
    "and the next plays it from the start": ("5El-vuDvuvu7", f"stop:-31,-9 {FOUR} | +v)1 >v)1 .v)1 -v)1 +v)1 >v)1"),
    "another line takes over": ("5El-vuDju7", f"{ONE} stop:-31,-329 | +v)1 >v)1 .v)1 -v)1 +v)4 >v)4"),
    "another line, before it came": ("5El-vu-ju-D", f"{ONE} stop:-31,-329 | +v)1 +v)4 >v)4 -v)1"),
    "stopped before it came, it is given back": ("5El-vu-vu-D", f"{ONE} {FOUR} | +v)1 -v)1"),
    "asked for again before it came": ("5El-vu-vu-vu-D", f"stop:-31,-9 {FOUR} | +v)1 >v)1"),
    "closing the log stops it": ("5El-vuDB-u", "| +v)1 >v)1 .v)1 -v)1"),
    "closed before it came": ("5El-vu-B-uD", "| +v)1 -v)1"),
    "the story goes on by itself": ("5El-vuDg--", "| +v)1 >v)1 .v)1 -v)1"),
    "one that does not come is given up": ("5El-vuW", f"{ONE} {FOUR} | +v)1"),
    "a game that refuses it keeps its log": ("5El--Fvu7xu", "|"),
    "a game that does not tell where the lines are": ("5EFl-vu7", "|"),
    "a game without voices": ("5EQl-vu7", "|"),
}


@pytest.fixture
def voiced_log(tmp_path):
    path = tmp_path / "dialogue.log"
    rows = [("Mama", "One.", "v)1"), ("", "Two.", ""), ("Mama", "Three.", "v)none"), ("", "Four.", "v)4")]
    lines = [{"t": 1, "who": who, "text": text} | ({"voice": voice} if voice else {}) for who, text, voice in rows]
    path.write_text("".join(json.dumps(line, separators=(",", ":")) + "\n" for line in lines), encoding="utf-8", newline="\n")
    return path


@pytest.mark.parametrize("name", VOICES)
def test_log_speaks_its_lines_again(game, voiced_log, name):
    steps, end = VOICES[name]
    command = [str(game), str(voiced_log), steps + "/s", str(voiced_log.with_name("none")), "voices"]
    done = subprocess.run(command, capture_output=True, check=False)  # noqa: S603  # fixed test command
    assert (done.returncode, done.stdout.decode("utf-8").splitlines()[1]) == (0, end), done.stderr.decode("utf-8")
