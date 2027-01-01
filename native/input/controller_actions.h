#pragma once
#include "controller_rules.h"
// Input arrives on the platform UI thread. Game actions are dispatched in EventSystem.Update.
// BUNKER_PAD_HOST_BACK, added to PAD_BTN_B: the host delivers Back to the game itself (Escape on Windows and
// Linux), so only what Back does not reach is closed here (the pop-up over an item).
enum { BUNKER_PAD_CLEAR = 0, BUNKER_PAD_HOST_BACK = 0x40, BUNKER_PAD_KEY = 0x80 };
// A button press (PAD_BTN_*): its action on the current screen runs in the game within half a
// second or not at all. BUNKER_PAD_CLEAR drops what is waiting and resets walking and the selection.
// Added to BUNKER_PAD_KEY, the press is a keyboard key standing for the button (Windows and Linux): it
// acts in battles and menus whatever the "direct buttons" setting says, and means nothing in the field.
void bunker_pad_request(int button);
// A walking push is held on the movement stick: the game keeps a change of direction at walking pace.
void bunker_pad_walk(int held);
void bunker_pad_settings(const PadSettings *settings);
// Scrolls the list under (x, y) (shares of the screen from the bottom left; the ring's place), or the list
// on the screen when none is there: right and down are shares of what the list shows across and down, positive
// to the right and down. Each way the list scrolls takes its own amount; a list that scrolls only sideways
// takes down as right when right is 0 (the mouse wheel). Amounts add up until the game's next frame.
void bunker_pad_scroll(float x, float y, float right, float down);
// How the host's Backs (BUNKER_PAD_HOST_BACK) went: twice the number handled, plus 1 when the last one closed
// the pop-up over an item. A host that keeps its own Back from the game until it knows (Escape on Windows)
// reads it after a request: a Back that closed the pop-up is not also the game's Back.
unsigned bunker_pad_host_backs(void);
// What the game side last saw. screen: PAD_SCREEN_*. park: the cursor ring belongs at
// (park_x, park_y), as a share of the screen's width and height from the bottom left, to mark the selected character.
// walking: L3 has switched walking on. Asking also keeps the game side watching the screen.
// confirm: PAD_BTN_A has something to act on (a dialog's button, or the field's prompt), so a press of A
// with the ring at rest belongs to the game side and is not a tap.
// popover: the small window that explains an item is open; Back then closes it and nothing else.
typedef struct { int screen, park, walking; float park_x, park_y; int confirm, popover; } PadState;
void bunker_pad_state(PadState *out);
// Runs work at the start of every frame of the game, in every scene, on Unity's main thread.
void bunker_pad_each_frame(void (*work)(void));
// A page of Bunker's own over the game (the story's log, story_touch.c), all on Unity's thread. frame runs every frame,
// after the work above. While open says so the host sees a menu whose Back belongs to the page, the page gets B and
// the scrolling (as shares of what shows, down positive), and the game gets no press.
typedef struct {
    void (*frame)(void);
    int (*open)(void);
    void (*back)(void);
    void (*scroll)(float down);
} PadPage;
void bunker_pad_page(const PadPage *page);
void bunker_pad_prepare(void *(*resolve)(const char *));
// Mods > Startup. Read the setting before Unity starts. The iOS display
// ticker can drive the first frames before EventSystem.Update is installed.
void bunker_startup_load(const char *path);
int bunker_startup_frame(void);
// Apply the interface choices after the game updates its top row.
void bunker_startup_header(void *header);
void bunker_pad_install(void);
// For a host that cannot be hooked (the Windows and Linux players): call once per frame on the game's
// thread in place of bunker_pad_install. system: the current EventSystem, or NULL to have it looked up.
// covered: something lies over the game, so waiting presses are dropped and nothing is pressed.
void bunker_pad_frame(void *system, int covered);
