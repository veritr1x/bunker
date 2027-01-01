#include "controller_actions.h"
#ifdef BUNKER_REAL_TIME
#include "../real_time/real_time.h"
#endif
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef __ANDROID__
#include <jni.h>
#include "mobile_bindings.h"
// PadInput invokes these callbacks on Android's UI thread.
static MobileBindings mobile;
JNIEXPORT jint JNICALL Java_org_veritr1x_bunker_PadInput_mappedInputs(
        JNIEnv *env, jclass cls, jint screen, jint buttons, jlong keys, jfloat lt, jfloat rt, jfloatArray levels) {
    (void)cls;
    unsigned result=mb_sample(&mobile,screen,buttons,keys,lt,rt);
    if (screen==CB_CAMERA) {
        jfloat values[]={mobile.lt,mobile.rt};
        (*env)->SetFloatArrayRegion(env,levels,0,2,values);
    }
    return (jint)result;
}
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_gamePad(
        JNIEnv *env, jclass cls, jboolean field, jfloat lx, jfloat ly, jfloat rx, jfloat ry, jfloat lt, jfloat rt) {
    (void)env; (void)cls;
    mb_game_pad(field,lx,ly,rx,ry,lt,rt);
}
#endif

typedef struct { void *pointer; } Method;
static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *, size_t *);
    void *(*assembly_get_image)(void *);
    void *(*class_from_name)(void *, const char *, const char *);
    Method *(*class_get_method_from_name)(void *, const char *, int);
    void *(*class_get_field_from_name)(void *, const char *);
    void (*field_get_value)(void *, void *, void *);
    void (*field_set_value)(void *, void *, void *);
    void *(*class_get_type)(void *);
    void *(*type_get_object)(void *);
    void *(*object_get_class)(void *);
    void *(*object_new)(void *);
    void *(*object_unbox)(void *);
    void *(*runtime_invoke)(Method *, void *, void **, void **);
    uintptr_t (*array_length)(void *);
    uint32_t (*array_object_header_size)(void);
} api;
static void (*original_update)(void *, Method *);
static int prepared;
static atomic_bool ready;
// Presses wait here for the game's thread: one writer (the platform's input thread), one reader.
enum { QUEUE = 8, MAX_ALLIES = 8 };
static atomic_uint_fast64_t queue[QUEUE];
static atomic_uint written, taken;
static atomic_bool clear_requested, keys_used;
static atomic_int walk_held;
static atomic_uint_fast64_t asked_at;
// The settings and the published state cross threads as whole words.
static atomic_uint_fast32_t setting_bits = 0xF;
static atomic_uint_fast64_t state_bits, park_bits;
// A scroll waits here as thousandths of the list's width and height, with where the ring is.
static atomic_int scroll_right, scroll_down;
static atomic_uint_fast64_t scroll_at;
// The host's Backs handled: twice their number, plus one when the last closed the pop-up over an item.
static atomic_uint host_backs;
// A page of Bunker's own is open over the game (bunker_pad_page).
static const PadPage *page;
static atomic_int page_open;
// Game thread only.
static struct {
    int screen, selected, walking, target, walk_applied, walk_level, confirm, popover, direct, park;
    uint64_t scanned_at;
} now;
static struct { void *run_pan_level; void (*class_init)(void *); void (*static_get)(void *, void *); void (*static_set)(void *, void *); } walk;

