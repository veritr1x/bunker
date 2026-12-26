// Lunar Tear iOS launcher: runs the embedded server inside the game process.
//
// iOS suspends background apps, so a separate server app cannot serve the
// game while it is in front. This framework is loaded by the patched game's
// executable, starts the loopback server before Unity's first request, and
// shows a setup screen when game files are missing or the server fails.
#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>
#import <SystemConfiguration/SystemConfiguration.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#import <objc/runtime.h>
#include <stdlib.h>
#include "liblunar.h"
#include "rebind.h"
#import "LunarTools.h"
#import "LTTexts.h"

static NSString *const kMasterName = @"20240404193219.bin.e";
static NSString *gServerRoot, *gSaves, *gMessage;
static UIWindow *gWindow;
UIInterfaceOrientationMask LTMenuOrientations(void);  // which way up the menu may turn
static void RecheckOrientation(void);
static void HideLauncher(void);
static UIBackgroundTaskIdentifier gBackgroundTask;
static dispatch_queue_t gQueue;
// Tools edits the saves with the server stopped. The game keeps its own copy
// of the player's data, so after Tools it must restart before playing again.
static BOOL gToolsOpen, gRestartNeeded;

#pragma mark - Paths and files

static NSString *Documents(void) {
    return NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
}
static NSString *MasterPath(void) { return [gServerRoot stringByAppendingPathComponent:[@"assets/release" stringByAppendingPathComponent:kMasterName]]; }
static unsigned long long FileSize(NSString *path) {
    return [[[NSFileManager defaultManager] attributesOfItemAtPath:path error:nil] fileSize];
}
static BOOL HasCatalog(void) {
    for (NSString *p in @[@"assets/revisions/0/ios/list.bin", @"assets/revisions/0/list.bin"])
        if (FileSize([gServerRoot stringByAppendingPathComponent:p]) > 0) return YES;
    return NO;
}

// Copies the bundled, already-patched master data into place once. The asset
// folder the player copies in does not need a release directory.
static void EnsureMaster(void) {
    NSString *target = MasterPath();
    if (FileSize(target) > 0) return;
    NSBundle *bundle = [NSBundle bundleForClass:NSClassFromString(@"LTLauncherViewController")];
    NSString *source = [bundle pathForResource:@"20240404193219" ofType:@"bin.e"];
    if (!source) return;
    NSFileManager *files = [NSFileManager defaultManager];
    [files createDirectoryAtPath:[target stringByDeletingLastPathComponent] withIntermediateDirectories:YES attributes:nil error:nil];
    NSString *pending = [target stringByAppendingString:@".pending"];
    [files removeItemAtPath:pending error:nil];
    if ([files copyItemAtPath:source toPath:pending error:nil])
        rename(pending.fileSystemRepresentation, target.fileSystemRepresentation);
}

// The release's notice pack: the whole one ("noticePack", with the web app),
// else the one launchers before 1.4 take ("notices", without it).
static NSDictionary *NoticeAsset(NSDictionary *assets) {
    id whole = assets[@"noticePack"], old = assets[@"notices"];
    if ([whole isKindOfClass:NSDictionary.class]) return whole;
    return [old isKindOfClass:NSDictionary.class] ? old : nil;
}

// Points the server at the notice pack inside the app (notices.zip;
// service.NoticePackPath). The app's folder moves when it is updated, so this
// is written on every start.
static void PointAtNotices(void) {
    NSString *pack = [NSBundle.mainBundle pathForResource:@"notices" ofType:@"zip"];
    NSString *target = [gServerRoot stringByAppendingPathComponent:@"notices/source.txt"];
    NSFileManager *files = [NSFileManager defaultManager];
    if (!pack) { [files removeItemAtPath:target error:nil]; return; }
    [files createDirectoryAtPath:[target stringByDeletingLastPathComponent] withIntermediateDirectories:YES attributes:nil error:nil];
    [[pack stringByAppendingString:@"\n"] writeToFile:target atomically:YES encoding:NSUTF8StringEncoding error:nil];
}

// The server log kept between sessions; Documents/logs also shows in the Files app.
static NSString *LogFolder(void) { return [Documents() stringByAppendingPathComponent:@"logs"]; }
static NSString *TakeString(char *value) {
    NSString *text = value ? [NSString stringWithUTF8String:value] : Said(@"launcher.error.no_answer");
    free(value);
    return text ?: @"";
}
static NSDictionary *Status(void) {
    NSData *json = [TakeString(LunarStatus()) dataUsingEncoding:NSUTF8StringEncoding];
    return [NSJSONSerialization JSONObjectWithData:json options:0 error:nil] ?: @{};
}
static BOOL Running(void) { return [Status()[@"state"] isEqual:@"running"]; }
void LTDisplayStart(NSString *toolsRoot);  // LunarDisplay.m
void LTPadStart(NSString *toolsRoot);  // LunarPad.m
BOOL LTToolsControllerBack(UIViewController *controller);
void LTWindowStart(void);  // LunarWindow.m
void LTAppLog(NSString *line);  // LunarWindow.m: an "[App]" line in the server log
NSString *LTServerHost(void);  // LunarRemote.m: the computer to play on, nil for this device
NSString *LTPlayOnServer(NSString *host, NSString *toolsRoot, NSString *saves, NSString *serverRoot);
NSString *LTServerPage(int port);
BOOL LTServerIsLunarTear(void);  // LunarRemote.m
void LTAskServer(UIViewController *presenter, void (^changed)(void));
/** Bunker's version, from the app's Info.plist (package_ipa.py), or "dev". */
static NSString *BunkerVersion(void) {
    return NSBundle.mainBundle.infoDictionary[@"BunkerVersion"] ?: @"dev";
}

static NSString *ToolsRoot(void) {
    NSString *support = NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject;
    return [support stringByAppendingPathComponent:@"LunarTools"];
}

static NSString *ArchiveRoot(void) {
    NSString *support = NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject;
    return [support stringByAppendingPathComponent:@"LunarArchive"];
}

#pragma mark - Pod Programs beside the game

// Pod Programs opened while the game ran, and nothing has closed it yet. Cleared
// only once the server is stopped and the save backed up, so a failed backup
// leaves changes refused (android_runtime.install_game_guard).
static BOOL gToolsBesideGame = NO;

// Pod Programs' Python asks these (ios_runtime): whether the game still runs
// beside it, and, before a change to the save or the game's data, to stop it.
// The game shares this process, so it restarts afterwards (gRestartNeeded).
__attribute__((visibility("default"))) int LunarToolsGameLive(void) { return gToolsOpen && gToolsBesideGame; }

// Not on gQueue: closing Pod Programs waits there for Python's server thread,
// which may be in this call. Go serializes the stop and the backup itself.
__attribute__((visibility("default"))) char *LunarToolsCloseGame(void) {
    static NSObject *closing;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ closing = [NSObject new]; });
    NSString *error = @"";
    @synchronized (closing) {
        if (gToolsBesideGame) {
            LunarStop();
            error = TakeString(LunarPrepareBackup((char *)gSaves.fileSystemRepresentation));
            if (!error.length) gToolsBesideGame = NO;
        }
    }
    dispatch_async(dispatch_get_main_queue(), ^{ if (gWindow) [(id)gWindow.rootViewController performSelector:@selector(refresh)]; });
    return strdup(TSaid(error).UTF8String);  // shown in Pod Programs' page
}

// A change beside the running game that the game can load by signing in again
// (android_runtime's refresh): Lunar Tear stops for the change, with the save
// backed up once, and starts again after it, sending the game back to its
// title screen. The game keeps running, so it needs no restart.
static BOOL gToolsPaused = NO, gToolsBackedUp = NO;
static NSString *StartServer(void);

static NSObject *ToolsChangeLock(void) {
    static NSObject *lock;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ lock = [NSObject new]; });
    return lock;
}

__attribute__((visibility("default"))) char *LunarToolsPauseGame(void) {
    NSString *error = @"";
    @synchronized (ToolsChangeLock()) {
        if (gToolsBesideGame && !gToolsPaused) {
            LunarStop();
            if (!gToolsBackedUp) error = TakeString(LunarPrepareBackup((char *)gSaves.fileSystemRepresentation));
            if (error.length) {
                // Nothing was changed yet: the game plays on as it was.
                NSString *restart = StartServer();
                if (restart.length) gToolsBesideGame = NO;
            } else {
                gToolsBackedUp = YES;
                gToolsPaused = YES;
            }
        }
    }
    return strdup(TSaid(error).UTF8String);  // shown in Pod Programs' page
}

// title 0: the change was refused or changed nothing, so the game keeps its place.
__attribute__((visibility("default"))) char *LunarToolsResumeGame(int title) {
    NSString *error = @"";
    @synchronized (ToolsChangeLock()) {
        if (gToolsPaused) {
            gToolsPaused = NO;
            error = StartServer();
            if (error.length) gToolsBesideGame = NO;  // The game cannot reach a server: it restarts after Pod Programs, as before.
            else if (title) LunarRequestTitle();
        }
    }
    dispatch_async(dispatch_get_main_queue(), ^{ if (gWindow) [(id)gWindow.rootViewController performSelector:@selector(refresh)]; });
    return strdup(TInEnglish(error).UTF8String);  // only logged (android_mods)
}

#pragma mark - The Archive's index

// As the app starts, the Archive's index is built in the background when it is
// missing or out of date, so the Archive and the pages that name things from
// it are ready. The check itself runs in Python (Tools), which the game then
// carries in its memory; index.checked remembers what a current index was
// checked against, so an unchanged install skips Python altogether.
static NSString *gIndexText;  // the state, a reference (Said); nil: not checked yet
static NSString *gIndexDetail;  // Python's step or error, as it is
static BOOL gIndexChecking = NO;

static NSArray *FileStamp(NSString *path) {
    NSDictionary *a = [NSFileManager.defaultManager attributesOfItemAtPath:path error:nil];
    return a ? @[@(a.fileSize), @((long long)a.fileModificationDate.timeIntervalSince1970)] : @[];
}

// What the index depends on: this install of the app, the catalog and the master data the
// Archive reads (android_archive.original_master: the game's own, kept by Tools, else the one
// in use; the one in use is rewritten as the app starts, so it counts only without the other).
static NSString *IndexInputs(void) {
    NSMutableArray *stamps = [NSMutableArray arrayWithObjects:BunkerVersion(), FileStamp(NSBundle.mainBundle.executablePath), nil];
    for (NSString *p in @[@"assets/revisions/0/ios/list.bin", @"assets/revisions/0/list.bin"])
        [stamps addObject:FileStamp([gServerRoot stringByAppendingPathComponent:p])];
    NSString *origin = [ToolsRoot() stringByAppendingPathComponent:@"patcher/origin.bin.e"];
    [stamps addObject:FileSize(origin) > 0 ? FileStamp(origin) : FileStamp(MasterPath())];
    return [[NSString alloc] initWithData:[NSJSONSerialization dataWithJSONObject:stamps options:0 error:nil] encoding:NSUTF8StringEncoding];
}

static void ShowIndex(NSString *state, NSString *detail) {
    dispatch_async(dispatch_get_main_queue(), ^{
        gIndexText = state;
        gIndexDetail = detail;
        if (gWindow) [(id)gWindow.rootViewController performSelector:@selector(refresh)];
    });
}

static void CheckArchiveIndex(void) {
    if (gIndexChecking || LTServerHost() || !LTToolsAvailable() || !HasCatalog()) return;  // a computer's Archive keeps its own
    NSString *checked = [ArchiveRoot() stringByAppendingPathComponent:@"index.checked"];
    NSString *inputs = IndexInputs();
    if ([[NSString stringWithContentsOfFile:checked encoding:NSUTF8StringEncoding error:nil] isEqualToString:inputs] &&
        FileSize([ArchiveRoot() stringByAppendingPathComponent:@"archive.db"]) > 0) { ShowIndex(Said(@"launcher.index.ready"), nil); return; }
    gIndexChecking = YES;
    ShowIndex(Said(@"launcher.index.checking"), nil);
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        NSString *error = nil;
        NSDictionary *st = LTArchiveIndex(gServerRoot, ArchiveRoot(), YES, &error);
        while (st && [st[@"running"] boolValue]) {
            long total = [st[@"total"] longValue], done = [st[@"done"] longValue];
            ShowIndex(Said(@"launcher.index.indexing", @"percent", TNumber(total > 0 ? MIN(99, done * 100 / total) : 0)), st[@"step"]);
            [NSThread sleepForTimeInterval:.5];
            st = LTArchiveIndex(gServerRoot, ArchiveRoot(), NO, &error);
        }
        NSString *text = Said(@"launcher.index.ready"), *detail = nil;
        BOOL ready = NO;
        if (!st) text = Said(@"launcher.index.not_built"), detail = TSaid(error);
        else if (![st[@"possible"] boolValue]) text = Said(@"launcher.index.no_game_text");
        else if (![st[@"ready"] boolValue]) text = Said(@"launcher.index.not_built"), detail = st[@"error"];
        else ready = YES;
        if (ready) [inputs writeToFile:checked atomically:YES encoding:NSUTF8StringEncoding error:nil];
        gIndexChecking = NO;
        ShowIndex(text, detail);
    });
}

#pragma mark - Game files used in place

// A folder chosen with "Use in place" stays where the player keeps it. Its
// revisions/0 is linked into assets/, and a bookmark reopens access to it on
// each start, since iOS grants access to a picked folder only until the app quits.
static NSString *const kInPlaceBookmark = @"LTInPlaceBookmark", *const kInPlaceRelative = @"LTInPlaceRelative";
static NSURL *gInPlaceFolder;  // Accessed for as long as the app runs.

static NSString *LinkPath(void);
static void ForgetInPlace(void) {
    [NSUserDefaults.standardUserDefaults removeObjectForKey:kInPlaceBookmark];
    [NSUserDefaults.standardUserDefaults removeObjectForKey:kInPlaceRelative];
}

// Reopens the saved folder and points the link at it. Returns NO when a folder
// is in use but cannot be opened (for example, its USB drive is unplugged).
static BOOL AttachInPlace(void) {
    NSData *bookmark = [NSUserDefaults.standardUserDefaults dataForKey:kInPlaceBookmark];
    NSString *relative = [NSUserDefaults.standardUserDefaults stringForKey:kInPlaceRelative];
    if (!bookmark || !relative) return YES;
    BOOL stale = NO;
    NSURL *folder = [NSURL URLByResolvingBookmarkData:bookmark options:0 relativeToURL:nil bookmarkDataIsStale:&stale error:nil];
    if (!folder) return NO;
    if (![folder.path isEqualToString:gInPlaceFolder.path]) {
        if (![folder startAccessingSecurityScopedResource] && ![NSFileManager.defaultManager isReadableFileAtPath:folder.path]) return NO;
        [gInPlaceFolder stopAccessingSecurityScopedResource];
        gInPlaceFolder = folder;
    }
    if (stale) {
        NSData *fresh = [folder bookmarkDataWithOptions:0 includingResourceValuesForKeys:nil relativeToURL:nil error:nil];
        if (fresh) [NSUserDefaults.standardUserDefaults setObject:fresh forKey:kInPlaceBookmark];
    }
    // The folder may have a new path (renamed, or a drive mounted elsewhere).
    NSString *target = [folder.path stringByAppendingPathComponent:relative];
    NSFileManager *files = NSFileManager.defaultManager;
    NSString *current = [files destinationOfSymbolicLinkAtPath:LinkPath() error:nil];
    if (![current isEqualToString:target]) {
        [files removeItemAtPath:LinkPath() error:nil];  // Removes the link only.
        [files createSymbolicLinkAtPath:LinkPath() withDestinationPath:target error:nil];
    }
    return [files fileExistsAtPath:target];
}

