// The scene's free camera controls for Android, iOS and the desktop players.
// free_cam.c calls free_cam_ui_frame after Cinemachine updates the camera.
//
// The controls are copies of a button the scene already shows.
// - In the story's 3D scenes it is the AUTO button with its animator (the object
//   Dark.View.HeadUpDisplay.Menu.AutoRunButtonAction._animator is on). The copy's animator is given what the
//   AUTO button's shows while the game controls the camera. During flight or
//   follow, the selected button uses AUTO's moving border (IsRunning).
// - In the 3D Viewer it is the button that hides the interface
//   (Dark.Game.TurnBattle.HeadUpDisplay.CharacterViewer.CharacterViewerHudVisibleControlButton._button).
//   They sit next to Back and share its visibility, leaving Hide itself usable.
// All buttons fade after three seconds, including the selected one.
// CAM switches the free camera, as F6 and the controller's two sticks do. While
// it's on, TURN and FIXED beside it attach the shot to the character. A tap on
// the active follow mode detaches without losing the shot. Each copy is made as
// bunker_button.c makes its own (Instantiate(Object) + SetParent). It is there only while Pod Programs > Mods
// allows the free camera. If anything is missing there is no button; the shortcuts still work.
//
// The tap is read, not called back: the desktop players run the game's code translated, and it cannot call a
// function of this file through a delegate. The copy's tap event is one of the button's own methods,
// DarkButton.UnRegisterOnChangeEnableEvent, which clears the button's enabled-changed event. That event is
// set here (to the same harmless delegate; the copy's enabled state does not change afterwards), so finding
// it cleared means the button was tapped; it is then set again.
#include "free_cam_ui.h"
#include "free_cam.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef struct { void *pointer; } Method;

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
    void *(*class_get_type)(void *klass);
    void *(*type_get_object)(void *type);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
    void *(*object_new)(void *klass);
    void *(*string_new)(const char *text);
    void (*free)(void *memory);  // for what IL2CPP allocated: in the desktop players that is not this side's heap
    void (*field_static_get_value)(void *field, void *value);
    uint32_t (*gchandle_new)(void *object, int pinned);
    void (*gchandle_free)(uint32_t handle);
} il2cpp;

static void (*report)(const char *message);
static int loaded;   // IL2CPP's functions are resolved
static int ready;    // the game's classes are found
static int failed;   // the game threw: the scene is left as it is

// A scene's button the copy is made from: the component that holds it and the field with its DarkButton. With
// an animator (the field that has it, the static fields with its shown state's and its running switch's
// hashes), the object the animator is on is copied, and the copy's animator follows it.
typedef struct {
    const char *ns, *name, *field, *animator, *shown, *running;
    void *klass;
    size_t offset, animator_offset;
    int32_t shown_hash, running_hash;
} Host;
static Host hosts[] = {
    {"Dark.View.HeadUpDisplay.Menu", "AutoRunButtonAction", "_autoRunButton", "_animator", "kHashAnimationIn", "kHashIsRunning", NULL, 0, 0, 0, 0},
    {"Dark.Game.TurnBattle.HeadUpDisplay.CharacterViewer", "CharacterViewerHudVisibleControlButton", "_button", NULL, NULL, NULL, NULL, 0, 0, 0, 0},
};
enum { STORY, VIEWER };
#define HOSTS (sizeof hosts / sizeof hosts[0])

static void *k_object, *k_component, *k_gameobject, *k_transform, *k_rect, *k_button, *k_text, *k_action, *k_group, *k_animator;
static void *k_viewer_back;
static size_t f_back_button;
static Method *m_find, *m_instantiate, *m_set_name, *m_component_go, *m_component_tr, *m_go_tr, *m_set_active, *m_active, *m_rect,
    *m_components, *m_parent, *m_set_parent, *m_get_anchored, *m_set_anchored, *m_get_min, *m_set_min, *m_get_max,
    *m_set_max, *m_get_pivot, *m_set_pivot, *m_set_text, *m_register_tap, *m_register_flag, *m_unregister_flag,
    *m_set_alpha, *m_set_interactable, *m_set_blocks, *m_set_is_enable, *m_set_bool, *m_play, *m_state;
static Method *m_time, *m_mouse_down, *m_touches, *m_get_component, *m_add_component;
static size_t f_method_ptr, f_target, f_method, f_flag;

typedef struct {
    void *object, *button, *tapped, *animator, *group;
    int lit, shown, settling;
    float alpha;
} Button;

