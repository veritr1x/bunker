// The 3D light and shadow atlas belong to the game, not the output surface.
// Query the same LWRP runtime data on both mobile players. Only the final
// scene grade and HDR transfer function are specific to the graphics API.
#include "scene_lighting.h"
#include <limits.h>
#include <math.h>
#include <stddef.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

SceneProfile scene_profile_read(const char *path) {
    SceneProfile p = {0, 400, 160, 140, 100, 0, 0, 100, 100, 0, 100, 0};
    FILE *file = path ? fopen(path, "r") : NULL;
    if (!file) return p;
    struct { const char *key; int *value; int min, max; } fields[] = {
        {"hdr_peak", &p.peak, 400, 4000}, {"hdr_paper", &p.paper, 80, 400}, {"hdr_ui", &p.ui, 80, 400},
        {"hdr_color", &p.saturation, 0, 200}, {"hdr_hue", &p.hue, -180, 180}, {"hdr_warmth", &p.warmth, -100, 100},
        {"hdr_contrast", &p.contrast, 50, 150}, {"hdr_midtones", &p.midtones, 50, 150},
        {"shadow_strength", &p.strength, 0, 150}, {"shadow_detail", &p.detail, 0, 100},
    };
    int off = 0;
    char line[160];
    while (fgets(line, sizeof line, file)) {
        line[strcspn(line, "\r\n")] = 0;
        char *s = strchr(line, '=');
        if (!s) continue;
        *s++ = 0;
        if (!strcmp(line, "hdr")) p.hdr = !strcmp(s, "on");
        if (!strcmp(line, "shadows")) off = !strcmp(s, "off");
        char *end = NULL;
        long value = strtol(s, &end, 10);
        if (s == end || *end) continue;
        if (!strcmp(line, "shadow_map") && (value == 0 || value == 2048 || value == 4096)) p.map = (int)value;
        for (size_t i = 0; i < sizeof fields / sizeof fields[0]; i++)
            if (!strcmp(line, fields[i].key) && value >= fields[i].min && value <= fields[i].max)
                *fields[i].value = (int)value;
    }
    fclose(file);
    if (off) p.map = 0, p.strength = 100;  // render_effects owns the off switch
    return p;
}

int scene_needs_color(const SceneProfile *p) {
    return p->saturation != 100 || p->hue || p->warmth || p->contrast != 100 || p->midtones != 100 || p->detail;
}

int scene_is_world(const uint16_t *name, int length) {
    if (!name || length != 8) return 0;
    if (!((name[0] == 't' && name[1] == 'w') || (name[0] == 'f' && name[1] == 'd') ||
          (name[0] == 'b' && name[1] == 'g'))) return 0;
    for (int i = 2; i < 8; i++) if (name[i] < '0' || name[i] > '9') return 0;
    return 1;
}

SceneUniforms scene_uniforms(const SceneProfile *p, int world, int width, int height, int captured,
                             int linear, float white, float maximum) {
    float angle = p->hue * (3.14159265f / 180.f), contrast = p->contrast * .01f;
    float mid = powf(.18f / .82f, 1.f - contrast) * exp2f((p->midtones - 100) / 50.f);
    float peak = white > 0 ? fminf((float)p->peak, maximum) : 1.f;
    SceneUniforms u = {
        {peak, fminf((float)p->paper, peak), fminf((float)p->ui, peak), white},
        {cosf(angle), sinf(angle), p->warmth * .003f, p->saturation * .01f},
        {contrast, mid, 1.f - p->detail * .0016f, (float)world},
        {1.f / (width > 0 ? width : 1), 1.f / (height > 0 ? height : 1), (float)captured, (float)linear},
    };
    return u;
}

typedef void *Object;
typedef struct { void *pointer; } Method;
static struct {
    Object (*domain_get)(void);
    Object *(*domain_get_assemblies)(Object, size_t *);
    Object (*assembly_get_image)(Object);
    Object (*class_from_name)(Object, const char *, const char *);
    Method *(*class_get_method_from_name)(Object, const char *, int);
    Object (*class_get_field_from_name)(Object, const char *);
    Object (*class_get_type)(Object);
    Object (*object_get_class)(Object);
    Object (*type_get_object)(Object);
    int (*type_get_type)(Object);
    int (*field_get_flags)(Object);
    Object (*field_get_type)(Object);
    void (*field_static_get_value)(Object, void *);
    void (*field_get_value)(Object, Object, void *);
    void (*field_set_value)(Object, Object, void *);
    int (*string_length)(Object);
    const uint16_t *(*string_chars)(Object);
    Object (*runtime_invoke)(Method *, Object, Object *, Object *);
    void *(*object_unbox)(Object);
    Object (*resolve_icall)(const char *);
} api;

static struct {
    void (*active)(int *);
    Object (*name)(int);
    int (*max_texture)(void);
    Object (*lights)(Object);
    int (*type)(Object);
    int (*shadows)(Object);
    float (*strength)(Object);
    void (*set_strength)(Object, float);
    Object light, data;
    Object (*from_id)(int);
    Method *get_id;
    void (*issue)(void (*)(int), int);
    void (*pipeline)(Object, void *, Method *);
    void (*capture)(int);
} engine;
static SceneProfile settings;
static atomic_int world;
static int enabled;
static void (*report)(const char *);

