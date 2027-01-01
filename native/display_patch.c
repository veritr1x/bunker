// Frame rate and resolution for the 3.7.1 game, chosen in Pod Programs.
//
// Runs in the game's process before Unity starts (see DisplayPatch.java). It
// loads the game library first and rewrites a few instructions in memory:
//
// - Frame rate: the game sets Application.targetFrameRate to 30 at start (two
//   places), and its performance presets ask OnDemandRendering for 30 frames
//   (Dark.Component.PerformanceSetting.Config, UnSavePowerTargetRenderFrameRate).
//   Both become the chosen rate (up to the screen's maximum refresh rate).
//   Power saving and the Low preset ask for 10 frames; they get the chosen rate
//   too, or the game's own 30.
// - Resolution: the presets with effects on (the start preset, Highest and
//   High) and the first resolution the game sets use the chosen RenderTargetSize.
//   RenderManager never goes above the screen's own resolution. 540p and 640p go
//   below the game's own 720p (HD) to use less memory. One and a half or two
//   times the screen's own makes the resolution RenderManager kept larger, and
//   the compositor shrinks each frame to the screen (render_supersample.c).
// - Battles: BattleUpdate advances the battle by one 30 Hz step per frame. It
//   now advances it by one whole step each time 1/30 s of frame time has
//   built up, and skips the frames in between. Fractional steps crashed the
//   summon reveal, which runs on the battle code.
// - Field movement: ActorController moves characters in FixedUpdate by its
//   time step, but runs once per rendered frame while physics keeps the 1/30 s
//   step, so at 60 frames characters move twice as fast. Once per frame the
//   physics step follows frame duration (down to 1 ms for Unlimited); measured
//   on a Galaxy Fold at 60, walking then matches 30 fps (3.7 m/s).
// - Story-event zones: a zone the player walks through while an event's
//   balloon fades out still counts (see the notes above state_changing). This
//   one applies at every frame rate, the game's own 30 included.
// - Special Gift Roulette: IronSource.showRewardedVideo raises the video's
//   "rewarded" and "closed" events at once instead (roulette_ads.c). This one
//   applies with any settings too.
// - Text builder: ArtStringBuilder grows its buffer to fit long text instead of
//   writing past its end (text_buffer.c). This one applies with any settings too.
// - Remaining days: "{0}d" times stop at 999 days, so a campaign left open to
//   2099 fits its badge (remain_days.c). Any setting.
// - Guerrilla quests: the Force Unlock button shows only while the game data
//   has an unlock valid now (guerrilla_unlock.c). Any setting.
// - Story rooms: on screens wider than 19.5:9 the camera stops at the room's
//   edge where the screen-edge walls do, so a story trigger there can be
//   reached (camera_edge.c). Any setting.
// - EGL fence syncs: Unity's render worker can destroy a sync twice, which on
//   Android 17 stops the game on a black screen (egl_sync.c). Any setting.
// - Google Play services: Firebase's start-up check passes without them
//   (play_services.c), so de-Googled phones get past the logo. Any setting.
// - Snapping lists (the summon banners): DarkScrollRect.UpdateSnapPosition eases
//   the list to the chosen row with SmoothDamp and counts it as there within
//   0.01. Above 30 fps each frame's step is so small that, far down a long list,
//   it is below the position's float precision: the list stops just short,
//   keeps a small speed, and IsScrolling stays true, so the Summon buttons
//   ignore taps. It now counts as there within 1 unit (invisible). Any setting.
// - Drawing: above 30 fps it draws 30 a second after 2 s without a touch
//   outside battles, and 60 or 30 while the device reports it is hot
//   (render_pace.c; DisplayPatch.java passes the thermal status).
// - Effects: shadows, reflections and bloom chosen off are cleared in every
//   performance preset and the one in use is applied again (render_effects.c).
// - Flying Mama: the minigame counts frames, so above 30 fps it ran faster
//   against its clock. Its logic now runs as 30 steps a second (flying_mom.c).
// - Story text: above 30 fps a letter appeared every frame, so pages read
//   faster. Letters now come no faster than at 30 (story_pace.c).
// - Followers: Mama judged "not moving" by the distance covered in one frame,
//   so above 30 fps she kept giving up and fell behind. The distance follows
//   the frame's length (follower_pace.c).
//
// The RVAs come from the 3.7.1 ARM64 game's IL2CPP metadata. Every site is
// checked first; on any unknown instruction nothing is changed.
#include <android/log.h>
#include <dlfcn.h>
#include <jni.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <sys/mman.h>
#include <unistd.h>

#include "render/render_pace.h"
#include "ui/badge_pace.h"
#include "story_pace.h"
#ifndef __SWITCH__
#include "library-stories-arm.h"
#endif
#include "follower_pace.h"
#include "render/render_effects.h"
#include "render/render_supersample.h"
#include "render/render_scale.h"
#include "render/scene_output.h"
#include "render/frame_stats.h"
#include "render/scene_lighting.h"
#include "render/egl_sync.h"
#include "unity_start.h"
#include "flying_mom.h"
#include "play_services.h"
#include "ui/remain_days.h"
#include "guerrilla_unlock.h"
#include "ui/bunker_button.h"
#include "input/controller_actions.h"
#include "ui/title_now.h"
#include "battle/battle_live.h"
#include "ui/map_live.h"
#include "battle/battle_mods.h"
#include "camera/free_cam.h"
#include "ui/story_touch.h"
#include "voice_language.h"
#include "camera/camera_edge.h"
#include "ui/menu_fixes.h"
#include "roulette_ads.h"
#include "ui/text_buffer.h"
#include "game_region.h"
#include "gimmick_capacity.h"

