// The original image stays on the GPU. This pass works on the game surface
// in SDR, and a separate RGB10_A2 BT.2020/PQ surface in HDR.
#include "scene_gles.h"
#include <GLES3/gl31.h>
#include "scene_grade.h"
#include <stdio.h>

static const char vertex[] =
    "#version 300 es\n"
    "out highp vec2 coord;\n"
    "void main() {\n"
    "    coord = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);\n"
    "    gl_Position = vec4(coord * 2.0 - 1.0, 0.0, 1.0);\n"
    "}\n";

static const char prefix[] =
    "#version 300 es\n"
    "precision highp float;\n"
    "in highp vec2 coord;\n"
    "out vec4 color;\n"
    "uniform highp sampler2D image, before, unscaled, graded, linearLight;\n"
    "uniform bool exposure;\n"
    "uniform vec4 nits, wheel, tone, frame;\n";

static const char fragment[] =
    "void main() {\n"
    "    vec3 rgb = texture(image, coord).rgb;\n"
    // Both sides of the UI comparison must have the same filtering.
    // FSR and SGSR can otherwise mark every sharpened edge as interface.
    "    vec3 composite = frame.z > 1.5 ? texture(unscaled, coord).rgb : rgb;\n"
    "    vec3 delta = frame.z > 0.5 ? composite - texture(before, coord).rgb : vec3(0.0);\n"
    "    vec3 nearby = rgb;\n"
    "    if (nits.w > 0.0 && tone.w > 0.5) {\n"
    "        vec2 dx = vec2(8.0 * frame.x, 0.0), dy = vec2(0.0, 8.0 * frame.y);\n"
    "        nearby = (texture(image, coord + dx).rgb + texture(image, coord - dx).rgb\n"
    "                + texture(image, coord + dy).rgb + texture(image, coord - dy).rgb) * 0.25;\n"
    "    }\n"
    "    vec4 light = vec4(0.0, 0.0, 0.0, -1.0);\n"
    "    if (exposure) light = vec4(texture(graded, coord).rgb, largest(texture(linearLight, coord).rgb));\n"
    "    vec3 c = sceneGrade(rgb, delta, nearby, light, nits, wheel, tone, frame);\n"
    "    if (nits.w > 0.0) {\n"
    "        vec3 wide = mat3(.627404,.069097,.016391, .329283,.919540,.088013,\n"
    "                         .043313,.011363,.895596) * c;\n"
    "        vec3 l = pow(clamp(wide/10000., 0., 1.), vec3(2610./16384.));\n"
    "        c = pow((3424./4096.+(2413./128.)*l)/(1.+(2392./128.)*l), vec3(2523./32.));\n"
    "    } else if (frame.w < 0.5) c = encodeRGB(c);\n"
    "    color = vec4(c, 1.0);\n"
    "}\n";

static GLuint compile(GLenum kind, int count, const char *const *source) {
    GLuint shader = glCreateShader(kind);
    if (!shader) return 0;
    glShaderSource(shader, count, source, NULL);
    glCompileShader(shader);
    GLint ok = 0;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
    if (ok) return shader;
    char message[512] = {0};
    glGetShaderInfoLog(shader, sizeof message, NULL, message);
    fprintf(stderr, "Scene color shader: %s\n", message);
    glDeleteShader(shader);
    return 0;
}

