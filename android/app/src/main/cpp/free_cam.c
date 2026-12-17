// Free camera, for Android, iOS and the desktop players (which build this file too): the player flies the
// scene's camera in the 3D Viewer and the story's 3D scenes.
//
// The game's scene cameras are driven by Cinemachine: each frame CinemachineBrain.LateUpdate works out where the
// camera belongs and writes its Transform and field of view. That Unity message is taken over through its
// MethodInfo.methodPointer, as battle_mods.c does with the battle HUD's Update. The game's own method runs first;
// while the free camera is on, the brain's output camera is then given the free pose instead, so the frame is
// drawn from it. TURN puts the brain's transform back before movement is read on the next frame, since
// the game uses it as a reference for the stick. No game code is changed (iOS cannot write code pages).
// The desktop players run the game's code translated and see every managed call, so they do not hook: they call
// free_cam_prepare once IL2CPP is up and free_cam_late after each CinemachineBrain.LateUpdate.
//
// - Which camera: the brain whose OutputCamera is Camera.main (or, with no main camera, a perspective one).
// - The pose starts from where the camera is when the free camera is switched on (free_cam_pose.c).
// - Everything goes through the engine's managed methods (Transform, Camera, Time) with il2cpp_runtime_invoke,
//   which is the same call on every platform.
// - On the phones the camera is also flown by touch (free_cam_touch): a finger on the left half of the screen
//   moves, one on the right half looks (free_cam_pose.c). The game's own field gestures are switched off
//   meanwhile (TouchGestureDetector.SetEnableTouch), so the character stays where it is; the game's buttons
//   still take taps.
// - Allowed only while free_cam.conf beside the saves says enabled=on (Pod Programs > Mods); the file is read
//   again when the player asks for the camera and about once a second while it is on.
// - AUTOMATA puts NieR:Automata's third-person camera on the character (free_cam_automata.h): the right stick
//   turns it, it swings behind a run on its own, R3 recenters it, and it keeps out of walls with the engine's own
//   sphere casts. Unlike TURN, the scene camera keeps this pose, so the game reads the stick relative to it and the
//   character runs where the camera looks, as in Automata.
// If anything is missing the game runs as it was; an exception from the engine switches the free camera off.
#include "free_cam.h"
#include "free_cam_automata.h"
#ifdef BUNKER_REAL_TIME
#include "real_time.h"
#endif
#include "free_cam_ui.h"

#ifdef __ANDROID__
#include <jni.h>
#endif
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <math.h>
#include <string.h>
#include <unistd.h>

typedef struct { void *pointer; } Method;  // Il2Cpp MethodInfo starts with its code pointer.

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    Method *(*class_get_methods)(void *klass, void **iter);
    const char *(*method_get_name)(Method *method);
    uint32_t (*method_get_param_count)(Method *method);
    Method *(*class_get_method_from_name)(void *klass, const char *name, int args);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
    void *(*thread_attach)(void *domain);
    void *(*get_corlib)(void);
    // Optional, for flying by touch and attaching to a character.
    void *(*class_get_field_from_name)(void *klass, const char *name);
    size_t (*field_get_offset)(void *field);
    void *(*class_get_type)(void *klass);
    void *(*type_get_object)(void *type);
    void (*field_static_get_value)(void *field, void *value);
    void (*field_get_value)(void *object, void *field, void *value);
    uint32_t (*gchandle_new_weakref)(void *object, int track_resurrection);
    void *(*gchandle_get_target)(uint32_t handle);
    void (*gchandle_free)(uint32_t handle);
} il2cpp;

static struct {
    Method *late_update, *output_camera;                      // CinemachineBrain
    Method *main_camera, *fov, *set_fov, *orthographic;       // Camera
    Method *transform;                                        // Component
    Method *position, *set_position, *rotation, *set_rotation;  // Transform
    Method *delta;                                            // Time.unscaledDeltaTime
} game;

// A shot belongs to one model and one scene camera. Neither should be kept
// alive by the camera, or replaced silently when the scene changes.
static struct {
    Method *state, *controller, *accessor, *model;
    Method *find, *game_object, *active;
    void *viewer, *viewer_actor;
    uint32_t root_handle, camera_handle;
    FreeCamAttachment attachment;
    FreeCamTurn turn;
    float scene_position[3], scene_rotation[4];
    int restore;
} follow;

