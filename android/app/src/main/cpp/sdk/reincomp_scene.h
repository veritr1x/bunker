#ifndef REINCOMP_SCENE_H
#define REINCOMP_SCENE_H
#include <stdint.h>

/* Optional desktop player extension to reincomp_mod.h. Resolve the registration
   function from GameAssembly.dll or GameAssembly.so during reincomp_init. Like the native mod,
   registrations live until process exit. All callbacks run on Unity's thread. */
#define REINCOMP_SCENE_REGISTER "ReincompRegisterSceneV1"
typedef void *(*ReincompResolve)(const char *name);
typedef struct {
    ReincompResolve api;    /* il2cpp_* player exports */
    ReincompResolve engine; /* Unity internal calls by full name */
    void (*log)(const char *message);
} ReincompSceneHost;

typedef struct {
    int32_t width, height;
    float x, y, dt;         /* bottom-left pixels, unscaled seconds */
    uint8_t back, up, down, choose, press, left, right, slow, release;
    uint8_t gamepad, inactive; /* controller activity, window not receiving input */
    int8_t vertical;         /* held direction: -1 down, 0 neutral, 1 up */
} ReincompSceneInput;

typedef struct {
    /* Return nonzero only while handling this input. Left/right and slow
       are held, all other buttons are edges. No Unity work in this callback. */
    int (*input)(const ReincompSceneInput *);
    /* Runs after input. Use the scene resolver here, not the guest call API. */
    void (*frame)(const ReincompSceneHost *);
} ReincompScene;
typedef int (*ReincompRegisterScene)(const ReincompScene *);
#endif
