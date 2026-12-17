// Free camera: the setting, the camera's pose and how input moves it (no game or engine calls: tested on the host).
#ifndef FREE_CAM_POSE_H
#define FREE_CAM_POSE_H

#include <stddef.h>

/** free_cam.conf beside the saves: "enabled=on" allows the free camera (Pod Programs > Mods writes it). */
typedef struct {
    int enabled;
} FreeCamSettings;

void free_cam_parse(const char *text, FreeCamSettings *out);
/** Reads the file; all off when it is absent. 0, or -1 when it could not be read. */
int free_cam_load(const char *path, FreeCamSettings *out);

/** One frame of input, the same on every platform. */
typedef struct {
    float move[3];      // right, up, forward: each -1..1, held
    float look[2];      // degrees this frame: to the right, and downward
    float speed_steps;  // each step makes the camera a quarter faster (negative: slower)
    float zoom;         // degrees of field of view this frame (negative: narrower)
    int fast;           // held: four times the speed
} FreeCamInput;

/** Unity's left-handed, Y-up space: yaw about Y, pitch about X (positive looks down), in degrees. */
typedef struct {
    float position[3];
    float yaw, pitch;
    float fov;    // vertical, degrees
    float speed;  // units a second
} FreeCamPose;

typedef enum {
    FREE_CAM_OFF, FREE_CAM_FLY, FREE_CAM_RELATIVE, FREE_CAM_FIXED,
    FREE_CAM_AUTOMATA  // NieR:Automata's third-person camera on the character (free_cam_automata.h)
} FreeCamMode;

/** Zero on entry to a scene. The camera buttons fade after a tap or mode change. */
typedef struct {
    FreeCamMode mode;
    float shown_at;
    int started, fingers;
} FreeCamHud;

float free_cam_hud_alpha(FreeCamHud *hud, float seconds, FreeCamMode mode, int clicked, int fingers);

// Attach to the character's ground frame. Animation of the head, spine and feet
// must not change the framing, roll the horizon or shake the shot.
typedef struct {
    float position[3];
    float yaw;
} FreeCamAnchor;

typedef struct {
    FreeCamPose shot;
    FreeCamAnchor origin;
} FreeCamAttachment;

/** TURN eases the orbit and the look together. Initialise to the subject's
 * heading and zero angular speed on every attachment. */
typedef struct {
    float yaw, speed;
} FreeCamTurn;

float free_cam_turn_step(FreeCamTurn *turn, float heading, float seconds);

/** Heading about world up, in degrees, from a Unity rotation (x, y, z, w). */
float free_cam_heading(const float rotation[4]);
/** Rebuild from the original shot every frame, even after many complete turns. */
void free_cam_follow_pose(FreeCamPose *out, const FreeCamAttachment *attachment, const FreeCamAnchor *now, FreeCamMode mode);

#define FREE_CAM_SPEED 3.0f
#define FREE_CAM_SPEED_MIN 0.05f
#define FREE_CAM_SPEED_MAX 200.0f
#define FREE_CAM_FOV_MIN 5.0f
#define FREE_CAM_FOV_MAX 120.0f
#define FREE_CAM_PITCH_MAX 89.0f

/** The pose a camera at this place, with this rotation (x, y, z, w) and field of view, starts from. */
void free_cam_pose_from(FreeCamPose *pose, const float position[3], const float rotation[4], float fov);
/** Moves the pose by one frame of input over `seconds` (clamped to a tenth of a second). */
void free_cam_pose_step(FreeCamPose *pose, const FreeCamInput *input, float seconds);
/** The pose's rotation as Unity's quaternion (x, y, z, w). */
void free_cam_pose_rotation(const FreeCamPose *pose, float out[4]);

/** A controller as one frame of input, on the phones: the left stick moves, the right stick looks, the triggers
 * sink (left) and rise (right). Sticks are -1..1 past their dead zone, to the right and upward positive;
 * triggers 0..1; `seconds` is the frame's time. */
void free_cam_pad_input(FreeCamInput *out, const float left[2], const float right[2], float lt, float rt, int fast,
                        float seconds);

/** Flying by touch, on the phones. A finger that goes down on the left half of the screen is a stick: where it
 * is from where it went down moves the camera (upward is forward). One that goes down on the right half looks:
 * the camera turns as it is dragged. One finger of each at a time; others are not the camera's. */
typedef struct {
    int id;      // Unity's fingerId
    float x, y;  // screen pixels from the bottom left
} FreeCamFinger;
typedef struct {
    int move, look;    // the finger ids, or -1
    float from[2];     // where the moving finger went down
    float last[2];     // where the looking finger was at the last frame
} FreeCamTouch;
/** A full push of the stick, as a share of the screen's height. */
#define FREE_CAM_TOUCH_STICK 0.15f
/** Degrees turned by a drag as long as the screen is high. */
#define FREE_CAM_TOUCH_TURN 150.0f

void free_cam_touch_reset(FreeCamTouch *touch);
/** Adds what the fingers now down (not lifted this frame) ask to `out`: the move's right and forward, and the look. */
void free_cam_touch_step(FreeCamTouch *touch, const FreeCamFinger *fingers, int count, float width, float height,
                         FreeCamInput *out);

#endif
