// Pause and LOG beside the game's SKIP, and the log itself: the story's
// latest lines over the scene, to read again without leaving the game. The
// pause is story_pause.c's, the lines are the ones story_log.c keeps.
//
// - The buttons are copies of a button the scene already shows, made as
//   free_cam_ui.c makes its own (Instantiate(Object) + SetParent, and the tap
//   read from the button's enabled-changed event: the game's translated code
//   cannot call a function of this file). They lie right under that button
//   among its neighbours, so what covers it covers them.
//   - In a story scene it is SKIP (Dark.View.HeadUpDisplay.Mission
//     .RecollectionMenuAction._menuButton). The copies hang to its left and
//     come and go with it: the game shows it for a moment after a tap.
//   - In the Cage it is AUTO (AutoRunButtonAction), and the copies show when
//     AUTO does: not in the menus, nor while nobody can walk. They are left of
//     AUTO, or under the message box while there is one, whose speaker's name
//     can be as long as the space beside AUTO.
//   - While the story is paused the game takes no taps, and it hides AUTO
//     unless the walk was automatic. So this file does what the game did: the
//     buttons (with SKIP, unless the game does not let this scene be skipped,
//     and with AUTO where the game left it) show for a moment after the pause
//     began and after each tap. The tap that brings them back falls on a clear
//     canvas over the game: under it, it would end an automatic walk.
// - A button looks away while the game is paused (DarkButton
//   ._isCheckOtherState). The copies do not: one of them ends the pause.
// - The log is a canvas of its own. The player's input layer, or on a phone
//   story_touch.c, hands this file the pointer and the keys first
//   (story_hud_input), and the game gets nothing while the log is open. It is
//   read from the file each time it opens, as one text in the font of the
//   game's own buttons, the newest line at the bottom. The story is paused
//   meanwhile.
// - A line that was spoken has a mark left of it. A tap on the line speaks it
//   again (story_voice.c), and one more tap stops that. TextMeshPro breaks the
//   lines, so once it has drawn them it is asked where each of these came to
//   lie, by the <link>s around them. Where it cannot be, the lines are there
//   without marks.
// - It has no words but LOG, as the game's own buttons are in every language.
// - LOG shows unless Pod Programs > Mods hides it, and the pause button only
//   when Mods turns it on (android_mods.py). Its file is read again while the
//   game runs, so a choice shows at once. The pause's key works without its
//   button.
// If anything is missing there are no buttons: the key goes on working.
#include "story_hud.h"

#include "story_log_format.h"
#include "story_pause.h"
#include "story_voice.h"

#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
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
    void (*field_static_get_value)(void *field, void *value);
    void *(*class_get_type)(void *klass);
    void *(*type_get_object)(void *type);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
    void *(*object_new)(void *klass);
    void *(*array_new)(void *klass, uintptr_t length);
    void *(*string_new)(const char *text);
    void (*free)(void *memory);
    uint32_t (*gchandle_new)(void *object, int pinned);
    void (*gchandle_free)(uint32_t handle);
} il2cpp;

#define FIELD(object, offset, type) (*(type *)((uint8_t *)(object) + (offset)))
#define TAIL_BYTES (64 * 1024)  // of the file, read when the log opens
#define TEXT_BYTES (24 * 1024)  // of text shown: TextMeshPro draws up to 16383 characters in one piece
#define LINES STORY_LOG_LINES
#define LOOK_FRAMES 30          // between two looks for the scene's button: each one walks every object
#define FADE .25f               // seconds in which the Cage's buttons go
#define STAY 3.f                // and how long the buttons show after a tap while the story is paused: as long as the game shows SKIP
#define SPOKEN 3.f              // and stay under the message box after its last line: between two lines it is empty for a moment

static void (*report)(const char *message);
static char target[1024], choices[1024];
static int looked_up;  // 0 not yet, 1 found, -1 missing
static int failed;     // the game threw: nothing more is drawn until it restarts

static void *k_skip, *k_auto, *k_radio, *k_gameobject, *k_canvas, *k_image, *k_raw, *k_text, *k_game_text, *k_mask, *k_group, *k_button,
    *k_action, *k_animator, *k_texture, *k_pixel, *k_raycaster;
static Method *m_find, *m_instantiate, *m_destroy, *m_set_name, *m_component_go, *m_component_tr, *m_go_tr, *m_set_active, *m_components,
    *m_get_component, *m_add, *m_ctor, *m_get_layer, *m_set_layer, *m_get_parent, *m_set_parent, *m_to_world, *m_to_local;
static Method *m_get_rect, *m_get_place, *m_place, *m_min, *m_max, *m_pivot, *m_size;
static Method *m_mode, *m_order, *m_color, *m_raycast, *m_set_texture, *m_alpha, *m_new_texture, *m_pixels, *m_apply;
static Method *m_get_font, *m_set_font, *m_font_size, *m_text_color, *m_wrap, *m_align, *m_set_text, *m_spacing, *m_preferred;
static Method *m_register_tap, *m_register_flag, *m_unregister_flag, *m_set_is_enable, *m_play, *m_state, *m_time, *m_get_index, *m_set_index,
    *m_show_skip, *m_hidden_skip, *m_show_auto;
static Method *m_element;  // for the lines with a voice: these may be missing
static size_t f_laid_out, f_links, f_link_count, f_letters, f_link_from, f_link_length, f_above, f_below;
static size_t f_skip_button, f_skip_enabled, f_skip_master, f_auto_button, f_auto_animator, f_auto_shown, f_flag, f_other, f_method_ptr, f_target, f_method,
    f_box_text, f_playing, f_tap;
static void *in_field;  // AUTO's animation while it shows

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
        if (strcmp(il2cpp.method_get_name(method), name) || (int)il2cpp.method_get_param_count(method) != args) continue;
        if (!first) return method;
        char *type = il2cpp.type_get_name(il2cpp.method_get_param(method, 0));
        int same = type && !strcmp(type, first);
        il2cpp.free(type);
        if (same) return method;
    }
    return NULL;
}

static int offset(void *klass, const char *name, size_t *out) {
    void *field = klass ? il2cpp.class_get_field_from_name(klass, name) : NULL;
    if (field) *out = il2cpp.field_get_offset(field);
    return field != NULL;
}

static void *call(Method *method, void *object, void **args) {
    if (failed) return NULL;
    void *exception = NULL, *result = il2cpp.runtime_invoke(method, object, args, &exception);
    if (!exception) return result;
    char line[160];
    snprintf(line, sizeof line, "Story buttons: the game refused %s; no buttons until it restarts", il2cpp.method_get_name(method));
    say(line);
    failed = 1;
    return NULL;
}

