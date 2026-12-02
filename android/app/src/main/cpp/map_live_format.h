// The player's place the game's process writes for the second screen's map
// (map_live.c), as one line of JSON, and the facing worked out from how the
// character moved. No game code here: the host test
// (android/tools/test_map_live.py) builds this file alone.
#ifndef MAP_LIVE_FORMAT_H
#define MAP_LIVE_FORMAT_H

#include <stddef.h>

#define MAP_LIVE_JSON 160    // room for the longest line
#define MAP_LIVE_STEP 0.1f   // the character has turned its way once it is this far (level units) from where it last did
#define MAP_LIVE_JUMP 15.0f  // further than this between two readings is no walk: another level, or a warp

typedef struct {
    long long t;            // unix time, milliseconds
    int seen;               // a place was read
    float x, y, z;          // the place, in the level's units (x east, y up, z north)
    int facing;             // yaw is known
    float yaw;              // degrees, 0 north (along z), 90 east (along x)
    float from_x, from_z;   // where the facing was last worked out
} MapLive;

/** Takes the place read now. The game keeps no facing where the place is read from, so it is the way from where
 * the character last turned to here, once that is MAP_LIVE_STEP long; a jump forgets it. A place that is no number
 * leaves nothing to write. */
void map_live_step(MapLive *state, float x, float y, float z);

/** Writes the place as one line of JSON, with its 0: {"t","x","y","z","yaw" (null until known)}. Returns the
 * length, or -1 when nothing was read or it does not fit in size (nothing is written at or past out[size]). */
int map_live_format(const MapLive *state, char *out, size_t size);

#endif