// Returns a message naming each port that failed the self-test, or nil when all passed.
static NSString *SelfTestFailure(NSString *report) {
    NSDictionary *r = [NSJSONSerialization JSONObjectWithData:[report dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
    if ([r[@"ok"] boolValue]) return nil;
    NSMutableString *text = [NSMutableString stringWithString:Said(@"launcher.selftest.failed")];
    for (NSDictionary *c in r[@"checks"])
        if (![c[@"ok"] boolValue]) [text appendFormat:@"\n• %@", Said(@"launcher.selftest.port", @"port", [c[@"port"] description] ?: @"", @"name", c[@"name"] ?: @"", @"detail", c[@"detail"] ?: @"")];
    return text;
}

// Starts the server; returns an empty string on success.
extern void reincomp_story_save(const char *path);
extern void reincomp_story_root(const char *path);
static NSString *StartServer(void) {
    NSString *host = LTServerHost();  // a computer's server keeps the game files
    EnsureMaster();
    PointAtNotices();
    if (!host && !AttachInPlace())
        return Said(@"launcher.ios.files.folder_unreachable");
    if (!host && !HasCatalog()) return Said(@"launcher.ios.files.choose_then_check");
    TakeString(LunarSetLogDir((char *)LogFolder().fileSystemRepresentation));
    // Pod Programs' snapshots folder (ToolsRoot()/backups): the save is copied there before an update.
    TakeString(LunarSetBackupDir((char *)[ToolsRoot() stringByAppendingPathComponent:@"backups"].fileSystemRepresentation));
    // The ports the game was built for (8003/8080/3000 plus the build's offset);
    // builds without the key use the default ports.
    NSNumber *offset = [NSBundle.mainBundle objectForInfoDictionaryKey:@"LunarPortOffset"];
    NSString *error = offset ? TakeString(LunarSetPortOffset(offset.intValue)) : @"";
    if (error.length) return error;
    reincomp_story_save(gSaves.fileSystemRepresentation);
    reincomp_story_root(host ? ([host containsString:@"~"] ? [@":paired:" stringByAppendingString:[gSaves stringByAppendingPathComponent:@"shared-mods"]].fileSystemRepresentation : NULL) : ToolsRoot().fileSystemRepresentation);
    error = host ? LTPlayOnServer(host, ToolsRoot(), gSaves, gServerRoot)
        : TakeString(LunarStart((char *)gSaves.fileSystemRepresentation, (char *)gServerRoot.fileSystemRepresentation));
    if (error.length) return error;
    // Confirm the game can reach this server (or, through the forwarder, the computer's) on every port before playing.
    NSString *failure = SelfTestFailure(TakeString(LunarSelfTest()));
    if (failure) { LunarStop(); return failure; }
    return @"";
}

#pragma mark - Airplane-mode reachability

// Unity reports NotReachable with radios off and the asset loader then refuses
// even loopback downloads. Report a local-network connection to Unity only.
static Boolean (*OriginalGetFlags)(SCNetworkReachabilityRef, SCNetworkReachabilityFlags *);
static Boolean (*OriginalSetCallback)(SCNetworkReachabilityRef, SCNetworkReachabilityCallBack, SCNetworkReachabilityContext *);
static SCNetworkReachabilityCallBack gCallbacks[8];
static SCNetworkReachabilityRef gTargets[8];

static SCNetworkReachabilityFlags Reachable(SCNetworkReachabilityFlags flags) {
    return (flags & kSCNetworkReachabilityFlagsReachable) ? flags : kSCNetworkReachabilityFlagsReachable;
}
static Boolean LTGetFlags(SCNetworkReachabilityRef target, SCNetworkReachabilityFlags *flags) {
    SCNetworkReachabilityFlags value = 0;
    if (OriginalGetFlags) OriginalGetFlags(target, &value);
    if (flags) *flags = Reachable(value);
    return true;
}
static void LTCallback(SCNetworkReachabilityRef target, SCNetworkReachabilityFlags flags, void *info) {
    for (int i = 0; i < 8; i++)
        if (gTargets[i] == target && gCallbacks[i]) { gCallbacks[i](target, Reachable(flags), info); return; }
}
static Boolean LTSetCallback(SCNetworkReachabilityRef target, SCNetworkReachabilityCallBack callback, SCNetworkReachabilityContext *context) {
    if (!OriginalSetCallback) return false;
    if (!callback) return OriginalSetCallback(target, NULL, context);
    @synchronized ([NSFileManager class]) {
        for (int i = 0; i < 8; i++)
            if (gTargets[i] == target || !gTargets[i]) { gTargets[i] = target; gCallbacks[i] = callback; return OriginalSetCallback(target, LTCallback, context); }
    }
    return OriginalSetCallback(target, callback, context);
}
static const struct lt_rebinding kReachability[] = {
    {"SCNetworkReachabilityGetFlags", (void *)LTGetFlags, (void **)&OriginalGetFlags},
    {"SCNetworkReachabilitySetCallback", (void *)LTSetCallback, (void **)&OriginalSetCallback},
};

#pragma mark - Importing game files

static volatile BOOL gImporting, gCancelImport;
// 0-1 while copying game files; negative while the total is still unknown.
static volatile double gImportFraction = -1;

static NSString *AssetsPath(void) { return [gServerRoot stringByAppendingPathComponent:@"assets"]; }
static NSString *StagePath(void) { return [gServerRoot stringByAppendingPathComponent:@".assets-importing"]; }
// A link import downloads here. Unlike StagePath it survives restarts, so a
// stopped download continues from its finished parts.
static NSString *DownloadStagePath(void) { return [gServerRoot stringByAppendingPathComponent:@".assets-downloading"]; }
static NSString *PreviousPath(void) { return [gServerRoot stringByAppendingPathComponent:@".assets-previous"]; }
static NSString *LinkPath(void) { return [AssetsPath() stringByAppendingPathComponent:@"revisions/0"]; }
// The player's own folder while it is moved (not copied) into the stage.
static NSString *gMovedFrom;

// Removes the staging folder. A folder moved in from Documents goes back to
// where the player put it instead of being deleted.
// The game creates a downloaded asset's file before writing it. If the game
// is killed in between, the empty file stays in the cache and the game keeps
// using it: the image never appears (empty gem and item icons) and the sound
// never plays. No asset is empty, so each folder
// (Library/octo/v1/{app}/{bucket}/{object}) holding an empty file is deleted
// and the game downloads that asset again.
static void DropEmptyCachedAssets(void) {
    // Runs before the game starts, inside the launch watchdog's 20 seconds: a
    // full download leaves over 100,000 cached files, so read their sizes in
    // bulk with the directory listing and stop after a few seconds.
    NSFileManager *files = NSFileManager.defaultManager;
    NSString *library = NSSearchPathForDirectoriesInDomains(NSLibraryDirectory, NSUserDomainMask, YES).firstObject;
    NSURL *root = [NSURL fileURLWithPath:[library stringByAppendingPathComponent:@"octo/v1"] isDirectory:YES];
    NSArray *keys = @[NSURLIsRegularFileKey, NSURLFileSizeKey];
    NSDirectoryEnumerator *walk = [files enumeratorAtURL:root includingPropertiesForKeys:keys
        options:NSDirectoryEnumerationSkipsHiddenFiles errorHandler:^BOOL(NSURL *url, NSError *error) { return YES; }];
    CFAbsoluteTime deadline = CFAbsoluteTimeGetCurrent() + 4;
    NSUInteger seen = 0;
    for (NSURL *url in walk) {
        if (++seen % 1024 == 0 && CFAbsoluteTimeGetCurrent() > deadline) {
            NSLog(@"[LunarTear] empty cached asset check stopped after %lu files", (unsigned long)seen);
            break;
        }
        if (walk.level != 4) continue;  // <app>/<bucket>/<object>/<file>
        NSDictionary *values = [url resourceValuesForKeys:keys error:nil];
        if ([values[NSURLIsRegularFileKey] boolValue] && [values[NSURLFileSizeKey] longLongValue] == 0) {
            NSURL *object = url.URLByDeletingLastPathComponent;
            NSLog(@"[LunarTear] dropping empty cached asset %@", object.lastPathComponent);
            [files removeItemAtURL:object error:nil];
        }
    }
}

// The game keeps its own day and time markers in its PlayerPrefs (the app's
// user defaults), compared with the server's clock: only a later day counts as
// a new one. When Pod Programs moves that clock back (the calendar turned off
// after a jump, "Show original dates", a new loop with it) it leaves
// client-days.reset beside the save and closes the game if it runs (it keeps
// them in memory too), and the markers are cleared here before it starts
// again. Same keys as Android's ClientDays.KEYS
// (android/tests/test_client_days.py).
static const char *kClientDayKeys[] = {
    "login_bonus_spanning_day_key", "roulette_badge_spanning_day_key",
    "mom_promotion_spanning_day_key", "function_promotion_spanning_day_key",
    "mom_promotion_day_play_count_key", "function_promotion_day_play_count_key",
    "gacha_day_first_draw_unix_time_key", "gacha_draw_count_key",
    "last_opened_shop_unix_time_key", "last_display_tip_unix_time_key",
    "last_display_tip_background_unix_time_key", "daily_quest_message_lottery_unix_time_key",
    "world_map_notification_view_unix_time_key", "unknown_location_entry_unix_time_key",
    "last_limited_open_notification_unix_time",
};

static void ForgetClientDaysAfterClockChange(void) {
    NSString *reset = [gSaves stringByAppendingPathComponent:@"client-days.reset"];
    if (![NSFileManager.defaultManager fileExistsAtPath:reset]) return;
    NSUserDefaults *defaults = NSUserDefaults.standardUserDefaults;
    for (size_t i = 0; i < sizeof(kClientDayKeys) / sizeof(kClientDayKeys[0]); i++)
        [defaults removeObjectForKey:@(kClientDayKeys[i])];
    [NSFileManager.defaultManager removeItemAtPath:reset error:nil];
    NSLog(@"[LunarTear] the clock went back: cleared the game's day markers");
}

static void DiscardStage(void) {
    NSFileManager *files = NSFileManager.defaultManager;
    NSString *moved = [StagePath() stringByAppendingPathComponent:@"revisions/0"];
    if (gMovedFrom && [files fileExistsAtPath:moved] && ![files fileExistsAtPath:gMovedFrom])
        [files moveItemAtPath:moved toPath:gMovedFrom error:nil];
    gMovedFrom = nil;
    [files removeItemAtPath:StagePath() error:nil];
}

// Restores the last complete folder if the app was closed during a swap.
static void RecoverImport(void) {
    NSFileManager *files = NSFileManager.defaultManager;
    if (![files fileExistsAtPath:AssetsPath()] && [files fileExistsAtPath:PreviousPath()])
        [files moveItemAtPath:PreviousPath() toPath:AssetsPath() error:nil];
    DiscardStage();
}

// Accept the assets folder itself or the folder that contains it.
static NSURL *FindAssetsRoot(NSURL *picked) {
    for (NSURL *candidate in @[picked, [picked URLByAppendingPathComponent:@"assets"]])
        for (NSString *catalog in @[@"revisions/0/ios/list.bin", @"revisions/0/list.bin"])
            if ([NSFileManager.defaultManager fileExistsAtPath:[candidate URLByAppendingPathComponent:catalog].path]) return candidate;
    return nil;
}

// Finds revisions/0 in a chosen folder: the extracted dump itself, a folder
// holding "assets", or the "revisions" folder. Only revision 0 is used; the
// raw dump's other revisions are 28 GB of old catalogs and are skipped.
static NSURL *FindRevisionZero(NSURL *picked) {
    for (NSString *path in @[@"revisions/0", @"assets/revisions/0", @"0"]) {
        NSURL *candidate = [picked URLByAppendingPathComponent:path];
        for (NSString *catalog in @[@"ios/list.bin", @"list.bin"])
            if ([NSFileManager.defaultManager fileExistsAtPath:[candidate URLByAppendingPathComponent:catalog].path]) return candidate;
    }
    return nil;
}

// True when an archive path lies under revisions/<n> with n other than 0.
static BOOL OtherRevision(NSString *name) {
    NSArray<NSString *> *parts = name.pathComponents;
    NSUInteger i = [parts indexOfObject:@"revisions"];
    return i != NSNotFound && i + 1 < parts.count && ![parts[i + 1] isEqualToString:@"0"];
}

// Refuses files whose revision 0 folder points at files kept in other revisions.
static NSString *CheckSelfContained(NSString *revisionZero) {
    NSDirectoryEnumerator *walk = [NSFileManager.defaultManager enumeratorAtPath:revisionZero];
    for (NSString *relative in walk) {
        if (![relative.lastPathComponent isEqualToString:@"info.json"]) continue;
        NSData *data = [NSData dataWithContentsOfFile:[revisionZero stringByAppendingPathComponent:relative]
                                              options:NSDataReadingMappedIfSafe error:nil];
        const char *bytes = data.bytes, *end = bytes + data.length, *key = "\"to-revision\"";
        size_t keyLength = strlen(key);
        for (const char *p = bytes; p && p < end; ) {
            p = memmem(p, (size_t)(end - p), key, keyLength);
            if (!p) break;
            p += keyLength;
            while (p < end && (*p == ' ' || *p == ':' || *p == '"')) p++;
            if (p >= end || *p != '0' || (p + 1 < end && p[1] >= '0' && p[1] <= '9'))
                return Said(@"launcher.files.other_revisions");
        }
    }
    return @"";
}

static NSString *LTByteText(unsigned long long bytes) { return TSize((long long)bytes); }  // as Android writes sizes

// Time left for a copy. Small files cost far more per byte than large ones,
// so it learns from recent progress how long one file and one byte take on
// this device, then applies that to what remains. Recent samples count most.
// With no file count (archives), it uses the recent byte speed.
typedef struct {
    double totalFiles, totalBytes, started, lastTime, lastFiles, lastBytes;
    double ff, fb, bb, ft, bt, shown;
    double st, sf, sb;  // recent time, files and bytes, including pauses with no progress
} LTEstimate;

static LTEstimate LTEstimateStart(unsigned long long files, unsigned long long bytes) {
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    return (LTEstimate){.totalFiles = files, .totalBytes = bytes, .started = now, .lastTime = now};
}

// Records progress and returns seconds left, or -1 while still measuring.
static double LTEstimateUpdate(LTEstimate *e, double files, double bytes) {
    double now = CFAbsoluteTimeGetCurrent(), dt = now - e->lastTime, df = files - e->lastFiles, db = bytes - e->lastBytes;
    if (dt > 0) {
        e->ff = e->ff * .995 + df * df; e->fb = e->fb * .995 + df * db; e->bb = e->bb * .995 + db * db;
        e->ft = e->ft * .995 + df * dt; e->bt = e->bt * .995 + db * dt;
        e->st = e->st * .995 + dt; e->sf = e->sf * .995 + df; e->sb = e->sb * .995 + db;
    }
    e->lastTime = now; e->lastFiles = files; e->lastBytes = bytes;
    if (now - e->started < 10 || e->bb <= 0) return -1;
    double perFile = 0, perByte = e->bt / e->bb, det = e->ff * e->bb - e->fb * e->fb;
    if (e->ff > 0 && det > 1e-6 * e->ff * e->bb) {
        perFile = (e->ft * e->bb - e->bt * e->fb) / det;
        perByte = (e->bt * e->ff - e->ft * e->fb) / det;
    }
    if (perFile < 0 || perByte < 0) {  // Too little variety yet: count each file as 1 MB.
        double done = bytes + files * 1e6, total = e->totalBytes + e->totalFiles * 1e6;
        return done > 0 ? (now - e->started) * (total - done) / done : -1;
    }
    // The fit gives the relative cost of a file and a byte. Scale it by the real
    // recent time, so pauses between bursts (as when several archive blocks
    // decompress at once) count too.
    double work = perFile * e->sf + perByte * e->sb, scale = work > 0 ? e->st / work : 1;
    return MAX(0, scale * (perFile * (e->totalFiles - files) + perByte * (e->totalBytes - bytes)));
}

// "8.2 GB of 20.9 GB · 39% · about 4 min left". The bar follows the expected
// time once it is measured, and never moves back.
// kind: 0 copying, 1 unpacking (YES), 2 downloading from a link. baseFiles and
// baseBytes were kept from an earlier download: e measures only what is left,
// while the bar and the sizes count the kept part too.
static NSString *LTProgressTextFrom(int kind, LTEstimate *e, unsigned long long files, unsigned long long bytes, unsigned long long baseFiles, unsigned long long baseBytes) {
    unsigned long long newFiles = files - MIN(files, baseFiles), newBytes = bytes - MIN(bytes, baseBytes);
    double left = LTEstimateUpdate(e, newFiles, newBytes), fraction;
    if (left < 0) fraction = (newBytes + newFiles * 1e6) / MAX(1.0, e->totalBytes + e->totalFiles * 1e6);
    else { double elapsed = CFAbsoluteTimeGetCurrent() - e->started; fraction = elapsed / MAX(1e-6, elapsed + left); }
    double base = baseBytes + baseFiles * 1e6, whole = MAX(1.0, e->totalBytes + baseBytes + (e->totalFiles + baseFiles) * 1e6);
    fraction = (base + fraction * (whole - base)) / whole;
    e->shown = MAX(e->shown, MIN(1.0, fraction));
    gImportFraction = e->shown;
    // References, as Android's FilesStore.progressText: shown later, in the language of that moment.
    NSString *done = LTByteText(bytes), *total = LTByteText((unsigned long long)e->totalBytes + baseBytes);
    NSString *line = [NSString stringWithFormat:@"%@ · %@", kind == 2 ? Said(@"launcher.files.downloading", @"done", done, @"total", total) : kind == 1 ? Said(@"launcher.files.unpacking", @"done", done, @"total", total) : Said(@"launcher.files.copying", @"done", done, @"total", total),
        Said(@"launcher.progress.percent", @"n", TNumber((int)(e->shown * 100)))];
    if (left < 0) return [line stringByAppendingFormat:@" · %@", Said(@"launcher.files.estimating")];
    long seconds = lround(left);
    NSString *text = seconds < 60 ? Said(@"launcher.files.under_a_minute")
        : seconds < 3600 ? SaidCount(@"launcher.files.minutes_left", (seconds + 30) / 60)
        : Said(@"launcher.files.hours_left", @"hours", TNumber(seconds / 3600), @"minutes", TNumber((seconds % 3600 + 30) / 60));
    return [NSString stringWithFormat:@"%@ · %@", line, text];
}
static NSString *LTProgressText(int kind, LTEstimate *e, unsigned long long files, unsigned long long bytes) {
    return LTProgressTextFrom(kind, e, files, bytes, 0, 0);
}

// Archives: one .tar, or pieces named NAME.tar.aa, NAME.tar.ab … (from
// `split`). One large file copies far faster than 200,000 small ones.
static NSArray<NSString *> *ArchiveParts(NSString *path) {
    NSString *name = path.lastPathComponent, *folder = path.stringByDeletingLastPathComponent;
    if ([name.pathExtension.lowercaseString isEqualToString:@"tar"]) return @[path];
    NSRange marker = [name rangeOfString:@".tar." options:NSBackwardsSearch];
    if (marker.location == NSNotFound) return nil;
    NSString *stem = [name substringToIndex:NSMaxRange(marker)];
    NSMutableArray *parts = [NSMutableArray array];
    for (NSString *sibling in [[NSFileManager.defaultManager contentsOfDirectoryAtPath:folder error:nil] sortedArrayUsingSelector:@selector(compare:)])
        if ([sibling hasPrefix:stem]) [parts addObject:[folder stringByAppendingPathComponent:sibling]];
    return parts.count ? parts : nil;
}

// Reads the archive pieces as one stream.
@interface LTPartReader : NSObject
- (instancetype)initWithParts:(NSArray<NSString *> *)parts;
- (BOOL)read:(void *)buffer length:(size_t)length;
@property(nonatomic, readonly) unsigned long long consumed;
@end
@implementation LTPartReader { NSArray<NSString *> *_parts; NSUInteger _index; FILE *_file; }
- (instancetype)initWithParts:(NSArray<NSString *> *)parts { if ((self = [super init])) _parts = parts; return self; }
- (BOOL)read:(void *)buffer length:(size_t)length {
    uint8_t *out = buffer;
    while (length) {
        if (!_file) {
            if (_index >= _parts.count) return NO;
            _file = fopen(_parts[_index++].fileSystemRepresentation, "rb");
            if (!_file) return NO;
        }
        size_t got = fread(out, 1, length, _file);
        out += got; length -= got; _consumed += got;
        if (length) { fclose(_file); _file = NULL; }
    }
    return YES;
}
- (void)dealloc { if (_file) fclose(_file); }
@end

static unsigned long long Octal(const char *field, size_t length) {
    unsigned long long value = 0;
    for (size_t i = 0; i < length && field[i]; i++)
        if (field[i] >= '0' && field[i] <= '7') value = value * 8 + (unsigned long long)(field[i] - '0');
    return value;
}

// Rejects absolute paths and "..", so an archive cannot write outside `root`.
static NSString *SafeJoin(NSString *root, NSString *relative) {
    if (!relative.length || [relative hasPrefix:@"/"]) return nil;
    for (NSString *part in relative.pathComponents) if ([part isEqualToString:@".."]) return nil;
    return [root stringByAppendingPathComponent:relative];
}

// Extracts ustar, GNU long-name and pax-path entries into `root`.
static NSString *ExtractArchive(NSArray<NSString *> *parts, NSString *root, void (^progress)(NSString *)) {
    LTPartReader *reader = [[LTPartReader alloc] initWithParts:parts];
    unsigned long long total = 0;
    for (NSString *part in parts) total += FileSize(part);
    LTEstimate estimate = LTEstimateStart(0, total);  // A tar has no index of its files.
    NSFileManager *files = NSFileManager.defaultManager;
    char header[512];
    NSMutableData *buffer = [NSMutableData dataWithLength:1 << 20];
    NSString *pendingName = nil;
    NSUInteger zeros = 0;
    CFAbsoluteTime reported = 0;
    while (zeros < 2) {
        if (gCancelImport) return Said(@"launcher.ios.files.cancelled");
        if (![reader read:header length:512]) return zeros ? @"" : Said(@"launcher.ios.files.archive_ended");
        BOOL empty = YES;
        for (int i = 0; i < 512 && empty; i++) empty = header[i] == 0;
        if (empty) { zeros++; continue; }
        zeros = 0;
        unsigned long long size = Octal(header + 124, 12);
        char type = header[156];
        NSString *name = pendingName;
        pendingName = nil;
        if (!name) {
            NSString *base = [[NSString alloc] initWithBytes:header length:strnlen(header, 100) encoding:NSUTF8StringEncoding];
            NSString *prefix = memcmp(header + 257, "ustar", 5) == 0
                ? [[NSString alloc] initWithBytes:header + 345 length:strnlen(header + 345, 155) encoding:NSUTF8StringEncoding] : @"";
            name = prefix.length ? [prefix stringByAppendingPathComponent:base] : base;
        }
        unsigned long long padded = (size + 511) / 512 * 512;
        if (type == 'L' || type == 'x') {
            // Long name records: read the data and apply it to the next entry.
            if (size > 65536) return Said(@"launcher.ios.files.damaged");
            NSMutableData *data = [NSMutableData dataWithLength:(NSUInteger)padded];
            if (![reader read:data.mutableBytes length:(size_t)padded]) return Said(@"launcher.ios.files.archive_ended");
            NSString *text = [[NSString alloc] initWithBytes:data.bytes length:(NSUInteger)size encoding:NSUTF8StringEncoding] ?: @"";
            if (type == 'L') pendingName = [text stringByTrimmingCharactersInSet:[NSCharacterSet characterSetWithCharactersInString:@"\0"]];
            else for (NSString *record in [text componentsSeparatedByString:@"\n"]) {
                NSRange key = [record rangeOfString:@" path="];
                if (key.location != NSNotFound) pendingName = [record substringFromIndex:NSMaxRange(key)];
            }
            continue;
        }
        if (type == 'g') {  // Global pax header: nothing we use.
            for (unsigned long long left = padded; left; ) {
                size_t chunk = (size_t)MIN(left, (unsigned long long)buffer.length);
                if (![reader read:buffer.mutableBytes length:chunk]) return Said(@"launcher.ios.files.archive_ended");
                left -= chunk;
            }
            continue;
        }
        NSString *target = SafeJoin(root, name);
        if (!target) return Said(@"launcher.ios.files.unsafe_path", @"path", name ?: @"?");
        BOOL skip = OtherRevision(name);  // Only revision 0 is used.
        if (type == '5') {
            if (!skip) [files createDirectoryAtPath:target withIntermediateDirectories:YES attributes:nil error:nil];
            continue;
        }
        BOOL regular = (type == '0' || type == 0) && !skip;
        FILE *out = NULL;
        if (regular) {
            [files createDirectoryAtPath:target.stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
            out = fopen(target.fileSystemRepresentation, "wb");
            if (!out) return Said(@"launcher.ios.files.cannot_write", @"name", name);
        }
        for (unsigned long long left = padded; left; ) {
            size_t chunk = (size_t)MIN(left, (unsigned long long)buffer.length);
            if (![reader read:buffer.mutableBytes length:chunk]) { if (out) fclose(out); return Said(@"launcher.ios.files.archive_ended"); }
            unsigned long long used = padded - left;
            if (out && used < size) {
                size_t keep = (size_t)MIN((unsigned long long)chunk, size - used);
                if (fwrite(buffer.bytes, 1, keep, out) != keep) { fclose(out); return Said(@"launcher.ios.files.no_space"); }
            }
            left -= chunk;
        }
        if (out && fclose(out) != 0) return Said(@"launcher.ios.files.no_space");
        if (CFAbsoluteTimeGetCurrent() - reported > 0.5) {
            reported = CFAbsoluteTimeGetCurrent();
            progress(LTProgressText(YES, &estimate, 0, reader.consumed));
        }
    }
    return @"";
}

// Validates a staged assets folder at `root` (inside the staging folder) and
// swaps it into place, keeping the previous files until the swap succeeds.
static NSString *InstallStaged(NSString *root, void (^progress)(NSString *)) {
    NSFileManager *files = NSFileManager.defaultManager;
    NSError *error = nil;
    BOOL catalog = NO;
    for (NSString *path in @[@"revisions/0/ios/list.bin", @"revisions/0/list.bin"])
        catalog = catalog || FileSize([root stringByAppendingPathComponent:path]) > 0;
    if (!catalog) { DiscardStage(); return Said(@"launcher.ios.files.not_the_folder"); }
    NSString *aliases = CheckSelfContained([root stringByAppendingPathComponent:@"revisions/0"].stringByResolvingSymlinksInPath);
    if (aliases.length) { DiscardStage(); return aliases; }
    // Keep the current master data (including applied content presets).
    NSString *nextMaster = [root stringByAppendingPathComponent:[@"release" stringByAppendingPathComponent:kMasterName]];
    if (FileSize(nextMaster) == 0 && FileSize(MasterPath()) > 0) {
        [files createDirectoryAtPath:nextMaster.stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
        [files copyItemAtPath:MasterPath() toPath:nextMaster error:nil];
    }
    // The Original calendar's next loop sits beside it (android_calendar.NEXT_NAME).
    NSString *calendarNext = [MasterPath().stringByDeletingLastPathComponent stringByAppendingPathComponent:@"calendar-next.bin"];
    NSString *stagedNext = [nextMaster.stringByDeletingLastPathComponent stringByAppendingPathComponent:@"calendar-next.bin"];
    if (FileSize(stagedNext) == 0 && FileSize(calendarNext) > 0)
        [files copyItemAtPath:calendarNext toPath:stagedNext error:nil];
    gImportFraction = -1;
    progress(Said(@"launcher.files.finishing"));
    LunarStop();  // Never serve files while their folder is being replaced.
    [files removeItemAtPath:PreviousPath() error:nil];
    if ([files fileExistsAtPath:AssetsPath()] && ![files moveItemAtPath:AssetsPath() toPath:PreviousPath() error:&error])
        { DiscardStage(); return error.localizedDescription; }
    if (![files moveItemAtPath:root toPath:AssetsPath() error:&error]) { RecoverImport(); return error.localizedDescription; }
    [files removeItemAtPath:PreviousPath() error:nil];
    gMovedFrom = nil;  // Installed: nothing to put back.
    ForgetInPlace();  // LinkAssets saves its folder again after this.
    DiscardStage();  // Leftover wrapper when an archive held an assets folder.
    return @"";
}

static unsigned long long FreeSpace(void) {
    NSNumber *value = nil;
    [[NSURL fileURLWithPath:gServerRoot] getResourceValue:&value forKey:NSURLVolumeAvailableCapacityForImportantUsageKey error:nil];
    return value.unsignedLongLongValue;
}

// Uses a chosen folder where it is: revisions/0 is linked, not copied. iCloud
// Drive is refused, since iOS may remove its local copies to save space.
static NSString *LinkAssets(NSURL *picked, void (^progress)(NSString *)) {
    BOOL scoped = [picked startAccessingSecurityScopedResource];
    BOOL keep = NO;
    @try {
        NSNumber *cloud = nil;
        [picked getResourceValue:&cloud forKey:NSURLIsUbiquitousItemKey error:nil];
        if (cloud.boolValue) return Said(@"launcher.ios.files.icloud");
        NSURL *source = FindRevisionZero(picked);
        if (!source) return Said(@"launcher.ios.files.choose_revision_zero");
        NSString *from = source.URLByResolvingSymlinksInPath.path, *base = picked.URLByResolvingSymlinksInPath.path;
        if (![from hasPrefix:[base stringByAppendingString:@"/"]]) return Said(@"launcher.ios.files.choose_revision_zero");
        NSData *bookmark = [picked bookmarkDataWithOptions:0 includingResourceValuesForKeys:nil relativeToURL:nil error:nil];
        if (!bookmark) return Said(@"launcher.ios.files.no_bookmark");
        progress(Said(@"launcher.files.checking_folder"));
        RecoverImport();
        NSFileManager *files = NSFileManager.defaultManager;
        NSError *error = nil;
        NSString *stageRevisions = [StagePath() stringByAppendingPathComponent:@"revisions"];
        if (![files createDirectoryAtPath:stageRevisions withIntermediateDirectories:YES attributes:nil error:&error]
            || ![files createSymbolicLinkAtPath:[stageRevisions stringByAppendingPathComponent:@"0"] withDestinationPath:from error:&error])
            { DiscardStage(); return error.localizedDescription; }
        NSString *failure = InstallStaged(StagePath(), progress);
        if (failure.length) return failure;
        [NSUserDefaults.standardUserDefaults setObject:bookmark forKey:kInPlaceBookmark];
        [NSUserDefaults.standardUserDefaults setObject:[from substringFromIndex:base.length + 1] forKey:kInPlaceRelative];
        [gInPlaceFolder stopAccessingSecurityScopedResource];
        gInPlaceFolder = picked;
        keep = YES;  // The server reads the folder from now on.
        return @"";
    } @finally {
        if (scoped && !keep) [picked stopAccessingSecurityScopedResource];
    }
}

// True for a .7z or .zip, which the Go bridge unpacks.
static BOOL IsGoArchive(NSString *path) {
    unsigned char magic[6] = {0};
    FILE *file = fopen(path.fileSystemRepresentation, "rb");
    if (!file) return NO;
    size_t n = fread(magic, 1, sizeof magic, file);
    fclose(file);
    return (n == 6 && !memcmp(magic, "7z\xbc\xaf\x27\x1c", 6)) || (n >= 4 && !memcmp(magic, "PK\x03\x04", 4));
}

// Unpacks revision 0 from a .7z or .zip of the resource dump with the shared
// Go code (the same as Android), then installs it like a folder.
static NSString *ImportGoArchive(NSString *path, void (^progress)(NSString *)) {
    RecoverImport();
    __block NSString *result = nil;
    // The Go check uses iOS's own count, which includes space iOS can free.
    long long free = (long long)FreeSpace();
    dispatch_semaphore_t finished = dispatch_semaphore_create(0);
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        result = TakeString(LunarImportArchive((char *)path.fileSystemRepresentation, (char *)StagePath().fileSystemRepresentation, free > 0 ? free : -1));
        dispatch_semaphore_signal(finished);
    });
    LTEstimate estimate = {0};
    while (dispatch_semaphore_wait(finished, dispatch_time(DISPATCH_TIME_NOW, 500 * NSEC_PER_MSEC))) {
        if (gCancelImport) LunarCancelImport();
        NSDictionary *state = [NSJSONSerialization JSONObjectWithData:[TakeString(LunarImportProgress()) dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
        unsigned long long done = [state[@"done"] unsignedLongLongValue], total = [state[@"total"] unsignedLongLongValue];
        unsigned long long files = [state[@"files"] unsignedLongLongValue];
        if (!total) { progress(Said(@"launcher.ios.files.reading_archive")); continue; }
        if (!estimate.started) estimate = LTEstimateStart([state[@"totalFiles"] unsignedLongLongValue], total);
        estimate.totalFiles = [state[@"totalFiles"] doubleValue]; estimate.totalBytes = total;
        progress(LTProgressText(YES, &estimate, files, done));
    }
    if (result.length) { DiscardStage(); return result; }
    return InstallStaged(StagePath(), progress);
}

// Bytes a stopped link import kept, or -1 when there is none.
static long long LinkPartial(void) {
    NSData *data = [NSData dataWithContentsOfFile:[DownloadStagePath() stringByAppendingPathComponent:@".link-import.json"]];
    if (!data) return -1;
    NSDictionary *record = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
    return [record isKindOfClass:NSDictionary.class] ? [record[@"kept"] longLongValue] : 0;
}

// Downloads revision 0 from a link to the resource dump's .7z or .zip with the
// shared Go code (the same as Android): it checks the free space first and
// downloads only the blocks it needs. A stopped download keeps its finished
// blocks for the next try with the same link.
static NSString *ImportGoLink(NSString *link, void (^progress)(NSString *)) {
    NSURL *stage = [NSURL fileURLWithPath:DownloadStagePath() isDirectory:YES];
    [NSFileManager.defaultManager createDirectoryAtURL:stage withIntermediateDirectories:YES attributes:nil error:nil];
    // Up to 21 GB that iOS must not copy into backups.
    [stage setResourceValue:@YES forKey:NSURLIsExcludedFromBackupKey error:nil];
    __block NSString *result = nil;
    long long free = (long long)FreeSpace();
    dispatch_semaphore_t finished = dispatch_semaphore_create(0);
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        result = TakeString(LunarImportLink((char *)link.UTF8String, (char *)DownloadStagePath().fileSystemRepresentation, free > 0 ? free : -1));
        dispatch_semaphore_signal(finished);
    });
    LTEstimate estimate = {0};
    unsigned long long baseFiles = 0, baseBytes = 0;  // kept from an earlier download: not new progress
    while (dispatch_semaphore_wait(finished, dispatch_time(DISPATCH_TIME_NOW, 500 * NSEC_PER_MSEC))) {
        if (gCancelImport) LunarCancelImport();
        NSDictionary *state = [NSJSONSerialization JSONObjectWithData:[TakeString(LunarImportProgress()) dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
        unsigned long long done = [state[@"done"] unsignedLongLongValue], total = [state[@"total"] unsignedLongLongValue];
        unsigned long long files = [state[@"files"] unsignedLongLongValue], totalFiles = [state[@"totalFiles"] unsignedLongLongValue];
        if (!total) { progress(Said(@"launcher.files.connecting")); continue; }
        if (!estimate.started) { baseFiles = files; baseBytes = done; estimate = LTEstimateStart(totalFiles - baseFiles, total - baseBytes); }
        estimate.totalFiles = totalFiles - baseFiles; estimate.totalBytes = total - baseBytes;
        progress(LTProgressTextFrom(2, &estimate, files, done, baseFiles, baseBytes));
    }
    if (result.length) return result;
    // The download is complete and its resume record gone: whether the install
    // succeeds or finds the files unusable, the download stage is done with.
    NSString *error = InstallStaged(DownloadStagePath(), progress);
    [NSFileManager.defaultManager removeItemAtPath:DownloadStagePath() error:nil];
    return error;
}

// Copies a user-chosen folder or archive into the app. Every write goes to a
// staging folder; the playable files are replaced only after a complete copy.
static NSString *ImportAssets(NSURL *picked, void (^progress)(NSString *)) {
    BOOL scoped = [picked startAccessingSecurityScopedResource];
    NSFileManager *files = NSFileManager.defaultManager;
    @try {
        NSNumber *isFolder = nil;
        [picked getResourceValue:&isFolder forKey:NSURLIsDirectoryKey error:nil];
        if (!isFolder.boolValue) {
            if (IsGoArchive(picked.path)) return ImportGoArchive(picked.path, progress);
            NSArray<NSString *> *parts = ArchiveParts(picked.path);
            if (!parts) return Said(@"launcher.ios.files.choose_dump");
            unsigned long long total = 0;
            for (NSString *part in parts) total += FileSize(part);
            if (FreeSpace() < total + 1000000000ULL)
                return Said(@"launcher.ios.files.unpacking_space", @"size", LTByteText(total + 1000000000ULL));
            RecoverImport();
            [files createDirectoryAtPath:StagePath() withIntermediateDirectories:YES attributes:nil error:nil];
            NSString *failure = ExtractArchive(parts, StagePath(), progress);
            if (failure.length) { [files removeItemAtPath:StagePath() error:nil]; return failure; }
            NSURL *unpacked = FindAssetsRoot([NSURL fileURLWithPath:StagePath()]);
            if (!unpacked) { [files removeItemAtPath:StagePath() error:nil]; return Said(@"launcher.ios.files.no_game_files"); }
            return InstallStaged(unpacked.path, progress);
        }
        NSURL *source = FindRevisionZero(picked);
        if (!source) return Said(@"launcher.ios.files.choose_revision_zero");
        NSString *from = source.URLByResolvingSymlinksInPath.path, *target = [AssetsPath() stringByAppendingPathComponent:@"revisions/0"].stringByResolvingSymlinksInPath;
        if ([from isEqualToString:target]) return @"";  // Already in place, e.g. copied in with Finder.
        if ([from hasPrefix:[target stringByAppendingString:@"/"]] || [target hasPrefix:[from stringByAppendingString:@"/"]])
            return Said(@"launcher.ios.files.outside");
        RecoverImport();
        NSError *error = nil;
        if (![files createDirectoryAtPath:StagePath() withIntermediateDirectories:YES attributes:nil error:&error]) return error.localizedDescription;
        // Files already in NieR's Documents (copied in with Finder or the Files
        // app) are moved instead of copied: instant, and no second 21 GB.
        NSString *documents = [gServerRoot.stringByResolvingSymlinksInPath stringByAppendingString:@"/"];
        if ([from hasPrefix:documents] && ![[from substringFromIndex:documents.length] hasPrefix:@"."]) {
            if (FileSize([from stringByAppendingPathComponent:@"list.bin"]) == 0 && FileSize([from stringByAppendingPathComponent:@"ios/list.bin"]) == 0)
                { DiscardStage(); return Said(@"launcher.ios.files.not_the_folder"); }
            NSString *aliases = CheckSelfContained(from);
            if (aliases.length) { DiscardStage(); return aliases; }
            progress(Said(@"launcher.ios.files.moving"));
            NSString *revisionStage = [StagePath() stringByAppendingPathComponent:@"revisions/0"];
            [files createDirectoryAtPath:revisionStage.stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
            if (![files moveItemAtPath:from toPath:revisionStage error:&error]) { DiscardStage(); return error.localizedDescription; }
            gMovedFrom = from;
            return InstallStaged(StagePath(), progress);
        }
        // List everything first, so the copy can show how much is left.
        __block NSError *walkError = nil;
        NSDirectoryEnumerator *walk = [files enumeratorAtURL:source includingPropertiesForKeys:@[NSURLIsDirectoryKey, NSURLFileSizeKey]
            options:0 errorHandler:^BOOL(NSURL *url, NSError *failure) { walkError = failure; return NO; }];
        NSUInteger base = source.URLByStandardizingPath.pathComponents.count;
        NSMutableArray<NSURL *> *items = [NSMutableArray array];
        NSMutableArray<NSString *> *relatives = [NSMutableArray array];
        NSMutableArray<NSNumber *> *sizes = [NSMutableArray array];  // -1 for folders
        unsigned long long total = 0;
        CFAbsoluteTime reported = 0;
        for (NSURL *url in walk) {
            if (gCancelImport) { [files removeItemAtPath:StagePath() error:nil]; return Said(@"launcher.ios.files.cancelled"); }
            NSArray *parts = url.URLByStandardizingPath.pathComponents;
            if (parts.count <= base) continue;
            NSNumber *directory = nil, *size = nil;
            [url getResourceValue:&directory forKey:NSURLIsDirectoryKey error:nil];
            [url getResourceValue:&size forKey:NSURLFileSizeKey error:nil];
            [items addObject:url];
            [relatives addObject:[NSString pathWithComponents:[parts subarrayWithRange:NSMakeRange(base, parts.count - base)]]];
            [sizes addObject:directory.boolValue ? @(-1) : @(size.longLongValue)];
            if (!directory.boolValue) total += size.unsignedLongLongValue;
            if (CFAbsoluteTimeGetCurrent() - reported > 0.5) {
                reported = CFAbsoluteTimeGetCurrent();
                progress(SaidCount(@"launcher.files.reading", (long long)items.count, @"size", LTByteText(total)));
            }
        }
        if (walkError) { [files removeItemAtPath:StagePath() error:nil]; return Said(@"launcher.ios.files.cannot_read", @"error", walkError.localizedDescription ?: @""); }
        if (FreeSpace() < total + 1000000000ULL)
            { [files removeItemAtPath:StagePath() error:nil]; return Said(@"launcher.ios.files.copying_space", @"size", LTByteText(total + 1000000000ULL)); }
        NSString *revisionStage = [StagePath() stringByAppendingPathComponent:@"revisions/0"];
        if (![files createDirectoryAtPath:revisionStage withIntermediateDirectories:YES attributes:nil error:&error])
            { [files removeItemAtPath:StagePath() error:nil]; return error.localizedDescription; }
        unsigned long long bytes = 0, copied = 0, fileCount = 0;
        for (NSNumber *size in sizes) if (size.longLongValue >= 0) fileCount++;
        LTEstimate estimate = LTEstimateStart(fileCount, total);
        reported = 0;
        for (NSUInteger i = 0; i < items.count; i++) {
            if (gCancelImport) { [files removeItemAtPath:StagePath() error:nil]; return Said(@"launcher.ios.files.cancelled"); }
            NSString *destination = [revisionStage stringByAppendingPathComponent:relatives[i]];
            long long size = sizes[i].longLongValue;
            BOOL ok = size < 0
                ? [files createDirectoryAtPath:destination withIntermediateDirectories:YES attributes:nil error:&error]
                : [files copyItemAtPath:items[i].path toPath:destination error:&error];
            if (!ok) { [files removeItemAtPath:StagePath() error:nil]; return Said(@"launcher.ios.files.unfinished", @"error", error.localizedDescription ?: @""); }
            if (size >= 0) { bytes += (unsigned long long)size; copied++; }
            if (CFAbsoluteTimeGetCurrent() - reported > 0.5) {
                reported = CFAbsoluteTimeGetCurrent();
                progress(LTProgressText(NO, &estimate, copied, bytes));
            }
        }
        return InstallStaged(StagePath(), progress);
    } @finally {
        if (scoped) [picked stopAccessingSecurityScopedResource];
    }
}

#pragma mark - Setup screen

#pragma mark - The Bunker look

// The launcher's look: the Bunker terminal from NieR:Automata. Colours follow
// light or dark mode, matching the Android launcher.
static UIColor *Shade(uint32_t light, uint32_t dark) {
    return [UIColor colorWithDynamicProvider:^UIColor *(UITraitCollection *t) {
        uint32_t v = t.userInterfaceStyle == UIUserInterfaceStyleDark ? dark : light;
        return [UIColor colorWithRed:((v >> 16) & 255) / 255.0 green:((v >> 8) & 255) / 255.0 blue:(v & 255) / 255.0 alpha:1];
    }];
}
// The player's display choice: "light", "dark", or anything else to follow the system.
static NSString *DisplayMode(void) { return [NSUserDefaults.standardUserDefaults stringForKey:@"LunarDisplay"] ?: @"system"; }
static UIUserInterfaceStyle DisplayStyle(void) {
    NSString *mode = DisplayMode();
    return [mode isEqual:@"light"] ? UIUserInterfaceStyleLight : [mode isEqual:@"dark"] ? UIUserInterfaceStyleDark : UIUserInterfaceStyleUnspecified;
}
static UIColor *Paper(void) { return Shade(0xd3ceb8, 0x191813); }
static UIColor *Panel(void) { return Shade(0xd8d3bd, 0x201f19); }
static UIColor *Ink(void) { return Shade(0x3a372f, 0xd9d3ba); }
static UIColor *Muted(void) { return Shade(0x4f4b40, 0xa8a28b); }
static UIColor *Command(void) { return Shade(0x1e1c18, 0xd9d3ba); }
static UIColor *OnCommand(void) { return Shade(0xe4dfc8, 0x16150f); }
static UIColor *ChipFill(void) { return Shade(0xbcb69e, 0x3b392f); }
static UIColor *Ok(void) { return Shade(0x6e7356, 0x9da27d); }
static UIColor *OnOk(void) { return Shade(0xece8d6, 0x16150f); }
static UIColor *Alert(void) { return Shade(0x7a1c14, 0xe58a78); }
static UIColor *Faint(void) { return [UIColor colorWithDynamicProvider:^UIColor *(UITraitCollection *t) {
    return [[Ink() resolvedColorWithTraitCollection:t] colorWithAlphaComponent:0.18]; }]; }
static UIFont *Mono(CGFloat size) { return [UIFont monospacedSystemFontOfSize:size weight:UIFontWeightRegular]; }

// The paper: the background colour under a faint square grid.
static UIColor *GridPaper(void) {
    return [UIColor colorWithDynamicProvider:^UIColor *(UITraitCollection *t) {
        BOOL dark = t.userInterfaceStyle == UIUserInterfaceStyleDark;
        UIGraphicsImageRendererFormat *format = [UIGraphicsImageRendererFormat preferredFormat];
        UIImage *tile = [[[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(3, 3) format:format] imageWithActions:^(UIGraphicsImageRendererContext *c) {
            [[Paper() resolvedColorWithTraitCollection:t] setFill];
            UIRectFill(CGRectMake(0, 0, 3, 3));
            [(dark ? [UIColor colorWithRed:.85 green:.83 blue:.73 alpha:.04] : [UIColor colorWithRed:.23 green:.22 blue:.18 alpha:.06]) setFill];
            UIRectFillUsingBlendMode(CGRectMake(0, 2.5, 3, .5), kCGBlendModeNormal);
            UIRectFillUsingBlendMode(CGRectMake(2.5, 0, .5, 3), kCGBlendModeNormal);
        }];
        return [UIColor colorWithPatternImage:tile];
    }];
}
static NSAttributedString *Tracked(NSString *text, UIFont *font, UIColor *color, CGFloat kern) {
    return [[NSAttributedString alloc] initWithString:text ?: @"" attributes:@{
        NSFontAttributeName: font, NSForegroundColorAttributeName: color, NSKernAttributeName: @(kern)}];
}

// A framed panel: a 2pt border, with corner brackets reaching out at top left and bottom right.
@interface LTFrame : UIView
@end
@implementation LTFrame
- (instancetype)init {
    if ((self = [super initWithFrame:CGRectZero])) { self.backgroundColor = UIColor.clearColor; self.contentMode = UIViewContentModeRedraw; }
    return self;
}
- (void)drawRect:(CGRect)rect {
    CGRect b = self.bounds, r = CGRectInset(b, 6, 6);
    CGFloat arm = 12, mark = 3;
    [Panel() setFill];
    UIRectFill(r);
    UIBezierPath *edge = [UIBezierPath bezierPathWithRect:CGRectInset(r, 1, 1)];
    edge.lineWidth = 2;
    [Ink() setStroke];
    [edge stroke];
    [Ink() setFill];
    UIRectFill(CGRectMake(0, 0, arm, mark));
    UIRectFill(CGRectMake(0, 0, mark, arm));
    UIRectFill(CGRectMake(b.size.width - arm, b.size.height - mark, arm, mark));
    UIRectFill(CGRectMake(b.size.width - mark, b.size.height - arm, mark, arm));
}
- (void)traitCollectionDidChange:(UITraitCollection *)previous { [super traitCollectionDidChange:previous]; [self setNeedsDisplay]; }
@end

// The import bar: 20 blocks filling left to right.
@interface LTSegments : UIView
@property(nonatomic) double fraction;
@end
@implementation LTSegments
- (instancetype)init {
    if ((self = [super initWithFrame:CGRectZero])) {
        self.backgroundColor = UIColor.clearColor;
        self.contentMode = UIViewContentModeRedraw;
        self.isAccessibilityElement = YES;
        self.accessibilityLabel = T(@"launcher.ios.main.import_progress");
    }
    return self;
}
- (void)setFraction:(double)fraction {
    _fraction = MAX(0, MIN(1, fraction));
    self.accessibilityValue = T(@"launcher.progress.percent", @"n", TNumber((int)(_fraction * 100)));
    [self setNeedsDisplay];
}
- (void)drawRect:(CGRect)rect {
    NSInteger n = 20, filled = lround(self.fraction * n);
    CGFloat gap = 3, w = (self.bounds.size.width - gap * (n - 1)) / n;
    for (NSInteger i = 0; i < n; i++) {
        [(i < filled ? Ink() : Faint()) setFill];
        UIRectFill(CGRectMake(i * (w + gap), 0, w, self.bounds.size.height));
    }
}
- (void)traitCollectionDidChange:(UITraitCollection *)previous { [super traitCollectionDidChange:previous]; [self setNeedsDisplay]; }
@end

// A status chip such as RUNNING or READY.
@interface LTChip : UILabel
@end
@implementation LTChip
- (void)drawTextInRect:(CGRect)rect { [super drawTextInRect:UIEdgeInsetsInsetRect(rect, UIEdgeInsetsMake(2, 7, 2, 7))]; }
- (CGSize)intrinsicContentSize { CGSize s = super.intrinsicContentSize; return CGSizeMake(s.width + 14, s.height + 4); }
@end

// A value and its button side by side, the button at the far end; when a
// translation makes them too wide for that, the button goes under the value,
// so neither is cut or shrunk.
@interface LTValueAndButton : UIStackView
@end
@implementation LTValueAndButton
- (void)layoutSubviews {
    CGFloat need = -self.spacing;
    for (UIView *v in self.arrangedSubviews) if (!v.hidden) need += v.intrinsicContentSize.width + self.spacing;
    UILayoutConstraintAxis axis = need <= self.bounds.size.width ? UILayoutConstraintAxisHorizontal : UILayoutConstraintAxisVertical;
    if (axis != self.axis) {
        self.axis = axis;
        self.alignment = axis == UILayoutConstraintAxisHorizontal ? UIStackViewAlignmentCenter : UIStackViewAlignmentLeading;
        // The row's name: centred on one line, level with the value's line on two.
        if ([self.superview isKindOfClass:UIStackView.class])
            ((UIStackView *)self.superview).alignment = axis == UILayoutConstraintAxisHorizontal ? UIStackViewAlignmentCenter : UIStackViewAlignmentFirstBaseline;
        [self invalidateIntrinsicContentSize];
        [self.superview setNeedsLayout];
    }
    [super layoutSubviews];
}
@end
static void SetChip(LTChip *chip, NSString *text, UIColor *fill, UIColor *color) {
    chip.attributedText = Tracked(text, Mono(11), color, 1.1);
    chip.backgroundColor = fill;
    [chip invalidateIntrinsicContentSize];
}

static void SetShortcut(void);
@interface LTLauncherViewController : UIViewController <UIDocumentPickerDelegate, WKNavigationDelegate>
@property(nonatomic, strong) WKWebView *homeWeb;
@property(nonatomic) NSInteger homeGeneration;
@property(nonatomic) BOOL homeRequested, homeLoaded, homeShown, homeFailed;
/** Paper over the classic page while the overview loads: the classic page shows only when chosen, or without an overview. */
@property(nonatomic, strong) UIView *homeCover;
/** The overview being replaced (reloadOverview): it stays on screen until the new one has drawn. */
@property(nonatomic, strong) WKWebView *homePrevious;
@property(nonatomic, copy) NSString *homeHTML;
@property(nonatomic, strong) NSDate *homeEnded;  // when iOS last ended the page's process in the foreground
/** The words this screen was built with (TGeneration): another language builds a new screen. */
@property(nonatomic) NSInteger builtGeneration;
@property(nonatomic, strong) UILabel *save, *archiveLine, *detail, *sign;
@property(nonatomic, strong) LTChip *files, *server;
@property(nonatomic, strong) UIButton *choose, *cancel, *check, *back, *more, *quit, *pods, *archive;
@property(nonatomic, strong) NSMutableArray<UIButton *> *outlined;
@property(nonatomic, strong) NSMutableArray<UIView *> *infoMarks;
// The menu's parts, arranged in one column or, on a screen on its side, two (arrange).
@property(nonatomic, strong) UIStackView *stack;
@property(nonatomic, strong) UIView *topBar, *systemPanel, *playPanel, *programsPanel, *archivePanel, *linksPanel, *spacer, *footer, *systemFill;
@property(nonatomic, strong) UIButton *podsLink, *archiveLink;
@property(nonatomic, strong) UILabel *caption, *titleLabel;
@property(nonatomic) BOOL twoColumns, compact, arranged;
@property(nonatomic, strong) NSLayoutConstraint *maxWidth;
@property(nonatomic) NSInteger pickerMode;  // 0 folder to copy, 1 master data, 2 export, 3 save backup, 4 folder to use in place, 5 archive
@property(nonatomic, strong) UIActivityIndicatorView *spinner;
@property(nonatomic, strong) LTSegments *bar;
/** An import's progress, under the bar in [ SYSTEM ], beside the game files it is about (as on Android). */
@property(nonatomic, strong) UILabel *importLine;
// Updates: shown when a newer Bunker is released (checkForUpdate).
@property(nonatomic, strong) UIView *updatePanel;
@property(nonatomic, strong) UILabel *updateText;
@property(nonatomic, strong) UIButton *updateButton;
@property(nonatomic, strong) NSArray<NSLayoutConstraint *> *updateWidths;  // between the shown buttons only (arrangeUpdateButtons)
@property(nonatomic, strong) UIButton *updateWeb, *updateLater, *updateSkip;
@property(nonatomic, strong) NSDictionary *available;  // version, notes, update (update.json), framework, python (URLs), offer
@property(nonatomic) BOOL updating;
@end

// Bunker's updates. The launcher asks GitHub for the latest release once per
// launch (when online and "Check for updates" is on). An update downloads
// Bunker's own bundles and builds Bunker-<version>.ipa from this app; iOS only
// installs apps the player's own tools sign, so the share sheet hands it on.
static NSString *const kLatestRelease = @"https://api.github.com/repos/veritr1x/bunker/releases/latest";
static NSString *const kWebBuilder = @"https://veritr1x.github.io/bunker/";
static BOOL gUpdateChecked;
// Later hides the notice until the app starts again; Skip hides it until a newer release.
static BOOL gUpdateLater;

static BOOL UpdatesEnabled(void) {
    NSNumber *on = [NSUserDefaults.standardUserDefaults objectForKey:@"BunkerCheckUpdates"];
    return on ? on.boolValue : YES;
}
// ⋮ → Auto deploy, as on Android. Off, the menu opens over the game at each
// launch until DEPLOY; Lunar Tear still starts first, as it must before Unity.
static BOOL AutoDeploy(void) {
    NSNumber *on = [NSUserDefaults.standardUserDefaults objectForKey:@"BunkerAutoDeploy"];
    return on ? on.boolValue : YES;
}
static NSString *const kNewDesign = @"BunkerNewDesign";
BOOL LTNewDesignEnabled(void) {
    NSUserDefaults *prefs = NSUserDefaults.standardUserDefaults;
    return [prefs objectForKey:kNewDesign] == nil || [prefs boolForKey:kNewDesign];
}
static NSString *SkippedVersion(void) { return [NSUserDefaults.standardUserDefaults stringForKey:@"BunkerSkippedVersion"] ?: @""; }
static void SetSkippedVersion(NSString *version) { [NSUserDefaults.standardUserDefaults setObject:version forKey:@"BunkerSkippedVersion"]; }

/** 1.2.3 from "1.2.3" or "1.2.3+dev.abc1234"; nil if it isn't a version. */
static NSArray<NSNumber *> *VersionBase(NSString *version) {
    NSArray *parts = [[version componentsSeparatedByString:@"+"].firstObject componentsSeparatedByString:@"."];
    if (parts.count != 3) return nil;
    NSMutableArray *out = [NSMutableArray array];
    for (NSString *p in parts) {
        NSScanner *scan = [NSScanner scannerWithString:p];
        NSInteger n;
        if (![scan scanInteger:&n] || !scan.isAtEnd) return nil;
        [out addObject:@(n)];
    }
    return out;
}

/** Whether release candidate is offered to a build of version current (1.0.0 is not offered to 1.0.0+dev). */
static BOOL VersionNewer(NSString *candidate, NSString *current) {
    NSArray *a = VersionBase(candidate), *b = VersionBase(current);
    if (!a) return NO;
    if (!b) return YES;
    for (NSUInteger i = 0; i < 3; i++) if (![a[i] isEqual:b[i]]) return [a[i] integerValue] > [b[i] integerValue];
    return NO;
}

/** This app's LunarTear.framework/build.json (version, gamePatch). */
static NSDictionary *InstalledBuild(void) {
    NSString *path = [NSBundle.mainBundle.privateFrameworksPath stringByAppendingPathComponent:@"LunarTear.framework/build.json"];
    NSData *data = [NSData dataWithContentsOfFile:path];
    return data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
}

/** For testing before a release exists, in a development build (+dev) only: Documents/update-test.json ({"latest": "http://mac:8000/latest.json"}) replaces GitHub. */
static NSString *LatestReleaseURL(void) {
    if (![BunkerVersion() containsString:@"+dev"]) return kLatestRelease;
    NSString *test = [NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject stringByAppendingPathComponent:@"update-test.json"];
    NSData *data = [NSData dataWithContentsOfFile:test];
    NSDictionary *json = data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
    return [json isKindOfClass:NSDictionary.class] && [json[@"latest"] isKindOfClass:NSString.class] ? json[@"latest"] : kLatestRelease;
}

/** Fetches a JSON object; nil on any failure. */
static void FetchJSON(NSString *url, void (^done)(NSDictionary *json)) {
    NSMutableURLRequest *request = [NSMutableURLRequest requestWithURL:[NSURL URLWithString:url]];
    request.timeoutInterval = 5;
    [request setValue:@"application/vnd.github+json" forHTTPHeaderField:@"Accept"];
    [[NSURLSession.sharedSession dataTaskWithRequest:request completionHandler:^(NSData *data, NSURLResponse *response, NSError *error) {
        NSInteger status = [response isKindOfClass:NSHTTPURLResponse.class] ? ((NSHTTPURLResponse *)response).statusCode : 0;
        id json = !error && status == 200 && data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
        done([json isKindOfClass:NSDictionary.class] ? json : nil);
    }] resume];
}

// The explanations behind the launcher's "i" buttons; Help reuses some.
// Read when shown: the words of the language in use.
static NSString *OpenTip(void) { return T(@"launcher.ios.main.open_tip"); }
static NSString *ReconnectTip(void) { return T(@"launcher.ios.main.reconnect_tip"); }
static NSString *PodsInfo(void) { return T(@"launcher.ios.main.pods_info"); }
static NSString *ArchiveInfo(void) { return T(@"launcher.ios.main.archive_info"); }
static NSString *FilesInfo(void) {
    return T(@"launcher.ios.main.files_info", @"device", UIDevice.currentDevice.model);
}

@implementation LTLauncherViewController
// The menu turns with the device (package_ipa.py adds portrait to the app);
// the game's own screen stays on its side.
- (UIInterfaceOrientationMask)supportedInterfaceOrientations { return LTMenuOrientations(); }
- (UILabel *)label:(NSString *)text size:(CGFloat)size color:(UIColor *)color bold:(BOOL)bold {
    UILabel *label = [UILabel new];
    label.text = text;
    label.numberOfLines = 0;
    label.textColor = color;
    label.font = bold ? [UIFont boldSystemFontOfSize:size] : [UIFont systemFontOfSize:size];
    label.adjustsFontForContentSizeCategory = YES;
    return label;
}
- (UILabel *)mono:(NSString *)text size:(CGFloat)size color:(UIColor *)color {
    UILabel *label = [self label:nil size:size color:color bold:NO];
    label.font = Mono(size);
    if (text) label.attributedText = Tracked(text, label.font, color, size * 0.06);
    return label;
}
// A small round "i" beside what it explains; a tap shows the explanation in an alert.
// The same "i" as the pages and Android (test_info_icon_size): an 18pt circle, a bold italic serif i, a 40pt tap area.
static const CGFloat kInfoSize = 18;
- (UIButton *)infoButton:(NSString *)title text:(NSString *)text {
    UIButton *button = [UIButton buttonWithType:UIButtonTypeCustom];
    UILabel *mark = [UILabel new];
    mark.text = @"i";
    mark.font = [UIFont fontWithName:@"Georgia-BoldItalic" size:12] ?: [UIFont italicSystemFontOfSize:12];
    mark.textColor = Ink();
    mark.textAlignment = NSTextAlignmentCenter;
    mark.layer.cornerRadius = kInfoSize / 2;
    mark.layer.borderWidth = 1;
    mark.layer.borderColor = [Ink() resolvedColorWithTraitCollection:self.traitCollection].CGColor;
    mark.userInteractionEnabled = NO;
    mark.translatesAutoresizingMaskIntoConstraints = NO;
    [button addSubview:mark];
    [NSLayoutConstraint activateConstraints:@[
        [mark.widthAnchor constraintEqualToConstant:kInfoSize], [mark.heightAnchor constraintEqualToConstant:kInfoSize],
        [mark.centerXAnchor constraintEqualToAnchor:button.centerXAnchor], [mark.centerYAnchor constraintEqualToAnchor:button.centerYAnchor]]];
    [self.infoMarks addObject:mark];
    button.accessibilityLabel = T(@"common.more_information");
    [button.widthAnchor constraintEqualToConstant:40].active = YES;
    [button.heightAnchor constraintEqualToConstant:40].active = YES;
    [button setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
    [button setContentCompressionResistancePriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
    __weak typeof(self) weakSelf = self;
    [button addAction:[UIAction actionWithHandler:^(UIAction *a) { [weakSelf alert:title message:text]; }] forControlEvents:UIControlEventTouchUpInside];
    return button;
}
- (UIView *)header:(NSString *)title { return [self header:title info:nil]; }
// [ TITLE ────── ⓘ ]: with info, an "i" before the closing bracket explains the section.
- (UIView *)header:(NSString *)title info:(NSString *)info { return [self header:title info:info infoTitle:title]; }
- (UIView *)header:(NSString *)title info:(NSString *)info infoTitle:(NSString *)infoTitle {
    UILabel *open = [self label:@"[" size:15 color:Ink() bold:YES];
    UILabel *close = [self label:@"]" size:15 color:Ink() bold:YES];
    UILabel *name = [self label:nil size:14 color:Ink() bold:YES];
    name.attributedText = Tracked(TUpper(title), [UIFont boldSystemFontOfSize:14], Ink(), 4.2);
    UIView *rule = [UIView new];
    rule.backgroundColor = Ink();
    [rule.heightAnchor constraintEqualToConstant:1].active = YES;
    // The title never wraps; the rule takes whatever width is left.
    for (UILabel *v in @[open, close, name]) {
        v.numberOfLines = 1;
        [v setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
        [v setContentCompressionResistancePriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
    }
    [rule setContentCompressionResistancePriority:1 forAxis:UILayoutConstraintAxisHorizontal];
    NSArray *parts = info ? @[open, name, rule, [self infoButton:infoTitle text:info], close] : @[open, name, rule, close];
    UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:parts];
    row.alignment = UIStackViewAlignmentCenter;
    row.spacing = 10;
    return row;
}
- (UIView *)panel:(NSArray<UIView *> *)rows {
    LTFrame *frame = [LTFrame new];
    UIStackView *stack = [[UIStackView alloc] initWithArrangedSubviews:rows];
    stack.axis = UILayoutConstraintAxisVertical;
    stack.spacing = 10;
    stack.translatesAutoresizingMaskIntoConstraints = NO;
    [frame addSubview:stack];
    [NSLayoutConstraint activateConstraints:@[
        [stack.leadingAnchor constraintEqualToAnchor:frame.leadingAnchor constant:20],
        [stack.trailingAnchor constraintEqualToAnchor:frame.trailingAnchor constant:-20],
        [stack.topAnchor constraintEqualToAnchor:frame.topAnchor constant:18],
        [stack.bottomAnchor constraintEqualToAnchor:frame.bottomAnchor constant:-18],
    ]];
    return frame;
}
// One LABEL  value row of a panel; a button in the row sits at the far right.
- (UIView *)row:(NSString *)name values:(NSArray<UIView *> *)values {
    UILabel *label = [self mono:name size:11 color:Muted()];
    [label.widthAnchor constraintEqualToConstant:104].active = YES;
    NSMutableArray *items = [NSMutableArray arrayWithObject:label];
    // Values keep their width; only the spacer stretches.
    UIView *(^spacer)(void) = ^UIView *{
        UIView *v = [UIView new];
        [v setContentHuggingPriority:1 forAxis:UILayoutConstraintAxisHorizontal];
        [v setContentCompressionResistancePriority:1 forAxis:UILayoutConstraintAxisHorizontal];
        return v;
    };
    // A value with a button (GAME FILES: the chip and CHOOSE) shares the rest
    // of the row, and goes onto two lines when a translation needs the room.
    if (values.count == 2 && [values.lastObject isKindOfClass:UIButton.class]) {
        for (UIView *v in values) {
            if ([v isKindOfClass:UILabel.class]) ((UILabel *)v).numberOfLines = 1;
            [v setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
            // Below the pair's own width: the pair decides where its parts go.
            [v setContentCompressionResistancePriority:UILayoutPriorityDefaultLow forAxis:UILayoutConstraintAxisHorizontal];
        }
        LTValueAndButton *pair = [[LTValueAndButton alloc] initWithArrangedSubviews:values];
        pair.distribution = UIStackViewDistributionEqualSpacing;
        pair.alignment = UIStackViewAlignmentCenter;
        pair.spacing = 10;
        [pair setContentHuggingPriority:1 forAxis:UILayoutConstraintAxisHorizontal];
        [pair setContentCompressionResistancePriority:1 forAxis:UILayoutConstraintAxisHorizontal];
        UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:@[label, pair]];
        row.alignment = UIStackViewAlignmentCenter;  // LTValueAndButton changes it when it goes onto two lines
        row.spacing = 10;
        [row.heightAnchor constraintGreaterThanOrEqualToConstant:36].active = YES;
        return row;
    }
    for (UIView *v in values) {
        if ([v isKindOfClass:UIButton.class]) [items addObject:spacer()];
        if ([v isKindOfClass:UILabel.class]) ((UILabel *)v).numberOfLines = 1;
        [v setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
        [v setContentCompressionResistancePriority:UILayoutPriorityRequired - 1 forAxis:UILayoutConstraintAxisHorizontal];
        [items addObject:v];
    }
    if (![values.lastObject isKindOfClass:UIButton.class]) [items addObject:spacer()];
    UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:items];
    row.alignment = UIStackViewAlignmentCenter;
    row.spacing = 10;
    [row.heightAnchor constraintGreaterThanOrEqualToConstant:36].active = YES;
    return row;
}
// A row in a panel that opens something: its name, a note when it is missing, and a chevron.
- (UIButton *)link:(NSString *)name what:(NSString *)what action:(SEL)action {
    UIButton *button = [UIButton buttonWithType:UIButtonTypeCustom];
    UILabel *title = [self label:nil size:13 color:Ink() bold:YES];
    title.attributedText = Tracked(name, [UIFont monospacedSystemFontOfSize:13 weight:UIFontWeightBold], Ink(), 1.6);
    UILabel *note = [self mono:what size:11 color:Muted()];
    UILabel *chevron = [self label:@"›" size:24 color:Ink() bold:NO];
    [chevron setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
    UIStackView *words = [[UIStackView alloc] initWithArrangedSubviews:what ? @[title, note] : @[title]];
    words.axis = UILayoutConstraintAxisVertical;
    words.spacing = 3;
    UIStackView *row = [[UIStackView alloc] initWithArrangedSubviews:@[words, chevron]];
    row.alignment = UIStackViewAlignmentCenter;
    row.spacing = 10;
    row.userInteractionEnabled = NO;
    row.translatesAutoresizingMaskIntoConstraints = NO;
    [button addSubview:row];
    [NSLayoutConstraint activateConstraints:@[
        [row.leadingAnchor constraintEqualToAnchor:button.leadingAnchor constant:4],
        [row.trailingAnchor constraintEqualToAnchor:button.trailingAnchor constant:-4],
        [row.topAnchor constraintEqualToAnchor:button.topAnchor constant:6],
        [row.bottomAnchor constraintEqualToAnchor:button.bottomAnchor constant:-6],
        [button.heightAnchor constraintGreaterThanOrEqualToConstant:48],
    ]];
    [button addTarget:self action:action forControlEvents:UIControlEventTouchUpInside];
    [button addTarget:self action:@selector(linkDown:) forControlEvents:UIControlEventTouchDown | UIControlEventTouchDragEnter];
    [button addTarget:self action:@selector(linkUp:) forControlEvents:UIControlEventTouchUpInside | UIControlEventTouchUpOutside | UIControlEventTouchCancel | UIControlEventTouchDragExit];
    return button;
}
- (void)linkDown:(UIButton *)button { button.backgroundColor = ChipFill(); }
- (void)linkUp:(UIButton *)button { button.backgroundColor = nil; }
// The solid command button: DEPLOY, CLOSE GAME.
- (UIButton *)solid:(NSString *)title action:(SEL)action {
    UIButton *button = [UIButton buttonWithType:UIButtonTypeCustom];
    [button setAttributedTitle:Tracked(title, [UIFont boldSystemFontOfSize:15], OnCommand(), 4.8) forState:UIControlStateNormal];
    button.backgroundColor = Command();
    button.titleLabel.adjustsFontSizeToFitWidth = YES;  // a longer translation gets smaller, not cut
    button.titleLabel.minimumScaleFactor = 0.5;
    [button.heightAnchor constraintEqualToConstant:56].active = YES;
    [button addTarget:self action:action forControlEvents:UIControlEventTouchUpInside];
    return button;
}
// The outlined button: ⋮, CHANGE, CHECK AGAIN.
- (UIButton *)outline:(NSString *)title size:(CGFloat)size action:(SEL)action {
    UIButton *button = [UIButton buttonWithType:UIButtonTypeCustom];
    [button setAttributedTitle:Tracked(title, [UIFont boldSystemFontOfSize:size], Ink(), size * 0.2) forState:UIControlStateNormal];
    button.layer.borderWidth = 2;
    button.titleLabel.adjustsFontSizeToFitWidth = YES;  // a longer translation gets smaller, not cut
    button.titleLabel.minimumScaleFactor = 0.5;
    button.layer.borderColor = Ink().CGColor;
    button.contentEdgeInsets = UIEdgeInsetsMake(0, 14, 0, 14);
    [button.heightAnchor constraintEqualToConstant:44].active = YES;
    if (action) [button addTarget:self action:action forControlEvents:UIControlEventTouchUpInside];
    [self.outlined addObject:button];
    return button;
}
- (void)traitCollectionDidChange:(UITraitCollection *)previous {
    [super traitCollectionDidChange:previous];
    // Layer colours do not follow light and dark by themselves.
    for (UIButton *b in self.outlined) b.layer.borderColor = [Ink() resolvedColorWithTraitCollection:self.traitCollection].CGColor;
    for (UIView *m in self.infoMarks) m.layer.borderColor = [Ink() resolvedColorWithTraitCollection:self.traitCollection].CGColor;
    [self updateSign];
    [self syncOverview];
}
// NieR flavour: the caption and sign-off stay in English in every language.
- (void)updateSign {
    NSMutableAttributedString *sign = [Tracked(@"END OF TRANSMISSION // GLORY TO MANKIND",
                                               [UIFont systemFontOfSize:10], Muted(), 2.4) mutableCopy];
    NSMutableParagraphStyle *lines = [NSMutableParagraphStyle new];
    lines.lineSpacing = 6;
    lines.alignment = NSTextAlignmentCenter;
    [sign addAttribute:NSParagraphStyleAttributeName value:lines range:NSMakeRange(0, sign.length)];
    self.sign.attributedText = sign;
}
- (void)viewDidLoad {
    [super viewDidLoad];
    [self build];
}
/** The screen's views, in the language of now (again after a language change: see -refresh). */
- (void)build {
    self.builtGeneration = TGeneration();
    self.arranged = NO;
    self.outlined = [NSMutableArray array];
    self.infoMarks = [NSMutableArray array];
    self.view.backgroundColor = GridPaper();
    // Top bar: where you are, and the options.
    UILabel *caption = [self mono:@"LUNAR TEAR // 127.0.0.1" size:10 color:Muted()];
    caption.attributedText = Tracked(@"LUNAR TEAR // 127.0.0.1", Mono(10), Muted(), 2);
    UILabel *title = [self label:nil size:22 color:Ink() bold:YES];
    title.attributedText = Tracked(@"BUNKER", [UIFont boldSystemFontOfSize:22], Ink(), 6.2);
    self.caption = caption;
    self.titleLabel = title;
    title.accessibilityTraits = UIAccessibilityTraitHeader;
    UIStackView *titles = [[UIStackView alloc] initWithArrangedSubviews:@[caption, title]];
    titles.axis = UILayoutConstraintAxisVertical;
    self.more = [self outline:@"⋮" size:20 action:nil];
    self.more.contentEdgeInsets = UIEdgeInsetsZero;
    // Three drawn squares rather than the ⋮ character, whose glyph sits off centre in the box.
    UIImage *dots = [[[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(4, 18)] imageWithActions:^(UIGraphicsImageRendererContext *c) {
        for (int i = 0; i < 3; i++) UIRectFill(CGRectMake(0, i * 7, 4, 4));
    }];
    [self.more setAttributedTitle:nil forState:UIControlStateNormal];
    [self.more setImage:[dots imageWithRenderingMode:UIImageRenderingModeAlwaysTemplate] forState:UIControlStateNormal];
    self.more.tintColor = Ink();
    self.more.accessibilityLabel = T(@"launcher.main.options");
    self.more.showsMenuAsPrimaryAction = YES;
    [self.more.widthAnchor constraintEqualToConstant:44].active = YES;
    UIStackView *top = [[UIStackView alloc] initWithArrangedSubviews:@[titles, self.more]];
    top.alignment = UIStackViewAlignmentCenter;
    // [ SYSTEM ]: game files, Lunar Tear, save and the Archive's index.
    self.files = [LTChip new];
    self.server = [LTChip new];
    self.choose = [self outline:TUpper(T(@"launcher.main.choose")) size:12 action:@selector(chooseOrCancel)];
    self.choose.accessibilityLabel = T(@"launcher.main.choose_files_hint");
    self.spinner = [[UIActivityIndicatorView alloc] initWithActivityIndicatorStyle:UIActivityIndicatorViewStyleMedium];
    self.spinner.color = Ink();
    self.spinner.hidesWhenStopped = YES;
    self.save = [self mono:@"" size:13 color:Ink()];
    self.archiveLine = [self mono:@"" size:13 color:Ink()];
    self.bar = [LTSegments new];
    [self.bar.heightAnchor constraintEqualToConstant:14].active = YES;
    self.bar.hidden = YES;
    self.importLine = [self mono:@"" size:12 color:Ink()];
    self.importLine.hidden = YES;
    UIView *system = [self panel:@[
        [self row:TUpper(T(@"launcher.main.game_files")) values:@[self.files, self.choose]],
        [self row:TUpper(T(@"launcher.main.lunar_tear")) values:@[self.server, self.spinner]],
        [self row:TUpper(T(@"launcher.main.save")) values:@[self.save]],
        [self row:TUpper(T(@"launcher.main.archive")) values:@[self.archiveLine]],
        self.bar, self.importLine, self.systemFill = [UIView new]]];
    [self.systemFill setContentHuggingPriority:1 forAxis:UILayoutConstraintAxisVertical];
    self.systemFill.hidden = YES;
    // [ PLAY ]: what happens next, and the way back into the game.
    self.detail = [self mono:@"" size:12 color:Ink()];
    self.back = [self solid:[TUpper(T(@"launcher.main.deploy")) stringByAppendingString:@"  ▶"] action:@selector(close)];
    self.back.accessibilityLabel = T(@"launcher.ios.main.back_to_game");
    self.quit = [self solid:TUpper(T(@"launcher.ios.main.close_game")) action:@selector(quitGame)];
    self.cancel = [self outline:TUpper(T(@"launcher.ios.main.cancel_import")) size:13 action:@selector(chooseOrCancel)];
    self.check = [self outline:TUpper(T(@"launcher.ios.main.check_again")) size:13 action:@selector(retry)];
    UIView *play = [self panel:@[self.detail, self.back, self.quit, self.cancel, self.check]];
    // [ POD PROGRAMS ]: the save editors and content choices, one tap away.
    // What it does is behind the header's "i"; the panel says only when it is missing.
    UILabel *about = [self mono:T(@"launcher.ios.main.not_in_build") size:12 color:Ink()];
    about.hidden = LTToolsAvailable();
    self.pods = [self outline:[TUpper(T(@"launcher.ios.main.open_pods")) stringByAppendingString:@"  ›"] size:13 action:@selector(openTools)];
    self.pods.accessibilityLabel = T(@"launcher.main.open_pods_hint");
    UIView *programs = [self panel:@[about, self.pods]];
    // [ ARCHIVE ]: story, records, characters, pictures, movies and music, read from the game files. The game keeps running.
    UILabel *records = [self mono:T(@"launcher.ios.main.not_in_build") size:12 color:Ink()];
    records.hidden = LTToolsAvailable();
    self.archive = [self outline:[TUpper(T(@"launcher.ios.main.open_archive")) stringByAppendingString:@"  ›"] size:13 action:@selector(openArchive)];
    self.archive.accessibilityLabel = T(@"launcher.main.open_archive_hint");
    UIView *archive = [self panel:@[records, self.archive]];
    // Footer: a double rule and the sign-off.
    UIView *ruleA = [UIView new], *ruleB = [UIView new];
    for (UIView *r in @[ruleA, ruleB]) { r.backgroundColor = Ink(); [r.heightAnchor constraintEqualToConstant:1].active = YES; }
    self.sign = [UILabel new];
    self.sign.textAlignment = NSTextAlignmentCenter;
    self.sign.numberOfLines = 2;
    [self updateSign];
    UIStackView *footer = [[UIStackView alloc] initWithArrangedSubviews:@[ruleA, ruleB, self.sign]];
    footer.axis = UILayoutConstraintAxisVertical;
    footer.spacing = 2;
    [footer setCustomSpacing:14 afterView:ruleB];
    self.spacer = [UIView new];
    [self.spacer setContentHuggingPriority:UILayoutPriorityDefaultLow - 1 forAxis:UILayoutConstraintAxisVertical];
    self.topBar = top;
    self.systemPanel = system;
    self.playPanel = play;
    self.programsPanel = programs;
    self.archivePanel = archive;
    self.footer = footer;
    [self updatePanelView];
    // On its side, Pod Programs and the Archive are rows in one panel; what they hold is behind the header's "i".
    self.podsLink = [self link:TUpper(T(@"launcher.main.pod_programs")) what:LTToolsAvailable() ? nil : T(@"launcher.ios.main.not_in_build_short") action:@selector(openTools)];
    self.podsLink.accessibilityLabel = T(@"launcher.main.open_pods_hint");
    self.archiveLink = [self link:TUpper(T(@"launcher.main.archive")) what:LTToolsAvailable() ? nil : T(@"launcher.ios.main.not_in_build_short") action:@selector(openArchive)];
    self.archiveLink.accessibilityLabel = T(@"launcher.main.open_archive_hint");
    UIView *linkRule = [UIView new];
    linkRule.backgroundColor = ChipFill();
    [linkRule.heightAnchor constraintEqualToConstant:1].active = YES;
    self.linksPanel = [self panel:@[self.podsLink, linkRule, self.archiveLink]];
    UIStackView *stack = [UIStackView new];
    stack.axis = UILayoutConstraintAxisVertical;
    stack.spacing = 8;
    self.stack = stack;
    stack.translatesAutoresizingMaskIntoConstraints = NO;
    UIScrollView *scroll = [UIScrollView new];
    scroll.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:scroll];
    [scroll addSubview:stack];
    self.homeCover = [[UIView alloc] initWithFrame:self.view.bounds];
    self.homeCover.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    self.homeCover.backgroundColor = GridPaper();
    self.homeCover.hidden = YES;
    [self.view addSubview:self.homeCover];
    UILayoutGuide *safe = self.view.safeAreaLayoutGuide;
    // Fill the screen up to a readable maximum. This must beat the labels'
    // compression resistance, or the panels collapse to a narrow column.
    NSLayoutConstraint *width = [stack.widthAnchor constraintEqualToAnchor:scroll.frameLayoutGuide.widthAnchor constant:-36];
    width.priority = UILayoutPriorityRequired - 1;
    // Tall enough to keep the footer at the bottom of the screen.
    NSLayoutConstraint *height = [stack.heightAnchor constraintGreaterThanOrEqualToAnchor:scroll.frameLayoutGuide.heightAnchor constant:-36];
    [stack.widthAnchor constraintLessThanOrEqualToAnchor:scroll.frameLayoutGuide.widthAnchor constant:-36].active = YES;
    [NSLayoutConstraint activateConstraints:@[
        [scroll.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor], [scroll.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor],
        [scroll.topAnchor constraintEqualToAnchor:safe.topAnchor], [scroll.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor],
        [stack.topAnchor constraintEqualToAnchor:scroll.contentLayoutGuide.topAnchor constant:18],
        [stack.bottomAnchor constraintEqualToAnchor:scroll.contentLayoutGuide.bottomAnchor constant:-18],
        [stack.centerXAnchor constraintEqualToAnchor:scroll.centerXAnchor], width, height,
        self.maxWidth = [stack.widthAnchor constraintLessThanOrEqualToConstant:520],
    ]];
    [self refresh];
}
// One column; or, on a screen on its side with room for two, System on the left
// and Play above the programs on the right, both columns ending level. A phone
// on its side (compact height) gets a smaller title; the caption and the footer stay.
- (void)viewWillLayoutSubviews {
    [super viewWillLayoutSubviews];
    CGSize size = self.view.bounds.size;
    BOOL two = size.width > size.height && size.width >= 600;
    BOOL compact = two && self.traitCollection.verticalSizeClass == UIUserInterfaceSizeClassCompact;
    if (self.arranged && two == self.twoColumns && compact == self.compact) return;
    self.arranged = YES;
    self.twoColumns = two;
    self.compact = compact;
    [self arrange];
}
- (void)arrange {
    BOOL two = self.twoColumns, compact = self.compact;
    UIStackView *stack = self.stack;
    for (UIView *v in stack.arrangedSubviews.copy) { [stack removeArrangedSubview:v]; [v removeFromSuperview]; }
    self.titleLabel.attributedText = Tracked(@"BUNKER", [UIFont boldSystemFontOfSize:compact ? 18 : 22], Ink(), compact ? 5 : 6.2);
    self.systemFill.hidden = !two;
    self.maxWidth.constant = two ? 960 : 520;
    CGFloat gap = compact ? 12 : 20;
    [stack addArrangedSubview:self.topBar];
    [stack setCustomSpacing:compact ? 8 : 20 afterView:self.topBar];
    [stack addArrangedSubview:self.updatePanel];
    [stack setCustomSpacing:gap afterView:self.updatePanel];
    if (two) {
        [self.systemPanel setContentHuggingPriority:1 forAxis:UILayoutConstraintAxisVertical];
        UIStackView *left = [[UIStackView alloc] initWithArrangedSubviews:@[[self header:T(@"launcher.main.system") info:FilesInfo() infoTitle:T(@"launcher.main.game_files")], self.systemPanel]];
        UIView *rest = [UIView new];
        [rest setContentHuggingPriority:1 forAxis:UILayoutConstraintAxisVertical];
        UIStackView *right = [[UIStackView alloc] initWithArrangedSubviews:@[[self header:T(@"launcher.main.play") info:[NSString stringWithFormat:@"%@ %@", OpenTip(), ReconnectTip()]], self.playPanel, [self header:T(@"launcher.main.programs") info:LTToolsAvailable() ? [NSString stringWithFormat:@"%@\n\n%@", PodsInfo(), ArchiveInfo()] : nil], self.linksPanel, rest]];
        for (UIStackView *column in @[left, right]) { column.axis = UILayoutConstraintAxisVertical; column.spacing = 8; }
        [right setCustomSpacing:gap afterView:self.playPanel];
        UIStackView *columns = [[UIStackView alloc] initWithArrangedSubviews:@[left, right]];
        columns.distribution = UIStackViewDistributionFillEqually;
        columns.alignment = UIStackViewAlignmentFill;
        columns.spacing = 18;
        [stack addArrangedSubview:columns];
    } else {
        [self.systemPanel setContentHuggingPriority:UILayoutPriorityDefaultLow forAxis:UILayoutConstraintAxisVertical];
        NSArray *parts = @[[self header:T(@"launcher.main.system") info:FilesInfo() infoTitle:T(@"launcher.main.game_files")], self.systemPanel, [self header:T(@"launcher.main.play") info:[NSString stringWithFormat:@"%@ %@", OpenTip(), ReconnectTip()]], self.playPanel,
                           [self header:T(@"launcher.main.pod_programs") info:LTToolsAvailable() ? PodsInfo() : nil], self.programsPanel, [self header:T(@"launcher.main.archive") info:LTToolsAvailable() ? ArchiveInfo() : nil], self.archivePanel];
        for (UIView *v in parts) [stack addArrangedSubview:v];
        for (UIView *v in @[self.systemPanel, self.playPanel, self.programsPanel]) [stack setCustomSpacing:20 afterView:v];
    }
    [stack addArrangedSubview:self.spacer];
    [stack setCustomSpacing:compact ? 16 : 28 afterView:self.spacer];
    [stack addArrangedSubview:self.footer];
    [self refresh];
}
- (void)refresh {
    // A language chosen in Pod Programs: this screen builds itself again in it, with the quick action and the
    // keyboard menu, once nothing runs (work in flight keeps this controller and its views until it ends).
    if (self.builtGeneration != TGeneration() && !self.spinner.isAnimating && !self.updating && !self.presentedViewController && !gImporting) {
        [self clearOverview];
        for (UIView *view in self.view.subviews.copy) [view removeFromSuperview];
        [self build];  // ends with -refresh
        [self.view setNeedsLayout];
        if (self.available) [self showRelease:self.available];
        SetShortcut();
        [UIMenuSystem.mainSystem setNeedsRebuild];
        return;
    }
    BOOL catalog = HasCatalog(), master = FileSize(MasterPath()) > 0;
    if (gImporting) SetChip(self.files, TUpper(T(@"launcher.chip.importing")), ChipFill(), Ink());
    else if (catalog && master) SetChip(self.files, TUpper(T(@"launcher.chip.ready")), Ok(), OnOk());
    else if (catalog) SetChip(self.files, TUpper(T(@"launcher.chip.no_master_data")), Alert(), Paper());
    else SetChip(self.files, TUpper(T(@"launcher.chip.no_files")), ChipFill(), Ink());
    [self.choose setAttributedTitle:Tracked(catalog ? TUpper(T(@"launcher.main.change")) : TUpper(T(@"launcher.main.choose")), [UIFont boldSystemFontOfSize:12], Ink(), 2.4) forState:UIControlStateNormal];
    self.check.enabled = !gImporting;
    BOOL measured = gImporting && gImportFraction >= 0;
    self.bar.hidden = !measured;
    if (measured) self.bar.fraction = gImportFraction;
    self.spinner.alpha = measured ? 0 : 1;  // The bar shows progress instead.
    self.check.alpha = gImporting ? .45 : 1;
    NSDictionary *status = Status();
    NSString *state = status[@"state"];
    BOOL running = [state isEqual:@"running"];
    if (gToolsOpen) SetChip(self.server, TUpper(T(@"launcher.chip.pods_open")), ChipFill(), Ink());
    else if (gRestartNeeded) SetChip(self.server, TUpper(T(@"launcher.chip.restart_game")), Alert(), Paper());
    else if (running) SetChip(self.server, TUpper(T(@"launcher.chip.running")), Ok(), OnOk());
    else if ([state isEqual:@"starting"]) SetChip(self.server, TUpper(T(@"launcher.chip.starting")), ChipFill(), Ink());
    else if ([state isEqual:@"error"]) SetChip(self.server, TUpper(T(@"launcher.chip.not_running")), ChipFill(), Ink());
    else SetChip(self.server, catalog && master ? TUpper(T(@"launcher.chip.standing_by")) : TUpper(T(@"launcher.chip.waiting_for_files")), ChipFill(), Ink());
    self.archiveLine.attributedText = Tracked([TUpper(TSaid(gIndexText ?: Said(@"launcher.index.not_checked"))) stringByAppendingString:
        gIndexDetail.length ? [@" · " stringByAppendingString:gIndexDetail] : @""], Mono(13), Ink(), .8);
    unsigned long long saved = FileSize([gSaves stringByAppendingPathComponent:@"game.db"]);
    NSString *host = LTServerHost();  // the save and the game files are the computer's
    self.save.attributedText = Tracked(host ? T(@"launcher.menu.server", @"server", host)
        : saved ? [@"game.db" stringByAppendingFormat:@" · %@", TSize((long long)saved)] : T(@"launcher.main.no_save"), Mono(13), Ink(), .8);
    self.back.hidden = !running || gImporting;
    self.quit.hidden = !gRestartNeeded;
    self.check.hidden = running || gRestartNeeded || gToolsOpen;
    // Unavailable, CHANGE keeps its place, unseen: hidden, it would leave the
    // chip alone in its row, which would then hold the row, and with it both
    // columns, to the chip's width (the whole screen squashed to one narrow column).
    BOOL unavailable = gImporting || gRestartNeeded || gToolsOpen || host;
    self.choose.alpha = unavailable ? 0 : 1;
    self.choose.enabled = !unavailable;
    self.choose.isAccessibilityElement = !unavailable;
    self.cancel.hidden = !gImporting;
    self.more.menu = [self optionsMenu:running];
    // On a computer's server they are its pages, open while this device plays there (openTools).
    self.pods.enabled = LTToolsAvailable() && !gImporting && !gToolsOpen && (host ? running : catalog) && !self.spinner.isAnimating;
    self.pods.alpha = self.pods.enabled ? 1 : .45;
    self.archive.enabled = LTToolsAvailable() && ![host containsString:@"~"] && !gImporting && (host ? running : catalog && FileSize(MasterPath()) > 0) && !self.spinner.isAnimating;
    self.archive.alpha = self.archive.enabled ? 1 : .45;
    for (NSArray<UIButton *> *pair in @[@[self.pods, self.podsLink], @[self.archive, self.archiveLink]]) {
        pair[1].enabled = pair[0].enabled;
        pair[1].alpha = pair[0].alpha;
    }
    // Only what the chips and buttons don't already say.
    NSString *text = gMessage.length ? TSaid(gMessage) : (catalog || host) ? @"" : T(@"launcher.ios.main.choose_to_play");
    if (gRestartNeeded && !gMessage.length)
        text = T(@"launcher.ios.main.changes_saved");
    // During an import its progress is beside the game files; [ PLAY ] keeps only CANCEL IMPORT.
    self.importLine.hidden = !gImporting || !text.length;
    self.importLine.attributedText = Tracked(gImporting ? text : @"", Mono(12), Ink(), .7);
    self.detail.hidden = gImporting;
    self.detail.attributedText = Tracked(gImporting ? @"" : text, Mono(12), Ink(), .7);
    // The overview stays through every state: it shows an import or update in its banner (homeUpdate),
    // and what else is going on as a notice.
    [self refreshOverview:LTNewDesignEnabled()];
}
// The shared page also shows navigation with no save. Imports, updates and all
// privileged actions still go through the native launcher.
- (void)coverClassic:(BOOL)cover {
    self.homeCover.hidden = !cover;
    self.stack.superview.accessibilityElementsHidden = cover;
}
- (void)removeWeb:(WKWebView *)web {
    web.navigationDelegate = nil;
    [web removeFromSuperview];
}
- (void)clearOverview {
    self.homeGeneration++;
    self.homeRequested = self.homeLoaded = self.homeShown = NO;
    self.homeHTML = nil;
    [self removeWeb:self.homeWeb];
    [self removeWeb:self.homePrevious];
    self.homeWeb = self.homePrevious = nil;
}
/** The classic page, when the overview cannot load; the next opening of the launcher tries again. */
- (void)failOverview {
    NSLog(@"[LunarTear] launcher overview unavailable");
    [self clearOverview];
    self.homeFailed = YES;
    [self coverClassic:NO];
}
/** The save, the game files or the server changed: draws the overview again, keeping the one shown until then. */
- (void)reloadOverview {
    if (!LTNewDesignEnabled()) return;
    self.homeFailed = NO;
    if (self.homeWeb) [self loadOverview];
    else { [self clearOverview]; [self refresh]; }
}
- (void)syncOverview {
    WKWebView *web = self.homeWeb;
    if (!web || !self.homeLoaded) return;
    BOOL running = !self.back.hidden;
    // Objective-C comparisons produce integers. Box BOOLs so JavaScript sees
    // true and false when choosing the setup action and appearance.
    BOOL dark = self.traitCollection.userInterfaceStyle == UIUserInterfaceStyleDark;
    NSString *host = LTServerHost();
    BOOL ready = host || (HasCatalog() && FileSize(MasterPath()) > 0);
    BOOL busy = gImporting || self.spinner.isAnimating;
    BOOL canPlay = !busy && (gRestartNeeded || (running ? self.back.enabled : self.check.enabled));
    BOOL starting = busy && [Status()[@"state"] isEqual:@"starting"];
    // Pod Programs covers this page while it is open, so nothing here is dimmed for it: it would show dim as
    // Pod Programs closes. Taps are refused meanwhile (decidePolicyForNavigationAction).
    BOOL covered = gToolsOpen && LTToolsAvailable();
    // Deploy's words when it does something else (nil: the page's own).
    NSString *play = gRestartNeeded ? T(@"launcher.ios.main.close_game") : starting ? T(@"launcher.chip.starting") : nil;
    NSDictionary *status = @{
        @"busy": @(busy), @"play": play ?: @"", @"remote": host ?: @"",
        @"platform": @"iOS", @"dark": @(dark),
        @"reducedMotion": @(UIAccessibilityIsReduceMotionEnabled()), @"inGame": @(running),
        @"ready": @(ready), @"canPlay": @(canPlay), @"canEdit": @(self.pods.enabled || covered),
        @"canArchive": @(self.archive.enabled || covered), @"canChoose": @(self.choose.enabled),
        @"files": self.files.text ?: @"", @"server": self.server.text ?: @"",
        @"save": self.save.text ?: @"", @"index": self.archiveLine.text ?: @"", @"notice": self.detail.text ?: @"",
        @"update": [self homeUpdate] ?: NSNull.null
    };
    NSData *json = [NSJSONSerialization dataWithJSONObject:status options:0 error:nil];
    if (!json) return;
    NSString *text = [[NSString alloc] initWithData:json encoding:NSUTF8StringEncoding];
    [web evaluateJavaScript:[NSString stringWithFormat:@"window.bunkerStatus(%@)", text] completionHandler:^(id result, NSError *error) {
        // loadOverview's time limit covers a page that never answers.
        if (self.homeWeb == web && !self.homeShown && !error && [result boolValue]) [self showOverview:web];
    }];
}
/** Brings the page forward once its pictures and font are in; until then it draws behind what is on screen. */
- (void)showOverview:(WKWebView *)web {
    if (self.homeWeb != web || self.homeShown) return;
    __weak typeof(self) weakSelf = self;
    // bunker-text: code
    NSString *probe = @"window.bunkerDrawn === true";
    // bunker-text: end
    [web evaluateJavaScript:probe completionHandler:^(id drawn, NSError *error) {
        // Two frames more, for the drawn page to reach the screen's layers.
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 40 * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
            __strong typeof(weakSelf) owner = weakSelf;
            if (!owner || owner.homeWeb != web || owner.homeShown) return;
            if (error || ![drawn boolValue]) { [owner showOverview:web]; return; }
            owner.homeShown = YES;
            [owner coverClassic:YES];
            [owner.view bringSubviewToFront:web];
            [owner removeWeb:owner.homePrevious];
            owner.homePrevious = nil;
        });
    }];
}
/** The update panel as the overview banner's text: {title, detail, progress, working, actions}, or nil. */
- (NSDictionary *)homeUpdate {
    if (gImporting) {
        // An import uses the banner too: its progress and time left, and Cancel.
        NSMutableDictionary *task = [@{@"title": T(@"launcher.chip.importing"), @"detail": self.importLine.text ?: @"", @"working": @YES} mutableCopy];
        if (gImportFraction >= 0) task[@"progress"] = @((NSInteger)(gImportFraction * 100));
        if (!gCancelImport) task[@"actions"] = @{@"cancel": T(@"launcher.ios.main.cancel_import")};
        return task;
    }
    if (!self.available) return nil;
    // After Later the overview keeps its Update icon, which brings the offer back (update-show).
    if (self.updatePanel.hidden && !self.updating)
        return gUpdateLater && ![self.available[@"version"] isEqual:SkippedVersion()] ? @{@"available": @YES} : nil;
    NSMutableArray *lines = [[(self.updateText.text ?: @"") componentsSeparatedByString:@"\n"] mutableCopy];
    NSString *title = lines.firstObject ?: @"";
    if (lines.count) [lines removeObjectAtIndex:0];
    NSMutableArray *detail = [NSMutableArray array];
    for (NSString *line in lines) [detail addObject:[line hasPrefix:@"> "] ? [line substringFromIndex:2] : line];
    NSMutableDictionary *update = [@{@"title": title, @"detail": [detail componentsJoinedByString:@"\n"]} mutableCopy];
    if (self.updating) {
        update[@"working"] = @YES;
        NSRange percent = [title rangeOfString:@"[0-9]+(?=%)" options:NSRegularExpressionSearch];
        if (percent.location != NSNotFound) update[@"progress"] = @([title substringWithRange:percent].integerValue);
        return update;
    }
    NSMutableDictionary *actions = [NSMutableDictionary dictionary];
    if (!self.updateButton.hidden) actions[@"install"] = T(@"launcher.main.update");
    if (!self.updateWeb.hidden) actions[@"builder"] = T(@"launcher.main.web_builder");
    actions[@"notes"] = T(@"launcher.main.whats_new");
    actions[@"later"] = T(@"launcher.main.later");
    actions[@"skip"] = T(@"launcher.main.skip");
    update[@"actions"] = actions;
    update[@"available"] = @YES;
    return update;
}
- (void)refreshOverview:(BOOL)chosen {
    if (!chosen) {
        [self clearOverview];
        self.homeFailed = NO;
        [self coverClassic:NO];
        return;
    }
    if (self.homeFailed) return;
    if (self.homeRequested) { [self syncOverview]; return; }
    [self coverClassic:YES];
    [self loadOverview];
}
- (void)loadOverview {
    self.homeRequested = YES;
    NSInteger generation = ++self.homeGeneration;
    // On a computer's server the player is there: the page shows no player of this device.
    BOOL remote = LTServerHost() != nil;
    __weak typeof(self) weakSelf = self;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 20 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        __strong typeof(weakSelf) owner = weakSelf;
        if (owner && owner.homeGeneration == generation && !owner.homeShown) [owner failOverview];
    });
    // Not on gQueue, which a starting server or an import holds until it ends.
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSString *html = TakeString(LunarLauncherHome((char *)(remote ? "" : gSaves.fileSystemRepresentation),
            (char *)gServerRoot.fileSystemRepresentation, (char *)(remote ? "" : ToolsRoot().fileSystemRepresentation)));
        dispatch_async(dispatch_get_main_queue(), ^{
            __strong typeof(weakSelf) owner = weakSelf;
            if (!owner || owner.homeGeneration != generation) return;
            if (!html.length) {
                if (!owner.homeWeb) [owner failOverview];  // else the one shown stays
                return;
            }
            // Loading again: nothing changed, or what is on screen stays there until the new page has drawn.
            if (owner.homeWeb && [html isEqual:owner.homeHTML]) return;
            owner.homeHTML = html;
            if (!owner.homeShown) [owner removeWeb:owner.homeWeb];
            else if (owner.homeWeb) {
                [owner removeWeb:owner.homePrevious];
                owner.homePrevious = owner.homeWeb;
                owner.homePrevious.navigationDelegate = nil;
                owner.homePrevious.userInteractionEnabled = NO;
            }
            owner.homeLoaded = owner.homeShown = NO;
            WKWebViewConfiguration *config = [WKWebViewConfiguration new];
            config.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
            WKWebView *web = [[WKWebView alloc] initWithFrame:CGRectZero configuration:config];
            owner.homeWeb = web;
            web.navigationDelegate = owner;
            web.opaque = NO;
            web.backgroundColor = Paper();
            web.translatesAutoresizingMaskIntoConstraints = NO;
            web.scrollView.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentNever;
            [owner.view insertSubview:web belowSubview:owner.homeCover];
            UILayoutGuide *safe = owner.view.safeAreaLayoutGuide;
            [NSLayoutConstraint activateConstraints:@[
                [web.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor], [web.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor],
                [web.topAnchor constraintEqualToAnchor:safe.topAnchor], [web.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor]
            ]];
            [web loadHTMLString:html baseURL:nil];
        });
    });
}
- (void)webView:(WKWebView *)web didFinishNavigation:(WKNavigation *)navigation {
    if (web != self.homeWeb) return;
    self.homeLoaded = YES;
    [self syncOverview];
}
// iOS ends a page's process for memory, often behind the game or in the background. The overview loads again,
// at once or as the app comes back (BecameActive); only one that keeps ending gives way to the classic page.
- (void)webViewWebContentProcessDidTerminate:(WKWebView *)web {
    if (web != self.homeWeb) return;
    [self clearOverview];
    if (UIApplication.sharedApplication.applicationState != UIApplicationStateActive) return;
    BOOL again = self.homeEnded && -self.homeEnded.timeIntervalSinceNow < 10;
    self.homeEnded = NSDate.date;
    if (again) [self failOverview];
    else [self refresh];
}
- (void)webView:(WKWebView *)web decidePolicyForNavigationAction:(WKNavigationAction *)action
    decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    NSURL *url = action.request.URL;
    if (web == self.homeWeb && !self.homeLoaded && [url.absoluteString isEqual:@"about:blank"]) {
        decide(WKNavigationActionPolicyAllow);
        return;
    }
    decide(WKNavigationActionPolicyCancel);
    if (web != self.homeWeb || !self.homeShown || !action.targetFrame.mainFrame || self.presentedViewController ||
        ![url.scheme isEqual:@"bunker-home"] || ![url.host isEqual:@"tap"] || url.pathComponents.count != 2) return;
    NSString *name = url.lastPathComponent;
    if (gImporting && [name isEqual:@"update-cancel"]) { [self chooseOrCancel]; return; }
    // While something runs, only what the classic page also allows then.
    if ((gImporting || gToolsOpen || self.spinner.isAnimating) && ![name isEqual:@"options"] && ![name isEqual:@"theme"]) return;
    if ([name isEqual:@"update-show"]) {
        if (self.available && !self.updating && gUpdateLater) {
            gUpdateLater = NO;
            [self showRelease:self.available];
        }
        return;
    }
    if ([name hasPrefix:@"update-"]) {
        // The banner's buttons: the same as the update panel's own.
        if (!self.available || self.updating || self.updatePanel.hidden) return;
        name = [name substringFromIndex:7];
        if ([name isEqual:@"install"] && !self.updateButton.hidden) [self updateTapped];
        else if ([name isEqual:@"builder"] && !self.updateWeb.hidden) [self openWebBuilder];
        else if ([name isEqual:@"notes"]) [self openNotes];
        else if ([name isEqual:@"later"]) [self updateLaterTapped];
        else if ([name isEqual:@"skip"]) [self updateSkipTapped];
        return;
    }
    if ([name isEqual:@"deploy"]) {
        if (gRestartNeeded) [self quitGame];
        else if (!self.back.hidden && self.back.enabled) [self close];
        else if (!self.check.hidden && self.check.enabled) [self retry];
    } else if ([name isEqual:@"theme"]) {
        NSString *mode = self.traitCollection.userInterfaceStyle == UIUserInterfaceStyleDark ? @"light" : @"dark";
        LTSetDisplayMode(mode);
    } else if ([name isEqual:@"options"]) {
        if (@available(iOS 17.4,*)) [self.more performPrimaryAction];
        else if (![self.more accessibilityActivate]) [self failOverview];  // its ⋮ opens the menu
    } else if ([name isEqual:@"files"] && self.choose.enabled) [self chooseOrCancel];
    else if ([name isEqual:@"server"]) [self chooseServer];
    else if ([name isEqual:@"archive"] && self.archive.enabled) [self openArchive];
    else if (self.pods.enabled) {
        if ([name isEqual:@"programs"]) [self openTools];
        else if ([@[@"users", @"items", @"story", @"patcher", @"missions", @"decks", @"costumes", @"weapons", @"display", @"backups"] containsObject:name])
            [self openToolsAt:[@"/" stringByAppendingString:name]];
    }
}
- (void)chooseServer {
    __weak typeof(self) weakSelf = self;
    // Another server serves the game from its next start, as an imported save.
    LTAskServer(weakSelf, ^{
        [weakSelf busy:Said(@"launcher.ios.busy.stopping") work:^NSString *{ LunarStop(); return @""; } done:^(NSString *error) { gRestartNeeded = YES; [weakSelf refresh]; [weakSelf reloadOverview]; }];
    });
}
- (UIMenu *)optionsMenu:(BOOL)running {
    BOOL idle = !gImporting && !gToolsOpen;
    __weak typeof(self) weakSelf = self;
    UIAction *(^item)(NSString *, NSString *, BOOL, void (^)(void)) = ^UIAction *(NSString *title, NSString *icon, BOOL enabled, void (^handler)(void)) {
        UIAction *action = [UIAction actionWithTitle:title image:[UIImage systemImageNamed:icon] identifier:nil handler:^(UIAction *a) { handler(); }];
        if (!enabled) action.attributes = UIMenuElementAttributesDisabled;
        return action;
    };
    UIAction *design = item(T(@"launcher.menu.new_design"), @"rectangle.grid.2x2", YES, ^{
        [NSUserDefaults.standardUserDefaults setBool:!LTNewDesignEnabled() forKey:kNewDesign];
        [weakSelf refresh];
    });
    design.state = LTNewDesignEnabled() ? UIMenuElementStateOn : UIMenuElementStateOff;
    if (@available(iOS 15.0, *)) design.subtitle = T(@"launcher.menu.new_design_info");
    UIAction *server = gRestartNeeded ? item(T(@"launcher.ios.menu.start"), @"play.circle", NO, ^{}) : running
        ? item(T(@"launcher.menu.stop"), @"stop.circle", idle, ^{ [weakSelf stopServer]; })
        : item(T(@"launcher.ios.menu.start"), @"play.circle", idle && (HasCatalog() || LTServerHost() || [NSUserDefaults.standardUserDefaults dataForKey:kInPlaceBookmark]), ^{ [weakSelf retry]; });
    // The server: this device, or a computer's (LunarRemote.m), which keeps the master data and the save.
    NSString *host = LTServerHost();
    UIAction *where = item(T(@"launcher.menu.server", @"server", host ?: T(@"launcher.server.this_device")), @"desktopcomputer", idle, ^{
        [weakSelf chooseServer];
    });
    UIAction *master = item(T(@"launcher.menu.import_master"), @"square.and.arrow.down", idle && !gRestartNeeded && !host, ^{ [weakSelf pick:1]; });
    UIAction *restore = item(T(@"launcher.menu.import_save"), @"tray.and.arrow.down", idle && !host, ^{ [weakSelf confirmSaveImport]; });
    UIAction *backup = item(T(@"launcher.menu.export_save"), @"square.and.arrow.up", idle && !host && FileSize([gSaves stringByAppendingPathComponent:@"game.db"]) > 0, ^{ [weakSelf exportSaves]; });
    UIAction *log = item(T(@"launcher.menu.log"), @"doc.text", YES, ^{ [weakSelf showLog]; });
    UIAction *exportLog = item(T(@"launcher.menu.export_log"), @"square.and.arrow.up.on.square", YES, ^{ [weakSelf exportLogs]; });
    UIAction *check = item(T(@"launcher.menu.check"), @"checkmark.shield", running, ^{ [weakSelf checkServer]; });
    UIAction *autoDeploy = item(AutoDeploy() ? T(@"launcher.menu.auto_deploy_on") : T(@"launcher.menu.auto_deploy_off"), @"bolt.circle", YES, ^{
        BOOL on = !AutoDeploy();
        [NSUserDefaults.standardUserDefaults setBool:on forKey:@"BunkerAutoDeploy"];
        gMessage = on ? Said(@"launcher.menu.auto_deploy_on_toast") : Said(@"launcher.menu.auto_deploy_off_toast");
        [weakSelf refresh];
    });
    NSMutableArray<UIAction *> *modes = [NSMutableArray array];
    for (NSArray *m in @[@[@"system", T(@"launcher.display.system"), @"circle.lefthalf.filled"], @[@"light", T(@"launcher.display.light"), @"sun.max"], @[@"dark", T(@"launcher.display.dark"), @"moon"]]) {
        NSString *mode = m[0];
        UIAction *choice = item(m[1], m[2], YES, ^{
            LTSetDisplayMode(mode);
        });
        if ([DisplayMode() isEqual:mode]) choice.state = UIMenuElementStateOn;
        [modes addObject:choice];
    }
    UIMenu *display = [UIMenu menuWithTitle:T(@"launcher.display.title") image:[UIImage systemImageNamed:@"circle.lefthalf.filled"] identifier:nil options:0 children:modes];
    UIAction *settings = item(T(@"launcher.menu.app_settings"), @"gear", YES, ^{
        [UIApplication.sharedApplication openURL:[NSURL URLWithString:UIApplicationOpenSettingsURLString] options:@{} completionHandler:nil];
    });
    UIAction *updates = item(T(@"launcher.ios.menu.check_updates"), @"arrow.down.circle", YES, ^{
        BOOL on = !UpdatesEnabled();
        [NSUserDefaults.standardUserDefaults setBool:on forKey:@"BunkerCheckUpdates"];
        if (on) [weakSelf checkForUpdate];
        [weakSelf refresh];
    });
    updates.state = UpdatesEnabled() ? UIMenuElementStateOn : UIMenuElementStateOff;
    UIAction *checkNow = item(T(@"launcher.menu.check_updates"), @"arrow.clockwise", YES, ^{ [weakSelf checkForUpdateNow]; });
    UIAction *help = item(T(@"launcher.menu.help"), @"questionmark.circle", YES, ^{ [weakSelf help]; });
    UIAction *about = item(T(@"launcher.menu.about"), @"info.circle", YES, ^{ [weakSelf about]; });
    return [UIMenu menuWithTitle:@"" children:@[
        [UIMenu menuWithTitle:@"" image:nil identifier:nil options:UIMenuOptionsDisplayInline children:@[design]],
        [UIMenu menuWithTitle:TUpper(T(@"launcher.main.lunar_tear")) image:nil identifier:nil options:UIMenuOptionsDisplayInline children:@[server, check, autoDeploy, where]],
        [UIMenu menuWithTitle:TUpper(T(@"launcher.menu.data")) image:nil identifier:nil options:UIMenuOptionsDisplayInline children:@[master, backup, restore]],
        [UIMenu menuWithTitle:TUpper(T(@"launcher.menu.support")) image:nil identifier:nil options:UIMenuOptionsDisplayInline children:@[log, exportLog, display, updates, checkNow, settings, help, about]],
    ]];
}
// Two rows: the message with WHAT'S NEW, then UPDATE (or WEB BUILDER when this
// app can't update itself), LATER and SKIP.
- (UIView *)updatePanelView {
    self.updateText = [self mono:@"" size:12 color:Ink()];
    UIButton *notes = [UIButton buttonWithType:UIButtonTypeCustom];
    [notes setAttributedTitle:Tracked([TUpper(T(@"launcher.main.whats_new")) stringByAppendingString:@" ›"], [UIFont boldSystemFontOfSize:11], Ink(), 1.3) forState:UIControlStateNormal];
    [notes addTarget:self action:@selector(openNotes) forControlEvents:UIControlEventTouchUpInside];
    [notes setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
    [notes setContentCompressionResistancePriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
    UIStackView *line = [[UIStackView alloc] initWithArrangedSubviews:@[self.updateText, notes]];
    line.alignment = UIStackViewAlignmentCenter;
    line.spacing = 8;
    self.updateButton = [self solid:TUpper(T(@"launcher.main.update")) action:@selector(updateTapped)];
    self.updateWeb = [self outline:TUpper(T(@"launcher.main.web_builder")) size:12 action:@selector(openWebBuilder)];
    self.updateLater = [self outline:TUpper(T(@"launcher.main.later")) size:12 action:@selector(updateLaterTapped)];
    self.updateSkip = [self outline:TUpper(T(@"launcher.main.skip")) size:12 action:@selector(updateSkipTapped)];
    UIStackView *actions = [[UIStackView alloc] initWithArrangedSubviews:@[self.updateButton, self.updateWeb, self.updateLater, self.updateSkip]];
    actions.spacing = 8;
    [self arrangeUpdateButtons];
    for (UIButton *b in @[self.updateButton, self.updateWeb, self.updateLater, self.updateSkip]) b.contentEdgeInsets = UIEdgeInsetsMake(0, 6, 0, 6);
    [self.updateButton.heightAnchor constraintEqualToConstant:44].active = YES;
    self.updatePanel = [self panel:@[line, actions]];
    self.updatePanel.hidden = YES;
    return self.updatePanel;
}
- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    [self refresh];
    if (!gUpdateChecked) { gUpdateChecked = YES; [self removeOldUpdates]; [self checkForUpdate]; }
}
/** IPAs built for an update that is now installed (or older) are deleted. */
- (void)removeOldUpdates {
    NSString *documents = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
    for (NSString *name in [NSFileManager.defaultManager contentsOfDirectoryAtPath:documents error:nil]) {
        if ([name hasPrefix:@"Bunker-"] && [name hasSuffix:@".ipa.partial"]) {  // a build iOS stopped part-way
            [NSFileManager.defaultManager removeItemAtPath:[documents stringByAppendingPathComponent:name] error:nil];
            continue;
        }
        if (![name hasPrefix:@"Bunker-"] || ![name hasSuffix:@".ipa"]) continue;
        NSString *version = [name substringWithRange:NSMakeRange(7, name.length - 11)];
        if (!VersionNewer(version, BunkerVersion())) [NSFileManager.defaultManager removeItemAtPath:[documents stringByAppendingPathComponent:name] error:nil];
    }
}
- (void)checkForUpdate {
    if (UpdatesEnabled()) [self fetchRelease];
}
/** Checks again now (from the menu), showing even a release the player skipped or put off. */
- (void)checkForUpdateNow {
    gUpdateLater = NO;
    SetSkippedVersion(@"");
    [self fetchRelease];
}
- (void)updateLaterTapped { gUpdateLater = YES; self.updatePanel.hidden = YES; [self refresh]; }
- (void)updateSkipTapped {
    if (self.available) SetSkippedVersion(self.available[@"version"]);
    self.updatePanel.hidden = YES;
    [self refresh];
}
- (void)fetchRelease {
    __weak typeof(self) weakSelf = self;
    // Offline, rate-limited or an unexpected reply: say nothing until the next launch.
    FetchJSON(LatestReleaseURL(), ^(NSDictionary *release) {
        NSString *tag = [release[@"tag_name"] isKindOfClass:NSString.class] ? release[@"tag_name"] : nil;
        NSString *version = [tag hasPrefix:@"v"] ? [tag substringFromIndex:1] : tag;
        if (!version || !VersionNewer(version, BunkerVersion())) return;
        NSMutableDictionary *urls = [NSMutableDictionary dictionary];
        for (NSDictionary *asset in [release[@"assets"] isKindOfClass:NSArray.class] ? release[@"assets"] : @[])
            if ([asset[@"name"] isKindOfClass:NSString.class] && [asset[@"browser_download_url"] isKindOfClass:NSString.class])
                urls[asset[@"name"]] = asset[@"browser_download_url"];
        if (!urls[@"update.json"]) return;
        FetchJSON(urls[@"update.json"], ^(NSDictionary *update) {
            if (!update) return;
            NSDictionary *assets = update[@"assets"];
            NSString *framework = urls[assets[@"iosFramework"][@"name"] ?: @""], *python = urls[assets[@"iosPython"][@"name"] ?: @""];
            NSString *offer = !framework || !python || ![InstalledBuild()[@"gamePatch"] isEqual:update[@"gamePatch"]] ? @"web" : @"update";
            // The notices come along only when the release's pack differs from the app's.
            NSDictionary *pack = NoticeAsset(assets);
            NSString *have = [NSBundle.mainBundle objectForInfoDictionaryKey:@"BunkerNotices"];
            NSString *notices = pack && ![pack[@"sha256"] isEqual:have] ? urls[pack[@"name"] ?: @""] : nil;
            NSDictionary *found = @{@"version": version, @"notes": release[@"html_url"] ?: kWebBuilder, @"update": update,
                                    @"framework": framework ?: @"", @"python": python ?: @"", @"notices": notices ?: @"", @"offer": offer};
            LTAppLog([NSString stringWithFormat:@"update: Bunker %@ offered (%@)", version, [offer isEqual:@"update"] ? @"in the app" : @"with the web builder"]);
            dispatch_async(dispatch_get_main_queue(), ^{ [weakSelf showRelease:found]; });
        });
    });
}
// UPDATE and WEB BUILDER twice as wide as LATER and SKIP, between the buttons shown. A hidden
// button in a stack has no width: tied to one, "twice LATER" either left no layout (the whole
// menu shrank to the panel's narrowest width) or, preferred, pulled LATER to nothing while
// UPDATE was hidden for the build (LATER's label over the frame, SKIP across the row).
- (void)arrangeUpdateButtons {
    if (self.updateWidths) [NSLayoutConstraint deactivateConstraints:self.updateWidths];
    NSMutableArray *wide = [NSMutableArray array], *narrow = [NSMutableArray array], *widths = [NSMutableArray array];
    for (UIButton *b in @[self.updateButton, self.updateWeb]) if (!b.hidden) [wide addObject:b];
    for (UIButton *b in @[self.updateLater, self.updateSkip]) if (!b.hidden) [narrow addObject:b];
    UIButton *unit = narrow.firstObject;
    if (unit) {
        for (UIButton *b in narrow) if (b != unit) [widths addObject:[b.widthAnchor constraintEqualToAnchor:unit.widthAnchor]];
        for (UIButton *b in wide) [widths addObject:[b.widthAnchor constraintEqualToAnchor:unit.widthAnchor multiplier:2]];
    } else if (wide.count == 2) {
        [widths addObject:[[wide[1] widthAnchor] constraintEqualToAnchor:[wide[0] widthAnchor]]];
    }
    self.updateWidths = widths;
    [NSLayoutConstraint activateConstraints:widths];
}
- (void)showRelease:(NSDictionary *)release {
    self.available = release;
    self.updatePanel.hidden = !self.updating && (gUpdateLater || [release[@"version"] isEqual:SkippedVersion()]);
    self.updateLater.hidden = self.updateSkip.hidden = self.updating;
    self.updateWeb.hidden = self.updating || [release[@"offer"] isEqual:@"update"];
    NSString *text = T(@"launcher.main.update_available", @"version", release[@"version"] ?: @"");
    if ([release[@"offer"] isEqual:@"web"]) text = [text stringByAppendingFormat:@"\n> %@", T(@"launcher.main.update_needs_web")];
    self.updateText.attributedText = Tracked(text, Mono(12), Ink(), 0.7);
    [self.updateButton setAttributedTitle:Tracked(TUpper(T(@"launcher.main.update")), [UIFont boldSystemFontOfSize:13], OnCommand(), 2) forState:UIControlStateNormal];
    self.updateButton.hidden = ![release[@"offer"] isEqual:@"update"];
    [self arrangeUpdateButtons];
    [self syncOverview];
}
- (void)updateMessage:(NSString *)text failed:(BOOL)failed {
    self.updateText.attributedText = Tracked(TSaid(text), Mono(12), failed ? Alert() : Ink(), 0.7);  // the build's progress: references
    [self syncOverview];
}
- (void)updateFailed:(NSString *)message {
    LTAppLog([NSString stringWithFormat:@"update to %@ failed: %@", self.available[@"version"], message]);
    self.updating = NO;
    [self showRelease:self.available];
    self.updateWeb.hidden = NO;  // the message points there
    [self arrangeUpdateButtons];
    // Python errors end with " (file.py:line)"; the player needs only the message.
    NSRange where = [message rangeOfString:@" \\([A-Za-z_]+\\.py:[0-9]+\\)$" options:NSRegularExpressionSearch];
    if (where.location != NSNotFound) message = [message substringToIndex:where.location];
    [self updateMessage:[T(@"launcher.main.update_available", @"version", self.available[@"version"] ?: @"") stringByAppendingFormat:@"\n> %@", TSaid(message)] failed:YES];
}
- (void)openNotes { if (self.available) [UIApplication.sharedApplication openURL:[NSURL URLWithString:self.available[@"notes"]] options:@{} completionHandler:nil]; }
- (void)openWebBuilder { [UIApplication.sharedApplication openURL:[NSURL URLWithString:kWebBuilder] options:@{} completionHandler:nil]; }
- (void)updateTapped {
    if (!self.available || self.updating) return;
    NSURL *home = [NSURL fileURLWithPath:NSHomeDirectory()];
    NSNumber *free = nil;
    [home getResourceValue:&free forKey:NSURLVolumeAvailableCapacityForImportantUsageKey error:nil];
    // The IPA is stored uncompressed (fast to build): about 530 MB, plus the downloads.
    NSDictionary *assets = self.available[@"update"][@"assets"];
    BOOL notices = [self.available[@"notices"] length] > 0;
    long long need = 700LL * 1048576 + (notices ? 2 * [NoticeAsset(assets)[@"size"] longLongValue] : 0);
    if (free && free.longLongValue < need) { [self updateFailed:T(@"launcher.update.no_space", @"size", TSize(need))]; return; }
    self.updating = YES;
    // Nothing to choose once it has started: the buttons come back only if it fails (updateFailed).
    self.updateButton.hidden = self.updateWeb.hidden = self.updateLater.hidden = self.updateSkip.hidden = YES;
    [self arrangeUpdateButtons];
    LTAppLog([NSString stringWithFormat:@"update: downloading Bunker %@", self.available[@"version"]]);
    NSString *work = [NSTemporaryDirectory() stringByAppendingPathComponent:@"update"];
    [NSFileManager.defaultManager removeItemAtPath:work error:nil];
    [NSFileManager.defaultManager createDirectoryAtPath:work withIntermediateDirectories:YES attributes:nil error:nil];
    NSMutableArray *parts = [@[@[self.available[@"framework"], [work stringByAppendingPathComponent:@"framework.zip"], assets[@"iosFramework"][@"size"] ?: @0],
                               @[self.available[@"python"], [work stringByAppendingPathComponent:@"python.zip"], assets[@"iosPython"][@"size"] ?: @0]] mutableCopy];
    long long total = [assets[@"iosFramework"][@"size"] longLongValue] + [assets[@"iosPython"][@"size"] longLongValue];
    if (notices) {
        [parts addObject:@[self.available[@"notices"], [work stringByAppendingPathComponent:@"notices.zip"], NoticeAsset(assets)[@"size"] ?: @0]];
        total += [NoticeAsset(assets)[@"size"] longLongValue];
    }
    [self download:parts index:0 done:0 total:total then:^(NSString *error) {
        if (error.length) { [NSFileManager.defaultManager removeItemAtPath:work error:nil]; [self updateFailed:error]; return; }
        [self buildUpdate:work];
    }];
}
/** Downloads parts in turn (url, target, size), showing the percentage. */
- (void)download:(NSArray *)parts index:(NSUInteger)index done:(long long)done total:(long long)total then:(void (^)(NSString *error))then {
    if (index == parts.count) { then(@""); return; }
    NSArray *part = parts[index];
    __weak typeof(self) weakSelf = self;
    NSURLSessionDownloadTask *task = [NSURLSession.sharedSession downloadTaskWithURL:[NSURL URLWithString:part[0]] completionHandler:^(NSURL *location, NSURLResponse *response, NSError *error) {
        NSInteger status = [response isKindOfClass:NSHTTPURLResponse.class] ? ((NSHTTPURLResponse *)response).statusCode : 0;
        NSError *move = nil;
        if (!error && status == 200) [NSFileManager.defaultManager moveItemAtURL:location toURL:[NSURL fileURLWithPath:part[1]] error:&move];
        dispatch_async(dispatch_get_main_queue(), ^{
            if (error || status != 200 || move) { then(error ? error.localizedDescription : T(@"launcher.ios.update.download_failed", @"status", @(status).stringValue)); return; }
            [weakSelf download:parts index:index + 1 done:done + [part[2] longLongValue] total:total then:then];
        });
    }];
    [task resume];
    [NSTimer scheduledTimerWithTimeInterval:0.5 repeats:YES block:^(NSTimer *timer) {
        if (task.state != NSURLSessionTaskStateRunning) { [timer invalidate]; return; }
        long long got = done + task.countOfBytesReceived;
        [weakSelf updateMessage:total > 0 ? T(@"launcher.update.downloading_percent", @"percent", TNumber(MIN(99LL, got * 100 / total))) : T(@"launcher.update.downloading") failed:NO];
    }];
}
- (void)buildUpdate:(NSString *)work {
    NSDictionary *assets = self.available[@"update"][@"assets"];
    NSString *documents = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
    NSString *output = [documents stringByAppendingPathComponent:[NSString stringWithFormat:@"Bunker-%@.ipa", self.available[@"update"][@"version"]]];
    __weak typeof(self) weakSelf = self;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        BOOL notices = [weakSelf.available[@"notices"] length] > 0;
        NSString *error = LTBuildUpdate(NSBundle.mainBundle.bundlePath, [work stringByAppendingPathComponent:@"framework.zip"], [work stringByAppendingPathComponent:@"python.zip"],
            assets[@"iosFramework"][@"sha256"] ?: @"", assets[@"iosPython"][@"sha256"] ?: @"",
            notices ? [work stringByAppendingPathComponent:@"notices.zip"] : @"", notices ? NoticeAsset(assets)[@"sha256"] : @"", output, ^(NSString *text) {
                LTAppLog([@"update: " stringByAppendingString:text]);
                dispatch_async(dispatch_get_main_queue(), ^{ [weakSelf updateMessage:text failed:NO]; });
            });
        [NSFileManager.defaultManager removeItemAtPath:work error:nil];
        dispatch_async(dispatch_get_main_queue(), ^{
            if (error.length) { [NSFileManager.defaultManager removeItemAtPath:output error:nil]; [weakSelf updateFailed:error]; return; }
            [weakSelf shareUpdate:output];
        });
    });
}
/** Hands the IPA to SideStore, AltStore, AirDrop or Files. */
- (void)shareUpdate:(NSString *)ipa {
    LTAppLog([NSString stringWithFormat:@"update: %@ built", ipa.lastPathComponent]);
    self.updating = NO;
    [self updateMessage:[T(@"launcher.ios.update.in_files", @"file", ipa.lastPathComponent, @"device", UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomPad ? @"iPad" : @"iPhone") stringByAppendingFormat:@"\n> %@", T(@"launcher.ios.update.install_with")] failed:NO];
    UIActivityViewController *share = [[UIActivityViewController alloc] initWithActivityItems:@[[NSURL fileURLWithPath:ipa]] applicationActivities:nil];
    share.popoverPresentationController.sourceView = self.updateText;
    share.popoverPresentationController.sourceRect = self.updateText.bounds;
    [self presentViewController:share animated:YES completion:nil];
}
- (void)alert:(NSString *)title message:(NSString *)message {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:title message:message preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.close") style:UIAlertActionStyleCancel handler:nil]];
    [self presentViewController:alert animated:YES completion:nil];
}
- (void)help {
    [self alert:T(@"launcher.menu.help") message:
        [NSString stringWithFormat:@"%@\n\n%@\n\n%@", OpenTip(), T(@"launcher.ios.main.backup_tip"), ReconnectTip()]];
}
- (void)about {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:@"Bunker"
        message:[NSString stringWithFormat:@"%@\n\n%@\n%@\n\n%@", [@[T(@"launcher.about.version", @"version", BunkerVersion()), T(@"launcher.about.tagline"), T(@"launcher.about.created", @"author", @"veritr1x", @"site", @"github.com/veritr1x/bunker")] componentsJoinedByString:@"\n"], TUpper(T(@"launcher.about.credits")),
            [@[T(@"launcher.about.credit_lunar_tear"), @"MIT License · Copyright 2026 Ilya Groshev.", T(@"launcher.about.credit_lunar_scripts"), T(@"launcher.about.credit_lunar_base"), T(@"launcher.about.credit_patcher"), T(@"launcher.about.credit_threejs")] componentsJoinedByString:@"\n"], T(@"launcher.about.disclaimer")]
        preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"launcher.about.open_github") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) {
        [UIApplication.sharedApplication openURL:[NSURL URLWithString:@"https://github.com/veritr1x/bunker"] options:@{} completionHandler:nil];
    }]];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.close") style:UIAlertActionStyleCancel handler:nil]];
    [self presentViewController:alert animated:YES completion:nil];
}
- (void)busy:(NSString *)message work:(NSString *(^)(void))work done:(void (^)(NSString *error))done {
    gMessage = message;
    [self.spinner startAnimating];
    [self refresh];
    dispatch_async(gQueue, ^{
        NSString *error = work();
        dispatch_async(dispatch_get_main_queue(), ^{
            [self.spinner stopAnimating];
            gMessage = error.length ? error : @"";
            [self refresh];
            if (done) done(error);
        });
    });
}
- (void)openTools { [self openToolsAt:@"/"]; }
- (void)openToolsAt:(NSString *)destination {
    NSString *host = LTServerHost();
    // A Lunar Tear server has no Pod Programs: this device's own open, over the copy of the save the forwarder
    // keeps, when its game files are here (android_lunar.py); else the forwarder's page stands in for them.
    BOOL lunar = host && LTServerIsLunarTear() && HasCatalog() && FileSize(MasterPath()) > 0;
    if (host && !lunar) {
        if ([host containsString:@"~"]) destination = nil;  // a shared server's page asks for the player first
        // The computer's Pod Programs, through the forwarder: nothing here stops, and no Python starts. Its pages
        // take no cookie (desktop_runtime.py --listen), so any token will do.
        __weak typeof(self) weakSelf = self;
        __block __weak UIViewController *tools = nil;
        UIViewController *browser = LTToolsBrowser(LTServerPage(8090), @"-", destination, ^{ [weakSelf dismissViewControllerAnimated:YES completion:nil]; }, ^(NSString *path) {
            if (tools) [weakSelf openArchiveAt:path from:tools];
        });
        tools = browser;
        [self presentViewController:browser animated:YES completion:nil];
        return;
    }
    gToolsOpen = YES;
    // With the game running, Pod Programs opens beside it; the first change that
    // needs the game closed stops it then (LunarToolsCloseGame). On a Lunar Tear server nothing here is ever
    // stopped: the forwarder plays on, and no page changes a save of this device.
    BOOL live = lunar || Running();
    gToolsBesideGame = live;
    gToolsPaused = NO;
    gToolsBackedUp = NO;
    __block NSString *url = nil, *token = nil;
    NSString *original = [[NSBundle bundleForClass:self.class] pathForResource:@"original-master" ofType:@"bin.e"];
    [self busy:live ? Said(@"launcher.detail.opening_tools") : Said(@"launcher.ios.busy.stopping") work:^NSString *{
        if (!live) {
            LunarStop();
            NSString *error = TakeString(LunarPrepareBackup((char *)gSaves.fileSystemRepresentation));
            if (error.length) return error;
        }
        return LTToolsStart(lunar ? [gSaves stringByAppendingPathComponent:@"lunar-tear"] : gSaves, gServerRoot, ToolsRoot(), original,
                            lunar ? LTServerPage(8090) : @"", &url, &token, ^(NSString *text) {
            dispatch_async(dispatch_get_main_queue(), ^{ gMessage = text; [self refresh]; });
        });
    } done:^(NSString *error) {
        if (error.length) {
            // Nothing was edited, so the game can carry on.
            gToolsOpen = NO;
            gToolsBesideGame = NO;
            gMessage = Said(@"launcher.ios.tools.could_not_open", @"error", TSaid(error));
            if (!live) dispatch_async(gQueue, ^{ StartServer(); dispatch_async(dispatch_get_main_queue(), ^{ [self refresh]; }); });
            [self refresh];
            return;
        }
        gMessage = @"";  // The POD PROGRAMS OPEN chip says it.
        [self refresh];
        __weak typeof(self) weakSelf = self;
        __block __weak UIViewController *tools = nil;
        UIViewController *browser = LTToolsBrowser(url, token, destination, ^{ [weakSelf closeTools]; }, ^(NSString *path) {
            // A timeline bar: the Archive opens over Pod Programs, and closing it returns there.
            if (tools) [weakSelf openArchiveAt:path from:tools];
        });
        tools = browser;
        [self presentViewController:browser animated:YES completion:nil];
    }];
}
- (void)openArchive {
    [self openArchiveAt:nil from:self];
}
// The Archive, on its home page or a timeline link's page, over the launcher or Pod Programs.
- (void)openArchiveAt:(NSString *)path from:(UIViewController *)presenter {
    // The computer's Archive, as Pod Programs. A Lunar Tear server has none: this device's own, once its game
    // files are here; without them the forwarder's page says so.
    if (LTServerHost() && !(LTServerIsLunarTear() && HasCatalog() && FileSize(MasterPath()) > 0)) {
        __weak UIViewController *from = presenter;
        __weak typeof(self) weakSelf = self;
        [presenter presentViewController:LTArchiveBrowser(LTServerPage(8091), @"-", path, ^(BOOL programs) {
            [from dismissViewControllerAnimated:YES completion:^{
                if (programs && from == weakSelf && weakSelf.pods.enabled) [weakSelf openTools];
            }];
        }) animated:YES completion:nil];
        return;
    }
    __block NSString *url = nil, *token = nil;
    NSString *root = ArchiveRoot();
    self.archive.enabled = NO;
    self.archiveLink.enabled = NO;
    [self busy:Said(@"launcher.archive.opening") work:^NSString *{
        return LTArchiveStart(gServerRoot, root, &url, &token, ^(NSString *text) {
            dispatch_async(dispatch_get_main_queue(), ^{ gMessage = text; [self refresh]; });
        });
    } done:^(NSString *error) {
        if (error.length) {
            gMessage = Said(@"launcher.ios.archive.could_not_open", @"error", TSaid(error));
            [self refresh];
            return;
        }
        // Closing stops the Archive's server: it shares the game's memory, and the index makes reopening quick.
        __weak typeof(self) weakSelf = self;
        __weak UIViewController *from = presenter;
        [presenter presentViewController:LTArchiveBrowser(url, token, path, ^(BOOL programs) {
            [from dismissViewControllerAnimated:YES completion:^{
                [weakSelf busy:Said(@"launcher.ios.busy.closing_archive") work:^NSString *{ return LTArchiveStop(); } done:^(NSString *error) {
                    [weakSelf refresh];
                    if (programs && from == weakSelf && !error.length && weakSelf.pods.enabled) [weakSelf openTools];
                }];
            }];
        }) animated:YES completion:nil];
    }];
}
- (void)closeTools {
    LTTextsRecheck();  // a language chosen in Pod Programs, maybe within the last second
    [self dismissViewControllerAnimated:YES completion:nil];
    [self busy:Said(@"launcher.tools.closing") work:^NSString *{ return LTToolsStop(); } done:^(NSString *error) {
        gToolsOpen = NO;
        // The game restarts only when a change closed it; otherwise it plays on.
        if (!gToolsBesideGame) gRestartNeeded = YES;
        gToolsBesideGame = NO;
        gMessage = error.length ? Said(@"launcher.ios.tools.closed_with_error", @"error", TSaid(error)) : @"";
        [self refresh];
        [self reloadOverview];
    }];
}
- (void)quitGame {
    // Restarting is the only way to drop the game's copy of the old save.
    exit(0);
}
- (void)stopServer {
    [self busy:Said(@"launcher.ios.busy.stopping") work:^NSString *{ LunarStop(); return @""; } done:^(NSString *error) {
        gMessage = @"";  // The STANDING BY chip says it.
        [self refresh];
    }];
}
// Replaces the master data with a picked file once it is checked; a refused
// file leaves the master data and the server as they were. Stops the server
// first. Returns "" or an error. Not on the main thread: it calls Go.
static NSString *ImportMaster(NSURL *picked) {
    BOOL scoped = [picked startAccessingSecurityScopedResource];
    NSString *pending = [MasterPath() stringByAppendingString:@".import"];
    NSFileManager *files = NSFileManager.defaultManager;
    [files removeItemAtPath:pending error:nil];
    NSError *error = nil;
    BOOL copied = [files copyItemAtURL:picked toURL:[NSURL fileURLWithPath:pending] error:&error];
    if (scoped) [picked stopAccessingSecurityScopedResource];
    if (!copied) return error.localizedDescription;
    NSString *refused = TakeString(LunarCheckMaster((char *)pending.fileSystemRepresentation, (char *)picked.lastPathComponent.UTF8String));
    if (refused.length) { [files removeItemAtPath:pending error:nil]; return refused; }
    LunarStop();
    [files createDirectoryAtPath:MasterPath().stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
    if (rename(pending.fileSystemRepresentation, MasterPath().fileSystemRepresentation) != 0) return Said(@"launcher.ios.files.master_not_replaced");
    return @"";
}
// After master data is imported here (⋮ menu, or LUNAR_IMPORT_MASTER): its layers, Mods › Challenges and the
// language pack's texts (ios_runtime.layer_game_data), as Pod Programs adds them. A failure is logged; the
// imported data stays as it is and the game still starts.
static void LayerImportedMaster(void) {
    if (!LTToolsAvailable()) return;
    NSString *original = [[NSBundle bundleForClass:LTLauncherViewController.class] pathForResource:@"original-master" ofType:@"bin.e"];
    NSString *layered = LTLayerGameData(gSaves, gServerRoot, ToolsRoot(), original);
    NSLog(@"[LunarTear] game data layers after the import: %@", layered.length ? TInEnglish(layered) : @"ok");
}
// Master data's files end in .bin.e: only those can be chosen to import it.
static UTType *MasterType(void) {
    return [UTType typeWithFilenameExtension:@"e" conformingToType:UTTypeData] ?: UTTypeData;
}
- (void)pick:(NSInteger)mode {
    self.pickerMode = mode;
    NSArray<UTType *> *types = mode == 0 || mode == 4 ? @[UTTypeFolder] : mode == 5 ? @[UTTypeArchive, UTTypeData]
        : mode == 3 ? @[UTTypeZIP, UTTypeData] : mode == 1 ? @[MasterType()] : @[UTTypeItem];
    UIDocumentPickerViewController *picker = [[UIDocumentPickerViewController alloc] initForOpeningContentTypes:types];
    picker.delegate = self;
    picker.allowsMultipleSelection = NO;
    [self presentViewController:picker animated:YES completion:nil];
}
- (void)importMaster:(NSURL *)picked {
    [self busy:Said(@"launcher.ios.busy.importing_master") work:^NSString *{
        NSString *error = ImportMaster(picked);
        if (error.length) return error;
        LayerImportedMaster();
        return StartServer();
    } done:^(NSString *error) {
        if (!error.length) { gMessage = Said(@"launcher.ios.main.master_imported"); [self refresh]; [self reloadOverview]; }
    }];
}
- (void)confirmSaveImport {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:T(@"launcher.save_import.title")
        message:T(@"launcher.ios.save_import.message")
        preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.cancel") style:UIAlertActionStyleCancel handler:nil]];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"launcher.save_import.choose") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) { [self pick:3]; }]];
    [self presentViewController:alert animated:YES completion:nil];
}
- (void)importSave:(NSURL *)picked {
    BOOL wasRunning = Running();
    [self busy:Said(@"launcher.ios.busy.importing_save") work:^NSString *{
        // Copy it first: the picked file may live in iCloud or on a USB drive.
        NSString *copy = [NSTemporaryDirectory() stringByAppendingPathComponent:@"save-import"];
        NSFileManager *files = NSFileManager.defaultManager;
        [files removeItemAtPath:copy error:nil];
        BOOL scoped = [picked startAccessingSecurityScopedResource];
        NSError *error = nil;
        BOOL copied = [files copyItemAtURL:picked toURL:[NSURL fileURLWithPath:copy] error:&error];
        if (scoped) [picked stopAccessingSecurityScopedResource];
        if (!copied) return error.localizedDescription;
        LunarStop();  // Saves must be closed before they are replaced.
        NSString *failure = TakeString(LunarImportSaves((char *)gSaves.fileSystemRepresentation, (char *)copy.fileSystemRepresentation));
        [files removeItemAtPath:copy error:nil];
        return failure;
    } done:^(NSString *error) {
        if (error.length) {
            // Nothing was replaced, so the game can carry on.
            if (wasRunning) dispatch_async(gQueue, ^{ StartServer(); dispatch_async(dispatch_get_main_queue(), ^{ [self refresh]; }); });
            return;
        }
        // The game still holds the old player's data until it restarts.
        gRestartNeeded = YES;
        gMessage = Said(@"launcher.ios.main.save_imported");
        [self refresh];
        [self reloadOverview];
    }];
}
- (void)exportSaves {
    __block NSURL *archive = nil;
    BOOL wasRunning = Running();
    [self busy:Said(@"launcher.ios.busy.preparing_backup") work:^NSString *{
        LunarStop();  // Flush the databases before copying them.
        NSString *error = TakeString(LunarPrepareBackup((char *)gSaves.fileSystemRepresentation));
        NSFileManager *files = NSFileManager.defaultManager;
        NSDateFormatter *format = [NSDateFormatter new];
        format.dateFormat = @"yyyyMMdd-HHmm";
        format.locale = [NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
        NSString *name = [@"lunar-tear-saves-" stringByAppendingString:[format stringFromDate:NSDate.date]];
        NSString *folder = [NSTemporaryDirectory() stringByAppendingPathComponent:name];
        if (!error.length) {
            [files removeItemAtPath:folder error:nil];
            [files createDirectoryAtPath:folder withIntermediateDirectories:YES attributes:nil error:nil];
            for (NSString *file in @[@"game.db", @"auth.db", @"auth.key", @"external-checkpoints.json"]) {
                NSString *source = [gSaves stringByAppendingPathComponent:file];
                if ([files fileExistsAtPath:source]) [files copyItemAtPath:source toPath:[folder stringByAppendingPathComponent:file] error:nil];
            }
            [[T(@"launcher.files.backup_readme") stringByAppendingString:@"\n"]
                writeToFile:[folder stringByAppendingPathComponent:@"README.txt"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
            // Reading a folder "for uploading" makes Foundation produce a ZIP of it.
            __block NSString *zipError = nil;
            NSError *coordination = nil;
            [[NSFileCoordinator new] coordinateReadingItemAtURL:[NSURL fileURLWithPath:folder] options:NSFileCoordinatorReadingForUploading error:&coordination byAccessor:^(NSURL *zipped) {
                NSURL *target = [NSURL fileURLWithPath:[folder stringByAppendingPathExtension:@"zip"]];
                [files removeItemAtURL:target error:nil];
                NSError *copyError = nil;
                if ([files copyItemAtURL:zipped toURL:target error:&copyError]) archive = target;
                else zipError = copyError.localizedDescription;
            }];
            [files removeItemAtPath:folder error:nil];
            error = coordination.localizedDescription ?: zipError ?: @"";
        }
        NSString *restart = wasRunning ? StartServer() : @"";
        return error.length ? error : restart;
    } done:^(NSString *error) {
        if (error.length || !archive) return;
        self.pickerMode = 2;
        UIDocumentPickerViewController *picker = [[UIDocumentPickerViewController alloc] initForExportingURLs:@[archive] asCopy:YES];
        picker.delegate = self;
        [self presentViewController:picker animated:YES completion:nil];
    }];
}
- (void)exportLogs {
    NSDateFormatter *format = [NSDateFormatter new];
    format.dateFormat = @"yyyyMMdd-HHmm";
    format.locale = [NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
    NSString *target = [NSTemporaryDirectory() stringByAppendingPathComponent:
        [NSString stringWithFormat:@"lunar-tear-log-%@.zip", [format stringFromDate:NSDate.date]]];
    UIDevice *device = UIDevice.currentDevice;
    NSDictionary *bundle = NSBundle.mainBundle.infoDictionary;
    NSString *info = [NSString stringWithFormat:@"Bunker %@, bundle %@ %@\n%@ %@\nPort offset %@",
        BunkerVersion(),
        NSBundle.mainBundle.bundleIdentifier, bundle[@"CFBundleShortVersionString"], device.systemName, device.systemVersion,
        bundle[@"LunarPortOffset"] ?: @0];
    NSString *library = NSSearchPathForDirectoriesInDomains(NSLibraryDirectory, NSUserDomainMask, YES).firstObject;
    dispatch_async(gQueue, ^{
        NSString *error = TakeString(LunarExportAppLogs((char *)LogFolder().fileSystemRepresentation,
            (char *)Documents().fileSystemRepresentation, (char *)ToolsRoot().fileSystemRepresentation,
            (char *)library.fileSystemRepresentation, (char *)target.fileSystemRepresentation, (char *)info.UTF8String, -1));
        dispatch_async(dispatch_get_main_queue(), ^{
            if (error.length) { [self alert:T(@"launcher.log.export_failed") message:TSaid(error)]; return; }
            self.pickerMode = 6;
            UIDocumentPickerViewController *picker = [[UIDocumentPickerViewController alloc] initForExportingURLs:@[[NSURL fileURLWithPath:target]] asCopy:YES];
            picker.delegate = self;
            [self presentViewController:picker animated:YES completion:nil];
        });
    });
}
- (void)close {
    if ([LTServerHost() containsString:@"~"] &&
        ![NSFileManager.defaultManager fileExistsAtPath:[gSaves stringByAppendingPathComponent:@"remote-player.ready"]]) {
        [self openToolsAt:nil];
        return;
    }
    gMessage = @"";
    HideLauncher();
}
- (void)retry {
    self.check.enabled = NO;
    [self.spinner startAnimating];
    gMessage = Said(@"launcher.ios.busy.starting");
    [self refresh];
    dispatch_async(gQueue, ^{
        NSString *error = StartServer();
        dispatch_async(dispatch_get_main_queue(), ^{
            [self.spinner stopAnimating];
            self.check.enabled = YES;
            gMessage = error.length ? error : @"";
            [self refresh];
            if (!error.length) [self dismiss];
        });
    });
}
- (void)chooseOrCancel {
    if (gImporting) { gCancelImport = YES; gMessage = Said(@"launcher.ios.busy.cancelling"); [self refresh]; return; }
    // The same three choices as on Android.
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:T(@"launcher.files_dialog.title")
        message:[NSString stringWithFormat:@"%@\n%@", T(@"launcher.ios.files_dialog.copy_space"), T(@"launcher.ios.files_dialog.in_place_space")]
        preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"launcher.ios.files_dialog.copy") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) { [self pick:0]; }]];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"launcher.ios.files_dialog.in_place") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) { [self pick:4]; }]];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"launcher.files_dialog.archive") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) { [self pick:5]; }]];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"launcher.files_dialog.link") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) { [self askLink]; }]];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.cancel") style:UIAlertActionStyleCancel handler:nil]];
    [self presentViewController:alert animated:YES completion:nil];
}
// Downloads the game files from a pasted link. The last link is offered again,
// so a stopped download continues. The clipboard is not read: iOS would ask.
- (void)askLink {
    // A stopped download's kept part is said here, where continuing it is chosen.
    long long kept = LinkPartial();
    NSString *hint = kept > 0 ? [NSString stringWithFormat:@"%@\n\n%@", T(@"launcher.files_dialog.link_hint"), T(@"launcher.files.link_partial", @"size", TSize(kept))] : T(@"launcher.files_dialog.link_hint");
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:T(@"launcher.files_dialog.link_title")
        message:hint preferredStyle:UIAlertControllerStyleAlert];
    [alert addTextFieldWithConfigurationHandler:^(UITextField *field) {
        field.text = [NSUserDefaults.standardUserDefaults stringForKey:@"BunkerGameFilesLink"];
        field.placeholder = @"https://";
        field.keyboardType = UIKeyboardTypeURL;
        field.autocapitalizationType = UITextAutocapitalizationTypeNone;
        field.autocorrectionType = UITextAutocorrectionTypeNo;
        field.clearButtonMode = UITextFieldViewModeAlways;
    }];
    __weak UIAlertController *weakAlert = alert;
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.cancel") style:UIAlertActionStyleCancel handler:nil]];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"launcher.files_dialog.download") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) {
        NSString *link = [weakAlert.textFields.firstObject.text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
        NSString *lower = link.lowercaseString;
        if (![lower hasPrefix:@"http://"] && ![lower hasPrefix:@"https://"]) {
            [self alert:T(@"launcher.files_dialog.link_title") message:T(@"launcher.files.bad_link")];
            return;
        }
        [NSUserDefaults.standardUserDefaults setObject:link forKey:@"BunkerGameFilesLink"];
        [self startImport:nil link:NO url:link];
    }]];
    [self presentViewController:alert animated:YES completion:nil];
}
- (void)documentPicker:(UIDocumentPickerViewController *)controller didPickDocumentsAtURLs:(NSArray<NSURL *> *)urls {
    NSURL *picked = urls.firstObject;
    if (self.pickerMode == 2) {
        gMessage = Said(@"launcher.detail.backup_saved");
        [self refresh];
        return;
    }
    if (self.pickerMode == 6) { [self alert:T(@"launcher.log.exported") message:T(@"launcher.ios.log.exported_info")]; return; }
    if (self.pickerMode == 1) { if (picked) [self importMaster:picked]; return; }
    if (self.pickerMode == 3) { if (picked) [self importSave:picked]; return; }
    if (!picked || gImporting) return;
    // A folder already in NieR's own files is moved in either case, which is instant.
    NSString *documents = [gServerRoot.stringByResolvingSymlinksInPath stringByAppendingString:@"/"];
    BOOL link = self.pickerMode == 4 && ![picked.URLByResolvingSymlinksInPath.path hasPrefix:documents];
    [self startImport:picked link:link];
}
- (void)startImport:(NSURL *)picked link:(BOOL)link { [self startImport:picked link:link url:nil]; }
// url: download from a link instead of the picked folder or archive.
- (void)startImport:(NSURL *)picked link:(BOOL)link url:(NSString *)url {
    if (gImporting) return;
    gImporting = YES;
    gCancelImport = NO;
    gImportFraction = -1;
    gMessage = url ? Said(@"launcher.ios.files.link_keep_open") : Said(@"launcher.ios.main.keep_open");
    [self.spinner startAnimating];
    [self refresh];
    UIApplication *app = UIApplication.sharedApplication;
    app.idleTimerDisabled = YES;  // A 20 GB copy takes several minutes.
    __block UIBackgroundTaskIdentifier task = [app beginBackgroundTaskWithName:@"Lunar Tear import" expirationHandler:^{
        gCancelImport = YES;
        [app endBackgroundTask:task];
        task = UIBackgroundTaskInvalid;
    }];
    dispatch_async(gQueue, ^{
        void (^progress)(NSString *) = ^(NSString *text) {
            dispatch_async(dispatch_get_main_queue(), ^{ gMessage = text; [self refresh]; });
        };
        NSString *error;
        if (url) error = ImportGoLink(url, progress);
        else {
            // Another source replaces a stopped link download, whose files would only take space.
            [NSFileManager.defaultManager removeItemAtPath:DownloadStagePath() error:nil];
            error = link ? LinkAssets(picked, progress) : ImportAssets(picked, progress);
        }
        if (!error.length) error = StartServer();
        dispatch_async(dispatch_get_main_queue(), ^{
            gImporting = NO;
            app.idleTimerDisabled = NO;
            if (task != UIBackgroundTaskInvalid) { [app endBackgroundTask:task]; task = UIBackgroundTaskInvalid; }
            [self.spinner stopAnimating];
            // A link download's problem goes in a popup, not in the line under Deploy.
            gMessage = url && error.length ? @"" : error;
            [self refresh];
            if (!error.length) [self reloadOverview];
            if (url && error.length) [self alert:T(@"launcher.files_dialog.link_title") message:TSaid(error)];
            else if (!error.length) [self dismiss];
        });
    });
}
- (void)dismiss {
    // Unity's first attempts may have failed while files were missing.
    // Closing and reopening the game retries cleanly from the title screen.
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:T(@"launcher.ios.main.running_title")
        message:ReconnectTip() preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.ok") style:UIAlertActionStyleDefault handler:^(UIAlertAction *action) {
        HideLauncher();
    }]];
    [self presentViewController:alert animated:YES completion:nil];
}
// Shows whether the game can reach this server on each of its ports.
- (void)checkServer {
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSString *report = TakeString(LunarSelfTest());
        NSDictionary *r = [NSJSONSerialization JSONObjectWithData:[report dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
        NSMutableString *text = [NSMutableString string];
        for (NSDictionary *c in r[@"checks"]) {
            [text appendFormat:@"%@ %@\n", [c[@"ok"] boolValue] ? @"✓" : @"✗", T(@"launcher.check.port", @"name", c[@"name"] ?: @"", @"port", [c[@"port"] description] ?: @"")];
            if (![c[@"ok"] boolValue]) [text appendFormat:@"   %@\n", c[@"detail"]];
        }
        dispatch_async(dispatch_get_main_queue(), ^{
            [self alert:[r[@"ok"] boolValue] ? T(@"launcher.check.ok") : T(@"launcher.check.failed")
                message:[text stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet]];
        });
    });
}
- (void)showLog {
    NSString *logs = Status()[@"logs"];
    UIViewController *viewer = [UIViewController new];
    UITextView *text = [UITextView new];
    text.editable = NO;
    text.font = [UIFont monospacedSystemFontOfSize:12 weight:UIFontWeightRegular];
    text.text = logs.length ? logs : T(@"launcher.ios.log.empty");
    viewer.view = text;
    viewer.title = T(@"launcher.menu.log");
    UINavigationController *navigation = [[UINavigationController alloc] initWithRootViewController:viewer];
    viewer.navigationItem.rightBarButtonItem = [[UIBarButtonItem alloc] initWithBarButtonSystemItem:UIBarButtonSystemItemDone target:self action:@selector(closeLog)];
    [self presentViewController:navigation animated:YES completion:nil];
}
- (void)closeLog { [self dismissViewControllerAnimated:YES completion:nil]; }
@end

