// Pausing the story to read a line: with a key on a computer or the button
// beside the game's SKIP (story_hud.c), and for as long as the log there is
// open.
//
// - It is the game's own pause, the one behind its Skip question
//   (Dark.Calculator.CalculatorPause): the scene, its text and its voice stop
//   and go on where they were. The music plays on. The game takes no taps then.
// - The Cage's message box hides itself when the game pauses, as the question
//   is drawn over it (TowerRadioMessageView.SetPause). The line is what the
//   pause is for, so a box that was showing is shown again. Resuming shows it
//   in any case.
// - The game keeps one flag, not a count. So nothing is done while the game
//   has paused itself, and when it goes on by itself, this pause is over too.
// - Two bars at the top of the screen show that it is paused: without them it
//   looks like a game that hangs. They are a canvas of their own, as the frame
//   rate overlay is (frame_stats.c), without text, so there is nothing to
//   translate.
// - Battles have a pause of their own, and the title screen has nothing to
//   read: neither is paused, and a pause that meets one ends. A change in Pod
//   Programs sends a paused game to its title too, and a game that stayed
//   paused would load nothing there.
#include "story_pause.h"

#include <stddef.h>
#include <stdint.h>

#define AWAY_FRAMES 30  // the story is gone this long: no screen that only flickers by ends the pause
#define BOXES 4
#define FIELD(object, offset, type) (*(type *)((uint8_t *)(object) + (offset)))

typedef struct { void *pointer; } Method;

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    Method *(*class_get_method_from_name)(void *klass, const char *name, int args);
    void *(*class_get_field_from_name)(void *klass, const char *name);
    size_t (*field_get_offset)(void *field);
    void (*field_static_get_value)(void *field, void *value);
    void (*runtime_class_init)(void *klass);
    void *(*class_get_type)(void *klass);
    void *(*type_get_object)(void *type);
    void *(*object_new)(void *klass);
    void *(*string_new)(const char *text);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
    uint32_t (*gchandle_new)(void *object, int pinned);
    void *(*gchandle_get_target)(uint32_t handle);
    void (*gchandle_free)(uint32_t handle);
} il2cpp;

static void (*report)(const char *message);
static int ready;      // the IL2CPP API is there
static int looked_up;  // 0 not yet, 1 found, -1 missing
static int asked;      // the key wants a pause
static int held;       // the game is paused by this
static int reading;    // the log is open

static Method *m_pause, *m_resume, *m_find, *m_get_enabled, *m_set_enabled;
static void *paused_field, *k_radio;
static size_t f_box, f_alive;
static Method *m_events;  // KernelState.StateEventMap: the scene's events
static void *battle_counter;  // the live battle, as in title_now.c
static size_t f_machines, f_context, f_game;

static void *k_gameobject, *k_canvas, *k_image;
static Method *m_ctor, *m_add, *m_transform, *m_destroy, *m_keep, *m_mode, *m_order, *m_parent, *m_min, *m_max, *m_pivot, *m_place,
    *m_size, *m_color, *m_width, *m_height;
static int sign_ready;  // the classes for the two bars are there
static uint32_t sign;   // the bars' canvas, or 0

static void say(const char *message) { if (report) report(message); }

static void *find_class(const char *ns, const char *name) {
    size_t count = 0;
    void **assemblies = il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
    for (size_t i = 0; i < count; i++) {
        void *klass = il2cpp.class_from_name(il2cpp.assembly_get_image(assemblies[i]), ns, name);
        if (klass) return klass;
    }
    return NULL;
}

static int method(Method **out, void *klass, const char *name, int args) {
    *out = klass ? il2cpp.class_get_method_from_name(klass, name, args) : NULL;
    return *out != NULL;
}

static int offset(void *klass, const char *name, size_t *out) {
    void *field = klass ? il2cpp.class_get_field_from_name(klass, name) : NULL;
    if (field) *out = il2cpp.field_get_offset(field);
    return field != NULL;
}

