// Present HDR on an optional SurfaceControl child. Never replace Unity's
// context, window configuration or swap interval. A rejected color space,
// lost layer or failed frame leaves the ordinary SDR swap in place.
#include "scene_output.h"
#include "scene_gles.h"
#include <EGL/eglext.h>
#include <android/data_space.h>
#include <android/hardware_buffer.h>
#include <android/log.h>
#include <android/native_window_jni.h>
#include <dlfcn.h>
#include <pthread.h>
#include <string.h>

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "Bunker", __VA_ARGS__)

// The view publishes one retained window. Do not hold the UI lock while
// connecting an EGL surface, submitting work, or waiting for a buffer.
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct {
    JavaVM *vm;
    jclass owner;
    jmethodID presented;
    ANativeWindow *window;
    int generation;
    float maximum;
} view;

JNIEXPORT void JNICALL Java_org_veritr1x_bunker_SceneOutput_bind(JNIEnv *env, jclass cls, jobject surface,
                                                                 jint generation, jfloat maximum) {
    ANativeWindow *next = surface ? ANativeWindow_fromSurface(env, surface) : NULL;
    pthread_mutex_lock(&lock);
    if (!view.owner && next && (*env)->GetJavaVM(env, &view.vm) == JNI_OK) {
        view.presented = (*env)->GetStaticMethodID(env, cls, "presented", "(IZ)V");
        if (view.presented) view.owner = (*env)->NewGlobalRef(env, cls);
    }
    ANativeWindow *old = view.window;
    view.window = next;
    view.generation = generation;
    view.maximum = maximum >= 100.f && maximum <= 10000.f ? maximum : 4000.f;
    pthread_mutex_unlock(&lock);
    if (old) ANativeWindow_release(old);
}

static struct {
    EGLDisplay display;
    EGLContext game, context;
    EGLSurface surface, camera_surface;
    ANativeWindow *tagged;
    int32_t (*data_space)(ANativeWindow *);
    SceneGL gl;
    int generation, visible, captured;
    float maximum;
} state;

static void visible(int show) {
    if (show == state.visible) return;
    JNIEnv *env = NULL;
    JavaVM *vm = view.vm;
    int attach = (*vm)->GetEnv(vm, (void **)&env, JNI_VERSION_1_6) != JNI_OK;
    if (attach && (*vm)->AttachCurrentThread(vm, &env, NULL) != JNI_OK) return;
    (*env)->CallStaticVoidMethod(env, view.owner, view.presented, state.generation, (jboolean)show);
    if ((*env)->ExceptionCheck(env)) (*env)->ExceptionClear(env);
    else state.visible = show;
    if (attach) (*vm)->DetachCurrentThread(vm);
}

int scene_output_hdr(void) { return state.visible; }

static void retire(void) {
    visible(0);
    if (state.context) eglDestroyContext(state.display, state.context);
    if (state.surface) eglDestroySurface(state.display, state.surface);
    if (state.tagged) ANativeWindow_release(state.tagged);
    state.tagged = NULL;
    state.context = EGL_NO_CONTEXT;
    state.surface = EGL_NO_SURFACE;
}

static int supported(const char *extensions, const char *name) {
    if (!extensions) return 0;
    size_t n = strlen(name);
    for (const char *p = extensions; (p = strstr(p, name)); p += n)
        if ((p == extensions || p[-1] == ' ') && (!p[n] || p[n] == ' ')) return 1;
    return 0;
}