int scene_gl_prepare(SceneGL *g) {
    if (g->failed) return 0;
    if (g->program) return 1;
    const char *vs[] = {vertex}, *fs[] = {prefix, kSceneGrade, fragment};
    GLuint v = compile(GL_VERTEX_SHADER, 1, vs), f = compile(GL_FRAGMENT_SHADER, 3, fs);
    GLint ok = 0;
    GLuint p = glCreateProgram();
    if (v && f && p) {
        glAttachShader(p, v);
        glAttachShader(p, f);
        glLinkProgram(p);
        glGetProgramiv(p, GL_LINK_STATUS, &ok);
    }
    glDeleteShader(v);
    glDeleteShader(f);
    if (!ok) {
        glDeleteProgram(p);
        g->failed = 1;
        return 0;
    }
    g->program = p;
    g->image = glGetUniformLocation(p, "image");
    g->before = glGetUniformLocation(p, "before");
    g->unscaled = glGetUniformLocation(p, "unscaled");
    g->exposure = glGetUniformLocation(p, "exposure");
    g->graded = glGetUniformLocation(p, "graded");
    g->linear_light = glGetUniformLocation(p, "linearLight");
    g->nits = glGetUniformLocation(p, "nits");
    g->wheel = glGetUniformLocation(p, "wheel");
    g->tone = glGetUniformLocation(p, "tone");
    g->frame = glGetUniformLocation(p, "frame");
    return 1;
}

static int storage(SceneImage *image, int w, int h, GLenum format) {
    if (image->texture && image->width == w && image->height == h && image->format == format) return 1;
    GLint texture;
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture);
    if (!image->fbo) glGenFramebuffers(1, &image->fbo);
    if (!image->fbo) return 0;
    glDeleteTextures(1, &image->texture);
    glGenTextures(1, &image->texture);
    if (!image->texture) return 0;
    glBindTexture(GL_TEXTURE_2D, image->texture);
    glTexStorage2D(GL_TEXTURE_2D, 1, format, w, h);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glBindTexture(GL_TEXTURE_2D, (GLuint)texture);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, image->fbo);
    glFramebufferTexture2D(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, image->texture, 0);
    if (glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
        glDeleteTextures(1, &image->texture);
        image->texture = 0;
        return 0;
    }
    image->width = w;
    image->height = h;
    image->format = format;
    return 1;
}

// The camera and the HUD share the final drawable. Before Unity binds it,
// remember the exact texture attached to the grading pass and its lighting
// input. Mobile LWRP can issue an extra copy with the same output attached.
// Resolve the sampler by name. Its unit changes with shader keywords.
static GLuint texture_at(GLint unit) {
    GLint active, name;
    glGetIntegerv(GL_ACTIVE_TEXTURE, &active);
    glActiveTexture(GL_TEXTURE0 + unit);
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &name);
    glActiveTexture((GLenum)active);
    return (GLuint)name;
}

static GLint sampler_unit(GLuint program, const char *name) {
    GLint location = glGetUniformLocation(program, name), unit = -1;
    if (location >= 0) glGetUniformiv(program, location, &unit);
    return unit;
}

void scene_gl_before_screen(SceneGL *g, GLuint previous) {
    g->grade_name = 0;
    if (g->no_light) return;
    GLint fb, program, type, output;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &fb);
    glGetIntegerv(GL_CURRENT_PROGRAM, &program);
    if (!fb || !program) return;
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                          GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE, &type);
    if (type != GL_TEXTURE) return;
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                          GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME, &output);
    if (glGetUniformLocation(program, "_AutoExposureTex") < 0) {
        GLint copy = sampler_unit(program, "_MainTex");
        if (copy < 0 || texture_at(copy) != (GLuint)output || !previous || !glIsProgram(previous) ||
            glGetUniformLocation(previous, "_AutoExposureTex") < 0) return;
        program = (GLint)previous;
    }
    GLint unit = sampler_unit(program, "_MainTex");
    if (unit < 0) return;
    GLuint source = texture_at(unit);
    if (!source || source == (GLuint)output) return;
    g->grade_name = (GLuint)output;
    g->light_name = source;
    g->unit = unit;
}

static GLenum float_format(GLuint texture, int w, int h) {
    GLint binding, width, height, format;
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &binding);
    glBindTexture(GL_TEXTURE_2D, texture);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_WIDTH, &width);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_HEIGHT, &height);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_INTERNAL_FORMAT, &format);
    glBindTexture(GL_TEXTURE_2D, (GLuint)binding);
    if (width != w || height != h) return 0;
    return format == GL_R11F_G11F_B10F || format == GL_RGBA16F ? (GLenum)format : 0;
}