static const struct { const char *name, *label, *selected; FreeCamMode mode; } choices[] = {
    {"free_cam_button", "CAM", "[CAM]", FREE_CAM_FLY},
    {"free_cam_turn", "TURN", "[TURN]", FREE_CAM_RELATIVE},
    {"free_cam_fixed", "FIXED", "[FIXED]", FREE_CAM_FIXED},
    {"free_cam_profile", "TRAIL", "[TRAIL]", FREE_CAM_PROFILE},
};
#define BUTTONS (sizeof choices / sizeof choices[0])
static Button buttons[BUTTONS];
static void *copied;         // the scene's button they were made from
static void *followed;
static const Host *host;     // the scene the copy is in
static int frames;
static FreeCamHud hud;

// Unity can collect a managed wrapper between frames, especially when the
// viewer unloads. Keep the two originals and the five references per button
// until Unity destroys the row or the scene changes. Native destruction still
// clears m_CachedPtr, which is how alive() below detects a scene ending.
static uint32_t handles[2 + 5 * BUTTONS];
static size_t handle_count;

static void retain(void *object) {
    if (object && il2cpp.gchandle_new && il2cpp.gchandle_free) {
        uint32_t handle = il2cpp.gchandle_new(object, 0);
        if (handle) handles[handle_count++] = handle;
    }
}

static void forget_buttons(void) {
    while (handle_count) il2cpp.gchandle_free(handles[--handle_count]);
    memset(buttons, 0, sizeof buttons);
    copied = followed = NULL;
    host = NULL;
    hud = (FreeCamHud){0};
}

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

// A method by name, parameter count and (when given) its first parameter's type name.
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

static int find_offset(void *klass, const char *name, size_t *offset) {
    void *field = klass ? il2cpp.class_get_field_from_name(klass, name) : NULL;
    if (field) *offset = il2cpp.field_get_offset(field);
    return field ? 0 : -1;
}

static void *call(Method *method, void *object, void **args) {
    void *exception = NULL;
    void *result = il2cpp.runtime_invoke(method, object, args, &exception);
    if (exception && !failed) {
        char message[128];
        snprintf(message, sizeof message, "Free camera button: the game refused %s; no button", il2cpp.method_get_name(method));
        say(message);
        failed = 1;
    }
    return exception ? NULL : result;
}

#define FIELD(object, offset, type) (*(type *)((uint8_t *)(object) + (offset)))
static size_t array_length(void *array) { return array ? FIELD(array, 24, size_t) : 0; }
static void *array_item(void *array, size_t i) { return ((void **)((uint8_t *)array + 32))[i]; }
static void *type_of(void *klass) { return il2cpp.type_get_object(il2cpp.class_get_type(klass)); }
// A Unity object Unity has not destroyed (m_CachedPtr is cleared then).
static int alive(void *object) { return object && FIELD(object, 16, void *); }

// Sets the copy's enabled-changed event, which a tap clears.
static void arm(Button *copy) {
    call(m_register_flag, copy->button, (void *[]){copy->tapped});
}

// The scene's button to copy, and the scene it is in.
static void *scene_button(Host **in, void **holder) {
    for (size_t i = 0; i < HOSTS && !failed; i++) {
        if (!hosts[i].klass) continue;
        void *found = call(m_find, NULL, (void *[]){type_of(hosts[i].klass)});
        void *button = alive(found) ? FIELD(found, hosts[i].offset, void *) : NULL;
        if (alive(button)) { *in = &hosts[i]; *holder = found; return button; }
    }
    return NULL;
}

// The first component of this class on the object or under it, also on what is not shown now.
static void *inside(void *object, void *klass) {
    uint8_t yes = 1, no = 0;
    void *all = call(m_components, object, (void *[]){type_of(klass), &yes, &yes, &yes, &no, NULL});
    return array_length(all) ? array_item(all, 0) : NULL;
}