static void *type_of(void *klass) { return il2cpp.type_get_object(il2cpp.class_get_type(klass)); }
static int alive(void *object) { return object && FIELD(object, 16, void *); }  // not destroyed by Unity
static size_t length_of(void *array) { return array ? FIELD(array, 24, size_t) : 0; }
static void *item(void *array, size_t i) { return ((void **)((uint8_t *)array + 32))[i]; }

static int look_up(void) {
#define CLASS(var, ns, name) if (!(var = find_class(ns, name))) { say("Story buttons: missing class " ns "." name); return -1; }
#define METHOD(var, klass, name, args, first) if (!(var = find_method(klass, name, args, first))) { say("Story buttons: missing method " #klass "." name); return -1; }
#define OFFSET(var, klass, name) if (!offset(klass, name, &var)) { say("Story buttons: missing field " #klass "." name); return -1; }
    void *k_object, *k_component, *k_transform, *k_rect, *k_graphic, *k_tmp, *k_delegate, *k_kernel, *k_player;
    CLASS(k_object, "UnityEngine", "Object") CLASS(k_component, "UnityEngine", "Component") CLASS(k_gameobject, "UnityEngine", "GameObject")
    CLASS(k_transform, "UnityEngine", "Transform") CLASS(k_rect, "UnityEngine", "RectTransform") CLASS(k_canvas, "UnityEngine", "Canvas")
    CLASS(k_group, "UnityEngine", "CanvasGroup") CLASS(k_animator, "UnityEngine", "Animator") CLASS(k_texture, "UnityEngine", "Texture2D")
    CLASS(k_pixel, "UnityEngine", "Color32")
    CLASS(k_graphic, "UnityEngine.UI", "Graphic") CLASS(k_image, "UnityEngine.UI", "Image") CLASS(k_raw, "UnityEngine.UI", "RawImage")
    CLASS(k_mask, "UnityEngine.UI", "RectMask2D") CLASS(k_raycaster, "UnityEngine.UI", "GraphicRaycaster")
    CLASS(k_tmp, "TMPro", "TMP_Text") CLASS(k_text, "TMPro", "TextMeshProUGUI")
    CLASS(k_game_text, "Dark.View.UserInterface.Parts", "DarkTextMeshPro") CLASS(k_button, "Dark.View.UserInterface.Parts", "DarkButton")
    CLASS(k_action, "System", "Action") CLASS(k_delegate, "System", "Delegate") CLASS(k_kernel, "Dark", "KernelGameplay")
    CLASS(k_skip, "Dark.View.HeadUpDisplay.Mission", "RecollectionMenuAction")
    CLASS(k_auto, "Dark.View.HeadUpDisplay.Menu", "AutoRunButtonAction")
    CLASS(k_radio, "Dark.View.HeadUpDisplay.RadioMessage", "TowerRadioMessageView")
    CLASS(k_player, "Dark.View.HeadUpDisplay.EventMessage", "EventMessageTextPlayer")
    METHOD(m_find, k_object, "FindObjectOfType", 1, "System.Type") METHOD(m_instantiate, k_object, "Instantiate", 1, "UnityEngine.Object")
    METHOD(m_destroy, k_object, "Destroy", 1, "UnityEngine.Object") METHOD(m_set_name, k_object, "set_name", 1, NULL)
    METHOD(m_component_go, k_component, "get_gameObject", 0, NULL) METHOD(m_component_tr, k_component, "get_transform", 0, NULL)
    METHOD(m_ctor, k_gameobject, ".ctor", 1, "System.String") METHOD(m_go_tr, k_gameobject, "get_transform", 0, NULL)
    METHOD(m_set_active, k_gameobject, "SetActive", 1, NULL) METHOD(m_components, k_gameobject, "GetComponentsInternal", 6, NULL)
    METHOD(m_get_component, k_gameobject, "GetComponent", 1, "System.Type") METHOD(m_add, k_gameobject, "AddComponent", 1, "System.Type")
    METHOD(m_get_layer, k_gameobject, "get_layer", 0, NULL) METHOD(m_set_layer, k_gameobject, "set_layer", 1, NULL)
    METHOD(m_get_parent, k_transform, "get_parent", 0, NULL) METHOD(m_set_parent, k_transform, "SetParent", 2, "UnityEngine.Transform")
    METHOD(m_to_world, k_transform, "TransformPoint", 1, "UnityEngine.Vector3") METHOD(m_to_local, k_transform, "InverseTransformPoint", 1, "UnityEngine.Vector3")
    METHOD(m_get_rect, k_rect, "get_rect", 0, NULL) METHOD(m_get_place, k_rect, "get_anchoredPosition", 0, NULL)
    METHOD(m_place, k_rect, "set_anchoredPosition", 1, NULL) METHOD(m_min, k_rect, "set_anchorMin", 1, NULL)
    METHOD(m_max, k_rect, "set_anchorMax", 1, NULL) METHOD(m_pivot, k_rect, "set_pivot", 1, NULL) METHOD(m_size, k_rect, "set_sizeDelta", 1, NULL)
    METHOD(m_mode, k_canvas, "set_renderMode", 1, NULL) METHOD(m_order, k_canvas, "set_sortingOrder", 1, NULL)
    METHOD(m_color, k_graphic, "set_color", 1, NULL) METHOD(m_raycast, k_graphic, "set_raycastTarget", 1, NULL)
    METHOD(m_set_texture, k_raw, "set_texture", 1, NULL) METHOD(m_alpha, k_group, "set_alpha", 1, NULL)
    METHOD(m_new_texture, k_texture, ".ctor", 4, "System.Int32") METHOD(m_pixels, k_texture, "SetPixels32", 1, NULL)
    METHOD(m_apply, k_texture, "Apply", 2, NULL)
    METHOD(m_get_font, k_tmp, "get_font", 0, NULL) METHOD(m_set_font, k_tmp, "set_font", 1, NULL) METHOD(m_font_size, k_tmp, "set_fontSize", 1, NULL)
    METHOD(m_text_color, k_tmp, "set_color", 1, NULL) METHOD(m_wrap, k_tmp, "set_enableWordWrapping", 1, NULL)
    METHOD(m_align, k_tmp, "set_alignment", 1, NULL) METHOD(m_set_text, k_tmp, "set_text", 1, NULL) METHOD(m_spacing, k_tmp, "set_lineSpacing", 1, NULL)
    METHOD(m_preferred, k_tmp, "GetPreferredValues", 2, "System.Single")
    METHOD(m_register_tap, k_button, "RegisterTapEvent", 1, NULL) METHOD(m_register_flag, k_button, "RegisterOnChangeEnableEvent", 1, NULL)
    METHOD(m_unregister_flag, k_button, "UnRegisterOnChangeEnableEvent", 0, NULL) METHOD(m_set_is_enable, k_button, "set_IsEnable", 1, NULL)
    METHOD(m_play, k_animator, "Play", 2, "System.Int32") METHOD(m_state, k_animator, "GetCurrentAnimatorStateInfo", 1, NULL)
    METHOD(m_time, find_class("UnityEngine", "Time"), "get_unscaledTime", 0, NULL)
    METHOD(m_get_index, k_transform, "GetSiblingIndex", 0, NULL) METHOD(m_set_index, k_transform, "SetSiblingIndex", 1, NULL)
    METHOD(m_show_skip, k_skip, "SetEnable", 1, NULL) METHOD(m_hidden_skip, k_kernel, "get_InvisibleSkipButton", 0, NULL)
    METHOD(m_show_auto, k_auto, "SetButtonVisible", 1, NULL)
    OFFSET(f_skip_button, k_skip, "_menuButton") OFFSET(f_skip_enabled, k_skip, "_isEnabled") OFFSET(f_skip_master, k_skip, "_masterEnabled")
    OFFSET(f_auto_button, k_auto, "_autoRunButton") OFFSET(f_auto_animator, k_auto, "_animator") OFFSET(f_auto_shown, k_auto, "_isVisible")
    OFFSET(f_flag, k_button, "_onChangeEnable") OFFSET(f_other, k_button, "_isCheckOtherState")
    OFFSET(f_method_ptr, k_delegate, "method_ptr") OFFSET(f_target, k_delegate, "m_target") OFFSET(f_method, k_delegate, "method")
    OFFSET(f_box_text, k_radio, "_eventMessageTextPlayer") OFFSET(f_playing, k_player, "_playingTextParameters") OFFSET(f_tap, k_player, "_messageTap")
#undef CLASS
#undef METHOD
#undef OFFSET
    void *k_laid_out = find_class("TMPro", "TMP_TextInfo"), *k_link = find_class("TMPro", "TMP_LinkInfo"), *k_letter = find_class("TMPro", "TMP_CharacterInfo");
    m_element = find_method(find_class("System", "Array"), "GetValue", 1, "System.Int32");
    if (!offset(k_text, "m_textInfo", &f_laid_out) || !offset(k_laid_out, "linkInfo", &f_links) ||
        !offset(k_laid_out, "linkCount", &f_link_count) || !offset(k_laid_out, "characterInfo", &f_letters) ||
        !offset(k_link, "linkTextfirstCharacterIndex", &f_link_from) || !offset(k_link, "linkTextLength", &f_link_length) ||
        !offset(k_letter, "ascender", &f_above) || !offset(k_letter, "descender", &f_below)) m_element = NULL;
    if (!m_element) say("Story buttons: the log cannot tell where its lines are; they are not spoken again");
    if (!(in_field = il2cpp.class_get_field_from_name(k_auto, "kHashAnimationIn"))) return -1;
    say("Story buttons: ready");
    return 1;
}

