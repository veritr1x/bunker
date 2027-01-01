// One line of the story's dialogue as the game's process keeps it
// (story_log.c): one line of JSON; and the file read back for the log in the
// game (story_hud.c). No game code here: the host
// test (android/tests/test_story_log.py) builds this file alone.
#ifndef STORY_LOG_FORMAT_H
#define STORY_LOG_FORMAT_H

#include <stddef.h>
#include <stdint.h>

#define STORY_LOG_TEXT 2048  // UTF-16 units of one line kept; a longer one is cut
#define STORY_LOG_NAME 64    // the same for the speaker's name
#define STORY_LOG_VOICE 128   // bytes of the path of its voice, with the 0
#define STORY_LOG_JSON ((STORY_LOG_TEXT + STORY_LOG_NAME) * 6 + STORY_LOG_VOICE + 64)  // room for the longest line (\u0001 is six bytes)
#define STORY_LOG_LINES 120   // at most in the log in the game

typedef struct {
    long long t;  // unix time, milliseconds
    uint16_t who[STORY_LOG_NAME], text[STORY_LOG_TEXT];  // as the game keeps them, markup included
    int who_length, text_length;
    char voice[STORY_LOG_VOICE];  // the game's path of its voice, "" for a line nobody speaks
} StoryLine;

/** The voices of the lines in the log in the game that have one, from its top. */
typedef struct {
    int count;
    char path[STORY_LOG_LINES][STORY_LOG_VOICE];
} StoryVoices;

/** Takes the game's text, cut to size between two characters. Returns the units kept. */
int story_log_take(uint16_t *out, int size, const uint16_t *text, int length);

/** 1 when there is something to read in the text: not only spaces and markup. */
int story_log_worth(const uint16_t *text, int length);

/** Takes the game's path of a voice. 0, and "", when it is not one: too long, or with a character such a path does not have. */
int story_log_take_voice(char *out, const uint16_t *path, int length);

/** Writes {"t","who","text"}, and "voice" when it has one, and a newline, with its 0. Returns the length, or -1 when it does
    not fit in size. */
int story_log_format(const StoryLine *line, char *out, size_t size);

/** The file's latest lines as one text for the game's own text component (TextMeshPro), the newest last, for the log in
    the game (story_hud.c). file: the end of the file, from anywhere in a line. At most most lines, and only whole ones
    that fit in size. voices: filled in, with each of these lines between <link> and </link>; or NULL. Returns how many it
    wrote; out always ends with a 0. */
int story_log_rich(const char *file, size_t length, int most, char *out, size_t size, StoryVoices *voices);

#endif
