// See map_live_format.h.
#include "map_live_format.h"

#include <math.h>
#include <stdio.h>

void map_live_step(MapLive *state, float x, float y, float z) {
    if (!isfinite(x) || !isfinite(y) || !isfinite(z)) {
        state->seen = 0;
        return;
    }
    if (!state->seen || hypotf(hypotf(x - state->x, z - state->z), y - state->y) > MAP_LIVE_JUMP) {
        state->facing = 0;
        state->from_x = x;
        state->from_z = z;
    } else {
        float east = x - state->from_x, north = z - state->from_z;
        if (hypotf(east, north) >= MAP_LIVE_STEP) {
            float yaw = atan2f(east, north) * 180.0f / 3.14159265358979f;
            state->yaw = yaw < 0 ? yaw + 360.0f : yaw;
            state->facing = 1;
            state->from_x = x;
            state->from_z = z;
        }
    }
    state->seen = 1;
    state->x = x;
    state->y = y;
    state->z = z;
}

int map_live_format(const MapLive *state, char *out, size_t size) {
    if (!state->seen || !size) return -1;
    int length;
    if (state->facing)
        length = snprintf(out, size, "{\"t\":%lld,\"x\":%.3f,\"y\":%.3f,\"z\":%.3f,\"yaw\":%.1f}", state->t,
                          (double)state->x, (double)state->y, (double)state->z, (double)state->yaw);
    else
        length = snprintf(out, size, "{\"t\":%lld,\"x\":%.3f,\"y\":%.3f,\"z\":%.3f,\"yaw\":null}", state->t,
                          (double)state->x, (double)state->y, (double)state->z);
    return length < 0 || (size_t)length >= size ? -1 : length;
}
