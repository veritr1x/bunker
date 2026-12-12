#pragma once

#ifdef __cplusplus
extern "C" {
#endif
// Mobile entry points. The desktop adapters call the same battle, controls
// and scene code directly from the translated game.
void real_time_init(void *(*resolve)(const char *),void (*report)(const char *),const char *mods_path);
void real_time_frame(void);
void real_time_late(void *brain,int free_camera);
// The Android UI thread must know when to send B to the game instead of Back.
int real_time_active(void);
// On the Unity thread, return the standard button, or 0 if combat consumed it.
int real_time_pad(int button);
#ifdef __cplusplus
}
#endif
