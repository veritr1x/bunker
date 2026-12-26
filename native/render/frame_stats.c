// Display > Frame rate overlay, for Android, iOS and the desktop players: a
// slim line in the chosen corner, over everything the game draws, with
// how the picture is drawn under it.
//
//   120 FPS   8.3 ms   1% 118   ....|....
//   1566 x 1080 > 2420 x 1668   MetalFX   Cap 120
//
// The rate and the frame time are the last half second's; the slowest 1% and
// the graph (the longest frame of each half second) the last 10 s. The graph
// is plain until a frame was missed. Under them: the size the scene is drawn at
// and what the screen gets, what scales it (as the host reports it, so an
// upscaler that gave up is not named) and the frame rate cap.
//
// It is a canvas of its own (Canvas, screen space, above the game's) of plain
// Images and TextMeshPro texts in the font of a text the game shows. It has no
// GraphicRaycaster, so touches and clicks pass through. The canvas survives
// scene changes; whatever Unity destroys is made again.
//
// The time is taken once an update and the line changes twice a second, so it
// hardly changes what it measures. The game's methods are reached with
// il2cpp_runtime_invoke only: the desktop players run the game's code
// translated, and its addresses cannot be called there. If anything is missing
// from the game there is no overlay.
#include "frame_stats.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

typedef struct Method Method;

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
    void *(*class_get_type)(void *klass);
    void *(*type_get_object)(void *type);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
    void *(*object_new)(void *klass);
    void *(*string_new)(const char *text);
    void (*free)(void *memory);
    uint32_t (*gchandle_new)(void *object, int pinned);
    void (*gchandle_free)(uint32_t handle);
} il2cpp;

static void (*report)(const char *message);
static volatile int wanted;
static void (*ask_picture)(FrameStatsPicture *picture);
static int loaded, ready, failed, shown;  // shown: the corner it is in

static void *k_gameobject, *k_canvas, *k_image, *k_text, *k_game_text;
static Method *m_ctor, *m_add, *m_go_tr, *m_set_active, *m_keep, *m_find, *m_mode, *m_order, *m_parent, *m_min, *m_max, *m_pivot,
    *m_place, *m_size, *m_color, *m_text_color, *m_get_font, *m_set_font, *m_font_size, *m_wrap, *m_align, *m_set_text, *m_width,
    *m_height, *m_display, *m_system_width, *m_system_height, *m_safe, *m_target, *m_interval;

typedef struct { float x, y, width, height; } Box;  // from the line's top left corner, in units of its text size
#define WIDE 17.8f
#define ROW 1.9f
#define TALL 2.75f
#define GRAPH_LEFT 13.f
#define GRAPH_WIDE 4.2f
#define GRAPH_TALL 1.1f
#define GRAPH_BOTTOM 1.5f

// Bunker's dark colours, as its pages have them.
static const float kPaper[4] = {.098f, .094f, .075f, .78f}, kInk[4] = {.91f, .878f, .78f, 1}, kMuted[4] = {.66f, .635f, .545f, 1};
static const float kLevels[3][4] = {{.66f, .635f, .545f, .8f}, {.88f, .76f, .47f, 1}, {.85f, .41f, .31f, 1}};

// Everything on it: the background, the graph's bars, then the texts.
enum { CARD, BARS, RATE = BARS + FRAME_STATS_BARS, RATE_NAME, TIME, LOW_NAME, LOW, SIZE, HOW, PARTS };
enum { LEFT = 513, RIGHT = 516 };  // TextAlignmentOptions, both in the middle of the box's height
// The numbers end where their boxes do, so what follows them stays in place as they change.
static const struct { Box box; float size; const float *color; int align; const char *text; } kTexts[PARTS - RATE] = {
    [RATE - RATE] = {{0, 0, 2.7f, ROW}, 1.15f, kInk, RIGHT, NULL},
    [RATE_NAME - RATE] = {{3.05f, .08f, 1.8f, ROW}, .7f, kMuted, LEFT, "FPS"},
    [TIME - RATE] = {{4.7f, 0, 3.7f, ROW}, .9f, kInk, RIGHT, NULL},
    [LOW_NAME - RATE] = {{9.f, .08f, 1.2f, ROW}, .7f, kMuted, LEFT, "1%"},
    [LOW - RATE] = {{10.45f, 0, 1.9f, ROW}, .9f, kInk, RIGHT, NULL},
    [SIZE - RATE] = {{.62f, 1.55f, 11, 1}, .62f, kMuted, LEFT, NULL},
    [HOW - RATE] = {{WIDE - .6f - 9, 1.55f, 9, 1}, .62f, kMuted, RIGHT, NULL},
};

