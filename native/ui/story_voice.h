// Plays a voice of the story again, for the log in the game (story_hud.c). See story_voice.c.
#ifndef STORY_VOICE_H
#define STORY_VOICE_H

enum { STORY_VOICE_SILENT, STORY_VOICE_LOADING, STORY_VOICE_PLAYING };

/** Loads the IL2CPP API. 0, or -1 when the game does not have it: no voice plays then. */
int story_voice_init(void *(*resolve)(const char *name), void (*log)(const char *message));

// The rest on Unity's thread.

/** Whether the game has this voice. path: as story_log.c keeps it. */
int story_voice_has(const char *path);
/** Loads and plays it, instead of the one that plays now. 0 when it cannot. */
int story_voice_play(const char *path);
void story_voice_stop(void);
/** Once a frame. now: Unity's clock, in seconds. What the voice last asked for does. */
int story_voice_frame(float now);

#endif
