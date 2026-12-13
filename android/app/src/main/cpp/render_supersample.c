// Drawing above the screen's own resolution (supersampling), for Android and
// iOS (the iOS launcher builds this file too).
//
// The game draws its 3D with no anti-aliasing, so edges are stair-stepped.
// Drawn at one and a half or two times the screen's size and shrunk to the
// screen, each screen pixel is the average of several drawn ones and the edges
// are smooth. It costs that many more pixels every frame.
//
// The game never asks for more than the screen: RenderManager keeps the
// screen's resolution from its Awake (_terminalDefaultResolution), every
// RenderTargetSize is capped by its height, and DeviceMax is that height. Here
// the kept resolution is made larger, and RenderManager.SetResolution(DeviceMax)
// is called once so the size in use follows. The display settings already make
// the presets with effects on ask for DeviceMax. Unity then draws at the larger
// size and the system shrinks each frame to the screen (Android's compositor,
// iOS's layer), as it stretches the smaller sizes; touches keep their place
// because Unity knows the screen's real size. If anything is missing the game
// draws at the screen's own resolution.
#include "render_supersample.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { kLongest = 8192, kDeviceMax = 8 };

void render_supersample_size(int32_t *width, int32_t *height, int percent) {
    if (percent <= 100 || percent > 200 || *width <= 0 || *height <= 0) return;
    int64_t w = (int64_t)*width * percent / 100, h = (int64_t)*height * percent / 100;
    int64_t longest = w > h ? w : h;
    if (longest > kLongest) {
        w = w * kLongest / longest;
        h = h * kLongest / longest;
    }
    *width = (int32_t)(w & ~(int64_t)1);
    *height = (int32_t)(h & ~(int64_t)1);
}

typedef struct { void *pointer; } Method;  // Il2Cpp MethodInfo starts with its code pointer.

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
    void *(*field_get_parent)(void *field);
    void (*field_static_get_value)(void *field, void *value);
    void (*runtime_class_init)(void *klass);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
} il2cpp;

static void (*report)(const char *message);
static int percent, finished;

static void *find_class(const char *ns, const char *name) {
    size_t count = 0;
    void **assemblies = il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
    for (size_t i = 0; i < count; i++) {
        void *klass = il2cpp.class_from_name(il2cpp.assembly_get_image(assemblies[i]), ns, name);
        if (klass) return klass;
    }
    return NULL;
}

// RenderManager.SetResolution(RenderTargetSize): the overload whose one parameter is the enum, not a height.
static Method *set_resolution(void *manager) {
    void *iter = NULL;
    Method *method;
    while ((method = il2cpp.class_get_methods(manager, &iter))) {
        if (strcmp(il2cpp.method_get_name(method), "SetResolution") || il2cpp.method_get_param_count(method) != 1) continue;
        char *type = il2cpp.type_get_name(il2cpp.method_get_param(method, 0));
        int size = type && strstr(type, "RenderTargetSize");
        free(type);
        if (size) return method;
    }
    return NULL;
}

static int done(int result, const char *message) {
    finished = result;
    if (report) report(message);
    return result;
}

int render_supersample_apply(void) {
    if (finished) return finished;
    if (percent <= 100) return finished = 1;
    void *manager = find_class("Dark.View.Render", "RenderManager");
    // MonoBehaviourSingleton<RenderManager>._instance: the lookup follows the class's parents.
    void *instance_field = manager ? il2cpp.class_get_field_from_name(manager, "_instance") : NULL;
    void *screen_field = manager ? il2cpp.class_get_field_from_name(manager, "_terminalDefaultResolution") : NULL;
    Method *set = manager ? set_resolution(manager) : NULL;
    if (!instance_field || !screen_field || !set) {
        // On iOS this can run while the game's assemblies are still loading: wait for them a while (about a minute).
        static int tries;
        return ++tries < 3600 ? 0 : done(-1, "Supersampling: unsupported game; it draws at the screen's own resolution");
    }
    il2cpp.runtime_class_init(il2cpp.field_get_parent(instance_field));
    uint8_t *instance = NULL;
    il2cpp.field_static_get_value(instance_field, &instance);
    if (!instance) return 0;  // the game has not made its RenderManager yet
    int32_t *screen = (int32_t *)(instance + il2cpp.field_get_offset(screen_field));  // Resolution: width, height, refresh rate
    int32_t width = screen[0], height = screen[1];
    if (width <= 0 || height <= 0) return 0;  // RenderManager.Awake has not kept the screen's resolution yet
    render_supersample_size(&width, &height, percent);
    char message[120];
    snprintf(message, sizeof message, "Supersampling: %dx%d drawn for a %dx%d screen", width, height, screen[0], screen[1]);
    screen[0] = width;
    screen[1] = height;
    int32_t size = kDeviceMax;
    void *exception = NULL, *args[] = {&size};
    il2cpp.runtime_invoke(set, instance, args, &exception);
    if (exception) return done(-2, "Supersampling: the game refused the resolution; it applies from its next change");
    return done(1, message);
}

int render_supersample_init(void *(*resolve)(const char *name), void (*log)(const char *message), int scale) {
    report = log;
    percent = scale == 150 || scale == 200 ? scale : 0;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_methods)
    LOAD(method_get_name) LOAD(method_get_param_count) LOAD(method_get_param) LOAD(type_get_name) LOAD(class_get_field_from_name)
    LOAD(field_get_offset) LOAD(field_get_parent) LOAD(field_static_get_value) LOAD(runtime_class_init) LOAD(runtime_invoke)
#undef LOAD
    return 0;
}