// The garbage collector does not see this file's pointers: a handle keeps each object.
typedef struct { void *object; uint32_t handle; } Kept;
static void keep(Kept *kept, void *object) {
    if (kept->handle) il2cpp.gchandle_free(kept->handle);
    *kept = (Kept){object, object ? il2cpp.gchandle_new(object, 0) : 0};
}
static void destroy(Kept *kept) {
    void *exception = NULL;  // also after a failure: what stays over the game keeps the touches from it
    if (alive(kept->object)) il2cpp.runtime_invoke(m_destroy, NULL, (void *[]){kept->object}, &exception);
    keep(kept, NULL);
}

// ---- Small pictures, in white: the colour is the image's.
enum { ICON_PAUSE, ICON_PLAY, ICON_CLOSE, ICON_VOICE, ICON_STOP, ICONS };
#define ICON_PIXELS 64
static Kept icons[ICONS];

static int icon_has(int icon, float x, float y) {
    float across = fabsf(x), down = fabsf(y);
    if (icon == ICON_PAUSE) return across > .2f && across < .56f && down < .7f;
    if (icon == ICON_PLAY) return x > -.5f && down < .78f * (.76f - x) / 1.26f;
    if (icon == ICON_STOP) return across < .56f && down < .56f;
    if (icon == ICON_VOICE) {  // a loudspeaker, and two waves from it
        float away = sqrtf((x + .2f) * (x + .2f) + y * y);
        return (x > -.92f && x <= -.5f && down < .27f) || (x > -.5f && x < -.06f && down < .27f + (x + .5f) * .95f) ||
               (x > .05f && down < x + .2f && ((away > .46f && away < .63f) || (away > .84f && away < 1.01f)));
    }
    return across < .72f && down < .72f && (fabsf(x - y) < .17f || fabsf(x + y) < .17f);
}

static void *icon_texture(int icon) {
    if (alive(icons[icon].object)) return icons[icon].object;
    void *texture = il2cpp.object_new(k_texture);
    if (!texture) return NULL;
    int32_t side = ICON_PIXELS, rgba = 4;
    uint8_t no = 0;
    call(m_new_texture, texture, (void *[]){&side, &side, &rgba, &no});
    keep(&icons[icon], texture);
    uint8_t *pixels = il2cpp.array_new(k_pixel, ICON_PIXELS * ICON_PIXELS);
    if (!pixels) return NULL;
    for (int i = 0; i < ICON_PIXELS * ICON_PIXELS; i++) {
        int covered = 0;
        for (int s = 0; s < 16; s++) {
            float x = ((float)(i % ICON_PIXELS) + ((float)(s % 4) + .5f) / 4) / (ICON_PIXELS / 2) - 1;
            float y = ((float)(i / ICON_PIXELS) + ((float)(s / 4) + .5f) / 4) / (ICON_PIXELS / 2) - 1;
            covered += icon_has(icon, x, y);
        }
        uint8_t *pixel = pixels + 32 + 4 * i;
        pixel[0] = pixel[1] = pixel[2] = 255;
        pixel[3] = (uint8_t)(covered * 255 / 16);
    }
    call(m_pixels, texture, (void *[]){pixels});
    call(m_apply, texture, (void *[]){&no, &no});
    return failed ? NULL : texture;
}

// ---- New objects.

