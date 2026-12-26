// Read-only pack overrides. -1 for an absent toggle inherits the normal device preference.
#pragma once
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    int free_camera, real_time, startup, news, counts, roulette;
    int no_death, one_hit, zero_cooldown, story;
    int distance, height, pitch, fov, tracking, shoulder, turn_pull, collision;
    int inertia, run_distance, sprint_distance, sensitivity, run_speed, sprint_speed;
} ExternalPlayer;

static inline int external_switch(int base, int override_value) {
    return override_value < 0 ? base : override_value;
}

static inline ExternalPlayer external_read_player(FILE *file) {
    ExternalPlayer p = {-1,-1,-1,-1,-1,-1, -1,-1,-1,-1, 0,140,12,50,65,0,20,1, 0,480,500,100,200,600};
    if (!file) return p;
    const struct { const char *name; int *out; int low, high; } keys[] = {
        {"freeCamera", &p.free_camera, 0, 1}, {"realTimeBattles", &p.real_time, 0, 1},
        {"skipStartup", &p.startup, 0, 1}, {"skipMamaNews", &p.news, 0, 1},
        {"hideRewardCounts", &p.counts, 0, 1}, {"hideRoulette", &p.roulette, 0, 1},
        {"noDeath", &p.no_death, 0, 1}, {"oneHit", &p.one_hit, 0, 1},
        {"zeroCooldown", &p.zero_cooldown, 0, 1},
        {"storyBattles", &p.story, 0, 1},  // read for older packs; the battle mods work in every battle now
        {"follow.distance", &p.distance, 100, 1500}, {"follow.height", &p.height, 30, 400},
        {"follow.pitch", &p.pitch, -20, 65}, {"follow.fov", &p.fov, 25, 95},
        {"follow.tracking", &p.tracking, 0, 100}, {"follow.shoulder", &p.shoulder, -150, 150},
        {"follow.turnPull", &p.turn_pull, 0, 60}, {"follow.collision", &p.collision, 0, 1},
        {"follow.inertia", &p.inertia, 0, 1}, {"follow.runDistance", &p.run_distance, 100, 1500},
        {"follow.sprintDistance", &p.sprint_distance, 100, 1500}, {"follow.sensitivity", &p.sensitivity, 25, 200},
        {"follow.runSpeed", &p.run_speed, 25, 1500}, {"follow.sprintSpeed", &p.sprint_speed, 25, 3000}
    };
    char line[96];
    while (fgets(line, sizeof line, file)) {
        char *eq = strchr(line, '=');
        if (!eq) continue;
        *eq++ = 0;
        char *end;
        long value = strtol(eq, &end, 10);
        if (eq == end || end[strspn(end, "\r\n")]) continue;
        for (size_t i = 0; i < sizeof keys / sizeof *keys; i++) {
            if (value >= keys[i].low && value <= keys[i].high && !strcmp(line, keys[i].name))
                *keys[i].out = (int)value;
        }
    }
    fclose(file);
    return p;
}

// The caller supplies the player's own settings path, never a path from a pack.
static inline ExternalPlayer external_player(const char *preference) {
    if (!preference || !*preference) return external_read_player(NULL);
    const char *name = preference;
    for (const char *s = preference; *s; ++s)
        if (*s == '/' || *s == '\\') name = s + 1;
    char path[1088];
    size_t directory = (size_t)(name - preference);
    if (directory + sizeof "external-player.conf" > sizeof path) return external_read_player(NULL);
    memcpy(path, preference, directory);
    const char *file = getenv("REINCOMP_PLAY_REMOTE") ? "remote-player.conf" : "external-player.conf";
    memcpy(path + directory, file, strlen(file)+1);
    return external_read_player(fopen(path, "r"));
}
