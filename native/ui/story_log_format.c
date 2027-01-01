// See story_log_format.h.
#include "story_log_format.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int high(unsigned unit) { return (unit & 0xfc00) == 0xd800; }
static int low(unsigned unit) { return (unit & 0xfc00) == 0xdc00; }

int story_log_take(uint16_t *out, int size, const uint16_t *text, int length) {
    int count = length < size ? length : size;
    if (count < 0) count = 0;
    if (count && count < length && high(text[count - 1])) count--;  // not half of a pair
    for (int i = 0; i < count; i++) out[i] = text[i];
    return count;
}

int story_log_worth(const uint16_t *text, int length) {
    for (int i = 0; i < length; i++) {
        if (text[i] == '<') {
            int end = i + 1;
            while (end < length && text[end] != '>' && text[end] != '<') end++;
            if (end < length && text[end] == '>') {
                i = end;
                continue;
            }
        }
        if (text[i] > ' ' && text[i] != 0x3000) return 1;  // 0x3000: the wide space of Japanese text
    }
    return 0;
}

static int in_path(unsigned c) { return c > ' ' && c < 0x7f && c != '"' && c != '\\' && c != '<' && c != '>'; }

int story_log_take_voice(char *out, const uint16_t *path, int length) {
    out[0] = 0;
    if (length <= 0 || length >= STORY_LOG_VOICE) return 0;
    for (int i = 0; i < length; i++)
        if (!in_path(path[i])) return 0;
    for (int i = 0; i < length; i++) out[i] = (char)path[i];
    out[length] = 0;
    return 1;
}

/** Writes the text as what stands between a JSON string's quotes, at out + at. The new end; past size when it does not fit. */
static size_t escape(char *out, size_t size, size_t at, const uint16_t *text, int length) {
    for (int i = 0; i < length && at + 7 <= size; i++) {
        unsigned c = text[i];
        if (high(c) && i + 1 < length && low(text[i + 1])) c = 0x10000 + ((c - 0xd800) << 10) + (text[++i] - 0xdc00u);
        else if (high(c) || low(c)) c = 0xfffd;  // half a pair is no character
        if (c == '"' || c == '\\') {
            out[at++] = '\\';
            out[at++] = (char)c;
        } else if (c < 0x20 || c == 0x7f) {
            at += (size_t)snprintf(out + at, size - at, "\\u%04x", c);
        } else if (c < 0x80) {
            out[at++] = (char)c;
        } else if (c < 0x800) {
            out[at++] = (char)(0xc0 | c >> 6);
            out[at++] = (char)(0x80 | (c & 0x3f));
        } else if (c < 0x10000) {
            out[at++] = (char)(0xe0 | c >> 12);
            out[at++] = (char)(0x80 | (c >> 6 & 0x3f));
            out[at++] = (char)(0x80 | (c & 0x3f));
        } else {
            out[at++] = (char)(0xf0 | c >> 18);
            out[at++] = (char)(0x80 | (c >> 12 & 0x3f));
            out[at++] = (char)(0x80 | (c >> 6 & 0x3f));
            out[at++] = (char)(0x80 | (c & 0x3f));
        }
        if (i == length - 1) return at;
    }
    return length ? size + 1 : at;
}

int story_log_format(const StoryLine *line, char *out, size_t size) {
    int start = snprintf(out, size, "{\"t\":%lld,\"who\":\"", line->t);
    if (start < 0 || (size_t)start >= size) return -1;
    size_t at = escape(out, size, (size_t)start, line->who, line->who_length);
    if (at >= size) return -1;
    int middle = snprintf(out + at, size - at, "\",\"text\":\"");
    if (middle < 0 || (size_t)middle >= size - at) return -1;
    at = escape(out, size, at + (size_t)middle, line->text, line->text_length);
    if (at >= size) return -1;
    int end = snprintf(out + at, size - at, "%s%s\"}\n", line->voice[0] ? "\",\"voice\":\"" : "", line->voice);
    return end < 0 || (size_t)end >= size - at ? -1 : (int)at + end;
}

// A text that is only added to while it fits.
typedef struct {
    char *text;
    size_t size, length;
    int full;
} Out;

static void put(Out *out, const char *text, size_t length) {
    if (out->full || length >= out->size - out->length) {
        out->full = 1;
        return;
    }
    memcpy(out->text + out->length, text, length);
    out->length += length;
}

static int lower(char c) { return c >= 'a' && c <= 'z'; }

/** Takes the JSON string that starts after its opening quote, as escape() writes it. The end: its closing quote, or NULL. */
static const char *unescape(const char *at, const char *end, char *out, size_t *length) {
    *length = 0;
    for (; at < end && *at != '"'; at++) {
        int escaped = *at == '\\';
        if (escaped && ++at < end && *at == 'u') {
            if (end - at < 5) return NULL;
            char digits[5] = {at[1], at[2], at[3], at[4], 0};
            out[(*length)++] = (char)strtol(digits, NULL, 16);  // only control characters are written this way
            at += 4;
        } else if (at < end) {
            out[(*length)++] = escaped && *at == 'n' ? '\n' : *at;
        }
    }
    return at < end ? at : NULL;
}

