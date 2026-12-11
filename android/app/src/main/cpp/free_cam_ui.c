// Free camera: the CAM button in the scenes, for Android, iOS and the desktop players (which build this file
// too). The camera itself is free_cam.c, which calls free_cam_ui_frame after each camera update.
//
// The button is a copy of a button the scene already shows, labelled CAM and placed on the other side of the
// screen: mirrored in the same parent, so it is as far from the left edge as the scene's own is from the right.
// - In the story's 3D scenes it is the AUTO button with its animator (the object
//   Dark.View.HeadUpDisplay.Menu.AutoRunButtonAction._animator is on). The copy's animator is given what the
//   AUTO button's shows: it comes and goes when AUTO does, and while the camera is flown it is lit as AUTO is
//   while it runs (the animator's IsRunning: the light that moves round the border) and stays in view.
// - In the 3D Viewer it is the button that hides the interface
//   (Dark.Game.TurnBattle.HeadUpDisplay.CharacterViewer.CharacterViewerHudVisibleControlButton._button).
// A tap switches the free camera, as F6 and the controller's two sticks do. The copy is made as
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
#define HOSTS (sizeof hosts / sizeof hosts[0])

static void *k_object, *k_component, *k_gameobject, *k_transform, *k_rect, *k_button, *k_text, *k_action, *k_group, *k_animator;
static Method *m_find, *m_instantiate, *m_set_name, *m_component_go, *m_component_tr, *m_go_tr, *m_set_active,
    *m_components, *m_parent, *m_set_parent, *m_get_anchored, *m_set_anchored, *m_get_min, *m_set_min, *m_get_max,
    *m_set_max, *m_get_pivot, *m_set_pivot, *m_set_text, *m_register_tap, *m_register_flag, *m_unregister_flag,
    *m_set_alpha, *m_set_interactable, *m_set_blocks, *m_set_is_enable, *m_set_bool, *m_play, *m_state;
static size_t f_method_ptr, f_target, f_method, f_flag;

static void *copy;           // the CAM button's GameObject
static void *copied;         // the scene's button it was made from
static void *copy_button;    // the copy's DarkButton
static void *tapped;         // the delegate a tap runs (kept by the button's tap event)
static void *copy_animator;  // the copy's animator and the one it follows, when the scene's button has one
static void *followed;
static const Host *host;     // the scene the copy is in
static int lit = -1;         // the copy's running switch as last set
static int settling;         // frames left in which a new copy's cleared event is not a tap
static int shown = -1;       // the copy's active state as last set
static int frames;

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
static int unboxed_bool(void *boxed) { return boxed ? FIELD(boxed, 16, uint8_t) : 0; }
static void *type_of(void *klass) { return il2cpp.type_get_object(il2cpp.class_get_type(klass)); }
// A Unity object Unity has not destroyed (m_CachedPtr is cleared then).
static int alive(void *object) { return object && FIELD(object, 16, void *); }

