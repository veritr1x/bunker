// Pausing the story to read: a key or button, and the log while it is open. See story_pause.c.
#ifndef STORY_PAUSE_H
#define STORY_PAUSE_H

/** Loads the IL2CPP API. 0, or -1 when the game does not have the API (nothing pauses then). */
int story_pause_init(void *(*resolve)(const char *name), void (*log)(const char *message));

/** The pause key or button was pressed: pauses, or goes on. */
void story_pause_key(void);

/** The log (story_hud.c) opened or closed: the story waits while it is open. On Unity's thread. */
void story_pause_read(int open);

/** 1 while the game is paused by this. */
int story_pause_held(void);

/** 1 in a battle. Only once the game has shown a scene. */
int story_pause_battle(void);

/** Once a frame, on Unity's thread. story: the game shows its story or the field, not a battle or a menu. */
void story_pause_frame(int story);

#endif
