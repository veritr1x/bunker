// Battle mods (every battle's: the Arena, quests, the story): the settings file and the rules the battle hook applies
// each frame (battle_mods.c). No game code here, so the host tests build it
// (android/tests/test_battle_mods.py).
#ifndef BATTLE_MODS_SETTINGS_H
#define BATTLE_MODS_SETTINGS_H

#include <stddef.h>

// The three work in every battle the game works out on the device; each is off until the player turns it on
// (a scripted fight may count on a defeat or on an enemy surviving a hit).
// An absent disabled flag keeps the button and existing preferences working on upgrade.
typedef struct { int no_death, one_hit, zero_cooldown, disabled; } BattleMods;

// How a real-time battle is watched (the styles themselves are native/real_time/real_time_camera.h's).
enum { BATTLE_CAMERA_CINEMATIC, BATTLE_CAMERA_TACTICAL, BATTLE_CAMERA_ORIGINAL, BATTLE_CAMERAS };

// No death raises the player's max and current HP to this; far below
// INT32_MAX, so the game's arithmetic cannot overflow.
#define BATTLE_MODS_HUGE_HP 1000000000
// The max HP of a team's filler slots (actors that are not characters).
#define BATTLE_MODS_FILLER_HP 1234567890

/** key=on|off lines (no_death, one_hit, zero_cooldown, disabled); a value other than on is off. Other keys are skipped: the
 * story line of an older file, from when the mods were the Arena's unless asked for, changes nothing. */
void battle_mods_parse(const char *text, BattleMods *out);
/** The three choices and optional disabled flag. Returns the length written or -1 if buf is too small. */
int battle_mods_format(const BattleMods *mods, char *buf, size_t len);
/** All off and -1 when the file is missing or unreadable. */
int battle_mods_load(const char *path, BattleMods *out);
/** Written to path.tmp and renamed over path, so a cut write leaves the old file; 0 or -1. */
int battle_mods_save(const char *path, const BattleMods *mods);

// The camera style has its own file: Pod Programs writes the settings file whole, with the keys it knows.
#define BATTLE_CAMERA_FILE "real_time_camera.conf"
/** The camera=cinematic|tactical|original line; Cinematic when there is none or its value is another. */
int battle_camera_parse(const char *text);
/** The word a style is saved as. */
const char *battle_camera_word(int camera);
/** The style after this one: Original, Cinematic, Tactical, round and round. */
int battle_camera_next(int camera);
int battle_camera_load(const char *path);
/** As battle_mods_save. */
int battle_camera_save(const char *path, int camera);

int battle_mods_is_filler(int max_hp);
/** The player's max HP: huge while No death is on, else the character's own. */
int battle_mods_player_max(int no_death, int real_max);
/** The player's current HP: huge while No death is on; once off, no more than the character's own max. */
int battle_mods_player_hp(int no_death, int hp, int real_max);
/** An opponent's HP: held at 1 while One hit is on, so any hit defeats them. */
int battle_mods_opponent_hp(int one_hit, int hp);
/** A skill's cooldown, which counts up to max (ready): max while Zero cooldown is on. */
int battle_mods_cooltime(int zero_cooldown, int current, int max);

/** Whether a player character's HP is to be changed this frame: while No death is on, or to undo its raised max. */
int battle_mods_player_touch(int no_death, int max);
/** Two party hashes match only when the game gave both (an absent hash never matches, whatever stands in for it). */
int battle_mods_same_party(int a_found, int a, int b_found, int b);

// The BATTLE MODS popup's life (battle_mods_ui.c), kept here so the host tests cover it: it is opened, dressed once
// when the game's dialog appears, open until that dialog closes, and the battle's pause is always let go of when
// it ends, however it ends (closed, refused, another battle, or never shown).
enum { BATTLE_MODS_POPUP_CLOSED, BATTLE_MODS_POPUP_OPENING, BATTLE_MODS_POPUP_OPEN };
enum { BATTLE_MODS_POPUP_KEEP, BATTLE_MODS_POPUP_DRESS, BATTLE_MODS_POPUP_RELEASE };
typedef struct { int state, frames, dress_tried; } BattleModsPopup;
/** The popup was asked for: OPENING. */
void battle_mods_popup_open(BattleModsPopup *p);
/** One HUD frame: failed (the UI gave up), same_battle (the battle it paused is still the one running),
 * dialog_found (the game's dialog is there), dialog_open (it has not closed). What to do: KEEP, DRESS (once), or
 * RELEASE (let go of the pause; the popup is CLOSED). */
int battle_mods_popup_step(BattleModsPopup *p, int failed, int same_battle, int dialog_found, int dialog_open);
/** After DRESS: ok makes it OPEN; otherwise it is CLOSED and the caller lets go of the pause. */
void battle_mods_popup_dressed(BattleModsPopup *p, int ok);

#endif
