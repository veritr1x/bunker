// Drawing above the screen's own resolution, chosen in Pod Programs › Display (render_supersample.c).
#pragma once

#include <stdint.h>

/** Loads the IL2CPP API through resolve; percent is 150 or 200 (anything else: nothing to do). Returns 0 or -1. */
int render_supersample_init(void *(*resolve)(const char *name), void (*log)(const char *message), int percent);

/**
 * Makes the game's screen-sized resolution percent of the screen's own and
 * sets it. Call on Unity's main thread once IL2CPP is up, each frame until it
 * returns non-zero: 1 done (or nothing to do), 0 the game isn't ready yet,
 * below 0 it can't (the game draws at the screen's own resolution).
 */
int render_supersample_apply(void);

/**
 * The size to draw at for a screen of width by height: percent of each side,
 * kept even, the longer side at most 8192 (the shape kept). A percent that is
 * not above 100 and at most 200, or a screen with no size, changes nothing.
 */
void render_supersample_size(int32_t *width, int32_t *height, int percent);