int bunker_game_japanese;

// RenderTargetSize, from the game's metadata: H320 1, H450 2, H540 3, H640 4, HD 5 (its own), FullHD 6, WQHD 7, DeviceMax 8.
enum { H540 = 3, H640 = 4, FullHD = 6, WQHD = 7, DeviceMax = 8 };

typedef struct { uint32_t rva, original, patched; } Site;

static uint32_t mov_w(int reg, int value) { return 0x52800000u | (uint32_t)value << 5 | (uint32_t)reg; }

// orr x11, x11, #(size << 32): the immediate is encoded as a run of set bits.
static uint32_t orr_x11_size(int size) {
    switch (size) {
    case H540: return 0xb260056bu;
    case H640: return 0xb25e016bu;
    case FullHD: return 0xb25f056bu;
    case WQHD: return 0xb260096bu;
    default: return 0xb25d016bu;
    }
}

static int sites(int fps, int size, Site *out) {
    int n = 0;
    out[n++] = (Site){0x2C7AC68, 0x52800149u, mov_w(9, fps ? fps : 30)};  // Config..cctor: SavePowerTargetRenderFrameRate = 10
    if (fps) {
        out[n++] = (Site){0x2E5BE0C, 0x321f0fe0u, mov_w(0, fps)};  // Generator.OnlyWhenStarting: targetFrameRate = 30
        out[n++] = (Site){0x2E5C31C, 0x321f0fe0u, mov_w(0, fps)};  // Generator.SetupRenderer: targetFrameRate = 30
        out[n++] = (Site){0x2C7AC80, 0x321f0fe9u, mov_w(9, fps)};  // Config..cctor: UnSavePowerTargetRenderFrameRate = 30
    }
    if (size) {
        out[n++] = (Site){0x2C7ACD8, 0xd2c000aau, 0xd2c0000au | (uint32_t)size << 5};  // Config..cctor: HD for the start preset and High
        out[n++] = (Site){0x2C7AD10, 0xb25f056bu, orr_x11_size(size)};                 // Config..cctor: FullHD for Highest
        out[n++] = (Site){0x2EC1D04, 0x528000a1u, mov_w(1, size)};                      // RenderManager.DelayStart: HD at start
    }
    return n;
}

static int write_word(uint32_t *address, uint32_t value) {
    uintptr_t page = (uintptr_t)sysconf(_SC_PAGESIZE);
    void *start = (void *)((uintptr_t)address & ~(page - 1));
    if (mprotect(start, page, PROT_READ | PROT_WRITE | PROT_EXEC)) return -1;
    *(volatile uint32_t *)address = value;
    __builtin___clear_cache((char *)address, (char *)(address + 1));
    mprotect(start, page, PROT_READ | PROT_EXEC);
    return 0;
}

// UpdateSnapPosition: "ldr s0, [x8, #0x18]" (kScrollBorder, 0.01) becomes "fmov s0, #1.0".
static const Site kSnapArrive = {0x30DF5A0, 0xbd401900u, 0x1e2e1000u};

// Unity's Time accessors, from the same metadata.
static float (*time_unscaled_delta)(void *method);
static float (*time_fixed_delta)(void *method);
static void (*time_set_fixed_delta)(float value, void *method);
static int (*time_frame_count)(void *method);
static int last_frame = -1;
static int field_target;

static char title_marker[1024];  // DisplayPatch.titleMarker
static char battle_mods_path[1024];  // DisplayPatch.battleModsPath
static int flying_mom_state = -1;  // flying_mom_route's result; -1 before flying_mom_init

/** Runs at the start of ActorController.FixedProcess, on Unity's main thread. */
__attribute__((visibility("hidden"), used)) void follow_frame_time(void) {
    int frame = time_frame_count(NULL);
    if (frame == last_frame) return;
    last_frame = frame;
    // The Cage is a field, so this runs before Exploration can open.
    if (!flying_mom_state && (flying_mom_state = flying_mom_route()) < 0)
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Flying Mama: unsupported game binary (%d); it runs faster above 30 fps", flying_mom_state);
    float step = time_unscaled_delta(NULL);
    follower_pace_frame(step);
    step = render_pace_step(step, field_target);
    if (step && time_fixed_delta(NULL) != step) time_set_fixed_delta(step, NULL);
}

static double battle_time;

/** Whether BattleUpdate.OnStateUpdate runs a 30 Hz step this frame: 1 once 1/30 s has built up, else 0. */
__attribute__((visibility("hidden"), used)) int battle_step(void) {
    battle_time += 30.0 * time_unscaled_delta(NULL);
    if (battle_time < 1.0) return 0;
    // At most one step per frame, as before; a long frame doesn't build a backlog.
    battle_time = battle_time >= 2.0 ? 0.0 : battle_time - 1.0;
    return 1;
}