// Flying by touch.
static struct {
    Method *count, *get;         // Input.touchCount, Input.GetTouch(int)
    Method *width, *height;      // Screen
    Method *set_enable;          // Dark.Kernel.HumanInterfaceDevice.SetEnableGlobalTouch(bool)
    void *detector;              // its static field _globalTouchGestureDetector: the field's gestures
    size_t enabled;              // TouchGestureDetector._isEnableTouch
} touch;
static int by_touch;        // the host asked for it (free_cam_touch)
static int touch_state;     // 0 not looked up yet, 1 ready, -1 missing
static FreeCamTouch fingers;
static int quiet;           // the game's field gestures were switched off here, for the camera

static void (*report)(const char *message);
static void (*late_original)(void *self, Method *method);
static void (*update_original)(void *self, Method *method);
static char settings_path[1024];
static FreeCamSettings settings;
static int ready;       // the engine's methods are found
static FreeCamMode mode;  // written on Unity's thread, read also by the controller
static int placed;      // the pose is taken from the camera since it was switched on
static int refused;     // the engine threw: off until asked again
static int frames;      // since the setting was last read
static FreeCamPose pose;
// The input and the switch may come from another thread than Unity's (Android's interface thread reads the
// controller and the touches), so both are handed over here and used on Unity's thread in tick.
static FreeCamInput pending;
static volatile char pending_lock;
static volatile int toggles;  // presses of the switch not yet acted on
static FreeCamMode requested;

// AUTOMATA (free_cam_automata.h). Its input comes from any thread, under pending_lock.
static struct {
    Method *sphere_cast;  // Physics.SphereCast(Vector3, float, Vector3, out RaycastHit, float, int, QueryTriggerInteraction)
    int looked;           // 0 not yet, 1 found, -1 missing: the camera then follows with no collision
    AcParams params;
    AcState state;
    float left[2], right[2];  // held sticks
    float look[2];            // degrees not yet used
    int recenter;             // presses not yet used
    int want;                 // free_cam_request_automata: 1 on, -1 off, 0 nothing asked
} automata;

static void lock_pending(void) { while (__atomic_test_and_set(&pending_lock, __ATOMIC_ACQUIRE)) {} }
static void unlock_pending(void) { __atomic_clear(&pending_lock, __ATOMIC_RELEASE); }

static void say(const char *message) {
    if (report) report(message);
}

static void release_touch(void);

FreeCamMode free_cam_mode(void) { return __atomic_load_n(&mode, __ATOMIC_ACQUIRE); }
int free_cam_active(void) { return free_cam_mode() == FREE_CAM_FLY; }

static void change_mode(FreeCamMode next) {
    follow.restore = 0;
    if (next == FREE_CAM_OFF || next == FREE_CAM_FLY) {
        if (follow.root_handle) il2cpp.gchandle_free(follow.root_handle);
        if (follow.camera_handle) il2cpp.gchandle_free(follow.camera_handle);
        follow.root_handle = follow.camera_handle = 0;
    }
    if (next != FREE_CAM_FLY) release_touch();
    free_cam_touch_reset(&fingers);
    lock_pending();
    memset(&pending, 0, sizeof pending);
    memset(automata.left, 0, sizeof automata.left);
    memset(automata.right, 0, sizeof automata.right);
    memset(automata.look, 0, sizeof automata.look);
    automata.recenter = 0;
    unlock_pending();
    __atomic_store_n(&requested, FREE_CAM_OFF, __ATOMIC_RELEASE);
    __atomic_store_n(&mode, next, __ATOMIC_RELEASE);
}

static void *find_class(const char *ns, const char *name) {
    size_t count = 0;
    void **assemblies = il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
    for (size_t i = 0; i < count; i++) {
        void *klass = il2cpp.class_from_name(il2cpp.assembly_get_image(assemblies[i]), ns, name);
        if (klass) return klass;
    }
    return NULL;
}

static int missing;  // what look_up could not find, for one log line

static Method *method(void *klass, const char *name, int args) {
    Method *m = klass ? il2cpp.class_get_method_from_name(klass, name, args) : NULL;
    if (!m && !missing) {
        char line[200];
        snprintf(line, sizeof line, "Free camera: missing method %s/%d; no free camera", name, args);
        say(line);
        missing = 1;
    }
    return m;
}

/** An instance method by name and parameter count, as Unity calls messages (class_get_method_from_name may give a base's). */
static Method *own_method(void *klass, const char *name, int args) {
    void *iter = NULL;
    Method *m;
    while (klass && (m = il2cpp.class_get_methods(klass, &iter)))
        if (!strcmp(il2cpp.method_get_name(m), name) && (int)il2cpp.method_get_param_count(m) == args) return m;
    return NULL;
}