/** A new object holding one component of klass, under parent when there is one; its transform, or NULL. */
static void *part(const char *name, void *klass, void *parent, void **component) {
    void *object = failed ? NULL : il2cpp.object_new(k_gameobject);
    if (!object) return NULL;
    call(m_ctor, object, (void *[]){il2cpp.string_new(name)});
    *component = call(m_add, object, (void *[]){type_of(klass)});
    void *transform = alive(*component) ? call(m_go_tr, object, NULL) : NULL;
    uint8_t no = 0;
    if (transform && parent) call(m_set_parent, transform, (void *[]){parent, &no});
    return failed ? NULL : transform;
}

/** Places a transform by one point of its parent and the same point of itself. */
static void put(void *transform, float anchor_x, float anchor_y, float x, float y, float width, float height) {
    float point[2] = {anchor_x, anchor_y}, at[2] = {x, y}, size[2] = {width, height};
    call(m_min, transform, (void *[]){point});
    call(m_max, transform, (void *[]){point});
    call(m_pivot, transform, (void *[]){point});
    call(m_place, transform, (void *[]){at});
    call(m_size, transform, (void *[]){size});
}

static void set_text(void *text, const char *value) { call(m_set_text, text, (void *[]){il2cpp.string_new(value)}); }

/** The first component of this class on the object or under it, also on what is not shown now. */
static void *components(void *object, void *klass) {
    uint8_t yes = 1, no = 0;
    return call(m_components, object, (void *[]){type_of(klass), &yes, &yes, &yes, &no, NULL});
}
static void *first(void *object, void *klass) {
    void *all = components(object, klass);
    return length_of(all) ? item(all, 0) : NULL;
}

// ---- The buttons.
enum { PAUSE, LOG, BUTTONS };
enum { NOWHERE, SCENE, FIELD_WALK };
#define STEP 104.f  // from one button to the next, in the game's units: SKIP is 100 wide

typedef struct {
    Kept object, button, tapped, group, animator, transform;
    int shown, settling;
    float alpha;
} Button;
static Button buttons[BUTTONS];
static Kept icon;              // the pause button's picture
static int icon_shown;
static int place;              // where the buttons are
static Kept holder, original;  // the scene's component, and the button they were made from
static Kept box;               // the Cage's message box
static Kept cover;             // over the game while the buttons of a paused story are out of view
static float base[2];          // the original's place
static int beside;             // 1: in AUTO's row, 2: under the message box
static float row_y;            // the place under the box, as last set
static int lent;               // SKIP is in view because of this file
static int put_away;           // and AUTO is out of view because of it
static int open_page;          // the log is open
static int frames;
static StoryHudInput input;    // this frame's
static float now, leaves, spoken; // the clock, when the Cage's buttons are gone, and until when a line keeps them under its box
static float awake;               // until when the buttons show in a paused story
static int up;                    // SKIP is in view
static float up_from, up_to;      // since when, and when it was seen there last
static int wanted;                       // the buttons Mods leaves in the game, a bit each

static void forget_buttons(void) {
    for (int i = 0; i < BUTTONS; i++) {
        Button *b = &buttons[i];
        destroy(&b->object);
        keep(&b->button, NULL);
        keep(&b->tapped, NULL);
        keep(&b->group, NULL);
        keep(&b->animator, NULL);
        keep(&b->transform, NULL);
        *b = (Button){0};
    }
    keep(&icon, NULL);
    keep(&holder, NULL);
    keep(&original, NULL);
    place = NOWHERE;
    lent = put_away = beside = 0;
}

/** SKIP was in view when this tap began. The game hides it again with the same tap: for the game it fell beside SKIP. A tap
    that only brings it into view is no tap on its copies, which are there all the time. */
static int skip_was_up(void) { return up_to - up_from > .1f && now - up_to < .6f; }

static void arm(Button *b) { call(m_register_flag, b->button.object, (void *[]){b->tapped.object}); }

static void move(int i, float x, float y) {
    float at[2] = {x, y};
    call(m_place, buttons[i].transform.object, (void *[]){at});
}

static int add_button(int i, void *source, void *parent) {
    Button *b = &buttons[i];
    uint8_t yes = 1, no = 0;
    void *made = call(m_instantiate, NULL, (void *[]){source});
    if (!made) return 0;
    keep(&b->object, made);
    keep(&b->transform, call(m_go_tr, made, NULL));
    if (!b->transform.object) return 0;
    call(m_set_parent, b->transform.object, (void *[]){parent, &no});
    void *index = call(m_get_index, call(m_go_tr, source, NULL), NULL);
    if (index) call(m_set_index, b->transform.object, (void *[]){(uint8_t *)index + 16});
    call(m_set_name, made, (void *[]){il2cpp.string_new(i == PAUSE ? "story_pause_button" : "story_log_button")});
    void *texts = components(made, k_game_text);
    if (!length_of(texts)) return 0;
    for (size_t t = 0; t < length_of(texts); t++) set_text(item(texts, t), i == PAUSE ? "" : "LOG");
    void *own = first(made, k_button), *action = own ? il2cpp.object_new(k_action) : NULL;
    if (!action) return 0;
    keep(&b->button, own);
    keep(&b->tapped, action);
    FIELD(action, f_method_ptr, void *) = m_unregister_flag->pointer;
    FIELD(action, f_target, void *) = own;
    FIELD(action, f_method, void *) = m_unregister_flag;
    call(m_register_tap, own, (void *[]){action});
    FIELD(own, f_other, uint8_t) = 0;  // taps count while the game is paused
    call(m_set_is_enable, own, (void *[]){&yes});
    if (place == FIELD_WALK) {
        keep(&b->animator, first(made, k_animator));
        void *type = type_of(k_group), *group = call(m_get_component, made, (void *[]){type});
        keep(&b->group, group ? group : call(m_add, made, (void *[]){type}));
    }
    if (i == PAUSE) {
        void *label = call(m_component_go, item(texts, 0), NULL);
        void *under = label ? call(m_get_parent, call(m_go_tr, label, NULL), NULL) : NULL, *image = NULL;
        void *transform = under ? part("icon", k_raw, under, &image) : NULL;
        if (!transform) return 0;
        // The camera that draws the game's buttons draws their layer only.
        void *layer = call(m_get_layer, label, NULL);
        int32_t same = layer ? FIELD(layer, 16, int32_t) : 0;
        call(m_set_layer, call(m_component_go, image, NULL), (void *[]){&same});
        call(m_raycast, image, (void *[]){&no});
        static const float kInk[4] = {.91f, .878f, .78f, 1};
        call(m_color, image, (void *[]){(void *)kInk});
        put(transform, .5f, .5f, 0, 0, 22, 22);
        keep(&icon, image);
        icon_shown = -1;
    }
    call(m_set_active, made, (void *[]){&yes});
    b->shown = 1;
    b->alpha = -1;
    b->settling = 30;  // the first frames of a new copy can clear the event too
    arm(b);
    return !failed;
}

