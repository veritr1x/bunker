// Menu fixes in the game's own code (menu_fixes.c).
#pragma once
#include <stdint.h>

/** Fixes the enhancement EXP preview, the Friends list after an accepted recommendation and the Hidden Stories season list in the loaded Global game library. Returns 0, or -1 if the library is unknown or can't be written. The Japanese game is left as it is. */
int menu_fixes_apply(uint8_t *base, int (*write_word)(uint32_t *address, uint32_t value));

typedef void *(*resource_load_fn)(void *path, void *type, void *method);
/** Returns a Loadout prefab, or NULL to continue with the game's normal resource request. */
void *loadout_try_prefab(uint8_t *path, void *type, resource_load_fn load);