// Replaces four instructions with "ldr x16, #8; br x16; <hook address>". The
// first word is the "already hooked" marker.
static int hook(uint32_t *at, const uint32_t original[4], void (*target)(void)) {
    if (at[0] == 0x58000050u) return 0;
    for (int i = 0; i < 4; i++) if (at[i] != original[i]) return -1;
    uintptr_t page = (uintptr_t)sysconf(_SC_PAGESIZE), start = (uintptr_t)at & ~(page - 1);
    if (mprotect((void *)start, page * 2, PROT_READ | PROT_WRITE | PROT_EXEC)) return -1;
    at[0] = 0x58000050u;  // ldr x16, #8
    at[1] = 0xd61f0200u;  // br x16
    *(volatile uint64_t *)&at[2] = (uint64_t)(uintptr_t)target;
    __builtin___clear_cache((char *)at, (char *)(at + 4));
    mprotect((void *)start, page * 2, PROT_READ | PROT_EXEC);
    return 0;
}

// On the Global 3.7.1 emulator, starting Resources.LoadAsync for organization_top
// took over 1.5 seconds on the main thread, even with the prefab resident.
// Only that screen is loaded this way (see loadout_try_prefab).
// The loader then called ResourceRequest.asset twice (two Resources.Load
// calls). Do one typed lookup for the deck screen and rejoin the
// original success path. The game still creates and disposes each view.
__attribute__((used)) static resource_load_fn loadout_load;
__attribute__((used)) static uintptr_t loadout_loaded, loadout_async, loadout_request;

__attribute__((naked)) static void loadout_hook(void) {
    // x19 = iterator, x20 = MethodInfo, x21 = path, x1 = System.Type.
    // MoveNext already saved the link register in its own prologue.
    __asm__ volatile(
        "str x1, [sp, #-16]!\n"
        "mov x0, x21\n"
        "adrp x2, loadout_load\n"
        "ldr x2, [x2, :lo12:loadout_load]\n"
        "bl loadout_try_prefab\n"
        "ldr x1, [sp], #16\n"
        "cbz x0, 1f\n"
        "adrp x16, loadout_loaded\n"
        "ldr x16, [x16, :lo12:loadout_loaded]\n"
        "br x16\n"
        // A different path or a failed lookup: replay the original four instructions.
        "1: mov x0, x21\n"
        "mov x2, xzr\n"
        "adrp x16, loadout_async\n"
        "ldr x16, [x16, :lo12:loadout_async]\n"
        "blr x16\n"
        "mov x21, x19\n"
        "adrp x16, loadout_request\n"
        "ldr x16, [x16, :lo12:loadout_request]\n"
        "br x16\n");
}

static int hook_loadout(uint8_t *base) {
    if (bunker_game_japanese) return 0;
    enum { kRequest = 0x48311D0, kLoaded = 0x48312A0, kLoad = 0x4D75FB0, kLoadAsync = 0x4D76174 };
    static const uint32_t request[4] = {0xaa1503e0u, 0xaa1f03e2u, 0x941513e7u, 0xaa1303f5u};
    static const uint32_t loaded[] = {0xf9401275u, 0xaa1f03e1u, 0x94151332u, 0xf0015968u, 0xf9400e89u};
    static const uint32_t load[] = {0xf81d0ff5u, 0xa9014ff4u, 0xa9027bfdu, 0x910083fdu, 0xf0016155u, 0xf94372a2u};
    if (*(uint32_t *)(base + 0x4831144) != 0xa9037bfdu ||  // saved x29, x30
        *(uint32_t *)(base + 0x483119C) != 0xf9401275u ||  // path in x21
        *(uint32_t *)(base + kRequest - 4) != 0xaa0003e1u ||
        *(uint32_t *)(base + kRequest + sizeof request) != 0xf8038ea0u ||
        memcmp(base + kLoaded - 12, loaded, sizeof loaded) ||
        memcmp(base + kLoad, load, sizeof load)) return -1;
    loadout_load = (resource_load_fn)(base + kLoad);
    loadout_async = (uintptr_t)(base + kLoadAsync);
    loadout_request = (uintptr_t)(base + kRequest + sizeof request);
    loadout_loaded = (uintptr_t)(base + kLoaded);
    return hook((uint32_t *)(base + kRequest), request, loadout_hook);
}

// BattleUpdate.OnStateUpdate ends with "fmov d0, #1.0; mov w1, wzr; mov x2, xzr;
// ldp x20, x19, [sp], #0x20; b KernelBattle.Process": the hook makes that call only
// when battle_step() is 1, and otherwise returns.
static const uint32_t kBattleStepCall[4] = {0x1e6e1000u, 0x2a1f03e1u, 0xaa1f03e2u, 0xa8c24ff4u};
__attribute__((visibility("hidden"), used)) uintptr_t battle_process;
__attribute__((naked)) static void battle_step_hook(void) {
    __asm__ volatile(
        "stp x0, x30, [sp, #-16]!\n"
        "bl battle_step\n"
        "mov w17, w0\n"
        "ldp x0, x30, [sp], #16\n"
        "ldp x20, x19, [sp], #0x20\n"
        "cbz w17, 1f\n"
        "fmov d0, #1.0\n"
        "mov w1, wzr\n"
        "mov x2, xzr\n"
        "adrp x16, battle_process\n"
        "ldr x16, [x16, :lo12:battle_process]\n"
        "br x16\n"
        "1: ret\n");
}

