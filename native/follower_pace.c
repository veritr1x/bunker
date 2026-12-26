// Mama and the other characters that follow the player keep up above 30
// frames a second, for Android and iOS (the iOS launcher builds this file too).
//
// A follower judges its movement frame by frame: one that moved less than
// 5 cm since the last frame counts as not moving, and after a while as stuck.
// At 30 fps that is 1.5 m/s; at 120 it is 6 m/s, more than a run, so at high
// rates she kept giving up and fell behind.
//
// The two strategies (following, and attached to the player) each keep that
// distance, squared, in a static field of their class. Once a frame it is set
// to what stands for the same speed in a frame of that length. Only that
// number changes; the game's code is not touched. If anything is missing the
// followers behave as before.
#include "follower_pace.h"

#include <pthread.h>
#include <stdatomic.h>
#include <stddef.h>
#include <stdint.h>
#include <unistd.h>

float follower_pace_limit(float squared, float elapsed) {
    float scale = elapsed * 30;
    return elapsed > 0 && elapsed < 1 / 30.f ? squared * scale * scale : squared;
}

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    void *(*class_get_field_from_name)(void *klass, const char *name);
    int (*field_get_flags)(void *field);
    void *(*field_get_type)(void *field);
    int (*type_get_type)(void *type);
    void (*field_static_get_value)(void *field, void *value);
    void (*field_static_set_value)(void *field, void *value);
    void *(*thread_attach)(void *domain);
    void *(*get_corlib)(void);
} il2cpp;

static void (*report)(const char *message);
// Each class's kMayNotBeMovingThreshold, a static float its static
// constructor sets to 0.0025 (5 cm, squared).
static struct {
    const char *name;
    void *field;
    float genuine, applied;  // Unity's main thread only
} limits[] = {{"MovementStrategyFollowingActorByAgent", NULL, 0, 0}, {"MovementStrategyAttachingActorByAgent", NULL, 0, 0}};
#define LIMITS (sizeof limits / sizeof limits[0])
static atomic_int ready;

static void say(const char *message) { if (report) report(message); }

void follower_pace_frame(float elapsed) {
    if (!atomic_load(&ready)) return;
    for (size_t i = 0; i < LIMITS; i++) {
        if (!limits[i].field) continue;
        if (!(limits[i].genuine > 0)) {
            // Read here, on Unity's thread: the first read runs the class's static constructor.
            float value = 0;
            il2cpp.field_static_get_value(limits[i].field, &value);
            if (!(value > 0.0024f && value < 0.0026f)) {
                limits[i].field = NULL;
                say("Follower pace: unsupported game; a follower can fall behind above 30 fps");
                continue;
            }
            limits[i].genuine = limits[i].applied = value;
        }
        float wanted = follower_pace_limit(limits[i].genuine, elapsed);
        if (wanted == limits[i].applied) continue;
        il2cpp.field_static_set_value(limits[i].field, &wanted);
        limits[i].applied = wanted;
    }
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

// klass's static float field of that name; not a constant, which has no storage to change.
static void *static_float(void *klass, const char *name) {
    void *field = klass ? il2cpp.class_get_field_from_name(klass, name) : NULL;
    if (!field || (il2cpp.field_get_flags(field) & 0x50) != 0x10) return NULL;
    return il2cpp.type_get_type(il2cpp.field_get_type(field)) == 0xc ? field : NULL;  // System.Single
}

// Classes are looked up only once IL2CPP has finished starting, as in badge_pace.c.
static void *install(void *unused) {
    (void)unused;
    for (int i = 0; !il2cpp.get_corlib(); i++) {
        if (i > 1200) { say("Follower pace: the game did not start"); return NULL; }
        usleep(100000);
    }
    size_t last = 0;
    for (int i = 0, steady = 0; steady < 20; i++) {
        if (i > 1200) { say("Follower pace: the game did not start"); return NULL; }
        size_t count = 0;
        if (il2cpp.domain_get()) il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
        steady = count && count == last ? steady + 1 : 0;
        last = count;
        usleep(100000);
    }
    il2cpp.thread_attach(il2cpp.domain_get());
    int found = 0;
    for (size_t i = 0; i < LIMITS; i++) {
        limits[i].field = static_float(find_class("Dark.Animation.Actor.Strategy", limits[i].name), "kMayNotBeMovingThreshold");
        if (limits[i].field) found++;
    }
    if (found < (int)LIMITS) say("Follower pace: unsupported game; a follower can fall behind above 30 fps");
    if (!found) return NULL;
    atomic_store(&ready, 1);
    say("Follower pace: ready");
    return NULL;
}

int follower_pace_init(void *(*resolve)(const char *name), void (*log)(const char *message)) {
    report = log;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_field_from_name)
    LOAD(field_get_flags) LOAD(field_get_type) LOAD(type_get_type) LOAD(field_static_get_value)
    LOAD(field_static_set_value) LOAD(thread_attach) LOAD(get_corlib)
#undef LOAD
    pthread_t thread;
    if (pthread_create(&thread, NULL, install, NULL)) return -1;
    pthread_detach(thread);
    return 0;
}