// One part: its transform and component, and a bar's height and colour as last set, to set only what changes.
typedef struct {
    void *transform, *component;
    uint32_t handles[2];
    float tall;
    int level;
} Part;
static Part parts[PARTS];
static void *root, *font;
static uint32_t root_handle, font_handle;
static int screen_width, screen_height;
static float safe[4];  // Screen.safeArea: x, y from the bottom left, width, height

static FrameStats stats;

static void say(const char *message) { if (report) report(message); }

#define FIELD(object, offset, type) (*(type *)((uint8_t *)(object) + (offset)))
// A Unity object Unity has not destroyed (m_CachedPtr is cleared then).
static int alive(void *object) { return object && FIELD(object, 16, void *); }

// The garbage collector does not see this file's pointers: a handle keeps each object.
static void keep(void **slot, uint32_t *handle, void *object) {
    if (*handle) il2cpp.gchandle_free(*handle);
    *slot = object;
    *handle = object ? il2cpp.gchandle_new(object, 0) : 0;
}

static void *find_class(const char *ns, const char *name) {
    size_t count = 0;
    void **assemblies = il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
    for (size_t i = 0; i < count; i++) {
        void *klass = il2cpp.class_from_name(il2cpp.assembly_get_image(assemblies[i]), ns, name);
        if (klass) return klass;
    }
    return NULL;
}

// A method the class itself has, by name, parameter count and (when given) its first parameter's type name.
static Method *find_method(void *klass, const char *name, int args, const char *first) {
    void *iter = NULL;
    Method *method;
    while (klass && (method = il2cpp.class_get_methods(klass, &iter))) {
        if (strcmp(il2cpp.method_get_name(method), name) || (int)il2cpp.method_get_param_count(method) != args) continue;
        if (!first) return method;
        char *type = il2cpp.type_get_name(il2cpp.method_get_param(method, 0));
        int same = type && !strcmp(type, first);
        il2cpp.free(type);
        if (same) return method;
    }
    return NULL;
}

static void *call(Method *method, void *object, void **args) {
    if (failed) return NULL;
    void *exception = NULL;
    void *result = il2cpp.runtime_invoke(method, object, args, &exception);
    if (!exception) return result;
    char message[128];
    snprintf(message, sizeof message, "Frame rate overlay: the game refused %s; no overlay", il2cpp.method_get_name(method));
    say(message);
    failed = 1;
    return NULL;
}

static void *type_of(void *klass) { return il2cpp.type_get_object(il2cpp.class_get_type(klass)); }
static int number(Method *method) {
    void *boxed = method ? call(method, NULL, NULL) : NULL;
    return boxed ? FIELD(boxed, 16, int32_t) : 0;
}

