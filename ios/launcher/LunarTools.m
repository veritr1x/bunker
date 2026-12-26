// Tools on iOS. Python is loaded only when Tools opens, so normal play pays
// nothing for it. The Python side is ios/python/ios_runtime.py.
#import "LunarTools.h"
#import "LTTexts.h"
#import <AVKit/AVKit.h>
#import <WebKit/WebKit.h>
#include <dlfcn.h>

#pragma mark - Embedded Python

static struct {
    void (*initialize)(int);
    int (*run)(const char *);
    void *(*releaseLock)(void);
    int (*acquire)(void);
    void (*release)(int);
} gPython;
static BOOL gPythonReady;
static void (^gProgress)(NSString *);
static NSString *gResult;

// Called from Python with ctypes.
__attribute__((visibility("default"))) void LunarToolsReport(const char *message) {
    NSString *text = message ? [NSString stringWithUTF8String:message] : nil;
    if (text && gProgress) gProgress(text);
}
__attribute__((visibility("default"))) void LunarToolsResult(const char *json) {
    gResult = json ? [NSString stringWithUTF8String:json] : nil;
}

static NSString *PythonHome(void) { return [NSBundle.mainBundle.bundlePath stringByAppendingPathComponent:@"python"]; }
static NSString *PythonLibrary(void) { return [NSBundle.mainBundle.privateFrameworksPath stringByAppendingPathComponent:@"Python.framework/Python"]; }

BOOL LTToolsAvailable(void) {
    NSFileManager *files = NSFileManager.defaultManager;
    return [files fileExistsAtPath:PythonLibrary()] && [files fileExistsAtPath:[PythonHome() stringByAppendingPathComponent:@"app/ios_runtime.py"]];
}

static NSString *LoadPythonLocked(void);

// Python starts once, though the Archive's index is checked from its own thread. Its errors, as every
// error and progress message these functions hand the launcher (kept in gMessage, drawn with TSaid), are
// references (Said); an error from Python or the server is passed on as it is.
static NSString *LoadPython(void) {
    static NSLock *starting;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ starting = [NSLock new]; });
    [starting lock];
    @try { return LoadPythonLocked(); } @finally { [starting unlock]; }
}

static NSString *LoadPythonLocked(void) {
    if (gPythonReady) return @"";
    if (!LTToolsAvailable()) return Said(@"launcher.ios.python.not_included");
    void *library = dlopen(PythonLibrary().fileSystemRepresentation, RTLD_NOW | RTLD_GLOBAL);
    if (!library) return Said(@"launcher.ios.python.cannot_load", @"error", @(dlerror() ?: ""));
    gPython.initialize = dlsym(library, "Py_InitializeEx");
    gPython.run = dlsym(library, "PyRun_SimpleString");
    gPython.releaseLock = dlsym(library, "PyEval_SaveThread");
    gPython.acquire = dlsym(library, "PyGILState_Ensure");
    gPython.release = dlsym(library, "PyGILState_Release");
    if (!gPython.initialize || !gPython.run || !gPython.releaseLock || !gPython.acquire || !gPython.release) return Said(@"launcher.ios.python.incomplete");
    NSString *home = PythonHome();
    setenv("PYTHONHOME", home.fileSystemRepresentation, 1);
    // Game text is Japanese and English; read and write files as UTF-8.
    int *utf8 = dlsym(library, "Py_UTF8Mode");
    if (utf8) *utf8 = 1;
    setenv("PYTHONUTF8", "1", 1);
    setenv("LC_CTYPE", "UTF-8", 1);
    setenv("PYTHONDONTWRITEBYTECODE", "1", 1);  // The app bundle is read-only.
    setenv("PYTHONNOUSERSITE", "1", 1);
    gPython.initialize(0);  // 0: leave the game's signal handlers alone.
    // Python finds each compiled module next to sys.executable, the game itself.
    NSDictionary *paths = @{@"executable": NSBundle.mainBundle.executablePath,
                            @"packages": [home stringByAppendingPathComponent:@"app_packages"],
                            @"app": [home stringByAppendingPathComponent:@"app"]};
    NSData *json = [NSJSONSerialization dataWithJSONObject:paths options:0 error:nil];
    NSString *bootstrap = [NSString stringWithFormat:
        // bunker-text: code
        @"import base64, json, site, sys\n"
        @"paths = json.loads(base64.b64decode('%@'))\n"
        @"sys.executable = paths['executable']\n"
        @"site.addsitedir(paths['packages'])\n"
        @"sys.path.insert(0, paths['app'])\n",
        // bunker-text: end
        [json base64EncodedStringWithOptions:0]];
    int failed = gPython.run(bootstrap.UTF8String);
    gPython.releaseLock();
    gPythonReady = YES;
    return failed ? Said(@"launcher.ios.python.files_missing") : @"";
}

static NSDictionary *CallRuntimeLocked(NSString *function, NSArray *arguments);

// Runs one ios_runtime call. Arguments and results travel as JSON. Python
// copies the environment once at startup, so arguments go in the code itself.
static NSDictionary *CallRuntime(NSString *function, NSArray *arguments) {
    // One call at a time: the result comes back through gResult, and the
    // Archive's index is checked from its own thread while the launcher runs.
    static NSLock *calls;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ calls = [NSLock new]; });
    [calls lock];
    @try { return CallRuntimeLocked(function, arguments); } @finally { [calls unlock]; }
}