static int look_up(void) {
    void *brain = find_class("Cinemachine", "CinemachineBrain");
    void *camera = find_class("UnityEngine", "Camera"), *component = find_class("UnityEngine", "Component");
    void *transform = find_class("UnityEngine", "Transform"), *time = find_class("UnityEngine", "Time");
    if (!brain || !camera || !component || !transform || !time) {
        char line[200];
        snprintf(line, sizeof line, "Free camera: missing classes (brain %d camera %d component %d transform %d time %d); no free camera",
                 !!brain, !!camera, !!component, !!transform, !!time);
        say(line);
        return -1;
    }
    game.late_update = own_method(brain, "LateUpdate", 0);
    if (!game.late_update) { say("Free camera: missing CinemachineBrain.LateUpdate; no free camera"); return -1; }
    game.output_camera = method(brain, "get_OutputCamera", 0);
    game.main_camera = method(camera, "get_main", 0);
    game.fov = method(camera, "get_fieldOfView", 0);
    game.set_fov = method(camera, "set_fieldOfView", 1);
    game.orthographic = method(camera, "get_orthographic", 0);
    game.transform = method(component, "get_transform", 0);
    game.position = method(transform, "get_position", 0);
    game.set_position = method(transform, "set_position", 1);
    game.rotation = method(transform, "get_rotation", 0);
    game.set_rotation = method(transform, "set_rotation", 1);
    game.delta = method(time, "get_unscaledDeltaTime", 0);
    if (missing) return -1;
    ready = 1;
    free_cam_ui_ready();
    return 0;
}

// --- The live camera ---------------------------------------------------------

static void *call(Method *m, void *object, void **args) {
    void *exception = NULL;
    void *result = il2cpp.runtime_invoke(m, object, args, &exception);
    if (exception) {
        if (!refused) {
            char line[200];
            snprintf(line, sizeof line, "Free camera: the game refused %s; the free camera is off", il2cpp.method_get_name(m));
            say(line);
        }
        refused = 1;
        change_mode(FREE_CAM_OFF);
        return NULL;
    }
    return result;
}

/** A boxed value's bytes (the object header is two pointers). */
static void *unboxed(void *boxed) { return (uint8_t *)boxed + 16; }
/** A Unity object Unity has not destroyed (m_CachedPtr is cleared then). */
static int alive(void *object) { return object && *(void **)((uint8_t *)object + 16); }

static void read_settings(void) {
    frames = 0;
    free_cam_load(settings_path, &settings);
    if (!settings.enabled && free_cam_mode() != FREE_CAM_OFF) {
        change_mode(FREE_CAM_OFF);
        say("Free camera: switched off in the settings");
    }
}

// --- Flying by touch ---------------------------------------------------------

static void look_up_touch(void) {
    touch_state = -1;
    if (!il2cpp.class_get_field_from_name || !il2cpp.field_get_offset || !il2cpp.field_static_get_value) return;
    void *input = find_class("UnityEngine", "Input"), *screen = find_class("UnityEngine", "Screen");
    void *device = find_class("Dark.Kernel", "HumanInterfaceDevice");
    void *detector = find_class("Adam.Framework.FrontEnd.UserInterface", "TouchGestureDetector");
    void *field = detector ? il2cpp.class_get_field_from_name(detector, "_isEnableTouch") : NULL;
    touch.detector = device ? il2cpp.class_get_field_from_name(device, "_globalTouchGestureDetector") : NULL;
    if (!input || !screen || !field || !touch.detector) { say("Free camera: no flying by touch (a class is missing)"); return; }
    touch.enabled = il2cpp.field_get_offset(field);
    touch.count = il2cpp.class_get_method_from_name(input, "get_touchCount", 0);
    touch.get = il2cpp.class_get_method_from_name(input, "GetTouch", 1);
    touch.width = il2cpp.class_get_method_from_name(screen, "get_width", 0);
    touch.height = il2cpp.class_get_method_from_name(screen, "get_height", 0);
    touch.set_enable = il2cpp.class_get_method_from_name(device, "SetEnableGlobalTouch", 1);
    if (!touch.count || !touch.get || !touch.width || !touch.height || !touch.set_enable) {
        say("Free camera: no flying by touch (a method is missing)");
        return;
    }
    free_cam_touch_reset(&fingers);
    touch_state = 1;
}

/** Whether the game's field gestures take touch now. */
static int gestures_on(void) {
    void *detector = NULL;
    il2cpp.field_static_get_value(touch.detector, &detector);
    return alive(detector) && *((uint8_t *)detector + touch.enabled);
}

/** The game's field gestures get their touch back, if it was taken here. */
static void release_touch(void) {
    if (!quiet) return;
    quiet = 0;
    uint8_t yes = 1;
    void *args[] = {&yes};
    void *exception = NULL;
    il2cpp.runtime_invoke(touch.set_enable, NULL, args, &exception);
}