static uint64_t milliseconds(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000 + (uint64_t)t.tv_nsec / 1000000;
}
void bunker_pad_request(int button) {
    if (!button) { atomic_store(&clear_requested, 1); return; }
    if (!atomic_load(&ready)) return;
    if (button & BUNKER_PAD_KEY) atomic_store(&keys_used, 1);
    unsigned at = atomic_load(&written);
    atomic_store(&queue[at % QUEUE], (milliseconds() << 8) | (unsigned)(button & 0xFF));
    atomic_store(&written, at + 1);
}
void bunker_pad_walk(int held) { atomic_store(&walk_held, held != 0); }
void bunker_pad_settings(const PadSettings *s) {
    atomic_store(&setting_bits, (s->direct_buttons ? 1u : 0) | (s->walk_toggle ? 2u : 0) | (s->touchpad ? 4u : 0) | (s->ring_fade ? 8u : 0));
}
void bunker_pad_scroll(float x, float y, float right, float down) {
    uint32_t px, py;
    memcpy(&px, &x, sizeof px); memcpy(&py, &y, sizeof py);
    atomic_store(&scroll_at, (uint64_t)px << 32 | py);
    atomic_fetch_add(&scroll_right, (int)(right * 1000));
    atomic_fetch_add(&scroll_down, (int)(down * 1000));
}
unsigned bunker_pad_host_backs(void) { return atomic_load(&host_backs); }
void bunker_pad_state(PadState *out) {
    uint64_t bits = atomic_load(&state_bits), park = atomic_load(&park_bits);
    uint32_t x = (uint32_t)(park >> 32), y = (uint32_t)park;
    atomic_store(&asked_at, milliseconds());
    out->screen = (int)(bits & 3); out->park = (int)(bits >> 2 & 1); out->walking = (int)(bits >> 3 & 1);
    out->confirm = (int)(bits >> 4 & 1); out->popover = (int)(bits >> 5 & 1);
    memcpy(&out->park_x, &x, sizeof x); memcpy(&out->park_y, &y, sizeof y);
    if (!atomic_load(&page_open)) return;
    out->screen = PAD_SCREEN_MENUS;
    out->popover = 1;  // Back is the page's
    out->park = out->walking = out->confirm = 0;
}
#ifdef __ANDROID__
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_gameButton(JNIEnv *env, jclass cls, jint button) {
    (void)env; (void)cls;
    bunker_pad_request(mb_request(&mobile,button));
}
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_gameWalk(JNIEnv *env, jclass cls, jboolean held) {
    (void)env; (void)cls;
    bunker_pad_walk(held);
}
// Reads tools/controller.conf and hands the choices to both sides: {cursor speed, dead zone, direct, walk, touchpad, fade, gamepad}.
JNIEXPORT jfloatArray JNICALL Java_org_veritr1x_bunker_PadInput_gameSettings(JNIEnv *env, jclass cls, jstring path) {
    (void)cls;
    PadSettings s;
    const char *text = path ? (*env)->GetStringUTFChars(env, path, NULL) : NULL;
    pad_settings_load(text, &s);
    mb_load(&mobile,text);
    if (text) (*env)->ReleaseStringUTFChars(env, path, text);
    bunker_pad_settings(&s);
    jfloat values[] = {s.cursor_speed, s.dead_zone, (jfloat)s.direct_buttons, (jfloat)s.walk_toggle, (jfloat)s.touchpad, (jfloat)s.ring_fade, (jfloat)s.gamepad};
    jfloatArray out = (*env)->NewFloatArray(env, 7);
    if (out) (*env)->SetFloatArrayRegion(env, out, 0, 7, values);
    return out;
}
// {screen, park, park x, park y, walking, confirm, popover}
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_gameState(JNIEnv *env, jclass cls, jfloatArray out) {
    (void)cls;
    PadState s;
    bunker_pad_state(&s);
    jfloat values[] = {(jfloat)s.screen, (jfloat)s.park, s.park_x, s.park_y, (jfloat)s.walking, (jfloat)s.confirm, (jfloat)s.popover};
    (*env)->SetFloatArrayRegion(env, out, 0, 7, values);
#ifdef BUNKER_REAL_TIME
    if ((*env)->GetArrayLength(env, out) >= 8) {
        jfloat battle = (jfloat)real_time_active();
        (*env)->SetFloatArrayRegion(env, out, 7, 1, &battle);
    }
#endif
}
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_gameScroll(JNIEnv *env, jclass cls, jfloat x, jfloat y, jfloat right, jfloat down) {
    (void)env; (void)cls;
    bunker_pad_scroll(x, y, right, down);
}
JNIEXPORT jfloat JNICALL Java_org_veritr1x_bunker_PadInput_ringOpacity(JNIEnv *env, jclass cls, jfloat seconds, jboolean fade) {
    (void)env; (void)cls;
    return pad_ring_opacity(seconds, fade);
}
JNIEXPORT jfloat JNICALL Java_org_veritr1x_bunker_PadInput_walkRadius(JNIEnv *env, jclass cls, jfloat dpi) {
    (void)env; (void)cls;
    return pad_walk_radius(dpi);
}
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_walkLimit(JNIEnv *env, jclass cls, jfloat ox, jfloat oy, jfloatArray point, jfloat radius) {
    (void)cls;
    jfloat p[2];
    (*env)->GetFloatArrayRegion(env, point, 0, 2, p);
    pad_walk_limit(ox, oy, &p[0], &p[1], radius);
    (*env)->SetFloatArrayRegion(env, point, 0, 2, p);
}
JNIEXPORT jboolean JNICALL Java_org_veritr1x_bunker_PadInput_trigger(JNIEnv *env, jclass cls, jintArray armed, jint slot, jfloat value) {
    (void)cls;
    jint a;
    (*env)->GetIntArrayRegion(env, armed, slot, 1, &a);
    int state = a, fired = pad_trigger(&state, value);
    a = state;
    (*env)->SetIntArrayRegion(env, armed, slot, 1, &a);
    return fired;
}
#endif
static void *klass(const char *ns, const char *name) {
    size_t count = 0;
    void **assemblies = api.domain_get_assemblies(api.domain_get(), &count);
    for (size_t i = 0; i < count; ++i) {
        void *k = api.class_from_name(api.assembly_get_image(assemblies[i]), ns, name);
        if (k) return k;
    }
    return NULL;
}
static void *as_type(void *k) { return k ? api.type_get_object(api.class_get_type(k)) : NULL; }
static int invoke(void *k, void *obj, const char *name, int count, void **args, void **out) {
    Method *method = k ? api.class_get_method_from_name(k, name, count) : NULL;
    if (!method) return 0;
    void *error = NULL, *result = api.runtime_invoke(method, obj, args, &error);
    if (out) *out = error ? NULL : result;
    return !error;
}
static void *get(void *obj, const char *name, int count, void **args) {
    void *result = NULL;
    if (obj) invoke(api.object_get_class(obj), obj, name, count, args, &result);
    return result;
}
static void *field(void *obj, const char *name) {
    void *f = obj ? api.class_get_field_from_name(api.object_get_class(obj), name) : NULL, *value = NULL;
    if (f) api.field_get_value(obj, f, &value);
    return value;
}
static int unbox(void *box, void *out, size_t size) {
    if (!box) return 0;
    memcpy(out, api.object_unbox(box), size);
    return 1;
}
static int enabled(void *obj, const char *name) {
    uint8_t yes = 0;
    return unbox(get(obj, name, 0, NULL), &yes, sizeof yes) && yes;
}
static int active(void *obj) { return obj && enabled(obj, "get_isActiveAndEnabled"); }
// FindObjectsOfType walks every object of the scene: on the field of a Nintendo Switch (emulated) one
// search took 11 ms, and the looks at the screen made 22 a second. So what a look's search found is
// remembered, each kind for a second: the next looks test those same objects again (whether each is
// active, open, visible) without searching. A remembered object that has been destroyed (a scene has
// gone) makes the search run again at once; an object made since is found within the second. Anything a
// press acts on searches afresh, and what it finds is remembered too.
#define SEEN_MS 1000
static struct { uint32_t (*strong)(void *, int); void *(*target)(uint32_t); void (*release)(uint32_t); } finds;
static struct { const char *ns, *name; uint32_t handle; uint64_t at; } seen[16];
static int looking;  // while a look at the screen runs
static void *item(void *array, uintptr_t i);
// Unity clears an object's native pointer when it is destroyed.
static int destroyed(void *obj) {
    static void *pointer;
    if (!pointer) pointer = api.class_get_field_from_name(klass("UnityEngine", "Object"), "m_CachedPtr");
    void *native = NULL;
    if (obj && pointer) api.field_get_value(obj, pointer, &native);
    return !native;
}
static void *instances(const char *ns, const char *name) {
    int slot = -1;
    uint64_t time = milliseconds();
    if (finds.strong && finds.target && finds.release)
        for (int i = 0; i < (int)(sizeof seen / sizeof *seen); ++i) {
            if (seen[i].name && !strcmp(seen[i].name, name) && !strcmp(seen[i].ns, ns)) { slot = i; break; }
            if (!seen[i].name) {
                if (looking) { seen[i].ns = ns; seen[i].name = name; slot = i; }
                break;
            }
        }
    if (looking && slot >= 0 && seen[slot].handle && time - seen[slot].at < SEEN_MS) {
        void *found = finds.target(seen[slot].handle);
        uintptr_t count = found ? api.array_length(found) : 0, j = 0;
        while (j < count && !destroyed(item(found, j))) ++j;
        if (found && j == count) return found;
    }
    void *result = NULL, *type = as_type(klass(ns, name));
    if (type) invoke(klass("UnityEngine","Object"), NULL, "FindObjectsOfType", 1, (void *[]){type}, &result);
    if (slot >= 0) {
        if (seen[slot].handle) finds.release(seen[slot].handle);
        seen[slot].handle = result ? finds.strong(result, 0) : 0;
        seen[slot].at = time;
    }
    return result;
}
static void *item(void *array, uintptr_t i) {
    return ((void **)((uint8_t *)array + api.array_object_header_size()))[i];
}
// The pop-up that explains an item has no button and no Back of its own: it closes on a tap outside it.
static void *popover_kind(const char *kind) {
    void *found = instances("Dark.View.HeadUpDisplay.Popover", kind);
    for (uintptr_t j = 0; found && j < api.array_length(found); ++j) {
        void *obj = item(found, j);
        if (enabled(obj, "get_isActiveAndEnabled") && enabled(obj, "get_IsOpenPopOver")) return obj;
    }
    return NULL;
}
static void *popover(void) {
    void *open = popover_kind("PopoverAction");
    return open ? open : popover_kind("AttributePopoverAction");
}
static int close_popover(void) {
    float outside[2] = {0, 0};
    void *open = popover();
    return open && invoke(api.object_get_class(open), open, "OnTapOutside", 1, (void *[]){outside}, NULL);
}
static void go_back(void) {
    if (close_popover()) return;
    const char *names[] = {"OutGameAndroidBackKey", "InGameAndroidBackKey"};
    for (size_t i = 0; i < 2; i++) {
        void *found = instances("Dark.View.UserInterface", names[i]);
        for (uintptr_t j = 0; found && j < api.array_length(found); ++j) {
            void *obj = item(found, j);
            if (enabled(obj,"get_isActiveAndEnabled") &&
                invoke(api.object_get_class(obj), obj, "OnBackKeyClicked", 0, NULL, NULL)) return;
        }
    }
}
// Where a point of a button is on the screen, in Unity pixels from the bottom left: x and y are fractions of its
// rectangle (.5, .5 is the centre).
static int point_of(void *button, float x, float y, float pos[2]) {
    void *transform = get(button, "get_transform", 0, NULL);
    float rect[4], world[3];
    if (!unbox(get(transform, "get_rect", 0, NULL), rect, sizeof rect)) return 0;
    float center[] = {rect[0] + x * rect[2], rect[1] + y * rect[3], 0};
    if (!unbox(get(transform, "TransformPoint", 1, (void *[]){center}), world, sizeof world)) return 0;
    void *casterType = as_type(klass("UnityEngine.UI","GraphicRaycaster"));
    void *caster = casterType ? get(button, "GetComponentInParent", 1, (void *[]){casterType}) : NULL;
    void *box = NULL;
    return caster && invoke(klass("UnityEngine","RectTransformUtility"), NULL, "WorldToScreenPoint", 2,
                            (void *[]){get(caster, "get_eventCamera", 0, NULL), world}, &box) &&
           unbox(box, pos, 2 * sizeof(float));
}
static int centre(void *button, float pos[2]) { return point_of(button, .5f, .5f, pos); }
// What a press needs for the UI raycast; made once per frame that has presses.
typedef struct { void *system, *pointer, *results; } Touch;
static int touch(Touch *t, void *system) {
    void *cache = field(get(system,"get_currentInputModule",0,NULL), "m_RaycastResultCache");
    void *pk = klass("UnityEngine.EventSystems","PointerEventData");
    if (!cache || !pk) return 0;
    void *rk = api.object_get_class(cache);
    t->system = system; t->pointer = api.object_new(pk); t->results = api.object_new(rk);
    return t->pointer && t->results && invoke(pk, t->pointer, ".ctor", 1, (void *[]){system}, NULL) &&
           invoke(rk, t->results, ".ctor", 0, NULL, NULL);
}
// Check the frontmost UGUI raycast hit before touching a button behind a dialog.
static int hit_stage;  // where the last hit() stopped, for the trace
// Verification builds (-DBUNKER_PAD_TRACE) say what each press met: in the log on Android, in bunker-pad.log
// beside the player on Windows and Linux.
#ifdef BUNKER_PAD_TRACE
#ifdef __ANDROID__
#include <android/log.h>
#define PAD_LOG(...) __android_log_print(ANDROID_LOG_INFO, "BunkerPad", __VA_ARGS__)
#else
#include <stdio.h>
#define PAD_LOG(...) do { FILE *pad_log = fopen("bunker-pad.log", "a"); if (pad_log) { fprintf(pad_log, __VA_ARGS__); fputc('\n', pad_log); fclose(pad_log); } } while (0)
#endif
#else
#define PAD_LOG(...) ((void)0)
#endif
#ifdef BUNKER_PAD_TRACE
// A Unity object's name, for the log: an IL2CPP string is a length at 0x10 and UTF-16 from 0x14.
static const char *name_of(void *obj, char *out, size_t size) {
    void *text = get(obj, "get_name", 0, NULL);
    size_t n = 0;
    if (text) for (int32_t i = 0, length = *(int32_t *)((uint8_t *)text + 0x10); i < length && n + 1 < size; i++)
        out[n++] = (char)((uint16_t *)((uint8_t *)text + 0x14))[i];
    out[n] = 0;
    return out;
}
#define HIT_TRACE(front, button, pos, count) do { char a[64], b[64], c[64]; PAD_LOG( \
    "  hit: front=%s (parent %s) button=%s at %.0f,%.0f hits=%d", name_of(front, a, sizeof a), \
    name_of(get(get(front, "get_transform", 0, NULL), "get_parent", 0, NULL), c, sizeof c), name_of(button, b, sizeof b), pos[0], pos[1], count); } while (0)