const SceneProfile *scene_lighting_profile(void) { return &settings; }
int scene_lighting_world(void) { return atomic_load(&world); }

static Object find_class(const char *ns, const char *name) {
    size_t count = 0;
    Object *assemblies = api.domain_get_assemblies(api.domain_get(), &count);
    for (size_t i = 0; assemblies && i < count; ++i) {
        Object cls = api.class_from_name(api.assembly_get_image(assemblies[i]), ns, name);
        if (cls) return cls;
    }
    return NULL;
}

static void apply_lights(int in_world);

static void render_loop(Object pipe, void *loop, Method *method) {
    int world = scene_lighting_world();
    if (world) apply_lights(1);
    engine.pipeline(pipe, loop, method);
    if (world && engine.issue && engine.capture) engine.issue(engine.capture, 0);
}

static void prepare(void) {
#define IC(slot, key) *(void **)(&engine.slot) = api.resolve_icall("UnityEngine." key)
    IC(active, "SceneManagement.SceneManager::GetActiveScene_Injected");
    IC(name, "SceneManagement.Scene::GetNameInternal");
    if (settings.map) {
        IC(max_texture, "SystemInfo::GetMaxTextureSize");
        Object ext = find_class("UnityEngine.Rendering.PostProcessing", "LightingExtension");
        Object field = ext ? api.class_get_field_from_name(ext, "runtimeData") : NULL;
        if (field && (api.field_get_flags(field) & 0x10) && api.type_get_type(api.field_get_type(field)) == 0x12)
            engine.data = field;  // static reference, not a value type
    }
    if (settings.strength != 100) {
        engine.light = find_class("UnityEngine", "Light");
        Object object = find_class("UnityEngine", "Object");
        engine.get_id = object ? api.class_get_method_from_name(object, "GetInstanceID", 0) : NULL;
        IC(from_id, "Object::FindObjectFromInstanceID");
        IC(lights, "Object::FindObjectsOfType");
        IC(type, "Light::get_type");
        IC(shadows, "Light::get_shadows");
        IC(strength, "Light::get_shadowStrength");
        IC(set_strength, "Light::set_shadowStrength");
    }
    if (engine.capture && (settings.hdr || scene_needs_color(&settings)))
        IC(issue, "GL::GLIssuePluginEvent");
    if (engine.issue || settings.strength != 100) {
        // The shipped 2019 renderer calls this static MethodInfo with a
        // RenderPipelineAsset and an IntPtr. Touch no executable code.
        Object manager = find_class("UnityEngine.Rendering", "RenderPipelineManager");
        Method *m = manager ? api.class_get_method_from_name(manager, "DoRenderLoop_Internal", 2) : NULL;
        if (m && m->pointer) {
            engine.pipeline = (void (*)(Object, void *, Method *))m->pointer;
            m->pointer = (void *)render_loop;
        } else if (report) report("Scene color: camera callback unavailable");
    }
#undef IC
}

float scene_shadow_margin(float margin, int normal, int applied) {
    return normal > 0 && applied > normal ? margin * (float)applied / (float)normal : margin;
}

// The game sets the margin that keeps a lit surface from shading itself
// (LightingExtension's shadowDepthBias and shadowNormalBias) in texels of the
// shadow map. On a larger map a texel is smaller, so the margin shrinks, down
// to a quarter, and lit surfaces flicker as they move. It is counted with the
// size the scene was made for: as many times larger as the map is.
static void margin(Object data, Object cls, const char *name, int which, int normal_map, int applied_map) {
    static struct { uintptr_t owner; float normal, applied; } kept[2];
    Object field = api.class_get_field_from_name(cls, name);
    if (!field || (api.field_get_flags(field) & 0x10) || api.type_get_type(api.field_get_type(field)) != 0xc) return;
    float current = 0;
    api.field_get_value(data, field, &current);
    if (kept[which].owner != (uintptr_t)data || current != kept[which].applied) kept[which].normal = current;
    kept[which].owner = (uintptr_t)data;
    kept[which].applied = scene_shadow_margin(kept[which].normal, normal_map, applied_map);
    if (kept[which].applied != current) api.field_set_value(data, field, &kept[which].applied);
}

// Only scalar baselines and identities survive a frame. A preset change or
// a replacement object establishes a new baseline, never a second multiplier.
static void atlas(int in_world) {
    static uintptr_t owner;
    static int normal, applied;
    if (!engine.data || !engine.max_texture) return;
    Object data = NULL;
    api.field_static_get_value(engine.data, &data);
    if (!data) return;
    Object cls = api.object_get_class(data);
    Object res = cls ? api.class_get_field_from_name(cls, "mainLightShadowmapResolution") : NULL;
    if (!res || (api.field_get_flags(res) & 0x10) || api.type_get_type(api.field_get_type(res)) != 8) return;
    int current = 0;
    api.field_get_value(data, res, &current);
    if (current < 1) return;
    if (owner != (uintptr_t)data || current != applied) normal = current;
    owner = (uintptr_t)data;
    int maximum = engine.max_texture(), target = in_world ? settings.map : 0;
    if (target > maximum) target = maximum >= 2048 ? 2048 : 0;
    applied = target > normal ? target : normal;
    if (applied != current) api.field_set_value(data, res, &applied);
    margin(data, cls, "shadowDepthBias", 0, normal, applied);
    margin(data, cls, "shadowNormalBias", 1, normal, applied);
}

