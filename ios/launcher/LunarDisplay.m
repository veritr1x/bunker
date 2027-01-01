// Frame rate and resolution chosen in Pod Programs, for the iPhone and iPad build.
//
// Android rewrites a few game instructions (native/display_patch.c).
// iOS does not let an app change its code, so this does the same with data and
// calls, through the game's IL2CPP API, once per frame on Unity's main thread:
//
// - Frame rate: Application.targetFrameRate takes the desktop Unlimited value
//   or a rate capped at the screen's maximum. The presets (Config.LevelConfigs)
//   ask OnDemandRendering for it instead of 30, or of 10 in power saving and on Low.
// - Resolution: the presets with effects on (the start preset, Highest and
//   High) use the chosen RenderTargetSize; 540p and 640p go below the game's 720p.
//   (Texture size is Android only: Unity takes it on the command line.)
// - Field movement: characters move once per rendered frame while physics
//   keeps a 1/30 s step, so the physics step follows the frame time.
// - Battles advance one 30 Hz step per frame. BattleGame's simulation rate
//   keeps the game's value on frames where 1/30 s has built up and is -0.0 on
//   the frames between, which BattleGame.Update skips. Fractional steps crashed
//   the summon reveal, which runs on the battle code.
// - Window shape (window=fit): in a Stage Manager window or on a TV the picture keeps
//   the game's shape with black bars, instead of stretching (LunarWindow.m, LunarUpscale.m).
// - The settings, the game's window and the upscaler's choices go to the server
//   log as "[Display]" lines (LunarWindow.m), so an exported log shows them.
// - Upscaling: below the screen's own resolution, MetalFX upscales each frame
//   instead of plain stretching (LunarUpscale.m).
// - Effects: shadows, reflections and bloom chosen off are cleared in every
//   performance preset and the one in use is applied again (render_effects.c).
// - Above the screen's own resolution (native150, native200): the game draws
//   one and a half or two times larger and the layer shrinks each frame to the
//   screen, for smoother edges (render_supersample.c, shared with Android).
// - Drawing: above 30 fps it draws 30 a second after 2 s without a touch
//   outside battles, and 60 or 30 while the device is hot (render_pace.c,
//   shared with Android; it fixes up stale presets itself).
// - Campaign badges set their remaining time once a second instead of every
//   frame above 30 fps; each SetText rebuilt the label (badge_pace.c, shared
//   with Android).
// - Flying Mama counts frames, so it ran faster against its clock; its logic
//   now runs as 30 steps a second (flying_mom.c, shared with Android).
// - Story text shows a letter every frame, so pages read faster above 30 fps;
//   letters now come no faster than at 30 (story_pace.c, shared with Android).
// - Mama judged "not moving" by the distance covered in one frame and fell
//   behind above 30 fps; the distance follows the frame's length
//   (follower_pace.c, shared with Android).
// - Story-event zones: an event that waited for the player to walk into a zone
//   and timed out waits on that zone again after a 1.5 s balloon fade, but only
//   notices a player who is still inside. A player who crossed it during the
//   fade is missed and the event stops (6-4: Levania walks off the map); above
//   30 fps the faster story text puts players in that gap. When that fallback
//   (EventTriggerOnStayCollision) starts on a zone the player was in during
//   the last 10 s, it gets the player's collider as if they were still there.
//   The zones are watched each frame by bounds, and the conductors' begin and
//   update are reached through their classes' method tables. This applies at
//   every frame rate, the game's own 30 included.
// - Special Gift Roulette: once the menu's roulette has created ironSource's
//   agent, its showRewardedVideo raises the video's "rewarded" and "closed"
//   events at once instead (roulette_ads.c, shared with Android). This one
//   applies with any settings too.
//
// - Frame rate overlay: the rate, the frame times and the resolution on a card
//   over the game (frame_stats.c, shared with Android and the desktop players).
//
// The choices are read from tools/display.conf (android_display.py writes it).
// The outcome goes to tools/display.status, which Pod Programs shows.
#import <Metal/Metal.h>
#import <QuartzCore/QuartzCore.h>
#import <UIKit/UIKit.h>
#include <dlfcn.h>
#include <string.h>

#include "flying_mom.h"
#include "render/render_pace.h"
#include "ui/badge_pace.h"
#include "story_pace.h"
#include "follower_pace.h"
#include "render/render_effects.h"
#include "render/render_supersample.h"
#include "render/frame_stats.h"
#include "render/scene_lighting.h"
#import "LunarScene.h"
#include "ui/bunker_button.h"
#include "input/controller_actions.h"
#include "ui/story_touch.h"
#include "ui/title_now.h"
#include "roulette_ads.h"
#include "battle/battle_mods.h"
#include "camera/free_cam.h"
#include "voice_language.h"
#include "game_region.h"  // bunker_game_japanese, set below (GameIsJapanese)

