// The story's log and pause (story_log.c, story_hud.c, story_pause.c) in the
// games Bunker is built into: Android, iOS and the Switch. The Windows and
// Linux players call those files themselves.
//
// - It runs in the frames the controller's code already has
//   (controller_actions.c, EventSystem.Update): on Unity's main thread, in
//   every scene, at any frame rate. The Switch runs that code twice a frame.
// - The lines come from EventMessageTextPlayer.Update, taken over through its
//   IL2CPP MethodInfo as story_pace.c does. The game's code is not changed.
// - The buttons are the game's own, so a tap on one needs nothing here. The
//   open log reads the first finger, or the pointer where there is none. Its
//   canvas lies over the game's and takes the touches from it.
// - The controller sees the open log as a menu (PadPage): the stick moves the
//   ring or scrolls, A is a tap, B closes it.
// - The game's two readers of Android's Back (Escape) wait while the log is
//   open: Back closes the log, and nothing under it.
// - In a battle nothing looks for the story's buttons: a look walks every
//   object of the scene.
#include "story_touch.h"

#include "../input/controller_actions.h"
#include "story_hud.h"
#include "story_log.h"
#include "story_pause.h"

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef struct { void *pointer; } Method;  // Il2Cpp MethodInfo starts with its code pointer.
typedef struct { float x, y; } Point;
typedef struct { float x, y, z; } Point3;
typedef struct { float x, y, width, height; } Area;
typedef struct { _Alignas(16) uint8_t bytes[128]; } Touch;  // UnityEngine.Touch, with room to spare

#define KEY_BACK 27     // KeyCode.Escape
#define TOUCH_ENDED 3   // TouchPhase.Ended; 4 is Canceled
#define PAGE_NOTCHES 7  // of the wheel, in the height the log shows

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    Method *(*class_get_methods)(void *klass, void **iter);
    const char *(*method_get_name)(Method *method);
    uint32_t (*method_get_param_count)(Method *method);
    void *(*method_get_param)(Method *method, uint32_t index);
    char *(*type_get_name)(void *type);
    void *(*class_get_field_from_name)(void *klass, const char *name);
    size_t (*field_get_offset)(void *field);
    void (*free)(void *memory);
} il2cpp;

// Called by their code pointers: runtime_invoke would leave a boxed number behind for the collector every frame.
static struct {
    int (*width)(void *method), (*height)(void *method), (*touches)(void *method), (*frames)(void *method);
    float (*seconds)(void *method);
    Touch (*touch)(int index, void *method);
    uint8_t (*button)(int button, void *method), (*key_up)(int key, void *method);
    Point3 (*pointer)(void *method);
    Area (*safe_area)(void *method);  // NULL: unknown
    size_t phase, place;              // in a Touch
} game;

static void (*report)(const char *message);
static int looked_up;        // 0 not yet, 1 found, -1 missing
static int covers;           // the log is open, or was closed by a press that is still down
static int down;             // the finger or button was down in the last frame
static int asked_back;
static float scrolled;
static void (*text_update)(void *self, Method *method);
static struct Back { Method *method; void (*update)(void *self, Method *method); } backs[2];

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

/** A method the class itself has, by name, parameter count and (when given) its first parameter's type. */
static Method *find_method(void *klass, const char *name, int args, const char *first) {
    void *iter = NULL;
    Method *method;
    while (klass && (method = il2cpp.class_get_methods(klass, &iter))) {
        if (strcmp(il2cpp.method_get_name(method), name) || (int)il2cpp.method_get_param_count(method) != args || !method->pointer) continue;
        if (!first) return method;
        char *type = il2cpp.type_get_name(il2cpp.method_get_param(method, 0));
        int same = type && !strcmp(type, first);
        il2cpp.free(type);
        if (same) return method;
    }
    return NULL;
}

static int code(void *out, void *klass, const char *name, int args, const char *first) {
    Method *method = find_method(klass, name, args, first);
    if (method) memcpy(out, &method->pointer, sizeof method->pointer);
    return method != NULL;
}

/** Where a field is in a Touch: il2cpp counts from the start of a boxed one. */
static int in_touch(void *klass, const char *name, size_t *out) {
    void *field = klass ? il2cpp.class_get_field_from_name(klass, name) : NULL;
    *out = field ? il2cpp.field_get_offset(field) - 16 : sizeof(Touch);
    return *out + sizeof(Point) <= sizeof(Touch);
}

static void text_hook(void *self, Method *method) {
    story_log_text(self);
    text_update(self, method);
}

/** Neither of the game's readers of Back sees it while the log is there. */
static void back_hook(void *self, Method *method) {
    for (int i = 0; i < 2 && !covers; i++)
        if (backs[i].method == method) backs[i].update(self, method);
}