static int look_up(void) {
#define CLASS(var, ns, name) if (!(var = find_class(ns, name))) { say("Frame rate overlay: missing class " ns "." name); return -1; }
#define METHOD(var, klass, name, args, first) if (!(var = find_method(klass, name, args, first))) { say("Frame rate overlay: missing method " #klass "." name); return -1; }
    void *k_object, *k_transform, *k_rect, *k_graphic, *k_tmp, *k_screen, *k_application;
    CLASS(k_object, "UnityEngine", "Object") CLASS(k_gameobject, "UnityEngine", "GameObject")
    CLASS(k_transform, "UnityEngine", "Transform") CLASS(k_rect, "UnityEngine", "RectTransform")
    CLASS(k_canvas, "UnityEngine", "Canvas") CLASS(k_graphic, "UnityEngine.UI", "Graphic") CLASS(k_image, "UnityEngine.UI", "Image")
    CLASS(k_tmp, "TMPro", "TMP_Text") CLASS(k_text, "TMPro", "TextMeshProUGUI")
    CLASS(k_game_text, "Dark.View.UserInterface.Parts", "DarkTextMeshPro")
    CLASS(k_screen, "UnityEngine", "Screen") CLASS(k_application, "UnityEngine", "Application")
    METHOD(m_ctor, k_gameobject, ".ctor", 1, "System.String") METHOD(m_add, k_gameobject, "AddComponent", 1, "System.Type")
    METHOD(m_go_tr, k_gameobject, "get_transform", 0, NULL) METHOD(m_set_active, k_gameobject, "SetActive", 1, NULL)
    METHOD(m_keep, k_object, "DontDestroyOnLoad", 1, NULL) METHOD(m_find, k_object, "FindObjectOfType", 1, "System.Type")
    METHOD(m_mode, k_canvas, "set_renderMode", 1, NULL) METHOD(m_order, k_canvas, "set_sortingOrder", 1, NULL)
    METHOD(m_parent, k_transform, "SetParent", 2, "UnityEngine.Transform")
    METHOD(m_min, k_rect, "set_anchorMin", 1, NULL) METHOD(m_max, k_rect, "set_anchorMax", 1, NULL)
    METHOD(m_pivot, k_rect, "set_pivot", 1, NULL) METHOD(m_place, k_rect, "set_anchoredPosition", 1, NULL)
    METHOD(m_size, k_rect, "set_sizeDelta", 1, NULL)
    // A text has a colour setter of its own; runtime_invoke calls exactly the one it is given.
    METHOD(m_color, k_graphic, "set_color", 1, NULL) METHOD(m_text_color, k_tmp, "set_color", 1, NULL)
    METHOD(m_get_font, k_tmp, "get_font", 0, NULL) METHOD(m_set_font, k_tmp, "set_font", 1, NULL)
    METHOD(m_font_size, k_tmp, "set_fontSize", 1, NULL) METHOD(m_wrap, k_tmp, "set_enableWordWrapping", 1, NULL)
    METHOD(m_set_text, k_tmp, "set_text", 1, NULL) METHOD(m_align, k_tmp, "set_alignment", 1, NULL)
    METHOD(m_width, k_screen, "get_width", 0, NULL) METHOD(m_height, k_screen, "get_height", 0, NULL)
#undef CLASS
#undef METHOD
    // The card does without these.
    void *k_display = find_class("UnityEngine", "Display");
    m_display = find_method(k_display, "get_main", 0, NULL);
    m_system_width = find_method(k_display, "get_systemWidth", 0, NULL);
    m_system_height = find_method(k_display, "get_systemHeight", 0, NULL);
    m_safe = find_method(k_screen, "get_safeArea", 0, NULL);
    m_target = find_method(k_application, "get_targetFrameRate", 0, NULL);
    m_interval = find_method(find_class("UnityEngine.Rendering", "OnDemandRendering"), "get_renderFrameInterval", 0, NULL);
    return 0;
}

static float unit(void) { return (float)(screen_height < screen_width ? screen_height : screen_width) * .0175f; }

static void place(int part, Box box) {
    float corner[2] = {0, 1}, at[2] = {box.x * unit(), -box.y * unit()}, size[2] = {box.width * unit(), box.height * unit()};
    void *transform = parts[part].transform;
    call(m_min, transform, (void *[]){corner});
    call(m_max, transform, (void *[]){corner});
    call(m_pivot, transform, (void *[]){corner});
    call(m_place, transform, (void *[]){at});
    call(m_size, transform, (void *[]){size});
}

static Box bar_box(int bar, float tall) {
    float step = GRAPH_WIDE / FRAME_STATS_BARS;
    return (Box){GRAPH_LEFT + (float)bar * step, GRAPH_BOTTOM - tall, step * .7f, tall};
}

// The line in its corner of the part of the screen without a camera hole, everything else on it.
static void arrange(void) {
    int right = shown == FRAME_STATS_TOP_RIGHT || shown == FRAME_STATS_BOTTOM_RIGHT;
    int bottom = shown == FRAME_STATS_BOTTOM_LEFT || shown == FRAME_STATS_BOTTOM_RIGHT;
    float gap = .6f, left = safe[0] / unit(), above = ((float)screen_height - safe[1] - safe[3]) / unit();
    place(CARD, (Box){left + (right ? safe[2] / unit() - WIDE - gap : gap), above + (bottom ? safe[3] / unit() - TALL - gap : gap), WIDE, TALL});
    for (int i = 0; i < FRAME_STATS_BARS; i++) place(BARS + i, bar_box(i, parts[BARS + i].tall));
    for (int i = RATE; i < PARTS; i++) {
        float size = kTexts[i - RATE].size * unit();
        call(m_font_size, parts[i].component, (void *[]){&size});
        place(i, kTexts[i - RATE].box);
    }
}

