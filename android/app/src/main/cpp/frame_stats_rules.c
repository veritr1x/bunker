// The frame rate overlay's numbers (frame_stats.c draws them). No game, so
// android/tools/test_frame_stats.py runs it on a computer.
#include "frame_stats.h"

#include <stdio.h>
#include <string.h>

#define REFRESH 0.5   // seconds between texts: slower than the eye needs, fast enough to follow
#define HISTORY 10.0  // seconds the 1% low and the graph look back
#define LINE 44       // characters the second line has room for
#define PAUSE 2.0     // a longer gap is the game in the background or stopped, not a slow frame

int frame_stats_corner(const char *value) {
    static const char *const names[] = {"off", "top_left", "top_right", "bottom_left", "bottom_right"};
    size_t length = value ? strcspn(value, " \t\r\n") : 0;
    for (int i = 1; i < 5; i++)
        if (length == strlen(names[i]) && !strncmp(value, names[i], length)) return i;
    return FRAME_STATS_OFF;
}

int frame_stats_chosen(const char *conf) {
    static const char key[] = "frame_stats";
    int corner = FRAME_STATS_OFF;
    while (conf && *conf) {
        const char *at = conf + strspn(conf, " \t\r\n");
        if (!strncmp(at, key, sizeof key - 1)) {
            at += sizeof key - 1;
            at += strspn(at, " \t");
            if (*at == '=') corner = frame_stats_corner(at + 1 + strspn(at + 1, " \t"));
        }
        conf = strchr(conf, '\n');
        if (conf) conf++;
    }
    return corner;
}

// An update that comes a little late is followed by a quick one (or the other
// way round) while the screen still gets a frame at every refresh: the pair
// shares its time, up to the usual one. A missed frame has no quick neighbour
// and keeps its length.
static void even_out(float *before, float *now, float usual) {
    float over = *before > usual ? *before - usual : usual - *before;
    float under = *now > usual ? *now - usual : usual - *now;
    if (usual <= 0 || (*before > usual) == (*now > usual)) return;
    float shared = over < under ? over : under;
    *before += *before > usual ? -shared : shared;
    *now += *now > usual ? -shared : shared;
}

int frame_stats_add(FrameStats *stats, double now, int interval, FrameStatsNow *out) {
    if (interval > 1 && ++stats->waiting < interval) return 0;
    stats->waiting = 0;
    double gap = now - stats->last;
    if (stats->last <= 0 || gap <= 0 || gap > PAUSE) {
        stats->last = stats->refreshed = now;
        stats->frames = stats->next = stats->count = 0;
        stats->usual = 0;
        return 0;
    }
    stats->last = now;
    float ms = (float)(gap * 1000);
    if (stats->count) even_out(&stats->kept[(stats->next + FRAME_STATS_KEPT - 1) % FRAME_STATS_KEPT].ms, &ms, stats->usual);
    stats->kept[stats->next].at = now;
    stats->kept[stats->next].ms = ms;
    stats->next = (stats->next + 1) % FRAME_STATS_KEPT;
    if (stats->count < FRAME_STATS_KEPT) stats->count++;
    stats->frames++;
    double since = now - stats->refreshed;
    if (since < REFRESH) return 0;
    out->ms = (float)(since * 1000 / stats->frames);
    out->fps = (float)(stats->frames / since);
    memset(out->bars, 0, sizeof out->bars);
    // The slowest 1% of the frames kept, slowest first; at least one.
    float slow[FRAME_STATS_KEPT / 100];
    int recent = 0, found = 0;
    for (int i = 1; i <= stats->count; i++) {
        int slot = (stats->next - i + FRAME_STATS_KEPT) % FRAME_STATS_KEPT;
        if (now - stats->kept[slot].at > HISTORY) break;
        recent++;
        float ms = stats->kept[slot].ms;
        int bar = FRAME_STATS_BARS - 1 - (int)((now - stats->kept[slot].at) * FRAME_STATS_BARS / HISTORY);
        if (bar >= 0 && ms > out->bars[bar]) out->bars[bar] = ms;
        int place = found;
        while (place && slow[place - 1] < ms) place--;
        if (place == FRAME_STATS_KEPT / 100) continue;
        if (found < FRAME_STATS_KEPT / 100) found++;
        memmove(slow + place + 1, slow + place, (size_t)(found - place - 1) * sizeof *slow);
        slow[place] = ms;
    }
    int share = recent / 100 > 1 ? recent / 100 : 1;
    float total = 0;
    for (int i = 0; i < share; i++) total += slow[i];
    out->low = 1000 * share / total;
    stats->usual = out->ms;
    stats->refreshed = now;
    stats->frames = 0;
    return 1;
}

static int capped(int target) { return target > 0 && target < FRAME_STATS_UNLIMITED; }

float frame_stats_budget(int target, int interval) {
    return 1000.f * (float)(interval > 1 ? interval : 1) / (float)(capped(target) ? target : 60);
}

int frame_stats_level(float ms, float budget) {
    return ms <= budget * 1.75f ? FRAME_STATS_GOOD : ms <= budget * 3.5f ? FRAME_STATS_SLOW : FRAME_STATS_BAD;
}

float frame_stats_bar(float ms, float budget) {
    float share = ms / (budget * 4);
    return ms <= 0 ? 0 : share > 1 ? 1 : share < .04f ? .04f : share;
}

void frame_stats_words(const FrameStatsNow *now, const FrameStatsPicture *picture, int target, FrameStatsWords *out) {
    snprintf(out->rate, FRAME_STATS_WORD, "%.0f", now->fps);
    snprintf(out->time, FRAME_STATS_WORD, now->ms < 100 ? "%.1f ms" : "%.0f ms", now->ms);
    snprintf(out->low, FRAME_STATS_WORD, "%.0f", now->low);
    int width = picture->width, height = picture->height, to_width = picture->screen_width, to_height = picture->screen_height;
    // Rounding to whole pixels is no scaling.
    int off = to_width > width ? to_width - width : width - to_width;
    int same = to_width <= 0 || to_height <= 0 || off <= 2;
    if (same) snprintf(out->size, FRAME_STATS_WORD, "%d x %d", width, height);
    else snprintf(out->size, FRAME_STATS_WORD, "%d x %d > %d x %d", width, height, to_width, to_height);
    const char *made = picture->scaler[0] ? picture->scaler : same ? "Native" : width > to_width ? "Supersampled" : "Stretched";
    char how[29];  // an upscaler's name is 23 characters at most
    snprintf(how, sizeof how, picture->hdr ? "%.23s HDR" : "%.23s", made);
    snprintf(out->how, FRAME_STATS_WORD, "%s", how);
    if (capped(target) && strlen(out->size) + strlen(how) <= LINE - 10) snprintf(out->how, FRAME_STATS_WORD, "%.28s   Cap %d", how, target);
}