/** Calls the game; ok is cleared when it threw. */
static void *call(Method *m, void *object, void **args, int *ok) {
    void *exception = NULL, *result = il2cpp.runtime_invoke(m, object, args, &exception);
    if (!exception) return result;
    *ok = 0;
    return NULL;
}

static int look_up(void) {
    void *pause = find_class("Dark.Calculator", "CalculatorPause"), *object = find_class("UnityEngine", "Object");
    paused_field = pause ? il2cpp.class_get_field_from_name(pause, "_isPauseRequested") : NULL;
    if (!paused_field || !method(&m_pause, pause, "Pause", 0) || !method(&m_resume, pause, "Resume", 1)) {
        say("Story pause: the game's pause is not as expected; the story cannot be paused");
        return -1;
    }
    void *state = find_class("Dark", "KernelState"), *counter = find_class("Dark.Game.TurnBattle", "TurnbaseFrameCounterController");
    battle_counter = counter ? il2cpp.class_get_field_from_name(counter, "_instance") : NULL;
    if (!battle_counter || !method(&m_events, state, "get_StateEventMap", 0) ||
        !offset(find_class("Dark.Variable", "StateEventMap"), "<CurrentEventMapFiniteStateMachines>k__BackingField", &f_machines) ||
        !offset(find_class("Adam.Framework.GameKit.TurnBattle", "BattleComponent"), "_battleContext", &f_context) ||
        !offset(find_class("Adam.Framework.GameKit.TurnBattle", "BattleContext"), "_game", &f_game)) {
        say("Story pause: no way to tell the story from a battle; the story cannot be paused");
        return -1;
    }
    il2cpp.runtime_class_init(pause);
    il2cpp.runtime_class_init(state);
    il2cpp.runtime_class_init(counter);
    void *behaviour = find_class("UnityEngine", "Behaviour");
    k_radio = find_class("Dark.View.HeadUpDisplay.RadioMessage", "TowerRadioMessageView");
    if (!offset(object, "m_CachedPtr", &f_alive) || !method(&m_find, object, "FindObjectsOfType", 1) ||
        !offset(k_radio, "_radioMessageRootCanvas", &f_box) || !method(&m_get_enabled, behaviour, "get_enabled", 0) ||
        !method(&m_set_enabled, behaviour, "set_enabled", 1)) k_radio = NULL;

    void *transform = find_class("UnityEngine", "Transform"), *rect = find_class("UnityEngine", "RectTransform");
    void *graphic = find_class("UnityEngine.UI", "Graphic"), *screen = find_class("UnityEngine", "Screen");
    k_gameobject = find_class("UnityEngine", "GameObject");
    k_canvas = find_class("UnityEngine", "Canvas");
    k_image = find_class("UnityEngine.UI", "Image");
    sign_ready = f_alive && k_canvas && k_image && method(&m_ctor, k_gameobject, ".ctor", 1) && method(&m_add, k_gameobject, "AddComponent", 1) &&
                 method(&m_transform, k_gameobject, "get_transform", 0) && method(&m_destroy, object, "Destroy", 1) &&
                 method(&m_keep, object, "DontDestroyOnLoad", 1) && method(&m_mode, k_canvas, "set_renderMode", 1) &&
                 method(&m_order, k_canvas, "set_sortingOrder", 1) && method(&m_parent, transform, "SetParent", 2) &&
                 method(&m_min, rect, "set_anchorMin", 1) && method(&m_max, rect, "set_anchorMax", 1) &&
                 method(&m_pivot, rect, "set_pivot", 1) && method(&m_place, rect, "set_anchoredPosition", 1) &&
                 method(&m_size, rect, "set_sizeDelta", 1) && method(&m_color, graphic, "set_color", 1) &&
                 method(&m_width, screen, "get_width", 0) && method(&m_height, screen, "get_height", 0);
    say(k_radio && sign_ready ? "Story pause: ready" : "Story pause: ready, without its sign or the Cage's message box");
    return 1;
}

