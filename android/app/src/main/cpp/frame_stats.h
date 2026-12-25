#pragma once
#include <stddef.h>

// The numbers (frame_stats_rules.c): frame times in, what the overlay shows out.
enum { FRAME_STATS_KEPT = 10000, FRAME_STATS_BARS = 20, FRAME_STATS_WORD = 48 };  // 10 s at 1000 a second
enum { FRAME_STATS_UNLIMITED = 1000 };  // Display's Unlimited: a cap no player reaches

typedef struct {
    double last;       // when the last drawn frame was, in seconds; 0 before the first
    double refreshed;  // when the numbers were last made
    int frames;        // drawn since then
    int waiting;       // updates since the last drawn frame (OnDemandRendering draws every Nth)
    int next, count;
    float usual;       // a frame's time over the last half second, in ms; 0 at first
    struct { double at; float ms; } kept[FRAME_STATS_KEPT];
} FrameStats;

typedef struct {
    float fps, ms;     // over the last half second: drawn frames a second, and the time each took
    float low;         // over the last 10 s: the slowest 1% of frames, as a rate
    float bars[FRAME_STATS_BARS];  // the longest frame of each half second of those 10, oldest first; 0 for none
} FrameStatsNow;

// How the game's picture reaches the screen. Zeros are not known.
typedef struct {
    int width, height;              // what the 3D scene is drawn at
    int screen_width, screen_height;  // what it ends up as
    char scaler[24];                // the upscaler that is running, "" for none
    int hdr;                        // the HDR picture is the one on screen
} FrameStatsPicture;

typedef struct { char rate[FRAME_STATS_WORD], time[FRAME_STATS_WORD], low[FRAME_STATS_WORD], size[FRAME_STATS_WORD], how[FRAME_STATS_WORD]; } FrameStatsWords;

enum { FRAME_STATS_OFF, FRAME_STATS_TOP_LEFT, FRAME_STATS_TOP_RIGHT, FRAME_STATS_BOTTOM_LEFT, FRAME_STATS_BOTTOM_RIGHT };
enum { FRAME_STATS_GOOD, FRAME_STATS_SLOW, FRAME_STATS_BAD };

/** The corner a value of display.conf's frame_stats names, or FRAME_STATS_OFF. */
int frame_stats_corner(const char *value);
/** The corner display.conf's text chooses. */
int frame_stats_chosen(const char *conf);
/** One of the game's updates, at now (seconds); it draws one in interval. True when out holds new numbers. */
int frame_stats_add(FrameStats *stats, double now, int interval, FrameStatsNow *out);
/** The time a frame should take, in ms: target is the game's frame rate cap (0 or less, or Unlimited, for none: 60). */
float frame_stats_budget(int target, int interval);
/** How a frame did against its budget: slow when it missed a frame (jitter is not that), bad when it missed several. */
int frame_stats_level(float ms, float budget);
/** A bar's share of the graph's height; a frame on budget reaches a quarter. */
float frame_stats_bar(float ms, float budget);
/** target: the frame rate cap, 0 or less, or Unlimited, for none; it is left out where it does not fit. */
void frame_stats_words(const FrameStatsNow *now, const FrameStatsPicture *picture, int target, FrameStatsWords *out);

// The overlay (frame_stats.c), for every player: resolve gives IL2CPP's functions by name.
int frame_stats_init(void *(*resolve)(const char *name), void (*log)(const char *message));
/** Asked twice a second on Unity's main thread; the picture starts as Unity's own Screen, and as big as the display. */
void frame_stats_picture(void (*ask)(FrameStatsPicture *picture));
/** The saved choice: the corner the file at path (display.conf) names, or FRAME_STATS_OFF. */
int frame_stats_wanted(const char *path);
/** Shows it in a corner, moves it or hides it (FRAME_STATS_OFF, as at first), also while the game runs; from any thread. */
void frame_stats_show(int corner);
/** Unity's main thread, once for each of the game's updates. */
void frame_stats_frame(void);