// Copy on the game GPU before Unity returns the targets to its pool. Only
// the private snapshots cross to the HDR context. No CPU reads or fence
// waits in addition to the ones already used for the final image.
static int copy_float(SceneImage *image, GLuint source, int w, int h, GLenum format) {
    if (!storage(image, w, h, format)) return 0;
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, image->fbo);
    glFramebufferTexture2D(GL_READ_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, source, 0);
    if (glCheckFramebufferStatus(GL_READ_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) return 0;
    glBlitFramebuffer(0, 0, w, h, 0, 0, w, h, GL_COLOR_BUFFER_BIT, GL_NEAREST);
    return 1;
}

void scene_gl_lighting(SceneGL *g, int w, int h) {
    GLuint grade = g->grade_name;
    g->grade_name = g->have_light = 0;
    if (!grade || w < 1 || h < 1) return;
    GLint program;
    glGetIntegerv(GL_CURRENT_PROGRAM, &program);
    if (!program) return;
    GLint unit = sampler_unit(program, "_BlitTex");
    if (unit < 0 || texture_at(unit) != grade || texture_at(g->unit) != g->light_name) return;
    GLenum fg = float_format(grade, w, h), fl = float_format(g->light_name, w, h);
    if (!fg || !fl) return;
    GLint read, draw;
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &read);
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &draw);
    GLboolean scissor = glIsEnabled(GL_SCISSOR_TEST);
    if (scissor) glDisable(GL_SCISSOR_TEST);
    if (!g->read_fbo) glGenFramebuffers(1, &g->read_fbo);
    if (g->read_fbo) {
        glBindFramebuffer(GL_READ_FRAMEBUFFER, g->read_fbo);
        g->have_light = copy_float(&g->grade, grade, w, h, fg) && copy_float(&g->light, g->light_name, w, h, fl);
        glFramebufferTexture2D(GL_READ_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, 0, 0);
    }
    if (!g->have_light) g->no_light = 1;
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, (GLuint)draw);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, (GLuint)read);
    if (scissor) glEnable(GL_SCISSOR_TEST);
}

int scene_gl_copy(SceneImage *image, GLuint source, int w, int h) {
    if (w <= 0 || h <= 0) return 0;
    GLint read, draw, buffer, encoding = GL_LINEAR;
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &read);
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &draw);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, source);
    GLenum attachment = source ? GL_COLOR_ATTACHMENT0 : GL_BACK;
    glGetIntegerv(GL_READ_BUFFER, &buffer);
    glGetFramebufferAttachmentParameteriv(GL_READ_FRAMEBUFFER, attachment,
                                          GL_FRAMEBUFFER_ATTACHMENT_COLOR_ENCODING, &encoding);
    int ok = storage(image, w, h, encoding == GL_SRGB ? GL_SRGB8_ALPHA8 : GL_RGBA8);
    if (ok) {
        GLboolean scissor = glIsEnabled(GL_SCISSOR_TEST);
        if (scissor) glDisable(GL_SCISSOR_TEST);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, image->fbo);
        if ((GLenum)buffer != attachment) glReadBuffer(attachment);
        glBlitFramebuffer(0, 0, w, h, 0, 0, w, h, GL_COLOR_BUFFER_BIT, GL_NEAREST);
        if ((GLenum)buffer != attachment) glReadBuffer((GLenum)buffer);
        if (scissor) glEnable(GL_SCISSOR_TEST);
    }
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, (GLuint)draw);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, (GLuint)read);
    return ok;
}