/** The game's field gestures are off while the camera is flown: a drag is the camera's, and the character stays
 * where it is. They are switched off whenever they are found on (the game switches them on again when a scene
 * starts). Gestures the game has switched off itself are left alone, and are not switched on afterwards. */
static void hold_touch(void) {
    if (!gestures_on()) return;
    uint8_t no = 0;
    void *args[] = {&no};
    call(touch.set_enable, NULL, args);
    quiet = 1;
}

/** Adds what the fingers on the screen ask to this frame's input. */
static void fly_by_touch(FreeCamInput *input) {
    void *count = call(touch.count, NULL, NULL), *width = call(touch.width, NULL, NULL), *height = call(touch.height, NULL, NULL);
    if (!count || !width || !height) return;
    FreeCamFinger down[10];
    int used = 0, total = *(int *)unboxed(count);
    for (int i = 0; i < total && used < 10 && !refused; i++) {
        void *args[] = {&i};
        void *boxed = call(touch.get, NULL, args);
        if (!boxed) break;
        // UnityEngine.Touch: m_FingerId, m_Position (x, y), ..., m_Phase at 36 (ended 3, cancelled 4).
        const uint8_t *raw = unboxed(boxed);
        int phase;
        memcpy(&phase, raw + 36, sizeof phase);
        if (phase >= 3) continue;
        memcpy(&down[used].id, raw, sizeof(int));
        memcpy(&down[used].x, raw + 4, sizeof(float));
        memcpy(&down[used].y, raw + 8, sizeof(float));
        used++;
    }
    free_cam_touch_step(&fingers, down, used, (float)*(int *)unboxed(width), (float)*(int *)unboxed(height), input);
}

// --- Attach to a character ---------------------------------------------------

// These methods are optional. A missing character (e.g. loading a scene)
// leaves the composed shot alone and the player can still fly the camera.
static void look_up_follow(void) {
    void *state = find_class("Dark", "KernelState");
    void *actors = find_class("Dark.Variable", "StateActor");
    void *controller = find_class("Dark.Animation.Actor", "ActorController");
    void *accessor = find_class("Dark.Animation.Actor", "ActorAccessor");
    follow.state = own_method(state, "get_StateActor", 0);
    follow.controller = own_method(actors, "get_CurrentUserActorController", 0);
    follow.accessor = own_method(controller, "get_Accessor", 0);
    follow.model = own_method(accessor, "get_ModelRoot", 0);
    follow.game_object = own_method(find_class("UnityEngine", "Component"), "get_gameObject", 0);
    follow.active = own_method(find_class("UnityEngine", "GameObject"), "get_activeInHierarchy", 0);
    if (!il2cpp.class_get_field_from_name || !il2cpp.field_get_value || !il2cpp.class_get_type || !il2cpp.type_get_object) return;
    follow.viewer = find_class("Dark.Game.TurnBattle.Camera", "TurnBattleViewerVirtualCameraFreeRun");
    if (follow.viewer) follow.viewer_actor = il2cpp.class_get_field_from_name(follow.viewer, "_actorAccessor");
    follow.find = own_method(find_class("UnityEngine", "Object"), "FindObjectOfType", 1);
}

static void *try_get(Method *getter, void *object) {
    if (!getter) return NULL;
    void *exception = NULL;
    void *value = il2cpp.runtime_invoke(getter, object, NULL, &exception);
    return exception ? NULL : value;
}

// Look for the 3D Viewer's selected actor only at attachment time. The story
// actor can still exist behind the viewer. Its controller stays at the spawn
// point even while walking, so in both scenes use the moving model root.
static void *character_root(void) {
    void *accessor = NULL;
    if (follow.viewer_actor && follow.find) {
        void *type = il2cpp.type_get_object(il2cpp.class_get_type(follow.viewer)), *exception = NULL;
        void *viewer = type ? il2cpp.runtime_invoke(follow.find, NULL, &type, &exception) : NULL;
        if (!exception && alive(viewer)) {
            il2cpp.field_get_value(viewer, follow.viewer_actor, &accessor);
            return alive(accessor) ? try_get(follow.model, accessor) : NULL;
        }
    }
    void *actors = try_get(follow.state, NULL);
    void *controller = actors ? try_get(follow.controller, actors) : NULL;
    if (alive(controller)) accessor = try_get(follow.accessor, controller);
    return alive(accessor) ? try_get(follow.model, accessor) : NULL;
}

static int read_anchor(void *root, FreeCamAnchor *anchor) {
    if (!alive(root)) return 0;
    void *go = try_get(follow.game_object, root);
    void *active = alive(go) ? try_get(follow.active, go) : NULL;
    if (!active || !*(uint8_t *)unboxed(active)) return 0;
    void *p = try_get(game.position, root), *q = try_get(game.rotation, root);
    if (!p || !q) return 0;
    memcpy(anchor->position, unboxed(p), sizeof anchor->position);
    anchor->yaw = free_cam_heading(unboxed(q));
    return 1;
}