static int open_hdr(ANativeWindow *window) {
    EGLDisplay d = state.display;
    const char *extensions = eglQueryString(d, EGL_EXTENSIONS);
    const int pq = supported(extensions, "EGL_KHR_gl_colorspace") &&
                   supported(extensions, "EGL_EXT_gl_colorspace_bt2020_pq");
    const EGLint attributes[] = {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT_KHR,
                                 EGL_RED_SIZE, 10, EGL_GREEN_SIZE, 10, EGL_BLUE_SIZE, 10, EGL_ALPHA_SIZE, 2,
                                 EGL_NONE};
    EGLConfig configs[64], config = NULL;
    EGLint count = 0;
    if (!eglChooseConfig(d, attributes, configs, 64, &count)) return 0;
    for (int i = 0; i < count; ++i) {
        EGLint bits, samples;
        if (eglGetConfigAttrib(d, configs[i], EGL_BUFFER_SIZE, &bits) && bits == 32 &&
            eglGetConfigAttrib(d, configs[i], EGL_SAMPLES, &samples) && !samples) {
            config = configs[i];
            break;
        }
    }
    if (!config) return 0;
    const EGLint colors[] = {EGL_GL_COLORSPACE_KHR, EGL_GL_COLORSPACE_BT2020_PQ_EXT, EGL_NONE};
    state.surface = eglCreateWindowSurface(d, config, window, pq ? colors : NULL);
    if (!state.surface) return 0;
    if (pq) {
        EGLint space;
        if (!eglQuerySurface(d, state.surface, EGL_GL_COLORSPACE_KHR, &space) ||
            space != EGL_GL_COLORSPACE_BT2020_PQ_EXT) return 0;
    } else {
        // Some drivers expose a 10-bit window but no EGL PQ attribute. Our
        // shader already encodes full-range PQ. Label those buffers through
        // the native producer, then verify the tag survives the actual swap.
        // Resolve API 28 symbols at runtime to keep Android 8 loadable.
        static void *api;
        if (!api) api = dlopen("libnativewindow.so", RTLD_NOW | RTLD_LOCAL);
        if (!api) return 0;
        int32_t (*tag)(ANativeWindow *, int32_t) = dlsym(api, "ANativeWindow_setBuffersDataSpace");
        state.data_space = dlsym(api, "ANativeWindow_getBuffersDataSpace");
        if (!tag || !state.data_space ||
            ANativeWindow_getFormat(window) != AHARDWAREBUFFER_FORMAT_R10G10B10A2_UNORM ||
            tag(window, ADATASPACE_BT2020_PQ) != 0 ||
            state.data_space(window) != ADATASPACE_BT2020_PQ) return 0;
        ANativeWindow_acquire(window);
        state.tagged = window;
    }
    const EGLint context[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    state.context = eglCreateContext(d, config, state.game, context);
    return state.context != EGL_NO_CONTEXT;
}

static void sync_window(void) {
    pthread_mutex_lock(&lock);
    int next = view.generation;
    if (state.generation == next) {
        pthread_mutex_unlock(&lock);
        return;
    }
    ANativeWindow *window = view.owner ? view.window : NULL;
    if (window) ANativeWindow_acquire(window);
    state.maximum = view.maximum;
    pthread_mutex_unlock(&lock);

    retire();
    state.generation = next;
    if (!window) return;
    int ok = open_hdr(window);
    ANativeWindow_release(window);
    if (!ok) {
        retire(); // try again only for a new window or game context
        LOG("HDR10 surface unavailable, using SDR");
    }
}

int scene_output_needed(void) {
    const SceneProfile *p = scene_lighting_profile();
    return p->peak && (p->hdr || scene_needs_color(p));
}

static int begin(EGLDisplay display, EGLSurface surface) {
    EGLContext game = eglGetCurrentContext();
    if (!surface || !game || !display || display != eglGetCurrentDisplay() ||
        surface != eglGetCurrentSurface(EGL_DRAW)) return 0;
    if (game != state.game || display != state.display) {
        retire();
        // The old GL names belong to the old context, never delete them
        // from Unity's replacement (which may already reuse those names).
        state.gl = (SceneGL){0};
        state.display = display;
        state.game = game;
        state.generation = state.captured = 0;
        const char *version = (const char *)glGetString(GL_VERSION);
        if (!version || strncmp(version, "OpenGL ES 3.", 12)) state.gl.failed = 1;
        else if (version[12] < '1') state.gl.no_light = 1; // glGetTexLevelParameteriv requires ES 3.1
    }
    if (state.gl.failed) return 0;
    const SceneProfile *p = scene_lighting_profile();
    if (p->hdr) sync_window();
    return state.context || (scene_lighting_world() && scene_needs_color(p));
}

static int dimensions(EGLDisplay d, EGLSurface s, int *w, int *h) {
    return eglQuerySurface(d, s, EGL_WIDTH, w) && eglQuerySurface(d, s, EGL_HEIGHT, h) && *w > 0 && *h > 0;
}

void scene_output_before_screen(GLuint previous) {
    if (state.context && !state.gl.no_light && scene_lighting_world() && eglGetCurrentContext() == state.game)
        scene_gl_before_screen(&state.gl, previous);
}

void scene_output_capture(GLuint framebuffer, int width, int height) {
    EGLDisplay display = eglGetCurrentDisplay();
    EGLSurface surface = eglGetCurrentSurface(EGL_DRAW);
    state.captured = state.gl.have_light = 0;
    if (!begin(display, surface) || !scene_lighting_world()) return;
    if (!framebuffer && !dimensions(display, surface, &width, &height)) return;
    state.camera_surface = surface;
    if (state.context) {
        scene_gl_lighting(&state.gl, width, height);
        static int reported;
        if (state.gl.have_light && !reported) {
            reported = 1;
            LOG("HDR scene: floating point lighting and grade %dx%d", width, height);
        }
    }
    state.captured = scene_gl_copy(&state.gl.camera, framebuffer, width, height);
}

// Both fences are GPU waits. Unity cannot overwrite the shared textures
// while the child is sampling them and the CPU never reads a frame back.
static GLsync publish(void) {
    GLsync fence = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0);
    if (fence) glFlush();
    else glFinish(); // out of sync objects, preserve correctness
    return fence;
}

