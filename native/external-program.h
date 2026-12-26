// camera-v1 runs on the same game thread as apply_profile. A guest sees a
// snapshot, never IL2CPP pointers. The normal camera still owns collision.
#pragma once
#include <stdbool.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <sys/stat.h>

extern void *rein_field_create(const unsigned char *, size_t, const unsigned char *, size_t);
extern bool rein_field_frame(void *, const unsigned char *, size_t, unsigned char *, size_t);
extern void rein_field_free(void *);

typedef struct {
    uint32_t version, recenter;
    float seconds, x, y, z, yaw, look_x, look_y, lx, ly, rx, ry, fov;
} CameraSample;
typedef struct {
    uint32_t version, recenter;
    float look_x, look_y, rx, ry, fov;
} CameraCommand;

static inline void camera_reset(void **vm) {
    if (*vm) rein_field_free(*vm);
    *vm = NULL;
}

static inline void *camera_load(FILE *file) {
    const size_t limit = 512 * 1024;
    unsigned char *bytes = malloc(limit + 1);
    if (!bytes) return NULL;
    size_t count = fread(bytes, 1, limit + 1, file);
    void *vm = !ferror(file) && count && count <= limit ? rein_field_create(bytes, count, NULL, 0) : NULL;
    free(bytes);
    return vm;
}

static inline bool camera_tick(void **vm, const CameraSample *sample, CameraCommand *out) {
    if (!*vm) return false;
    if (!rein_field_frame(*vm, (const unsigned char *)sample, sizeof *sample, (unsigned char *)out, sizeof *out)
        || out->version != 1 || out->recenter > 1
        || !(fabsf(out->look_x) <= 45 && fabsf(out->look_y) <= 45)
        || !(fabsf(out->rx) <= 1 && fabsf(out->ry) <= 1)
        || !(out->fov >= 25 && out->fov <= 95)) {
        camera_reset(vm);
        return false;
    }
    return true;
}

static inline void **camera_program(const char *settings, int entering) {
    static void *vm;
    static int ticks, was_remote;
    static int64_t modified, size;
    int remote = getenv("REINCOMP_PLAY_REMOTE") != NULL;
    if (!entering && was_remote == remote && ticks-- > 0) return &vm;
    ticks = 60;
    char path[1088];
    const char *name = settings;
    for (const char *s = settings; *s; ++s)
        if (*s == '/' || *s == '\\') name = s + 1;
    int n = snprintf(path, sizeof path, "%.*s%scamera-v1.wasm", (int)(name - settings), settings,
                     remote ? "shared-mods/" : "");
    struct stat st;
    if (n < 0 || (size_t)n >= sizeof path || stat(path, &st)) {
        camera_reset(&vm);
        size = 0;
        return &vm;
    }
    if (entering || remote != was_remote || modified != st.st_mtime || size != st.st_size) {
        camera_reset(&vm);
        was_remote = remote;
        modified = st.st_mtime;
        size = st.st_size;
        FILE *file = fopen(path, "rb");
        if (file) {
            vm = camera_load(file);
            fclose(file);
        }
    }
    return &vm;
}