static void ShowLauncher(void);

// The game's own Bunker button (bunker_button.c, called on Unity's thread,
// which is the main thread): the launcher, as the gesture and ⌘B open it.
void LTOpenBunker(void) {
    dispatch_async(dispatch_get_main_queue(), ^{ gMessage = @""; ShowLauncher(); });
}

// What the menu and its screens allow: any way up on an iPad, not upside down on an iPhone.
UIInterfaceOrientationMask LTMenuOrientations(void) {
    return UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomPad ? UIInterfaceOrientationMaskAll : UIInterfaceOrientationMaskAllButUpsideDown;
}
// After the menu opens or closes, the screen on top decides which way up the app
// is: the menu turns with the device, the game goes back on its side.
static void RecheckOrientation(void) {
    if (@available(iOS 16.0, *)) {
        for (UIScene *scene in UIApplication.sharedApplication.connectedScenes) {
            if (![scene isKindOfClass:UIWindowScene.class]) continue;
            for (UIWindow *window in ((UIWindowScene *)scene).windows) [window.rootViewController setNeedsUpdateOfSupportedInterfaceOrientations];
        }
    } else {
        [UIViewController attemptRotationToDeviceOrientation];
    }
}
// A presented controller can still report the OS palette in viewDidLoad.
// Seed its first request from the preference and the launcher's window.
NSString *LTDisplayTheme(void) {
    UIUserInterfaceStyle style = DisplayStyle();
    if (style == UIUserInterfaceStyleUnspecified) style = gWindow.traitCollection.userInterfaceStyle;
    return style == UIUserInterfaceStyleDark ? @"dark" : @"light";
}