static NSDictionary *CallRuntimeLocked(NSString *function, NSArray *arguments) {
    NSData *data = [NSJSONSerialization dataWithJSONObject:@{@"function": function, @"arguments": arguments} options:0 error:nil];
    NSString *code = [NSString stringWithFormat:
        // bunker-text: code
        @"def _lunar_call(encoded):\n"
        @"    import base64, ctypes, json, traceback\n"
        @"    send = ctypes.CDLL(None).LunarToolsResult\n"
        @"    send.argtypes = [ctypes.c_char_p]\n"
        @"    try:\n"
        @"        call = json.loads(base64.b64decode(encoded))\n"
        @"        import ios_runtime\n"
        @"        value = getattr(ios_runtime, call['function'])(*call['arguments'])\n"
        @"        send(json.dumps({'ok': True, 'value': value}).encode())\n"
        @"    except BaseException as error:\n"
        @"        traceback.print_exc()\n"
        @"        frame = traceback.extract_tb(error.__traceback__)[-1]\n"
        @"        where = ' (%%s:%%d)' %% (frame.filename.rsplit('/', 1)[-1], frame.lineno)\n"
        @"        send(json.dumps({'ok': False, 'error': (str(error) or type(error).__name__) + where}).encode())\n"
        @"_lunar_call('%@')\n",
        // bunker-text: end
        [data base64EncodedStringWithOptions:0]];
    gResult = nil;
    int state = gPython.acquire();
    gPython.run(code.UTF8String);
    gPython.release(state);
    NSDictionary *result = gResult ? [NSJSONSerialization JSONObjectWithData:[gResult dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil] : nil;
    return result ?: @{@"ok": @NO, @"error": Said(@"launcher.ios.tools.no_answer")};
}

// lunar: on a Lunar Tear server, the address of the forwarder's programs; saves is then the folder of the copy of
// the save (ios_runtime.start, android_lunar.py). Else @"".
NSString *LTToolsStart(NSString *saves, NSString *serverRoot, NSString *toolsRoot, NSString *originalMaster, NSString *lunar,
                       NSString **url, NSString **token, void (^progress)(NSString *text)) {
    gProgress = progress;
    if (progress) progress(Said(@"launcher.detail.opening_tools"));
    NSString *error = LoadPython();
    if (error.length) { gProgress = nil; return error; }
    [NSFileManager.defaultManager createDirectoryAtPath:toolsRoot withIntermediateDirectories:YES attributes:nil error:nil];
    NSDictionary *result = CallRuntime(@"start", @[saves, serverRoot, toolsRoot, originalMaster ?: @"", lunar ?: @""]);
    gProgress = nil;
    if (![result[@"ok"] boolValue]) return result[@"error"];
    NSDictionary *state = [NSJSONSerialization JSONObjectWithData:[result[@"value"] dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
    *url = state[@"url"];
    *token = state[@"token"];
    return url && token && (*url).length ? @"" : Said(@"launcher.ios.tools.could_not_start");
}

BOOL LTDataNeedsUpdate(NSString *saves, NSString *toolsRoot, NSString *version) {
    NSFileManager *files = NSFileManager.defaultManager;
    if (![files fileExistsAtPath:[saves stringByAppendingPathComponent:@"calendar.json"]] &&
        ![files fileExistsAtPath:[toolsRoot stringByAppendingPathComponent:@"patcher/active.json"]] &&
        ![files fileExistsAtPath:[toolsRoot stringByAppendingPathComponent:@"language.json"]]) return NO;  // a shipped pack the update may revise
    NSString *updated = [NSString stringWithContentsOfFile:[saves stringByAppendingPathComponent:@"data.updated"] encoding:NSUTF8StringEncoding error:nil];
    return ![[updated stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet] isEqualToString:version];
}

NSString *LTUpdateData(NSString *saves, NSString *serverRoot, NSString *toolsRoot, NSString *originalMaster, NSString *version) {
    NSString *error = LoadPython();
    if (error.length) return error;
    [NSFileManager.defaultManager createDirectoryAtPath:toolsRoot withIntermediateDirectories:YES attributes:nil error:nil];
    NSDictionary *result = CallRuntime(@"update_data", @[saves, serverRoot, toolsRoot, originalMaster ?: @"", version]);
    return [result[@"ok"] boolValue] ? @"" : result[@"error"];
}

NSString *LTLayerGameData(NSString *saves, NSString *serverRoot, NSString *toolsRoot, NSString *originalMaster) {
    NSString *error = LoadPython();
    if (error.length) return error;
    [NSFileManager.defaultManager createDirectoryAtPath:toolsRoot withIntermediateDirectories:YES attributes:nil error:nil];
    NSDictionary *result = CallRuntime(@"layer_game_data", @[saves, serverRoot, toolsRoot, originalMaster ?: @""]);
    return [result[@"ok"] boolValue] ? @"" : result[@"error"];
}

NSString *LTBuildUpdate(NSString *app, NSString *frameworkZip, NSString *pythonZip, NSString *shaFramework, NSString *shaPython,
                        NSString *noticesZip, NSString *shaNotices, NSString *output, void (^progress)(NSString *text)) {
    gProgress = progress;
    if (progress) progress(Said(@"launcher.ios.update.preparing"));
    NSString *error = LoadPython();
    if (error.length) { gProgress = nil; return error; }
    NSDictionary *result = CallRuntime(@"build_ipa_update", @[app, frameworkZip, pythonZip, shaFramework, shaPython, output,
                                                              noticesZip ?: @"", shaNotices ?: @""]);
    gProgress = nil;
    if (![result[@"ok"] boolValue]) return result[@"error"] ?: Said(@"launcher.ios.update.not_built");
    return @"";
}

NSString *LTArchiveStart(NSString *serverRoot, NSString *archiveRoot, NSString **url, NSString **token, void (^progress)(NSString *text)) {
    gProgress = progress;
    if (progress) progress(Said(@"launcher.archive.opening"));
    NSString *error = LoadPython();
    if (error.length) { gProgress = nil; return error; }
    [NSFileManager.defaultManager createDirectoryAtPath:archiveRoot withIntermediateDirectories:YES attributes:nil error:nil];
    NSDictionary *result = CallRuntime(@"archive_start", @[serverRoot, archiveRoot]);
    gProgress = nil;
    if (![result[@"ok"] boolValue]) return result[@"error"];
    NSDictionary *state = [NSJSONSerialization JSONObjectWithData:[result[@"value"] dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
    *url = state[@"url"];
    *token = state[@"token"];
    return url && token && (*url).length ? @"" : Said(@"launcher.ios.archive.could_not_start");
}

NSDictionary *LTArchiveIndex(NSString *serverRoot, NSString *archiveRoot, BOOL build, NSString **error) {
    NSString *failure = LoadPython();
    if (failure.length) { *error = failure; return nil; }
    [NSFileManager.defaultManager createDirectoryAtPath:archiveRoot withIntermediateDirectories:YES attributes:nil error:nil];
    NSDictionary *result = CallRuntime(build ? @"archive_build_index" : @"archive_index_status", @[serverRoot, archiveRoot]);
    if (![result[@"ok"] boolValue]) { *error = result[@"error"] ?: Said(@"launcher.ios.tools.no_answer"); return nil; }
    NSDictionary *state = [NSJSONSerialization JSONObjectWithData:[result[@"value"] dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
    if (!state) *error = Said(@"launcher.ios.tools.no_answer");
    return state;
}

NSString *LTArchiveStop(void) {
    if (!gPythonReady) return @"";
    NSDictionary *result = CallRuntime(@"archive_stop", @[]);
    return [result[@"ok"] boolValue] ? @"" : result[@"error"];
}

NSString *LTToolsStop(void) {
    if (!gPythonReady) return @"";
    NSDictionary *result = CallRuntime(@"stop", @[]);
    return [result[@"ok"] boolValue] ? @"" : result[@"error"];
}

#pragma mark - Editor browser

// Pod Programs' timeline links a summon or an event to its Archive page with
// "bunker-archive:/schedule/summon/46"; the link opens the Archive at that page.
// Only those pages open. Android uses the same rule (ArchiveLinks.java,
// android/tools/test_archive_links.py).
static NSString *const kArchiveLink = @"^bunker-archive:((?:/schedule/(?:summon|event|shop)/[0-9]+|/(?:costume|companion)/[a-z0-9_]+|/characters/[0-9]+|/characters\\?tab=companions|/story/main/[0-9]+/[0-9]+|/story/(?:eid|lid|cid|vid|sid)/[a-zA-Z0-9_]+|/image\\?path=ui(?:/|%2[Ff])photo_gallery(?:/|%2[Ff])original(?:/|%2[Ff])photo[0-9]{7}\\.assetbundle|/records\\?tab=(?:weapons|memoirs|debris|reports|archives)&q=[A-Za-z0-9%._~-]+|/search\\?q=[A-Za-z0-9%._~-]+|/schedule\\?tab=(?:summons|events(?:&group=(?:Record|Variation|Special))?|shops|other&group=(?:arena|pass|hunt|campaigns|login|fortune|comeback))|/records\\?tab=(?:weapons|memoirs|debris|reports|archives)|/(?:characters|story|schedule|records|music|gallery|movies)|/)(?:#tools=[a-z]{1,24})?)$";

static NSString *ArchivePath(NSString *link) {
    if (!link) return nil;
    NSRegularExpression *rule = [NSRegularExpression regularExpressionWithPattern:kArchiveLink options:0 error:nil];
    NSTextCheckingResult *found = [rule firstMatchInString:link options:0 range:NSMakeRange(0, link.length)];
    return found ? [link substringWithRange:[found rangeAtIndex:1]] : nil;
}

@interface LTToolsViewController : UIViewController <WKNavigationDelegate, WKUIDelegate, UIDocumentPickerDelegate, WKScriptMessageHandler>
@property(nonatomic, copy) NSString *origin, *token;
// Pod Programs by default; the Archive sets its own. The caption is NieR flavour, always English.
@property(nonatomic, copy) NSString *caption, *cookie;
@property(nonatomic) BOOL archive;
@property(nonatomic) BOOL openPrograms;
@property(nonatomic, copy) void (^onClose)(void);
// Pod Programs: opens the Archive at a timeline link's page. The Archive: the page it opens on.
@property(nonatomic, copy) void (^openArchive)(NSString *path);
@property(nonatomic, copy) NSString *startPath;
@property(nonatomic, strong) WKWebView *web;
@property(nonatomic, strong) UIButton *closeButton;
// The top bar's parts that change on a phone on its side (applyCompact).
@property(nonatomic, strong) UILabel *captionLabel, *titleLabel;
@property(nonatomic, strong) NSLayoutConstraint *closeHeight, *barTop;
// Pod Programs on a phone on its side (applyCompact): the page has the whole screen.
@property(nonatomic, strong) UIStackView *bar;
@property(nonatomic, strong) NSLayoutConstraint *webBelowBar, *webAtTop, *webAtSafeTop;
@property(nonatomic) BOOL sideways, pageHasClose;
// The new design has no bar of its own to wait with: paper until the page shows, the bar if it does not.
@property(nonatomic) BOOL waiting;
@property(nonatomic, copy) NSString *cutout;
// The bar's words, written again when a language is chosen in the page (relabel).
@property(nonatomic, strong) UIColor *ink;
@property(nonatomic) NSInteger generation;
@end

@implementation LTToolsViewController
- (void)viewDidLoad {
    [super viewDidLoad];
    if (!self.caption) { self.caption = @"BUNKER // POD 042"; self.cookie = @"lunar_tools"; }
    self.waiting = LTNewDesignEnabled();
    // The Bunker's paper and ink, matching the launcher and the pages' stylesheet.
    UIColor *(^shade)(uint32_t, uint32_t) = ^UIColor *(uint32_t light, uint32_t dark) {
        return [UIColor colorWithDynamicProvider:^UIColor *(UITraitCollection *t) {
            uint32_t v = t.userInterfaceStyle == UIUserInterfaceStyleDark ? dark : light;
            return [UIColor colorWithRed:((v >> 16) & 255) / 255.0 green:((v >> 8) & 255) / 255.0 blue:(v & 255) / 255.0 alpha:1];
        }];
    };
    UIColor *ink = shade(0x3a372f, 0xd9d3ba), *muted = shade(0x4f4b40, 0xa8a28b);
    self.ink = ink;
    self.view.backgroundColor = shade(0xd3ceb8, 0x191813);
    // The same top bar as the Bunker: where you are, and the way back.
    UILabel *caption = [UILabel new];
    caption.attributedText = [[NSAttributedString alloc] initWithString:self.caption attributes:@{
        NSFontAttributeName: [UIFont monospacedSystemFontOfSize:10 weight:UIFontWeightRegular], NSForegroundColorAttributeName: muted, NSKernAttributeName: @2}];
    UILabel *title = [UILabel new];
    title.accessibilityTraits = UIAccessibilityTraitHeader;
    self.captionLabel = caption;
    self.titleLabel = title;
    UIStackView *titles = [[UIStackView alloc] initWithArrangedSubviews:@[caption, title]];
    titles.axis = UILayoutConstraintAxisVertical;
    self.closeButton = [UIButton buttonWithType:UIButtonTypeCustom];
    self.closeButton.layer.borderWidth = 2;
    self.closeButton.contentEdgeInsets = UIEdgeInsetsMake(0, 16, 0, 16);
    [self.closeButton addTarget:self action:@selector(close) forControlEvents:UIControlEventTouchUpInside];
    self.closeHeight = [self.closeButton.heightAnchor constraintEqualToConstant:44];
    self.closeHeight.active = YES;
    [self.closeButton setContentHuggingPriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
    UIStackView *bar = [[UIStackView alloc] initWithArrangedSubviews:@[titles, self.closeButton]];
    bar.alignment = UIStackViewAlignmentCenter;
    bar.translatesAutoresizingMaskIntoConstraints = NO;
    self.bar = bar;
    [self.view addSubview:bar];
    [self relabel];
    [self updateBorder];
    WKWebViewConfiguration *configuration = [WKWebViewConfiguration new];
    // Nothing persists between sessions; each session has a new token.
    configuration.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
    [configuration.userContentController addScriptMessageHandler:self name:@"bunkerTheme"];
    if (self.archive) {
        // Voice lines play one after another, and movies play in the page. Full screen
        // opens the system video player; WebKit's element full screen stays inside this view.
        configuration.mediaTypesRequiringUserActionForPlayback = WKAudiovisualMediaTypeNone;
        configuration.allowsInlineMediaPlayback = YES;
        // "Save PNG" and the 3D snapshot hand pictures to the page's bunkerFiles bridge, as on Android.
        // Full screen movies open in the system player (see playMovie).
        [configuration.userContentController addScriptMessageHandler:self name:@"savePng"];
        [configuration.userContentController addScriptMessageHandler:self name:@"playMovie"];
        [configuration.userContentController addUserScript:[[WKUserScript alloc] initWithSource:
            // bunker-text: code
            @"window.bunkerFiles = {savePng: (name, data) => window.webkit.messageHandlers.savePng.postMessage({name: String(name), data: String(data)}),"
             "playMovie: (url, time) => window.webkit.messageHandlers.playMovie.postMessage({url: String(url), time: Number(time) || 0})};"
            // bunker-text: end
            injectionTime:WKUserScriptInjectionTimeAtDocumentStart forMainFrameOnly:YES]];
    }
    self.web = [[WKWebView alloc] initWithFrame:CGRectZero configuration:configuration];
    self.web.navigationDelegate = self;
    self.web.UIDelegate = self;
    self.web.allowsBackForwardNavigationGestures = YES;
    self.web.opaque = NO;
    self.web.backgroundColor = self.view.backgroundColor;
    self.web.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:self.web];
    self.barTop = [bar.topAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.topAnchor constant:12];
    self.webBelowBar = [self.web.topAnchor constraintEqualToAnchor:bar.bottomAnchor constant:4];
    self.webAtTop = [self.web.topAnchor constraintEqualToAnchor:self.view.topAnchor];
    self.webAtSafeTop = [self.web.topAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.topAnchor];
    [NSLayoutConstraint activateConstraints:@[
        [self.web.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [self.web.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
        [bar.leadingAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.leadingAnchor constant:18],
        [bar.trailingAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.trailingAnchor constant:-18],
        self.barTop,
        self.webBelowBar,
        [self.web.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor],
    ]];
    [self applyCompact];
    NSURL *origin = [NSURL URLWithString:self.origin];
    NSHTTPCookie *cookie = [NSHTTPCookie cookieWithProperties:@{
        NSHTTPCookieName: self.cookie, NSHTTPCookieValue: self.token, NSHTTPCookieDomain: origin.host,
        NSHTTPCookiePath: @"/", @"HttpOnly": @YES, NSHTTPCookieSameSitePolicy: NSHTTPCookieSameSiteStrict}];
    // Send the current appearance before the first request, even when
    // opening Content directly or returning from the new design to classic.
    NSHTTPCookie *theme = [NSHTTPCookie cookieWithProperties:@{
        NSHTTPCookieName: @"lunar_theme", NSHTTPCookieValue: LTDisplayTheme(),
        NSHTTPCookieDomain: origin.host, NSHTTPCookiePath: @"/", NSHTTPCookieSameSitePolicy: NSHTTPCookieSameSiteStrict}];
    NSHTTPCookie *design = [NSHTTPCookie cookieWithProperties:@{
        NSHTTPCookieName: @"lunar_design", NSHTTPCookieValue: LTNewDesignEnabled() ? @"new" : @"classic",
        NSHTTPCookieDomain: origin.host, NSHTTPCookiePath: @"/", NSHTTPCookieSameSitePolicy: NSHTTPCookieSameSiteStrict}];
    __weak typeof(self) weakSelf = self;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 10 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{ [weakSelf stopWaiting]; });
    __weak WKHTTPCookieStore *cookies = configuration.websiteDataStore.httpCookieStore;
    [cookies setCookie:theme completionHandler:^{
        [cookies setCookie:design completionHandler:^{
            [cookies setCookie:cookie completionHandler:^{
                [weakSelf.web loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:weakSelf.startPath ?: @"/" relativeToURL:origin]]];
            }];
        }];
    }];
}
// The title and Close in the pack's language, in capitals. A language chosen in the page shows once the
// page loads again (didFinishNavigation).
- (void)relabel {
    NSString *heading = T(self.archive ? @"archive.menu.archive" : @"pods.menu.title");
    self.generation = TGeneration();
    self.title = heading;
    self.titleLabel.attributedText = [[NSAttributedString alloc] initWithString:TUpper(heading) attributes:@{
        NSFontAttributeName: [UIFont boldSystemFontOfSize:self.traitCollection.verticalSizeClass == UIUserInterfaceSizeClassCompact ? 15 : 22],
        NSForegroundColorAttributeName: self.ink, NSKernAttributeName: @6.2}];
    [self.closeButton setAttributedTitle:[[NSAttributedString alloc] initWithString:TUpper(T(@"common.close")) attributes:@{
        NSFontAttributeName: [UIFont boldSystemFontOfSize:12], NSForegroundColorAttributeName: self.ink, NSKernAttributeName: @2.4}] forState:UIControlStateNormal];
}
- (void)webView:(WKWebView *)webView didFinishNavigation:(WKNavigation *)navigation {
    LTTextsRecheck();  // a language chosen on the page just left
    if (TGeneration() != self.generation) [self relabel];
    // Only replace the native navigation once the loaded document can close itself.
    NSURL *page = webView.URL;
    // bunker-text: code
    NSString *probe = @"!!document.querySelector('a.v-action[href=\"/bunker/close\"]')";
    // bunker-text: end
    [webView evaluateJavaScript:probe completionHandler:^(id value, NSError *error) {
        if (webView != self.web || ![page isEqual:webView.URL]) return;
        BOOL hasClose = !error && [value isKindOfClass:NSNumber.class] && [value boolValue];
        if (self.pageHasClose != hasClose || self.waiting) {
            self.pageHasClose = hasClose;
            self.waiting = NO;
            [self applyCompact];
        }
    }];
}
// Close must be there when the page is not.
- (void)stopWaiting {
    if (!self.waiting) return;
    self.waiting = NO;
    [self applyCompact];
}
// Layer colours do not follow light and dark by themselves.
- (void)updateBorder {
    BOOL dark = self.traitCollection.userInterfaceStyle == UIUserInterfaceStyleDark;
    self.closeButton.layer.borderColor = (dark ? [UIColor colorWithRed:0.85 green:0.83 blue:0.73 alpha:1] : [UIColor colorWithRed:0.23 green:0.22 blue:0.18 alpha:1]).CGColor;
}
// A nested Archive uses a different WKWebsiteDataStore. Update the editor
// in place when it becomes visible again, preserving its navigation and edits.
- (void)syncTheme {
    if (![self local:self.web.URL]) return;
    // bunker-text: code
    NSString *script = [NSString stringWithFormat:@"window.BunkerAppearance && BunkerAppearance.apply('%@')", LTDisplayTheme()];
    // bunker-text: end
    [self.web evaluateJavaScript:script completionHandler:nil];
}
- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    [self syncTheme];
}
- (void)traitCollectionDidChange:(UITraitCollection *)previous {
    [super traitCollectionDidChange:previous];
    if (previous && previous.userInterfaceStyle != self.traitCollection.userInterfaceStyle) [self syncTheme];
    [self updateBorder];
    [self applyCompact];
}
// The visual header includes Close in both orientations. Classic Pod Programs
// has its own Close on a phone on its side. Keep the native bar during a classic
// page's loading and on pages that depend on it, including the classic Archive.
- (void)applyCompact {
    if (!self.webAtSafeTop) return;
    BOOL compact = self.traitCollection.verticalSizeClass == UIUserInterfaceSizeClassCompact;
    self.sideways = compact && (!self.archive || self.pageHasClose);
    self.captionLabel.hidden = compact;
    self.titleLabel.font = [UIFont boldSystemFontOfSize:compact ? 15 : 22];
    self.closeHeight.constant = compact ? 40 : 44;
    self.barTop.constant = compact ? 4 : 12;
    self.bar.hidden = self.sideways || self.pageHasClose || self.waiting;
    NSLayoutConstraint *top = self.sideways ? self.webAtTop : self.pageHasClose || self.waiting ? self.webAtSafeTop : self.webBelowBar;
    if (!top.active) {
        [NSLayoutConstraint deactivateConstraints:@[self.webBelowBar, self.webAtTop, self.webAtSafeTop]];
        top.active = YES;
    }
    self.web.scrollView.contentInsetAdjustmentBehavior = self.sideways ? UIScrollViewContentInsetAdjustmentNever : UIScrollViewContentInsetAdjustmentAutomatic;
    [self setNeedsStatusBarAppearanceUpdate];
    [self setNeedsUpdateOfHomeIndicatorAutoHidden];
    [self updateCutout];
}
- (BOOL)prefersStatusBarHidden { return self.sideways; }
- (BOOL)prefersHomeIndicatorAutoHidden { return self.sideways; }
- (void)viewSafeAreaInsetsDidChange { [super viewSafeAreaInsetsDidChange]; [self updateCutout]; }
- (void)viewDidLayoutSubviews { [super viewDidLayoutSubviews]; [self updateCutout]; }
// Where the notch or Dynamic Island is, for the page (window.bunkerCutout,
// base.html), in CSS px. iOS gives only the safe area's depth on that side, so
// the band is an estimate: 210 pt centred on the edge, a notch's length.
- (void)updateCutout {
    if (self.archive || !self.web) return;
    UIEdgeInsets safe = self.view.safeAreaInsets;
    CGFloat height = self.view.bounds.size.height, band = 210;
    NSString *json = @"null";
    if (self.sideways && (safe.left > 0 || safe.right > 0)) {
        // Landscape safe areas are the same on both sides; the notch is at the
        // phone's top, which is on the left when the interface is landscape right.
        BOOL left = self.view.window.windowScene.interfaceOrientation == UIInterfaceOrientationLandscapeRight;
        json = [NSString stringWithFormat:@"{\"side\":\"%@\",\"top\":%.1f,\"bottom\":%.1f,\"depth\":%.1f}",
                left ? @"left" : @"right", MAX(0, (height - band) / 2), MIN(height, (height + band) / 2), left ? safe.left : safe.right];
    }
    if ([json isEqualToString:self.cutout ?: @""]) return;
    self.cutout = json;
    // bunker-text: code
    NSString *script = [NSString stringWithFormat:@"window.bunkerCutout = %@;", json];
    NSString *changed = @" window.bunkerHoleChanged && bunkerHoleChanged();";
    // bunker-text: end
    WKUserContentController *content = self.web.configuration.userContentController;
    [content removeAllUserScripts];
    [content addUserScript:[[WKUserScript alloc] initWithSource:script injectionTime:WKUserScriptInjectionTimeAtDocumentStart forMainFrameOnly:YES]];
    [self.web evaluateJavaScript:[script stringByAppendingString:changed] completionHandler:nil];
}
- (BOOL)local:(NSURL *)url {
    NSURL *origin = [NSURL URLWithString:self.origin];
    return [url.scheme isEqual:@"http"] && [url.host isEqual:origin.host] && [url.port isEqual:origin.port];
}
- (void)userContentController:(WKUserContentController *)controller didReceiveScriptMessage:(WKScriptMessage *)message {
    if ([message.name isEqual:@"bunkerTheme"]) {
        if (message.frameInfo.isMainFrame && [self local:message.frameInfo.request.URL] &&
            ([message.body isEqual:@"light"] || [message.body isEqual:@"dark"])) LTSetDisplayMode(message.body);
        return;
    }
    NSDictionary *body = [message.body isKindOfClass:NSDictionary.class] ? message.body : nil;
    if ([message.name isEqual:@"playMovie"]) { [self playMovie:body]; return; }
    // A picture from the Archive: check it is a PNG, then let the player choose where it goes.
    NSString *url = body[@"data"];
    NSRange comma = [url rangeOfString:@","];
    NSData *png = comma.location == NSNotFound ? nil : [[NSData alloc] initWithBase64EncodedString:[url substringFromIndex:comma.location + 1] options:NSDataBase64DecodingIgnoreUnknownCharacters];
    const uint8_t signature[] = {0x89, 'P', 'N', 'G'};
    if (png.length < 8 || memcmp(png.bytes, signature, 4)) return;
    NSString *name = [[body[@"name"] description] stringByReplacingOccurrencesOfString:@"/" withString:@"_"];
    if (!name.length) name = @"picture";
    if (![name.lowercaseString hasSuffix:@".png"]) name = [name stringByAppendingString:@".png"];
    NSString *folder = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
    [NSFileManager.defaultManager createDirectoryAtPath:folder withIntermediateDirectories:YES attributes:nil error:nil];
    NSURL *target = [NSURL fileURLWithPath:[folder stringByAppendingPathComponent:name]];
    if (![png writeToURL:target atomically:YES]) return;
    UIDocumentPickerViewController *picker = [[UIDocumentPickerViewController alloc] initForExportingURLs:@[target] asCopy:YES];
    picker.delegate = self;
    [self presentViewController:picker animated:YES completion:nil];
}
// A movie from the Archive in the system player, from where the page left off. Only
// the Archive's own server, with the session cookie its media requests need.
- (void)playMovie:(NSDictionary *)body {
    NSURL *url = [NSURL URLWithString:[body[@"url"] description]];
    if (!url || ![self local:url]) return;
    NSURL *origin = [NSURL URLWithString:self.origin];
    NSHTTPCookie *cookie = [NSHTTPCookie cookieWithProperties:@{
        NSHTTPCookieName: self.cookie, NSHTTPCookieValue: self.token, NSHTTPCookieDomain: origin.host, NSHTTPCookiePath: @"/"}];
    AVURLAsset *asset = [AVURLAsset URLAssetWithURL:url options:@{AVURLAssetHTTPCookiesKey: @[cookie]}];
    AVPlayer *player = [AVPlayer playerWithPlayerItem:[AVPlayerItem playerItemWithAsset:asset]];
    double time = [body[@"time"] isKindOfClass:NSNumber.class] ? [body[@"time"] doubleValue] : 0;
    if (time > 0) [player seekToTime:CMTimeMakeWithSeconds(time, 600) toleranceBefore:kCMTimeZero toleranceAfter:kCMTimeZero];
    AVPlayerViewController *controller = [AVPlayerViewController new];
    controller.player = player;
    controller.modalPresentationStyle = UIModalPresentationFullScreen;
    [self presentViewController:controller animated:YES completion:^{ [player play]; }];
}
- (void)close {
    self.closeButton.enabled = NO;
    // The message handler keeps this controller alive until it is removed.
    [self.web.configuration.userContentController removeScriptMessageHandlerForName:@"bunkerTheme"];
    [self.web.configuration.userContentController removeScriptMessageHandlerForName:@"savePng"];
    [self.web.configuration.userContentController removeScriptMessageHandlerForName:@"playMovie"];
    [self.web stopLoading];
    if (self.onClose) self.onClose();
}
- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)action decisionHandler:(void (^)(WKNavigationActionPolicy))handler {
    NSString *archive = self.openArchive ? ArchivePath(action.request.URL.absoluteString) : nil;
    if (archive) {
        handler(WKNavigationActionPolicyCancel);
        self.openArchive(archive);
        return;
    }
    if (self.archive && action.targetFrame.isMainFrame && [self local:action.request.URL] && [action.request.URL.path isEqual:@"/bunker/programs"]) {
        handler(WKNavigationActionPolicyCancel);
        self.openPrograms = YES;
        [self close];
        return;
    }
    // The page's Close calls the native action for Pod Programs and Archive.
    if (action.targetFrame.isMainFrame && [self local:action.request.URL] && [action.request.URL.path isEqual:@"/bunker/close"]) {
        handler(WKNavigationActionPolicyCancel);
        [self close];
        return;
    }
    // Only the local pages; nothing in Tools or the Archive links out.
    handler([self local:action.request.URL] || [action.request.URL.absoluteString isEqual:@"about:blank"] ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
}
- (void)webView:(WKWebView *)webView decidePolicyForNavigationResponse:(WKNavigationResponse *)response decisionHandler:(void (^)(WKNavigationResponsePolicy))handler {
    NSHTTPURLResponse *http = [response.response isKindOfClass:NSHTTPURLResponse.class] ? (NSHTTPURLResponse *)response.response : nil;
    NSString *disposition = [http valueForHTTPHeaderField:@"Content-Disposition"];
    if (response.isForMainFrame && [disposition.lowercaseString hasPrefix:@"attachment"]) {
        handler(WKNavigationResponsePolicyCancel);
        [self download:response.response.URL name:response.response.suggestedFilename];
        return;
    }
    handler(WKNavigationResponsePolicyAllow);
}
// Fetch the file with the session cookie, then let the player choose where to save it.
- (void)download:(NSURL *)url name:(NSString *)name {
    NSMutableURLRequest *request = [NSMutableURLRequest requestWithURL:url];
    [request setValue:[NSString stringWithFormat:@"%@=%@", self.cookie, self.token] forHTTPHeaderField:@"Cookie"];
    NSURLSessionDownloadTask *task = [NSURLSession.sharedSession downloadTaskWithRequest:request completionHandler:^(NSURL *location, NSURLResponse *response, NSError *error) {
        NSURL *target = nil;
        if (!error && [(NSHTTPURLResponse *)response statusCode] == 200) {
            NSString *folder = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
            [NSFileManager.defaultManager createDirectoryAtPath:folder withIntermediateDirectories:YES attributes:nil error:nil];
            target = [NSURL fileURLWithPath:[folder stringByAppendingPathComponent:name.lastPathComponent.length ? name.lastPathComponent : @"download"]];
            if (![NSFileManager.defaultManager moveItemAtURL:location toURL:target error:nil]) target = nil;
        }
        dispatch_async(dispatch_get_main_queue(), ^{
            if (!target) { [self message:T(@"launcher.log.export_failed") text:error.localizedDescription ?: T(@"launcher.ios.tools.file_not_prepared")]; return; }
            UIDocumentPickerViewController *picker = [[UIDocumentPickerViewController alloc] initForExportingURLs:@[target] asCopy:YES];
            picker.delegate = self;
            [self presentViewController:picker animated:YES completion:nil];
        });
    }];
    [task resume];
}
- (void)message:(nullable NSString *)title text:(NSString *)text {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:title message:text preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.ok") style:UIAlertActionStyleDefault handler:nil]];
    [self presentViewController:alert animated:YES completion:nil];
}
- (void)webView:(WKWebView *)webView didFailProvisionalNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    [self stopWaiting];
    if (error.code != NSURLErrorCancelled) [self message:nil text:T(self.archive ? @"launcher.archive.could_not_open" : @"launcher.tools.could_not_open")];
}
- (void)webView:(WKWebView *)webView runJavaScriptAlertPanelWithMessage:(NSString *)message initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(void))handler {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:nil message:message preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.ok") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) { handler(); }]];
    [self presentViewController:alert animated:YES completion:nil];
}
- (void)webView:(WKWebView *)webView runJavaScriptConfirmPanelWithMessage:(NSString *)message initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(BOOL))handler {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:nil message:message preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.cancel") style:UIAlertActionStyleCancel handler:^(UIAlertAction *a) { handler(NO); }]];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.ok") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) { handler(YES); }]];
    [self presentViewController:alert animated:YES completion:nil];
}
- (void)webView:(WKWebView *)webView runJavaScriptTextInputPanelWithPrompt:(NSString *)prompt defaultText:(NSString *)text initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(NSString *))handler {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:nil message:prompt preferredStyle:UIAlertControllerStyleAlert];
    [alert addTextFieldWithConfigurationHandler:^(UITextField *field) { field.text = text; }];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.cancel") style:UIAlertActionStyleCancel handler:^(UIAlertAction *a) { handler(nil); }]];
    [alert addAction:[UIAlertAction actionWithTitle:T(@"common.ok") style:UIAlertActionStyleDefault handler:^(UIAlertAction *a) { handler(alert.textFields.firstObject.text); }]];
    [self presentViewController:alert animated:YES completion:nil];
}
@end

