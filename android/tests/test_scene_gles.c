// EGL test of the shipping mobile shaders. No display, Unity or game data required.
#include "render/scene_gles.h"
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

static EGLDisplay display;
static EGLContext context;
static EGLSurface surface;
static SceneGL gl;

static void start(int bits) {
    EGLConfig config;
    EGLint n;
    const EGLint attributes[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT_KHR,
        EGL_RED_SIZE, bits, EGL_GREEN_SIZE, bits, EGL_BLUE_SIZE, bits, EGL_ALPHA_SIZE, bits == 10 ? 2 : 8, EGL_NONE};
    assert(eglChooseConfig(display, attributes, &config, 1, &n) && n);
    const EGLint size[] = {EGL_WIDTH, 64, EGL_HEIGHT, 48, EGL_NONE};
    const EGLint version[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    surface = eglCreatePbufferSurface(display, config, size);
    context = eglCreateContext(display, config, context, version);
    assert(surface && context && eglMakeCurrent(display, surface, surface, context));
    GLint r;
    glGetIntegerv(GL_RED_BITS, &r);
    assert(r == bits);
}

static void fill(float r, float g, float b) {
    glClearColor(r, g, b, 1.f);
    glClear(GL_COLOR_BUFFER_BIT);
}

static void sample(int x, int y, float r, float g, float b) {
    GLubyte c[4];
    glReadPixels(x, y, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, c);
    assert(glGetError() == GL_NO_ERROR);
    if (fabsf(c[0] - 255.f*r) > 2 || fabsf(c[1] - 255.f*g) > 2 || fabsf(c[2] - 255.f*b) > 2) {
        fprintf(stderr,"(%d,%d) got %d %d %d, expected %.1f %.1f %.1f\n",
                x,y,c[0],c[1],c[2],255.f*r,255.f*g,255.f*b);
        abort();
    }
}

static float pq(float nits) {
    double v = pow(nits / 10000., .1593017578125);
    return (float)pow((.8359375 + 18.8515625 * v) / (1. + 18.6875 * v), 78.84375);
}

static void gray(int x, int y, float nits) {
    float v = pq(nits);
    sample(x, y, v, v, v);
}

// A miniature LWRP sequence with a lighting texture, post effects,
// optional intervening draw, final blit, then the normal UI.
static GLuint mock_pass(const char *fragment) {
    const char *vertex = "#version 300 es\nvoid main(){gl_Position=vec4(0);}";
    GLuint v = glCreateShader(GL_VERTEX_SHADER), f = glCreateShader(GL_FRAGMENT_SHADER);
    GLuint p = glCreateProgram();
    glShaderSource(v, 1, &vertex, NULL);
    glShaderSource(f, 1, &fragment, NULL);
    glCompileShader(v);
    glCompileShader(f);
    glAttachShader(p, v);
    glAttachShader(p, f);
    glLinkProgram(p);
    GLint ok = 0;
    glGetProgramiv(p, GL_LINK_STATUS, &ok);
    assert(ok);
    glDeleteShader(v);
    glDeleteShader(f);
    return p;
}

static GLuint floating(GLenum format, float clear) {
    GLuint t;
    glGenTextures(1, &t);
    glBindTexture(GL_TEXTURE_2D, t);
    glTexStorage2D(GL_TEXTURE_2D, 1, format, 64, 48);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t, 0);
    assert(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE);
    fill(clear, clear, clear);
    return t;
}

static float lifted(float energy) {
    float room = (900.f / 260.f - 1) * .4f;
    return 260.f * (1.f + room * (1.f - 1.f / sqrtf(1.f + 2.f * energy / room)));
}