void LTSetDisplayMode(NSString *mode) {
    [NSUserDefaults.standardUserDefaults setObject:mode forKey:@"LunarDisplay"];
    gWindow.overrideUserInterfaceStyle = DisplayStyle();
    [(LTLauncherViewController *)gWindow.rootViewController refresh];
}

static __weak UIWindow *gGameWindow;  // key before the menu opened
static UIWindow *KeyWindow(void) {
    for (UIScene *scene in UIApplication.sharedApplication.connectedScenes) {
        if (![scene isKindOfClass:UIWindowScene.class]) continue;
        for (UIWindow *window in ((UIWindowScene *)scene).windows) if (window.isKeyWindow) return window;
    }
    return nil;
}
static void ShowLauncher(void) {
    if (gWindow) { [(LTLauncherViewController *)gWindow.rootViewController refresh]; return; }
    UIWindow *window = nil;
    if (@available(iOS 13.0, *)) {
        for (UIScene *scene in UIApplication.sharedApplication.connectedScenes)
            if ([scene isKindOfClass:UIWindowScene.class]) { window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene]; break; }
    }
    if (!window) window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    window.windowLevel = UIWindowLevelAlert + 1;
    window.overrideUserInterfaceStyle = DisplayStyle();  // Pod Programs opens inside this window, so it follows too.
    window.rootViewController = [LTLauncherViewController new];
    // UIKit takes a scene's orientations from its key window. Left behind the
    // game's window, the menu got the game's landscape only: on an iPad held
    // upright it showed in a window on its side.
    gGameWindow = KeyWindow();
    [window makeKeyAndVisible];
    gWindow = window;
    RecheckOrientation();
}
// The menu goes, and the game's window is key again, so the game is back on its side.
static void HideLauncher(void) {
    gWindow.hidden = YES;
    gWindow = nil;
    UIWindow *game = gGameWindow;
    gGameWindow = nil;
    if (game && !game.hidden) [game makeKeyWindow];
    RecheckOrientation();
}

