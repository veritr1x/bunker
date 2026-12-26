// Included in the pinned camera driver after its Unity touch helpers.
#if defined(BUNKER_REAL_TIME) || defined(REINCOMP_CAMERA_VM)
#include "../external-program.h"
#endif
static int follow_recenter;

int external_follow_available(void) {
    return __atomic_load_n(&use_profile, __ATOMIC_ACQUIRE) != 0;
}

int external_follow_active(void) {
    return free_cam_mode() == FREE_CAM_PROFILE;
}

// Only the inertial profile owns raw stick response. A stalled device
// or a lost focus event must release the stick, even without a last poll.
int external_follow_pad(float lx, float ly, float rx, float ry) {
    if (!external_follow_active() || __atomic_load_n(&use_profile, __ATOMIC_ACQUIRE) != 2) return 0;
    lock_pending();
    profile_sticks = (ExternalSticks){lx, ly, rx, ry};
    profile_hold = .12f;
    unlock_pending();
    return 1;
}

void external_follow_request(void) {
    free_cam_request_follow(FREE_CAM_PROFILE);
}

void external_follow_recenter(void) {
    __atomic_store_n(&follow_recenter, 1, __ATOMIC_RELEASE);
}

#ifdef __ANDROID__
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_profileRequest(JNIEnv *env, jclass cls) {
    (void)env; (void)cls; external_follow_request();
}
JNIEXPORT jboolean JNICALL Java_org_veritr1x_bunker_PadInput_profileActive(JNIEnv *env, jclass cls) {
    (void)env; (void)cls;
    return external_follow_active() ? JNI_TRUE : JNI_FALSE;
}
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_profileCenter(JNIEnv *env, jclass cls) {
    (void)env; (void)cls; external_follow_recenter();
}
#endif

// Both optional casts below use the unique full overload, with a layer mask
// and trigger policy. The distance offset comes from this player's metadata.
static float profile_hit(const float *origin, const float *direction, float length, float *normal) {
    static int checked, sphere;
    static size_t offset, normal_offset;
    static Method *cast;
    if (!checked) {
        checked = 1;
        void *physics = find_class("UnityEngine", "Physics");
        void *hit = find_class("UnityEngine", "RaycastHit");
        if (physics && hit && il2cpp.class_get_field_from_name && il2cpp.field_get_offset) {
            void *distance = il2cpp.class_get_field_from_name(hit, "m_Distance");
            if (distance) offset = il2cpp.field_get_offset(distance);
            void *vector = il2cpp.class_get_field_from_name(hit, "m_Normal");
            if (vector) normal_offset = il2cpp.field_get_offset(vector);
            if (offset >= 16 && offset - 16 <= 128 - sizeof(float)) {
                cast = il2cpp.class_get_method_from_name(physics, "SphereCast", 7);
                sphere = cast != NULL;
                if (!cast) cast = il2cpp.class_get_method_from_name(physics, "Raycast", 6);
            }
        }
        if (!cast) say("Follow camera: no collision query in this player");
    }
    if (!cast) return -1;
    _Alignas(16) unsigned char result[128] = {0};
    float radius = normal ? .02f : .12f;
    // In the wider sweep skip Ignore Raycast and the character layers.
    int mask = normal ? ~((1 << 2) | (1 << 9) | (1 << 10)) : 1, ignore = 1;
    void *args[] = {(void *)origin, &radius, (void *)direction, result, &length, &mask, &ignore};
    if (!sphere) args[1] = (void *)origin;
    void *error = NULL;
    void *found = il2cpp.runtime_invoke(cast, NULL, args + !sphere, &error);
    if (error) {
        cast = NULL;
        say("Follow camera: collision query unavailable");
        return -1;
    }
    if (!found || !*(uint8_t *)unboxed(found)) return -1;
    float at;
    memcpy(&at, result + offset - 16, sizeof at);
    if (!isfinite(at) || at < 0 || at > length) return -1;
    if (normal) {
        if (normal_offset >= 16 && normal_offset - 16 <= sizeof result - 3 * sizeof(float))
            memcpy(normal, result + normal_offset - 16, 3 * sizeof(float));
        else for (int axis = 0; axis < 3; ++axis) normal[axis] = -direction[axis];
    }
    return at;
}

static float profile_clearance(float *origin, float *direction, float length) {
    float d = profile_hit(origin, direction, length, NULL);
    return d < 0 ? length : d;
}

static float profile_cast(void *context, int kind, const float *from, const float *dir, float limit, float *normal) {
    (void)context; (void)kind;
    return profile_hit(from, dir, limit, normal);
}

static void apply_profile(const FreeCamAnchor *actor) {
    void *delta = call(game.delta, NULL, NULL);
    if (refused) return;
    float seconds = delta ? *(float *)unboxed(delta) : 0;
    lock_pending();
    ExternalSticks sticks = profile_hold > 0 && profile_pose.placed ? profile_sticks : (ExternalSticks){0};
    profile_hold -= seconds;
    FreeCamInput input = pending;
    pending.look[0] = pending.look[1] = 0;
    unlock_pending();
    if (by_touch && !touch_state) look_up_touch();
    // Read only the right-half look gesture. The field still owns walking.
    if (by_touch && touch_state > 0) fly_by_touch(&input);
    if (refused) return;
    int reset = __atomic_exchange_n(&follow_recenter, 0, __ATOMIC_ACQ_REL);
    ExternalPlayer cfg = profile;
#if defined(BUNKER_REAL_TIME) || defined(REINCOMP_CAMERA_VM)
    void **program = camera_program(settings_path, !profile_pose.placed);
    CameraSample sample = {1, !!reset, seconds, actor->position[0], actor->position[1], actor->position[2], actor->yaw,
                           input.look[0], input.look[1], sticks.lx, sticks.ly, sticks.rx, sticks.ry, (float)cfg.fov};
    CameraCommand command;
    if (camera_tick(program, &sample, &command)) {
        reset = (int)command.recenter;
        input.look[0] = command.look_x;
        input.look[1] = command.look_y;
        sticks.rx = command.rx;
        sticks.ry = command.ry;
        cfg.fov = (int)command.fov;
    }
#endif
    if (cfg.inertia)
        external_motion_step(&profile_pose, &pose, &cfg, actor, seconds, sticks,
                             input.look[0], input.look[1], reset, profile_cast, NULL);
    else
        external_follow_step(&profile_pose, &pose, &cfg, actor, seconds,
                             input.look[0], input.look[1], reset, profile_clearance);
}
