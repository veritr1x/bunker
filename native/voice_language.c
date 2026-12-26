// The voice language for a new player, for Android and iOS (the iOS launcher
// builds this file too; a desktop host can drive voice_language_frame itself).
//
// The global game asks a new player for a name at Tap to Start and only later
// lets the voice language be changed, in Settings > Game, which then restarts
// the game. Here, the first time a new player's name entry comes up on this
// device, the game's own Settings > Game screen opens over it, cut down to the
// voice choice: the voice is chosen first, then the name.
//
// - The step: once per device (a marker file beside the saves). Each 10th
//   frame, while not yet asked, the front dialog is compared with the name
//   entry (DialogManagerBase.GetFrontDialog, TitleFlowEnterUserNamePresenter):
//   two calls, nothing else, for players who are not new.
// - Opening: DialogManager.ShowDialog<SettingsGameDialogPresenter>(519 =
//   SettingsGameWorldwide, null, true), the generic made through reflection
//   (RuntimeMethodInfo.MakeGenericMethod). The game's dialog queue opens it in
//   front of the name entry, which waits behind it.
// - Cutting: every row of the screen's scroll content but the language row is
//   switched off; in it, the text language line, its buttons and its box and
//   the restart note are switched off, and the voice line moves up into the
//   text line's place. The name entry's branch under the dialog manager is
//   switched off while the voice screen is up (it would show through), and
//   back on when it closes. Switching it off before the voice screen exists
//   stalls the game's dialog queue, so it is done once the screen is there.
// - The choice: applied as it is made (SettingsGameDialogPresenter
//   ._voiceLanguage) to the saved preference (Player singleton ->
//   PlayerPreference.CurrentVoiceLanguage) and to the live language
//   (ContextApi.ActiveContext.Language.CurrentVoiceLanguage), so the game's
//   OK finds nothing changed and closes without going back to the title.
//   Cancel puts the voice back.
// The rules are voice_language_step.c. The hook is EventSystem.Update's
// MethodInfo code pointer (a Unity message), chained; no game code is changed.
// If anything is missing, nothing happens and the name entry goes on as before.
#include "voice_language.h"
#include "voice_language_step.h"

#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

typedef struct { void *pointer; } Method;  // Il2Cpp MethodInfo starts with its code pointer.

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    void *(*class_get_parent)(void *klass);
    Method *(*class_get_methods)(void *klass, void **iter);
    const char *(*method_get_name)(Method *method);
    uint32_t (*method_get_param_count)(Method *method);
    Method *(*class_get_method_from_name)(void *klass, const char *name, int args);
    void *(*class_get_field_from_name)(void *klass, const char *name);
    size_t (*field_get_offset)(void *field);
    void (*field_static_get_value)(void *field, void *value);
    void *(*class_get_type)(void *klass);
    void *(*type_get_object)(void *type);
    void *(*object_get_class)(void *object);
    void *(*object_unbox)(void *object);
    void *(*array_new)(void *klass, uintptr_t length);
    void *(*method_get_object)(Method *method, void *klass);
    Method *(*method_get_from_reflection)(void *object);
    const uint16_t *(*string_chars)(void *string);
    int32_t (*string_length)(void *string);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
    void *(*thread_attach)(void *domain);
    void *(*get_corlib)(void);
} il2cpp;

static struct {
    Method *update;                                  // EventSystem.Update, chained
    Method *manager_instance, *front_dialog;         // DialogManager.Instance, DialogManagerBase.GetFrontDialog()
    void *name_entry;                                // TitleFlowEnterUserNamePresenter
    Method *show;                                    // DialogManager.ShowDialog<SettingsGameDialogPresenter>(id, data, black)
    Method *find_object;                             // Object.FindObjectOfType(Type)
    void *presenter_type, *view_type;                // System.Type of SettingsGameDialogPresenter and its view
    size_t choice, scroll, content, en_voice;        // _voiceLanguage; view _scrollRect, _enVoice; DarkScrollRect._content
    Method *is_cancel;                               // DialogPresenter.IsCancel
    void *player_instance;                           // the Player singleton's static _instance field
    Method *saved_get, *saved_set;                   // PlayerPreference.CurrentVoiceLanguage
    Method *active_context, *context_language;       // ContextApi.ActiveContext, Context.Language
    Method *live_set;                                // LanguageContext.CurrentVoiceLanguage
    Method *voice_path;                              // Language.GetVoiceLanguagePath(): the voice folder the game reads now
    Method *transform, *game_object, *parent, *child_count, *child, *set_active, *name;
    Method *position, *set_position;                 // RectTransform.anchoredPosition
} game;