/** The buttons Mods leaves in the game. Without its file, LOG alone. */
static int read_choices(void) {
    int shown = 1 << LOG;
    char line[32];
    FILE *file = fopen(choices, "r");
    while (file && fgets(line, sizeof line, file)) {
        line[strcspn(line, "\r\n")] = 0;
        if (!strcmp(line, "show_pause=on")) shown |= 1 << PAUSE;
        else if (!strcmp(line, "hide_log=on")) shown &= ~(1 << LOG);
    }
    if (file) fclose(file);
    return shown;
}

/** Puts the buttons in a row that ends one step left of x, or on it. */
static void line_up(int on_it, float y) {
    int steps = on_it ? 0 : 1;
    for (int i = BUTTONS; i--;)
        if (buttons[i].object.object) move(i, base[0] - STEP * (float)steps++, y);
}

static void add_buttons(int where, void *found) {
    void *button = FIELD(found, where == SCENE ? f_skip_button : f_auto_button, void *);
    void *animator = where == FIELD_WALK ? FIELD(found, f_auto_animator, void *) : NULL;
    if (!alive(button) || (where == FIELD_WALK && !alive(animator))) return;
    void *source = call(m_component_go, animator ? animator : button, NULL), *transform = source ? call(m_go_tr, source, NULL) : NULL;
    void *parent = transform ? call(m_get_parent, transform, NULL) : NULL, *at = parent ? call(m_get_place, transform, NULL) : NULL;
    if (!at) return;
    base[0] = FIELD(at, 16, float);
    base[1] = FIELD(at, 20, float);
    place = where;
    keep(&holder, found);
    keep(&original, button);
    for (int i = 0; i < BUTTONS; i++) {
        if (!(wanted & 1 << i) || add_button(i, source, parent)) continue;
        if (!failed) say("Story buttons: this scene's button cannot be copied; no buttons until the game restarts");
        failed = 1;
        return;
    }
    line_up(0, base[1]);
    beside = 1;
    say(where == SCENE ? "Story buttons: beside SKIP" : "Story buttons: beside AUTO");
}

static void show_button(Button *b, int on) {
    if (on == b->shown) return;
    uint8_t value = (uint8_t)on;
    call(m_set_active, b->object.object, (void *[]){&value});
    b->shown = on;
    b->settling = 2;  // SetActive clears the event on the next update, as a tap does
    if (on) arm(b);
}

/** The message box that shows a line, or did a moment ago. */
static void *speaking_box(void) {
    if (!alive(box.object)) return NULL;
    void *player = FIELD(box.object, f_box_text, void *);
    if (!alive(player)) return NULL;
    // The game can keep the list with no line in it, as on the first stairs: then nobody speaks and no box shows.
    void *lines = FIELD(player, f_playing, void *);
    if (lines && FIELD(lines, 24, int32_t) > 0) spoken = now + SPOKEN;  // List<T>: its length is at 24
    return now < spoken ? FIELD(player, f_tap, void *) : NULL;
}

/** Puts the Cage's buttons left of AUTO, or under the message box. */
static void settle_row(const Button *any, void *message) {
    float y = base[1];
    void *frame = alive(message) ? call(m_component_tr, message, NULL) : NULL, *parent = frame ? call(m_get_parent, any->transform.object, NULL) : NULL;
    void *inner = parent ? call(m_get_rect, frame, NULL) : NULL;
    if (inner) {
        // Its lower edge, in the units of the canvas the buttons are on, from that canvas's top.
        float edge[3] = {FIELD(inner, 16, float), FIELD(inner, 20, float), 0};
        void *world = call(m_to_world, frame, (void *[]){edge});
        void *here = world ? call(m_to_local, parent, (void *[]){(uint8_t *)world + 16}) : NULL;
        float low = here ? FIELD(here, 20, float) : 0;
        void *outer = here ? call(m_get_rect, parent, NULL) : NULL;
        if (outer) y = low - (FIELD(outer, 20, float) + FIELD(outer, 28, float)) - 34;
    }
    int where = y < base[1] - 1 ? 2 : 1;
    if (where == beside && (where == 1 || fabsf(y - row_y) < .5f)) return;
    beside = where;
    row_y = y;
    line_up(where == 2, y);
}

/** Whether the buttons show in a paused story: for a moment after it paused, after the log closed, and after each tap. They come
    when the finger or key is let go, so that what brings them is no tap on them. */
static int pause_shows(int held) {
    static int was_held, was_open, was_down;
    int down = input.press || input.held || input.buttons;
    if (held && !open_page && (!was_held || was_open || (was_down && !down))) awake = now + STAY;
    was_held = held;
    was_open = open_page;
    was_down = down;
    return held && !open_page && now < awake;
}

static void show_auto(int on) {
    uint8_t value = (uint8_t)on;
    put_away = !on;
    call(m_show_auto, holder.object, (void *[]){&value});
}

static void draw_field(int held, int kept) {
    void *message = speaking_box();
    if (held && !kept && !open_page && FIELD(holder.object, f_auto_shown, uint8_t)) show_auto(0);
    else if (put_away && (kept || !held)) show_auto(1);
    if (FIELD(holder.object, f_auto_shown, uint8_t) || kept) {
        leaves = now + FADE;
        settle_row(&buttons[buttons[PAUSE].object.object ? PAUSE : LOG], message);
    }
    float alpha = leaves > now ? (leaves - now) / FADE : 0;
    int32_t layer = 0, want = 0;
    il2cpp.field_static_get_value(in_field, &want);
    for (int i = 0; i < BUTTONS && !failed; i++) {
        Button *b = &buttons[i];
        if (!b->object.object) continue;
        show_button(b, alpha > 0);
        if (!b->shown) continue;
        if (alpha != b->alpha && alive(b->group.object)) call(m_alpha, b->group.object, (void *[]){&alpha});
        b->alpha = alpha;
        if (!want || !alive(b->animator.object)) continue;
        // AUTO itself goes with the pause.
        void *info = call(m_state, b->animator.object, (void *[]){&layer});
        if (info && FIELD(info, 16, int32_t) != want) call(m_play, b->animator.object, (void *[]){&want, &layer});
    }
}