static int look_up(void) {
    void *screen = find_class("UnityEngine", "Screen"), *time = find_class("UnityEngine", "Time"), *input = find_class("UnityEngine", "Input"), *touch = find_class("UnityEngine", "Touch");
    void *player = find_class("Dark.View.HeadUpDisplay.EventMessage", "EventMessageTextPlayer");
    Method *update = find_method(player, "Update", 0, NULL);
    if (!update || !code(&game.width, screen, "get_width", 0, NULL) || !code(&game.height, screen, "get_height", 0, NULL) ||
        !code(&game.seconds, time, "get_unscaledDeltaTime", 0, NULL) || !code(&game.frames, time, "get_frameCount", 0, NULL) ||
        !code(&game.touches, input, "get_touchCount", 0, NULL) || !code(&game.touch, input, "GetTouch", 1, NULL) ||
        !code(&game.button, input, "GetMouseButton", 1, NULL) || !code(&game.pointer, input, "get_mousePosition", 0, NULL) ||
        !code(&game.key_up, input, "GetKeyUp", 1, "UnityEngine.KeyCode") || !in_touch(touch, "m_Phase", &game.phase) ||
        !in_touch(touch, "m_Position", &game.place)) {
        say("Story log: the game's input is not as expected; no log or pause");
        return -1;
    }
    if (!code(&game.safe_area, screen, "get_safeArea", 0, NULL)) game.safe_area = NULL;
    static const char *const kBack[] = {"InGameAndroidBackKey", "OutGameAndroidBackKey"};
    for (int i = 0; i < 2; i++) {
        Method *back = find_method(find_class("Dark.View.UserInterface", kBack[i]), "Update", 0, NULL);
        if (!back) continue;
        backs[i].method = back;
        memcpy(&backs[i].update, &back->pointer, sizeof back->pointer);
        back->pointer = (void *)back_hook;
    }
    memcpy(&text_update, &update->pointer, sizeof update->pointer);
    update->pointer = (void *)text_hook;
    return 1;
}

/** The open log's finger or pointer, and Back. */
static void read_input(StoryHudInput *in) {
    int held = 0;
    if (game.touches(NULL) > 0) {
        Touch touch = game.touch(0, NULL);
        int phase;
        Point at;
        memcpy(&phase, touch.bytes + game.phase, sizeof phase);
        memcpy(&at, touch.bytes + game.place, sizeof at);
        held = phase < TOUCH_ENDED;
        in->x = at.x;
        in->y = at.y;
        in->finger = 1;
    } else {
        Point3 at = game.pointer(NULL);
        held = game.button(0, NULL);
        in->x = at.x;
        in->y = at.y;
    }
    in->held = held;
    in->press = held && !down;
    down = held;
    in->back = asked_back || game.key_up(KEY_BACK, NULL);
}

/** What the camera's cut-out takes at the sides: the same on both, so the log stays in the middle. */
static float cut_out(int width) {
    if (!game.safe_area) return 0;
    Area safe = game.safe_area(NULL);
    float left = safe.x, right = (float)width - safe.x - safe.width, more = left > right ? left : right, most = (float)width / 8;
    if (!(more > 0) || safe.width <= 0) return 0;
    return more < most ? more : most;
}

static void frame(void) {
    static int begun;  // the story's buttons were there once: from then on the game can be asked about a battle
    static int last = -1;
    if (looked_up < 0 || (!looked_up && (looked_up = look_up()) < 0)) return;
    int this_frame = game.frames(NULL);
    if (this_frame == last) return;
    last = this_frame;
    StoryHudInput in = {.width = game.width(NULL), .height = game.height(NULL), .seconds = game.seconds(NULL)};
    in.inset = cut_out(in.width);
    if (covers || story_pause_held()) read_input(&in);  // a tap brings the paused story's buttons back
    else down = 1;  // a finger that was there before the log is no press on it
    asked_back = 0;
    covers = story_hud_input(&in);
    if (scrolled) story_hud_wheel(scrolled);
    scrolled = 0;
    story_log_tick();
    begun |= story_hud_shown();
    int story = !begun || !story_pause_battle();
    story_hud_frame(story);
    story_pause_frame(story);
}

static int open_now(void) { return covers; }
static void back(void) { asked_back = 1; }
static void scroll(float share) { scrolled -= share * PAGE_NOTCHES; }

int story_touch_init(void *(*resolve)(const char *name), void (*log)(const char *message), const char *folder) {
    report = log;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_methods) LOAD(method_get_name)
    LOAD(method_get_param_count) LOAD(method_get_param) LOAD(type_get_name) LOAD(class_get_field_from_name) LOAD(field_get_offset) LOAD(free)
#undef LOAD
    char lines[1024], choices[1024];
    int length = snprintf(lines, sizeof lines, "%s/dialogue.log", folder), other = snprintf(choices, sizeof choices, "%s/story_buttons.conf", folder);
    if (length < 0 || length >= (int)sizeof lines || other < 0 || other >= (int)sizeof choices) return -1;
    if (story_log_init(resolve, log, lines) || story_pause_init(resolve, log) || story_hud_init(resolve, log, lines, choices)) return -1;
    static const PadPage kPage = {frame, open_now, back, scroll};
    bunker_pad_page(&kPage);
    return 0;
}