// Cache instance IDs, never raw Unity objects. The game animates these lights
// in LateUpdate. Re-read their strength just before each render, even when
// the scene has not changed. An unchanged value keeps its original baseline.
typedef struct { int id; float normal, applied; } Light;
static Light tracked[16];
static size_t used;

static void adjust_light(Object light, Light *entry, int in_world) {
    float value = engine.strength(light);
    if (!(value >= 0.f && value <= 1.f)) return;
    if (fabsf(entry->applied - value) > .00001f) entry->normal = value;
    float target = in_world ? fminf(1.f, entry->normal * (settings.strength * .01f)) : entry->normal;
    if (value != target) engine.set_strength(light, target);
    entry->applied = target;
}

static void apply_lights(int in_world) {
    for (size_t i = 0; i < used; ++i) {
        Object light = engine.from_id(tracked[i].id);
        if (light && api.object_get_class(light) == engine.light) adjust_light(light, &tracked[i], in_world);
    }
}

static void find_lights(void) {
    if (!engine.light || !engine.lights || !engine.strength || !engine.set_strength || !engine.shadows ||
        !engine.type || !engine.from_id || !engine.get_id) return;
    Object type = api.type_get_object(api.class_get_type(engine.light));
    // IL2CPP ARM64 array header: class, monitor, bounds, maximum length.
    Object *found = type ? engine.lights(type) : NULL;
    if (!found) return;
    size_t count = ((size_t *)found)[3], n = 0;
    Light current[16];
    for (size_t i = 0; i < count && i < 1024 && n < sizeof current / sizeof *current; ++i) {
        Object light = found[4 + i];
        if (!light || engine.type(light) != 1 || !engine.shadows(light)) continue;
        Object error = NULL;
        Object result = api.runtime_invoke(engine.get_id, light, NULL, &error);
        if (error || !result) continue;
        int id = *(int *)api.object_unbox(result);
        if (!id) continue;
        current[n] = (Light){id, 0.f, -1.f};
        for (size_t j = 0; j < used; ++j)
            if (tracked[j].id == id) current[n] = tracked[j];
        ++n;
    }
    memcpy(tracked, current, n * sizeof *current);
    used = n;
}

static void update_scene(void) {
    static int last = INT_MIN;
    static unsigned frames;
    int scene = 0;
    engine.active(&scene);
    int changed = last != scene;
    if (changed) {
        Object name = engine.name(scene);
        atomic_store(&world, name && scene_is_world(api.string_chars(name), api.string_length(name)));
        last = scene;
        frames = 0;
    }
    // FindObjectsOfType allocates an array. Inspect on transitions, once
    // more after streaming, then only periodically while playing in 3D.
    int in_world = scene_lighting_world();
    if (changed || (in_world && (++frames == 5 || frames % 30 == 0))) {
        if (settings.map) atlas(in_world);
        if (in_world && settings.strength != 100) find_lights();
    }
    // Also run from Update on players that cached the original render
    // callback before startup. Restore any surviving lights when leaving.
    apply_lights(in_world);
    if (!in_world) used = 0;
}

void scene_lighting_tick(void) {
    static int ready;
    if (!enabled) return;
    if (!ready) {
        if (!api.domain_get()) return;
        prepare();
        ready = 1;
        if (!engine.active || !engine.name) {
            enabled = 0;
            if (report) report("3D scene detection unavailable, keeping the original scene");
            return;
        }
    }
    update_scene();
}

int scene_lighting_start(const char *file, void *(*resolve)(const char *), void (*log)(const char *),
                         void (*capture)(int)) {
    settings = scene_profile_read(file);
    if (!(settings.hdr || scene_needs_color(&settings) || settings.map || settings.strength != 100)) return 0;
    report = log;
    engine.capture = capture;
#define LOAD(name) if (!(*(void **)(&api.name) = resolve("il2cpp_" #name))) { \
    if (report) { report("Scene lighting: required IL2CPP API unavailable"); } return 0; }
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name)
    LOAD(class_get_method_from_name) LOAD(class_get_field_from_name) LOAD(class_get_type) LOAD(type_get_object)
    LOAD(type_get_type) LOAD(object_get_class) LOAD(field_get_type) LOAD(field_get_flags)
    LOAD(field_static_get_value) LOAD(field_get_value) LOAD(field_set_value)
    LOAD(string_length) LOAD(string_chars) LOAD(resolve_icall) LOAD(runtime_invoke) LOAD(object_unbox)
#undef LOAD
    enabled = 1;
    return 1;
}
