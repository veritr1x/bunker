// The story's pause and log buttons beside the game's SKIP, and the log they open. See story_hud.c.
#ifndef STORY_HUD_H
#define STORY_HUD_H

// What the player's own input layer saw this frame, before the game does.
typedef struct {
    float x, y;      // the pointer, in pixels from the bottom left
    int width, height;
    float seconds;   // since the last frame
    int press, held; // the mouse button or finger: went down now, is down
    int back;        // Esc or B went down now
    int buttons;     // any key or button a closed log must not hand to the game is still down
    int finger;      // the pointer is a finger: the lines go on after a flick
    int vertical;    // the arrow keys, W and S, the D-pad and the stick: 1 up, -1 down
    float inset;     // pixels a phone's camera takes at the sides
} StoryHudInput;

/** Loads the IL2CPP API and names two files beside the save: the lines to show (dialogue.log), and Pod Programs' choice of
    buttons (story_buttons.conf, from Mods). 0, or -1 when the game does not have the API (there are no buttons then). After
    story_pause_init. */
int story_hud_init(void *(*resolve)(const char *name), void (*log)(const char *message), const char *lines, const char *hidden);

/** Each frame, on Unity's thread, before the game reads its input. 1: the log is open, and the game gets none of it. */
int story_hud_input(const StoryHudInput *input);
/** The story's buttons are beside SKIP or AUTO now, also while those are out of view. */
int story_hud_shown(void);
/** The mouse wheel's notches this frame, up positive, while the log is open. */
void story_hud_wheel(float notches);

/** Once a frame, on Unity's thread, before story_pause_frame. story: as there. */
void story_hud_frame(int story);

#endif
