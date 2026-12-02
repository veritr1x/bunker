// Where the player's character is in the level, for the second screen's Map
// tab (second_map.py reads the file; the page draws a pin there).
//
// - Called once a frame on Unity's thread (audio_resume.c's frame, the one
//   callback Bunker has that runs on every screen of the game).
// - Does nothing unless the second screen is open: its marker file
//   (SecondScreenActivity.marker) is looked for once a second.
// - Five times a second it asks the game for the character's step counter
//   (Dark.KernelGameplay.GetUserActorManpokei, the game's own static) and reads
//   the place that counter last saw (its _previousPosition, found by name).
//   The character object's own transform is not it: seen on the emulator
//   (2 December 2026), that one stays at the level's start while the character
//   walks, and the counter's place moves with it.
// - Only reads. The game keeps no facing there; map_live_format.c works it out
//   from how the place moves.
// - The file is saves/map.now, written whole (to map.now.part, then renamed)
//   and removed when there is no character to read, when the second screen
//   closes, and at the game's start. A game that is closed leaves it behind:
//   the reader of the file does not show a place older than three seconds.
#include "map_live.h"

#include "map_live_format.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#define WRITE_EVERY_MS 200
#define MARKER_EVERY_MS 1000

typedef struct { void *pointer; } Method;

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    Method *(*class_get_method_from_name)(void *klass, const char *name, int args);
    void *(*class_get_field_from_name)(void *klass, const char *name);
    size_t (*field_get_offset)(void *field);
    void *(*object_get_class)(void *object);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
} il2cpp;

static Method *counter_of;   // KernelGameplay.GetUserActorManpokei(out ActorManpokei)
static size_t place_at;      // ActorManpokei._previousPosition, from the object's start
static void (*report)(const char *message);
static char marker_path[1024], target_path[1024], temporary_path[1040];
static int looked_up;        // 0 not yet, 1 found, -1 missing
static int written;          // the file is there
static MapLive state;

static void say(const char *message) {
    if (report) report(message);
}

static long long steady_ms(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (long long)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static long long unix_ms(void) {
    struct timeval now;
    gettimeofday(&now, NULL);
    return (long long)now.tv_sec * 1000 + now.tv_usec / 1000;
}

/** No place to show: the file goes, and the next place starts with no facing. */
static void drop(void) {
    if (written) {
        unlink(target_path);
        written = 0;
    }
    state.seen = 0;
}

static int look_up(void) {
    size_t count = 0;
    void **assemblies = il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
    void *gameplay = NULL;
    for (size_t i = 0; i < count && !gameplay; i++)
        gameplay = il2cpp.class_from_name(il2cpp.assembly_get_image(assemblies[i]), "Dark", "KernelGameplay");
    counter_of = gameplay ? il2cpp.class_get_method_from_name(gameplay, "GetUserActorManpokei", 1) : NULL;
    if (!counter_of) {
        say("Map live: the game's step counter is missing; no live place on the second screen's map");
        return -1;
    }
    say("Map live: ready");
    return 1;
}

/** The character's place, or 0 when there is no character now (a menu, a battle, the title screen). */
static int read_place(float place[3]) {
    void *counter = NULL, *exception = NULL, *args[] = {&counter};
    il2cpp.runtime_invoke(counter_of, NULL, args, &exception);
    if (exception || !counter) return 0;
    if (!place_at) {
        void *field = il2cpp.class_get_field_from_name(il2cpp.object_get_class(counter), "_previousPosition");
        place_at = field ? il2cpp.field_get_offset(field) : 0;
        if (!place_at) {
            say("Map live: the step counter keeps no place; no live place on the second screen's map");
            looked_up = -1;
            return 0;
        }
    }
    memcpy(place, (uint8_t *)counter + place_at, 3 * sizeof(float));
    return 1;
}

static void write_state(void) {
    char line[MAP_LIVE_JSON];
    int length = map_live_format(&state, line, sizeof line);
    if (length < 0) {
        drop();
        return;
    }
    FILE *file = fopen(temporary_path, "w");
    if (!file) return;
    int ok = fwrite(line, 1, (size_t)length, file) == (size_t)length;
    ok = fclose(file) == 0 && ok;
    if (ok && rename(temporary_path, target_path) == 0) written = 1;
    else unlink(temporary_path);
}

void map_live_tick(void) {
    static long long marker_checked, last_write;
    static int marker_on;
    if (!target_path[0] || !il2cpp.runtime_invoke || looked_up < 0) return;
    long long now = steady_ms();
    if (last_write && now - last_write < WRITE_EVERY_MS) return;
    last_write = now;
    if (!marker_checked || now - marker_checked >= MARKER_EVERY_MS) {
        marker_on = access(marker_path, F_OK) == 0;
        marker_checked = now;
    }
    if (!marker_on) {
        drop();
        return;
    }
    if (!looked_up) looked_up = look_up();
    if (looked_up < 0) return;
    float place[3];
    if (!read_place(place)) {
        drop();
        return;
    }
    map_live_step(&state, place[0], place[1], place[2]);
    state.t = unix_ms();
    write_state();
}

void map_live_paths(const char *marker, const char *target) {
    if (!marker || !target || strlen(marker) >= sizeof marker_path || strlen(target) >= sizeof target_path) return;
    snprintf(marker_path, sizeof marker_path, "%s", marker);
    snprintf(target_path, sizeof target_path, "%s", target);
    snprintf(temporary_path, sizeof temporary_path, "%s.part", target);
}

int map_live_init(void *(*resolve)(const char *name), void (*log)(const char *message)) {
    report = log;
    if (!target_path[0]) return 0;
    unlink(target_path);  // one left by a game that was closed
    unlink(temporary_path);
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) { il2cpp.runtime_invoke = NULL; return -1; }
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name)
    LOAD(class_get_method_from_name) LOAD(class_get_field_from_name) LOAD(field_get_offset) LOAD(object_get_class)
    LOAD(runtime_invoke)
#undef LOAD
    return 0;
}