// FixedProcess(this, float deltaTime, MethodInfo*) starts with these four instructions;
// the hook runs them after follow_frame_time and continues at the fifth.
static const uint32_t kFixedProcessPrologue[4] = {0xd10283ffu, 0x6d033befu, 0x6d0433edu, 0x6d052bebu};
__attribute__((visibility("hidden"), used)) uintptr_t fixed_process_resume;
__attribute__((naked)) static void fixed_process_hook(void) {
    __asm__ volatile(
        "stp x0, x1, [sp, #-32]!\n"
        "stp x30, xzr, [sp, #16]\n"
        "str s0, [sp, #24]\n"
        "bl follow_frame_time\n"
        "ldr s0, [sp, #24]\n"
        "ldr x30, [sp, #16]\n"
        "ldp x0, x1, [sp], #32\n"
        "sub sp, sp, #0xa0\n"
        "stp d15, d14, [sp, #0x30]\n"
        "stp d13, d12, [sp, #0x40]\n"
        "stp d11, d10, [sp, #0x50]\n"
        "adrp x16, fixed_process_resume\n"
        "ldr x16, [x16, :lo12:fixed_process_resume]\n"
        "br x16\n");
}

// Story-event zones. An event state waits for the player to walk into a zone
// (EventTriggerOnEnterCollision) for a few seconds; when that times out, the
// event plays a 1.5 s balloon fade and then waits on the same zone with
// EventTriggerOnEnterCollision plus EventTriggerOnStayCollision. A player who
// walks into the zone during the fade has left it before that fallback starts,
// so neither fires and the event never continues (6-4: Levania walks off the
// map). Even at 30 fps a steady walk reaches 6-4's second zone 2 ms before
// its time-out; above 30 the faster story text and frame timing put players in
// that gap. When such a fallback starts, a collider that entered its zone in
// the last 10 s is passed to EventTriggerOnStayCollision.OnStay, which checks
// it is the player's and continues the event as if they were still there.
typedef struct { void *zone, *collider; double time; } ZoneEntry;
static ZoneEntry zone_entries[32];
static int zone_next;
typedef struct { void *conductor; double since; } ZoneFallback;
static ZoneFallback zone_fallbacks[8];
static void *stay_class, *enter_class;
static void (*stay_on_stay)(void *self, void *collider, void *method);
static uintptr_t stay_begin, stay_update_original;

