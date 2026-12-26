// The characters that follow the player above the game's 30 frames a second (follower_pace.c).
#pragma once

/**
 * Loads the IL2CPP API through resolve ("il2cpp_domain_get", ...) and, once the
 * game has started, finds the two distances the followers judge their
 * movement by. Returns 0, or -1 if the API is missing.
 */
int follower_pace_init(void *(*resolve)(const char *name), void (*log)(const char *message));

/** Unity's main thread, once a frame: elapsed is the frame's time in seconds. Does nothing until the distances are found. */
void follower_pace_frame(float elapsed);

/**
 * The squared distance that stands for the same speed in a frame of elapsed
 * seconds as the game's own does in 1/30 s. Frames that long or longer, and
 * no time, keep it.
 */
float follower_pace_limit(float squared, float elapsed);