static void (*report)(const char *message);
static void (*update_original)(void *self, Method *method);
static char marker[1024];
static VoiceStep step;
static void *name_entry;   // the name entry's presenter, from the check that found it
static void *entry_branch; // its branch under the dialog manager, switched off while the voice screen is up

static void say(const char *message) {
    if (report) report(message);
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

static const char *missing;  // the first thing look_up could not find

static Method *method(void *klass, const char *name, int args) {
    Method *m = klass ? il2cpp.class_get_method_from_name(klass, name, args) : NULL;
    if (!m && !missing) missing = name;
    return m;
}

/** A method of this very class (class_get_method_from_name may give a base's), as Unity calls messages. */
static Method *own_method(void *klass, const char *name, int args) {
    void *iter = NULL;
    Method *m;
    while (klass && (m = il2cpp.class_get_methods(klass, &iter)))
        if (!strcmp(il2cpp.method_get_name(m), name) && (int)il2cpp.method_get_param_count(m) == args) return m;
    if (!missing) missing = name;
    return NULL;
}

static size_t field(void *klass, const char *name) {
    void *f = klass ? il2cpp.class_get_field_from_name(klass, name) : NULL;
    if (!f) {
        if (!missing) missing = name;
        return 0;
    }
    return il2cpp.field_get_offset(f);
}

static void *type_of(void *klass) {
    return klass ? il2cpp.type_get_object(il2cpp.class_get_type(klass)) : NULL;
}

static int threw;  // a call into the game threw: logged once, and the step stops

static void *call(Method *m, void *self, void **args) {
    void *exception = NULL;
    void *result = m ? il2cpp.runtime_invoke(m, self, args, &exception) : NULL;
    if (exception) {
        if (!threw) say("Voice language: a call into the game threw; the step stops");
        threw = 1;
        return NULL;
    }
    return result;
}

static int unboxed_int(void *boxed, int fallback) {
    return boxed ? *(int32_t *)il2cpp.object_unbox(boxed) : fallback;
}

static void *read_pointer(void *object, size_t offset) {
    void *value = NULL;
    if (object && offset) memcpy(&value, (char *)object + offset, sizeof value);
    return value;
}

static int same_name(void *object, const char *name) {
    void *s = object ? call(game.name, object, NULL) : NULL;
    if (!s) return 0;
    size_t n = strlen(name);
    if ((size_t)il2cpp.string_length(s) != n) return 0;
    const uint16_t *c = il2cpp.string_chars(s);
    for (size_t i = 0; i < n; i++)
        if (c[i] != (unsigned char)name[i]) return 0;
    return 1;
}

static void show(void *object, uint8_t on) {
    void *args[] = {&on};
    void *go = object ? call(game.game_object, object, NULL) : NULL;
    if (go) call(game.set_active, go, args);
}

static int children(void *transform) {
    return transform ? unboxed_int(call(game.child_count, transform, NULL), 0) : 0;
}

static void *child(void *transform, int32_t index) {
    void *args[] = {&index};
    return call(game.child, transform, args);
}

static int look_up(void) {
    const char *dialogs = "Dark.View.UserInterface.Dialog", *outgame = "Dark.View.UserInterface.OutGame";
    void *system = find_class("UnityEngine.EventSystems", "EventSystem");
    void *manager = find_class(dialogs, "DialogManager"), *manager_base = find_class(dialogs, "DialogManagerBase");
    void *presenter = find_class(outgame, "SettingsGameDialogPresenter"), *view = find_class(outgame, "SettingsGameDialogView");
    void *object = find_class("UnityEngine", "Object"), *component = find_class("UnityEngine", "Component");
    void *transform = find_class("UnityEngine", "Transform"), *go = find_class("UnityEngine", "GameObject");
    void *rect = find_class("UnityEngine", "RectTransform");
    void *player = find_class("Dark.Preference", "Player"), *preference = find_class("Dark.Preference", "PlayerPreference");
    game.name_entry = find_class(dialogs, "TitleFlowEnterUserNamePresenter");
    game.update = own_method(system, "Update", 0);
    game.manager_instance = method(manager, "get_Instance", 0);
    game.front_dialog = method(manager_base, "GetFrontDialog", 0);
    Method *show_generic = method(manager, "ShowDialog", 3);
    game.find_object = method(object, "FindObjectOfType", 1);
    game.name = method(object, "get_name", 0);
    game.transform = method(component, "get_transform", 0);
    game.game_object = method(component, "get_gameObject", 0);
    game.parent = method(transform, "get_parent", 0);
    game.child_count = method(transform, "get_childCount", 0);
    game.child = method(transform, "GetChild", 1);
    game.set_active = method(go, "SetActive", 1);
    game.position = method(rect, "get_anchoredPosition", 0);
    game.set_position = method(rect, "set_anchoredPosition", 1);
    game.choice = field(presenter, "_voiceLanguage");
    game.scroll = field(view, "_scrollRect");
    game.en_voice = field(view, "_enVoice");
    game.content = field(find_class("Dark.View.UserInterface.ScrollView", "DarkScrollRect"), "_content");
    game.is_cancel = method(find_class(dialogs, "DialogPresenter"), "get_IsCancel", 0);
    game.saved_get = method(preference, "get_CurrentVoiceLanguage", 0);
    game.saved_set = method(preference, "set_CurrentVoiceLanguage", 1);
    game.active_context = method(find_class("Dark.Kernel", "ContextApi"), "get_ActiveContext", 0);
    game.context_language = method(find_class("Dark.Kernel", "Context"), "get_Language", 0);
    game.live_set = method(find_class("Dark.Kernel", "LanguageContext"), "set_CurrentVoiceLanguage", 1);
    game.voice_path = method(find_class("Dark.Kernel", "Language"), "GetVoiceLanguagePath", 0);
    void *singleton = player ? il2cpp.class_get_parent(player) : NULL;  // Singleton<Player>
    game.player_instance = singleton ? il2cpp.class_get_field_from_name(singleton, "_instance") : NULL;
    game.presenter_type = type_of(presenter);
    game.view_type = type_of(view);
    if (!game.name_entry || !game.player_instance || !game.presenter_type || !game.view_type) missing = missing ? missing : "a class";
    if (missing) return -1;

    // ShowDialog<SettingsGameDialogPresenter>: the generic method made through reflection.
    void *reflected = il2cpp.method_get_object(show_generic, manager);
    Method *make = reflected ? method(il2cpp.object_get_class(reflected), "MakeGenericMethod", 1) : NULL;
    void *types = il2cpp.array_new(find_class("System", "Type"), 1);
    if (!make || !types) return -1;
    memcpy((char *)types + 4 * sizeof(void *), &game.presenter_type, sizeof(void *));  // the first element, after the array header
    void *args[] = {types};
    void *made = call(make, reflected, args);
    game.show = made ? il2cpp.method_get_from_reflection(made) : NULL;
    if (!game.show) missing = "ShowDialog<SettingsGameDialogPresenter>";
    return game.show ? 0 : -1;
}

// The game's saved (PlayerPreference) and live (LanguageContext) voice language.
static void *preference(void) {
    void *instance = NULL;
    il2cpp.field_static_get_value(game.player_instance, &instance);
    return instance;
}

static int saved_voice(void) {
    void *p = preference();
    return p ? unboxed_int(call(game.saved_get, p, NULL), -1) : -1;
}

static void set_voice(int32_t value) {
    void *p = preference(), *context = call(game.active_context, NULL, NULL);
    void *live = context ? call(game.context_language, context, NULL) : NULL;
    void *args[] = {&value};
    if (p) call(game.saved_set, p, args);
    if (live) call(game.live_set, live, args);
    // The folder the game now reads voices from ("ko" is the global game's Japanese dub).
    char folder[16] = "";
    void *path = call(game.voice_path, NULL, NULL);
    for (int32_t i = 0, n = path ? il2cpp.string_length(path) : 0; i < n && i < (int32_t)sizeof folder - 1; i++)
        folder[i] = (char)il2cpp.string_chars(path)[i];
    char line[160];
    snprintf(line, sizeof line, "Voice language: set to %d (saved %d%s, voices from \"%s\")", (int)value, saved_voice(),
             live ? ", live" : ", not live", folder);
    say(line);
}

static void open_screen(void) {
    void *manager = call(game.manager_instance, NULL, NULL);
    int32_t id = 519;  // DialogAssetId.SettingsGameWorldwide
    uint8_t black = 1;
    void *args[] = {&id, NULL, &black};
    if (manager) call(game.show, manager, args);
    say(manager ? "Voice language: a new player's name entry is up; the voice screen opens first"
                : "Voice language: no dialog manager; no voice screen");
}

static void mark_asked(void) {
    FILE *file = fopen(marker, "w");
    if (file) fclose(file);
    else say("Voice language: the marker could not be written; the next new player is asked again");
}

/** The name entry's branch: its ancestor right under the game's "dialog_manager". */
static void *branch_of(void *presenter) {
    void *t = presenter ? call(game.transform, presenter, NULL) : NULL;
    for (void *up; t && (up = call(game.parent, t, NULL)); t = up)
        if (same_name(up, "dialog_manager")) return t;
    return NULL;
}

/** Leaves only the voice line of Settings > Game. */
static void cut(void *view) {
    void *content = read_pointer(read_pointer(view, game.scroll), game.content);
    void *toggle = read_pointer(view, game.en_voice);
    if (!content || !toggle) {
        say("Voice language: the screen's rows were not found; it shows whole");
        return;
    }
    // The language row: the content's child that holds the voice toggles.
    void *row = call(game.transform, toggle, NULL);
    for (void *up; row && (up = call(game.parent, row, NULL)) && up != content;) row = up;
    // Up from the voice line: the text line, its buttons and box, and the restart note go.
    void *voice_line = call(game.parent, call(game.transform, toggle, NULL), NULL);
    static const char *hidden[] = {"text_settings", "radio_button", "bg_outline", "bottom_description"};
    for (void *line = voice_line; line && line != row; line = call(game.parent, line, NULL)) {
        void *box = call(game.parent, line, NULL);
        for (int i = 0, n = children(box); i < n; i++) {
            void *c = child(box, i);
            if (c == line) continue;
            for (size_t k = 0; k < sizeof hidden / sizeof *hidden; k++)
                if (same_name(c, hidden[k])) show(c, 0);
        }
    }
    // The voice line moves up into the text line's place.
    void *text_label = NULL, *voice_label = NULL, *moved[3] = {NULL};
    static const char *voice_parts[] = {"bg_outline_2", "voice_settings", "voice_radio_button"};
    for (int i = 0, n = children(row); i < n; i++) {
        void *c = child(row, i);
        if (same_name(c, "text_settings")) text_label = c;
        if (same_name(c, "voice_settings")) voice_label = c;
        for (int k = 0; k < 3; k++)
            if (same_name(c, voice_parts[k])) moved[k] = c;
    }
    void *text_at = text_label ? call(game.position, text_label, NULL) : NULL;
    void *voice_at = voice_label ? call(game.position, voice_label, NULL) : NULL;
    if (text_at && voice_at) {
        float text_y = ((float *)il2cpp.object_unbox(text_at))[1], voice_y = ((float *)il2cpp.object_unbox(voice_at))[1];
        for (int k = 0; k < 3; k++) {
            void *at = moved[k] ? call(game.position, moved[k], NULL) : NULL;
            if (!at) continue;
            float xy[2];
            memcpy(xy, il2cpp.object_unbox(at), sizeof xy);
            xy[1] += text_y - voice_y;
            void *args[] = {xy};
            call(game.set_position, moved[k], args);
        }
    }
    // The other rows of the screen go.
    for (int i = 0, n = children(content); i < n; i++) {
        void *c = child(content, i);
        show(c, c == row);
    }
    say("Voice language: the screen shows the voice choice only");
}

void voice_language_frame(void) {
    static int frame;
    if (step.phase == VOICE_DONE || threw) return;
    if (step.phase == VOICE_WAIT && ++frame % 10) return;
    VoiceSeen seen = {0};
    void *presenter = NULL, *view = NULL;
    if (step.phase == VOICE_WAIT) {
        void *manager = call(game.manager_instance, NULL, NULL);
        void *front = manager ? call(game.front_dialog, manager, NULL) : NULL;
        seen.name_entry = front && il2cpp.object_get_class(front) == game.name_entry;
        if (seen.name_entry) name_entry = front;
    } else {
        void *pargs[] = {game.presenter_type}, *vargs[] = {game.view_type};
        presenter = call(game.find_object, NULL, pargs);
        view = presenter ? call(game.find_object, NULL, vargs) : NULL;
        seen.screen = presenter && view;
        if (seen.screen) {
            memcpy(&seen.choice, (char *)presenter + game.choice, sizeof(int32_t));
            seen.cancel = unboxed_int(call(game.is_cancel, presenter, NULL), 0) & 0xff;
        }
        seen.saved = saved_voice();
    }
    int phase = step.phase;
    VoiceDo act = voice_step(&step, seen);
    if (act.mark) mark_asked();
    if (act.open) open_screen();
    if (act.cut) {
        cut(view);
        if ((entry_branch = branch_of(name_entry))) show(entry_branch, 0);
    }
    if (act.voice >= 0) set_voice(act.voice);
    if (phase != VOICE_DONE && step.phase == VOICE_DONE) {
        if (entry_branch) show(entry_branch, 1);  // the name entry comes back
        entry_branch = name_entry = NULL;
        char line[120];
        snprintf(line, sizeof line, "Voice language: the screen closed (%s), voice %d",
                 phase == VOICE_OPENING ? "never opened" : step.cancelled ? "cancelled" : "chosen", saved_voice());
        say(line);
    }
}

static void update_hook(void *self, Method *m) {
    update_original(self, m);
    voice_language_frame();
}

// Waits for IL2CPP to finish loading the game's assemblies, as battle_mods.c does.
static void *install(void *unused) {
    (void)unused;
    for (int i = 0; !il2cpp.get_corlib(); i++) {
        if (i > 1200) return NULL;
        usleep(100000);
    }
    size_t last = 0;
    for (int i = 0, steady = 0; steady < 20; i++) {
        if (i > 1200) return NULL;
        size_t count = 0;
        if (il2cpp.domain_get()) il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
        steady = count && count == last ? steady + 1 : 0;
        last = count;
        usleep(100000);
    }
    il2cpp.thread_attach(il2cpp.domain_get());
    if (voice_language_prepare()) return NULL;
    // EventSystem.Update is chained by other hooks too (render_pace.c, controller_actions.c): swap atomically.
    void *previous = __atomic_load_n(&game.update->pointer, __ATOMIC_ACQUIRE);
    do update_original = (void (*)(void *, Method *))previous;
    while (!__atomic_compare_exchange_n(&game.update->pointer, &previous, (void *)update_hook, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE));
    say("Voice language: ready for a new player's name entry");
    return NULL;
}

int voice_language_prepare(void) {
    if (step.phase == VOICE_DONE) return 0;  // asked before: init loaded none of the API, and nothing is needed
    if (look_up()) {
        char line[200];
        snprintf(line, sizeof line, "Voice language: the game lacks %s; no voice step", missing ? missing : "something");
        say(line);
        return -1;
    }
    return 0;
}

int voice_language_init(void *(*resolve)(const char *name), void (*log)(const char *message), const char *marker_path, int start) {
    report = log;
    voice_step_start(&step);
    if (!marker_path || strlen(marker_path) >= sizeof marker) return -1;
    snprintf(marker, sizeof marker, "%s", marker_path);
    if (access(marker, F_OK) == 0) {  // asked before on this device: nothing to do, nothing hooked
        step.phase = VOICE_DONE;
        return 0;
    }
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_parent)
    LOAD(class_get_methods) LOAD(method_get_name) LOAD(method_get_param_count) LOAD(class_get_method_from_name)
    LOAD(class_get_field_from_name) LOAD(field_get_offset) LOAD(field_static_get_value) LOAD(class_get_type)
    LOAD(type_get_object) LOAD(object_get_class) LOAD(object_unbox) LOAD(array_new) LOAD(method_get_object)
    LOAD(method_get_from_reflection) LOAD(string_chars) LOAD(string_length) LOAD(runtime_invoke) LOAD(thread_attach)
    LOAD(get_corlib)
#undef LOAD
    if (!start) return 0;
    pthread_t thread;
    if (pthread_create(&thread, NULL, install, NULL)) return -1;
    pthread_detach(thread);
    return 0;
}