typedef struct { void *pointer; } LTMethod;  // Il2Cpp MethodInfo starts with its code pointer.

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    LTMethod *(*class_get_method_from_name)(void *klass, const char *name, int args);
    void *(*class_get_field_from_name)(void *klass, const char *name);
    size_t (*field_get_offset)(void *field);
    void (*field_static_get_value)(void *field, void *value);
    void (*field_static_set_value)(void *field, void *value);
    void (*runtime_class_init)(void *klass);
    void *(*class_get_type)(void *klass);
    void *(*type_get_object)(void *type);
    uint32_t (*gchandle_new)(void *object, bool pinned);
    void (*gchandle_free)(uint32_t handle);
} il2cpp;

static int gFps, gSize;  // 0: the game's own.
static int gLighting;
static int gEffects;  // render_effects.c: 0 none chosen off or done, else applying
static int gSupersample;  // render_supersample.c: 0 not chosen or done, else applying
static int gFlyingMom = -1;  // flying_mom_route's result; -1 before flying_mom_init
static int gAds;  // roulette_ads_route_agent: 0 until the agent exists, then 1 (or -1).
static NSString *gStatusPath;
static NSString *gSettings = @"the game's own";  // display.conf in one line, for the log
static BOOL gKeepShape;  // window=fit: in a window of another shape, black bars instead of stretching
static CADisplayLink *gLink;

static struct {
    int (*frame_count)(void *);
    float (*unscaled_delta)(void *), (*fixed_delta)(void *);
    void (*set_fixed_delta)(float, void *);
    int (*target_frame_rate)(void *);
    void (*set_target_frame_rate)(int, void *);
    int (*render_interval)(void *);
    void (*set_render_interval)(int, void *);
    void *battle_counter;  // TurnbaseFrameCounterController._instance
    size_t battle_context, battle_game, simulation_rate;
} game;
typedef struct { float center[3], extents[3]; } LTBounds;
static struct {
    void *(*state_actor)(void *);
    size_t user_actor;  // StateActor._currentUserActor
    void *(*actor_collider)(void *game_object, void *);
    void *(*component)(void *game_object, void *type, BOOL inactive, void *);  // GetComponentInChildren(Type, bool)
    void *collider_type;  // System.Type of UnityEngine.Collider
    LTBounds (*bounds)(void *collider, void *);
    void (*zone_init)(void *zone, void *);
    void *(*zone_collider)(void *zone, void *);
    void (*on_stay)(void *self, void *collider, void *);
    size_t stay_zone, stay_invoked, enter_zone;
    void (*stay_begin)(void *, void *), (*stay_update)(void *, void *), (*enter_begin)(void *, void *);
} zones;
typedef struct { void *zone; double until, inside; uint32_t handle; } LTZone;  // The handle keeps the zone's memory.
static LTZone gZones[16];
typedef struct { void *conductor; double since; } LTFallback;
static LTFallback gFallbacks[8];
static int gLastFrame = -1;
static void *gLastBattle;
static float gBattleRate;
static uint32_t gWrittenRate;  // Compared as bits: the game's own 0 (paused) is not our -0.0.
static double gBattleTime;

static void WriteStatus(NSString *text) {
    [text writeToFile:gStatusPath atomically:YES encoding:NSUTF8StringEncoding error:nil];
}

static void *FindClass(const char *ns, const char *name) {
    size_t count = 0;
    void **assemblies = il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
    for (size_t i = 0; i < count; i++) {
        void *klass = il2cpp.class_from_name(il2cpp.assembly_get_image(assemblies[i]), ns, name);
        if (klass) return klass;
    }
    return NULL;
}

static void *Method(void *klass, const char *name, int args) {
    LTMethod *method = klass ? il2cpp.class_get_method_from_name(klass, name, args) : NULL;
    return method ? method->pointer : NULL;
}

static BOOL FieldOffset(void *klass, const char *name, size_t *offset) {
    void *field = klass ? il2cpp.class_get_field_from_name(klass, name) : NULL;
    if (field) *offset = il2cpp.field_get_offset(field);
    return field != NULL;
}

/** The presets: 30 frames, and 10 in power saving and on Low, become the chosen rate (30 without one); the effect presets get the chosen size. */
static BOOL PatchPresets(void) {
    void *config = FindClass("Dark.Component.PerformanceSetting", "Config");
    void *levels = config ? il2cpp.class_get_field_from_name(config, "LevelConfigs") : NULL;
    void *unSave = config ? il2cpp.class_get_field_from_name(config, "UnSavePowerTargetRenderFrameRate") : NULL;
    if (!levels || !unSave) return NO;
    il2cpp.runtime_class_init(config);
    uint8_t *array = NULL;
    il2cpp.field_static_get_value(levels, &array);
    if (!array) return NO;
    size_t length = *(size_t *)(array + 0x18);
    for (size_t i = 0; i < length; i++) {
        int32_t *entry = (int32_t *)(array + 0x20 + i * 12);  // LevelConfig: frame rate, RenderTargetSize, four flags.
        if (entry[0] == 30 || entry[0] == 10) entry[0] = gFps ? gFps : 30;
        if (gSize && i <= 2) entry[1] = gSize;
    }
    if (gFps) {
        int32_t rate = gFps;
        il2cpp.field_static_set_value(unSave, &rate);
    }
    return YES;
}

