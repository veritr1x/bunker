// Story text keeps the game's pace above 30 frames a second, for Android and
// iOS (the iOS launcher builds this file too).
//
// MessageDarkText.Update adds the frame's time to a clock and shows the next
// letter once the clock reaches the language's wait. The English wait is zero,
// so a letter appears every frame, and the boxes that go on by themselves
// follow the letters: at 120 fps a page reads four times as fast as at 30,
// the rate the game was made for.
//
// Two letters of a text are kept at least 1/30 s apart. An update that comes
// sooner after a letter is held: it only adds its time to the text's clock,
// as the update itself would have. Languages with a wait of their own
// (Japanese and Korean, 0.08 s) are never slowed, since their letters are
// further apart than that already.
//
// Update is taken over through its IL2CPP MethodInfo, as badge_pace.c does;
// the game's code is not changed. If anything is missing the text runs as
// before.
#include "story_pace.h"

#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <unistd.h>

static size_t find(StoryPace *pace, void *text) {
    for (size_t i = 0; i < STORY_PACE_TEXTS; i++)
        if (pace->text[i] == text) return i;
    size_t added = pace->next;
    pace->next = (pace->next + 1) % STORY_PACE_TEXTS;
    pace->text[added] = text;
    pace->since[added] = STORY_PACE_FRAME;  // a text's first letter is never held back
    return added;
}

int story_pace_hold(StoryPace *pace, void *text, float elapsed) {
    size_t i = find(pace, text);
    if (elapsed > 0) pace->since[i] += elapsed;
    return pace->since[i] + 1e-4f < STORY_PACE_FRAME;
}

void story_pace_shown(StoryPace *pace, void *text) {
    size_t i = find(pace, text);
    float left = pace->since[i] < 2 * STORY_PACE_FRAME ? pace->since[i] - STORY_PACE_FRAME : 0;
    pace->since[i] = left > 0 ? left : 0;
}

typedef struct { void *pointer; } Method;  // Il2Cpp MethodInfo starts with its code pointer.

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    Method *(*class_get_method_from_name)(void *klass, const char *name, int args);
    void *(*class_get_field_from_name)(void *klass, const char *name);
    size_t (*field_get_offset)(void *field);
    void *(*thread_attach)(void *domain);
    void *(*get_corlib)(void);
} il2cpp;

static void (*report)(const char *message);
static StoryPace pace;  // Unity's main thread only
static void (*original)(void *self, Method *method);
static float (*unscaled_delta)(void *method), (*scaled_delta)(void *method);
// MessageDarkText: the letter it is at (_drawCharacterCount), its clock
// (_messageInterval), "showing a message" (_inMessage) and "paused" (_pause).
static size_t letter, clock_time, showing, paused;

static void say(const char *message) { if (report) report(message); }

static void update_text(void *self, Method *method) {
    uint8_t *text = self;
    if (!text[showing] || text[paused]) { original(self, method); return; }
    if (story_pace_hold(&pace, self, unscaled_delta(NULL))) {
        float step = scaled_delta(NULL);
        if (step > 0) *(float *)(text + clock_time) += step;
        return;
    }
    int before = *(int *)(text + letter);
    original(self, method);
    if (*(int *)(text + letter) != before) story_pace_shown(&pace, self);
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

static size_t offset_of(void *klass, const char *name) {
    void *field = klass ? il2cpp.class_get_field_from_name(klass, name) : NULL;
    return field ? il2cpp.field_get_offset(field) : 0;
}

// Classes are looked up only once IL2CPP has finished starting, as in badge_pace.c.
static void *install(void *unused) {
    (void)unused;
    for (int i = 0; !il2cpp.get_corlib(); i++) {
        if (i > 1200) { say("Story text pace: the game did not start"); return NULL; }
        usleep(100000);
    }
    size_t last = 0;
    for (int i = 0, steady = 0; steady < 20; i++) {
        if (i > 1200) { say("Story text pace: the game did not start"); return NULL; }
        size_t count = 0;
        if (il2cpp.domain_get()) il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
        steady = count && count == last ? steady + 1 : 0;
        last = count;
        usleep(100000);
    }
    il2cpp.thread_attach(il2cpp.domain_get());
    void *text = find_class("Dark.View.UserInterface.TextProcessing", "MessageDarkText");
    void *time = find_class("UnityEngine", "Time");
    Method *update = text ? il2cpp.class_get_method_from_name(text, "Update", 0) : NULL;
    Method *unscaled = time ? il2cpp.class_get_method_from_name(time, "get_unscaledDeltaTime", 0) : NULL;
    Method *scaled = time ? il2cpp.class_get_method_from_name(time, "get_deltaTime", 0) : NULL;
    letter = offset_of(text, "_drawCharacterCount");
    clock_time = offset_of(text, "_messageInterval");
    showing = offset_of(text, "_inMessage");
    paused = offset_of(text, "_pause");
    if (!update || !update->pointer || !unscaled || !unscaled->pointer || !scaled || !scaled->pointer ||
        !letter || !clock_time || !showing || !paused) {
        say("Story text pace: unsupported game; story text runs faster above 30 fps");
        return NULL;
    }
    unscaled_delta = (float (*)(void *))unscaled->pointer;
    scaled_delta = (float (*)(void *))scaled->pointer;
    original = (void (*)(void *, Method *))update->pointer;
    update->pointer = (void *)update_text;
    say("Story text pace: ready");
    return NULL;
}

int story_pace_init(void *(*resolve)(const char *name), void (*log)(const char *message)) {
    report = log;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_method_from_name)
    LOAD(class_get_field_from_name) LOAD(field_get_offset) LOAD(thread_attach) LOAD(get_corlib)
#undef LOAD
    pthread_t thread;
    if (pthread_create(&thread, NULL, install, NULL)) return -1;
    pthread_detach(thread);
    return 0;
}
