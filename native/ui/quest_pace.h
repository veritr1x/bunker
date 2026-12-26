// The Subquests list while it is open, on phones and emulators: less work for
// each animated badge and for each frame of a drag. Included by
// in_game_filter.h after subquest_rows.h.
#ifdef BUNKER_MOBILE_QUEST_ROWS
// 1. The badges glow in a loop. Unity calls OnDidApplyAnimationProperties for
// every image an animator wrote, and Graphic then rebuilds its layout,
// material and mesh. When only the colour differs from the last call, rebuild
// the mesh alone, as setting Graphic.color does.
#define QUEST_TINTS 1024
static struct {
    size_t (*size)(void *klass);
    Method *vertices;
    void (*original[2])(void *, Method *);
    size_t color;
    int ready;
    struct { void *self; uint32_t rest; } seen[QUEST_TINTS];
} quest_tint;

static void quest_tint_apply(int kind, void *self, Method *method) {
    if (!quest_rows.list) { quest_tint.original[kind](self, method); return; }
    // Everything the object holds apart from its header and its colour.
    size_t size = quest_tint.size(search_ui.object_class(self));
    uint32_t rest = 2166136261u;
    for (size_t at = 24; at + 4 <= size; at += 4)
        if (at < quest_tint.color || at >= quest_tint.color + 16) rest = (rest ^ FIELD(self, at, uint32_t)) * 16777619u;
    size_t i = ((uintptr_t)self >> 4 ^ (uintptr_t)self >> 14) % QUEST_TINTS;
    if (quest_tint.seen[i].self == self && quest_tint.seen[i].rest == rest) {
        filter_invoke(quest_tint.vertices, self, NULL);
        return;
    }
    quest_tint.original[kind](self, method);
    quest_tint.seen[i].self = self;
    quest_tint.seen[i].rest = rest;
}
static void quest_tint_graphic(void *self, Method *method) { quest_tint_apply(0, self, method); }
static void quest_tint_image(void *self, Method *method) { quest_tint_apply(1, self, method); }

// 2. While a finger drags the list nothing under it can be pressed, but the
// game still tests every visible graphic against it on every frame. A touch
// finds its target as before when it starts, and until the drag begins.
static struct {
    void (*original)(void *, void *, void *, Method *);
    size_t dragging;
} quest_ray;

static void quest_raycast(void *self, void *event, void *results, Method *method) {
    if (quest_rows.list && event && FIELD(event, quest_ray.dragging, uint8_t)) return;
    quest_ray.original(self, event, results, method);
}

static void quest_pace_bind(void) {
    // What was seen while another page was open says nothing about this one.
    memset(quest_tint.seen, 0, sizeof quest_tint.seen);
    if (quest_tint.ready) return;
    quest_tint.ready = 1;
    void *graphic = find_class("UnityEngine.UI", "Graphic"), *image = find_class("UnityEngine.UI", "Image");
    Method *base = graphic ? find_method(graphic, "OnDidApplyAnimationProperties", 0, NULL) : NULL;
    Method *own = image ? find_method(image, "OnDidApplyAnimationProperties", 0, NULL) : NULL;
    quest_tint.vertices = graphic ? find_method(graphic, "SetVerticesDirty", 0, NULL) : NULL;
    if (base && quest_tint.size && quest_tint.vertices && !find_offset(graphic, "m_Color", &quest_tint.color)) {
        quest_tint.original[0] = (void (*)(void *, Method *))base->pointer;
        base->pointer = (void *)quest_tint_graphic;
        if (own && own != base) {
            quest_tint.original[1] = (void (*)(void *, Method *))own->pointer;
            own->pointer = (void *)quest_tint_image;
        }
    }
    // The EventSystem calls Raycast through the class's table of virtual
    // methods, where each entry is {code, method}.
    void **caster = find_class("UnityEngine.UI", "GraphicRaycaster");
    void *event = find_class("UnityEngine.EventSystems", "PointerEventData");
    Method *raycast = caster ? find_method(caster, "Raycast", 2, NULL) : NULL;
    if (!raycast || !event || find_offset(event, "<dragging>k__BackingField", &quest_ray.dragging)) return;
    for (int i = 16; i < 180; ++i) {
        if (caster[i] != raycast->pointer || caster[i + 1] != (void *)raycast) continue;
        quest_ray.original = (void (*)(void *, void *, void *, Method *))raycast->pointer;
        caster[i] = (void *)quest_raycast;
        break;
    }
}
#endif
