#pragma once
// Controller rules shared by Android (PadInput.java) and iOS (LunarPad.m): which action a button
// has on each screen, the settings file (tools/controller.conf, written by Pod Programs' Controller
// page), and the numbers both platforms use. No game or platform dependency: tested on the host.
enum { PAD_SCREEN_FIELD, PAD_SCREEN_BATTLE, PAD_SCREEN_MENUS };
enum { PAD_BTN_NONE, PAD_BTN_X, PAD_BTN_Y, PAD_BTN_B, PAD_BTN_LB, PAD_BTN_RB, PAD_BTN_LT, PAD_BTN_RT,
       PAD_BTN_L3, PAD_BTN_R3, PAD_BTN_MENU, PAD_BTN_DPAD_UP, PAD_BTN_DPAD_RIGHT, PAD_BTN_A, PAD_BTN_DPAD_LEFT, PAD_BTN_DPAD_DOWN,
       PAD_BTN_COUNT };
enum { PAD_ACT_NONE, PAD_ACT_SKIP, PAD_ACT_BACK, PAD_ACT_AUTO_RUN, PAD_ACT_WALK_TOGGLE,
       PAD_ACT_SKILL_1, PAD_ACT_SKIP_OR_SKILL_2, PAD_ACT_OWN_SKILL, PAD_ACT_COMPANION,
       PAD_ACT_PREV_ALLY, PAD_ACT_NEXT_ALLY, PAD_ACT_NEXT_TARGET, PAD_ACT_BATTLE_AUTO,
       PAD_ACT_BATTLE_SPEED, PAD_ACT_BATTLE_MENU, PAD_ACT_PREV_TAB, PAD_ACT_NEXT_TAB, PAD_ACT_MENU, PAD_ACT_CONFIRM };

// cursor_speed and dead_zone multiply the platform's own values; the rest are switches.
typedef struct { float cursor_speed, dead_zone; int direct_buttons, walk_toggle, touchpad, ring_fade, gamepad; } PadSettings;
void pad_settings_defaults(PadSettings *s);
// key=value lines; unknown keys and values keep the default.
void pad_settings_parse(const char *text, PadSettings *s);
// 0, or -1 when the file cannot be read (defaults are set either way).
int pad_settings_load(const char *path, PadSettings *s);

// The action of a button on a screen; PAD_ACT_NONE for a press that means nothing there.
int pad_action(int screen, int button, const PadSettings *s);
// 1 once when a trigger passes half travel; armed again only below a quarter.
int pad_trigger(int *armed, float value);
// The next living entry from current in direction step (+1, -1), wrapping; step 0 keeps current
// when it is alive and otherwise takes the next living one. -1 when none is alive.
int pad_next_alive(const unsigned char *alive, int count, int current, int step);
int pad_wrap(int index, int count, int step);
// The cursor ring: full for 0.8 s after the last aim, gone at 1.0 s. With fade off, always full.
float pad_ring_opacity(float seconds_since_aim, int fade);
// The ring is at rest (a second since the last aim, drawn or not): A then confirms a dialog or uses the
// field's prompt when there is one, in place of a tap where the ring was left.
int pad_ring_idle(float seconds_since_aim);
// How far the movement finger may push while walking: 0.35 cm, which the game reads as a walk.
float pad_walk_radius(float dpi);
void pad_walk_limit(float ox, float oy, float *x, float *y, float radius);
