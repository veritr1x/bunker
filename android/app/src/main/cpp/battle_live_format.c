// The live battle values as one line of JSON, and the game's names as UTF-8.
// See battle_live_format.h. No game code.
#include "battle_live_format.h"

#include <stdarg.h>
#include <stdio.h>

typedef struct {
    char *out;
    size_t size, used;
    int full;
} Line;

static void put(Line *line, const char *format, ...) {
    if (line->full) return;
    va_list args;
    va_start(args, format);
    int n = vsnprintf(line->out + line->used, line->size - line->used, format, args);
    va_end(args);
    if (n < 0 || (size_t)n >= line->size - line->used) line->full = 1;
    else line->used += (size_t)n;
}

/** A JSON string: quotes, backslashes and control characters escaped, UTF-8 as it is. */
static void put_string(Line *line, const char *text) {
    put(line, "\"");
    for (const unsigned char *c = (const unsigned char *)text; *c; c++) {
        if (*c == '"' || *c == '\\') put(line, "\\%c", *c);
        else if (*c < 0x20) put(line, "\\u%04x", *c);
        else put(line, "%c", *c);
    }
    put(line, "\"");
}

static int limit(int count, int most) { return count < 0 ? 0 : count > most ? most : count; }

static void put_actor(Line *line, const BattleLiveActor *actor, int party) {
    put(line, "{\"name\":");
    put_string(line, actor->name);
    if (party) put(line, ",\"character\":%d", actor->character);
    put(line, ",\"hp\":%d,\"max\":%d,\"alive\":%s", actor->hp, actor->max, actor->alive ? "true" : "false");
    if (party) {
        put(line, ",\"skills\":[");
        for (int k = 0; k < limit(actor->skill_count, BATTLE_LIVE_SKILLS); k++)
            put(line, "%s{\"id\":%d,\"cool\":%d,\"max\":%d}", k ? "," : "", k + 1, actor->skills[k].cool, actor->skills[k].max);
        put(line, "]");
    }
    put(line, "}");
}

int battle_live_format(const BattleLive *state, char *out, size_t size) {
    // Built in a line of its own, so a size too small leaves out untouched past what fits.
    char whole[BATTLE_LIVE_JSON];
    Line line = {whole, sizeof whole, 0, 0};
    put(&line, "{\"t\":%lld,\"wave\":%d,\"waves\":%d,\"end\":%d,\"paused\":%s,\"party\":[", state->t, state->wave, state->waves, state->end,
        state->paused ? "true" : "false");
    for (int i = 0; i < limit(state->party_count, BATTLE_LIVE_PARTY); i++) {
        if (i) put(&line, ",");
        put_actor(&line, &state->party[i], 1);
    }
    put(&line, "],\"enemies\":[");
    for (int i = 0; i < limit(state->enemy_count, BATTLE_LIVE_ENEMIES); i++) {
        if (i) put(&line, ",");
        put_actor(&line, &state->enemies[i], 0);
    }
    put(&line, "]}");
    if (line.full || line.used >= size) return -1;
    for (size_t i = 0; i <= line.used; i++) out[i] = whole[i];
    return (int)line.used;
}

int battle_live_end(int game_end, int wave, int waves, int enemies_alive) {
    if (game_end == 2 || game_end == 3) return game_end;
    return game_end == 1 && wave >= waves && enemies_alive == 0 ? 1 : 0;
}

int battle_live_seen(BattleLiveSeen *seen, const void *fighter) {
    if (!fighter) return 1;
    for (int i = 0; i < seen->count; i++)
        if (seen->met[i] == fighter) return 1;
    if (seen->count >= BATTLE_LIVE_SEEN) return 1;
    seen->met[seen->count++] = fighter;
    return 0;
}

size_t battle_live_utf8(const unsigned short *text, int length, char *out, size_t size) {
    size_t used = 0;
    if (!size) return 0;
    for (int i = 0; text && i < length; i++) {
        unsigned long c = text[i];
        if (c >= 0xD800 && c <= 0xDBFF) {
            unsigned long low = i + 1 < length ? text[i + 1] : 0;
            if (low < 0xDC00 || low > 0xDFFF) continue;  // half a pair
            c = 0x10000 + ((c - 0xD800) << 10) + (low - 0xDC00);
            i++;
        } else if (c >= 0xDC00 && c <= 0xDFFF) {
            continue;
        } else if (!c) {
            break;
        }
        size_t need = c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
        if (used + need >= size) break;  // the whole character or none of it
        if (need == 1) {
            out[used++] = (char)c;
        } else if (need == 2) {
            out[used++] = (char)(0xC0 | (c >> 6));
            out[used++] = (char)(0x80 | (c & 0x3F));
        } else if (need == 3) {
            out[used++] = (char)(0xE0 | (c >> 12));
            out[used++] = (char)(0x80 | ((c >> 6) & 0x3F));
            out[used++] = (char)(0x80 | (c & 0x3F));
        } else {
            out[used++] = (char)(0xF0 | (c >> 18));
            out[used++] = (char)(0x80 | ((c >> 12) & 0x3F));
            out[used++] = (char)(0x80 | ((c >> 6) & 0x3F));
            out[used++] = (char)(0x80 | (c & 0x3F));
        }
    }
    out[used] = 0;
    return used;
}
