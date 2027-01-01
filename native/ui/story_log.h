// The story's dialogue, kept for the log in the game (story_hud.c). See story_log.c.
#ifndef STORY_LOG_H
#define STORY_LOG_H

/** Loads the IL2CPP API and names the file to write (dialogue.log beside the save), cut short when it has grown.
    0, or -1 when the game does not have the API (nothing is written then). */
int story_log_init(void *(*resolve)(const char *name), void (*log)(const char *message), const char *path);

/** From the hook on EventMessageTextPlayer.Update, with that object. Reads memory only, never calls the game. */
void story_log_text(void *player);

/** Once a frame, on Unity's thread. */
void story_log_tick(void);

#endif
