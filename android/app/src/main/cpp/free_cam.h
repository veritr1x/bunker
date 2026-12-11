// Free camera: the player flies the scene's camera (the 3D Viewer, the story's 3D scenes), on Android, iOS and
// the desktop players, which build this file too.
#ifndef FREE_CAM_H
#define FREE_CAM_H

#include "free_cam_pose.h"

/** Loads the setting and, with hook set, hooks the camera's driver once IL2CPP is up (on a thread); 0, or -1 when
 * the API is missing. With hook 0 the host drives it: free_cam_prepare, then free_cam_late each frame. */
int free_cam_init(void *(*resolve)(const char *name), void (*log)(const char *message), const char *settings_path,
                  int hook);
/** For a host that does not hook, on Unity's thread once the game's assemblies are loaded: finds the engine's
 * methods; 0, or -1 when one is missing. */
int free_cam_prepare(void);
/** CinemachineBrain.LateUpdate's MethodInfo once prepared, for the host to know the call by. */
void *free_cam_late_method(void);
/** For a host that does not hook: after each CinemachineBrain.LateUpdate, with that brain. */
void free_cam_late(void *brain);
/** 1 when the setting allows the free camera (free_cam.conf, read again here). Main thread. */
int free_cam_allowed(void);
/** Switches the free camera on or off; it stays off when the setting does not allow it. Unity's thread. */
void free_cam_toggle(void);
void free_cam_set(int on);
/** The same switch from any thread: it is thrown on Unity's thread at the camera's next update. */
void free_cam_request_toggle(void);
/** 1 while the player flies the camera: the game's own movement and camera gestures are not for it then. */
int free_cam_active(void);
/** Whether the camera is also flown by touch (the phones; free_cam_pose.h says how). Before the camera is on. */
void free_cam_touch(int fly);
/** A controller on the phones, from any thread: the sticks (right and upward positive, past their dead zone),
 * the triggers and whether the fast button is held, for a frame of `seconds`. Send it each frame while the
 * camera is flown, and once more with everything at rest. */
void free_cam_pad(const float left[2], const float right[2], float lt, float rt, int fast, float seconds);
/** This frame's input, from any thread: held values replace the last ones, the per-frame amounts add up until a
 * frame uses them. */
void free_cam_input(const FreeCamInput *input);

#endif
