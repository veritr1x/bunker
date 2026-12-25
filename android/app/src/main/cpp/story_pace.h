// The pace of story text above the game's 30 frames a second (story_pace.c).
#pragma once

/**
 * Loads the IL2CPP API through resolve ("il2cpp_domain_get", ...) and, once the
 * game has started, takes over the story text's Update so letters come no
 * faster than at 30 frames a second. Returns 0, or -1 if the API is missing.
 */
int story_pace_init(void *(*resolve)(const char *name), void (*log)(const char *message));

/** What story_pace.c keeps for the texts on screen, for its tests. */
#define STORY_PACE_TEXTS 8
#define STORY_PACE_FRAME (1 / 30.f)  // the shortest time between two letters of a text
typedef struct {
    void *text[STORY_PACE_TEXTS];
    float since[STORY_PACE_TEXTS];  // time since the text's last letter, less what that letter used
    unsigned next;
} StoryPace;

/** elapsed is the frame's unscaled time. 1 when this update comes too soon after the text's last letter. */
int story_pace_hold(StoryPace *pace, void *text, float elapsed);
/** The update that just ran showed a letter. What is left over counts toward the next letter, never toward two. */
void story_pace_shown(StoryPace *pace, void *text);