static int attach(void *camera, FreeCamAnchor *anchor) {
    if (!il2cpp.gchandle_new_weakref || !il2cpp.gchandle_get_target || !il2cpp.gchandle_free) return 0;
    if (!follow.model) look_up_follow();
    void *root = character_root();
    if (!read_anchor(root, anchor)) return 0;
    follow.root_handle = il2cpp.gchandle_new_weakref(root, 0);
    follow.camera_handle = il2cpp.gchandle_new_weakref(camera, 0);
    if (follow.root_handle && follow.camera_handle) return 1;
    change_mode(FREE_CAM_FLY);
    return 0;
}

// In the viewer a held stick is interpreted relative to the camera *every
// frame*. Leaving our orbit in the transform makes the actor turn again,
// even in a straight run. Keep Cinemachine's pose for gameplay and apply
// the composed shot only after it has finished its next LateUpdate.
static void remember_scene_camera(void *transform) {
    void *position = call(game.position, transform, NULL);
    if (!position) return;
    memcpy(follow.scene_position, unboxed(position), sizeof follow.scene_position);
    void *rotation = call(game.rotation, transform, NULL);
    if (!rotation) return;
    memcpy(follow.scene_rotation, unboxed(rotation), sizeof follow.scene_rotation);
    follow.restore = 1;
}

void free_cam_begin_frame(void) {
    if (!follow.restore) return;
    follow.restore = 0;
    void *camera = il2cpp.gchandle_get_target(follow.camera_handle);
    void *transform = alive(camera) ? try_get(game.transform, camera) : NULL;
    if (!alive(transform)) return;
    call(game.set_rotation, transform, (void *[]){follow.scene_rotation});
    if (!refused) call(game.set_position, transform, (void *[]){follow.scene_position});
}

// --- AUTOMATA ------------------------------------------------------------------

// Layers the camera's casts pass through: Ignore Raycast (2), and in NieR Re[in]carnation the walking
// character's own capsule (9, character_capsule) and Mama's sphere (10, mom_collision), which would pull the
// camera in to the character or snap it as Mama bobs across the line.
#define AUTOMATA_MASK (~((1 << 2) | (1 << 9) | (1 << 10)))

static void look_up_automata(void) {
    automata.sphere_cast = own_method(find_class("UnityEngine", "Physics"), "SphereCast", 7);
    automata.looked = automata.sphere_cast ? 1 : -1;
    if (!automata.sphere_cast) say("Free camera: no Physics.SphereCast; AUTOMATA follows with no collision");
}

/** free_cam_automata.h's cast: a thin sphere along dir; the distance to the first surface within length and its
 * normal, or -1. */
static float sphere_cast(void *unused, int kind, const float from[3], const float dir[3], float length, float normal[3]) {
    (void)unused; (void)kind;
    if (refused) return -1;
    // RaycastHit: m_Point (0), m_Normal (12), m_FaceID (24), m_Distance (28), m_UV (32), m_Collider (40).
    uint8_t hit[64] = {0};
    float radius = 0.02f;
    int mask = AUTOMATA_MASK, triggers = 1;  // QueryTriggerInteraction.Ignore
    void *args[] = {(void *)from, &radius, (void *)dir, hit, &length, &mask, &triggers};
    void *found = call(automata.sphere_cast, NULL, args);
    if (!found || !*(uint8_t *)unboxed(found)) return -1;
    float distance;
    memcpy(normal, hit + 12, 3 * sizeof(float));
    memcpy(&distance, hit + 28, sizeof distance);
    return distance;
}

/** Starts from where the camera is now, looking at the character's pivot. */
static void automata_begin(const FreeCamAnchor *her) {
    ac_defaults(&automata.params);
    const float look[3] = {her->position[0], her->position[1] + automata.params.pivot, her->position[2]};
    ac_begin(&automata.params, &automata.state, look, pose.position);
    if (!automata.looked) look_up_automata();
}

