// Exercise the shared iOS/Android lighting loop with the game replacing
// its light values between Update and the render, as it does in the Cage.
#include "render/scene_lighting.c"
#include <assert.h>

static int scene, size, maximum, writes, count, pictures;
static float strength;
static int texture_limit(void) { return maximum; }
static int light;
static void current(int *value) { *value = scene; }
static Object scene_name(int handle) { return handle == 1 ? (void *)u"tw002001" : (void *)u"title"; }
static const uint16_t *chars(Object text) { return text; }
static int length(Object text) { return text == scene_name(1) ? 8 : 5; }
static Object lookup(int id) { return id == 21 ? &light : NULL; }
static Object identity(Object o) { return o; }
static void data(Object key, void *out) { *(Object *)out = key; }
static int size_field, depth_field, normal_field;
static float depth_bias = 1.5f, normal_bias = .5f;
static Object field(Object data, const char *name) {
    (void)data;
    if (!strcmp(name, "mainLightShadowmapResolution")) return &size_field;
    if (!strcmp(name, "shadowDepthBias")) return &depth_field;
    assert(!strcmp(name, "shadowNormalBias"));
    return &normal_field;
}
static int instance(Object key) { (void)key; return 0; }
static int integer(Object key) { return key == &size_field ? 8 : 0xc; }
static void read_size(Object o, Object f, void *out) {
    assert(o == &size);
    if (f == &size_field) *(int *)out = size;
    else *(float *)out = f == &depth_field ? depth_bias : normal_bias;
}
static void write_size(Object o, Object f, void *in) {
    assert(o == &size);
    if (f == &size_field) size = *(int *)in;
    else *(f == &depth_field ? &depth_bias : &normal_bias) = *(float *)in;
}
static float get_light(Object value) { assert(value == &light); return strength; }
static void set_light(Object value, float v) { assert(value == &light); ++writes; strength = v; }
static void pipeline(Object o, void *loop, Method *m) {
    (void)o; (void)loop; (void)m;
    if (scene == 1) assert(fabsf(strength - .84f) < .00001f);
    ++count;
}
static void camera(int event) { assert(event == 0); ++pictures; }
static void issue(void (*cb)(int), int event) { assert(count > pictures); cb(event); }

int main(int argc, char **argv) {
    assert(argc == 3);
    SceneProfile p = scene_profile_read(NULL);
    assert(!scene_needs_color(&p) && !p.hdr && p.saturation == 100 && p.strength == 100);
    p = scene_profile_read(argv[1]);
    assert(p.hdr && p.map == 4096 && p.strength == 120 && p.detail == 25);
    assert(p.peak == 950 && p.ui == 210 && p.paper == 260 && p.hue == -90 && p.saturation == 100);
    assert(p.warmth == -55 && p.contrast == 125 && p.midtones == 140 && scene_needs_color(&p));
    SceneUniforms u = scene_uniforms(&p, 1, 1920, 1080, 1, 0, 203, 609);
    assert(u.nits[0] == 609 && u.nits[1] == 260 && u.nits[2] == 210 && u.nits[3] == 203);
    assert(fabsf(u.wheel[0]) < .00001f && fabsf(u.wheel[1] + 1.f) < .00001f && u.wheel[3] == 1);
    assert(u.tone[3] == 1 && u.frame[2] == 1 && u.frame[3] == 0);
    SceneProfile off = scene_profile_read(argv[2]);
    assert(!off.hdr && !off.map && off.strength == 100 && off.detail == 25 && off.saturation == 100);
    assert(scene_is_world((const uint16_t *)u"fd002007", 8) && scene_is_world((const uint16_t *)u"bg000110", 8));
    assert(!scene_is_world((const uint16_t *)u"picture1", 8) && !scene_is_world((const uint16_t *)u"tw00x001", 8));
    settings = p;
    api.string_chars = chars;
    api.string_length = length;
    api.object_get_class = identity;
    api.field_static_get_value = data;
    api.class_get_field_from_name = field;
    api.field_get_flags = instance;
    api.field_get_type = identity;
    api.type_get_type = integer;
    api.field_get_value = read_size;
    api.field_set_value = write_size;
    engine.active = current;
    engine.name = scene_name;
    engine.data = &size;
    engine.max_texture = texture_limit;
    engine.from_id = lookup;
    engine.light = &light;
    engine.strength = get_light;
    engine.set_strength = set_light;
    engine.pipeline = pipeline;
    engine.issue = issue;
    engine.capture = camera;
    size = 1024;
    maximum = 2048;
    strength = .7f;
    enabled = 1;
    // Bypass only API discovery. Simulate one tracked directional light.
    tracked[0] = (Light){21, 0.f, -1.f};
    used = 1;
    scene = 1;
    update_scene();
    assert(size == 2048 && scene_lighting_world());
    for (int i = 0; i < 100; ++i) {
        update_scene();
        if (i && i % 10 == 0) strength = .7f;
        render_loop(NULL, NULL, NULL);
    }
    assert(writes == 10 && pictures == 100);
    maximum = 4096;
    atlas(1);
    assert(size == 4096);
    // The margin against self-shadowing is counted in texels: four times the map, four times the margin.
    assert(depth_bias == 6.f && normal_bias == 2.f);
    depth_bias = 1.f;  // the game sets another margin: a new baseline, enlarged once
    atlas(1);
    assert(depth_bias == 4.f && normal_bias == 2.f);
    assert(scene_shadow_margin(1.5f, 1024, 1024) == 1.5f && scene_shadow_margin(1.5f, 0, 4096) == 1.5f);
    scene = 0;
    update_scene();
    assert(size == 1024 && !scene_lighting_world());
    assert(depth_bias == 1.f && normal_bias == .5f);
    assert(fabsf(strength - .7f) < .00001f);
    render_loop(NULL, NULL, NULL);
    assert(writes == 11 && pictures == 100 && count == 101);
    return 0;
}