#else
#define HIT_TRACE(front, button, pos, count) ((void)0)
#endif
// The frontmost UI thing (a GameObject) at a point of something on the screen (x, y as in point_of), or NULL (hit_stage says how
// far it got: 3 and NULL is nothing there at all). hidden: the thing itself may be out of sight.
static void *front_at_point(void *thing, Touch *t, float x, float y, float pos[2], int hidden) {
    hit_stage = 1;
    if (!thing || (!hidden && !enabled(thing, "get_isActiveAndEnabled"))) return NULL;
    hit_stage = 2;
    if (!point_of(thing, x, y, pos)) return NULL;
    hit_stage = 3;
    if (!invoke(api.object_get_class(t->pointer), t->pointer, "set_position", 1, (void *[]){pos}, NULL) ||
        !invoke(api.object_get_class(t->system), t->system, "RaycastAll", 2, (void *[]){t->pointer, t->results}, NULL)) return NULL;
    int count = 0, first = 0;
    void *front = NULL;
    if (!unbox(get(t->results, "get_Count", 0, NULL), &count, sizeof count) || !count) { HIT_TRACE(NULL, thing, pos, 0); return NULL; }
    hit_stage = 4;
    if (!unbox(get(t->results, "get_Item", 1, (void *[]){&first}), &front, sizeof front)) return NULL;
    hit_stage = 5;
    HIT_TRACE(front, thing, pos, count);
    return front;
}
static void *front_at(void *thing, Touch *t, float pos[2], int hidden) { return front_at_point(thing, t, .5f, .5f, pos, hidden); }
// What is under the transform of under (a component or GameObject), itself included.
static int within(void *obj, void *under) {
    uint8_t descendant = 0;
    return obj && under && unbox(get(get(obj, "get_transform", 0, NULL), "IsChildOf", 1, (void *[]){get(under, "get_transform", 0, NULL)}), &descendant, 1) && descendant;
}
// The button is the frontmost thing where it stands: at its centre or, as a finger would find it when something
// overlaps the centre (the battle's camera button over the rightmost weapon skill), at another of nine points
// spread over it. A dialog over the whole button still covers every one of them.
static int hit(void *button, Touch *t, float pos[2]) {
    static const float places[][2] = {{.5f, .5f}, {.2f, .5f}, {.8f, .5f}, {.5f, .2f}, {.5f, .8f},
                                      {.2f, .2f}, {.8f, .2f}, {.2f, .8f}, {.8f, .8f}};
    for (size_t i = 0; i < sizeof places / sizeof *places; i++) {
        void *front = front_at_point(button, t, places[i][0], places[i][1], pos, 0);
        if (within(front, button)) return 1;
        if (hit_stage < 4) return 0;  // not there to press, or nothing at all on the screen there
    }
    return 0;
}
// Nothing lies over thing where it stands: the frontmost UI thing there is thing itself (or within it), or there is
// nothing there at all. For what the game reaches without a UI raycast of its own (the prompt, the hidden menu
// button): its own display is under the same root as the fade, the "connecting" blocker and the Yes/No panel,
// so only thing itself counts. Not being able to look does not stop it.
static int uncovered(void *thing, Touch *t) {
    float pos[2];
    void *front = front_at(thing, t, pos, 1);
#ifdef BUNKER_PAD_TRACE
    char a[64], b[64];
    PAD_LOG("  uncovered: front %s (parent %s), stage %d", name_of(front, a, sizeof a),
            name_of(get(get(front, "get_transform", 0, NULL), "get_parent", 0, NULL), b, sizeof b), hit_stage);
#endif
    return !front || within(front, thing);
}
// Presses a button the way a finger would, if it is the frontmost thing where it stands.
static int press(void *owner, void *button, Touch *t, int splash) {
    float pos[2];
    hit_stage = 0;
    if (!button || !hit(button, t, pos)) return 0;
    hit_stage = 6;  // in front, but perhaps not enabled
    if (splash) return invoke(api.object_get_class(owner), owner, "OnTap", 1, (void *[]){pos}, NULL);
    if (enabled(button,"get_IsEnable")) return invoke(api.object_get_class(button), button, "OnTap", 1, (void *[]){pos}, NULL);
    return enabled(button,"IsInteractable") &&
           invoke(api.object_get_class(button), button, "OnPointerClick", 1, (void *[]){t->pointer}, NULL);
}
typedef struct { const char *ns, *owner, *field; } Binding;
// The first of these buttons that can be pressed, on any live owner.
static int press_any(const Binding *bindings, size_t count, Touch *t) {
    for (size_t i = 0; i < count; i++) {
        void *found = instances(bindings[i].ns, bindings[i].owner);
        uintptr_t n = found ? api.array_length(found) : 0;
        for (uintptr_t j = 0; j < n; ++j) {
            void *owner = item(found, j);
            if (press(owner, field(owner, bindings[i].field), t, !strcmp(bindings[i].owner,"SplashScreen"))) return 1;
        }
    }
    return 0;
}
static int skip(Touch *t) {
    static const Binding bindings[] = {
        {"Dark.View.MoviePlay","MoviePlayer","_closeButtonForCage"},
        {"Dark.View.MoviePlay","MoviePlayer","_closeButton"},
        {"Dark.View.HeadUpDisplay.Menu","ReplaySkipButtonAction","_skipButton"},
        {"Dark.View.HeadUpDisplay.MomPromotion","MomPromotionContentPlayer","_skipButton"},
        {"Dark.View.HeadUpDisplay.LoginBonus","LoginBonusPresenter","_skipButton"},
        {"Dark.View.HeadUpDisplay.Omikuji","OmikujiAction","_skipButton"},
        {"Dark.View.UserInterface","GachaProductionScreenView","_skipButton"},
        {"Dark.View.HeadUpDisplay.StorySkip","StorySkipAction","_storySkipToggle"},
        {"Dark.View.HeadUpDisplay.StorySkip","StorySkipAction","_battleSkipToggle"},
        {"Dark.View.MoviePlay","MoviePlayer","_tapScreenButton"},
        {"Dark.View.Movie","PreTitleMovie","tapScreenButton"},
        {"Dark.View.Title","SplashScreen","_splashNoteTap"},
        {"Dark.View.Title","SplashScreen","_splashTap"},
        {"Dark.View.Title","SplashScreen","_splashSoundTextTap"}
    };
    return press_any(bindings, sizeof bindings / sizeof *bindings, t);
}
static int number(void *obj, const char *name) {
    void *f = obj ? api.class_get_field_from_name(api.object_get_class(obj), name) : NULL;
    int32_t value = 0;
    if (f) api.field_get_value(obj, f, &value);
    return value;
}
static int flag(void *obj, const char *name) {
    void *f = obj ? api.class_get_field_from_name(api.object_get_class(obj), name) : NULL;
    uint8_t value = 0;
    if (f) api.field_get_value(obj, f, &value);
    return value != 0;
}
static const char *const HUD = "Dark.View.HeadUpDisplay";
// An object remembered from one frame to the next is held weakly: the game may destroy it and sweep it
// away meanwhile, and then it is simply gone. Without the handle functions it is held bare, as before.
static struct { uint32_t (*weak)(void *, int); void *(*target)(uint32_t); void (*release)(uint32_t); } handles;
typedef struct { void *bare; uint32_t handle; } Kept;
static void drop(Kept *k) {
    if (k->handle) handles.release(k->handle);
    k->handle = 0; k->bare = NULL;
}
static void keep(Kept *k, void *obj) {
    drop(k);
    if (!obj) return;
    if (handles.weak && handles.target && handles.release) k->handle = handles.weak(obj, 0);
    else k->bare = obj;
}
static void *kept(const Kept *k) { return k->handle ? handles.target(k->handle) : k->bare; }

// Startup and interface mods use the controller's IL2CPP helpers on the Unity thread.
// Never send a general Skip, which could reach a story scene.
static struct {
    int splash, movies, news, hide_counts, hide_roulette, hide_sales;
    uint64_t next_lookup, next_roulette, next_sales;
    Kept screen, roulette;
} startup;

#include "../external-player.h"
void bunker_startup_load(const char *path) {
    drop(&startup.screen);
    drop(&startup.roulette);
    memset(&startup, 0, sizeof startup);
    FILE *file = path ? fopen(path, "r") : NULL;
    char line[32];
    while (file && fgets(line, sizeof line, file)) {
        line[strcspn(line, "\r\n")] = 0;
        if (!strcmp(line, "enabled=on")) startup.splash = startup.movies = 1;
        else if (!strcmp(line, "skip_news=on")) startup.news = 1;
        else if (!strcmp(line, "hide_reward_counts=on")) startup.hide_counts = 1;
        else if (!strcmp(line, "hide_roulette=on")) startup.hide_roulette = 1;
        else if (!strcmp(line, "hide_sale_notifications=on")) startup.hide_sales = 1;
    }
    if (file) fclose(file);
    ExternalPlayer p = external_player(path);
    startup.splash = startup.movies = external_switch(startup.splash, p.startup);
    startup.news = external_switch(startup.news, p.news);
    startup.hide_counts = external_switch(startup.hide_counts, p.counts);
    startup.hide_roulette = external_switch(startup.hide_roulette, p.roulette);
}

// MissionObserver skips the initial batch of limited offers before queuing
// any banners. Extend that count for each new observer, leaving the separate
// mission count, the shop and the last notification time alone.
static void hide_sale_notifications(uint64_t time) {
    if (!startup.hide_sales || !api.field_set_value || time < startup.next_sales) return;
    startup.next_sales = time + 100;
    static void *context_api;
    if (!context_api) context_api = klass("Dark.Kernel", "ContextApi");
    void *context = NULL;
    if (!invoke(context_api, NULL, "get_ActiveContext", 0, NULL, &context)) return;
    void *mission = field(context, "<Mission>k__BackingField");
    void *observer = field(mission, "<Observer>k__BackingField");
    if (!observer) return;
    void *count = api.class_get_field_from_name(api.object_get_class(observer), "_firstIgnoreLimitedOpenCount");
    if (!count) return;
    int32_t current = 0, ignore = INT32_MAX;
    api.field_get_value(observer, count, &current);
    if (current != ignore) api.field_set_value(observer, count, &ignore);
}

// Give only the selected announcements or title-flow movies an empty display
// interval in memory. Leave shared dates, the master file and view history alone.
static int skip_scheduled(void *master, const char *getter, int news) {
    void *table = get(master, getter, 0, NULL);
    void *rows = field(table, "data");
    if (!rows) return 0;  // Master data still loading.
    uintptr_t count = api.array_length(rows);
    for (uintptr_t i = 0; i < count; i++) {
        void *row = item(rows, i);
        // DokanType.APPEAL (1) is Mama's News. Keep the one-time feature introductions.
        if (news && number(row, "<DokanType>k__BackingField") != 1) continue;
        void *start = get(row, "get_StartDatetime", 0, NULL);
        if (start) invoke(api.object_get_class(row), row, "set_EndDatetime", 1, (void *[]){start}, NULL);
    }
    return 1;
}

