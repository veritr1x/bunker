// Where the player's character is in the level, written for the second
// screen's Map tab. See map_live.c.
#ifndef MAP_LIVE_H
#define MAP_LIVE_H

/** The second screen's marker file and the file to write (saves/map.now); before map_live_init. */
void map_live_paths(const char *marker, const char *target);

/** Loads the IL2CPP API. 0, or -1 when the game does not have it (nothing is written then). */
int map_live_init(void *(*resolve)(const char *name), void (*log)(const char *message));

/** Once a frame, on Unity's thread. */
void map_live_tick(void);

#endif