static void paint(int part, int level) {
    if (parts[part].level == level) return;
    parts[part].level = level;
    call(m_color, parts[part].component, (void *[]){(void *)kLevels[level]});
}

// Always laid out again, by way of an empty text, as the same one twice changes nothing: the game empties its font now and
// then (Gameplay.ClearFontAsset) and tells only its own texts, so one left alone would show pieces of other letters.
static void write(int part, const char *text) {
    call(m_set_text, parts[part].component, (void *[]){il2cpp.string_new("")});
    call(m_set_text, parts[part].component, (void *[]){il2cpp.string_new(text)});
}

// A new object holding one component of klass, under parent when there is one.
static void *add(const char *name, void *klass, void *parent, void **component) {
    void *object = il2cpp.object_new(k_gameobject);
    if (!object) return NULL;
    call(m_ctor, object, (void *[]){il2cpp.string_new(name)});
    *component = call(m_add, object, (void *[]){type_of(klass)});
    uint8_t no = 0;
    if (parent && alive(*component)) call(m_parent, call(m_go_tr, object, NULL), (void *[]){parent, &no});
    return failed || !alive(*component) ? NULL : object;
}

// The font of a text the game shows. There is none for the first moments.
static void *game_font(void) {
    void *text = call(m_find, NULL, (void *[]){type_of(k_game_text)});
    void *found = alive(text) ? call(m_get_font, text, NULL) : NULL;
    return alive(found) ? found : NULL;
}

static int use_font(void) {
    void *found = game_font();
    if (!found) return 0;
    keep(&font, &font_handle, found);
    for (int i = RATE; i < PARTS; i++)
        if (alive(parts[i].component)) call(m_set_font, parts[i].component, (void *[]){font});
    return 1;
}

static int make(void) {
    if (!use_font()) return 0;
    uint8_t hide = 0;
    if (alive(root)) call(m_set_active, root, (void *[]){&hide});  // one that lost a part
    void *canvas = NULL, *made = add("bunker_frame_stats", k_canvas, NULL, &canvas);
    if (made) {
        keep(&root, &root_handle, made);
        call(m_keep, NULL, (void *[]){root});
        int32_t overlay = 0, top = 32000;  // RenderMode.ScreenSpaceOverlay; a canvas's order is 16 bits
        call(m_mode, canvas, (void *[]){&overlay});
        call(m_order, canvas, (void *[]){&top});
    }
    uint8_t no = 0;
    void *parent = made ? call(m_go_tr, root, NULL) : NULL;
    for (int i = 0; i < PARTS && parent && !failed; i++) {
        int text = i >= RATE;
        void *component = NULL, *object = add(text ? "text" : "image", text ? k_text : k_image, parent, &component);
        if (!object) { parent = NULL; break; }
        Part *part = &parts[i];
        keep(&part->component, &part->handles[0], component);
        keep(&part->transform, &part->handles[1], call(m_go_tr, object, NULL));
        part->tall = 0;
        part->level = -1;
        if (i == CARD) parent = part->transform;
        if (i == CARD) call(m_color, component, (void *[]){(void *)kPaper});
        if (!text) continue;
        int32_t align = kTexts[i - RATE].align;
        call(m_set_font, component, (void *[]){font});
        call(m_text_color, component, (void *[]){(void *)kTexts[i - RATE].color});
        call(m_wrap, component, (void *[]){&no});
        call(m_align, component, (void *[]){&align});
    }
    screen_width = 0;  // arranged with the first numbers
    if (!failed && parent) { say("Frame rate overlay: shown"); return 1; }
    if (!failed) say("Frame rate overlay: the game did not make its canvas; no overlay");
    failed = 1;
    return 0;
}

static int complete(void) {
    if (!alive(root)) return 0;
    for (int i = 0; i < PARTS; i++)
        if (!alive(parts[i].component) || !alive(parts[i].transform)) return 0;
    return 1;
}