// Pod Programs and the Archive turn with the device, as the menu does.
UIInterfaceOrientationMask LTMenuOrientations(void);
@interface LTTurningNavigation : UINavigationController
@end
@implementation LTTurningNavigation
- (UIInterfaceOrientationMask)supportedInterfaceOrientations { return LTMenuOrientations(); }
// Pod Programs hides the status bar and home indicator on a phone on its side.
- (UIViewController *)childViewControllerForStatusBarHidden { return self.topViewController; }
- (UIViewController *)childViewControllerForHomeIndicatorAutoHidden { return self.topViewController; }
@end

BOOL LTToolsControllerBack(UIViewController *controller) {
    if (![controller isKindOfClass:LTToolsViewController.class]) return NO;
    LTToolsViewController *tools = (LTToolsViewController *)controller;
    if (tools.web.canGoBack) [tools.web goBack]; else [tools close];
    return YES;
}

UIViewController *LTToolsBrowser(NSString *url, NSString *token, NSString *startPath, void (^close)(void), void (^archive)(NSString *path)) {
    LTToolsViewController *tools = [LTToolsViewController new];
    tools.origin = url;
    tools.token = token;
    tools.startPath = startPath;
    tools.onClose = close;
    tools.openArchive = archive;
    UINavigationController *navigation = [[LTTurningNavigation alloc] initWithRootViewController:tools];
    navigation.modalPresentationStyle = UIModalPresentationFullScreen;
    // Light or dark follows the launcher window: the system, or the player's Display choice.
    navigation.navigationBarHidden = YES;
    return navigation;
}

UIViewController *LTArchiveBrowser(NSString *url, NSString *token, NSString *path, void (^close)(BOOL programs)) {
    LTToolsViewController *archive = [LTToolsViewController new];
    archive.startPath = ArchivePath([@"bunker-archive:" stringByAppendingString:path ?: @""]);
    archive.origin = url;
    archive.token = token;
    __weak LTToolsViewController *weakArchive = archive;
    archive.onClose = ^{ if (close) close(weakArchive.openPrograms); };
    archive.caption = @"BUNKER // ARCHIVE";
    archive.cookie = @"lunar_archive";
    archive.archive = YES;
    UINavigationController *navigation = [[LTTurningNavigation alloc] initWithRootViewController:archive];
    navigation.modalPresentationStyle = UIModalPresentationFullScreen;
    navigation.navigationBarHidden = YES;
    return navigation;
}