static double now_seconds(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

/** Runs at the start of ColliderBase.OnTriggerEnter: remembers who entered which zone. */
__attribute__((visibility("hidden"), used)) void zone_entered(void *zone, void *collider) {
    zone_entries[zone_next] = (ZoneEntry){zone, collider, now_seconds()};
    zone_next = (zone_next + 1) % 32;
}

/** EventTriggerOnStayCollision's OnStateUpdate (an empty virtual it inherits). */
static void stay_update(void *self, void *method) {
    for (int i = 0; i < 8; i++) {
        if (zone_fallbacks[i].conductor != self) continue;
        double since = zone_fallbacks[i].since;
        zone_fallbacks[i].conductor = NULL;
        void *zone = *(void **)((char *)self + 0x50);
        for (int e = 0; zone && e < 32 && !*((uint8_t *)self + 0x59); e++)
            // A destroyed collider (its scene unloading) has a null m_CachedPtr.
            if (zone_entries[e].zone == zone && zone_entries[e].time >= since - 10
                && *(void **)((char *)zone_entries[e].collider + 0x10)) {
                stay_on_stay(self, zone_entries[e].collider, NULL);
                if (*((uint8_t *)self + 0x59))
                    __android_log_print(ANDROID_LOG_INFO, "Bunker", "Story event continued: the player passed its zone %.1f s ago",
                                        since - zone_entries[e].time);
            }
    }
    if (stay_update_original) ((void (*)(void *, void *))stay_update_original)(self, method);
}

/** Points the class's OnStateUpdate slot (after OnStateBegin) at stay_update. */
static void route_stay_update(void *klass, uint8_t *base) {
    uintptr_t *slots = klass;
    for (int i = 0; i < 0x100; i++) {
        if (slots[i] != stay_begin) continue;
        if (slots[i + 2] == (uintptr_t)(base + game_rva(0x3A05C64))) {
            stay_update_original = slots[i + 2];
            slots[i + 2] = (uintptr_t)stay_update;
        }
        return;
    }
}

static uint8_t *game_base;

/** Runs at the start of InternalFiniteStateMachine.ChangeState with the next state. */
__attribute__((visibility("hidden"), used)) void state_changing(void *state) {
    void *list = state ? *(void **)((char *)state + 0x48) : NULL;
    void *items = list ? *(void **)((char *)list + 0x10) : NULL;
    int size = list ? *(int *)((char *)list + 0x18) : 0;
    void *stay = NULL, *stay_zone = NULL, *enter_zone = NULL;
    for (int i = 0; items && i < size && i < 8; i++) {
        void *conductor = ((void **)((char *)items + 0x20))[i];
        void *klass = conductor ? *(void **)conductor : NULL;
        if (!klass) continue;
        if (!stay_class && !strcmp(*(const char **)((char *)klass + 0x10), "EventTriggerOnStayCollision")) {
            stay_class = klass;
            route_stay_update(klass, game_base);
        }
        if (!enter_class && !strcmp(*(const char **)((char *)klass + 0x10), "EventTriggerOnEnterCollision")) enter_class = klass;
        if (klass == stay_class) { stay = conductor; stay_zone = *(void **)((char *)conductor + 0x50); }
        if (klass == enter_class) enter_zone = *(void **)((char *)conductor + 0x58);
    }
    if (!stay || !stay_zone || stay_zone != enter_zone) return;
    int slot = 0;
    for (int i = 0; i < 8; i++) if (zone_fallbacks[i].conductor == stay || !zone_fallbacks[i].conductor) { slot = i; break; }
    zone_fallbacks[slot] = (ZoneFallback){stay, now_seconds()};
}

static const uint32_t kChangeState[4] = {0xa9ba6ffcu, 0xa90167fau, 0xa9025ff8u, 0xa90357f6u};
__attribute__((visibility("hidden"), used)) uintptr_t change_state_resume;
__attribute__((naked)) static void change_state_hook(void) {
    __asm__ volatile(
        "stp x0, x1, [sp, #-48]!\n"
        "stp x2, x3, [sp, #16]\n"
        "str x30, [sp, #32]\n"
        "mov x0, x1\n"
        "bl state_changing\n"
        "ldr x30, [sp, #32]\n"
        "ldp x2, x3, [sp, #16]\n"
        "ldp x0, x1, [sp], #48\n"
        "stp x28, x27, [sp, #-0x60]!\n"
        "stp x26, x25, [sp, #0x10]\n"
        "stp x24, x23, [sp, #0x20]\n"
        "stp x22, x21, [sp, #0x30]\n"
        "adrp x16, change_state_resume\n"
        "ldr x16, [x16, :lo12:change_state_resume]\n"
        "br x16\n");
}

static const uint32_t kTriggerEnter[4] = {0xf81d0ff5u, 0xa9014ff4u, 0xa9027bfdu, 0x910083fdu};
__attribute__((visibility("hidden"), used)) uintptr_t trigger_enter_resume;
__attribute__((naked)) static void trigger_enter_hook(void) {
    __asm__ volatile(
        "stp x0, x1, [sp, #-48]!\n"
        "stp x2, x3, [sp, #16]\n"
        "str x30, [sp, #32]\n"
        "bl zone_entered\n"
        "ldr x30, [sp, #32]\n"
        "ldp x2, x3, [sp, #16]\n"
        "ldp x0, x1, [sp], #48\n"
        "str x21, [sp, #-0x30]!\n"
        "stp x20, x19, [sp, #0x10]\n"
        "stp x29, x30, [sp, #0x20]\n"
        "add x29, sp, #0x20\n"
        "adrp x16, trigger_enter_resume\n"
        "ldr x16, [x16, :lo12:trigger_enter_resume]\n"
        "br x16\n");
}

static int hook_event_zones(uint8_t *base) {
    game_base = base;
    stay_on_stay = (void (*)(void *, void *, void *))(base + game_rva(0x2984420));
    stay_begin = (uintptr_t)(base + game_rva(0x2984210));
    change_state_resume = (uintptr_t)(base + game_rva(0x3A0ECF8) + 16);
    trigger_enter_resume = (uintptr_t)(base + game_rva(0x363082C) + 16);
    if (hook((uint32_t *)(base + game_rva(0x3A0ECF8)), kChangeState, change_state_hook)) return -1;
    return hook((uint32_t *)(base + game_rva(0x363082C)), kTriggerEnter, trigger_enter_hook);
}

static int hook_frame_rate(uint8_t *base) {
    time_unscaled_delta = (float (*)(void *))(base + game_rva(0x4D7ED90));
    time_fixed_delta = (float (*)(void *))(base + game_rva(0x4D7EDC4));
    time_set_fixed_delta = (void (*)(float, void *))(base + game_rva(0x4D7EDF8));
    time_frame_count = (int (*)(void *))(base + game_rva(0x4D7EF50));
    fixed_process_resume = (uintptr_t)(base + game_rva(0x2D5F7A0) + 16);
    battle_process = (uintptr_t)(base + game_rva(0x37DC3D0));
    if (hook((uint32_t *)(base + game_rva(0x2D5F7A0)), kFixedProcessPrologue, fixed_process_hook)) return -1;
    return hook((uint32_t *)(base + game_rva(0x2A6530C)), kBattleStepCall, battle_step_hook);
}

static void *game_library;
static void *game_symbol(const char *name) {
    void *value = dlsym(game_library, name);
    if (!strcmp(name, "il2cpp_get_corlib") || !strcmp(name, "il2cpp_class_from_name"))
        return unity_start_symbol(name, value);
    return value;
}
static void bunker_log(const char *message) { __android_log_print(ANDROID_LOG_INFO, "Bunker", "%s", message); }

// IronSource.showRewardedVideo starts "stp x20, x19, [sp, #-0x20]!; stp x29, x30, [sp, #0x10];
// add x29, sp, #0x10; adrp x20, ..."; the hook replaces the whole method.
static const uint32_t kShowRewardedVideo[4] = {0xa9be4ff4u, 0xa9017bfdu, 0x910043fdu, 0xd00237f4u};

static void hook_roulette_ads(uint8_t *base) {
    if (roulette_ads_init(game_symbol, bunker_log, NULL) || hook((uint32_t *)(base + game_rva(0x3291FB4)), kShowRewardedVideo, (void (*)(void))roulette_ads_show))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Special Gift Roulette: unsupported game binary; the video ad stays");
}

// The in-game Bunker button opens the launcher through GameProcessProvider.openBunker(),
// called on Unity's thread with the class found here (on the app's own class loader).
static JavaVM *java;
static jclass game_process, game_filter;
// Unlimited is a render target. Idle and heat divide the screen's update rate.
// Only the Android launcher supplies it. Switch disables both pacing options.
static int android_refresh;

JNIEnv *bunker_filter_env(jclass *filter) {
    JNIEnv *env = NULL;
    *filter = game_filter;
    if (!java || (*java)->GetEnv(java, (void **)&env, JNI_VERSION_1_6) != JNI_OK) return NULL;
    return env;
}

static void open_bunker(void) {
    JNIEnv *env = NULL;
    if (!java || !game_process) return;
    if ((*java)->GetEnv(java, (void **)&env, JNI_VERSION_1_6) != JNI_OK && (*java)->AttachCurrentThread(java, &env, NULL) != JNI_OK) return;
    jmethodID open = (*env)->GetStaticMethodID(env, game_process, "openBunker", "()V");
    if (open) (*env)->CallStaticVoidMethod(env, game_process, open);
    if ((*env)->ExceptionCheck(env)) (*env)->ExceptionClear(env);
}

static int disable_effects, pending_supersample;
static void apply_effects(void) {
    if (disable_effects) render_effects_apply();
    if (pending_supersample && render_supersample_apply()) pending_supersample = 0;
    scene_lighting_tick();
}
static void picture_scaled(FrameStatsPicture *picture) {
    const char *name = render_scale_running(&picture->screen_width, &picture->screen_height);
    if (name) snprintf(picture->scaler, sizeof picture->scaler, "%s", name);
    picture->hdr = scene_output_hdr();
}
static void every_frame(void) {
    apply_effects();
    frame_stats_frame();
}

static const char *apply(int fps, int size, int idle, int heat, int effects_off, int upscale, int supersample, const char *display_path, char *message, size_t length) {
    Site list[8];
    int count = sites(fps, size, list);
    void *library = dlopen("libil2cpp.so", RTLD_NOW);
    void *symbol = library ? dlsym(library, "il2cpp_init") : NULL;
    Dl_info info;
    if (!symbol || !dladdr(symbol, &info)) {
        snprintf(message, length, "Game library not found: %s", dlerror());
        return message;
    }
    uint8_t *base = info.dli_fbase;
    uintptr_t init_rva = (uintptr_t)symbol - (uintptr_t)base;
    if (init_rva != 0x254D094 && init_rva != 0x24F7944)
        return "Unsupported game library: runtime patches were not applied";
    bunker_game_japanese = init_rva == 0x24F7944;
    game_library = library;
    unity_start_watch(symbol, dlsym(library, "il2cpp_init_utf16"), dlsym(library, "il2cpp_get_corlib"),
                      dlsym(library, "il2cpp_class_from_name"), bunker_log);
    // JP does not contain IronSource. Never touch its unrelated global RVA.
    if (!bunker_game_japanese) hook_roulette_ads(base);
    if (battle_mods_path[0]) {
        char path[1024];
        const char *slash = strrchr(battle_mods_path, '/');
        if (slash) {
            int n = snprintf(path, sizeof path, "%.*s/skip_startup.conf", (int)(slash - battle_mods_path), battle_mods_path);
            if (n > 0 && (size_t)n < sizeof path) bunker_startup_load(path);
#ifndef __SWITCH__
            if (n > 0 && (size_t)n < sizeof path && library_stories_enabled(path) &&
                library_stories_apply(base, bunker_game_japanese, write_word))
                bunker_log("Unlock All Stories: unsupported Library calls or code write failed");
#endif
        }
    }
    if (bunker_button_init(game_symbol, bunker_log, open_bunker))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Bunker button: the game's IL2CPP API is missing; no button in the top row");
    // The story's log and pause (story_touch.c): their files sit beside the saves.
    if (battle_mods_path[0]) {
        char folder[1024];
        const char *slash = strrchr(battle_mods_path, '/');
        snprintf(folder, sizeof folder, "%.*s", slash ? (int)(slash - battle_mods_path) : 0, battle_mods_path);
        if (story_touch_init(game_symbol, bunker_log, folder))
            __android_log_print(ANDROID_LOG_WARN, "Bunker", "Story log: the game's IL2CPP API is missing; no log or pause in the story");
    }
    if (battle_mods_path[0] && battle_mods_init(game_symbol, bunker_log, battle_mods_path))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Battle mods: the game's IL2CPP API is missing; no battle mods");
    else if (battle_mods_path[0] && battle_mods_ui_init(game_symbol, bunker_log))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Battle mods: the game's IL2CPP API is missing; no MODS button");
    // The global game's new player chooses the voice before the name (voice_language.c); the marker
    // that it was asked on this device sits beside the saves, as battle_mods.conf does.
    if (!bunker_game_japanese && battle_mods_path[0]) {
        char voice_marker[1024];
        const char *slash = strrchr(battle_mods_path, '/');
        int dir = slash ? (int)(slash - battle_mods_path) : 0;
        snprintf(voice_marker, sizeof voice_marker, "%.*s/voice_language.asked", dir, battle_mods_path);
        if (voice_language_init(game_symbol, bunker_log, voice_marker, 1))
            __android_log_print(ANDROID_LOG_WARN, "Bunker", "Voice language: the game's IL2CPP API is missing; no voice step for a new player");
    }
    // The free camera (free_cam.c): its setting sits beside the saves too. On a phone it is flown by touch as
    // well as by a controller.
    if (battle_mods_path[0]) {
        char free_cam_path[1024];
        const char *slash = strrchr(battle_mods_path, '/');
        int dir = slash ? (int)(slash - battle_mods_path) : 0;
        snprintf(free_cam_path, sizeof free_cam_path, "%.*s/free_cam.conf", dir, battle_mods_path);
        free_cam_touch(1);
        if (free_cam_init(game_symbol, bunker_log, free_cam_path, 1))
            __android_log_print(ANDROID_LOG_WARN, "Bunker", "Free camera: the game's IL2CPP API is missing; no free camera");
    }
    if (battle_live_init(game_symbol, bunker_log))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Battle live: the game's IL2CPP API is missing; no live battle values for the second screen");
    if (map_live_init(game_symbol, bunker_log))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Map live: the game's IL2CPP API is missing; no live place on the second screen's map");
    if (title_marker[0] && title_now_init(game_symbol, bunker_log, title_marker))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Title now: the game's IL2CPP API is missing; the next call returns to the title screen");
    uint32_t *snap = (uint32_t *)(base + game_rva(kSnapArrive.rva));
    if (*snap == kSnapArrive.original) write_word(snap, kSnapArrive.patched);
    else if (*snap != kSnapArrive.patched)
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Snapping lists: unsupported game binary; summon buttons can stop answering above 30 fps");
    if (text_buffer_fix(base, write_word))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Text builder: unsupported game binary; long texts can still overrun");
    if (remain_days_cap(base, write_word))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Remaining days: unsupported game binary; open campaigns show their full day count");
    if (gimmick_capacity_raise(base, write_word))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "World map: unsupported game binary; with the Original calendar, opening the map can hang");
    if (camera_edge_fix(base, write_word))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Story rooms: unsupported game binary; on very wide screens the camera stops short of the room's edge");
    if (menu_fixes_apply(base, write_word))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Menus: unsupported game binary; the enhancement EXP preview, the Friends list and the Hidden Stories list keep the game's own behaviour");
    if (hook_loadout(base))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Loadout: unsupported game binary; keeping the original resource loader");
    if (guerrilla_unlock_button(base, hook))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Guerrilla quests: unsupported game binary; Force Unlock shows before it exists");
    int lighting = scene_lighting_start(display_path, game_symbol, bunker_log, render_scale_capture);
    const char *scale = render_scale_init(upscale);  // before egl_sync_fix, whose lookups it joins
    if (scale) __android_log_print(ANDROID_LOG_WARN, "Bunker", "%s", scale);
    const char *egl = egl_sync_fix();
    if (egl) __android_log_print(ANDROID_LOG_WARN, "Bunker", "%s", egl);
    const char *play = play_services_fix(write_word);
    if (play) __android_log_print(ANDROID_LOG_WARN, "Bunker", "%s", play);
    const struct { uint32_t rva; const uint32_t *original; } hooks[] = {{0x2D5F7A0, kFixedProcessPrologue}, {0x2A6530C, kBattleStepCall},
        {0x3A0ECF8, kChangeState}, {0x363082C, kTriggerEnter}};
    // The event-zone hooks (2 and 3) go in at every frame rate; the frame-timing ones only above 30.
    for (int h = fps > 30 ? 0 : 2; h < 4; h++) {
        uint32_t *at = (uint32_t *)(base + game_rva(hooks[h].rva));
        if (at[0] == 0x58000050u) continue;
        for (int i = 0; i < 4; i++) if (at[i] != hooks[h].original[i]) {
            snprintf(message, length, "Unsupported game binary at 0x%X; nothing changed", hooks[h].rva);
            return message;
        }
    }
    for (int i = 0; i < count; i++) {
        uint32_t now = *(uint32_t *)(base + game_rva(list[i].rva));
        if (now != list[i].original && now != list[i].patched) {
            snprintf(message, length, "Unsupported game binary at 0x%X (found %08X); nothing changed", list[i].rva, now);
            return message;
        }
    }
    for (int i = 0; i < count; i++) {
        uint32_t *address = (uint32_t *)(base + game_rva(list[i].rva));
        if (*address != list[i].patched && write_word(address, list[i].patched)) {
            snprintf(message, length, "Could not write the game code at 0x%X", list[i].rva);
            return message;
        }
    }
    if (hook_event_zones(base)) {
        snprintf(message, length, "Could not write the game's story-event code");
        return message;
    }
    field_target = fps;
    if (fps > 30 && hook_frame_rate(base)) {
        snprintf(message, length, "Could not write the game's frame timing code");
        return message;
    }
    if (fps > 30 && (flying_mom_state = flying_mom_init(game_symbol, bunker_log)))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Flying Mama: the game's IL2CPP API is missing; it runs faster above 30 fps");
    if (fps > 30 && badge_pace_init(game_symbol, bunker_log))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Badge pacing: the game's IL2CPP API is missing; badges update every frame");
    if (fps > 30 && story_pace_init(game_symbol, bunker_log))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Story text pace: the game's IL2CPP API is missing; story text runs faster above 30 fps");
    if (fps > 30 && follower_pace_init(game_symbol, bunker_log))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Follower pace: the game's IL2CPP API is missing; a follower can fall behind above 30 fps");
    if (effects_off && render_effects_init(game_symbol, bunker_log, effects_off)) effects_off = 0;
    if (supersample && render_supersample_init(game_symbol, bunker_log, supersample)) {
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Supersampling: the game's IL2CPP API is missing; it draws at the screen's own resolution");
        supersample = 0;
    }
    pending_supersample = supersample;
    disable_effects = effects_off;
    int overlay = frame_stats_wanted(display_path);
    if (overlay && frame_stats_init(game_symbol, bunker_log)) {
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Frame rate overlay: the game's IL2CPP API is missing; no overlay");
        overlay = FRAME_STATS_OFF;
    }
    frame_stats_picture(picture_scaled);
    frame_stats_show(overlay);
    int cadence = render_pace_cadence(fps, android_refresh);
    if ((fps > 30 || effects_off || lighting || supersample || overlay) &&
        render_pace_init(game_symbol, bunker_log, cadence, idle, heat,
                         (effects_off || lighting || supersample || overlay) ? every_frame : NULL))
        __android_log_print(ANDROID_LOG_WARN, "Bunker", "Frame pacing: the game's IL2CPP API is missing; it draws every frame");
    return "";
}