// Moves the copy to where its original would be in a mirror: as far from the parent's left edge as the original
// is from its right edge.
static void mirror(void *transform, size_t slot) {
    static Method **pairs[][2] = {{&m_get_min, &m_set_min}, {&m_get_max, &m_set_max}, {&m_get_pivot, &m_set_pivot}};
    float min[2] = {0, 0}, max[2] = {0, 0}, pivot[2] = {0, 0}, *values[] = {min, max, pivot};
    for (int i = 0; i < 3; i++) {
        void *boxed = call(*pairs[i][0], transform, NULL);
        if (!boxed) return;
        values[i][0] = FIELD(boxed, 16, float);
        values[i][1] = FIELD(boxed, 20, float);
    }
    void *at = call(m_get_anchored, transform, NULL);
    if (!at) return;
    float place[2] = {-FIELD(at, 16, float), FIELD(at, 20, float)};
    if (slot) {
        void *rect = m_rect ? call(m_rect, transform, NULL) : NULL;
        float width = rect ? FIELD(rect, 24, float) : 0;
        place[0] += slot * ((width > 0 ? width : 140) + 12);
    }
    float new_min[2] = {1 - max[0], min[1]}, new_max[2] = {1 - min[0], max[1]}, new_pivot[2] = {1 - pivot[0], pivot[1]};
    call(m_set_min, transform, (void *[]){new_min});
    call(m_set_max, transform, (void *[]){new_max});
    call(m_set_pivot, transform, (void *[]){new_pivot});
    call(m_set_anchored, transform, (void *[]){place});
}

// Hide is centred inside a container only as wide as the button. Mirroring
// within that container would place CAM directly over Hide. Anchor the copies
// to Back's right edge instead, inheriting the viewer's safe area and fade.
static void beside_back(void *transform, size_t slot) {
    float edge[2] = {1, .5f}, pivot[2] = {0, .5f}, place[2] = {18 + 80 * slot, 0};
    call(m_set_min, transform, (void *[]){edge});
    call(m_set_max, transform, (void *[]){edge});
    call(m_set_pivot, transform, (void *[]){pivot});
    call(m_set_anchored, transform, (void *[]){place});
}

static void label_button(void *object, const char *label) {
    uint8_t yes = 1, no = 0;
    void *texts = call(m_components, object, (void *[]){type_of(k_text), &yes, &yes, &yes, &no, NULL});
    for (size_t i = 0; i < array_length(texts); i++)
        call(m_set_text, array_item(texts, i), (void *[]){il2cpp.string_new(label)});
}

// The clock is independent of frame rate, game speed and the number of
// Cinemachine brains. Only a new press wakes the controls, so a held stick
// or an uninterrupted drag can be filmed without the buttons on screen.
static float opacity(FreeCamMode mode) {
    if (!m_time || (!m_mouse_down && !m_touches)) return 1;
    void *clock = call(m_time, NULL, NULL);
    if (!clock) return 1;
    int left = 0;
    void *click = m_mouse_down ? call(m_mouse_down, NULL, (void *[]){&left}) : NULL;
    void *count = m_touches ? call(m_touches, NULL, NULL) : NULL;
    return free_cam_hud_alpha(&hud, FIELD(clock, 16, float), mode,
                              click && FIELD(click, 16, uint8_t), count ? FIELD(count, 16, int) : 0);
}

// The state an animator's first layer is in (its name's hash), or 0.
static int32_t state_of(void *animator) {
    int32_t layer = 0;
    void *info = call(m_state, animator, (void *[]){&layer});
    return info ? FIELD(info, 16, int32_t) : 0;  // AnimatorStateInfo begins with m_Name
}

static int visible_in_mode(size_t slot, FreeCamMode mode) {
    if (!slot) return 1;
    return mode != FREE_CAM_OFF && (choices[slot].mode != FREE_CAM_PROFILE || external_follow_available());
}

