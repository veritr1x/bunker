// The rule behind Mama's notice dots (notice_dots.c), kept apart so it can be
// tested on a computer (android/tools/test_notice_dots.py).
#pragma once

// Which of `count` dots to show when only `slots` fit: the first one shown.
// The active dot stays one in from an edge that has more dots beyond it, so
// the next notice in either direction is always on screen. The window moves
// as little as it can from `first` (the last first shown, or -1), and jumps to
// the start or the end when the active dot wraps. With count <= slots, 0.
int notice_dots_first(int count, int active, int slots, int first);

// How many dots fit in `width`, `step` apart, keeping a place at each end for
// an arrow: at least 3, and 0 when there is nothing to measure.
int notice_dots_slots(float width, float step);