/** Shows and hides SKIP, and the buttons with it, while the story is paused, and lets go of it after that. */
static void draw_scene(int held, int kept) {
    int shown = FIELD(holder.object, f_skip_enabled, uint8_t);
    uint8_t on = (uint8_t)kept;
    if (kept && !shown && FIELD(holder.object, f_skip_master, uint8_t)) {
        void *hidden = call(m_hidden_skip, NULL, NULL);
        if (!hidden || FIELD(hidden, 16, uint8_t)) return;
        call(m_show_skip, holder.object, (void *[]){&on});
        lent = 1;
    } else if (!kept && (held || lent)) {
        lent = 0;
        if (shown) call(m_show_skip, holder.object, (void *[]){&on});
    }
}

static void draw_icon(int held) {
    if (!alive(icon.object)) return;
    int want = held ? ICON_PLAY : ICON_PAUSE;
    if (want == icon_shown && alive(icons[want].object)) return;
    void *texture = icon_texture(want);
    if (!texture) return;
    call(m_set_texture, icon.object, (void *[]){texture});
    icon_shown = want;
}

// ---- The log.
static struct {
    Kept root, text, words, bar;        // the text's transform, and the text itself
    float unit, width, view, height;    // pixels: one unit, the column's width, the height of what shows and of the whole text
    float left;                         // from the column's edge to the text
    int drawn;                          // frames since it was made
    float at, to;                       // how far down it is, and is going
    int screen_width, screen_height;
} page;
static StoryVoices voices;  // of the lines that have one, from the top
static struct Row {
    float top, bottom, middle;  // of the line in the text, and of its first row; down from the text's top
    Kept mark;                  // made when it comes into view
    int shows, missing;         // its picture; the game does not have this voice
} rows[LINES];
static int marked;          // the rows are known
static int speaking = -1;   // the one that is spoken, or about to be
static int leaving;         // it was closed with a button or key that is still down
static int paused_for_it;
static float wheel, last_x, last_y, moved, speed;
static int pointing, outside, sliding;

static float limit(void) { return page.height > page.view ? page.height - page.view : 0; }

static void *label(const char *name, void *parent, void *font, float size, const float *color, int align, int wrap, void **transform) {
    void *text = NULL;
    *transform = part(name, k_text, parent, &text);
    if (!*transform) return NULL;
    uint8_t fold = (uint8_t)wrap, no = 0;
    int32_t how = align;
    call(m_set_font, text, (void *[]){font});
    call(m_font_size, text, (void *[]){&size});
    call(m_text_color, text, (void *[]){(void *)color});
    call(m_wrap, text, (void *[]){&fold});
    call(m_align, text, (void *[]){&how});
    call(m_raycast, text, (void *[]){&no});
    return failed ? NULL : text;
}

static void *block(void *parent, const float *color) {
    void *image = NULL, *transform = part("image", k_image, parent, &image);
    if (transform) call(m_color, image, (void *[]){(void *)color});
    return transform;
}

/** A canvas over the game: what is touched on it is not touched under it. */
static void *overlay(const char *name, Kept *root) {
    void *canvas = NULL, *transform = part(name, k_canvas, NULL, &canvas);
    if (!transform) return NULL;
    keep(root, call(m_component_go, canvas, NULL));
    int32_t screen = 0, above = 31995;  // RenderMode.ScreenSpaceOverlay; over the pause sign, under the frame rate overlay
    call(m_mode, canvas, (void *[]){&screen});
    call(m_order, canvas, (void *[]){&above});
    call(m_add, root->object, (void *[]){type_of(k_raycaster)});
    return transform;
}

static void draw_cover(int want) {
    if (want ? alive(cover.object) != 0 : !cover.object) return;
    destroy(&cover);
    static const float kClear[4] = {0};
    void *root = want ? overlay("story_cover", &cover) : NULL, *sheet = root ? block(root, kClear) : NULL;
    if (sheet) put(sheet, .5f, .5f, 0, 0, 2.f * (float)input.width, 2.f * (float)input.height);  // the screen may turn meanwhile
}

static float height_of(void *text, float width) {
    float tall = 100000;
    void *size = call(m_preferred, text, (void *[]){&width, &tall});
    return size ? FIELD(size, 20, float) : 0;
}

static char *read_lines(void) {
    FILE *file = fopen(target, "rb");
    char *tail = malloc(TAIL_BYTES), *text = malloc(TEXT_BYTES);
    size_t length = 0;
    if (text) *text = 0;
    if (file && tail && fseek(file, 0, SEEK_END) == 0) {
        long size = ftell(file);
        if (size >= 0 && fseek(file, size > TAIL_BYTES ? size - TAIL_BYTES : 0, SEEK_SET) == 0) length = fread(tail, 1, TAIL_BYTES, file);
    }
    voices.count = 0;
    if (text && length) story_log_rich(tail, length, LINES, text, TEXT_BYTES, m_element ? &voices : NULL);
    if (file) fclose(file);
    free(tail);
    return text;
}

static void clear_page(void) {
    for (int i = 0; i < LINES; i++) keep(&rows[i].mark, NULL);
    marked = 0;
    page.drawn = 0;
    destroy(&page.root);
    keep(&page.words, NULL);
    keep(&page.text, NULL);
    keep(&page.bar, NULL);
}

/** Calls the game for something the log can do without. */
static void *ask(Method *method, void *object, void **args) {
    void *exception = NULL, *result = failed ? NULL : il2cpp.runtime_invoke(method, object, args, &exception);
    return exception ? NULL : result;
}

/** One of an array's structures, in an object of its own. */
static void *element(void *array, int32_t i) { return array ? ask(m_element, array, (void *[]){&i}) : NULL; }

/** Finds where the lines with a voice came to lie in the text. It is laid out when the frame that made it is drawn. */
static void find_rows(void) {
    if (marked || !voices.count || !alive(page.words.object) || !page.drawn || page.drawn > 30) return;
    void *laid_out = FIELD(page.words.object, f_laid_out, void *), *links = laid_out ? FIELD(laid_out, f_links, void *) : NULL;
    if (!links || FIELD(laid_out, f_link_count, int32_t) != voices.count) return;
    for (int i = 0; i < voices.count; i++) {
        void *link = element(links, i), *letters = FIELD(laid_out, f_letters, void *);
        int from = link ? FIELD(link, f_link_from, int32_t) : 0, length = link ? FIELD(link, f_link_length, int32_t) : 0;
        void *begin = length > 0 ? element(letters, from) : NULL, *end = begin ? element(letters, from + length - 1) : NULL;
        if (!end) return;
        rows[i] = (struct Row){.top = -FIELD(begin, f_above, float)};
        rows[i].bottom = -FIELD(end, f_below, float);
        rows[i].middle = (rows[i].top - FIELD(begin, f_below, float)) / 2;
    }
    marked = 1;
}

