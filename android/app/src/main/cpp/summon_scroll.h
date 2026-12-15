// DarkScrollRect saves the speed of the last OnDrag. LateUpdate applies it
// every frame, even when Unity stops sending moves for a stationary finger.
// Snap lists also allow their content to leave the viewport completely.
#pragma once
#include <math.h>

typedef struct {
    float finger_y;
    int sampled, missing;
} SummonDrag;

// Called once per LateUpdate during a banner drag. A pointer can disappear
// without OnEndDrag. Give the input module one frame to finish normally,
// then let the game's usual snap and selection callbacks take over.
static inline int summon_drag_ended(SummonDrag *drag, int pressed) {
    if (pressed) drag->missing = 0;
    else if (drag->missing) return 1;
    else drag->missing = 1;
    return 0;
}

// The stored speed is in content units/second, the pointer is in viewport
// units. Use the game's scaling for each new sample, just once, and limit
// the displacement to the available rows before the list recycles its tiles.
static inline float summon_drag_speed(SummonDrag *drag, float finger_y, float speed, float dt,
                                      float y, float spacing, int count) {
    int moved = !drag->sampled || finger_y != drag->finger_y;
    drag->finger_y = finger_y;
    drag->sampled = 1;
    if (!moved || drag->missing || !isfinite(finger_y) || !isfinite(speed) ||
        !(dt > 0) || !isfinite(dt) || !isfinite(y) || !(spacing > 0) || count < 2) return 0;
    float end = spacing * (count - 1);
    if (!isfinite(end)) return 0;
    if (speed > 0) return fminf(speed, fmaxf(end - y, 0) / dt);
    return fmaxf(speed, -fmaxf(y, 0) / dt);
}