static int alive(void *object) { return object && FIELD(object, f_alive, void *); }
static void *type_of(void *klass) { return il2cpp.type_get_object(il2cpp.class_get_type(klass)); }

static int game_paused(void) {
    uint8_t paused = 0;
    il2cpp.field_static_get_value(paused_field, &paused);
    return paused;
}

/** A new object holding one component of klass, under parent when there is one; NULL when the game refused. */
static void *part(void *klass, void *parent, void **component, int *ok) {
    void *object = il2cpp.object_new(k_gameobject);
    if (object) call(m_ctor, object, (void *[]){il2cpp.string_new("bunker_story_pause")}, ok);
    *component = object && *ok ? call(m_add, object, (void *[]){type_of(klass)}, ok) : NULL;
    if (!alive(*component)) *ok = 0;
    uint8_t no = 0;
    if (*ok && parent) call(m_parent, call(m_transform, object, NULL, ok), (void *[]){parent, &no}, ok);
    return *ok ? object : NULL;
}

/** Two bars on a dark plate at the top of the screen, above everything the game draws. */
static void make_sign(int *ok) {
    static const float kPlate[4] = {.098f, .094f, .075f, .78f}, kBar[4] = {.91f, .878f, .78f, 1};  // as Bunker's dark pages
    static const struct { float x, width, height; const float *color; } kParts[] = {{0, 3, 3, kPlate}, {-.5f, .5f, 1.5f, kBar}, {.5f, .5f, 1.5f, kBar}};
    void *wide = call(m_width, NULL, NULL, ok);
    int width = wide ? FIELD(wide, 16, int32_t) : 0;
    void *tall = call(m_height, NULL, NULL, ok);
    int height = tall ? FIELD(tall, 16, int32_t) : 0;
    float unit = (float)(width < height ? width : height) * .0175f;
    void *canvas = NULL, *root = part(k_canvas, NULL, &canvas, ok);
    if (!root) return;
    // The garbage collector does not see this file's pointers: a handle keeps the canvas's object.
    sign = il2cpp.gchandle_new(root, 0);
    int32_t overlay = 0, above = 31990;  // RenderMode.ScreenSpaceOverlay; under the frame rate overlay
    call(m_mode, canvas, (void *[]){&overlay}, ok);
    call(m_order, canvas, (void *[]){&above}, ok);
    call(m_keep, NULL, (void *[]){root}, ok);
    for (size_t i = 0; i < sizeof kParts / sizeof *kParts && *ok; i++) {
        void *image = NULL, *object = part(k_image, call(m_transform, il2cpp.gchandle_get_target(sign), NULL, ok), &image, ok);
        void *transform = object ? call(m_transform, object, NULL, ok) : NULL;
        if (!transform) break;
        // Hung from the middle of the top edge, the bars in the plate's middle.
        float top[2] = {.5f, 1}, middle[2] = {.5f, .5f};
        float at[2] = {kParts[i].x * unit, -2.5f * unit}, size[2] = {kParts[i].width * unit, kParts[i].height * unit};
        call(m_min, transform, (void *[]){top}, ok);
        call(m_max, transform, (void *[]){top}, ok);
        call(m_pivot, transform, (void *[]){middle}, ok);
        call(m_place, transform, (void *[]){at}, ok);
        call(m_size, transform, (void *[]){size}, ok);
        call(m_color, image, (void *[]){(void *)kParts[i].color}, ok);
    }
}

/** Made for each pause, as the window may have another size by then. */
static void show_sign(int on) {
    int ok = 1;
    void *shown = sign ? il2cpp.gchandle_get_target(sign) : NULL;
    if (alive(shown)) call(m_destroy, NULL, (void *[]){shown}, &ok);
    if (sign) il2cpp.gchandle_free(sign);
    sign = 0;
    if (!on || !sign_ready) return;
    make_sign(&ok);
    if (ok) return;
    sign_ready = 0;
    say("Story pause: the game did not make the sign");
}