// Return false if a scene change destroyed a previously remembered button.
static int hide_component(void *component) {
    // The managed badge may outlive its Unity object across scene changes.
    // Calling get_gameObject on that shell would raise on every header update.
    if (!component || destroyed(component)) return 0;
    void *object = get(component, "get_gameObject", 0, NULL);
    if (!object) return 0;
    uint8_t off = 0;
    if (enabled(object, "get_activeSelf"))
        invoke(api.object_get_class(object), object, "SetActive", 1, (void *[]){&off}, NULL);
    return 1;
}

// HeaderButtons can turn badges back on after a transition. Hide just the
// count objects, leaving the buttons, other badges and reward data untouched.
void bunker_startup_header(void *header) {
    if (!prepared) return;
    if (startup.hide_counts) {
        hide_component(field(header, "_giftBadge"));
        hide_component(field(header, "_missionBadge"));
    }
    // The roulette is a sibling of the header. Its button owns the remaining
    // spins and countdown. Leave the action itself running for menu transitions.
    if (!startup.hide_roulette || hide_component(kept(&startup.roulette))) return;
    uint64_t time = milliseconds();
    if (time < startup.next_roulette) return;
    startup.next_roulette = time + 1000;
    void *found = instances("Dark.View.HeadUpDisplay.Menu", "RouletteRewardButtonAction");
    if (!found || !api.array_length(found)) return;
    void *button = field(item(found, 0), "_rouletteRewardButton");
    if (hide_component(button) && handles.weak && handles.target && handles.release)
        keep(&startup.roulette, button);
}

static void skip_splash(void) {
    void *screen = kept(&startup.screen);
    if (startup.screen.handle) {
        if (!active(screen)) {
            drop(&startup.screen);
            startup.splash = 0;
            return;
        }
    } else {
        void *found = instances("Dark.View.Title", "SplashScreen");
        if (!found || !api.array_length(found)) {
            void *title = instances("Dark.View.Title", "TitleScreen");
            if (title && api.array_length(title)) startup.splash = 0;
            return;
        }
        screen = item(found, 0);
        if (!active(screen)) return;
        if (handles.weak && handles.target && handles.release) keep(&startup.screen, screen);
        // Hide only this screen's canvas while the game finishes its transitions.
        void *type = as_type(klass("UnityEngine", "Canvas"));
        void *canvas = type ? get(screen, "GetComponent", 1, (void *[]){type}) : NULL;
        uint8_t off = 0;
        if (canvas) invoke(api.object_get_class(canvas), canvas, "set_enabled", 1, (void *[]){&off}, NULL);
    }
    // Each animation and wait consumes the tap flag, so set it again next frame.
    float position[2] = {0, 0};
    invoke(api.object_get_class(screen), screen, "OnTap", 1, (void *[]){position}, NULL);
}

int bunker_startup_frame(void) {
    if (!prepared || (!startup.splash && !startup.movies && !startup.news)) return 0;
    uint64_t time = milliseconds();
    if (startup.splash && (startup.screen.handle || time >= startup.next_lookup)) skip_splash();
    if (time >= startup.next_lookup) {
        void *master = NULL;
        if ((startup.movies || startup.news) &&
            invoke(klass("Dark", "DatabaseDefine"), NULL, "get_Master", 0, NULL, &master) && master) {
            if (startup.movies && skip_scheduled(master, "get_EntityMTitleFlowMovieTable", 0)) startup.movies = 0;
            if (startup.news && skip_scheduled(master, "get_EntityMDokanTable", 1)) startup.news = 0;
        }
        startup.next_lookup = time + (startup.splash ? 32 : 100);
    }
    return startup.splash || startup.movies || startup.news;
}

