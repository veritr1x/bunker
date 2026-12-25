#pragma once
#include <stdint.h>

// Shared by the Android and iOS launchers. display.conf is read once per
// game launch. Keep the profile immutable once the renderer starts.
typedef struct {
    int hdr, peak, paper, ui;
    int saturation, hue, warmth, contrast, midtones;
    int map, strength, detail;
} SceneProfile;

SceneProfile scene_profile_read(const char *file);
int scene_needs_color(const SceneProfile *profile);
int scene_is_world(const uint16_t *name, int length);

// The original SDR game remains the fallback when an output is unavailable.
// capture, if supplied, runs on Unity's render thread just before its HUD.
int scene_lighting_start(const char *file, void *(*resolve)(const char *), void (*report)(const char *),
                         void (*capture)(int));
void scene_lighting_tick(void);
int scene_lighting_world(void);
const SceneProfile *scene_lighting_profile(void);
/** The shadow margin on a map enlarged from normal to applied texels wide: as many times larger. For its tests. */
float scene_shadow_margin(float margin, int normal, int applied);

// Four float4 uniforms shared between the GLES and Metal shaders.
typedef struct {
    float nits[4];   // peak, paper, UI, units per SDR white (zero for SDR)
    float wheel[4];  // hue cosine/sine, warmth, saturation
    float tone[4];   // contrast, midtone scale, shadow exponent, is 3D
    float frame[4];  // reciprocal dimensions, camera comparison, linear input
} SceneUniforms;
// captured (frame.z): 0 = no mask, 1 = camera vs final, 2 = camera vs
// pre-upscale composite. In all cases grade the full-resolution image.
SceneUniforms scene_uniforms(const SceneProfile *profile, int world, int width, int height, int captured,
                             int linear, float white, float maximum);