static void add_button(size_t slot, void *original, void *parent) {
    Button *copy = &buttons[slot];
    uint8_t yes = 1, no = 0;
    void *made = call(m_instantiate, NULL, (void *[]){original});
    void *transform = made ? call(m_go_tr, made, NULL) : NULL;
    if (!transform) return;
    call(m_set_parent, transform, (void *[]){parent, &no});
    call(m_set_name, made, (void *[]){il2cpp.string_new(choices[slot].name)});
    if (host == &hosts[VIEWER]) beside_back(transform, slot);
    else mirror(transform, slot);
    label_button(made, choices[slot].label);
    void *own = inside(made, k_button);
    void *action = own ? il2cpp.object_new(k_action) : NULL;
    if (!action || failed) return;
    FIELD(action, f_method_ptr, void *) = m_unregister_flag->pointer;
    FIELD(action, f_target, void *) = own;
    FIELD(action, f_method, void *) = m_unregister_flag;
    call(m_register_tap, own, (void *[]){action});
    copy->button = own;
    copy->tapped = action;
    copy->animator = followed ? inside(made, k_animator) : NULL;
    // Fade the copy alone. The scene still controls AUTO and Hide.
    if (m_get_component && m_add_component) {
        void *type = type_of(k_group);
        copy->group = call(m_get_component, made, (void *[]){type});
        if (!copy->group) copy->group = call(m_add_component, made, (void *[]){type});
    }
    if (!copy->animator) {
        // The scene fades its own button in and out through its CanvasGroup; with no animator copied nothing
        // does that for the copy, which is made with whatever the fade was at that moment (often 0). It is
        // shown in full and takes taps.
        void *group = inside(made, k_group);
        if (group) {
            float full = 1;
            call(m_set_alpha, group, (void *[]){&full});
            call(m_set_interactable, group, (void *[]){&yes});
            call(m_set_blocks, group, (void *[]){&yes});
        }
    }
    call(m_set_is_enable, own, (void *[]){&yes});
    uint8_t visible = visible_in_mode(slot, free_cam_mode());
    call(m_set_active, made, (void *[]){&visible});
    copy->object = made;
    copy->alpha = -1;
    copy->lit = -1;
    copy->shown = visible;
    copy->settling = 30;
    arm(copy);
}

static void add_buttons(Host *in, void *holder, void *button) {
    void *animator = in->animator ? FIELD(holder, in->animator_offset, void *) : NULL;
    if (!alive(animator)) animator = NULL;
    if (animator) {
        // Read now: the class has set its static fields by the time one of it is in a scene.
        il2cpp.field_static_get_value(il2cpp.class_get_field_from_name(in->klass, in->shown), &in->shown_hash);
        il2cpp.field_static_get_value(il2cpp.class_get_field_from_name(in->klass, in->running), &in->running_hash);
        if (!in->shown_hash || !in->running_hash) animator = NULL;
    }
    void *original = call(m_component_go, animator ? animator : button, NULL);
    void *source = original ? call(m_go_tr, original, NULL) : NULL;
    void *parent = NULL;
    if (in == &hosts[VIEWER]) {
        void *back = call(m_find, NULL, (void *[]){type_of(k_viewer_back)});
        void *button_back = alive(back) ? FIELD(back, f_back_button, void *) : NULL;
        if (alive(button_back)) parent = call(m_component_tr, button_back, NULL);
    } else if (source) parent = call(m_parent, source, NULL);
    if (!parent) return;
    host = in;
    followed = animator;
    copied = button;
    retain(copied);
    retain(followed);
    for (size_t i = 0; i < BUTTONS && !failed; i++) {
        add_button(i, original, parent);
        retain(buttons[i].object);
        retain(buttons[i].button);
        retain(buttons[i].animator);
        retain(buttons[i].group);
        retain(buttons[i].tapped);
    }
    say("Free camera button: added");
}

// Inactive buttons cannot intercept a press. Hiding the UI never changes the shot.
static void draw_button(size_t slot, float opacity) {
    Button *copy = &buttons[slot];
    FreeCamMode mode = free_cam_mode();
    int visible = opacity > 0 && visible_in_mode(slot, mode);
    if (visible != copy->shown) {
        uint8_t value = (uint8_t)visible;
        call(m_set_active, copy->object, (void *[]){&value});
        copy->shown = visible;
        copy->lit = -1;
        copy->alpha = -1;
        if (visible) {
            // SetActive clears the flag on the next update, just like a tap.
            copy->settling = 2;
            arm(copy);
        }
    }
    if (!visible) return;
    int lit = mode == choices[slot].mode;
    if (lit != copy->lit) {
        if (alive(copy->animator)) {
            int32_t id = host->running_hash;
            uint8_t value = (uint8_t)lit;
            call(m_set_bool, copy->animator, (void *[]){&id, &value});
        } else {
            label_button(copy->object, lit ? choices[slot].selected : choices[slot].label);
        }
        copy->lit = lit;
    }
    if (alive(copy->group) && opacity != copy->alpha) {
        call(m_set_alpha, copy->group, (void *[]){&opacity});
        copy->alpha = opacity;
    }
    if (!alive(copy->animator) || !alive(followed)) return;
    int32_t want = mode != FREE_CAM_OFF ? host->shown_hash : state_of(followed);
    if (failed || !want || state_of(copy->animator) == want) return;
    int32_t layer = 0;
    call(m_play, copy->animator, (void *[]){&want, &layer});
}

