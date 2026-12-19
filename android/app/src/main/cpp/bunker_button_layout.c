#include "bunker_button_layout.h"

#include <math.h>

float bunker_row_gap(float available, float button_width, int buttons, float gap, float min_gap) {
    if (buttons < 2) return gap;
    float fits = (available - button_width * (float)buttons) / (float)(buttons - 1);
    if (fits >= gap) return gap;
    return fits > min_gap ? fits : min_gap;
}

float bunker_row_gap_keep(float own_gap, int own_buttons, float button_width, float min_gap) {
    if (own_buttons < 1) return own_gap;
    // (n + 1) buttons and n gaps as wide as the game's n buttons and n - 1 gaps.
    float gap = ((float)(own_buttons - 1) * own_gap - button_width) / (float)own_buttons;
    if (gap > own_gap) gap = own_gap;
    return gap > min_gap ? gap : min_gap;
}

int bunker_tap_allowed(int neighbour_enabled, int row_has_tap_event) {
    return neighbour_enabled && row_has_tap_event;
}