// A character's own-skill presenter (its button marks the selected character), or NULL.
static void *own_skill(int actor) {
    void *found = instances(HUD, "BattleAllyCostumeSkillPresenter");
    for (uintptr_t j = 0; found && j < api.array_length(found); ++j)
        if (enabled(item(found, j), "get_isActiveAndEnabled") && number(item(found, j), "_actorIndex") == actor) return item(found, j);
    return NULL;
}
// The character's weapon skills in the game's own order; which is 0 or 1.
static int weapon_skill(int actor, int which, Touch *t) {
    void *found = instances(HUD, "BattleAllySkillPresenter"), *owners[8];
    int order[8], count = 0;
    for (uintptr_t j = 0; found && j < api.array_length(found) && count < 8; ++j) {
        void *presenter = item(found, j);
        if (!enabled(presenter, "get_isActiveAndEnabled") || number(presenter, "_actorIndex") != actor) continue;
        int skill = number(presenter, "_skillIndex"), at = count++;
        for (; at > 0 && order[at - 1] > skill; --at) { order[at] = order[at - 1]; owners[at] = owners[at - 1]; }
        order[at] = skill; owners[at] = presenter;
    }
    if (which >= count) return 0;
    void *view = field(owners[which], "_battleAllySkillView");
    return press(view, field(view, "_skillButton"), t, 0);
}
// The companion skills are a choice of three that the companion button opens. While it is open,
// the three skill buttons pick from it, left to right; which is 0 to 2.
static int companion_skill(int which, Touch *t) {
    void *presenters = instances(HUD, "BattleCompanionSkillChangePresenter"), *found = instances(HUD, "BattleCompanionSkillView"), *views[4];
    float places[4];
    int open = 0, count = 0;
    for (uintptr_t j = 0; presenters && j < api.array_length(presenters); ++j)
        open |= enabled(item(presenters, j), "get_isActiveAndEnabled") && !flag(item(presenters, j), "_isClosed");
    if (!open) return 0;
    for (uintptr_t j = 0; found && j < api.array_length(found) && count < 4; ++j) {
        float pos[2];
        void *button = field(item(found, j), "_skillButton");
        if (!button || !enabled(button, "get_isActiveAndEnabled") || !centre(button, pos)) continue;
        int at = count++;
        for (; at > 0 && places[at - 1] > pos[0]; --at) { places[at] = places[at - 1]; views[at] = views[at - 1]; }
        places[at] = pos[0]; views[at] = item(found, j);
    }
    // Open: the button belongs to the choice, whether or not that skill can be used now.
    if (which < count) press(views[which], field(views[which], "_skillButton"), t, 0);
    return 1;
}
// Enemy panel a comes before b: their panels are stacked down the left of the screen (each a little to the side),
// so from the top down; side by side, from the left.
static int before(const float a[2], const float b[2]) {
    return a[1] - b[1] > 8 || (b[1] - a[1] <= 8 && a[0] < b[0]);
}
// R3 aims at the enemy whose panel follows the last one it aimed at, in the panels' order on the screen
// (now.target counts from the first; 0 at the start of a battle, so the first press takes the second).
static int next_target(Touch *t) {
    enum { MAX_ENEMIES = 16 };
    void *found = instances(HUD, "BattleEnemyStatusView"), *views[MAX_ENEMIES];
    float places[MAX_ENEMIES][2];
    int count = 0;
    for (uintptr_t j = 0; found && j < api.array_length(found) && count < MAX_ENEMIES; ++j) {
        float pos[2];
        void *button = field(item(found, j), "_enemyButton");
        if (!active(button) || !centre(button, pos)) continue;
        int at = count++;
        for (; at > 0 && before(pos, places[at - 1]); --at) { memcpy(places[at], places[at - 1], sizeof places[at]); views[at] = views[at - 1]; }
        memcpy(places[at], pos, sizeof pos); views[at] = item(found, j);
    }
    for (int i = 0; i < count; i++) {
        int at = (now.target + 1 + i) % count;
        if (press(views[at], field(views[at], "_enemyButton"), t, 0)) { now.target = at; return 1; }
    }
    return 0;
}
static void *event_system;  // the EventSystem of this frame, for the raycasts
// Use the button from this frame's party lookup. Publishing a prompt or
// popover change must not search the party again or raycast the portrait.
static void park_on(void *button) {
    float pos[2] = {0, 0};
    Touch t;
    now.park = 0;
    if (now.direct && button && event_system && touch(&t, event_system)) {
        void *screen = klass("UnityEngine", "Screen"), *w = NULL, *h = NULL;
        int width = 0, height = 0;
        // Only while the character's portrait is the frontmost thing there: not under the battle menu or the results.
        now.park = hit(button, &t, pos) &&
               invoke(screen, NULL, "get_width", 0, NULL, &w) && invoke(screen, NULL, "get_height", 0, NULL, &h) &&
               unbox(w, &width, sizeof width) && unbox(h, &height, sizeof height) && width > 0 && height > 0;
        if (now.park) { pos[0] /= (float)width; pos[1] /= (float)height; }
    }
    uint32_t x, y;
    memcpy(&x, &pos[0], sizeof x); memcpy(&y, &pos[1], sizeof y);
    atomic_store(&park_bits, (uint64_t)x << 32 | y);
}
static void publish(void) {
    // With direct buttons off only the keyboard sees the real screen.
    int shown = now.direct ? now.screen : PAD_SCREEN_FIELD;
    atomic_store(&state_bits, (uint64_t)shown | (now.park && shown == PAD_SCREEN_BATTLE ? 4u : 0) | (now.walking ? 8u : 0) | (now.confirm ? 16u : 0) | (now.popover ? 32u : 0));
}
// The party as it stands on the screen, left to right: each character's number and whether it lives.
static int party(int actors[MAX_ALLIES], unsigned char alive[MAX_ALLIES], void *buttons[MAX_ALLIES]) {
    void *found = instances(HUD, "BattleAllyCostumeSkillPresenter");
    float places[MAX_ALLIES];
    int count = 0;
    for (uintptr_t j = 0; found && j < api.array_length(found) && count < MAX_ALLIES; ++j) {
        void *presenter = item(found, j);
        if (!enabled(presenter, "get_isActiveAndEnabled")) continue;
        float pos[2] = {0, 0};
        void *view = field(presenter, "_battleAllyCostumeSkillView"), *button = field(view, "_skillButton");
        if (!button || !centre(button, pos)) continue;
        int at = count++;
        for (; at > 0 && places[at - 1] > pos[0]; --at) {
            places[at] = places[at - 1]; actors[at] = actors[at - 1];
            alive[at] = alive[at - 1]; buttons[at] = buttons[at - 1];
        }
        buttons[at] = button;
        places[at] = pos[0]; actors[at] = number(presenter, "_actorIndex"); alive[at] = (unsigned char)flag(presenter, "_isAlive");
    }
    return count;
}
// The real-time battle driver and controller both run on the Unity thread.
// A zero index hands selection back to the standard controller.
static int battle_presenter;
#ifdef _WIN32
__declspec(dllexport)
#endif
void DesktopBattleSelection(int presenter) {
    battle_presenter = presenter;
    if (presenter) now.selected = presenter;
}
// Moves the selection one living character left or right; step 0 keeps it, or takes the next when it has died.
static void choose(int step) {
    if (battle_presenter) {
        now.selected = battle_presenter;
        void *view = now.direct ? field(own_skill(now.selected), "_battleAllyCostumeSkillView") : NULL;
        park_on(field(view, "_skillButton"));
        return;
    }
    int actors[MAX_ALLIES], at = -1;
    unsigned char alive[MAX_ALLIES];
    void *buttons[MAX_ALLIES];
    int count = party(actors, alive, buttons);
    for (int i = 0; i < count; i++) if (actors[i] == now.selected) at = i;
    at = pad_next_alive(alive, count, at, step);
    now.selected = at < 0 ? -1 : actors[at];
    park_on(at < 0 ? NULL : buttons[at]);
}
static int any_active(const char *ns, const char *name, const char *shown) {
    void *found = instances(ns, name);
    for (uintptr_t j = 0; found && j < api.array_length(found); ++j)
        if (enabled(item(found, j), "get_isActiveAndEnabled") && (!shown || flag(item(found, j), shown))) return 1;
    return 0;
}
static int confirmable(Touch *t);
static void look_screen(int direct) {
    int screen = PAD_SCREEN_FIELD;
    if (direct) {
        if (any_active(HUD, "BattleSystemMenuPresenter", NULL)) screen = PAD_SCREEN_BATTLE;
        else if (any_active("Dark.View.HeadUpDisplay.Footer", "FooterAction", "_isIn")) screen = PAD_SCREEN_MENUS;
    }
    if (screen != now.screen) {
        now.park = 0;
        if (screen == PAD_SCREEN_BATTLE) { now.selected = -1; now.target = 0; }
    }
    if (screen != PAD_SCREEN_FIELD) now.walking = 0;
    now.screen = screen;
}
// Each FindObjectsOfType walks the scene. In a steady battle give each
// search its own frame: screen, party, confirm, then the two popover kinds.
// The field and menus use three slots: screen, confirm and popovers.
static unsigned phase;
static unsigned slots(void) { return now.screen == PAD_SCREEN_BATTLE ? 5 : 3; }
static int look_due(uint64_t time) {
    return !now.scanned_at || time - now.scanned_at >= (phase + 1) * 250 / slots();
}
static void look(uint64_t time, int direct, int key_changed) {
    static int regular_open;
    Touch t = {0};
    uint64_t age = time - now.scanned_at;
    if (key_changed || !now.scanned_at || age >= 250) {
        int previous = now.screen;
        look_screen(direct);
        // Publish a complete snapshot on attach, a change of screen, the
        // first keyboard shortcut or a gap that skipped part of a cycle.
        if (key_changed || !now.scanned_at || age >= 500 || previous != now.screen || phase + 1 < slots()) {
            if (now.screen == PAD_SCREEN_BATTLE) choose(0);
            now.confirm = confirmable(event_system ? &t : NULL) != 0;
            now.popover = popover() != NULL;
        }
        now.scanned_at = time;
        phase = 0;
    } else if (now.screen == PAD_SCREEN_BATTLE) {
        switch (++phase) {
        case 1: choose(0); break;
        case 2: now.confirm = confirmable(event_system ? &t : NULL) != 0; break;
        case 3: regular_open = popover_kind("PopoverAction") != NULL; break;
        case 4: now.popover = regular_open || popover_kind("AttributePopoverAction"); break;
        }
    } else if (++phase == 1) {
        now.confirm = confirmable(event_system ? &t : NULL) != 0;
    } else {
        now.popover = popover() != NULL;
    }
    publish();
}
static void select_ally(int step) {
    choose(step);
    publish();
}
static void tab(int step, Touch *t) {
    static const char *const buttons[] = {"_topButton", "_organizationButton", "_enhanceButton", "_questButton",
                                          "_mapButton", "_libraryButton", "_gachaButton", "_menuButton"};
    void *active = instances("Dark.View.HeadUpDisplay.Footer", "FooterActive");
    void *bar = instances("Dark.View.HeadUpDisplay.Footer", "FooterButton");
    if (!active || !api.array_length(active) || !bar || !api.array_length(bar)) return;
    // FooterButtonType: Top is 1 ... Menu is 8; 0 (unknown) starts from Home.
    int current = number(item(active, 0), "_currentActiveButtonType") - 1;
    if (current < 0 || current > 7) current = step > 0 ? 7 : 1;
    // A tab that cannot be pressed (locked, or under maintenance) is passed over.
    for (int tries = 0; tries < 8; tries++) {
        current = pad_wrap(current, 8, step);
        if (press(item(bar, 0), field(item(bar, 0), buttons[current]), t, 0)) return;
    }
}
// Verification builds (-DBUNKER_PAD_TRACE) log whether each press reached a button.
#ifdef BUNKER_PAD_TRACE
static int traced(const char *what, int result) {
    PAD_LOG("%s: %d (selected %d, screen %d, stage %d)", what, result, now.selected, now.screen, hit_stage);
    return result;
}
#else
static int traced(const char *what, int result) { (void)what; return result; }
#endif
static int dialog_say;
#define DIALOG_LOG(...) do { if (dialog_say) PAD_LOG(__VA_ARGS__); } while (0)
// The frame (title, OK, Cancel, Close) of the dialog in front, if one is open. Error dialogs lie over the others.
static void *front_dialog(void) {
    static const char *const managers[] = {"CommonDialogManager", "DialogManager"};
    for (size_t i = 0; i < 2; i++) {
        void *manager = NULL, *k = klass("Dark.View.UserInterface.Dialog", managers[i]);
        if (!k || !invoke(k, NULL, "get_Instance", 0, NULL, &manager) || !manager) { DIALOG_LOG("dialogs: %s class %p manager %p", managers[i], k, manager); continue; }
        void *list = field(manager, "_dialogs"), *items = field(list, "_items");
        int size = number(list, "_size");
        DIALOG_LOG("dialogs: %s list %p items %p size %d", managers[i], list, items, size);
        if (!items || size <= 0 || (uintptr_t)size > api.array_length(items)) continue;
        void *frame = field(item(items, (uintptr_t)size - 1), "_frame");
        if (frame) return frame;
    }
    return NULL;
}
// The field's prompt (the mark over something to examine, enter or talk to), when it can be used: not while
// something lies over its tap area (a fade, the "connecting" blocker, the Yes/No panel).
static void *field_prompt(Touch *t, int checking) {
    // Several prompts can overlap. The background scan only needs to know
    // if any is usable. Try the last successful index first in the fresh
    // array, rechecking visibility, coverage and permissions. Never retain
    // a managed reference or change the selection order for a real press.
    static uintptr_t hint;
    void *found = t ? instances(HUD, "AccessIconAction") : NULL;
    uintptr_t count = found ? api.array_length(found) : 0;
    uintptr_t first = checking && hint < count ? hint : 0;
    for (uintptr_t i = 0; i < count; ++i) {
        uintptr_t j = i == 0 ? first : i <= first ? i - 1 : i;
        void *obj = item(found, j), *parameter = active(obj) && flag(obj, "_isVisible") ? field(obj, "_currentAccessIconParameter") : NULL;
        // Background checks need a pointer and a raycast list only for a
        // visible prompt. A real press already supplies its own Touch.
        if (parameter && !t->system && !touch(t, event_system)) return NULL;
        if (parameter && !uncovered(field(obj, "_tapFieldCanvasGroup"), t)) { PAD_LOG("prompt: covered"); continue; }
        void *refuse = parameter ? get(parameter, "get_OnDisableTouch", 0, NULL) : NULL, *refused = NULL;
        uint8_t no = 0;
        if (refuse && invoke(api.object_get_class(refuse), refuse, "Invoke", 0, NULL, &refused) && unbox(refused, &no, 1) && no) continue;
        if (parameter && field(parameter, "OnTap")) {
            if (checking) hint = j;
            return parameter;
        }
    }
    return NULL;
}
// The answers the field asks for (Yes and No under "Begin battle?") are neither dialogs nor buttons: each
// is an object that takes its tap from a gesture detector. kind: 3 the one that agrees, 2 the one that refuses.
static void *choice(int kind) {
    void *found = instances("Dark.Variable.HeadUpDisplay.Choices", "VariableChoicesParameter");
    void *states = as_type(klass("Dark.Variable.HeadUpDisplay.Choices", "VariableChoicesState"));
    void *detectors = as_type(klass("Adam.Framework.FrontEnd.UserInterface", "EventSystemGestureDetector"));
    for (uintptr_t j = 0; found && states && detectors && j < api.array_length(found); ++j) {
        void *obj = item(found, j), *parameter = active(obj) ? field(obj, "_data") : NULL;
        if (!parameter || number(parameter, "ChoicesType") != kind) continue;
        // Only while it stands waiting for an answer (ChoicesStateType.Idle).
        void *state = field(get(obj, "GetComponent", 1, (void *[]){states}), "_data");
        void *detector = state && number(state, "StateType") == 3 ? get(obj, "GetComponent", 1, (void *[]){detectors}) : NULL;
        if (active(detector)) return detector;
    }
    return NULL;
}
// A tap is a finger down on one frame and up on a later one: the release waits here.
static struct { Kept detector; int waiting; float pos[2]; int frames; } lifting;
static int answer(void *detector, Touch *t) {
    float pos[2];
    // Only where it is the frontmost thing: not under a page, a tutorial's cover or a fade.
    if (!detector || lifting.waiting || !hit(detector, t, pos)) return 0;
    PAD_LOG("answer: at %.0f,%.0f", pos[0], pos[1]);
    if (!invoke(api.object_get_class(t->pointer), t->pointer, "set_position", 1, (void *[]){pos}, NULL) ||
        !invoke(api.object_get_class(detector), detector, "OnPointerDown", 1, (void *[]){t->pointer}, NULL)) return 0;
    keep(&lifting.detector, detector); lifting.waiting = 1;
    lifting.pos[0] = pos[0]; lifting.pos[1] = pos[1]; lifting.frames = 3;
    return 1;
}
static void lift(void) {
    if (!lifting.waiting || --lifting.frames > 0) return;
    Touch t = {0};
    void *detector = kept(&lifting.detector);
    // The pointer is made afresh: nothing here keeps the first one from the game's memory sweep.
    if (event_system && active(detector) && touch(&t, event_system) &&
        invoke(api.object_get_class(t.pointer), t.pointer, "set_position", 1, (void *[]){lifting.pos}, NULL))
        invoke(api.object_get_class(detector), detector, "OnPointerUp", 1, (void *[]){t.pointer}, NULL);
    drop(&lifting.detector); lifting.waiting = 0;
}
// What A acts on while the ring is at rest: 2 a dialog's button or an answer, 1 the field's prompt, 0 nothing.
static int confirmable(Touch *t) {
    void *frame = front_dialog();
    if (frame) return active(field(frame, "_okButton")) || active(field(frame, "_closeButton")) || active(field(frame, "_cancelButton")) ? 2 : 0;
    if (choice(3)) return 2;
    return now.screen == PAD_SCREEN_FIELD && field_prompt(t, 1) ? 1 : 0;
}
static int confirm(Touch *t) {

    dialog_say = 1;
    void *frame = front_dialog();
    dialog_say = 0;
    PAD_LOG("confirm: dialog %p", frame);
    if (frame) {
        // OK where the dialog has one. A dialog that only informs has one button, Close, which some
        // dialogs keep in the place of Cancel.
        void *ok = field(frame, "_okButton"), *close = field(frame, "_closeButton");
        if (active(ok)) return press(frame, ok, t, 0);
        return press(frame, active(close) ? close : field(frame, "_cancelButton"), t, 0);
    }
    void *yes = choice(3);
    if (yes) return answer(yes, t);
    void *prompt = now.screen == PAD_SCREEN_FIELD ? field_prompt(t, 0) : NULL, *tap = prompt ? field(prompt, "OnTap") : NULL;
    int32_t id = 0;
    return tap && unbox(get(prompt, "get_AccessIconObjectId", 0, NULL), &id, sizeof id) &&
           invoke(api.object_get_class(tap), tap, "Invoke", 1, (void *[]){&id}, NULL);
}
// The field hides its menu button while nothing is touched, so a press may find it out of sight:
// then the button's own action is used, unless a dialog is open or something lies over
// the place where the button stands.
static struct { Kept action; uint64_t at; int waiting; } menu_wait;
// A 2D story (a weapon story's picture book) has no menu: the game keeps the button away there and a touch
// does not bring it in. Bringing it in from here opened a menu over the story that showed nothing but the
// blurred scene.
static int picture_book(void) {
    void *found = instances("Dark.Animation.Actor", "ActorController");
    for (uintptr_t j = 0; found && j < api.array_length(found); ++j)
        if (active(item(found, j)) && enabled(item(found, j), "get_IsInPictureBook")) return 1;
    return 0;
}
static int field_menu(Touch *t) {
    void *found = instances("Dark.View.HeadUpDisplay.Menu", "MomMenuButtonAction");
    for (uintptr_t j = 0; found && j < api.array_length(found); ++j) {
        void *obj = item(found, j), *button = field(obj, "_momMenuButton");
        if (!active(obj)) continue;
        if (press(obj, button, t, 0)) return 1;
        // The button's own parts are switched off while it is out of sight, so they say nothing here. What
        // stops it is a dialog, a question waiting for its answer, or something in front of where it stands.
        if (now.screen != PAD_SCREEN_FIELD || front_dialog() || choice(3) || choice(2) || !uncovered(button, t) || picture_book()) continue;
        // Out of sight, the button's action is ignored: the button is brought in first, as a touch would, and
        // its action used once it has come in.
        PAD_LOG("menu: hidden, in %d, root %d", flag(obj, "_isMomMenuButtonIn"), enabled(field(obj, "_momMenuButtonRootObject"), "get_activeInHierarchy"));
        if (flag(obj, "_isMomMenuButtonIn")) return invoke(api.object_get_class(obj), obj, "OnTapMomMenuButton", 0, NULL, NULL);
        void *k = klass("Dark.View.HeadUpDisplay.Menu", "MomMenuButtonInParameter"), *in = k ? api.object_new(k) : NULL;
        if (!in || !invoke(k, in, ".ctor", 0, NULL, NULL) || !invoke(api.object_get_class(obj), obj, "In", 1, (void *[]){in}, NULL)) continue;
        keep(&menu_wait.action, obj); menu_wait.at = milliseconds(); menu_wait.waiting = 1;
        return 1;
    }
    return 0;
}
// The menu's action, once its button has come in (or after a second at most); dropped if a dialog or a
// question has come up meanwhile, or the field is no longer showing.
static void menu_after_in(void) {
    void *obj = kept(&menu_wait.action);
    uint64_t waited = milliseconds() - menu_wait.at;
    if (!menu_wait.waiting || (!flag(obj, "_isMomMenuButtonIn") && waited < 1000) || waited < 150) return;
    PAD_LOG("menu: after in %d ms, in %d", (int)waited, flag(obj, "_isMomMenuButtonIn"));
    if (active(obj) && now.screen == PAD_SCREEN_FIELD && !front_dialog() && !choice(3) && !choice(2) && !picture_book())
        PAD_LOG("menu: action %d", invoke(api.object_get_class(obj), obj, "OnTapMomMenuButton", 0, NULL, NULL));
    drop(&menu_wait.action); menu_wait.waiting = 0;
}
// The list a scroll is for: the one under the ring, else the first on the screen that can scroll.
static void *list_at(Touch *t, float x, float y) {
    void *k = klass("Dark.View.UserInterface.ScrollView", "DarkScrollRect"), *type = as_type(k);
    void *screen = klass("UnityEngine", "Screen"), *w = NULL, *h = NULL, *front = NULL;
    int width = 0, height = 0, count = 0, first = 0;
    if (!type) return NULL;
    if (invoke(screen, NULL, "get_width", 0, NULL, &w) && invoke(screen, NULL, "get_height", 0, NULL, &h) &&
        unbox(w, &width, sizeof width) && unbox(h, &height, sizeof height)) {
        float pos[2] = {x * (float)width, y * (float)height};
        if (invoke(api.object_get_class(t->pointer), t->pointer, "set_position", 1, (void *[]){pos}, NULL) &&
            invoke(api.object_get_class(t->system), t->system, "RaycastAll", 2, (void *[]){t->pointer, t->results}, NULL) &&
            unbox(get(t->results, "get_Count", 0, NULL), &count, sizeof count) && count &&
            unbox(get(t->results, "get_Item", 1, (void *[]){&first}), &front, sizeof front) && front) {
            void *list = get(front, "GetComponentInParent", 1, (void *[]){type});
            if (list) return list;
        }
    }
    void *found = NULL;
    invoke(klass("UnityEngine","Object"), NULL, "FindObjectsOfType", 1, (void *[]){type}, &found);
    for (uintptr_t j = 0; found && j < api.array_length(found); ++j)
        if (active(item(found, j)) && enabled(item(found, j), "get_CanScroll")) return item(found, j);
    return NULL;
}
// Moves one axis of a list by amount (a share of what it shows); 1 if it moved.
static int scroll_axis(float *at, float shown, float whole, float amount) {
    float range = whole - shown;
    if (shown <= 0 || range <= 0 || !amount) return 0;
    // The game's lists count from the top and from the left: 0 there, 1 at the far end.
    *at += amount * shown / range;
    if (*at < 0) *at = 0;
    if (*at > 1) *at = 1;
    return 1;
}
static void scroll(Touch *t, float x, float y, float right, float down) {
    static Kept remembered;
    static uint64_t used_at, looked_at;
    uint64_t time = milliseconds();
    void *list = kept(&remembered);
    // Looking for the list costs time. While the scrolling goes on the list found is kept; finding none is
    // remembered too, for 400 ms, so a stick held where nothing scrolls does not search the scene each frame.
    if (list ? time - used_at > 400 || !active(list) : time - looked_at > 400) {
        keep(&remembered, list = list_at(t, x, y));
        looked_at = time;
    }
    used_at = time;
    PAD_LOG("scroll: list %p by %.3f,%.3f at %.2f,%.2f", list, right, down, x, y);
    if (!list) return;
    // A list that settles on one entry at a time (the Summons banners) springs back from a place between two.
    // It is moved an entry at a time by the game's own call: one entry at once for each new push, wheel notch
    // or Page key, and then about three more a second for as long as the stick or the D-pad stays held.
    if (enabled(list, "get_IsSnap")) {
        static float pushed;
        static int way;
        static uint64_t pushed_at;
        float amount = down ? down : right;
        int now_way = amount > 0 ? 1 : -1;
        // A push is new after a pause (a frame or two without one is not a pause) or when it turns round.
        int fresh = time - pushed_at > 150 || now_way != way;
        pushed = fresh ? 0 : pushed + amount;
        pushed_at = time; way = now_way;
        if (!fresh && pushed > -.5f && pushed < .5f && amount > -.2f && amount < .2f) return;
        int count = number(list, "_snapListCount"), focus = -1, next;
        uint8_t skip = 0;
        unbox(get(list, "get_PrevFocusIndex", 0, NULL), &focus, sizeof focus);
        next = focus + now_way;
        pushed = 0;
        PAD_LOG("scroll: entry %d of %d to %d", focus, count, next);
        if (focus >= 0 && next >= 0 && next < count)
            invoke(api.object_get_class(list), list, "ForceSnapFocus", 2, (void *[]){&next, &skip}, NULL);
        return;
    }
    float view[4], content[4], at[2];
    if (!unbox(get(field(list, "_viewPort"), "get_rect", 0, NULL), view, sizeof view) ||
        !unbox(get(field(list, "_content"), "get_rect", 0, NULL), content, sizeof content) ||
        !unbox(get(list, "get_normalizedPosition", 0, NULL), at, sizeof at)) return;
    // Each way the list scrolls takes the amount for that way. A list that scrolls only sideways also takes
    // an amount down as one to the right, so the mouse wheel and the Page keys move it.
    int across = flag(list, "_isHorizontalScroll"), vertical = flag(list, "_isVerticalScroll") || !across;
    if (across && !vertical && !right) right = down;
    PAD_LOG("scroll: across %d vertical %d view %.0fx%.0f content %.0fx%.0f at %.3f,%.3f", across, vertical, view[2], view[3], content[2], content[3], at[0], at[1]);
    int moved = across && scroll_axis(&at[0], view[2], content[2], right);
    moved |= vertical && scroll_axis(&at[1], view[3], content[3], down);
    if (!moved) return;
    invoke(api.object_get_class(list), list, "ResetVelocity", 0, NULL, NULL);
    invoke(api.object_get_class(list), list, "set_normalizedPosition", 1, (void *[]){at}, NULL);
}
// Y in a story scene: its SKIP (RecollectionMenuAction, top right) fades out a few seconds after the last
// touch, and a tap in its corner first only brings it back. Ask for the skip dialog as the button's own handler
// does, while its HUD layer is in (_masterEnabled, set by In and Out), the game has not hidden skipping
// (KernelGameplay.InvisibleSkipButton) and no dialog is open (the skip question itself, for one).
static int story_skip(void) {
    static const char *const managers[] = {"CommonDialogManager", "DialogManager"};
    for (size_t i = 0; i < 2; ++i) {
        void *k = klass("Dark.View.UserInterface.Dialog", managers[i]), *manager = NULL;
        if (k && invoke(k, NULL, "get_Instance", 0, NULL, &manager) && manager &&
            number(field(manager, "_dialogs"), "_size")) return 0;
    }
    void *kernel = klass("Dark", "KernelGameplay"), *box = NULL;
    uint8_t hidden = 0;
    if (kernel && invoke(kernel, NULL, "get_InvisibleSkipButton", 0, NULL, &box) && unbox(box, &hidden, 1) && hidden) return 0;
    void *k = klass("Dark.View.HeadUpDisplay.Mission", "RecollectionMenuAction");
    void *found = k ? instances("Dark.View.HeadUpDisplay.Mission", "RecollectionMenuAction") : NULL;
    uintptr_t n = found ? api.array_length(found) : 0;
    for (uintptr_t i = 0; i < n; ++i) {
        void *menu = item(found, i);
        if (flag(menu, "_masterEnabled") && invoke(k, menu, "OnTapMenuButton", 0, NULL, NULL)) return 1;
    }
    return 0;
}
// The field hides the auto-run button with its other buttons while nothing is touched, and a press finds
// nothing there. The button only turns the game's auto-run on or off, so that is done directly then:
// in a scene where the button works, with nothing blocking it and no dialog or question open.
static int field_auto_run(Touch *t) {
    void *kernel = klass("Dark", "KernelGameplay"), *status = NULL, *box = NULL;
    void *found = instances("Dark.View.HeadUpDisplay.Menu", "AutoRunButtonAction");
    int32_t scene = 0;
    uint8_t running = 0;
    if (now.screen != PAD_SCREEN_FIELD || front_dialog() || choice(3) || choice(2) || picture_book() || !kernel) return 0;
    if (!invoke(klass("Dark", "KernelState"), NULL, "get_SceneStatus", 0, NULL, &status) || !status ||
        !unbox(get(status, "get_CurrentSceneType", 0, NULL), &scene, sizeof scene) || scene != 1) return 0;
    for (uintptr_t j = 0; found && j < api.array_length(found); ++j) {
        void *obj = item(found, j);
        if (!active(obj) || number(obj, "_blockState") || !uncovered(field(obj, "_autoRunButton"), t)) continue;
        if (!invoke(kernel, NULL, "IsAutoPlaying", 0, NULL, &box) || !unbox(box, &running, 1)) return 0;
        PAD_LOG("auto_run: hidden, running %d", running);
        return invoke(kernel, NULL, running ? "DisableAutoActorPlayer" : "EnableAutoActorPlayer", 0, NULL, NULL);
    }
    return 0;
}
static void act(int action, Touch *t) {
    static const Binding auto_run = {"Dark.View.HeadUpDisplay.Menu","AutoRunButtonAction","_autoRunButton"},
        companion = {"Dark.View.HeadUpDisplay","BattleCompanionSkillChangeView","_skillButton"},
        battle_auto = {"Dark.View.HeadUpDisplay","BattleAutoView","_autoButton"},
        battle_speed = {"Dark.View.HeadUpDisplay","BattleHighSpeedView","_doubleSpeedButton"},
        battle_menu = {"Dark.View.HeadUpDisplay","BattleMenuView","_menuButton"},
        menu = {"Dark.View.HeadUpDisplay.Footer","FooterButton","_menuButton"};
    void *view;
    switch (action) {
    case PAD_ACT_SKIP: if (!skip(t)) traced("story skip", story_skip()); break;
    case PAD_ACT_BACK: go_back(); break;
    case PAD_ACT_AUTO_RUN: traced("auto_run", press_any(&auto_run, 1, t) || field_auto_run(t)); break;
    case PAD_ACT_WALK_TOGGLE: now.walking = !now.walking; publish(); break;
    case PAD_ACT_SKILL_1:
        if (!traced("companion 1", companion_skill(0, t)) && now.selected >= 0) traced("skill 1", weapon_skill(now.selected, 0, t));
        break;
    case PAD_ACT_SKIP_OR_SKILL_2:
        if (!skip(t) && !traced("companion 2", companion_skill(1, t)) && now.selected >= 0) traced("skill 2", weapon_skill(now.selected, 1, t));
        break;
    case PAD_ACT_OWN_SKILL:
        if (traced("companion 3", companion_skill(2, t))) break;
        view = now.selected >= 0 ? field(own_skill(now.selected), "_battleAllyCostumeSkillView") : NULL;
        traced("own skill", press(view, field(view, "_skillButton"), t, 0));
        break;
    case PAD_ACT_COMPANION: traced("companion", press_any(&companion, 1, t)); break;
    case PAD_ACT_PREV_ALLY: select_ally(-1); break;
    case PAD_ACT_NEXT_ALLY: select_ally(1); break;
    case PAD_ACT_NEXT_TARGET:
        traced("target", next_target(t));
        break;
    case PAD_ACT_BATTLE_AUTO: traced("battle_auto", press_any(&battle_auto, 1, t)); break;
    case PAD_ACT_BATTLE_SPEED: traced("battle_speed", press_any(&battle_speed, 1, t)); break;
    case PAD_ACT_BATTLE_MENU: traced("battle_menu", press_any(&battle_menu, 1, t)); break;
    case PAD_ACT_PREV_TAB: tab(-1, t); break;
    case PAD_ACT_NEXT_TAB: tab(1, t); break;
    case PAD_ACT_MENU: traced("menu", press_any(&menu, 1, t) || field_menu(t)); break;
    case PAD_ACT_CONFIRM: traced("confirm", confirm(t)); break;
    }
}
// Picturebook input snaps a reversal to RunPanLevel whatever the drag's length; while a walking
// push is held the game's walk level stands in for it.
static void apply_walk(int held) {
    if (held == now.walk_applied || !walk.static_get || !walk.static_set) return;
    if (!walk.run_pan_level) {
        void *k = klass("Dark.Animation", "ActorControllerWithGesturePan");
        if (k && walk.class_init) walk.class_init(k);
        walk.run_pan_level = k ? api.class_get_field_from_name(k, "RunPanLevel") : NULL;
        if (!walk.run_pan_level) { walk.static_get = NULL; return; }
    }
    if (held) walk.static_get(walk.run_pan_level, &now.walk_level);
    int level = held ? 1 : now.walk_level;
    walk.static_set(walk.run_pan_level, &level);
    now.walk_applied = held;
}
// The game's text field has the keyboard: a name or a comment is being written.
static int typing(void *system) {
    void *chosen = get(system, "get_currentSelectedGameObject", 0, NULL);
    static const char *const kinds[][2] = {{"TMPro", "TMP_InputField"}, {"UnityEngine.UI", "InputField"}};
    for (size_t i = 0; chosen && i < 2; i++) {
        void *type = as_type(klass(kinds[i][0], kinds[i][1]));
        void *input = type ? get(chosen, "GetComponent", 1, (void *[]){type}) : NULL;
        if (input && enabled(input, "get_isFocused")) return 1;
    }
    return 0;
}
static void (*each_frame)(void);
void bunker_pad_each_frame(void (*work)(void)) { each_frame = work; }
void bunker_pad_page(const PadPage *shown) { page = shown; }
/** What was pressed while the page is open: its Back. The rest is for nobody. */
static void page_presses(unsigned at, unsigned end, uint64_t time, int down) {
    for (; at != end; ++at) {
        uint64_t entry = atomic_load(&queue[at % QUEUE]);
        int stale = (entry >> 8) <= time && time - (entry >> 8) > 500;
        if (!stale && (entry & 0x3F) == PAD_BTN_B) page->back();
        if (entry & BUNKER_PAD_HOST_BACK) atomic_store(&host_backs, ((atomic_load(&host_backs) >> 1) + 1) << 1 | 1);
    }
    if (down) page->scroll((float)down / 1000);
}
// Unity's own event system also hears the controller and the keyboard: Submit (A, Enter, Space) presses whatever a
// finger or the mouse last selected, and the stick and the arrow keys move that selection. Every press would then act
// twice, here and there: a checkbox under the ring was ticked and unticked by one press of A. The controller and the
// keys are Bunker's, so that is switched off. Text fields do not need it. system: the current EventSystem.
static void own_navigation(void *system) {
    static void *field;
    uint8_t on = 0;
    if (!field) field = api.class_get_field_from_name(api.object_get_class(system), "m_sendNavigationEvents");
    if (!field) return;
    api.field_get_value(system, field, &on);
    if (on) { on = 0; get(system, "set_sendNavigationEvents", 1, (void *[]){&on}); }
}
static void *current_system(void) {
    static void *systems;
    void *system = NULL;
    if (!systems) systems = klass("UnityEngine.EventSystems","EventSystem");
    invoke(systems, NULL, "get_current", 0, NULL, &system);
    return system;
}
static void frame(void *self, int covered) {
    if (each_frame) each_frame();
    if (page) page->frame();
#ifndef __APPLE__
    bunker_startup_frame();
#endif
    event_system = self;
    uint64_t time = milliseconds();
    // A scene brings its own EventSystem. Where it has to be looked up, that is a few times a second.
    static uint64_t navigation_at;
    if (self || (navigation_at && time >= navigation_at)) {
        void *system = self ? self : current_system();
        if (system) own_navigation(system);
        navigation_at = 0;
    }
    if (!navigation_at) navigation_at = time + 250;
    hide_sale_notifications(time);
    int direct = (atomic_load(&setting_bits) & 1) != 0, walk_on = (atomic_load(&setting_bits) & 2) != 0;
    PadSettings settings = {1, 1, direct, walk_on, 1, 1, 1};
    now.direct = direct;
    if (atomic_exchange(&clear_requested, 0)) {
        atomic_store(&taken, atomic_load(&written));
        now.walking = 0; now.selected = -1; now.target = 0; now.park = 0;
        apply_walk(0);
        publish();
    }
    apply_walk(atomic_load(&walk_held) && now.walking);
    unsigned end = atomic_load(&written), at = atomic_load(&taken);
    // Something lies over the game (the host says so, or a page of Bunker's own): what was pressed is not for the game.
    int right = atomic_exchange(&scroll_right, 0), down = atomic_exchange(&scroll_down, 0), scrolled = right || down;
    int paged = page && page->open();
    atomic_store(&page_open, paged);
    if (end - at > QUEUE) at = end - QUEUE;
    if (paged && !covered) page_presses(at, end, time, down);
    if (covered || paged) {
        atomic_store(&taken, end);
        drop(&lifting.detector); lifting.waiting = 0;  // the finger that was down is forgotten with the rest
        drop(&menu_wait.action); menu_wait.waiting = 0;
        return;
    }
    int watching = time - atomic_load(&asked_at) < 2000;
    static int keys_seen;
    int keys = atomic_load(&keys_used);
    int due = keys != keys_seen || look_due(time);
    // Avoid even resolving the EventSystem on quiet frames between checks.
    if ((!watching || !due) && at == end && !scrolled && !lifting.waiting && !menu_wait.waiting) return;
    // A host that calls bunker_pad_frame may leave the EventSystem to be found here.
    if (!self) {
        if (!(event_system = self = current_system())) {
            atomic_store(&taken, end); return;
        }
    }
    lift();
    menu_after_in();
    // Keys act on the screen that is really showing, so once one is used the screen is watched either way.
    // The first key looks at once: until then, with "direct buttons" off, the screen was not being told apart.
    if (due) {
        looking = 1;
        look(time, direct || keys, keys != keys_seen);
        looking = 0;
    }
    keys_seen = keys;
    Touch t = {0};
    if (scrolled && touch(&t, self)) {
        uint64_t place = atomic_load(&scroll_at);
        uint32_t px = (uint32_t)(place >> 32), py = (uint32_t)place;
        float x, y;
        memcpy(&x, &px, sizeof x); memcpy(&y, &py, sizeof y);
        scroll(&t, x, y, (float)right / 1000, (float)down / 1000);
    }
    for (; at != end; ++at) {
        uint64_t entry = atomic_load(&queue[at % QUEUE]);
        // A press stamped after this frame's clock was read is fresh, not half a second old.
        if ((entry >> 8) <= time && time - (entry >> 8) > 500) continue;
        if (entry & BUNKER_PAD_HOST_BACK) {
            unsigned closed = close_popover() != 0;
            atomic_store(&host_backs, ((atomic_load(&host_backs) >> 1) + 1) << 1 | closed);
            continue;
        }
        int key = (entry & BUNKER_PAD_KEY) != 0;
        if (key && typing(self)) continue;  // the key is a letter of what is being written
        PadSettings direct_on = settings;
        direct_on.direct_buttons = 1;
        int button = (int)(entry & 0x3F);
#ifdef BUNKER_REAL_TIME
        if ((direct || key) && now.screen == PAD_SCREEN_BATTLE) {
            button = real_time_pad(button);
            if (button == PAD_BTN_NONE) continue;
        }
#endif
        int action = pad_action(now.screen, button, key ? &direct_on : &settings);
        // A key has its own meaning in the field, and Skip has a key of its own.
        if (key && action != PAD_ACT_CONFIRM && action != PAD_ACT_MENU && (now.screen == PAD_SCREEN_FIELD || action == PAD_ACT_SKIP)) continue;
        if (action == PAD_ACT_BACK) { go_back(); continue; }  // needs no raycast
        if (!t.system && !touch(&t, self)) continue;
        act(action, &t);
    }
    atomic_store(&taken, end);
}
static void update(void *self, Method *method) {
    original_update(self, method);
#ifdef BUNKER_REAL_TIME
    real_time_frame();
#endif
    frame(self, 0);
}
void bunker_pad_frame(void *system, int covered) {
    if (!prepared) return;
    atomic_store(&ready, 1);
    frame(system, covered);
}
void bunker_pad_prepare(void *(*resolve)(const char *)) {
#define LOAD(name) if (!(*(void **)&api.name = resolve("il2cpp_" #name))) return;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name)
    LOAD(class_get_method_from_name) LOAD(class_get_field_from_name) LOAD(field_get_value)
    LOAD(class_get_type) LOAD(type_get_object) LOAD(object_get_class) LOAD(object_new)
    LOAD(object_unbox) LOAD(runtime_invoke) LOAD(array_length) LOAD(array_object_header_size)
#undef LOAD
    *(void **)&api.field_set_value = resolve("il2cpp_field_set_value");
    // Walking's change-of-direction fix needs these; without them walking only limits the push.
    *(void **)&walk.class_init = resolve("il2cpp_runtime_class_init");
    *(void **)&walk.static_get = resolve("il2cpp_field_static_get_value");
    *(void **)&walk.static_set = resolve("il2cpp_field_static_set_value");
    *(void **)&handles.weak = resolve("il2cpp_gchandle_new_weakref");
    *(void **)&handles.target = resolve("il2cpp_gchandle_get_target");
    *(void **)&handles.release = resolve("il2cpp_gchandle_free");
    // Without these every look searches, as before.
    *(void **)&finds.strong = resolve("il2cpp_gchandle_new");
    finds.target = handles.target; finds.release = handles.release;
#if defined(_WIN32) || (defined(__linux__) && !defined(__ANDROID__))
    // The desktop players prepare this module on their first Unity frame.
    // Their save directories match Pod Programs' GAME_DB_PATH on each host.
    const char *data = getenv("REINCOMP_PLAYER_DATA");
    if (data && *data) {
#ifdef _WIN32
        bunker_startup_load("../data/server/skip_startup.conf");
#else
        char path[4096];
        int n = snprintf(path, sizeof path, "%s/save/skip_startup.conf", data);
        if (n > 0 && (size_t)n < sizeof path) bunker_startup_load(path);
#endif
    }
#endif
    now.selected = -1;
    prepared = 1;
}
void bunker_pad_install(void) {
    if (!prepared) return;
    void *k = klass("UnityEngine.EventSystems","EventSystem");
    Method *frame = k ? api.class_get_method_from_name(k,"Update",0) : NULL;
    if (!frame || !frame->pointer) return;
    original_update = (void (*)(void *, Method *))frame->pointer;
    frame->pointer = (void *)update;
    atomic_store(&ready, 1);
}
