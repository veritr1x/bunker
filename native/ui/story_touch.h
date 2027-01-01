// The story's log and pause on the phones and the Switch, with touch and a controller. See story_touch.c.
#ifndef STORY_TOUCH_H
#define STORY_TOUCH_H

/** Loads the IL2CPP API. folder: where the saves are (dialogue.log and story_buttons.conf go there). After
    bunker_button_init, whose frames it runs in. 0, or -1 when the game does not have the API (there are no buttons then). */
int story_touch_init(void *(*resolve)(const char *name), void (*log)(const char *message), const char *folder);

#endif
