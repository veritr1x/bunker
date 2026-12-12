#pragma once
#include <GLES3/gl3.h>
#include "scene_lighting.h"

// The game's context owns the framebuffers. A shared HDR context only reads
// their color textures and uses the same program after a GL fence.
typedef struct {
    GLuint texture, fbo;
    int width, height;
    GLenum format;
} SceneImage;

typedef struct {
    SceneImage final, camera, grade, light;
    GLuint grade_name, light_name, read_fbo;
    int unit, have_light, no_light;
    GLuint program;
    GLint nits, wheel, tone, frame, image, before, unscaled;
    GLint exposure, graded, linear_light;
    int failed;
} SceneGL;

int scene_gl_copy(SceneImage *image, GLuint source, int width, int height);
void scene_gl_before_screen(SceneGL *gl, GLuint previous);
void scene_gl_lighting(SceneGL *gl, int width, int height);
int scene_gl_prepare(SceneGL *gl);
void scene_gl_draw(const SceneGL *gl, const SceneProfile *profile, int world, int camera, GLuint unscaled,
                   int width, int height, float hdr_maximum);