/** One frame: the input, Automata's step, the walls, and the result into the pose. */
static void automata_frame(const FreeCamAnchor *her) {
    void *delta = call(game.delta, NULL, NULL);
    if (refused) return;
    float seconds = delta ? *(float *)unboxed(delta) : 0;
    if (!(seconds > 0)) seconds = 0;
    if (seconds > 0.1f) seconds = 0.1f;
    lock_pending();
    float left[2] = {automata.left[0], automata.left[1]}, right[2] = {automata.right[0], automata.right[1]};
    float look[2] = {automata.look[0], automata.look[1]};
    int presses = automata.recenter;
    automata.look[0] = automata.look[1] = 0;
    automata.recenter = 0;
    unlock_pending();
    const AcParams *p = &automata.params;
    AcState *st = &automata.state;
    for (; presses > 0; presses--) ac_reset(p, st, her->yaw);
    ac_stick(p, st, right[0], right[1]);
    if (look[0] || look[1]) ac_input(p, st, look[0], look[1]);
    float magnitude = sqrtf(left[0] * left[0] + left[1] * left[1]);
    if (magnitude > 1) { left[0] /= magnitude; left[1] /= magnitude; }
    float at[3], camera[3];
    ac_desired(p, st, seconds, her->position, her->yaw, left[0], left[1], at, camera);
    AcCast cast = automata.looked > 0 ? sphere_cast : NULL;
    if (cast) ac_collide(p, her->position, at, camera, cast, NULL);
    if (refused) return;
    ac_follow(p, st, seconds, at, camera);
    if (cast) ac_guard(p, st, cast, NULL);
    if (refused) return;
    memcpy(pose.position, st->cam, sizeof pose.position);
    pose.yaw = remainderf(st->yaw, 360);
    pose.pitch = -st->pitch;  // free_cam_automata.h counts upward
    pose.fov = p->fov;
}

static void follow_character(void *camera, FreeCamMode want) {
    FreeCamMode current = free_cam_mode();
    FreeCamAnchor now;
    if (current == FREE_CAM_FLY) {
        if (!attach(camera, &now)) {
            say("Free camera: no active character to follow");
            return;
        }
    } else {
        if (il2cpp.gchandle_get_target(follow.camera_handle) != camera ||
            !read_anchor(il2cpp.gchandle_get_target(follow.root_handle), &now)) {
            change_mode(FREE_CAM_OFF);
            say("Free camera: character or scene left, returning to game camera");
            return;
        }
        if (current == FREE_CAM_AUTOMATA && want == FREE_CAM_OFF) {
            automata_frame(&now);
            return;
        }
        FreeCamAnchor frame = now;
        if (current == FREE_CAM_RELATIVE) {
            void *delta = call(game.delta, NULL, NULL);
            if (refused) return;
            frame.yaw = free_cam_turn_step(&follow.turn, now.yaw, delta ? *(float *)unboxed(delta) : 0);
        }
        if (current != FREE_CAM_AUTOMATA) free_cam_follow_pose(&pose, &follow.attachment, &frame, current);
        if (want == FREE_CAM_OFF) return;  // no change requested
        if (want == current) {
            change_mode(FREE_CAM_FLY);
            say("Free camera: detached");
            return;
        }
    }
    // Changing how the camera follows also starts from the current framing.
    follow.attachment = (FreeCamAttachment){pose, now};
    follow.turn = (FreeCamTurn){now.yaw, 0};
    change_mode(want);
    if (want == FREE_CAM_AUTOMATA) {
        automata_begin(&now);
        say("Free camera: following as in NieR:Automata");
    } else say(want == FREE_CAM_RELATIVE ? "Free camera: following with turns" : "Free camera: following at a fixed angle");
}