/** Marks the lines with a voice that are in view. */
static void draw_marks(void) {
    static const float kQuiet[4] = {.78f, .714f, .518f, .8f}, kLoud[4] = {1, .96f, .86f, 1};
    float u = page.unit;
    for (int i = 0; marked && i < voices.count && !failed; i++) {
        struct Row *row = &rows[i];
        if (row->missing || row->bottom < page.at || row->top > page.at + page.view) continue;
        int want = i == speaking ? ICON_STOP : ICON_VOICE;
        if (!alive(row->mark.object)) {
            void *image = NULL, *transform = NULL;
            if (!story_voice_has(voices.path[i])) row->missing = 1;
            else if ((transform = part("voice", k_raw, page.text.object, &image))) {
                put(transform, 0, 1, -31 * u, 11 * u - row->middle, 22 * u, 22 * u);
                keep(&row->mark, image);
                row->shows = -1;
            }
        }
        if (!alive(row->mark.object) || row->shows == want) continue;
        void *texture = icon_texture(want);
        if (!texture) return;
        call(m_set_texture, row->mark.object, (void *[]){texture});
        call(m_color, row->mark.object, (void *[]){(void *)(want == ICON_STOP ? kLoud : kQuiet)});
        row->shows = want;
    }
}

/** A tap on the lines: speaks the one under it again, or stops it. */
static void tap_line(void) {
    float u = page.unit, top = (float)input.height - last_y - 78 * u, down = top + page.at;
    for (int i = 0; marked && top >= 0 && top <= page.view && i < voices.count; i++) {
        struct Row *row = &rows[i];
        if (row->missing || down < row->top - 6 * u || down > row->bottom + 6 * u) continue;
        int stops = i == speaking;
        speaking = -1;
        if (stops) story_voice_stop();
        else if (story_voice_play(voices.path[i])) speaking = i;
        return;
    }
}

static void make_page(void) {
    static const float kShade[4] = {.035f, .032f, .027f, .9f}, kInk[4] = {.91f, .878f, .78f, 1}, kGold[4] = {.78f, .714f, .518f, 1},
                       kRule[4] = {.78f, .714f, .518f, .45f}, kTrack[4] = {.91f, .878f, .78f, .12f};
    clear_page();
    void *copy = buttons[LOG].object.object, *shown = alive(copy) ? first(copy, k_game_text) : NULL, *font = shown ? call(m_get_font, shown, NULL) : NULL;
    char *lines = read_lines();
    int w = input.width, h = input.height;
    page.screen_width = w;
    page.screen_height = h;
    float across = (float)w / 960, down = (float)h / 720, u = page.unit = across < down ? across : down;
    float room = ((float)w - 2 * input.inset) * .9f;
    page.width = room < 860 * u ? room : 860 * u;
    page.view = (float)h - 128 * u;
    void *root = font && lines ? overlay("story_log", &page.root) : NULL;
    if (!root) {
        free(lines);
        open_page = 0;
        return;
    }
    void *shade = block(root, kShade), *title = NULL, *body = NULL, *mask = NULL, *image = NULL;
    if (shade) put(shade, .5f, .5f, 0, 0, (float)w, (float)h);
    void *name = label("title", root, font, 24 * u, kGold, 514, 0, &title);  // TextAlignmentOptions.Center
    if (name) {
        set_text(name, "LOG");
        put(title, .5f, 1, 0, -18 * u, 200 * u, 40 * u);
    }
    for (int side = -1; side <= 1; side += 2) {
        void *rule = block(root, kRule);
        float length = page.width / 2 - 56 * u, thin = u < 1 ? 1 : u;
        if (rule) put(rule, .5f, 1, (float)side * (56 * u + length / 2), -38 * u, length, thin);
    }
    void *view = part("lines", k_mask, root, &mask);
    if (view) put(view, .5f, 1, 0, -78 * u, page.width, page.view);
    void *text = view ? label("text", view, font, 23 * u, kInk, 257, 1, &body) : NULL;  // TopLeft
    if (text) {
        // The game's fonts are far apart line from line, each by its own measure: taken from two lines, and set to 1.42 of the size.
        float size = 23 * u;
        page.left = voices.count ? 42 * u : 8 * u;  // room for the marks
        float width = page.width - 28 * u - page.left;
        put(body, 0, 1, page.left, 0, width, page.view);
        set_text(text, "A");
        float one = height_of(text, width);
        set_text(text, "A\nA");
        float spacing = (size * 1.42f - (height_of(text, width) - one)) / (size * .01f);
        call(m_spacing, text, (void *[]){&spacing});
        set_text(text, lines);
        page.height = *lines ? height_of(text, width) + 8 * u : 0;
        put(body, 0, 1, page.left, 0, width, page.height);
        keep(&page.text, body);
        keep(&page.words, text);
    }
    if (limit() > 0) {
        void *track = block(root, kTrack), *bar = track ? block(track, kGold) : NULL;
        float length = page.view * page.view / page.height;
        if (track) put(track, .5f, 1, page.width / 2 + 10 * u, -78 * u, 3 * u, page.view);
        if (bar) put(bar, .5f, 1, 0, 0, 3 * u, length > 24 * u ? length : 24 * u);
        keep(&page.bar, bar);
    }
    void *cross = part("close", k_raw, root, &image), *texture = cross ? icon_texture(ICON_CLOSE) : NULL;
    if (texture) {
        call(m_set_texture, image, (void *[]){texture});
        call(m_color, image, (void *[]){(void *)kInk});
        put(cross, 1, 1, -26 * u - input.inset, -22 * u, 32 * u, 32 * u);
    }
    free(lines);
    page.at = page.to = limit();  // the newest line
    if (failed) open_page = 0;
}

static void close_page(void) {
    open_page = 0;
    leaving = 1;
    paused_for_it = 0;
    speaking = -1;
    story_voice_stop();
    clear_page();
    story_pause_read(0);
}

static void slide(void) {
    if (!alive(page.text.object)) return;
    float at[2] = {page.left, roundf(page.at)};
    call(m_place, page.text.object, (void *[]){at});
    if (!alive(page.bar.object) || limit() <= 0) return;
    float length = page.view * page.view / page.height, least = 24 * page.unit;
    float down[2] = {0, -(page.view - (length > least ? length : least)) * page.at / limit()};
    call(m_place, page.bar.object, (void *[]){down});
}

