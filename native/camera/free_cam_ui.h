// Free camera: the CAM button in the scenes (free_cam_ui.c), for Android, iOS and the desktop players.
#ifndef FREE_CAM_UI_H
#define FREE_CAM_UI_H

/** Resolves IL2CPP's functions; 0, or -1 when the API is missing (then there is no button). */
int free_cam_ui_init(void *(*resolve)(const char *name), void (*log)(const char *message));
/** Finds the game's classes. Unity's thread, once IL2CPP has finished starting. */
void free_cam_ui_ready(void);
/** On Unity's thread, handle taps and show the camera controls briefly after each interaction. */
void free_cam_ui_frame(int allowed);

#endif