/** Applies the choices; 0 keeps the game's own value. Returns "" or an error. */
JNIEXPORT jstring JNICALL Java_org_veritr1x_bunker_DisplayPatch_apply(JNIEnv *env, jclass cls, jint fps, jint refresh, jint size, jboolean idle, jboolean heat,
                                                                  jint effects_off, jint upscale, jint supersample, jstring display_path) {
    (void)cls;
    char message[160];
    if (!java && (*env)->GetJavaVM(env, &java) == JNI_OK) {
        jclass found = (*env)->FindClass(env, "org/veritr1x/bunker/GameProcessProvider");
        if (found) game_process = (*env)->NewGlobalRef(env, found);
        else (*env)->ExceptionClear(env);
        found = (*env)->FindClass(env, "org/veritr1x/bunker/GameFilter");
        if (found) game_filter = (*env)->NewGlobalRef(env, found);
        else (*env)->ExceptionClear(env);
    }
    if ((fps == FRAME_STATS_UNLIMITED ? refresh <= 0 || refresh > FRAME_STATS_UNLIMITED : fps && (fps < 30 || fps > 240))
        || (size && (size < H540 || size > DeviceMax || size == 5))
        || (supersample && ((supersample != 150 && supersample != 200) || size != DeviceMax)))
        return (*env)->NewStringUTF(env, "Unsupported display setting");
    const char *path = (*env)->GetStringUTFChars(env, display_path, NULL);
    if (!path) return NULL;
    android_refresh = refresh;
    const char *result = apply(fps, size, idle, heat, effects_off, upscale, supersample, path, message, sizeof message);
    (*env)->ReleaseStringUTFChars(env, display_path, path);
    return (*env)->NewStringUTF(env, result);
}