// Controller input uses the same front window and tool close callbacks as touch.
UIWindow *LTPadWindow(void) {
    if (UIApplication.sharedApplication.applicationState != UIApplicationStateActive) return nil;
    return KeyWindow();
}
static UIViewController *PadPresented(void) {
    UIViewController *controller = LTPadWindow().rootViewController.presentedViewController;
    while (controller.presentedViewController) controller = controller.presentedViewController;
    return controller;
}
void LTPadBack(void) {
    UIViewController *presented = PadPresented();
    if (presented) {
        if (!LTToolsControllerBack(presented)) [presented accessibilityPerformEscape];
        return;
    }
    LTLauncherViewController *launcher = (LTLauncherViewController *)gWindow.rootViewController;
    WKWebView *web = launcher.homeWeb;
    if (web && launcher.homeShown) {
        [web evaluateJavaScript:@"window.bunkerBack()" completionHandler:^(id handled, NSError *error) {
            if (![handled boolValue] && gWindow.rootViewController == launcher && launcher.homeWeb == web &&
                gGameWindow && !gToolsOpen && !gRestartNeeded && !PadPresented() && Running()) HideLauncher();
        }];
    } else if (gWindow && gGameWindow && !gToolsOpen && !gRestartNeeded && Running()) HideLauncher();
}
void LTPadToggle(void) {
    if (gWindow) {
        if (PadPresented()) LTPadBack();
        else if (gGameWindow && !gToolsOpen && !gRestartNeeded && Running()) HideLauncher();
    } else { gMessage = @""; ShowLauncher(); }
}