/** The pointer on the log: 1 when it asks to close it. */
static int point(void) {
    float u = page.unit, right = (float)input.width - input.x, top = (float)input.height - input.y;
    if (input.press) {
        if (right < 76 * u + input.inset && top < 72 * u) return 1;
        pointing = 1;
        moved = speed = 0;
        sliding = fabsf(page.to - page.at) > 12 * u;  // after a flick: this press only holds the lines still
        if (sliding) page.to = page.at;
        last_x = input.x;
        last_y = input.y;
        outside = fabsf(input.x - (float)input.width / 2) > page.width / 2 + 24 * u;
    }
    if (pointing && input.held) {
        float way = input.y - last_y;
        moved += fabsf(way) + fabsf(input.x - last_x);
        page.to += way;
        if (moved > 6 * u) page.at = page.to;  // follows the finger itself
        if (input.seconds > 0) speed += (way / input.seconds - speed) * .4f;
        last_x = input.x;
        last_y = input.y;
    }
    if (!pointing || input.held) return 0;
    pointing = 0;
    if (input.finger && moved > 8 * u) page.to += speed * .25f;
    if (moved < 8 * u && !outside && !sliding) tap_line();
    return outside && moved < 8 * u;  // beside the lines
}

static void draw_page(void) {
    if (input.width != page.screen_width || input.height != page.screen_height || !alive(page.root.object)) {
        float above = page.height > 0 ? page.at / page.height : 1;
        int again = page.screen_width != 0;
        make_page();
        if (again && open_page) page.at = page.to = above * page.height;
    }
    // The story went on behind it, as when the game returns to its title.
    if (story_pause_held()) paused_for_it = 1;
    else if (paused_for_it) open_page = 0;
    if (!open_page || failed || input.back || point()) {
        close_page();
        return;
    }
    page.to += -wheel * 84 * page.unit - (float)input.vertical * 900 * page.unit * input.seconds;
    if (page.to > limit()) page.to = limit();
    if (page.to < 0) page.to = 0;
    float share = input.seconds * 16;
    page.at += (page.to - page.at) * (share < 1 ? share : 1);
    if (page.at > limit()) page.at = limit();
    if (page.at < 0) page.at = 0;
    slide();
    find_rows();
    draw_marks();
    page.drawn++;
    wheel = 0;
    input.press = input.back = 0;
}

int story_hud_input(const StoryHudInput *next) {
    if (!open_page && leaving && !next->held && !next->buttons) leaving = 0;
    input = *next;
    return open_page || leaving;
}

int story_hud_shown(void) { return place != NOWHERE; }

void story_hud_wheel(float notches) { if (open_page) wheel += notches; }

static void tapped(int i) {
    if (i == PAUSE) {
        story_pause_key();
        return;
    }
    if (input.width <= 0 || input.height <= 0) return;  // no input comes in: a log that opened could not be closed
    memset(&page, 0, sizeof page);
    open_page = 1;
    paused_for_it = pointing = 0;
    speaking = -1;
    wheel = 0;
    input.press = input.back = 0;
    story_pause_read(1);
}

void story_hud_frame(int story) {
    if (!target[0] || looked_up < 0) return;
    if (failed) {
        if (open_page) close_page();
        draw_cover(0);
        return;
    }
    if (!looked_up && (!story || (looked_up = look_up()) < 0)) return;
    void *clock = call(m_time, NULL, NULL);
    if (!clock) return;
    now = FIELD(clock, 16, float);
    int gone = place && (!alive(holder.object) || !alive(original.object));
    for (int i = 0; i < BUTTONS; i++) gone |= buttons[i].object.object && !alive(buttons[i].button.object);
    if (gone) forget_buttons();
    if (story_voice_frame(now) == STORY_VOICE_SILENT) speaking = -1;  // also when the log is closed: for one that was on its way
    int held = story_pause_held(), kept = pause_shows(held);
    int was_up = up;
    up = place == SCENE && FIELD(holder.object, f_skip_enabled, uint8_t);
    if (up && !was_up) up_from = now;
    if (up) up_to = now;
    for (int i = 0; i < BUTTONS && place && !failed; i++) {
        Button *b = &buttons[i];
        if (b->shown && !FIELD(b->button.object, f_flag, void *)) {
            arm(b);
            if (!b->settling && !open_page && (place != SCENE || skip_was_up())) tapped(i);
        }
        if (b->settling) b->settling--;
    }
    if (open_page) draw_page();
    if (place == SCENE) draw_scene(held, kept && !open_page);
    else if (place == FIELD_WALK) draw_field(held, kept && !open_page);
    if (place) draw_icon(held);
    draw_cover(place && held && !kept && !open_page);
    if (!story || ++frames < LOOK_FRAMES) return;
    frames = 0;
    int chosen = read_choices();
    if (chosen != wanted) {
        uint8_t no = 0;
        if (lent && alive(holder.object)) call(m_show_skip, holder.object, (void *[]){&no});
        if (put_away && alive(holder.object)) show_auto(1);
        forget_buttons();
    }
    wanted = chosen;
    if (!wanted) return;
    int where = SCENE;
    void *found = call(m_find, NULL, (void *[]){type_of(k_skip)});
    if (!alive(found) || !FIELD(found, f_skip_master, uint8_t)) {
        where = FIELD_WALK;
        found = place == FIELD_WALK ? holder.object : call(m_find, NULL, (void *[]){type_of(k_auto)});
        if (!alive(box.object)) keep(&box, call(m_find, NULL, (void *[]){type_of(k_radio)}));
    }
    if (failed || !alive(found) || (place == where && holder.object == found)) return;
    forget_buttons();
    add_buttons(where, found);
}

int story_hud_init(void *(*resolve)(const char *name), void (*log)(const char *message), const char *lines, const char *hidden) {
    report = log;
    if (!lines || !hidden || strlen(lines) >= sizeof target || strlen(hidden) >= sizeof choices) return -1;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_methods) LOAD(method_get_name)
    LOAD(method_get_param_count) LOAD(method_get_param) LOAD(type_get_name) LOAD(class_get_field_from_name) LOAD(field_get_offset)
    LOAD(field_static_get_value) LOAD(class_get_type) LOAD(type_get_object) LOAD(runtime_invoke) LOAD(object_new) LOAD(array_new) LOAD(string_new)
    LOAD(free) LOAD(gchandle_new) LOAD(gchandle_free)
#undef LOAD
    story_voice_init(resolve, log);
    snprintf(target, sizeof target, "%s", lines);
    snprintf(choices, sizeof choices, "%s", hidden);
    return 0;
}