void scene_gl_draw(const SceneGL *g, const SceneProfile *profile, int world, int camera, GLuint unscaled,
                   int width, int height, float hdr_maximum) {
    // Leave GL exactly as the game expects it, including the samplers in
    // the texture units used here and the real default draw buffer.
    static const GLenum tests[] = {GL_DEPTH_TEST, GL_STENCIL_TEST, GL_CULL_FACE, GL_BLEND, GL_SCISSOR_TEST,
                                   GL_RASTERIZER_DISCARD, GL_SAMPLE_ALPHA_TO_COVERAGE, GL_SAMPLE_COVERAGE};
    GLboolean enabled[sizeof tests / sizeof *tests], mask[4];
    GLint draw, buffer, program, vao, viewport[4], active, textures[5], samplers[5];
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &draw);
    glGetIntegerv(GL_CURRENT_PROGRAM, &program);
    glGetIntegerv(GL_VERTEX_ARRAY_BINDING, &vao);
    glGetIntegerv(GL_VIEWPORT, viewport);
    glGetIntegerv(GL_ACTIVE_TEXTURE, &active);
    glGetBooleanv(GL_COLOR_WRITEMASK, mask);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, 0);
    glGetIntegerv(GL_DRAW_BUFFER0, &buffer);
    GLenum back = GL_BACK;
    if (buffer != GL_BACK) glDrawBuffers(1, &back);
    for (size_t i = 0; i < sizeof tests / sizeof *tests; ++i) {
        enabled[i] = glIsEnabled(tests[i]);
        if (enabled[i]) glDisable(tests[i]);
    }
    if (!unscaled && (g->camera.format != g->final.format || g->camera.width != g->final.width ||
                      g->camera.height != g->final.height)) camera = 0;
    int exposure = hdr_maximum > 0 && camera && world && g->have_light;
    int count = exposure ? 5 : 3;
    const GLuint sources[] = {g->final.texture, camera ? g->camera.texture : g->final.texture,
                              camera && unscaled ? unscaled : g->final.texture, g->grade.texture, g->light.texture};
    for (int i = 0; i < count; ++i) {
        glActiveTexture(GL_TEXTURE0 + i);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &textures[i]);
        glGetIntegerv(GL_SAMPLER_BINDING, &samplers[i]);
        glBindTexture(GL_TEXTURE_2D, sources[i]);
        glBindSampler(i, 0);
    }
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glViewport(0, 0, width, height);
    glBindVertexArray(0);
    glUseProgram(g->program);
    SceneUniforms u = scene_uniforms(profile, world, g->final.width, g->final.height,
                                     camera && unscaled ? 2 : camera,
                                     g->final.format == GL_SRGB8_ALPHA8, hdr_maximum > 0.f ? 1.f : 0.f, hdr_maximum);
    glUniform4fv(g->nits, 1, u.nits);
    glUniform4fv(g->wheel, 1, u.wheel);
    glUniform4fv(g->tone, 1, u.tone);
    glUniform4fv(g->frame, 1, u.frame);
    glUniform1i(g->image, 0);
    glUniform1i(g->before, 1);
    glUniform1i(g->unscaled, 2);
    glUniform1i(g->exposure, exposure);
    glUniform1i(g->graded, exposure ? 3 : 0);
    glUniform1i(g->linear_light, exposure ? 4 : 0);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    glUseProgram((GLuint)program);
    glBindVertexArray((GLuint)vao);
    for (int i = 0; i < count; ++i) {
        glActiveTexture(GL_TEXTURE0 + i);
        glBindTexture(GL_TEXTURE_2D, (GLuint)textures[i]);
        glBindSampler(i, (GLuint)samplers[i]);
    }
    glActiveTexture((GLenum)active);
    for (size_t i = 0; i < sizeof tests / sizeof *tests; ++i)
        if (enabled[i]) glEnable(tests[i]);
    glColorMask(mask[0], mask[1], mask[2], mask[3]);
    glViewport(viewport[0], viewport[1], viewport[2], viewport[3]);
    if (buffer != GL_BACK) {
        GLenum previous = (GLenum)buffer;
        glDrawBuffers(1, &previous);
    }
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, (GLuint)draw);
}