#pragma mark - Home Screen quick action

// Long-pressing the app icon offers "Bunker menu", which opens the launcher.
// The app delegate is Unity's, so the handler is added to its class (ahead of
// any it has); a launch from the action also arrives in the launch options.
static NSString *const kMenuShortcut = @"org.veritr1x.bunker.menu";
static BOOL gOpenMenu;  // show the launcher when the app next becomes active
static IMP gPreviousShortcutHandler;

static void PerformShortcut(id self, SEL command, UIApplication *application, UIApplicationShortcutItem *item, void (^completion)(BOOL)) {
    if ([item.type isEqual:kMenuShortcut]) {
        if (application.applicationState == UIApplicationStateActive) { gMessage = @""; ShowLauncher(); }
        else gOpenMenu = YES;
        if (completion) completion(YES);
        return;
    }
    if (gPreviousShortcutHandler) ((void (*)(id, SEL, UIApplication *, UIApplicationShortcutItem *, void (^)(BOOL)))gPreviousShortcutHandler)(self, command, application, item, completion);
    else if (completion) completion(NO);
}

/** The home-screen quick action, named in the language of now. */
static void SetShortcut(void) {
    UIApplication.sharedApplication.shortcutItems = @[[[UIApplicationShortcutItem alloc] initWithType:kMenuShortcut localizedTitle:T(@"launcher.shortcut.label") localizedSubtitle:nil
        icon:[UIApplicationShortcutIcon iconWithTemplateImageName:@"BunkerEmblem"] userInfo:nil]];
}
static void InstallShortcut(NSDictionary *launchOptions) {
    UIApplication *app = UIApplication.sharedApplication;
    SetShortcut();
    Class delegate = object_getClass(app.delegate);
    SEL action = @selector(application:performActionForShortcutItem:completionHandler:);
    Method existing = delegate ? class_getInstanceMethod(delegate, action) : NULL;
    if (existing) { if (method_getImplementation(existing) != (IMP)PerformShortcut) gPreviousShortcutHandler = method_setImplementation(existing, (IMP)PerformShortcut); }
    else if (delegate) class_addMethod(delegate, action, (IMP)PerformShortcut, "v@:@@@?");
    UIApplicationShortcutItem *launched = launchOptions[UIApplicationLaunchOptionsShortcutItemKey];
    if ([launched.type isEqual:kMenuShortcut]) gOpenMenu = YES;
}