static int look_up(void) {
#define CLASS(var, ns, name) if (!(var = find_class(ns, name))) { say("Free camera button: missing class " ns "." name); return -1; }
#define METHOD(var, klass, name, args, first) if (!(var = find_method(klass, name, args, first))) { say("Free camera button: missing method " #klass "." name); return -1; }
    CLASS(k_button, "Dark.View.UserInterface.Parts", "DarkButton")
    CLASS(k_text, "Dark.View.UserInterface.Parts", "DarkTextMeshPro")
    CLASS(k_object, "UnityEngine", "Object") CLASS(k_component, "UnityEngine", "Component")
    CLASS(k_gameobject, "UnityEngine", "GameObject") CLASS(k_transform, "UnityEngine", "Transform")
    CLASS(k_rect, "UnityEngine", "RectTransform") CLASS(k_action, "System", "Action")
    CLASS(k_group, "UnityEngine", "CanvasGroup") CLASS(k_animator, "UnityEngine", "Animator")
    void *delegate;
    CLASS(delegate, "System", "Delegate")
    METHOD(m_find, k_object, "FindObjectOfType", 1, "System.Type")
    METHOD(m_instantiate, k_object, "Instantiate", 1, "UnityEngine.Object")
    METHOD(m_set_name, k_object, "set_name", 1, NULL)
    METHOD(m_component_go, k_component, "get_gameObject", 0, NULL) METHOD(m_component_tr, k_component, "get_transform", 0, NULL)
    METHOD(m_go_tr, k_gameobject, "get_transform", 0, NULL) METHOD(m_set_active, k_gameobject, "SetActive", 1, NULL)
    METHOD(m_active, k_gameobject, "get_activeInHierarchy", 0, NULL)
    m_get_component = find_method(k_gameobject, "GetComponent", 1, "System.Type");
    m_add_component = find_method(k_gameobject, "AddComponent", 1, "System.Type");
    void *input = find_class("UnityEngine", "Input");
    m_mouse_down = find_method(input, "GetMouseButtonDown", 1, NULL);
    m_touches = find_method(input, "get_touchCount", 0, NULL);
    m_time = find_method(find_class("UnityEngine", "Time"), "get_unscaledTime", 0, NULL);
    METHOD(m_components, k_gameobject, "GetComponentsInternal", 6, NULL)
    METHOD(m_parent, k_transform, "get_parent", 0, NULL)
    METHOD(m_set_parent, k_transform, "SetParent", 2, "UnityEngine.Transform")
    METHOD(m_get_min, k_rect, "get_anchorMin", 0, NULL) METHOD(m_set_min, k_rect, "set_anchorMin", 1, NULL)
    METHOD(m_get_max, k_rect, "get_anchorMax", 0, NULL) METHOD(m_set_max, k_rect, "set_anchorMax", 1, NULL)
    METHOD(m_get_pivot, k_rect, "get_pivot", 0, NULL) METHOD(m_set_pivot, k_rect, "set_pivot", 1, NULL)
    METHOD(m_set_bool, k_animator, "SetBool", 2, "System.Int32") METHOD(m_play, k_animator, "Play", 2, "System.Int32")
    METHOD(m_state, k_animator, "GetCurrentAnimatorStateInfo", 1, NULL)
    METHOD(m_get_anchored, k_rect, "get_anchoredPosition", 0, NULL) METHOD(m_set_anchored, k_rect, "set_anchoredPosition", 1, NULL)
    m_rect = find_method(k_rect, "get_rect", 0, NULL);
    METHOD(m_set_text, k_text, "SetText", 1, "System.String")
    METHOD(m_register_tap, k_button, "RegisterTapEvent", 1, NULL) METHOD(m_set_is_enable, k_button, "set_IsEnable", 1, NULL)
    METHOD(m_set_alpha, k_group, "set_alpha", 1, NULL) METHOD(m_set_interactable, k_group, "set_interactable", 1, NULL)
    METHOD(m_set_blocks, k_group, "set_blocksRaycasts", 1, NULL)
    METHOD(m_register_flag, k_button, "RegisterOnChangeEnableEvent", 1, NULL)
    METHOD(m_unregister_flag, k_button, "UnRegisterOnChangeEnableEvent", 0, NULL)
    if (find_offset(k_button, "_onChangeEnable", &f_flag)) { say("Free camera button: missing DarkButton._onChangeEnable"); return -1; }
    if (find_offset(delegate, "method_ptr", &f_method_ptr) || find_offset(delegate, "m_target", &f_target) ||
        find_offset(delegate, "method", &f_method)) return -1;
    // A scene whose class is missing from this game has no CAM button; the others keep theirs.
    int found = 0;
    for (size_t i = 0; i < HOSTS; i++) {
        hosts[i].klass = find_class(hosts[i].ns, hosts[i].name);
        if (i == VIEWER) {
            k_viewer_back = find_class(hosts[i].ns, "CharacterViewerBackView");
            if (find_offset(k_viewer_back, "_backButton", &f_back_button)) hosts[i].klass = NULL;
        }
        if (hosts[i].klass && find_offset(hosts[i].klass, hosts[i].field, &hosts[i].offset)) hosts[i].klass = NULL;
        if (hosts[i].klass && hosts[i].animator) {
            // Without the animator's names the button itself is copied, as where there is no animator.
            void *in = il2cpp.class_get_field_from_name(hosts[i].klass, hosts[i].shown);
            void *running = il2cpp.class_get_field_from_name(hosts[i].klass, hosts[i].running);
            if (!in || !running || !il2cpp.field_static_get_value || find_offset(hosts[i].klass, hosts[i].animator, &hosts[i].animator_offset))
                hosts[i].animator = NULL;
        }
        found += hosts[i].klass != NULL;
    }
    if (!found) { say("Free camera button: the scenes' buttons are not in this game"); return -1; }
#undef CLASS
#undef METHOD
    return 0;
}

