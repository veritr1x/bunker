#include "controller_rules.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

void pad_settings_defaults(PadSettings *s) {
    *s = (PadSettings){1.0f, 1.0f, 1, 1, 1, 1, 1};
}
static int same(const char *text, size_t length, const char *word) {
    return strlen(word) == length && !memcmp(text, word, length);
}
static void choose(const char *value, size_t length, PadSettings *s, const char *key, size_t key_length) {
    static const struct { const char *name; float value; } speeds[] = {{"slow", .6f}, {"normal", 1}, {"fast", 1.6f}},
                                                        zones[] = {{"small", .6f}, {"normal", 1}, {"large", 1.5f}};
    if (same(key, key_length, "cursor_speed")) {
        for (int i = 0; i < 3; i++) if (same(value, length, speeds[i].name)) s->cursor_speed = speeds[i].value;
        return;
    }
    if (same(key, key_length, "dead_zone")) {
        for (int i = 0; i < 3; i++) if (same(value, length, zones[i].name)) s->dead_zone = zones[i].value;
        return;
    }
    int *flag = same(key, key_length, "gamepad") ? &s->gamepad
              : same(key, key_length, "direct_buttons") ? &s->direct_buttons : same(key, key_length, "walk_toggle") ? &s->walk_toggle
              : same(key, key_length, "touchpad") ? &s->touchpad : same(key, key_length, "ring_fade") ? &s->ring_fade : NULL;
    if (!flag) return;
    if (same(value, length, "on")) *flag = 1;
    else if (same(value, length, "off")) *flag = 0;
}
static void trim(const char **start, const char **end) {
    while (*start < *end && (**start == ' ' || **start == '\t')) ++*start;
    while (*end > *start && ((*end)[-1] == ' ' || (*end)[-1] == '\t' || (*end)[-1] == '\r')) --*end;
}
void pad_settings_parse(const char *text, PadSettings *s) {
    pad_settings_defaults(s);
    while (text && *text) {
        const char *end = strchr(text, '\n'), *line_end = end ? end : text + strlen(text);
        const char *equals = memchr(text, '=', (size_t)(line_end - text));
        if (equals) {
            const char *key = text, *key_end = equals, *value = equals + 1, *value_end = line_end;
            trim(&key, &key_end);
            trim(&value, &value_end);
            choose(value, (size_t)(value_end - value), s, key, (size_t)(key_end - key));
        }
        text = end ? end + 1 : line_end;
    }
}
int pad_settings_load(const char *path, PadSettings *s) {
    char text[4096];
    pad_settings_defaults(s);
    FILE *file = path ? fopen(path, "rb") : NULL;
    if (!file) return -1;
    size_t count = fread(text, 1, sizeof text - 1, file);
    int whole = feof(file);
    fclose(file);
    // A file longer than the buffer: stop at the last whole line read.
    if (!whole) while (count && text[count - 1] != '\n') --count;
    text[count] = 0;
    pad_settings_parse(text, s);
    return 0;
}

int pad_action(int screen, int button, const PadSettings *s) {
    // The approved layout: one row per button, one column per screen.
    static const unsigned char layout[PAD_BTN_COUNT][3] = {
        [PAD_BTN_X] = {PAD_ACT_AUTO_RUN, PAD_ACT_SKILL_1, PAD_ACT_NONE},
        [PAD_BTN_Y] = {PAD_ACT_SKIP, PAD_ACT_SKIP_OR_SKILL_2, PAD_ACT_SKIP},
        [PAD_BTN_B] = {PAD_ACT_BACK, PAD_ACT_BACK, PAD_ACT_BACK},
        [PAD_BTN_LB] = {PAD_ACT_NONE, PAD_ACT_PREV_ALLY, PAD_ACT_PREV_TAB},
        [PAD_BTN_RB] = {PAD_ACT_NONE, PAD_ACT_NEXT_ALLY, PAD_ACT_NEXT_TAB},
        [PAD_BTN_LT] = {PAD_ACT_NONE, PAD_ACT_COMPANION, PAD_ACT_NONE},
        [PAD_BTN_RT] = {PAD_ACT_NONE, PAD_ACT_OWN_SKILL, PAD_ACT_NONE},
        [PAD_BTN_L3] = {PAD_ACT_WALK_TOGGLE, PAD_ACT_NONE, PAD_ACT_NONE},
        [PAD_BTN_R3] = {PAD_ACT_NONE, PAD_ACT_NEXT_TARGET, PAD_ACT_NONE},
        [PAD_BTN_MENU] = {PAD_ACT_MENU, PAD_ACT_BATTLE_MENU, PAD_ACT_MENU},
        [PAD_BTN_A] = {PAD_ACT_CONFIRM, PAD_ACT_CONFIRM, PAD_ACT_CONFIRM},
        [PAD_BTN_DPAD_UP] = {PAD_ACT_NONE, PAD_ACT_BATTLE_AUTO, PAD_ACT_NONE},
        [PAD_BTN_DPAD_RIGHT] = {PAD_ACT_NONE, PAD_ACT_BATTLE_SPEED, PAD_ACT_NONE},
    };
    if (button <= PAD_BTN_NONE || button >= PAD_BTN_COUNT || screen < PAD_SCREEN_FIELD || screen > PAD_SCREEN_MENUS) return PAD_ACT_NONE;
    if (s && !s->direct_buttons) screen = PAD_SCREEN_FIELD;
    int action = layout[button][screen];
    if (action == PAD_ACT_WALK_TOGGLE && s && !s->walk_toggle) return PAD_ACT_NONE;
    return action;
}
int pad_trigger(int *armed, float value) {
    if (value < .25f) *armed = 1;
    else if (value >= .5f && *armed) { *armed = 0; return 1; }
    return 0;
}
int pad_next_alive(const unsigned char *alive, int count, int current, int step) {
    if (count <= 0) return -1;
    if (!step) {
        if (current >= 0 && current < count && alive[current]) return current;
        step = 1;
    }
    if (current < 0 || current >= count) current = step > 0 ? -1 : 0;
    for (int i = 0; i < count; i++) {
        current = pad_wrap(current, count, step);
        if (alive[current]) return current;
    }
    return -1;
}
int pad_wrap(int index, int count, int step) {
    if (count <= 0) return 0;
    return ((index + step) % count + count) % count;
}
float pad_ring_opacity(float seconds, int fade) {
    if (!fade || seconds <= .8f) return 1;
    return seconds >= 1 ? 0 : (1 - seconds) / .2f;
}
int pad_ring_idle(float seconds) { return seconds >= 1; }
float pad_walk_radius(float dpi) {
    return .35f * (dpi > 0 ? dpi : 160.f) / 2.54f;
}
void pad_walk_limit(float ox, float oy, float *x, float *y, float radius) {
    float dx = *x - ox, dy = *y - oy, length = hypotf(dx, dy);
    if (length <= radius || length <= 0) return;
    *x = ox + dx * radius / length;
    *y = oy + dy * radius / length;
}