static void capture_lighting(GLenum format, int insert_copy) {
    GLuint post = mock_pass("#version 300 es\nprecision highp float;\n"
        "uniform sampler2D _MainTex, _AutoExposureTex; out vec4 c;\n"
        "void main(){c=texture(_MainTex,vec2(0))+texture(_AutoExposureTex,vec2(0));}");
    GLuint copy = mock_pass("#version 300 es\nprecision highp float;\n"
        "uniform sampler2D _MainTex; out vec4 c; void main(){c=texture(_MainTex,vec2(0));}");
    GLuint blit = mock_pass("#version 300 es\nprecision highp float;\n"
        "uniform sampler2D _BlitTex; out vec4 c; void main(){c=texture(_BlitTex,vec2(0));}");
    GLuint fbo;
    glGenFramebuffers(1, &fbo);
    glBindFramebuffer(GL_FRAMEBUFFER, fbo);
    glActiveTexture(GL_TEXTURE0);
    GLuint raw = floating(format, 1.f);
    glEnable(GL_SCISSOR_TEST);
    glScissor(22, 0, 20, 48);
    fill(4.f, 4.f, 4.f);
    glDisable(GL_SCISSOR_TEST);
    GLuint grade = floating(format, 1.f);
    glEnable(GL_SCISSOR_TEST);
    glScissor(43, 0, 21, 48);
    fill(3.f, 3.f, 3.f);
    glScissor(0, 0, 5, 8);
    fill(.25f, .25f, .25f);
    glDisable(GL_SCISSOR_TEST);

    glUseProgram(post);
    int slot = insert_copy ? 2 : 1;
    glUniform1i(glGetUniformLocation(post, "_MainTex"), slot);
    glActiveTexture(GL_TEXTURE0 + slot);
    glBindTexture(GL_TEXTURE_2D, raw);
    glActiveTexture(GL_TEXTURE0);
    if (insert_copy) glUseProgram(copy);
    scene_gl_before_screen(&gl, insert_copy ? post : 0);
    assert(gl.grade_name == grade && gl.light_name == raw);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glUseProgram(blit);
    // Reject a camera whose blit input is different. Do not reuse a
    // previous valid pair after a camera switch, resize or missed event.
    glBindTexture(GL_TEXTURE_2D, raw);
    scene_gl_lighting(&gl, 64, 48);
    assert(!gl.have_light && !gl.grade_name);
    glBindTexture(GL_TEXTURE_2D, grade);
    glUseProgram(insert_copy ? copy : post);
    glBindFramebuffer(GL_FRAMEBUFFER, fbo);
    scene_gl_before_screen(&gl, insert_copy ? post : 0);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, 0);
    glUseProgram(blit);
    glEnable(GL_SCISSOR_TEST);
    glActiveTexture(GL_TEXTURE4);
    scene_gl_lighting(&gl, 64, 48);
    GLint bound;
    glGetIntegerv(GL_ACTIVE_TEXTURE, &bound);
    assert(bound == GL_TEXTURE4 && glIsEnabled(GL_SCISSOR_TEST));
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &bound);
    assert((GLuint)bound == fbo);
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &bound);
    assert(bound == 0 && gl.have_light);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glDisable(GL_SCISSOR_TEST);
    glUseProgram(0);
    glDeleteProgram(post);
    glDeleteProgram(copy);
    glDeleteProgram(blit);
    glDeleteFramebuffers(1, &fbo);
    glDeleteTextures(1, &grade);
    glDeleteTextures(1, &raw);
    assert(glGetError() == GL_NO_ERROR);
}

