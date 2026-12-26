// Bunker PR #28, reiou77. Unmodified mathematical integrator for the opt-in camera profile.
// https://github.com/veritr1x/bunker/blob/78922021b39cd54f5e410f2559ad445cd1a64337/android/app/src/main/cpp/free_cam_automata.h
/*
MIT License

Copyright (c) 2026 veritr1x

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
// Free camera, AUTOMATA follow mode: NieR:Automata's third-person field camera, rebuilt from that game's code and
// fitted to camera traces recorded in it with the same stick input. free_cam.c runs it on the scene camera; this
// file has no game or engine calls, so android/tools/test_free_cam_automata.py runs it on the host.
//
// The camera keeps a commanded yaw and pitch, builds a desired look-at and camera position from them (ac_desired),
// pushes both out of the geometry (ac_collide), then moves the shown pair a fixed share of the gap each tick
// (ac_follow). Lag, arm shortening in turns, slow arm return and the glide past columns all come from that one step.
// A tick is 1/60 s. The game runs its per-frame steps once per presented frame; `frame` is that frame's length in ticks
// (1: the game at 60 fps, the default; 2: at 30 fps, which the traces were recorded at). Frames of any other length
// take the matching part of a step, so the result does not depend on the frame rate.
//
// Conventions: yaw is the view heading in degrees, growing as the view turns right (Unity: atan2(forward.x, forward.z)).
// pitch is in degrees, negative = camera above the look-at looking down (Automata's sign). Positions are Y up.
#ifndef FREE_CAM_AUTOMATA_H
#define FREE_CAM_AUTOMATA_H
#include <math.h>
#include <string.h>

typedef struct {
    float pivot, fov;                       // look-at height over her root (row height), vertical FOV
    float dist_idle, dist_run, dist_sprint; // rows IDLE/0001, 0002, 0006
    float area;                             // m added to the row distance (Automata sets it per area, about -0.5 in some)
    float pos_idle, pos_run;                // row position interpolation; the share a tick is blend x this
    float blend, arm_rate;                  // 0.82 (option); 0.164 = 0.82 x max(DISTANCE_INTERP_RATE, 0.2)
    float dead, yaw_gain, pitch_ratio, pitch_max;   // right stick: dead zone per axis, deg/s past it, pitch/yaw, limit
    float run_input, run_speed, walk_speed, sprint_speed;   // movement state from her push and ground speed (game specific)
    float speed_tau;                        // s, smoothing of her measured ground speed
    float turn_interp, yawcap_run, yawcap_sprint, pitchcap_run, pitchcap_sprint;    // auto-turn row values
    float pitch_run, pitch_sprint;          // row target pitch
    float dist_dash, pitch_dash, yawcap_dash, pitchcap_dash;   // dash row 0050; the pitch cap is inferred
    float side_max, side_p0, side_p1;       // look-up shift: m, from this commanded pitch, full that many degrees later
    float frame;                            // ticks per game frame (see above)
    float arm_min;                          // nearest the camera comes to the look-at against a surface
} AcParams;

typedef struct {
    float yaw, pitch, arm;                  // shown, derived from look and cam
    float yaw_cmd, pitch_cmd;               // commanded
    float yaw_in, pitch_in;                 // stick rates for the next step (deg/s), set by ac_stick
    float look[3], cam[3];                  // shown look-at and camera
    float dlook[3], dcam[3];                // desired ones of the last step (after collision)
    float arm_s;                            // the arm loop's smoothed error
    float side, off, off_s; int side_sign, side_on;     // look-up shift: filtered target, smoothed offset, its step
    float vx, vz, px, pz; int have_p;       // her smoothed ground velocity and last position
    int gait;                               // set by the caller from her animation state: 0 unknown (use speed), 1 not running, 2 run, 3 sprint, 4 dash
    int running, sprinting, walking, dashing;  // dashing: the dash row; sprinting covers it when no row of its own applies
    int rs; float rs_t, rs_yaw;             // reset: 0 off, 1 waiting, 2 turning; ticks into the phase
    float auto_rate;                        // auto-turn rate this step (deg/s, for logs)
} AcState;

static inline void ac_defaults(AcParams *p) {
    p->pivot = 1.70f; p->fov = 50.0f;
    p->dist_idle = 3.8f; p->dist_run = 4.8f; p->dist_sprint = 5.0f; p->area = 0;
    p->pos_idle = 0.1f; p->pos_run = 0.15f; p->blend = 0.82f; p->arm_rate = 0.164f;
    p->dead = 0.20f; p->yaw_gain = 153.75f; p->pitch_ratio = 0.7805f; p->pitch_max = 72.0f;
    p->run_input = 0.9f; p->run_speed = 2.0f; p->walk_speed = 0.4f; p->sprint_speed = 6.0f; p->speed_tau = 0.04f;
    p->turn_interp = 0.01f; p->yawcap_run = 0.4f; p->yawcap_sprint = 0.6f; p->pitchcap_run = 0.05f; p->pitchcap_sprint = 0.1f;
    p->pitch_run = -4.0f; p->pitch_sprint = 4.0f;
    p->dist_dash = 5.4f; p->pitch_dash = 0.0f; p->yawcap_dash = 0.4f; p->pitchcap_dash = 0.05f;
    p->side_max = 1.0f; p->side_p0 = 10.0f; p->side_p1 = 35.0f;
    p->frame = 1.0f; p->arm_min = 0.1f;
}
static inline float ac_wrap180(float d) { d = fmodf(d, 360.0f); if (d > 180.0f) d -= 360.0f; else if (d <= -180.0f) d += 360.0f; return d; }
static inline float ac_clampf(float v, float lo, float hi) { return v < lo ? lo : v > hi ? hi : v; }
static inline float ac_len(const float a[3], const float b[3]) {
    float x = b[0] - a[0], y = b[1] - a[1], z = b[2] - a[2]; return sqrtf(x * x + y * y + z * z);
}
// Unit vector from the look-at to the camera for a heading and pitch.
static inline void ac_vec(float yaw, float pitch, float d[3]) {
    float h = yaw / 57.29578f, p = pitch / 57.29578f;
    d[0] = -sinf(h) * cosf(p); d[1] = -sinf(p); d[2] = -cosf(h) * cosf(p);
}
static inline void ac_shown(AcState *s) {
    float x = s->cam[0] - s->look[0], y = s->cam[1] - s->look[1], z = s->cam[2] - s->look[2];
    s->arm = sqrtf(x * x + y * y + z * z);
    if (s->arm > 1e-4f) {
        s->pitch = -asinf(ac_clampf(y / s->arm, -1, 1)) * 57.29578f;
        if (x * x + z * z > 1e-8f) { float h = atan2f(-x, -z) * 57.29578f; s->yaw += ac_wrap180(h - s->yaw); }
    }
}
// Start with the shown camera at cam looking at look (the game's camera at take-over, or a trace's first frame).
static inline void ac_begin(const AcParams *p, AcState *s, const float look[3], const float cam[3]) {
    memset(s, 0, sizeof *s);
    memcpy(s->look, look, sizeof s->look); memcpy(s->cam, cam, sizeof s->cam);
    memcpy(s->dlook, look, sizeof s->look); memcpy(s->dcam, cam, sizeof s->cam);
    ac_shown(s);
    s->yaw_cmd = s->yaw; s->pitch_cmd = ac_clampf(s->pitch, -p->pitch_max, p->pitch_max); s->side_sign = 1;
}
// A stick axis (-1..1) to degrees a second of yaw: dead zone, then linear (153.75 x (|x| - 0.2), 123 at full).
static inline float ac_stick_rate(const AcParams *p, float v) {
    float a = fabsf(v); if (a > 1) a = 1;
    return a <= p->dead ? 0 : (v < 0 ? -1 : 1) * p->yaw_gain * (a - p->dead);
}
// Input in degrees (trackpad, keys), added to the command with no smoothing. Ignored while a reset turns.
static inline void ac_input(const AcParams *p, AcState *s, float dyaw, float dpitch) {
    if (s->rs == 2) return;
    s->yaw_cmd += dyaw;
    s->pitch_cmd = ac_clampf(s->pitch_cmd + dpitch, -p->pitch_max, p->pitch_max);
}
// Right stick: x right+, y up+ (up looks up), held through the next step.
static inline void ac_stick(const AcParams *p, AcState *s, float x, float y) {
    s->yaw_in = ac_stick_rate(p, x); s->pitch_in = ac_stick_rate(p, y) * p->pitch_ratio;
}
// Reset (R3): after 10 ticks the command moves behind her (facing heading) and level over 15 ticks, the stick ignored.
// A second press during the wait cancels it.
#define AC_RS_WAIT 10.0f
#define AC_RS_TURN 15.0f
static inline void ac_reset(const AcParams *p, AcState *s, float facing) {
    (void)p;
    if (s->rs == 1) { s->rs = 0; return; }
    s->rs = 1; s->rs_t = 0; s->rs_yaw = facing;
}

// The part of a step this frame takes: 1 - (1 - share)^u.
static inline float ac_part(float share, float u) { return 1.0f - powf(1.0f - share, u); }

// One frame of dt seconds, first half: input, reset, auto-turn, the arm loop and the look-up shift. her: her root (feet).
// facing: her facing heading. mx, my: the move push relative to the view (magnitude 0..1). Writes the desired look-at
// and camera position, before collision.
static inline void ac_desired(const AcParams *p, AcState *s, float dt, const float her[3], float facing, float mx, float my,
                              float look[3], float cam[3]) {
    float n = dt * 60.0f, u = n / p->frame;
    // Her ground speed, for the movement state (the game reads it off her current animation).
    if (s->have_p && dt > 0) {
        float rx = her[0] - s->px, rz = her[2] - s->pz;
        if (rx * rx + rz * rz > 25.0f) {                 // a warp, not a run: the camera goes with her
            s->look[0] += rx; s->look[2] += rz; s->cam[0] += rx; s->cam[2] += rz;
            s->dlook[0] += rx; s->dlook[2] += rz; s->dcam[0] += rx; s->dcam[2] += rz; s->vx = s->vz = 0;
        } else {
            float k = 1.0f - expf(-dt / p->speed_tau);
            s->vx += (rx / dt - s->vx) * k; s->vz += (rz / dt - s->vz) * k;
        }
    }
    s->px = her[0]; s->pz = her[2]; s->have_p = 1;
    float speed = sqrtf(s->vx * s->vx + s->vz * s->vz), push = sqrtf(mx * mx + my * my);
    s->dashing = s->gait == 4;
    if (s->gait) { s->running = s->gait >= 2; s->sprinting = s->gait >= 3; }   // the game's own way: off her animation
    else {
        s->running = push >= p->run_input && speed >= p->run_speed;
        s->sprinting = s->running && speed >= p->sprint_speed;
    }
    s->walking = !s->running && speed >= p->walk_speed;

    // Right stick: straight into the command.
    if (s->rs != 2) {
        s->yaw_cmd += s->yaw_in * dt;
        s->pitch_cmd = ac_clampf(s->pitch_cmd + s->pitch_in * dt, -p->pitch_max, p->pitch_max);
    }
    s->yaw_in = s->pitch_in = 0;
    // Reset.
    if (s->rs == 1) {
        s->rs_t += n;
        if (s->rs_t >= AC_RS_WAIT) { s->rs = 2; float over = s->rs_t - AC_RS_WAIT; s->rs_t = 0; n = over; }
    }
    if (s->rs == 2) {
        float m = n < AC_RS_TURN - s->rs_t ? n : AC_RS_TURN - s->rs_t;
        s->yaw_cmd += ac_clampf(ac_wrap180(s->rs_yaw - s->yaw_cmd), -12.0f * m, 12.0f * m);
        s->pitch_cmd += ac_clampf(-s->pitch_cmd, -6.0f * m, 6.0f * m);
        s->rs_t += m;
        if (s->rs_t >= AC_RS_TURN - 1e-3f) s->rs = 0;
    }
    n = dt * 60.0f;
    // Auto-turn toward her facing, and the pitch toward the row's, in the run and sprint rows only (the others have
    // zero caps). No test of the right stick.
    s->auto_rate = 0;
    if (s->running && s->rs == 0 && dt > 0) {
        float diff = ac_wrap180(facing - s->yaw_cmd), off = 90.0f - fabsf(90.0f - fabsf(diff));
        float w = ac_clampf((off - 20.0f) / 70.0f, 0, 1), cap = n * w * (s->dashing ? p->yawcap_dash : s->sprinting ? p->yawcap_sprint : p->yawcap_run) * 1.25f;
        float share = n * p->turn_interp * 1.25f, step = ac_clampf(diff * (share < 1 ? share : 1), -cap, cap);
        s->yaw_cmd += step; s->auto_rate = step / dt;
        float pc = n * (s->dashing ? p->pitchcap_dash : s->sprinting ? p->pitchcap_sprint : p->pitchcap_run) * 1.25f;
        s->pitch_cmd += ac_clampf((s->dashing ? p->pitch_dash : s->sprinting ? p->pitch_sprint : p->pitch_run) - s->pitch_cmd, -pc, pc);
    }
    // The arm: a is the shown arm, so what a turn or a wall took comes back slowly.
    float D = fmaxf((s->dashing ? p->dist_dash : s->sprinting ? p->dist_sprint : s->running ? p->dist_run : p->dist_idle) + p->area, 0.35f);
    float a = ac_len(s->look, s->cam), e = D - a;
    s->arm_s += (e - s->arm_s) * ac_part(0.1f, u);
    if (e <= 0) { if (s->arm_s < e) s->arm_s = e; } else if (e < s->arm_s) s->arm_s = e;
    float d = fmaxf(a + p->arm_rate * s->arm_s, 0.35f);
    // Looking up, the look-at moves sideways in the camera's frame: the side is picked when it starts (her back's side of
    // the view here; the game takes it from an object's position) and held until the pitch drops under side_p0.
    int on = s->pitch_cmd > p->side_p0;
    float h = s->yaw_cmd / 57.29578f, rx = cosf(h), rz = -sinf(h);              // the view's right
    if (on && !s->side_on) { float f = facing / 57.29578f; s->side_sign = -sinf(f) * rx - cosf(f) * rz >= 0 ? 1 : -1; }
    s->side_on = on;
    float want = on ? s->side_sign * p->side_max * ac_clampf((s->pitch_cmd - p->side_p0) / p->side_p1, 0, 1) : 0;
    s->side += (want - s->side) * ac_part(0.1f, u);
    float gap = s->side - s->off;                                               // Automata's offset smoother
    s->off_s += (fminf(0.1f * fabsf(gap), 0.078f) - s->off_s) * ac_part(0.1f, u);
    if (gap != 0) s->off += (gap > 0 ? 1 : -1) * s->off_s * u;
    look[0] = her[0] + s->off * rx; look[1] = her[1] + p->pivot; look[2] = her[2] + s->off * rz;
    float dir[3]; ac_vec(s->yaw_cmd, s->pitch_cmd, dir);
    for (int i = 0; i < 3; i++) cam[i] = look[i] + dir[i] * d;
}

// Collision, as Automata's, on the desired positions only. cast: distance along unit dir from `from` to the first
// surface within len, or -1, and its normal. kind lets the caller treat the casts differently.
enum { AC_LOOK, AC_ARM, AC_PROBE, AC_SEE, AC_PUSH };
typedef float (*AcCast)(void *ctx, int kind, const float from[3], const float dir[3], float len, float normal[3]);
#define AC_CHEST 1.3f           // m above her root
#define AC_CLEAR 0.25f          // m the camera stands in front of a hit, and the radius of the push-out
// Cast from a to b; returns the distance or -1, and the unit direction and length.
static inline float ac_cast_to(AcCast cast, void *ctx, int kind, const float a[3], const float b[3], float extra,
                               float dir[3], float *len, float nrm[3]) {
    float l = ac_len(a, b); *len = l; if (l < 1e-4f) return -1;
    for (int i = 0; i < 3; i++) dir[i] = (b[i] - a[i]) / l;
    return cast(ctx, kind, a, dir, l + extra, nrm);
}
static inline void ac_collide(const AcParams *p, const float her[3], float look[3], float cam[3], AcCast cast, void *ctx) {
    float chest[3] = { her[0], her[1] + AC_CHEST, her[2] }, dir[3], l, nrm[3], h;
    float line[3], ll = ac_len(look, cam);              // look-at to camera as commanded
    for (int i = 0; i < 3; i++) line[i] = ll > 1e-4f ? (cam[i] - look[i]) / ll : 0;
    // 1. Chest to look-at: the look-at stays 0.2 m short of a surface, the camera moves by the same.
    h = ac_cast_to(cast, ctx, AC_LOOK, chest, look, 0, dir, &l, nrm);
    if (h >= 0) {
        float t = fmaxf(h - 0.2f, 0);
        for (int i = 0; i < 3; i++) { float v = chest[i] + dir[i] * t; cam[i] += v - look[i]; look[i] = v; }
    }
    // 2. Look-at to camera: 0.25 m in front of the hit. (Cast 0.25 m past the camera, so it cannot creep up to a surface
    // and jump back once the line reaches it.)
    h = ac_cast_to(cast, ctx, AC_ARM, look, cam, AC_CLEAR, dir, &l, nrm);
    if (h >= 0 && h - AC_CLEAR < l) { float t = fmaxf(h - AC_CLEAR, p->arm_min); for (int i = 0; i < 3; i++) cam[i] = look[i] + dir[i] * t; }
    // 3. Floor probe: from 0.5 m above the camera to 0.1 m below it; the camera goes 0.2 m over what it meets, if her
    // chest still sees it there.
    { float top[3] = { cam[0], cam[1] + 0.5f, cam[2] }, down[3] = { 0, -1, 0 };
      h = cast(ctx, AC_PROBE, top, down, 0.6f, nrm);
      if (h >= 0) {
          float q[3] = { cam[0], top[1] - h + 0.2f, cam[2] };
          if (ac_cast_to(cast, ctx, AC_SEE, chest, q, 0, dir, &l, nrm) < 0) memcpy(cam, q, sizeof q);
      } }
    // 4. Twice: a 0.25 m sphere at the camera, pushed out of a wall by the overlap + 0.1, then the line again. The sphere
    // is four short casts here (both sides, away from her, up); floors are left to the probe.
    for (int pass = 0; pass < 2 && ll > 1e-4f; pass++) {
        float bx = cam[0] - look[0], bz = cam[2] - look[2], bl = sqrtf(bx * bx + bz * bz);
        if (bl < 1e-4f) break;
        bx /= bl; bz /= bl;
        float dirs[4][3] = { { bz, 0, -bx }, { -bz, 0, bx }, { bx, 0, bz }, { 0, 1, 0 } }, over = 0.005f, on[3] = { 0, 0, 0 };
        for (int k = 0; k < 4; k++) {
            h = cast(ctx, AC_PUSH, cam, dirs[k], AC_CLEAR, nrm);
            if (h < 0 || nrm[1] >= 0.5f) continue;
            float gap = h * fabsf(dirs[k][0] * nrm[0] + dirs[k][1] * nrm[1] + dirs[k][2] * nrm[2]);
            if (AC_CLEAR - gap > over) { over = AC_CLEAR - gap; memcpy(on, nrm, sizeof on); }
        }
        if (on[0] == 0 && on[1] == 0 && on[2] == 0) break;
        for (int i = 0; i < 3; i++) cam[i] += on[i] * (over + 0.1f);
        h = ac_cast_to(cast, ctx, AC_ARM, look, cam, 0, dir, &l, nrm);
        if (h >= 0) for (int i = 0; i < 3; i++) cam[i] = look[i] + dir[i] * h + nrm[i] * AC_CLEAR;
    }
    // Not in Automata: a push never carries the camera past the look-at, which would turn the view round.
    float t = (cam[0] - look[0]) * line[0] + (cam[1] - look[1]) * line[1] + (cam[2] - look[2]) * line[2];
    if (t < p->arm_min) for (int i = 0; i < 3; i++) cam[i] += line[i] * (p->arm_min - t);
}

// Second half: the shown look-at and camera move toward the desired ones, 0.082 of the gap a tick (0.123 running). With
// a moving target a part of a frame is taken as the exact part of the per-frame filter, so frame rates agree.
static inline void ac_follow(const AcParams *p, AcState *s, float dt, const float look[3], const float cam[3]) {
    float u = dt * 60.0f / p->frame;
    if (u <= 0) return;
    float k = ac_clampf(p->frame * p->blend * (s->running ? p->pos_run : p->pos_idle), 0.001f, 0.999f);
    float a = 1 - k, A = powf(a, u), g = (1 - A) * a / k / u;
    for (int i = 0; i < 3; i++) {
        s->look[i] = look[i] + A * (s->look[i] - s->dlook[i]) - g * (look[i] - s->dlook[i]);
        s->cam[i] = cam[i] + A * (s->cam[i] - s->dcam[i]) - g * (cam[i] - s->dcam[i]);
        s->dlook[i] = look[i]; s->dcam[i] = cam[i];
    }
    ac_shown(s);
}
// Not in Automata: walls must not show cut open. Collision above moves only the desired camera, and the shown one
// trails it through the follow step, so it cut corners through a gate edge or a ledge (in one scripted sweep, 13 of
// 900 steps had the near plane inside a mesh). After the follow, the shown camera gets
// the same rules: 0.25 m in front of a hit on the line from the look-at, and a 0.25 m sphere that includes floors.
static inline void ac_guard_at(const AcParams *p, const float look[3], float cam[3], AcCast cast, void *ctx) {
    float dir[3], l, nrm[3], h;
    h = ac_cast_to(cast, ctx, AC_ARM, look, cam, AC_CLEAR, dir, &l, nrm);
    if (h >= 0 && h - AC_CLEAR < l) { float t = fmaxf(h - AC_CLEAR, p->arm_min); for (int i = 0; i < 3; i++) cam[i] = look[i] + dir[i] * t; }
    float bx = cam[0] - look[0], bz = cam[2] - look[2], bl = sqrtf(bx * bx + bz * bz);
    if (bl > 1e-4f) {
        bx /= bl; bz /= bl;
        float dirs[5][3] = { { bz, 0, -bx }, { -bz, 0, bx }, { bx, 0, bz }, { 0, 1, 0 }, { 0, -1, 0 } }, push[3] = { 0, 0, 0 };
        for (int k = 0; k < 5; k++) {
            h = cast(ctx, AC_PUSH, cam, dirs[k], AC_CLEAR, nrm);
            if (h < 0) continue;
            // Back along the cast by what it lacks. Along the surface normal, a cast straight down past a stair
            // riser gave a 0.2 m sideways push that was gone a centimetre later, so the camera snapped.
            float over = AC_CLEAR - h;
            if (over > 0.005f) for (int i = 0; i < 3; i++) push[i] -= dirs[k][i] * over;
        }
        if (push[0] || push[1] || push[2]) {
            float q[3] = { cam[0] + push[0], cam[1] + push[1], cam[2] + push[2] };
            h = ac_cast_to(cast, ctx, AC_ARM, look, q, 0, dir, &l, nrm);   // never pushed through something else
            if (h < 0) memcpy(cam, q, sizeof q);
        }
    }
}
static inline void ac_guard(const AcParams *p, AcState *s, AcCast cast, void *ctx) {
    ac_guard_at(p, s->look, s->cam, cast, ctx);
    ac_shown(s);
}
// The whole frame, for callers with nothing to decide between the halves.
static inline void ac_step(const AcParams *p, AcState *s, float dt, const float her[3], float facing, float mx, float my,
                           AcCast cast, void *ctx) {
    if (dt <= 0) return;
    float look[3], cam[3];
    ac_desired(p, s, dt, her, facing, mx, my, look, cam);
    if (cast) ac_collide(p, her, look, cam, cast, ctx);
    ac_follow(p, s, dt, look, cam);
}
#endif