static BOOL Resolve(void) {
    void *time = FindClass("UnityEngine", "Time"), *application = FindClass("UnityEngine", "Application");
    void *rendering = FindClass("UnityEngine.Rendering", "OnDemandRendering");
    void *counter = FindClass("Dark.Game.TurnBattle", "TurnbaseFrameCounterController");
    void *component = FindClass("Adam.Framework.GameKit.TurnBattle", "BattleComponent");
    void *context = FindClass("Adam.Framework.GameKit.TurnBattle", "BattleContext");
    void *battle = FindClass("Adam.Framework.GameKit.TurnBattle", "BattleGame");
    game.frame_count = Method(time, "get_frameCount", 0);
    game.unscaled_delta = Method(time, "get_unscaledDeltaTime", 0);
    game.fixed_delta = Method(time, "get_fixedDeltaTime", 0);
    game.set_fixed_delta = Method(time, "set_fixedDeltaTime", 1);
    game.target_frame_rate = Method(application, "get_targetFrameRate", 0);
    game.set_target_frame_rate = Method(application, "set_targetFrameRate", 1);
    game.render_interval = Method(rendering, "get_renderFrameInterval", 0);
    game.set_render_interval = Method(rendering, "set_renderFrameInterval", 1);
    game.battle_counter = counter ? il2cpp.class_get_field_from_name(counter, "_instance") : NULL;
    if (counter) il2cpp.runtime_class_init(counter);
    return game.frame_count && game.unscaled_delta && game.fixed_delta && game.set_fixed_delta && game.target_frame_rate
        && game.set_target_frame_rate && game.render_interval && game.set_render_interval && game.battle_counter
        && FieldOffset(component, "_battleContext", &game.battle_context) && FieldOffset(context, "_game", &game.battle_game)
        && FieldOffset(battle, "_simulationRate", &game.simulation_rate);
}

/** Gives the live battle one whole step each 1/30 s; the game's own rate (1x, fast or paused) is kept as the base. */
static void StepBattle(float delta) {
    uint8_t *counter = NULL;
    il2cpp.field_static_get_value(game.battle_counter, &counter);
    uint8_t *context = counter ? *(uint8_t **)(counter + game.battle_context) : NULL;
    uint8_t *battle = context ? *(uint8_t **)(context + game.battle_game) : NULL;
    if (!battle) return;
    float *rate = (float *)(battle + game.simulation_rate);
    uint32_t bits;
    memcpy(&bits, rate, sizeof bits);
    if (battle != gLastBattle || bits != gWrittenRate) { gLastBattle = battle; gBattleRate = *rate; }
    // At most one step per frame, as before; a long frame doesn't build a backlog.
    gBattleTime += 30.0 * delta;
    float written = -0.f;
    if (gBattleTime >= 1.0) { gBattleTime = gBattleTime >= 2.0 ? 0.0 : gBattleTime - 1.0; written = gBattleRate; }
    memcpy(&gWrittenRate, &written, sizeof written);
    *rate = written;
}

/** Whether a Unity object still exists: destroyed ones (a scene unloading) clear m_CachedPtr. */
static BOOL Alive(void *object) {
    return object && *(void **)((uint8_t *)object + 0x10);
}

static void Unwatch(LTZone *zone) {
    if (zone->handle) il2cpp.gchandle_free(zone->handle);
    *zone = (LTZone){0};
}

/** EventTriggerOnEnterCollision.OnStateBegin: the event starts waiting on a zone; watch it for a minute. */
static void ZoneEnterBegin(void *self, void *method) {
    zones.enter_begin(self, method);
    void *zone = *(void **)((uint8_t *)self + zones.enter_zone);
    if (!zone) return;
    int slot = 0;
    for (int i = 0; i < 16; i++) {
        if (gZones[i].zone == zone) { slot = i; break; }
        if (gZones[i].until < gZones[slot].until) slot = i;
    }
    if (gZones[slot].zone != zone) {
        Unwatch(&gZones[slot]);
        gZones[slot] = (LTZone){zone, 0, -1e9, il2cpp.gchandle_new(zone, false)};
    }
    gZones[slot].until = CACurrentMediaTime() + 60;
}

/** EventTriggerOnStayCollision.OnStateBegin: a fallback starts on a zone the player may have just crossed. */
static void ZoneStayBegin(void *self, void *method) {
    zones.stay_begin(self, method);
    int slot = 0;
    for (int i = 0; i < 8; i++) if (gFallbacks[i].conductor == self || !gFallbacks[i].conductor) { slot = i; break; }
    gFallbacks[slot] = (LTFallback){self, CACurrentMediaTime()};
}

/** The player's collider (what OnStay compares with), or NULL. */
static void *PlayerCollider(void) {
    uint8_t *actor = zones.state_actor(NULL);
    void *body = actor ? *(void **)(actor + zones.user_actor) : NULL;
    void *object = Alive(body) ? zones.actor_collider(body, NULL) : NULL;
    void *collider = Alive(object) ? zones.component(object, zones.collider_type, NO, NULL) : NULL;
    return Alive(collider) ? collider : NULL;
}

