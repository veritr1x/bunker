// Continuous third-person framing for a pack's TRAIL profile. All dimensions
// in the pack are centimetres. The anchor is the actor root, never a bone.
#pragma once
#include "../external-player.h"
#include "free_cam_pose.h"
#include "external-inertia.h"
#include <math.h>

typedef struct {
    FreeCamAnchor previous;
    float yaw, elevation, radius, manual, travel, facing;
    int placed;
    AcState motion;
} ExternalFollow;

// Preserve the original TRAIL defaults for existing packs. The alternative
// profile uses the same units as the rest of the manager.
static inline AcParams external_motion_settings(const ExternalPlayer *cfg) {
    AcParams p;
    ac_defaults(&p);
    p.pivot = cfg->height / 100.f;
    p.dist_idle = cfg->distance / 100.f;
    p.dist_run = cfg->run_distance / 100.f;
    p.dist_sprint = cfg->sprint_distance / 100.f;
    p.run_speed = cfg->run_speed / 100.f;
    p.sprint_speed = cfg->sprint_speed / 100.f;
    p.pitch_run = -(float)cfg->pitch;
    p.pitch_sprint = p.pitch_run + 8;
    p.fov = (float)cfg->fov;
    p.yaw_gain *= cfg->sensitivity / 100.f;
    float speed = cfg->tracking / 65.f;
    p.turn_interp *= speed;
    p.yawcap_run *= speed;
    p.yawcap_sprint *= speed;
    // 20 keeps the reference filter. A tighter filter gives a shorter lag.
    float response = 40.f / (20 + cfg->turn_pull);
    p.pos_idle *= response;
    p.pos_run *= response;
    return p;
}

typedef struct { float lx, ly, rx, ry; } ExternalSticks;

static inline void external_motion_step(ExternalFollow *state, FreeCamPose *pose, const ExternalPlayer *cfg,
                                        const FreeCamAnchor *actor, float seconds, ExternalSticks pad,
                                        float dx, float dy, int recenter, AcCast cast, void *context) {
    const AcParams p = external_motion_settings(cfg);
    AcState *s = &state->motion;
    if (!state->placed) {
        const float look[] = {actor->position[0], actor->position[1] + p.pivot, actor->position[2]};
        ac_begin(&p, s, look, pose->position);
        state->placed = 1;
    }
    if (recenter) ac_reset(&p, s, actor->yaw);
    ac_stick(&p, s, pad.rx, pad.ry);
    if (dx || dy) ac_input(&p, s, dx, -dy);
    float dt = ac_clampf(seconds, 0, .1f);
    if (dt <= 0) return;
    float len = hypotf(pad.lx, pad.ly);
    if (len > 1.f) { pad.lx /= len; pad.ly /= len; }
    // Keyboard and touch movement can be owned entirely by the field. In
    // that case the root displacement supplies the run signal for this tick.
    if (len == 0 && s->have_p && hypotf(actor->position[0] - s->px, actor->position[2] - s->pz) >= p.run_speed * dt)
        pad.ly = 1;
    float look[3], cam[3];
    ac_desired(&p, s, dt, actor->position, actor->yaw, pad.lx, pad.ly, look, cam);
    if (cfg->shoulder) {
        float heading = s->yaw_cmd * .01745329252f;
        float right = cfg->shoulder / 100.f;
        look[0] += right * cosf(heading);
        look[2] -= right * sinf(heading);
        cam[0] += right * cosf(heading);
        cam[2] -= right * sinf(heading);
    }
    if (cfg->collision && cast) {
        ac_collide(&p, actor->position, look, cam, cast, context);
        // The guard's rules for the desired camera too, so the follow never aims at a spot the guard rejects: over a
        // stair the shown camera crept there and was pushed back several times a second.
        ac_guard_at(&p, look, cam, cast, context);
    }
    ac_follow(&p, s, dt, look, cam);
    if (cfg->collision && cast) ac_guard(&p, s, cast, context);
    memcpy(pose->position, s->cam, sizeof s->cam);
    pose->yaw = remainderf(s->yaw, 360);
    pose->pitch = -s->pitch;
    pose->fov = p.fov;
}

typedef float (*ExternalClearance)(float *origin, float *direction, float length);

static inline void external_follow_step(ExternalFollow *state, FreeCamPose *pose, const ExternalPlayer *config,
                                        const FreeCamAnchor *actor, float seconds, float dx, float dy,
                                        int recenter, ExternalClearance clear) {
    const float rad = 0.01745329252f;
    float dt = fminf(0.1f, fmaxf(0, seconds));
    float distance = config->distance * 0.01f;
    const float vx = actor->position[0] - state->previous.position[0];
    const float vz = actor->position[2] - state->previous.position[2];
    const float gap = sqrtf(vx * vx + vz * vz);
    // Discard stale momentum on attachment, teleports and explicit recenter.
    if (!state->placed || recenter || gap > 5.f || seconds > .5f) {
        state->yaw = state->facing = actor->yaw;
        state->elevation = config->pitch;
        state->radius = distance;
        state->manual = state->travel = 0;
        state->placed = 1;
    } else {
        if (fabsf(dx) + fabsf(dy) > .001f) {
            state->yaw = remainderf(state->yaw + dx, 360.f);
            state->elevation = fminf(70.f, fmaxf(-25.f, state->elevation + dy));
            state->manual = 1.0f;
        } else state->manual = fmaxf(0, state->manual - dt);
        // Track actual movement, not the changing pose in an idle animation.
        const float speed = dt > 0 ? gap / dt : 0;
        if (speed > .12f) state->facing = atan2f(vx, vz) / rad;
        const float moving = fminf(1.f, fmaxf(0, (speed - .12f) / 2.f));
        state->travel += (moving - state->travel) * (1.f - expf(-12.f * dt));
    }
    state->previous = *actor;
    const float delta = remainderf(state->facing - state->yaw, 360.f);
    float pull = 0;
    if (state->manual <= 0 && config->tracking > 0) {
        float turn = 1.f - expf(-.115f * config->tracking * state->travel * dt);
        state->yaw = remainderf(state->yaw + turn * delta, 360.f);
        pull = fminf(1.f, fabsf(delta) / 85.f) * state->travel * config->turn_pull * .01f;
    }
    const float yaw = state->yaw * rad, pitch = state->elevation * rad;
    const float s = sinf(yaw), c = cosf(yaw), h = cosf(pitch);
    float target[3] = {actor->position[0], actor->position[1] + config->height * .01f, actor->position[2]};
    float side = config->shoulder * .01f;
    float want = distance * (1.f - pull);
    float length = sqrtf(want * want + side * side);
    float ray[3] = {(side * c - s * h * want) / length, sinf(pitch) * want / length,
                    (-side * s - c * h * want) / length};
    float safe = clear && config->collision ? clear(target, ray, length) : length;
    // Walls snap inward immediately. Turns and recovery are time based.
    state->radius += (length - state->radius) * (1.f - expf(-(length < state->radius ? 13.f : 4.f) * dt));
    if (isfinite(safe) && safe < length) state->radius = fminf(state->radius, fmaxf(.08f, safe - .08f));
    for (int axis = 0; axis < 3; axis++) pose->position[axis] = target[axis] + ray[axis] * state->radius;
    pose->yaw = state->yaw;
    pose->pitch = state->elevation;
    pose->fov = (float)config->fov;
}