/** Cleans the game's text in place: no markup, <PAGE> and \n as line breaks, no spaces around a break. The length. */
static size_t clean(char *text, size_t length) {
    size_t to = 0;
    for (size_t i = 0; i < length; i++) {
        char c = text[i];
        if (c == '<') {
            size_t end = i + 1;
            while (end < length && text[end] != '>' && text[end] != '<') end++;
            if (end < length && text[end] == '>') {
                if (end - i == 5 && !memcmp(text + i, "<PAGE>", 6)) text[to++] = '\n';
                i = end;
                continue;
            }
        }
        if (c == '\\' && i + 1 < length && text[i + 1] == 'n') {
            c = '\n';
            i++;
        } else if (c == '\t') {
            c = ' ';
        } else if ((unsigned char)c < ' ' && c != '\n') {
            continue;
        }
        if (c == '\n') while (to && text[to - 1] == ' ') to--;
        if ((c == ' ' || c == '\n') && (!to || text[to - 1] == '\n')) continue;
        text[to++] = c;
    }
    while (to && (text[to - 1] == ' ' || text[to - 1] == '\n')) to--;
    return to;
}

/** Adds the text. A break the game put in only to fit its narrow box becomes a space: the sentence goes on after
    it, as by the Archive's rules. A < that is no markup is shown as it is. */
static void put_text(Out *out, const char *text, size_t length) {
    for (size_t i = 0; i < length; i++) {
        char c = text[i], before = i ? text[i - 1] : 0, after = i + 1 < length ? text[i + 1] : 0;
        if (c == '<') {
            static const char kShown[] = "<noparse><</noparse>";
            put(out, kShown, sizeof kShown - 1);
        } else if (c == '\n' && (lower(after) || ((lower(before) || before == ',') && after >= 'A' && after <= 'Z'))) {
            put(out, " ", 1);
        } else {
            put(out, &c, 1);
        }
    }
}

/** The voice after the text of a line of the file, which ends at its closing quote. 0 when it has none. */
static int voice_after(const char *at, const char *end, char *voice) {
    static const char kVoice[] = "\",\"voice\":\"";
    if ((size_t)(end - at) < sizeof kVoice || memcmp(at, kVoice, sizeof kVoice - 1)) return 0;
    at += sizeof kVoice - 1;
    int length = 0;
    for (; at + length < end && in_path((unsigned char)at[length]) && length < STORY_LOG_VOICE - 1; length++) voice[length] = at[length];
    voice[length] = 0;
    return length && at + length < end && at[length] == '"';
}

/** Adds one line of the file; 0 when it is not one, or has nothing to read. */
static int put_line(Out *out, const char *line, const char *end, char *work, StoryVoices *voices) {
    static const char kLink[] = "<link=\"v\">", kLinked[] = "</link>";
    static const char kWho[] = "\",\"text\":\"", kName[] = "<size=78%><color=#C7B684>", kSaid[] = "</color></size>\n";
    // Between two lines there is a small empty one.
    static const char kGap[] = "\n<size=55%> </size>\n";
    if (end - line < 6 || memcmp(line, "{\"t\":", 5)) return 0;
    const char *at = line + 5;
    while (at < end && *at >= '0' && *at <= '9') at++;
    static const char kFirst[] = ",\"who\":\"";
    if ((size_t)(end - at) < sizeof kFirst || memcmp(at, kFirst, sizeof kFirst - 1)) return 0;
    size_t who = 0, text = 0;
    at = unescape(at + sizeof kFirst - 1, end, work, &who);
    if (!at || (size_t)(end - at) < sizeof kWho || memcmp(at, kWho, sizeof kWho - 1)) return 0;
    char *said = work + who;
    at = unescape(at + sizeof kWho - 1, end, said, &text);
    if (!at) return 0;
    who = clean(work, who);
    text = clean(said, text);
    if (!text) return 0;
    int voiced = voices && voices->count < STORY_LOG_LINES && voice_after(at, end, voices->path[voices->count]);
    if (out->length) put(out, kGap, sizeof kGap - 1);
    if (voiced) put(out, kLink, sizeof kLink - 1);
    if (who) {
        put(out, kName, sizeof kName - 1);
        put_text(out, work, who);
        put(out, kSaid, sizeof kSaid - 1);
    }
    put_text(out, said, text);
    if (voiced) {
        put(out, kLinked, sizeof kLinked - 1);
        voices->count++;
    }
    return 1;
}

int story_log_rich(const char *file, size_t length, int most, char *out, size_t size, StoryVoices *voices) {
    if (voices) voices->count = 0;
    if (!size) return 0;
    out[0] = 0;
    const char *end = file + length;
    char *work = malloc(length + 1);
    if (!work) return 0;
    int count = 0;
    // The newest lines that fit together: one line less from the top until they do.
    for (int lines = most; lines > 0 && !count; lines--) {
        const char *start = end;
        for (int found = 0; start > file; start--)
            if (start[-1] == '\n' && start != end && ++found == lines) break;
        Out built = {out, size, 0, 0};
        if (voices) voices->count = 0;
        int wrote = 0;
        for (const char *line = start; line < end;) {
            const char *stop = memchr(line, '\n', (size_t)(end - line));
            if (!stop) break;  // still being written
            wrote += put_line(&built, line, stop, work, voices);
            line = stop + 1;
        }
        out[built.full ? 0 : built.length] = 0;
        count = built.full ? 0 : wrote;
        if (built.full && voices) voices->count = 0;
        if (!built.full) break;
    }
    free(work);
    return count;
}
