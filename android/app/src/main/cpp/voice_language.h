// The voice language for a new player (voice_language.c), for Android and iOS
// (the iOS launcher builds this file too).
#ifndef VOICE_LANGUAGE_H
#define VOICE_LANGUAGE_H

/**
 * Loads the IL2CPP API through resolve and, once per device (marker_path is written when the voice
 * screen opens), readies the step. With start, a thread waits for the game's assemblies and hooks
 * EventSystem.Update; without it, the host calls voice_language_prepare and then
 * voice_language_frame each frame itself. 0, or -1 when the API is missing.
 */
int voice_language_init(void *(*resolve)(const char *name), void (*log)(const char *message), const char *marker_path, int start);
/** Finds what the step uses in the game; after IL2CPP has loaded the assemblies. 0, or -1. */
int voice_language_prepare(void);
/** One frame of the step, on Unity's main thread. */
void voice_language_frame(void);

#endif
