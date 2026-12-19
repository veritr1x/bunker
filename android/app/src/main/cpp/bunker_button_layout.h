// The in-game Bunker button's rules (bunker_button.c), kept apart so they can
// be tested on a computer (android/tools/test_bunker_button.py).
#pragma once

// The gap between the top row's buttons so that `buttons` of `button_width`
// fit in `available`: `gap` when they already fit, otherwise the largest gap
// that fits, but never less than `min_gap` (the game's own buttons keep their
// size).
float bunker_row_gap(float available, float button_width, int buttons, float gap, float min_gap);

// The next gap to try, from the gap now and the gap that would fit with the row
// as it now stands (fits; the room left of the counters, less the buttons, per
// gap), and the same from the try before (have_last). The game lays some
// counters out from the row's left edge, so widening the row makes room and
// narrowing it takes room away: a fit that only follows `fits` creeps a little
// each time. The second try sees how the room follows the gap and goes
// straight to where it settles: `full` when the room moves with the row (no gap
// makes room). Never above `full` nor below `min_gap`.
float bunker_row_gap_settle(float gap, float fits, float last_gap, float last_fits, int have_last, float full, float min_gap);

// The Bunker button opens the launcher only while the game lets the row be
// tapped: its neighbour is enabled and the row has its tap events.
int bunker_tap_allowed(int neighbour_enabled, int row_has_tap_event);