// Unity's Display.main keeps the display's own size whatever resolution the game set.
static void picture_of(FrameStatsPicture *picture, int width, int height) {
    *picture = (FrameStatsPicture){width, height, 0, 0, "", 0};
    void *display = m_display && m_system_width && m_system_height ? call(m_display, NULL, NULL) : NULL;
    void *across = display ? call(m_system_width, display, NULL) : NULL, *down = across ? call(m_system_height, display, NULL) : NULL;
    if (down) {
        int w = FIELD(across, 16, int32_t), h = FIELD(down, 16, int32_t);
        int turned = (w > h) != (width > height);  // given for the device held the other way
        picture->screen_width = turned ? h : w;
        picture->screen_height = turned ? w : h;
    }
    if (ask_picture) ask_picture(picture);
}

static void draw(const FrameStatsNow *now, int interval, int moved) {
    int width = number(m_width), height = number(m_height), target = number(m_target);
    float area[4] = {0, 0, (float)width, (float)height};
    void *boxed = m_safe ? call(m_safe, NULL, NULL) : NULL;
    if (boxed) memcpy(area, (uint8_t *)boxed + 16, sizeof area);
    if (failed || width <= 0 || height <= 0) return;
    if (moved || width != screen_width || height != screen_height || memcmp(area, safe, sizeof area)) {
        screen_width = width, screen_height = height;
        memcpy(safe, area, sizeof safe);
        arrange();
    }
    if (!alive(font) && !use_font()) return;  // its bundle was unloaded
    float budget = frame_stats_budget(target, interval);
    for (int i = 0; i < FRAME_STATS_BARS; i++) {
        float tall = frame_stats_bar(now->bars[i], budget) * GRAPH_TALL;
        if (tall != parts[BARS + i].tall) place(BARS + i, bar_box(i, parts[BARS + i].tall = tall));
        paint(BARS + i, frame_stats_level(now->bars[i], budget));
    }
    FrameStatsWords words;
    FrameStatsPicture picture;
    picture_of(&picture, width, height);
    frame_stats_words(now, &picture, target, &words);
    for (int i = RATE; i < PARTS; i++)
        if (kTexts[i - RATE].text) write(i, kTexts[i - RATE].text);
    write(RATE, words.rate);
    write(TIME, words.time);
    write(LOW, words.low);
    write(SIZE, words.size);
    write(HOW, words.how);
}

static double seconds(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (double)now.tv_sec + (double)now.tv_nsec / 1e9;
}

void frame_stats_frame(void) {
    static int interval = 1, moved;
    int corner = wanted;
    if (!loaded || failed || (!corner && !shown)) return;
    if (!ready) {
        if (look_up()) { failed = 1; return; }
        ready = 1;
    }
    if (corner != shown) {
        uint8_t on = corner != FRAME_STATS_OFF;
        if (!on != !shown) {
            if (alive(root)) call(m_set_active, root, (void *[]){&on});
            stats.last = 0;
        }
        shown = corner;
        moved = 1;
        if (!on) return;
    }
    FrameStatsNow now;
    if (!frame_stats_add(&stats, seconds(), interval, &now)) return;
    interval = number(m_interval);
    if (!complete() && !make()) return;
    draw(&now, interval, moved);
    moved = 0;
}

void frame_stats_picture(void (*ask)(FrameStatsPicture *picture)) { ask_picture = ask; }

void frame_stats_show(int corner) { wanted = corner; }

int frame_stats_wanted(const char *path) {
    char conf[4096];
    FILE *file = path ? fopen(path, "r") : NULL;
    if (!file) return 0;
    size_t length = fread(conf, 1, sizeof conf - 1, file);
    fclose(file);
    conf[length] = 0;
    return frame_stats_chosen(conf);
}

int frame_stats_init(void *(*resolve)(const char *name), void (*log)(const char *message)) {
    report = log;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_methods)
    LOAD(method_get_name) LOAD(method_get_param_count) LOAD(method_get_param) LOAD(type_get_name) LOAD(class_get_type)
    LOAD(type_get_object) LOAD(runtime_invoke) LOAD(object_new) LOAD(string_new) LOAD(free) LOAD(gchandle_new) LOAD(gchandle_free)
#undef LOAD
    loaded = 1;
    return 0;
}
