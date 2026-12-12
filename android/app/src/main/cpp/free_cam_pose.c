// Free camera: the settings file and the pose rules (free_cam_pose.h).
#include "free_cam_pose.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#define RADIANS 0.017453292519943295f

static int is_space(char c) { return c == ' ' || c == '\t' || c == '\r'; }

static void trim(const char **start, const char **end) {
    while (*start < *end && is_space(**start)) (*start)++;
    while (*end > *start && is_space((*end)[-1])) (*end)--;
}

static int equals(const char *start, const char *end, const char *word) {
    size_t n = strlen(word);
    return (size_t)(end - start) == n && memcmp(start, word, n) == 0;
}

void free_cam_parse(const char *text, FreeCamSettings *out) {
    memset(out, 0, sizeof *out);
    for (const char *line = text; line && *line;) {
        const char *next = strchr(line, '\n');
        const char *end = next ? next : line + strlen(line);
        const char *eq = memchr(line, '=', (size_t)(end - line));
        if (eq) {
            const char *ks = line, *ke = eq, *vs = eq + 1, *ve = end;
            trim(&ks, &ke);
            trim(&vs, &ve);
            if (equals(ks, ke, "enabled")) out->enabled = equals(vs, ve, "on");
        }
        line = next ? next + 1 : NULL;
    }
}

int free_cam_load(const char *path, FreeCamSettings *out) {
    memset(out, 0, sizeof *out);
    FILE *file = path ? fopen(path, "r") : NULL;
    if (!file) return -1;
    char text[256];
    size_t n = fread(text, 1, sizeof text - 1, file);
    int failed = ferror(file);
    fclose(file);
    if (failed) return -1;
    text[n] = 0;
    free_cam_parse(text, out);
    return 0;
}

static float clamp(float value, float low, float high) { return value < low ? low : value > high ? high : value; }

float free_cam_hud_alpha(FreeCamHud *hud, float seconds, FreeCamMode mode, int clicked, int fingers) {
    if (!hud->started || mode != hud->mode || seconds < hud->shown_at || clicked || fingers > hud->fingers)
        hud->shown_at = seconds;
    hud->started = 1;
    hud->mode = mode;
    hud->fingers = fingers;
    // A quarter-second fade ending three seconds after the last interaction.
    return clamp((3.0f - (seconds - hud->shown_at)) / .25f, 0, 1);
}

float free_cam_heading(const float rotation[4]) {
    const float x = rotation[0], y = rotation[1], z = rotation[2], w = rotation[3];
    return atan2f(2 * (x * z + w * y), 1 - 2 * (x * x + y * y)) / RADIANS;
}

float free_cam_turn_step(FreeCamTurn *turn, float heading, float seconds) {
    // Critically damped heading. The character can reverse in a handful of
    // frames. Limit the spring's reach so the orbit has a steady top speed
    // on a large turn and eases into the original framing at either end.
    if (!(seconds > 0)) return turn->yaw;
    const float omega = 18, max_speed = 210, reach = 2 * max_speed / omega;
    const float dt = fminf(seconds, .05f); // no jump after a loading stall
    const int steps = (int)ceilf(dt * 120); // same response at 30, 60 and 120 Hz
    const float step = dt / steps, decay = expf(-omega * step);
    for (int i = 0; i < steps; i++) {
        float delta = remainderf(heading - turn->yaw, 360);
        // Near a half turn, tiny changes can flip which way is shortest.
        if (fabsf(delta) > 178 && delta * turn->speed < 0)
            delta -= copysignf(360, delta);
        if (fabsf(delta) < .01f && fabsf(turn->speed) < .2f) {
            turn->yaw = heading;
            turn->speed = 0;
            break;
        }
        float offset = clamp(delta, -reach, reach);
        float drift = (turn->speed - omega * offset) * step;
        turn->yaw = remainderf(turn->yaw + offset + (drift - offset) * decay, 360);
        turn->speed = (turn->speed - omega * drift) * decay;
    }
    return turn->yaw;
}

void free_cam_follow_pose(FreeCamPose *out, const FreeCamAttachment *attachment, const FreeCamAnchor *now, FreeCamMode mode) {
    const FreeCamAnchor *start = &attachment->origin;
    *out = attachment->shot;
    // Translation alone keeps the original world-space offset and viewing angle.
    for (int i = 0; i < 3; i++) out->position[i] += now->position[i] - start->position[i];
    if (mode != FREE_CAM_RELATIVE) return;
    // Orbit the *offset* by exactly the character's turn. Turning the view by
    // the same amount preserves off-centre framing without aiming at the actor.
    const float turn = remainderf(now->yaw - start->yaw, 360);
    if (turn == 0) return;
    const float x = attachment->shot.position[0] - start->position[0];
    const float z = attachment->shot.position[2] - start->position[2];
    const float s = sinf(turn * RADIANS), c = cosf(turn * RADIANS);
    out->position[0] = now->position[0] + c * x + s * z;
    out->position[2] = now->position[2] + c * z - s * x;
    out->yaw += turn;
}