// Sets the copy's enabled-changed event, which a tap clears.
static void arm(void) {
    if (copy_button && tapped) call(m_register_flag, copy_button, (void *[]){tapped});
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
static void mirror(void *transform) {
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
    float new_min[2] = {1 - max[0], min[1]}, new_max[2] = {1 - min[0], max[1]}, new_pivot[2] = {1 - pivot[0], pivot[1]};
    call(m_set_min, transform, (void *[]){new_min});
    call(m_set_max, transform, (void *[]){new_max});
    call(m_set_pivot, transform, (void *[]){new_pivot});
    call(m_set_anchored, transform, (void *[]){place});
}

// The state an animator's first layer is in (its name's hash), or 0.
static int32_t state_of(void *animator) {
    int32_t layer = 0;
    void *info = call(m_state, animator, (void *[]){&layer});
    return info ? FIELD(info, 16, int32_t) : 0;  // AnimatorStateInfo begins with m_Name
}

static void add_button(Host *in, void *holder, void *button) {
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
    void *parent = source ? call(m_parent, source, NULL) : NULL;
    if (!parent) return;
    uint8_t yes = 1, no = 0;
    void *made = call(m_instantiate, NULL, (void *[]){original});
    void *transform = made ? call(m_go_tr, made, NULL) : NULL;
    if (!transform) return;
    call(m_set_parent, transform, (void *[]){parent, &no});
    call(m_set_name, made, (void *[]){il2cpp.string_new("free_cam_button")});
    mirror(transform);
    void *texts = call(m_components, made, (void *[]){type_of(k_text), &yes, &yes, &yes, &no, NULL});
    for (size_t i = 0; i < array_length(texts); i++)
        call(m_set_text, array_item(texts, i), (void *[]){il2cpp.string_new("CAM")});
    void *own = inside(made, k_button);
    void *action = own ? il2cpp.object_new(k_action) : NULL;
    if (!action || failed) return;
    FIELD(action, f_method_ptr, void *) = m_unregister_flag->pointer;
    FIELD(action, f_target, void *) = own;
    FIELD(action, f_method, void *) = m_unregister_flag;
    call(m_register_tap, own, (void *[]){action});
    copy_button = own;
    tapped = action;
    copy_animator = animator ? inside(made, k_animator) : NULL;
    followed = copy_animator ? animator : NULL;
    if (!copy_animator) {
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
    call(m_set_active, made, (void *[]){&yes});
    arm();
    settling = 30;
    copy = made;
    copied = button;
    host = in;
    lit = -1;
    shown = 1;
    say("Free camera button: added");
}

// The copy's animator shows what the scene's button shows, but while the camera is flown: then it is lit, and
// in view whatever the scene's button does, so the camera can be switched off.
static void follow(void) {
    if (!copy_animator || !alive(copy_animator) || !alive(followed) || shown != 1) return;
    int flown = free_cam_active();
    if (flown != lit) {
        int32_t id = host->running_hash;
        uint8_t value = (uint8_t)flown;
        call(m_set_bool, copy_animator, (void *[]){&id, &value});
        lit = flown;
    }
    int32_t want = flown ? host->shown_hash : state_of(followed);
    if (failed || !want || state_of(copy_animator) == want) return;
    int32_t layer = 0;
    call(m_play, copy_animator, (void *[]){&want, &layer});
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
    METHOD(m_components, k_gameobject, "GetComponentsInternal", 6, NULL)
    METHOD(m_parent, k_transform, "get_parent", 0, NULL)
    METHOD(m_set_parent, k_transform, "SetParent", 2, "UnityEngine.Transform")
    METHOD(m_get_min, k_rect, "get_anchorMin", 0, NULL) METHOD(m_set_min, k_rect, "set_anchorMin", 1, NULL)
    METHOD(m_get_max, k_rect, "get_anchorMax", 0, NULL) METHOD(m_set_max, k_rect, "set_anchorMax", 1, NULL)
    METHOD(m_get_pivot, k_rect, "get_pivot", 0, NULL) METHOD(m_set_pivot, k_rect, "set_pivot", 1, NULL)
    METHOD(m_set_bool, k_animator, "SetBool", 2, "System.Int32") METHOD(m_play, k_animator, "Play", 2, "System.Int32")
    METHOD(m_state, k_animator, "GetCurrentAnimatorStateInfo", 1, NULL)
    METHOD(m_get_anchored, k_rect, "get_anchoredPosition", 0, NULL) METHOD(m_set_anchored, k_rect, "set_anchoredPosition", 1, NULL)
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
    if (!ready || failed) return;
    if (!alive(copy)) { copy = copied = copy_button = tapped = copy_animator = followed = NULL; shown = -1; }
    if (copy_button && allowed && !FIELD(copy_button, f_flag, void *)) {
        arm();
        // The button's own first frames change its enabled state once, which clears the event too.
        if (!failed && !settling) free_cam_toggle();
    }
    if (settling) settling--;
    if (copy && allowed != shown) {
        uint8_t value = (uint8_t)allowed;
        call(m_set_active, copy, (void *[]){&value});
        shown = allowed;
    }
    follow();
    // The scene's button is looked for twice a second, not each frame: the search walks every object.
    if (!allowed || ++frames < 30) return;
    frames = 0;
    Host *in = NULL;
    void *holder = NULL, *button = scene_button(&in, &holder);
    if (!button || failed) return;
    if (copy && copied == button) return;
    if (copy) { uint8_t no = 0; call(m_set_active, copy, (void *[]){&no}); }  // a new scene's button: the old copy rests
    add_button(in, holder, button);
}