/** The Cage's message boxes that show now. */
static int boxes_shown(void *boxes[BOXES]) {
    int count = 0, ok = 1;
    uint8_t *views = k_radio ? call(m_find, NULL, (void *[]){type_of(k_radio)}, &ok) : NULL;
    size_t length = views ? FIELD(views, 24, size_t) : 0;
    for (size_t i = 0; i < length && count < BOXES; i++) {
        void *view = ((void **)(views + 32))[i], *box = alive(view) ? FIELD(view, f_box, void *) : NULL;
        void *on = alive(box) ? call(m_get_enabled, box, NULL, &ok) : NULL;
        if (on && FIELD(on, 16, uint8_t)) boxes[count++] = box;
    }
    return count;
}

static void hold(void) {
    void *boxes[BOXES];
    int ok = 1, count = boxes_shown(boxes);
    call(m_pause, NULL, NULL, &ok);
    uint8_t on = 1;
    for (int i = 0; i < count; i++) call(m_set_enabled, boxes[i], (void *[]){&on}, &ok);
    held = game_paused();
    if (held) show_sign(!reading);  // the log is drawn over it
    else asked = 0;
    say(held ? "Story pause: paused" : "Story pause: the game did not pause");
}

static void over(void) {
    held = asked = 0;
    show_sign(0);
}

/** There is a scene. Without its events the game's Pause and Resume stop halfway with an error. */
static int in_scene(void) {
    int ok = 1;
    void *events = call(m_events, NULL, NULL, &ok);
    return ok && events && FIELD(events, f_machines, void *);
}

static int in_battle(void) {
    uint8_t *counter = NULL;
    il2cpp.field_static_get_value(battle_counter, &counter);
    uint8_t *context = counter ? FIELD(counter, f_context, uint8_t *) : NULL;
    return context && FIELD(context, f_game, void *);
}

/** In a scene, not at the title screen, and not in a battle. The player's own view of the screen (story) leaves battles out only
    while the controller buttons act on them. */
static int in_story(void) { return !in_battle() && in_scene(); }

int story_pause_battle(void) {
    if (!ready || looked_up < 0 || (!looked_up && (looked_up = look_up()) < 0)) return 0;
    return in_battle();
}

static void go_on(void) {
    int ok = 1;
    uint8_t maps = (uint8_t)in_scene();  // the scene's events go on too
    call(m_resume, NULL, (void *[]){&maps}, &ok);
    if (!ok && maps) {  // else the game's flag stays set, and nothing could pause it again
        maps = 0;
        ok = 1;
        call(m_resume, NULL, (void *[]){&maps}, &ok);
    }
    over();
    say(ok ? "Story pause: going on" : "Story pause: the game went on with an error");
}

void story_pause_key(void) { asked = held ? 0 : !asked; }

void story_pause_read(int open) {
    reading = open;
    if (held) show_sign(!open);
}

int story_pause_held(void) { return held; }

void story_pause_frame(int story) {
    static int away;
    if (!ready || looked_up < 0) return;
    int wanted = reading || asked;
    if (!held && !wanted) return;
    if (!looked_up && (looked_up = look_up()) < 0) return;
    story = story && in_story();
    away = story ? 0 : away + 1;
    if (held) {
        if (!game_paused()) over();  // the game went on by itself
        else if (!wanted || away >= AWAY_FRAMES) go_on();
    } else if (story && !game_paused()) {
        hold();
    } else {
        asked = 0;  // nothing to pause now; an open log waits for it
    }
}

int story_pause_init(void *(*resolve)(const char *name), void (*log)(const char *message)) {
    report = log;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_method_from_name)
    LOAD(class_get_field_from_name) LOAD(field_get_offset) LOAD(field_static_get_value) LOAD(runtime_class_init) LOAD(class_get_type)
    LOAD(type_get_object) LOAD(object_new) LOAD(string_new) LOAD(runtime_invoke) LOAD(gchandle_new) LOAD(gchandle_get_target)
    LOAD(gchandle_free)
#undef LOAD
    ready = 1;
    return 0;
}