/** EventTriggerOnStayCollision.OnStateUpdate (the empty one it inherits): continues a fallback the player crossed. */
static void ZoneStayUpdate(void *self, void *method) {
    zones.stay_update(self, method);
    for (int i = 0; i < 8; i++) {
        if (gFallbacks[i].conductor != self) continue;
        double since = gFallbacks[i].since;
        gFallbacks[i].conductor = NULL;
        void *zone = *(void **)((uint8_t *)self + zones.stay_zone);
        for (int z = 0; zone && z < 16; z++) {
            if (gZones[z].zone != zone || gZones[z].inside < since - 10) continue;
            void *collider = PlayerCollider();
            if (collider && !*((uint8_t *)self + zones.stay_invoked)) zones.on_stay(self, collider, NULL);
            if (*((uint8_t *)self + zones.stay_invoked))
                NSLog(@"[LunarTear] Story event continued: the player passed its zone %.1f s ago", since - gZones[z].inside);
        }
    }
}

static BOOL Overlaps(LTBounds a, LTBounds b) {
    for (int i = 0; i < 3; i++)
        if (fabsf(a.center[i] - b.center[i]) > a.extents[i] + b.extents[i]) return NO;
    return YES;
}

/** Notes when the player is inside a watched zone. */
static void WatchZones(void) {
    double now = CACurrentMediaTime();
    void *player = NULL;
    for (int i = 0; i < 16; i++) {
        if (!gZones[i].zone) continue;
        if (gZones[i].until < now || !Alive(gZones[i].zone)) { Unwatch(&gZones[i]); continue; }
        if (!player && !(player = PlayerCollider())) return;
        zones.zone_init(gZones[i].zone, NULL);
        void *collider = zones.zone_collider(gZones[i].zone, NULL);
        if (Alive(collider) && Overlaps(zones.bounds(player, NULL), zones.bounds(collider, NULL))) gZones[i].inside = now;
    }
}

/** Replaces the method-table entry (code pointer) that holds `from`; the entry after must hold `next`. */
static BOOL Reroute(void *klass, void *from, void *to, void *next, void *nextTo) {
    uintptr_t *words = klass;
    for (int i = 0; i < 0x200; i++) {
        if (words[i] != (uintptr_t)from) continue;
        if (next && words[i + 2] != (uintptr_t)next) return NO;
        words[i] = (uintptr_t)to;
        if (next) words[i + 2] = (uintptr_t)nextTo;
        return YES;
    }
    return NO;
}

/** The event-zone fix: finds the classes and points their begin and update entries at the functions above. */
static BOOL ResolveZones(void) {
    void *stay = FindClass("Dark.Conductor", "EventTriggerOnStayCollision");
    void *enter = FindClass("Dark.Conductor", "EventTriggerOnEnterCollision");
    void *conductor = FindClass("Adam.Framework.Gameplay.Paradigm.Core", "StateConductor");
    void *zone = FindClass("Adam.Framework.Physication", "ColliderBase");
    void *kernel = FindClass("Dark", "KernelState"), *actor = FindClass("Dark.Variable", "StateActor");
    void *animation = FindClass("Dark.Calculator", "AnimationActor");
    void *object = FindClass("UnityEngine", "GameObject"), *collider = FindClass("UnityEngine", "Collider");
    if (!stay || !enter || !conductor || !zone || !kernel || !actor || !animation || !object || !collider) return NO;
    zones.state_actor = Method(kernel, "get_StateActor", 0);
    zones.actor_collider = Method(animation, "GetCollider", 1);
    zones.component = Method(object, "GetComponentInChildren", 2);
    zones.collider_type = il2cpp.type_get_object(il2cpp.class_get_type(collider));
    zones.bounds = Method(collider, "get_bounds", 0);
    zones.zone_init = Method(zone, "IfNeedInitialize", 0);
    zones.zone_collider = Method(zone, "get_Collider", 0);
    zones.on_stay = Method(stay, "OnStay", 1);
    zones.stay_begin = Method(stay, "OnStateBegin", 0);
    zones.enter_begin = Method(enter, "OnStateBegin", 0);
    zones.stay_update = Method(conductor, "OnStateUpdate", 0);
    if (!zones.state_actor || !zones.actor_collider || !zones.component || !zones.collider_type || !zones.bounds
        || !zones.zone_init || !zones.zone_collider || !zones.on_stay || !zones.stay_begin || !zones.enter_begin || !zones.stay_update
        || !FieldOffset(actor, "_currentUserActor", &zones.user_actor) || !FieldOffset(stay, "_colliderBase", &zones.stay_zone)
        || !FieldOffset(stay, "_hasInvoked", &zones.stay_invoked) || !FieldOffset(enter, "_colliderBase", &zones.enter_zone)) return NO;
    il2cpp.runtime_class_init(stay);
    il2cpp.runtime_class_init(enter);
    // OnStateUpdate is the slot after OnStateBegin (StateConductor slots 11 and 12).
    return Reroute(stay, zones.stay_begin, ZoneStayBegin, zones.stay_update, ZoneStayUpdate)
        && Reroute(enter, zones.enter_begin, ZoneEnterBegin, NULL, NULL);
}

