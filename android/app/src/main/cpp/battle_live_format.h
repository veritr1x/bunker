// The live battle values the game's process writes for the second screen
// (battle_live.c), as one line of JSON. No game code here: the host test
// (android/tools/test_battle_live.py) builds this file alone.
#ifndef BATTLE_LIVE_FORMAT_H
#define BATTLE_LIVE_FORMAT_H

#include <stddef.h>

#define BATTLE_LIVE_PARTY 3
#define BATTLE_LIVE_SKILLS 3
#define BATTLE_LIVE_ENEMIES 8
#define BATTLE_LIVE_NAME 64     // bytes of UTF-8, with the 0
#define BATTLE_LIVE_JSON 8192   // room for the fullest battle, every name all escapes

typedef struct {
    int cool, max;  // the game's cooldown counts up to max: ready when cool >= max
} BattleLiveSkill;

typedef struct {
    char name[BATTLE_LIVE_NAME];
    int character;  // the game's CharacterId (party only)
    int hp, max;
    int alive;
    int skill_count;
    BattleLiveSkill skills[BATTLE_LIVE_SKILLS];  // party only
} BattleLiveActor;

typedef struct {
    long long t;      // unix time, milliseconds
    int wave, waves;  // the wave being fought, and how many there are
    int end;          // the game's BattleEndType: 0 not over, 1 win, 2 lose, 3 retire
    int paused;
    int party_count;
    BattleLiveActor party[BATTLE_LIVE_PARTY];
    int enemy_count;
    BattleLiveActor enemies[BATTLE_LIVE_ENEMIES];
} BattleLive;

/** Writes the state as one line of JSON, with its 0. Returns the length, or -1 when it does not fit in size
 * (nothing is written at or past out[size]). Counts past the limits above are cut to them. */
int battle_live_format(const BattleLive *state, char *out, size_t size);

/** The end to report, from the game's BattleEndType: the game sets "win" when a wave is won and leaves it set
 * while the next waves are fought, so a win counts only on the last wave with no opponent alive. A loss or a
 * retreat counts as it is; a value the game does not have is 0. */
int battle_live_end(int game_end, int wave, int waves, int enemies_alive);

#define BATTLE_LIVE_SEEN 64

/** The fighters read so far in one reading of a battle. */
typedef struct {
    int count;
    const void *met[BATTLE_LIVE_SEEN];
} BattleLiveSeen;

/** 1 when the fighter was met before in this reading (the game keeps the same fighters in each wave's party), when
 * it is NULL, or when there is no room to remember more; else 0, and it is remembered. */
int battle_live_seen(BattleLiveSeen *seen, const void *fighter);

/** Copies a name of the game's (UTF-16, length units) as UTF-8 with its 0, cut between characters to fit size.
 * Half of a surrogate pair is left out. Returns the bytes written, without the 0. */
size_t battle_live_utf8(const unsigned short *text, int length, char *out, size_t size);

#endif