/** Where Lunar Tear marks that the game should go back to its title screen (title_now.c); before apply. */
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_DisplayPatch_titleMarker(JNIEnv *env, jclass cls, jstring path) {
    (void)cls;
    const char *chars = (*env)->GetStringUTFChars(env, path, NULL);
    if (!chars) return;
    snprintf(title_marker, sizeof title_marker, "%s", chars);
    char folder[sizeof title_marker];  // the save folder: the All in One's choice is there too (summon_select.h)
    snprintf(folder, sizeof folder, "%s", chars);
    char *slash = strrchr(folder, '/');
    if (slash) {
        *slash = 0;
        bunker_select_directory(folder);
    }
    (*env)->ReleaseStringUTFChars(env, path, chars);
}

/** Where the Arena battle mods keep their settings (battle_mods.c); before apply. */
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_DisplayPatch_battleModsPath(JNIEnv *env, jclass cls, jstring path) {
    (void)cls;
    const char *chars = (*env)->GetStringUTFChars(env, path, NULL);
    if (!chars) return;
    snprintf(battle_mods_path, sizeof battle_mods_path, "%s", chars);
    (*env)->ReleaseStringUTFChars(env, path, chars);
}

/** Where the second screen's marker is and where the player's place goes (map_live.c); before apply. */
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_DisplayPatch_mapLivePaths(JNIEnv *env, jclass cls, jstring marker, jstring target) {
    (void)cls;
    const char *marker_chars = (*env)->GetStringUTFChars(env, marker, NULL);
    const char *target_chars = marker_chars ? (*env)->GetStringUTFChars(env, target, NULL) : NULL;
    if (target_chars) {
        map_live_paths(marker_chars, target_chars);
        (*env)->ReleaseStringUTFChars(env, target, target_chars);
    }
    if (marker_chars) (*env)->ReleaseStringUTFChars(env, marker, marker_chars);
}

/** Where the second screen's marker is and where the live battle values go (battle_live.c); before apply. */
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_DisplayPatch_battleLivePaths(JNIEnv *env, jclass cls, jstring marker, jstring target) {
    (void)cls;
    const char *marker_chars = (*env)->GetStringUTFChars(env, marker, NULL);
    const char *target_chars = marker_chars ? (*env)->GetStringUTFChars(env, target, NULL) : NULL;
    if (target_chars) {
        battle_live_paths(marker_chars, target_chars);
        (*env)->ReleaseStringUTFChars(env, target, target_chars);
    }
    if (marker_chars) (*env)->ReleaseStringUTFChars(env, marker, marker_chars);
}

/** The device's heat as it changes (render_pace_set_thermal's levels). */
JNIEXPORT void JNICALL Java_org_veritr1x_bunker_DisplayPatch_thermal(JNIEnv *env, jclass cls, jint level) {
    (void)env, (void)cls;
    render_pace_set_thermal(level);
}