int main(void) {
    display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (!eglInitialize(display, NULL, NULL)) return 77;
    start(8);
    assert(scene_gl_prepare(&gl));
    SceneProfile p = scene_profile_read(NULL);
    fill(.25f, .50f, .75f);
    assert(scene_gl_copy(&gl.final, 0, 64, 48));
    scene_gl_draw(&gl, &p, 1, 0, 0, 64, 48, 0.f);
    sample(30, 24, .25f, .50f, .75f);

    // Zero saturation in a 3D scene leaves the HUD and other screens alone.
    p.saturation = 0;
    fill(1, 0, 0);
    assert(scene_gl_copy(&gl.camera, 0, 64, 48));
    glEnable(GL_SCISSOR_TEST);
    glScissor(0, 0, 8, 8);
    fill(0, 1, 0);
    glEnable(GL_BLEND);
    glEnable(GL_DEPTH_TEST);
    glColorMask(GL_FALSE, GL_TRUE, GL_FALSE, GL_TRUE);
    glActiveTexture(GL_TEXTURE3);
    glViewport(2, 3, 4, 5);
    GLuint sampler;
    glGenSamplers(1, &sampler);
    glBindSampler(0, sampler);
    assert(scene_gl_copy(&gl.final, 0, 64, 48));
    scene_gl_draw(&gl, &p, 1, 1, 0, 64, 48, 0.f);
    sample(31, 24, .4984f, .4984f, .4984f);
    sample(4, 4, 0, 1, 0);
    GLint a, viewport[4];
    GLboolean mask[4];
    glGetIntegerv(GL_ACTIVE_TEXTURE, &a);
    assert(a == GL_TEXTURE3);
    glActiveTexture(GL_TEXTURE0);
    glGetIntegerv(GL_SAMPLER_BINDING, &a);
    assert((GLuint)a == sampler);
    glGetIntegerv(GL_VIEWPORT, viewport);
    glGetBooleanv(GL_COLOR_WRITEMASK, mask);
    assert(viewport[0] == 2 && viewport[1] == 3 && viewport[2] == 4 && viewport[3] == 5);
    assert(!mask[0] && mask[1] && !mask[2] && mask[3]);
    assert(glIsEnabled(GL_SCISSOR_TEST) && glIsEnabled(GL_BLEND) && glIsEnabled(GL_DEPTH_TEST));
    scene_gl_draw(&gl, &p, 0, 0, 0, 64, 48, 0.f);
    sample(31, 24, 1, 0, 0);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glDisable(GL_BLEND);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_SCISSOR_TEST);

    // Simulate sharpening (red to blue in the final image). This difference
    // should still be graded. Only the green HUD was absent before the UI.
    SceneImage unscaled = gl.final;
    gl.final = (SceneImage){0};
    fill(0, 0, 1);
    glEnable(GL_SCISSOR_TEST);
    glScissor(0, 0, 8, 8);
    fill(0, 1, 0);
    glDisable(GL_SCISSOR_TEST);
    assert(scene_gl_copy(&gl.final, 0, 64, 48));
    glBindSampler(2, sampler);
    scene_gl_draw(&gl, &p, 1, 1, unscaled.texture, 64, 48, 0.f);
    sample(31, 24, .298f, .298f, .298f);
    sample(4, 4, 0, 1, 0);
    glActiveTexture(GL_TEXTURE2);
    glGetIntegerv(GL_SAMPLER_BINDING, &a);
    assert((GLuint)a == sampler);
    glActiveTexture(GL_TEXTURE0);
    glDeleteTextures(1, &gl.final.texture);
    glDeleteFramebuffers(1, &gl.final.fbo);
    gl.final = unscaled;

    p.saturation = 100;
    // Rotating a fully saturated red beyond the gamut must scale the
    // chroma vector rather than clip a negative channel and change luma.
    for (int deg = -180; deg <= 180; deg += 30) {
        p.hue = deg;
        scene_gl_draw(&gl, &p, 1, 0, 0, 64, 48, 0.f);
        GLubyte c[4];
        glReadPixels(31, 24, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, c);
        float y = 0.f;
        const float weights[] = {.2126f, .7152f, .0722f};
        for (int k = 0; k < 3; ++k) {
            float v = c[k] / 255.f;
            y += weights[k] * (v < .04045f ? v / 12.92f : powf((v + .055f) / 1.055f, 2.4f));
        }
        assert(fabsf(y - .2126f) < .005f);
    }
    p.hue = 0;
    p.detail = 100;
    fill(.10f, .10f, .10f);
    assert(scene_gl_copy(&gl.final, 0, 64, 48));
    scene_gl_draw(&gl, &p, 1, 0, 0, 64, 48, 0.f);
    sample(12, 14, .155f, .155f, .155f);

    // Single specular, flat white wall, black gap and white UI. The PQ
    // conversion uses a second 10-bit context that shares both textures.
    p.peak = 900;
    p.paper = 260;
    p.ui = 210;
    p.detail = 25;
    fill(0, 0, 0);
    glEnable(GL_SCISSOR_TEST);
    glScissor(0, 0, 24, 48);
    fill(1, 1, 1);
    glScissor(39, 23, 3, 3);
    fill(1, 1, 1);
    assert(scene_gl_copy(&gl.camera, 0, 64, 48));
    glScissor(0, 0, 64, 5);
    fill(1, 1, 1);
    glDisable(GL_SCISSOR_TEST);
    assert(scene_gl_copy(&gl.final, 0, 64, 48));
    GLsync fence = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0);
    glFlush();
    EGLContext first = context;
    EGLSurface original = surface;
    start(10);
    glWaitSync(fence, 0, GL_TIMEOUT_IGNORED);
    glDeleteSync(fence);
    scene_gl_draw(&gl, &p, 1, 1, 0, 64, 48, 1000.f);
    gray(12, 24, 260);
    gray(40, 24, 900);
    gray(36, 2, 210);
    gray(32, 24, 0);
    scene_gl_draw(&gl, &p, 1, 1, 0, 64, 48, 450.f);
    gray(40, 24, 450);
    scene_gl_draw(&gl, &p, 0, 0, 0, 64, 48, 1000.f);
    gray(40, 24, 210);
    assert(eglMakeCurrent(display, original, original, first));
    // Three identical SDR whites carry different linear highlights.
    // Test both a common mobile layout and a half-float renderer.
    for (int copy = 0; copy < 2; ++copy) {
        fill(1, 1, 1);
        glEnable(GL_SCISSOR_TEST);
        glScissor(0, 40, 8, 8);
        fill(0, 0, 0);
        glDisable(GL_SCISSOR_TEST);
        assert(scene_gl_copy(&gl.camera, 0, 64, 48));
        fill(1, 1, 1);
        assert(scene_gl_copy(&gl.final, 0, 64, 48));
        capture_lighting(copy ? GL_RGBA16F : GL_R11F_G11F_B10F, copy);
        GLsync ready = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0);
        glFlush();
        assert(eglMakeCurrent(display, surface, surface, context));
        glWaitSync(ready, 0, GL_TIMEOUT_IGNORED);
        glDeleteSync(ready);
        scene_gl_draw(&gl, &p, 1, 1, 0, 64, 48, 900.f);
        gray(10, 25, 260);                             // flat white
        gray(32, 25, lifted(.4f * 3.f / 1.12f));       // compressed by the grade
        gray(55, 25, lifted(2.f));                     // clipped by the SDR blit
        gray(3, 44, 210);                              // white text
        gray(3, 4, 260);                               // grade disagrees with the frame
        assert(eglMakeCurrent(display, original, original, first));
        scene_gl_lighting(&gl, 64, 48);
        assert(!gl.have_light);
    }
    assert(scene_gl_copy(&gl.final, 0, 32, 24));
    assert(gl.final.width == 32 && gl.final.height == 24);
    assert(glGetError() == GL_NO_ERROR);
    eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(display, context);
    eglDestroyContext(display, first);
    eglDestroySurface(display, surface);
    eglDestroySurface(display, original);
    eglTerminate(display);
    puts("GLES SDR, HUD, floating lighting, 10-bit PQ, peak clamp, shared context and resize passed");
    return 0;
}