@interface LTDisplayTicker : NSObject
@end
// Unity starts its player a run loop turn after the app becomes active, so the
// first ticks can come before its engine managers exist; Time and Application
// then read a null manager (the crash at 0xc8). In the 3.7.1 UnityFramework the
// managers are a table at 0x639c930 (GetManagerFromContext at 0xd2d058) and the
// time manager is entry 7; in the Japanese game's, 0x5c3d930 (at 0x8f43d4)
// (ios/python/ios_region_map.py, UNITY_MANAGERS). Another build skips the check.
static BOOL UnityStarted(void) {
    static void **timeManager;
    static BOOL unchecked;
    if (unchecked) return YES;
    if (!timeManager) {
        Dl_info info;
        if (!dladdr((void *)il2cpp.domain_get, &info)) { unchecked = YES; return YES; }
        uint8_t *base = info.dli_fbase;
        uintptr_t load = bunker_game_japanese ? 0x8f43dc : 0xd2d060, table = bunker_game_japanese ? 0x5c3d930 : 0x639c930;
        if (*(uint32_t *)(base + load) != 0xf860d900) { unchecked = YES; return YES; }  // ldr x0, [x8, w0, sxtw #3]
        timeManager = (void **)(base + table) + 7;
    }
    return *timeManager != NULL;
}

// Developer check only: launched with LUNAR_GPU_CAPTURE=<seconds> (and METAL_CAPTURE_ENABLED=1),
// the GPU work of one display frame that many seconds after Unity starts is saved to
// Documents/frame.gputrace, for Xcode to replay. Players cannot set it.
static void CaptureGPU(void) {
    static double start, began;
    static int state;  // 0 waiting, 1 capturing, 2 done
    const char *after = getenv("LUNAR_GPU_CAPTURE");
    if (!after || state == 2) return;
    double now = CACurrentMediaTime();
    if (!start) start = now;
    MTLCaptureManager *manager = MTLCaptureManager.sharedCaptureManager;
    if (state == 0 && now - start >= atof(after)) {
        NSString *documents = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
        NSURL *url = [NSURL fileURLWithPath:[documents stringByAppendingPathComponent:@"frame.gputrace"]];
        [NSFileManager.defaultManager removeItemAtURL:url error:nil];
        MTLCaptureDescriptor *descriptor = [MTLCaptureDescriptor new];
        descriptor.captureObject = MTLCreateSystemDefaultDevice();
        descriptor.destination = MTLCaptureDestinationGPUTraceDocument;
        descriptor.outputURL = url;
        NSError *error = nil;
        if (![manager supportsDestination:MTLCaptureDestinationGPUTraceDocument] || ![manager startCaptureWithDescriptor:descriptor error:&error]) {
            NSLog(@"[LunarTear] GPU capture: could not start (%@)", error.localizedDescription ?: @"documents not supported");
            state = 2;
            return;
        }
        NSLog(@"[LunarTear] GPU capture: started");
        state = 1, began = now;
    } else if (state == 1 && now - began >= 0.1) {
        [manager stopCapture];
        NSLog(@"[LunarTear] GPU capture: saved Documents/frame.gputrace");
        state = 2;
    }
}

@implementation LTDisplayTicker
- (void)tick:(CADisplayLink *)link {
    static BOOL ready;
    static int waited;
    if (!UnityStarted()) { waited++; return; }
    CaptureGPU();
    if (!ready) {
        if (waited) { NSLog(@"[LunarTear] display: waited %d frames for Unity to start", waited); waited = 0; }
        if (!il2cpp.domain_get()) return;
        if (gFps && !Resolve()) return;
        if (!PatchPresets()) return;  // Config is in the game assembly; it loads with the others.
        if (!ResolveZones()) NSLog(@"[LunarTear] display: story-event zone fix not available in this game build");
        ready = YES;
        if (gFps || gSize) WriteStatus(@"ok");
    }
    if (!gAds && (gAds = roulette_ads_route_agent()))
        NSLog(@"[LunarTear] Special Gift Roulette: %@", gAds > 0 ? @"video ad skipped" : [NSString stringWithFormat:@"not available (%d)", gAds]);
    // After PatchPresets, so applying the preset again keeps the chosen frame rate and resolution.
    if (gEffects && render_effects_apply()) gEffects = 0;
    if (gSupersample && render_supersample_apply()) gSupersample = 0;
    if (gLighting) scene_lighting_tick();
    LTSceneUpdate();
    int startup = bunker_startup_frame();
    if (!startup && !zones.stay_update && !gFps && gAds && !gEffects && !gSupersample && !gLighting && !LTSceneRequested()) { [link invalidate]; gLink = nil; return; }  // Nothing more to watch.
    if (!gFps) {  // The game's own 30 fps: only the story-event zones.
        if (zones.stay_update) WatchZones();
        return;
    }
    int frame = game.frame_count(NULL);
    if (frame == gLastFrame) return;
    gLastFrame = frame;
    if (game.target_frame_rate(NULL) != gFps) game.set_target_frame_rate(gFps, NULL);
    // A preset applied before the table changed asked for fewer frames (render_pace.c does this itself).
    if (!render_pace_active() && game.render_interval(NULL) > 1) game.set_render_interval(1, NULL);
    float delta = game.unscaled_delta(NULL);
    follower_pace_frame(delta);
    float physics = render_pace_step(delta, gFps);
    if (physics && game.fixed_delta(NULL) != physics) game.set_fixed_delta(physics, NULL);
    StepBattle(delta);
    if (!gFlyingMom && (gFlyingMom = flying_mom_route()) < 0)
        NSLog(@"[LunarTear] Flying Mama: not available in this game build (%d); it runs faster above 30 fps", gFlyingMom);
    if (zones.stay_update) WatchZones();
    // Developer check only: launch with LUNAR_DISPLAY_LOG set to log the measured rate every 5 s.
    static double since; static int sinceFrame;
    if (getenv("LUNAR_DISPLAY_LOG") && CACurrentMediaTime() - since >= 5) {
        if (since > 0) NSLog(@"[LunarTear] display: %.1f frames/s, target %d, render interval %d, physics step %.4f",
            (frame - sinceFrame) / (CACurrentMediaTime() - since), game.target_frame_rate(NULL), game.render_interval(NULL), game.fixed_delta(NULL));
        since = CACurrentMediaTime(); sinceFrame = frame;
    }
}
@end