#pragma mark - Opening the launcher during play

// Three-finger double-tap anywhere opens the launcher. It observes touches
// without cancelling them, so the game still receives every touch.
@interface LTGestureTarget : NSObject
@end
@implementation LTGestureTarget
- (void)open:(UITapGestureRecognizer *)gesture {
    if (gesture.state == UIGestureRecognizerStateRecognized) { gMessage = @""; ShowLauncher(); }
}
@end
static LTGestureTarget *gGestureTarget;

// On a Mac (and an iPad with a keyboard) there is no three-finger tap, so a
// Bunker menu offers "Open Bunker" with ⌘B. The action lives on UIApplication,
// which is always in the responder chain whichever window has focus.
@interface UIApplication (LunarTear)
- (void)lunarOpenBunker:(id)sender;
@end
@implementation UIApplication (LunarTear)
- (void)lunarOpenBunker:(id)sender { NSLog(@"[LunarTear] menu: Open Bunker"); gMessage = @""; ShowLauncher(); }
@end

static void InstallMenu(void) {
    static BOOL installed;
    if (installed) return;
    installed = YES;
    // UIKit asks UIApplication to build the main menu, which passes it on to
    // the app delegate. Hook UIApplication itself: Firebase swaps the game's
    // delegate class at runtime. Keep the inherited implementation.
    Class application = UIApplication.class;
    SEL selector = @selector(buildMenuWithBuilder:);
    void (*original)(id, SEL, id) = (void (*)(id, SEL, id))class_getMethodImplementation(application, selector);
    IMP build = imp_implementationWithBlock(^(id self, id<UIMenuBuilder> builder) {
        original(self, selector, builder);
        if (builder.system != UIMenuSystem.mainSystem || [builder menuForIdentifier:@"org.veritr1x.bunker.menu"]) return;
        UIKeyCommand *open = [UIKeyCommand commandWithTitle:T(@"launcher.ios.main.open_bunker") image:nil action:@selector(lunarOpenBunker:)
                                                      input:@"b" modifierFlags:UIKeyModifierCommand propertyList:nil];
        // Its own menu: on a Mac, iPad apps cannot add to the app menu.
        UIMenu *menu = [UIMenu menuWithTitle:@"Bunker" image:nil identifier:@"org.veritr1x.bunker.menu" options:0 children:@[open]];
        // The default Format menu has nothing to act on in the game and takes
        // ⌘B for Bold; a duplicate shortcut would drop ours.
        [builder removeMenuForIdentifier:UIMenuFormat];
        [builder insertSiblingMenu:menu afterMenuForIdentifier:UIMenuView];
        NSLog(@"[LunarTear] menu: added Bunker menu, %@", [builder menuForIdentifier:@"org.veritr1x.bunker.menu"] ? @"present" : @"missing");
    });
    class_replaceMethod(application, selector, build, "v@:@");
    [UIMenuSystem.mainSystem setNeedsRebuild];
    NSLog(@"[LunarTear] menu: hook installed");
}

