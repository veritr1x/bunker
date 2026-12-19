// Mama's notice dots kept on the notice, for Android, iOS and the desktop
// players.
//
// The notice Mama holds on her menu has a row of dots below it, one for each
// notice (Dark.View.UserInterface.Parts.DarkIndicator, a dot per notice in
// _indicatorList, _margin apart). With Everything open there are hundreds of
// notices, and the row runs off both sides of the screen. Once a row has more
// dots than fit under the notice, only the dots that fit are shown, around the
// active one, with an arrow at each end that has more beyond it: the dot just
// past the edge, cut to the half of its diamond that points outwards. The
// game's own dots, sprites and highlight are used; no dot is made or removed,
// and the game's indicator code runs as before. Shorter rows (the Summons
// pages and Mama's notice without Everything open) are left alone.
//
// The indicators are found by type every second or so and then followed by a
// weak handle; the row is checked every few frames for a new active notice,
// and set again if the game lays it out afresh.
#include "notice_dots.h"
#include "notice_dots_layout.h"

#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef struct { void *pointer; } Method;  // Il2Cpp MethodInfo starts with its code pointer.
typedef struct { float x, y; } Point;
#define FIELD(object, offset, type) (*(type *)((uint8_t *)(object) + (offset)))

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    Method *(*class_get_method_from_name)(void *klass, const char *name, int args);
    void *(*class_get_field_from_name)(void *klass, const char *name);
    size_t (*field_get_offset)(void *field);
    void *(*class_get_type)(void *klass);
    void *(*type_get_object)(void *type);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
    uint32_t (*gchandle_new_weakref)(void *object, int track_resurrection);
    void *(*gchandle_get_target)(uint32_t handle);
    void (*gchandle_free)(uint32_t handle);
} il2cpp;

static void (*report)(const char *message);
static int loaded, ready, failed;
static void *k_indicator;
static Method *m_find, *m_go, *m_transform, *m_set_active, *m_active_self, *m_rect, *m_parent,
    *m_get_position, *m_set_position, *m_set_type, *m_set_fill_method, *m_set_fill_origin, *m_set_fill_amount;
static size_t f_list, f_active, f_alive;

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

static int find_offset(void *klass, const char *name, size_t *offset) {
    void *field = klass ? il2cpp.class_get_field_from_name(klass, name) : NULL;
    if (field) *offset = il2cpp.field_get_offset(field);
    return field ? 0 : -1;
}

static void *call(Method *method, void *object, void **args) {
    void *exception = NULL;
    void *result = il2cpp.runtime_invoke(method, object, args, &exception);
    return exception ? NULL : result;
}

static int look_up(void) {
    void *object = find_class("UnityEngine", "Object"), *component = find_class("UnityEngine", "Component");
    void *gameobject = find_class("UnityEngine", "GameObject"), *transform = find_class("UnityEngine", "Transform");
    void *rect = find_class("UnityEngine", "RectTransform"), *image = find_class("UnityEngine.UI", "Image");
    k_indicator = find_class("Dark.View.UserInterface.Parts", "DarkIndicator");
    if (!object || !component || !gameobject || !transform || !rect || !image || !k_indicator) return -1;
#define METHOD(var, klass, name, args) if (!(var = il2cpp.class_get_method_from_name(klass, name, args))) return -1;
    METHOD(m_find, object, "FindObjectsOfType", 1)
    METHOD(m_go, component, "get_gameObject", 0) METHOD(m_transform, component, "get_transform", 0)
    METHOD(m_set_active, gameobject, "SetActive", 1) METHOD(m_active_self, gameobject, "get_activeSelf", 0)
    METHOD(m_parent, transform, "get_parent", 0)
    METHOD(m_rect, rect, "get_rect", 0)
    METHOD(m_get_position, rect, "get_anchoredPosition", 0) METHOD(m_set_position, rect, "set_anchoredPosition", 1)
    METHOD(m_set_type, image, "set_type", 1) METHOD(m_set_fill_method, image, "set_fillMethod", 1)
    METHOD(m_set_fill_origin, image, "set_fillOrigin", 1) METHOD(m_set_fill_amount, image, "set_fillAmount", 1)
#undef METHOD
    return find_offset(k_indicator, "_indicatorList", &f_list) || find_offset(k_indicator, "_activeIndicatorIndex", &f_active) ||
           find_offset(object, "m_CachedPtr", &f_alive);
}

// List<T>: its array (_items) and length (_size); an array's items start at 32.
static int list_size(void *list) { return list ? FIELD(list, 24, int) : 0; }
static void *list_item(void *list, int i) { return ((void **)((uint8_t *)FIELD(list, 16, void *) + 32))[i]; }

static void *rect_of(void *component) { return component ? call(m_transform, component, NULL) : NULL; }
static float rect_width(void *transform) {
    void *rect = transform ? call(m_rect, transform, NULL) : NULL;
    return rect ? FIELD(rect, 16 + 8, float) : 0;  // Rect: x, y, width, height
}
static int position(void *item, Point *out) {
    void *boxed = call(m_get_position, rect_of(item), NULL);
    if (boxed) *out = FIELD(boxed, 16, Point);
    return boxed ? 0 : -1;
}

enum { HIDDEN, DOT, LEFT, RIGHT };