/** After the brain's own LateUpdate: its output camera, when it is the scene's, is given the free pose. */
static void tick(void *brain) {
    if (!ready) return;
    if (++frames > 60) read_settings();  // about once a second: Pod Programs > Mods may have changed it
    for (int asked = __atomic_exchange_n(&toggles, 0, __ATOMIC_ACQ_REL); asked > 0; asked--) free_cam_toggle();
    int automata_asked = __atomic_exchange_n(&automata.want, 0, __ATOMIC_ACQ_REL);
    if (automata_asked < 0 && free_cam_mode() == FREE_CAM_AUTOMATA) free_cam_set(0);
    else if (automata_asked > 0 && free_cam_mode() != FREE_CAM_AUTOMATA) {
        if (free_cam_mode() == FREE_CAM_OFF) free_cam_set(1);
        if (free_cam_mode() != FREE_CAM_OFF) __atomic_store_n(&requested, FREE_CAM_AUTOMATA, __ATOMIC_RELEASE);
    }
    free_cam_ui_frame(settings.enabled);
    if (free_cam_mode() == FREE_CAM_OFF) return;
    void *camera = call(game.output_camera, brain, NULL);
    if (!alive(camera)) return;
    void *main = call(game.main_camera, NULL, NULL);
    if (refused) return;
    if (alive(main)) {
        if (main != camera) return;
    } else {
        void *flat = call(game.orthographic, camera, NULL);
        if (!flat || *(uint8_t *)unboxed(flat)) return;
    }
    void *transform = call(game.transform, camera, NULL);
    if (!alive(transform)) return;
    if (!placed) {
        void *position = call(game.position, transform, NULL), *rotation = call(game.rotation, transform, NULL);
        void *fov = call(game.fov, camera, NULL);
        if (!position || !rotation || !fov) return;
        free_cam_pose_from(&pose, unboxed(position), unboxed(rotation), *(float *)unboxed(fov));
        placed = 1;
        say("Free camera: on");
    }
    FreeCamMode want = __atomic_exchange_n(&requested, FREE_CAM_OFF, __ATOMIC_ACQ_REL);
    if (want != FREE_CAM_OFF || !free_cam_active()) {
        follow_character(camera, want);
        if (free_cam_mode() == FREE_CAM_OFF) return;
    } else {
        void *delta = call(game.delta, NULL, NULL);
        if (refused) return;
        lock_pending();
        FreeCamInput input = pending;
        // Held values stay until replaced. Use the per-frame amounts once.
        pending.look[0] = pending.look[1] = pending.speed_steps = pending.zoom = 0;
        unlock_pending();
        if (by_touch && !touch_state) look_up_touch();
        if (by_touch && touch_state > 0) {
            hold_touch();
            if (!refused) fly_by_touch(&input);
            if (refused) return;
        }
        free_cam_pose_step(&pose, &input, delta ? *(float *)unboxed(delta) : 0);
    }
    if (free_cam_mode() == FREE_CAM_RELATIVE) {
        remember_scene_camera(transform);
        if (refused) return;
    }
    float rotation[4];
    free_cam_pose_rotation(&pose, rotation);
    void *pargs[] = {pose.position}, *rargs[] = {rotation}, *fargs[] = {&pose.fov};
    call(game.set_position, transform, pargs);
    if (!refused) call(game.set_rotation, transform, rargs);
    if (!refused) call(game.set_fov, camera, fargs);
}

static void late_hook(void *self, Method *m) {
    late_original(self, m);
    tick(self);
#ifdef BUNKER_REAL_TIME
    real_time_late(self, free_cam_mode() != FREE_CAM_OFF);
#endif
}

static void update_hook(void *self, Method *m) {
    free_cam_begin_frame();
    update_original(self, m);
}

void free_cam_late(void *brain) { tick(brain); }
void *free_cam_late_method(void) { return ready ? game.late_update : NULL; }

// --- The switch and the input ------------------------------------------------

int free_cam_allowed(void) {
    if (!ready) return 0;
    read_settings();
    return settings.enabled;
}

void free_cam_set(int want) {
    if (!want) {
        if (free_cam_mode() != FREE_CAM_OFF) say("Free camera: off");
        change_mode(FREE_CAM_OFF);
        return;
    }
    if (free_cam_mode() != FREE_CAM_OFF || !free_cam_allowed()) return;
    refused = 0;
    placed = 0;
    change_mode(FREE_CAM_FLY);
}

void free_cam_toggle(void) {
    FreeCamMode current = free_cam_mode();
    if (current == FREE_CAM_RELATIVE || current == FREE_CAM_FIXED || current == FREE_CAM_AUTOMATA) {
        change_mode(FREE_CAM_FLY);
        say("Free camera: detached");
    } else free_cam_set(current == FREE_CAM_OFF);
}

void free_cam_request_toggle(void) { __atomic_add_fetch(&toggles, 1, __ATOMIC_ACQ_REL); }

void free_cam_request_follow(FreeCamMode want) {
    if ((want == FREE_CAM_RELATIVE || want == FREE_CAM_FIXED || want == FREE_CAM_AUTOMATA) && free_cam_mode() != FREE_CAM_OFF)
        __atomic_store_n(&requested, want, __ATOMIC_RELEASE);
}

void free_cam_request_automata(int on) { __atomic_store_n(&automata.want, on ? 1 : -1, __ATOMIC_RELEASE); }

void free_cam_automata_pad(const float left[2], const float right[2], int recenter) {
    lock_pending();
    memcpy(automata.left, left, sizeof automata.left);
    memcpy(automata.right, right, sizeof automata.right);
    if (recenter) automata.recenter++;
    unlock_pending();
}

void free_cam_automata_look(float right, float up) {
    lock_pending();
    automata.look[0] += right;
    automata.look[1] += up;
    unlock_pending();
}

void free_cam_touch(int fly) { by_touch = fly; }

void free_cam_pad(const float left[2], const float right[2], float lt, float rt, int fast, float seconds) {
    FreeCamInput input;
    free_cam_pad_input(&input, left, right, lt, rt, fast, seconds);
    free_cam_input(&input);
}