static void consume(GLsync fence) {
    if (!fence) return;
    glWaitSync(fence, 0, GL_TIMEOUT_IGNORED);
    glDeleteSync(fence);
}

static int present_hdr(EGLSurface game_surface, int world, int camera, GLuint unscaled) {
    EGLDisplay d = state.display;
    EGLSurface read = eglGetCurrentSurface(EGL_READ), s = state.surface;
    int w, h;
    if (!dimensions(d, s, &w, &h)) return 0;
    GLsync ready = publish();
    if (!eglMakeCurrent(d, s, s, state.context)) {
        if (ready) glDeleteSync(ready);
        return 0;
    }
    consume(ready);
    if (!state.visible) eglSwapInterval(d, 0);
    scene_gl_draw(&state.gl, scene_lighting_profile(), world, camera, unscaled, w, h, state.maximum);
    GLsync done = publish();
    int ok = glGetError() == GL_NO_ERROR && eglSwapBuffers(d, s);
    if (ok && state.tagged) ok = state.data_space(state.tagged) == ADATASPACE_BT2020_PQ;
    if (!eglMakeCurrent(d, game_surface, read, state.game)) {
        // A destroyed game window can race resume. Never issue game GL
        // commands on the child context; Unity handles the failed swap.
        if (done) glDeleteSync(done);
        eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        return 0;
    }
    consume(done);
    if (ok && !state.visible)
        LOG("HDR10 active: %dx%d BT.2020 PQ via %s", w, h, state.tagged ? "ANativeWindow" : "EGL");
    return ok;
}

void scene_output_present(EGLDisplay display, EGLSurface surface, GLuint unscaled) {
    state.gl.grade_name = 0;
    if (!begin(display, surface)) {
        state.captured = 0;
        return;
    }
    int w, h, world = scene_lighting_world();
    int camera = state.captured && state.camera_surface == surface;
    state.captured = 0;
    if (!dimensions(display, surface, &w, &h) || !scene_gl_prepare(&state.gl) ||
        !scene_gl_copy(&state.gl.final, 0, w, h)) {
        retire();
        LOG("Scene color unavailable, using the game image");
        return;
    }
    if (state.context) {
        if (present_hdr(surface, world, camera, unscaled)) {
            visible(1);
            return;
        }
        retire();
        LOG("HDR frame failed, using SDR");
    }
    const SceneProfile *p = scene_lighting_profile();
    if (world && scene_needs_color(p) && eglGetCurrentContext() == state.game)
        scene_gl_draw(&state.gl, p, world, camera, unscaled, w, h, 0.f);
}