// RenderTargetSize, from the game's metadata: H540 3, H640 4, HD 5 (its own), FullHD 6, WQHD 7, DeviceMax 8.
static int RenderTargetSize(NSString *name) {
    if ([name isEqual:@"540"]) return 3;
    if ([name isEqual:@"640"]) return 4;
    if ([name isEqual:@"1080"]) return 6;
    if ([name isEqual:@"1440"]) return 7;
    if ([name isEqual:@"native"] || [name isEqual:@"native150"] || [name isEqual:@"native200"]) return 8;
    return 0;
}

// Above the screen's own resolution (render_supersample.c): the percent of it to draw at, or 0.
static int Supersample(NSString *name) {
    return [@{@"native150": @150, @"native200": @200}[name] intValue];
}

static void *IL2CPPSymbol(const char *name) { return dlsym(RTLD_DEFAULT, name); }

// The Global or the Japanese game, by where il2cpp_init lies in UnityFramework (as display_patch.c does on
// Android): the same code, at other addresses (ios/python/ios_region_map.py, IL2CPP_INIT). The bundle ID
// says nothing: a second copy has its own.
int bunker_game_japanese;
static BOOL GameIsJapanese(void) {
    void *init = dlsym(RTLD_DEFAULT, "il2cpp_init");
    Dl_info info;
    if (!init || !dladdr(init, &info)) return NO;
    return (uintptr_t)init - (uintptr_t)info.dli_fbase == 0x12df0a0;
}
void LTOpenBunker(void);  // LunarLauncher.m
static void GameLog(const char *message) { NSLog(@"[LunarTear] %s", message); }

void LTUpscaleStart(BOOL upscale);  // LunarUpscale.m
CGSize LTUpscaleOutput(void);
/** The frame rate overlay's second line: what MetalFX writes while it runs, else the game's window in pixels. */
static void PictureShown(FrameStatsPicture *picture) {
    CGSize size = LTUpscaleOutput();
    if (size.width > 0) strlcpy(picture->scaler, "MetalFX", sizeof picture->scaler);
    else for (UIWindow *window in UIApplication.sharedApplication.windows) {
        CALayer *layer = window.rootViewController.view.layer;
        if (![layer isKindOfClass:CAMetalLayer.class]) continue;
        CGFloat scale = window.screen.nativeScale;
        size = CGSizeMake(round(layer.bounds.size.width * scale), round(layer.bounds.size.height * scale));
        break;
    }
    if (size.width > 0) picture->screen_width = (int)size.width, picture->screen_height = (int)size.height;
    picture->hdr = LTSceneShowing();
}
void LTDisplayLog(NSString *line);  // LunarWindow.m
/** Battle mods' lines: the device log and the Lunar Tear log, so an exported log has them. */
static void BattleModsLog(const char *message) {
    NSLog(@"[LunarTear] %s", message);
    LTDisplayLog([NSString stringWithUTF8String:message]);
}