static void show(void *item, int state, Point at) {
    void *go = call(m_go, item, NULL);
    if (!go) return;
    uint8_t on = state != HIDDEN;
    call(m_set_active, go, (void *[]){&on});
    if (!on) return;
    int type = state == DOT ? 0 : 3, method = 0, origin = state == RIGHT;  // Simple, or Filled from one side
    float amount = state == DOT ? 1.f : .5f;
    call(m_set_type, item, (void *[]){&type});
    if (state != DOT) {
        call(m_set_fill_method, item, (void *[]){&method});
        call(m_set_fill_origin, item, (void *[]){&origin});
    }
    call(m_set_fill_amount, item, (void *[]){&amount});
    call(m_set_position, rect_of(item), (void *[]){&at});
}

#define TRACKED 4
typedef struct {
    uint32_t handle;
    void *list, *head;  // the row last seen: its list and first dot
    int count, slots, first, applied;
    float center, y, step;
} Row;
static Row rows[TRACKED];

static void forget(Row *row) {
    if (row->handle) il2cpp.gchandle_free(row->handle);
    memset(row, 0, sizeof *row);
}

static void *alive(Row *row) {
    void *indicator = row->handle ? il2cpp.gchandle_get_target(row->handle) : NULL;
    if (row->handle && (!indicator || !FIELD(indicator, f_alive, void *))) forget(row);
    return row->handle ? indicator : NULL;
}

static void search(void) {
    void *type = il2cpp.type_get_object(il2cpp.class_get_type(k_indicator));
    void *found = call(m_find, NULL, (void *[]){type});
    size_t n = found ? FIELD(found, 24, size_t) : 0;
    for (size_t i = 0; i < n; i++) {
        void *indicator = ((void **)((uint8_t *)found + 32))[i];
        Row *free_row = NULL;
        int known = 0;
        for (int r = 0; r < TRACKED && !known; r++) {
            void *now = alive(&rows[r]);
            if (now == indicator) known = 1;
            else if (!now && !free_row) free_row = &rows[r];
        }
        if (!known && free_row) free_row->handle = il2cpp.gchandle_new_weakref(indicator, 0);
    }
}

// The game laid the row out (again): where its dots are, and how many fit under the notice.
static void measure(Row *row, void *indicator, void *list, int count) {
    Point a, b;
    row->list = list;
    row->head = list_item(list, 0);
    row->count = count;
    row->applied = 0;
    row->slots = 0;
    if (count < 2 || position(list_item(list, 0), &a) || position(list_item(list, 1), &b) || !(fabsf(b.x - a.x) > 0)) return;
    row->step = b.x - a.x;
    row->center = a.x + row->step * (float)(count - 1) / 2;
    row->y = a.y;
    // The notice is the indicator's parent: its width, as wide as the notice Mama holds.
    void *own = rect_of(indicator), *notice = own ? call(m_parent, own, NULL) : NULL;
    float width = rect_width(notice);
    row->slots = notice_dots_slots(width, fabsf(row->step));
    if (count > row->slots + 2) {
        char message[160];
        snprintf(message, sizeof message, "Notice dots: %d notices, %d dots shown (notice %.0f wide, dots %.1f apart, row %.0f)",
                 count, row->slots, width, fabsf(row->step), rect_width(own));
        say(message);
    }
}

static void update(Row *row, void *indicator) {
    void *list = FIELD(indicator, f_list, void *);
    int count = list_size(list);
    if (!count) return;
    if (list != row->list || count != row->count || list_item(list, 0) != row->head) measure(row, indicator, list, count);
    if (!row->slots || count <= row->slots + 2) return;
    int active = FIELD(indicator, f_active, int);
    if (row->applied) {
        // A dot that should be hidden is shown again: the game set the row up afresh.
        void *go = call(m_go, list_item(list, row->first > 1 ? 0 : count - 1), NULL);
        void *on = go ? call(m_active_self, go, NULL) : NULL;
        if (on && FIELD(on, 16, uint8_t)) measure(row, indicator, list, count);
        if (!row->slots) return;
    }
    int first = notice_dots_first(count, active, row->slots, row->applied ? row->first : -1);
    if (row->applied && first == row->first) return;
    int old = row->applied ? row->first : -1;
    for (int i = 0; i < count; i++) {
        int state = i >= first && i < first + row->slots ? DOT
                  : i == first - 1 ? LEFT
                  : i == first + row->slots ? RIGHT : HIDDEN;
        int was_near = old >= 0 && i >= old - 1 && i <= old + row->slots;
        if (state == HIDDEN && row->applied && !was_near) continue;  // already hidden
        float slot = (float)(i - first) - (float)(row->slots - 1) / 2;
        show(list_item(list, i), state, (Point){row->center + slot * row->step, row->y});
    }
    row->first = first;
    row->applied = 1;
}

void notice_dots_tick(void) {
    static unsigned frames;
    if (!loaded || failed) return;
    if (!ready) {
        if (look_up()) {
            failed = 1;
            return say("Notice dots: unsupported game; Mama's notice keeps its full row of dots");
        }
        ready = 1;
    }
    if (frames++ % 60 == 0) search();
    if (frames % 6) return;
    for (int r = 0; r < TRACKED; r++) {
        void *indicator = alive(&rows[r]);
        if (indicator) update(&rows[r], indicator);
    }
}

int notice_dots_init(void *(*resolve)(const char *name), void (*log)(const char *message)) {
    report = log;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_method_from_name)
    LOAD(class_get_field_from_name) LOAD(field_get_offset) LOAD(class_get_type) LOAD(type_get_object) LOAD(runtime_invoke)
    LOAD(gchandle_new_weakref) LOAD(gchandle_get_target) LOAD(gchandle_free)
#undef LOAD
    loaded = 1;
    return 0;
}
