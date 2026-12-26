// Mama's notice dots kept on the notice (notice_dots.c).
#pragma once

/** Loads the IL2CPP API through resolve ("il2cpp_domain_get", ...); log gets what changed. Returns 0 or -1. */
int notice_dots_init(void *(*resolve)(const char *name), void (*log)(const char *message));

/** Call once a frame on Unity's main thread, once the game's code has loaded. */
void notice_dots_tick(void);