static void InstallGesture(void) {
    InstallMenu();
    if (!gGestureTarget) gGestureTarget = [LTGestureTarget new];
    NSMutableArray<UIWindow *> *windows = [NSMutableArray array];
    for (UIScene *scene in UIApplication.sharedApplication.connectedScenes)
        if ([scene isKindOfClass:UIWindowScene.class]) [windows addObjectsFromArray:((UIWindowScene *)scene).windows];
    for (UIWindow *window in windows) {
        if (window == gWindow) continue;
        BOOL present = NO;
        for (UIGestureRecognizer *existing in window.gestureRecognizers) present = present || [existing.name isEqual:@"LunarTearOpen"];
        if (present) continue;
        UITapGestureRecognizer *tap = [[UITapGestureRecognizer alloc] initWithTarget:gGestureTarget action:@selector(open:)];
        tap.name = @"LunarTearOpen";
        tap.numberOfTouchesRequired = 3;
        tap.numberOfTapsRequired = 2;
        tap.cancelsTouchesInView = NO;
        tap.delaysTouchesBegan = NO;
        tap.delaysTouchesEnded = NO;
        [window addGestureRecognizer:tap];
    }
}

#pragma mark - Lifecycle

static void EnteredBackground(void) {
    // The sign-in page opens in Safari, which sends the game to the background.
    // Ask iOS for the short extension it allows so that page can still load.
    UIApplication *app = UIApplication.sharedApplication;
    if (gBackgroundTask != UIBackgroundTaskInvalid) return;
    gBackgroundTask = [app beginBackgroundTaskWithName:@"Lunar Tear sign-in" expirationHandler:^{
        [app endBackgroundTask:gBackgroundTask];
        gBackgroundTask = UIBackgroundTaskInvalid;
    }];
}
static void BecameActive(void) {
    if (gBackgroundTask != UIBackgroundTaskInvalid) {
        [UIApplication.sharedApplication endBackgroundTask:gBackgroundTask];
        gBackgroundTask = UIBackgroundTaskInvalid;
    }
    InstallGesture();
    if (gOpenMenu) { gOpenMenu = NO; gMessage = @""; ShowLauncher(); }
    if (gImporting) { ShowLauncher(); return; }  // Always show how far the import has got.
    if (gToolsOpen || gRestartNeeded) { if (gWindow) [(LTLauncherViewController *)gWindow.rootViewController refresh]; return; }
    if (Running()) {
        // A long suspension can end the listening sockets while the server still reports
        // running, and the game then shows "Failed to connect". Ask the ports as the game does.
        dispatch_async(gQueue, ^{
            NSString *error = TakeString(LunarRevive());
            dispatch_async(dispatch_get_main_queue(), ^{
                if (error.length) { gMessage = error; ShowLauncher(); }
                else if (gWindow) [(LTLauncherViewController *)gWindow.rootViewController refresh];
            });
        });
        return;
    }
    // iOS can reclaim listening sockets during a long suspension; restart then.
    dispatch_async(gQueue, ^{
        NSString *host = LTServerHost();  // a computer's server: forwarding again needs no game files here
        NSString *error = (HasCatalog() || host) ? StartServer() : @"";
        dispatch_async(dispatch_get_main_queue(), ^{
            if (error.length || !(HasCatalog() || host)) { gMessage = error; ShowLauncher(); }
            else if (gWindow) [(LTLauncherViewController *)gWindow.rootViewController refresh];
        });
    });
}

__attribute__((constructor)) static void LunarTearLoad(void) {
    @autoreleasepool {
        gQueue = dispatch_queue_create("org.veritr1x.bunker.server", DISPATCH_QUEUE_SERIAL);
        gBackgroundTask = UIBackgroundTaskInvalid;
        gServerRoot = Documents();
        // Bunker's words: the catalogue in this framework, the pack Pod Programs activated in Documents/translation.
        LTTextsUse([[NSBundle bundleForClass:[LTText class]] pathForResource:@"bunker_en" ofType:@"json"], gServerRoot);
        gSaves = [gServerRoot stringByAppendingPathComponent:@"saves"];
        RecoverImport();
        DropEmptyCachedAssets();
        ForgetClientDaysAfterClockChange();
        // Automation only: developer tools can launch with this variable to run
        // the same import the folder picker uses. Players cannot set it.
        const char *importFrom = getenv("LUNAR_IMPORT_FROM");
        if (importFrom && *importFrom) {
            NSString *source = [NSString stringWithUTF8String:importFrom];
            if (!source.isAbsolutePath) source = [gServerRoot stringByAppendingPathComponent:source];  // Relative to Documents.
            BOOL removeSource = getenv("LUNAR_IMPORT_DELETE") != NULL;
            gImporting = YES;
            dispatch_async(gQueue, ^{
                NSString *(*import)(NSURL *, void (^)(NSString *)) = getenv("LUNAR_IMPORT_LINK") ? LinkAssets : ImportAssets;
                NSString *error = import([NSURL fileURLWithPath:source], ^(NSString *text) {
                    NSLog(@"[LunarTear] %@", TInEnglish(text));
                    dispatch_async(dispatch_get_main_queue(), ^{
                        gMessage = text;
                        if (gWindow) [(LTLauncherViewController *)gWindow.rootViewController refresh];
                    });
                });
                NSLog(@"[LunarTear] import result: %@", error.length ? TInEnglish(error) : @"ok");
                // Automation copies archives into Documents; remove them once unpacked.
                if (!error.length && removeSource)
                    for (NSString *part in ArchiveParts(source) ?: (IsGoArchive(source) ? @[source] : @[])) [NSFileManager.defaultManager removeItemAtPath:part error:nil];
                gImporting = NO;
                gMessage = error.length ? error : @"";
                dispatch_async(dispatch_get_main_queue(), ^{
                    if (!gWindow) return;
                    [(LTLauncherViewController *)gWindow.rootViewController refresh];
                    [(LTLauncherViewController *)gWindow.rootViewController reloadOverview];
                });
            });
        }
        lt_rebind_image_symbols("UnityFramework.framework/UnityFramework", kReachability, sizeof(kReachability) / sizeof(kReachability[0]));
        LTDisplayStart(ToolsRoot());
        LTPadStart(ToolsRoot());
        LTWindowStart();  // [Display] lines in the server log
        // Start before Unity boots, without waiting: the Go runtime's own
        // initializer runs after this one, so every Go call waits until this
        // returns. Waiting here only spent the launch watchdog's time.
        const char *saveFrom = getenv("LUNAR_IMPORT_SAVE"), *masterFrom = getenv("LUNAR_IMPORT_MASTER");
        NSString *saveSource = saveFrom && *saveFrom ? [NSString stringWithUTF8String:saveFrom] : nil;
        NSString *masterSource = masterFrom && *masterFrom ? [NSString stringWithUTF8String:masterFrom] : nil;
        // After an update, the game data (the calendar's or a preset's) is brought
        // up to this build before the server starts; the launcher shows meanwhile.
        BOOL updateData = LTToolsAvailable() && LTDataNeedsUpdate(gSaves, ToolsRoot(), BunkerVersion());
        if (updateData) { gOpenMenu = YES; gMessage = Said(@"launcher.ios.main.updating_data"); }
        if (!AutoDeploy()) gOpenMenu = YES;
        NSString *originalMaster = [[NSBundle bundleForClass:LTLauncherViewController.class] pathForResource:@"original-master" ofType:@"bin.e"];
        dispatch_async(gQueue, ^{
            // Automation only, like LUNAR_IMPORT_FROM: import a save backup
            // before the server starts. Go must not be called on this thread.
            if (saveSource) {
                NSString *source = saveSource.isAbsolutePath ? saveSource : [gServerRoot stringByAppendingPathComponent:saveSource];
                NSString *result = TakeString(LunarImportSaves((char *)gSaves.fileSystemRepresentation, (char *)source.fileSystemRepresentation));
                NSLog(@"[LunarTear] save import result: %@", result.length ? TInEnglish(result) : @"ok");
            }
            if (masterSource) {
                NSString *source = masterSource.isAbsolutePath ? masterSource : [gServerRoot stringByAppendingPathComponent:masterSource];
                NSString *result = ImportMaster([NSURL fileURLWithPath:source]);
                NSLog(@"[LunarTear] master import result: %@", result.length ? TInEnglish(result) : @"ok");
                if (!result.length) LayerImportedMaster();
            }
            NSString *update = @"";
            if (updateData) {
                AttachInPlace();  // Game files kept in place: the catalog is read through the link.
                update = LTUpdateData(gSaves, gServerRoot, ToolsRoot(), originalMaster, BunkerVersion());
                NSLog(@"[LunarTear] game data update: %@", update.length ? TInEnglish(update) : @"ok");
                // A failure leaves the game data as it was; the game still starts.
                if (update.length) update = Said(@"launcher.ios.main.update_failed", @"error", TSaid(update));
            }
            NSString *error = StartServer();
            gMessage = error.length ? error : update;
            if (!error.length) CheckArchiveIndex();
            if (!error.length && [LTServerHost() containsString:@"~"] &&
                ![NSFileManager.defaultManager fileExistsAtPath:[gSaves stringByAppendingPathComponent:@"remote-player.ready"]]) {
                dispatch_async(dispatch_get_main_queue(), ^{ ShowLauncher(); });
            }
            // An import at launch may have left the launcher open; show the result.
            dispatch_async(dispatch_get_main_queue(), ^{
                if (!gWindow) return;
                [(LTLauncherViewController *)gWindow.rootViewController refresh];
                if (updateData || saveSource || masterSource) [(LTLauncherViewController *)gWindow.rootViewController reloadOverview];
            });
        });
        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
        [center addObserverForName:UIApplicationDidFinishLaunchingNotification object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *n) { InstallShortcut(n.userInfo); }];
        [center addObserverForName:UIApplicationDidBecomeActiveNotification object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *n) { BecameActive(); }];
        [center addObserverForName:UIApplicationDidEnterBackgroundNotification object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *n) { EnteredBackground(); }];
        [center addObserverForName:UIApplicationWillTerminateNotification object:nil queue:nil usingBlock:^(NSNotification *n) { LunarStop(); }];
    }
}
