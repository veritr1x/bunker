// Live battle values for the second screen (Android): while the second screen
// is open, the fight's HP, cooldowns and wave are written to a file beside the
// saves a few times a second. See battle_live.c.
#ifndef BATTLE_LIVE_H
#define BATTLE_LIVE_H

/** Where the second screen's marker is (saves/second.on, there while it is open) and where the values go
 * (saves/battle.now). Before battle_live_init. */
void battle_live_paths(const char *marker, const char *target);
/** Takes the game's IL2CPP API; 0, or -1 when it is missing (nothing is ever written then). */
int battle_live_init(void *(*resolve)(const char *name), void (*log)(const char *message));
/** Each battle frame, on Unity's thread, with the battle's record (FieldBattle), or NULL when there is none.
 * Only reads the game. */
void battle_live_tick(void *battle);

#endif
