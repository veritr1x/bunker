#include "bunker_button_layout.h"

#include <math.h>

float bunker_row_gap(float available, float button_width, int buttons, float gap, float min_gap) {
    if (buttons < 2) return gap;
    float fits = (available - button_width * (float)buttons) / (float)(buttons - 1);
    if (fits >= gap) return gap;
    return fits > min_gap ? fits : min_gap;
}

float bunker_row_gap_settle(float gap, float fits, float last_gap, float last_fits, int have_last, float full, float min_gap) {
    float next = fits;
    if (have_last && fabsf(gap - last_gap) > 1e-4f) {
        // How the gap that fits changed with the gap: -1 when the room is fixed,
        // 0 when the counters move with the row (the room grows as it widens).
        float slope = ((fits - gap) - (last_fits - last_gap)) / (gap - last_gap);
        next = slope > -0.05f ? full : gap - (fits - gap) / slope;
    }
    if (next > full) next = full;
    return next > min_gap ? next : min_gap;
}

int bunker_tap_allowed(int neighbour_enabled, int row_has_tap_event) {
    return neighbour_enabled && row_has_tap_event;
}