void LTDisplayStart(NSString *toolsRoot) {
    gStatusPath = [toolsRoot stringByAppendingPathComponent:@"display.status"];
    NSString *conf = [NSString stringWithContentsOfFile:[toolsRoot stringByAppendingPathComponent:@"display.conf"] encoding:NSUTF8StringEncoding error:nil];
    NSInteger screen = UIScreen.mainScreen.maximumFramesPerSecond;
    BOOL idle = NO, heat = NO, upscale = NO;
    int effectsOff = 0, supersample = 0;
    for (NSString *line in [conf componentsSeparatedByString:@"\n"]) {
        NSArray *pair = [line componentsSeparatedByString:@"="];
        if (pair.count != 2) continue;
        NSString *key = [pair[0] stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
        NSString *value = [pair[1] stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
        if ([key isEqual:@"fps"]) {
            NSInteger rate = [value isEqual:@"max"] ? screen : MIN(value.integerValue, screen);
            gFps = [value isEqual:@"1000"] ? FRAME_STATS_UNLIMITED : (rate > 30 ? (int)MIN(rate, 240) : 0);
        }
        if ([key isEqual:@"resolution"]) {
            gSize = RenderTargetSize(value);
            supersample = Supersample(value);
        }
        if ([key isEqual:@"idle"]) idle = [value isEqual:@"on"];
        if ([key isEqual:@"heat"]) heat = [value isEqual:@"on"];
        if ([key isEqual:@"upscale"]) upscale = [value isEqual:@"metalfx"];
        if ([key isEqual:@"window"]) gKeepShape = [value isEqual:@"fit"];
        if ([value isEqual:@"off"] && [key isEqual:@"shadows"]) effectsOff |= RENDER_EFFECTS_SHADOWS;
        if ([value isEqual:@"off"] && [key isEqual:@"reflections"]) effectsOff |= RENDER_EFFECTS_REFLECTIONS;
        if ([value isEqual:@"off"] && [key isEqual:@"bloom"]) effectsOff |= RENDER_EFFECTS_BLOOM;
    }
    NSMutableArray *lines = [NSMutableArray array];
    for (NSString *line in [conf componentsSeparatedByString:@"\n"]) {
        NSString *trimmed = [line stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
        if (trimmed.length) [lines addObject:trimmed];
    }
    if (lines.count) gSettings = [lines componentsJoinedByString:@" "];
    // The story-event zone fix runs with the game's own settings too; display.status reports chosen settings only.
    BOOL chosen = gFps || gSize;
    if (!chosen) [NSFileManager.defaultManager removeItemAtPath:gStatusPath error:nil];
#define LOAD(name) if (!(*(void **)&il2cpp.name = dlsym(RTLD_DEFAULT, "il2cpp_" #name))) { if (chosen) WriteStatus(@"error=il2cpp-missing"); return; }
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_method_from_name)
    LOAD(class_get_field_from_name) LOAD(field_get_offset) LOAD(field_static_get_value) LOAD(field_static_set_value) LOAD(runtime_class_init)
    LOAD(class_get_type) LOAD(type_get_object) LOAD(gchandle_new) LOAD(gchandle_free)
#undef LOAD
    bunker_game_japanese = GameIsJapanese();
    if (bunker_game_japanese) NSLog(@"[LunarTear] The Japanese game: its own words on the Bunker and MODS buttons; no roulette ads or voice step");
    // The Japanese game has no IronSource (its ads); as on Android, the roulette is left as it is.
    if (!bunker_game_japanese && roulette_ads_init(IL2CPPSymbol, GameLog, dlsym(RTLD_DEFAULT, "UnitySendMessage"))) {
        gAds = -1;
        NSLog(@"[LunarTear] Special Gift Roulette: the game's IL2CPP API is missing");
    }
    NSString *documents = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
    NSString *marker = [documents stringByAppendingPathComponent:@"saves/title.now"];  // gSaves: Lunar Tear writes it
    bunker_startup_load([documents stringByAppendingPathComponent:@"saves/skip_startup.conf"].fileSystemRepresentation);
    // ios_regions.library_story_sites reserves a zero-initialized byte at the
    // end of __DATA. Check the edition and the installed reader before use.
    NSString *switches = [NSString stringWithContentsOfFile:[documents stringByAppendingPathComponent:@"saves/skip_startup.conf"]
                                                  encoding:NSUTF8StringEncoding error:nil];
    if ([[switches componentsSeparatedByCharactersInSet:NSCharacterSet.newlineCharacterSet] containsObject:@"unlock_all_stories=on"]) {
        void *init = IL2CPPSymbol("il2cpp_init");
        Dl_info image;
        if (init && dladdr(init, &image)) {
            uint8_t *base = image.dli_fbase;
            uintptr_t offset = (uintptr_t)init - (uintptr_t)base;
            if (offset == (bunker_game_japanese ? 0x12df0a0 : 0x1717c50) &&
                *(const uint32_t *)(base + 0x49e0) == 0x52800020 && *(const uint32_t *)(base + 0x49e4) == 0xd65f03c0)
                base[bunker_game_japanese ? 0x6027ffc : 0x6787ffc] = 1;
        }
    }
    if (title_now_init(IL2CPPSymbol, GameLog, marker.fileSystemRepresentation))
        NSLog(@"[LunarTear] Title now: the game's IL2CPP API is missing; the next call returns to the title screen");
    NSString *battleMods = [documents stringByAppendingPathComponent:@"saves/battle_mods.conf"];
    if (battle_mods_init(IL2CPPSymbol, BattleModsLog, battleMods.fileSystemRepresentation))
        NSLog(@"[LunarTear] Battle mods: the game's IL2CPP API is missing; no battle mods");
    else if (battle_mods_ui_init(IL2CPPSymbol, BattleModsLog))
        NSLog(@"[LunarTear] Battle mods: the game's IL2CPP API is missing; no MODS button");
    // The free camera (free_cam.c): its setting sits beside the saves too. On a phone it is flown by touch as
    // well as by a controller.
    NSString *freeCamera = [documents stringByAppendingPathComponent:@"saves/free_cam.conf"];
    free_cam_touch(1);
    if (free_cam_init(IL2CPPSymbol, GameLog, freeCamera.fileSystemRepresentation, 1))
        NSLog(@"[LunarTear] Free camera: the game's IL2CPP API is missing; no free camera");
    // A new player of the Global game chooses the voice before the name (voice_language.c); asked once per
    // device. The Japanese game is left alone, as on Android.
    NSString *voiceMarker = [documents stringByAppendingPathComponent:@"saves/voice_language.asked"];
    if (!bunker_game_japanese && voice_language_init(IL2CPPSymbol, GameLog, voiceMarker.fileSystemRepresentation, 1))
        NSLog(@"[LunarTear] Voice language: the game's IL2CPP API is missing; no voice step for a new player");
    bunker_filter_directory([documents stringByAppendingPathComponent:@"saves"].fileSystemRepresentation);
    if (bunker_button_init(IL2CPPSymbol, GameLog, LTOpenBunker))
        NSLog(@"[LunarTear] Bunker button: the game's IL2CPP API is missing; no button in the top row");
    if (story_touch_init(IL2CPPSymbol, GameLog, [documents stringByAppendingPathComponent:@"saves"].fileSystemRepresentation))
        NSLog(@"[LunarTear] Story log: the game's IL2CPP API is missing; no log or pause in the story");
    if (gFps && (gFlyingMom = flying_mom_init(IL2CPPSymbol, GameLog)))
        NSLog(@"[LunarTear] Flying Mama: the game's IL2CPP API is missing");
    if (gFps > 30 && badge_pace_init(IL2CPPSymbol, GameLog))
        NSLog(@"[LunarTear] Badge pacing: the game's IL2CPP API is missing");
    if (gFps > 30 && story_pace_init(IL2CPPSymbol, GameLog))
        NSLog(@"[LunarTear] Story text pace: the game's IL2CPP API is missing");
    if (gFps > 30 && follower_pace_init(IL2CPPSymbol, GameLog))
        NSLog(@"[LunarTear] Follower pace: the game's IL2CPP API is missing");
    NSString *displayPath = [toolsRoot stringByAppendingPathComponent:@"display.conf"];
    gLighting = scene_lighting_start(displayPath.fileSystemRepresentation, IL2CPPSymbol, GameLog, LTSceneCapture);
    // Supersampling disables MetalFX. Scene color and HDR still use the capture path.
    if (supersample) upscale = NO;
    if (upscale || LTSceneRequested()) LTUpscaleStart(upscale);
    if (effectsOff && !render_effects_init(IL2CPPSymbol, GameLog, effectsOff)) gEffects = 1;
    if (supersample && !render_supersample_init(IL2CPPSymbol, GameLog, supersample)) gSupersample = 1;
    int overlay = frame_stats_wanted(displayPath.fileSystemRepresentation);
    if (overlay && frame_stats_init(IL2CPPSymbol, GameLog)) {
        NSLog(@"[LunarTear] Frame rate overlay: the game's IL2CPP API is missing; no overlay");
        overlay = FRAME_STATS_OFF;
    }
    frame_stats_picture(PictureShown);
    frame_stats_show(overlay);
    if ((gFps && (idle || heat)) || overlay) {
        // Divide the screen cadence for idle and heat, even when the target is Unlimited.
        int cadence = render_pace_cadence(gFps, (int)screen);
        if (render_pace_init(IL2CPPSymbol, GameLog, cadence, idle, heat, overlay ? frame_stats_frame : NULL))
            NSLog(@"[LunarTear] Frame pacing: the game's IL2CPP API is missing");
        // thermalState: 0 nominal, 1 fair, 2 serious, 3 critical, as render_pace_set_thermal takes it.
        render_pace_set_thermal((int)NSProcessInfo.processInfo.thermalState);
        [NSNotificationCenter.defaultCenter addObserverForName:NSProcessInfoThermalStateDidChangeNotification object:nil
            queue:nil usingBlock:^(NSNotification *note) { render_pace_set_thermal((int)NSProcessInfo.processInfo.thermalState); }];
    }
    // IL2CPP starts while Unity finishes launching; the ticker begins once the app is active.
    __block id observer = [NSNotificationCenter.defaultCenter addObserverForName:UIApplicationDidBecomeActiveNotification object:nil
        queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) {
            [NSNotificationCenter.defaultCenter removeObserver:observer];
            gLink = [CADisplayLink displayLinkWithTarget:[LTDisplayTicker new] selector:@selector(tick:)];
            float rate = gFps ? (float)screen : 30;  // At the game's own 30, don't ask the screen for more.
            if (@available(iOS 15.0, *)) gLink.preferredFrameRateRange = CAFrameRateRangeMake(30, rate, rate);
            else gLink.preferredFramesPerSecond = (NSInteger)rate;
            [gLink addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
        }];
}


/** The Display settings in use, in one line (LunarWindow.m logs it). */
NSString *LTDisplaySettings(void) { return gSettings; }

/** window=fit (LunarWindow.m, LunarUpscale.m): the picture keeps the game's shape in a window of another one. */
BOOL LTDisplayKeepShape(void) { return gKeepShape; }