void free_cam_pose_from(FreeCamPose *pose, const float position[3], const float rotation[4], float fov) {
    const float x = rotation[0], y = rotation[1], z = rotation[2], w = rotation[3];
    // The rotation's forward axis (it turns +Z); a camera's roll is dropped.
    const float fy = 2 * (y * z - w * x);
    memcpy(pose->position, position, sizeof pose->position);
    pose->yaw = free_cam_heading(rotation);
    pose->pitch = clamp(-asinf(clamp(fy, -1, 1)) / RADIANS, -FREE_CAM_PITCH_MAX, FREE_CAM_PITCH_MAX);
    pose->fov = clamp(fov, FREE_CAM_FOV_MIN, FREE_CAM_FOV_MAX);
    if (!(pose->speed >= FREE_CAM_SPEED_MIN && pose->speed <= FREE_CAM_SPEED_MAX)) pose->speed = FREE_CAM_SPEED;
}

void free_cam_pose_step(FreeCamPose *pose, const FreeCamInput *input, float seconds) {
    seconds = clamp(seconds, 0, 0.1f);
    pose->yaw = fmodf(pose->yaw + input->look[0], 360);
    pose->pitch = clamp(pose->pitch + input->look[1], -FREE_CAM_PITCH_MAX, FREE_CAM_PITCH_MAX);
    pose->fov = clamp(pose->fov + input->zoom, FREE_CAM_FOV_MIN, FREE_CAM_FOV_MAX);
    if (input->speed_steps) pose->speed = clamp(pose->speed * powf(1.25f, input->speed_steps), FREE_CAM_SPEED_MIN, FREE_CAM_SPEED_MAX);
    const float sy = sinf(pose->yaw * RADIANS), cy = cosf(pose->yaw * RADIANS);
    const float sp = sinf(pose->pitch * RADIANS), cp = cosf(pose->pitch * RADIANS);
    const float right[3] = {cy, 0, -sy}, forward[3] = {sy * cp, -sp, cy * cp};
    const float mx = clamp(input->move[0], -1, 1), my = clamp(input->move[1], -1, 1), mz = clamp(input->move[2], -1, 1);
    const float distance = pose->speed * (input->fast ? 4 : 1) * seconds;
    // Up and down follow the world, so the camera rises straight whatever it looks at.
    pose->position[0] += (right[0] * mx + forward[0] * mz) * distance;
    pose->position[1] += (my + forward[1] * mz) * distance;
    pose->position[2] += (right[2] * mx + forward[2] * mz) * distance;
}

void free_cam_pose_rotation(const FreeCamPose *pose, float out[4]) {
    const float sy = sinf(pose->yaw * RADIANS / 2), cy = cosf(pose->yaw * RADIANS / 2);
    const float sp = sinf(pose->pitch * RADIANS / 2), cp = cosf(pose->pitch * RADIANS / 2);
    // Yaw about Y, then pitch about the turned X: Quaternion.Euler(pitch, yaw, 0).
    out[0] = cy * sp;
    out[1] = sy * cp;
    out[2] = -sy * sp;
    out[3] = cy * cp;
}

void free_cam_pad_input(FreeCamInput *out, const float left[2], const float right[2], float lt, float rt, int fast,
                        float seconds) {
    if (seconds < 0) seconds = 0;
    if (seconds > 0.05f) seconds = 0.05f;
    memset(out, 0, sizeof *out);
    out->move[0] = left[0];
    out->move[1] = rt - lt;
    out->move[2] = left[1];
    out->look[0] = right[0] * 120.0f * seconds;
    out->look[1] = -right[1] * 90.0f * seconds;
    out->fast = fast;
}

void free_cam_touch_reset(FreeCamTouch *touch) {
    memset(touch, 0, sizeof *touch);
    touch->move = touch->look = -1;
}

static const FreeCamFinger *finger(const FreeCamFinger *fingers, int count, int id) {
    for (int i = 0; i < count; i++)
        if (fingers[i].id == id) return &fingers[i];
    return NULL;
}

void free_cam_touch_step(FreeCamTouch *touch, const FreeCamFinger *fingers, int count, float width, float height,
                         FreeCamInput *out) {
    if (width <= 0 || height <= 0) return;
    if (touch->move >= 0 && !finger(fingers, count, touch->move)) touch->move = -1;
    if (touch->look >= 0 && !finger(fingers, count, touch->look)) touch->look = -1;
    for (int i = 0; i < count; i++) {
        const FreeCamFinger *f = &fingers[i];
        if (f->id < 0 || f->id == touch->move || f->id == touch->look) continue;
        if (f->x < width / 2) {
            if (touch->move >= 0) continue;
            touch->move = f->id;
            touch->from[0] = f->x;
            touch->from[1] = f->y;
        } else {
            if (touch->look >= 0) continue;
            touch->look = f->id;
            touch->last[0] = f->x;
            touch->last[1] = f->y;
        }
    }
    const FreeCamFinger *move = touch->move >= 0 ? finger(fingers, count, touch->move) : NULL;
    if (move) {
        float reach = height * FREE_CAM_TOUCH_STICK;
        float x = (move->x - touch->from[0]) / reach, y = (move->y - touch->from[1]) / reach;
        float length = sqrtf(x * x + y * y);
        if (length > 1) { x /= length; y /= length; }
        out->move[0] += x;
        out->move[2] += y;
    }
    const FreeCamFinger *look = touch->look >= 0 ? finger(fingers, count, touch->look) : NULL;
    if (look) {
        out->look[0] += (look->x - touch->last[0]) / height * FREE_CAM_TOUCH_TURN;
        out->look[1] -= (look->y - touch->last[1]) / height * FREE_CAM_TOUCH_TURN;  // dragged upward looks up
        touch->last[0] = look->x;
        touch->last[1] = look->y;
    }
}