int free_cam_ui_init(void *(*resolve)(const char *name), void (*log)(const char *message)) {
    report = log;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_methods)
    LOAD(method_get_name) LOAD(method_get_param_count) LOAD(method_get_param) LOAD(type_get_name)
    LOAD(class_get_field_from_name) LOAD(field_get_offset) LOAD(class_get_type) LOAD(type_get_object) LOAD(runtime_invoke)
    LOAD(object_new) LOAD(string_new) LOAD(free)
#undef LOAD
    *(void **)&il2cpp.field_static_get_value = resolve("il2cpp_field_static_get_value");  // only for the animated copy
    *(void **)&il2cpp.gchandle_new = resolve("il2cpp_gchandle_new");
    *(void **)&il2cpp.gchandle_free = resolve("il2cpp_gchandle_free");
    loaded = 1;
    return 0;
}

void free_cam_ui_ready(void) {
    if (!loaded || ready) return;
    if (look_up()) { say("Free camera button: unsupported game; no button"); return; }
    ready = 1;
    say("Free camera button: ready");
}

void free_cam_ui_frame(int allowed) {
    if (!ready) return;
    if (copied && (failed || !alive(copied) || !alive(buttons[0].object))) forget_buttons();
    if (failed) return;
    if (!allowed) hud = (FreeCamHud){0};
    float alpha = allowed && alive(buttons[0].object) ? opacity(free_cam_mode()) : 0;
    for (size_t i = 0; i < BUTTONS && !failed; i++) {
        Button *copy = &buttons[i];
        if (!alive(copy->object) || !alive(copy->button)) continue;
        if (allowed && copy->shown && !FIELD(copy->button, f_flag, void *)) {
            arm(copy);
            // The first frames of a new copy can clear the event too.
            if (!failed && !copy->settling) {
                if (!i) free_cam_toggle();
                else free_cam_request_follow(choices[i].mode);
            }
        }
        if (copy->settling) copy->settling--;
        draw_button(i, alpha);
    }
    // The scene's button is looked for twice a second, not each frame: the search walks every object.
    if (!allowed || ++frames < 30) return;
    frames = 0;
    // The 3D Viewer puts the holder component on the button itself. Searching
    // again while the original is present can find our own copy and clone it.
    if (alive(copied) && alive(buttons[0].object)) {
        void *object = call(m_component_go, copied, NULL);
        void *active = alive(object) ? call(m_active, object, NULL) : NULL;
        if (active && FIELD(active, 16, uint8_t)) return;
    }
    Host *in = NULL;
    void *holder = NULL, *button = scene_button(&in, &holder);
    if (!button || failed) return;
    for (size_t i = 0; i < BUTTONS; i++) if (buttons[i].button == button) return;
    if (copied == button && alive(buttons[0].object)) return;
    for (size_t i = 0; i < BUTTONS; i++) {
        if (alive(buttons[i].object)) draw_button(i, 0);
    }
    forget_buttons();
    add_buttons(in, holder, button);
}
