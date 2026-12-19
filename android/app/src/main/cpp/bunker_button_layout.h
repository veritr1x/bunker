// The in-game Bunker button's rules (bunker_button.c), kept apart so they can
// be tested on a computer (android/tools/test_bunker_button.py).
#pragma once

// The gap between the top row's buttons so that `buttons` of `button_width`
// fit in `available`: `gap` when they already fit, otherwise the largest gap
// that fits, but never less than `min_gap` (the game's own buttons keep their
// size).
float bunker_row_gap(float available, float button_width, int buttons, float gap, float min_gap);

// The row's gap with the Bunker button added: the row keeps the width the game
// gave its own buttons (own_buttons shown, own_gap apart), so the counters laid
// out beside it stay where the game puts them. Worked out from the row alone,
// never from where the counters are: those follow the row a frame or more
// later, and fitting against them made the row hunt back and forth.
float bunker_row_gap_keep(float own_gap, int own_buttons, float button_width, float min_gap);

// The Bunker button opens the launcher only while the game lets the row be
// tapped: its neighbour is enabled and the row has its tap events.
int bunker_tap_allowed(int neighbour_enabled, int row_has_tap_event);