#ifdef __ANDROID__
// PadInput.java, on Android's interface thread: both sticks pressed together switch the camera, and while it is
// flown the controller is the camera's.
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_freeCamToggle(JNIEnv *env, jclass cls) {
    (void)env; (void)cls;
    free_cam_request_toggle();
}
JNIEXPORT jboolean JNICALL Java_org_veritr1x_bunker_PadInput_freeCamActive(JNIEnv *env, jclass cls) {
    (void)env; (void)cls;
    return free_cam_active() != 0;
}
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_freeCamFollow(JNIEnv *env, jclass cls, jboolean fixed) {
    (void)env; (void)cls;
    free_cam_request_follow(fixed ? FREE_CAM_FIXED : FREE_CAM_RELATIVE);
}
// Sticks to the right and upward positive (Android's count downward: the caller turns them).
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_freeCamPad(JNIEnv *env, jclass cls, jfloat lx, jfloat ly, jfloat rx,
                                                                   jfloat ry, jfloat lt, jfloat rt, jboolean fast, jfloat seconds) {
    (void)env; (void)cls;
    const float left[2] = {lx, ly}, right[2] = {rx, ry};
    free_cam_pad(left, right, lt, rt, fast, seconds);
}
#endif

void free_cam_input(const FreeCamInput *input) {
    lock_pending();
    memcpy(pending.move, input->move, sizeof pending.move);
    pending.fast = input->fast;
    pending.look[0] += input->look[0];
    pending.look[1] += input->look[1];
    pending.speed_steps += input->speed_steps;
    pending.zoom += input->zoom;
    unlock_pending();
}

// --- Start-up ----------------------------------------------------------------

// Waits for IL2CPP to finish loading the game's assemblies, as battle_mods.c does.
static void *install(void *unused) {
    (void)unused;
    for (int i = 0; !il2cpp.get_corlib(); i++) {
        if (i > 1200) { say("Free camera: the game did not start; no free camera"); return NULL; }
        usleep(100000);
    }
    size_t last = 0;
    for (int i = 0, steady = 0; steady < 20; i++) {
        if (i > 1200) { say("Free camera: the game did not start; no free camera"); return NULL; }
        size_t count = 0;
        if (il2cpp.domain_get()) il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
        steady = count && count == last ? steady + 1 : 0;
        last = count;
        usleep(100000);
    }
    il2cpp.thread_attach(il2cpp.domain_get());
    if (look_up()) return NULL;
    // Phones run the UI input pass on every screen. Other Bunker modules
    // also use EventSystem.Update, so chain the existing entry atomically.
    Method *update = own_method(find_class("UnityEngine.EventSystems", "EventSystem"), "Update", 0);
    if (update && update->pointer) {
        void *previous = __atomic_load_n(&update->pointer, __ATOMIC_ACQUIRE);
        do update_original = (void (*)(void *, Method *))previous;
        while (!__atomic_compare_exchange_n(&update->pointer, &previous, (void *)update_hook, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE));
    }
    late_original = (void (*)(void *, Method *))game.late_update->pointer;
    game.late_update->pointer = (void *)late_hook;
    say(settings.enabled ? "Free camera: ready (allowed)" : "Free camera: ready (not allowed in the settings)");
    return NULL;
}

int free_cam_prepare(void) { return ready ? 0 : look_up(); }

int free_cam_init(void *(*resolve)(const char *name), void (*log)(const char *message), const char *path, int hook) {
    report = log;
    if (!path || strlen(path) >= sizeof settings_path) return -1;
    snprintf(settings_path, sizeof settings_path, "%s", path);
    free_cam_load(settings_path, &settings);
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_methods)
    LOAD(method_get_name) LOAD(method_get_param_count) LOAD(class_get_method_from_name) LOAD(runtime_invoke)
    LOAD(thread_attach) LOAD(get_corlib)
#undef LOAD
#define OPTIONAL(name) *(void **)&il2cpp.name = resolve("il2cpp_" #name);
    OPTIONAL(class_get_field_from_name) OPTIONAL(field_get_offset) OPTIONAL(class_get_type) OPTIONAL(type_get_object)
    OPTIONAL(field_static_get_value) OPTIONAL(field_get_value)
    OPTIONAL(gchandle_new_weakref) OPTIONAL(gchandle_get_target) OPTIONAL(gchandle_free)
#undef OPTIONAL
    free_cam_ui_init(resolve, log);  // without it there is no CAM button; the shortcuts still work
    if (!hook) return 0;
    pthread_t thread;
    if (pthread_create(&thread, NULL, install, NULL)) return -1;
    pthread_detach(thread);
    return 0;
}
